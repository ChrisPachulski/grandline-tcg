"""Local Grandline table. Run python3 browser/gui.py and open the printed URL."""
from contextlib import ExitStack
import argparse
import contextlib
import functools
import gzip
import hashlib
import html
import itertools
import json
import random
import re
import secrets
import signal
import urllib.parse
import subprocess
import tempfile
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any

if __package__:
    from . import ai_worker, conduct, play, rooms, formats, lists, operations, illustrations, pools, replays, study, trial
else:
    import ai_worker, conduct, play, rooms, formats, lists, operations, illustrations, pools, replays, study, trial
if TYPE_CHECKING:
    import host_store

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'web'
ART = ROOT.parent / 'assets' / 'cards'
NO_ANSWER = 'The Admiral did not answer. Your match is safe. Refresh the table to ask again.'
UNSETTLED = 'This match counts, so it is finished or conceded before another one begins. Refresh to resume it.'
# The captain behind each Bot Match style: the names the board shows, from rivals in web/play.js.
RIVALS = {'pressure': 'Rin', 'control': 'Mako', 'guard': 'Nori'}
# The abilities whose options had no words up to client 0.4.1: mode_texts was null and a choice read "Modes [0]".
UNWORDED_MODES = frozenset(('EB05-043#1', 'OP04-043#1', 'OP05-096#2', 'OP07-097#2', 'OP09-084#1', 'OP11-050#1',
                            'OP14-062#1', 'OP14-104#1', 'OP15-023#2', 'OP17-020#1', 'OP18-085#1', 'OP18-101#2',
                            'OP18-109#2', 'ST38-015#1'))


def faceless_form(ask: dict[str, Any]) -> dict[str, Any] | None:
    """A search of the player's own deck as builds before 2026-12-22 wrote it: the cards had no number and no name."""
    bare = lambda c: {**{k: v for k, v in c.items() if k != 'searched'}, 'number': None} if c and c.get('searched') else c
    found = {str(o['id']) for o in ask['options'] if o.get('searched')}
    if not found and not (ask.get('source') or {}).get('searched'):
        return None
    label = lambda text: re.sub(r'#(\d+) .+?(?=, #\d+ |$)',
                                lambda m: f'#{m[1]} a hidden card' if m[1] in found else m[0], text)
    choices = [{**c, 'label': label(c['label'])} if 'label' in c else c for c in ask['choices']]
    return {**ask, 'options': [bare(o) for o in ask['options']], 'source': bare(ask.get('source')), 'choices': choices}


def older_form(ask: dict[str, Any]) -> dict[str, Any] | None:
    """A decision as an earlier client wrote it, when it wrote this one differently; saves are compared with both forms."""
    if ask.get('kind') == 'pick_cards':
        return faceless_form(ask)
    # Client 0.4.1 had no words for these options.
    if ask.get('kind') != 'pick_modes' or ask.get('ability') not in UNWORDED_MODES:
        return None
    choices = [{**c, 'label': f"Modes {c['modes']}"} if 'label' in c else c for c in ask['choices']]
    return {**ask, 'mode_texts': None, 'choices': choices}


def taught_view(view: dict[str, Any]) -> dict[str, Any]:
    """The player's view once a guided game of the course has made its point. The engine's match is left where it stands."""
    return dict(view, result=dict(winner=1, reason='lesson', draw=False), phase='game_over', battle=None)


def conceded_view(view: dict[str, Any]) -> dict[str, Any]:
    """The player's view of a solo match they gave up. The engine's game stays where it was, so hidden cards stay hidden."""
    return dict(view, result=dict(winner=2, reason='concession', draw=False), decision=view['decision']+1,
                phase='game_over', battle=None)


class Table:
    """One shared local match. Only the human seat's view crosses the HTTP boundary."""

    def __init__(self: 'Table', process: subprocess.Popen, checkpoint: Path | None = None,
                 restart: Callable[[], subprocess.Popen] | None = None, friend_file: Path | None = None) -> None:
        self.host: host_store.Store | None = None
        self.app = 'Grandline from a source checkout'  # what a problem report names; the Mac app puts its version here
        self.restart=restart
        self.restarts=0
        self.studies = study.workspace()
        self.games: dict[str, dict[str, Any]] = {}
        self.next_game=itertools.count(1)
        self.checkpoint = checkpoint
        self.recovery = None
        self.finished = False
        self.conceded = False  # the player gave this match up; the engine's own game never hears of it
        self.takebacks = 0     # how many moves the player took back in this match; one is enough to make it practice
        self.moves: list[Any] = []
        self.process = process
        self.ids = itertools.count()
        self.lock = threading.Lock()
        # A server sets this so a computer move is chosen outside the lock. Without it step thinks under the lock.
        self.ai: list[ai_worker.Worker] | None = None
        # offer_admiral sets this where the Rust server works: it answers for the computer at the level Admiral, and only
        # there. The match itself stays on this table's own engine, which checks and records every answer.
        self.admiral: list[ai_worker.Worker] | None = None
        self.rooms = rooms.Rooms(self,friend_file)
        self.game = None
        self.token = None
        self.names: dict[int, str] = {}           # every card this game has shown the player, for the log
        self.board: dict[str, Any] | None = None  # the table as the last log line left it
        self.library: dict[str, dict[str, Any]] = {c['number']: c for c in self.call('card_list')['cards']}
        self.starters: list[dict[str, Any]] = self.call('decks')['decks']
        for n, card in self.library.items():
            card.update(standard=n not in formats.ROTATED, banned=n in formats.BANNED)
        self.held = {n:c for n,c in operations.collection_only().items() if n not in self.library}
        # A private host sets this: (captain or None, deck) -> an 'unowned' problem or None. Without one every card is open.
        self.ownership: Callable[[str | None, Any], dict[str, Any] | None] | None = None
        self.shop = formats.shop(self.library, formats.RULES)
        payload=dict(cards=self.library,held=self.held,starters=self.starters,
                     formats=dict(formats.library(self),pool=dict(pools.EVENT,sets=pools.editions(self))),
                     shop=self.shop,store=formats.STORE,course=formats.course())
        self.catalog=json.dumps(payload).encode()
        self.guest_catalog=json.dumps(dict(payload,guest=True)).encode()

    def offer_admiral(self: 'Table', launch: Callable[[], subprocess.Popen]) -> None:
        """Let matches be played at the level Admiral, its moves chosen by engines this function starts."""
        self.admiral = ai_worker.pool(launch)
        self.catalog, self.guest_catalog = (json.dumps(dict(json.loads(page), admiral=True)).encode()
                                            for page in (self.catalog, self.guest_catalog))

    def verify(self: 'Table', candidate: subprocess.Popen, gid: str, game: dict[str, Any]) -> None:
        """Play a recorded game's accepted decisions in a started game; raise where it goes another way."""
        for op,args,proof in game['moves']:
            if op=='ai' and 'trace' in args:
                for move in args['trace']:
                    play.call(candidate,self.ids,'act',game=gid,**move)
                outcome=play.call(candidate,self.ids,'view',game=gid,seat=1)
            else:
                outcome=play.call(candidate,self.ids,op,game=gid,**args)
            if self.action_proof(outcome)!=proof:
                raise RuntimeError('Recovered actions differ. Restart the app to restore the solo save.')
        for (query,seat),proof in game['observed'].items():
            state=play.call(candidate,self.ids,query,game=gid,seat=seat)
            older=older_form(state) if query=='decision' else None
            if self.action_proof(state)!=proof and (older is None or self.action_proof(older)!=proof):
                raise RuntimeError('Recovered board differs from the last visible state.')

    def replay_game(self: 'Table', candidate: subprocess.Popen, game: dict[str, Any]) -> str:
        """Replay one recorded game in candidate and return its handle there."""
        setups=[game['setup']]
        if setups[0].get('seats')==['human','human'] and 'sealed' not in setups[0]:
            # A match between two people from a build that did not record whether its seats were sealed. Before builds
            # sealed them they were not, and such a match goes on as it began. A new match always says (play.PEOPLE).
            setups.append(dict(setups[0],sealed=[]))
        reason: Exception = RuntimeError('No way to start the recorded game.')
        for n,setup in enumerate(setups):
            gid=play.call(candidate,self.ids,'start',**setup)['game']
            try:
                self.verify(candidate,gid,game)
            except (RuntimeError,ValueError,KeyError,TypeError,OSError) as error:
                reason=reason if n else error
                if candidate.poll() is not None:
                    break
                play.call(candidate,self.ids,'end',game=gid)
            else:
                game['setup']=setup
                return gid
        raise reason

    def replay_games(self: 'Table', candidate: subprocess.Popen) -> None:
        """Verify every accepted decision before rebinding logical game handles."""
        mapping={key:self.replay_game(candidate,game) for key,game in self.games.items()}
        for key,gid in mapping.items():
            self.games[key]['engine_id']=gid

    def recover_worker(self):
        """Replay only accepted actions in a fresh worker before serving another choice."""
        assert self.restart is not None, 'only a table with a restart function recovers its worker'
        candidate=self.restart()
        try:
            self.replay_games(candidate)
        except Exception:
            candidate.stdin.close()
            candidate.wait(timeout=5)
            raise
        self.process=candidate
        self.restarts+=1

    @staticmethod
    def action_proof(outcome: dict[str, Any]) -> bytes:
        return hashlib.sha256(json.dumps({k:v for k,v in outcome.items() if k not in ('game','seconds')},sort_keys=True).encode()).digest()

    def call(self: 'Table', op: str, **args: Any) -> dict[str, Any]:
        if self.restart is None:
            return play.call(self.process,self.ids,op,**args)
        key=args.pop('game',None)
        def request():
            if key is None:
                return play.call(self.process,self.ids,op,**args)
            return play.call(self.process,self.ids,op,game=self.games[key]['engine_id'],**args)
        if self.process.poll() is not None:
            self.recover_worker()
        try:
            result=request()
        except (BrokenPipeError,RuntimeError):
            if self.process.poll() is None:
                raise
            self.recover_worker()
            result=request()
        if op=='start':
            key='g'+str(next(self.next_game))
            self.games[key]=dict(engine_id=result['game'],setup=dict(args,seed=result['seed']),moves=[],observed={})
        elif op in ('act','ai'):
            if op=='ai' and 'trace' in result:
                args=dict(trace=result['trace'])
                observed=play.call(self.process,self.ids,'view',game=self.games[key]['engine_id'],seat=1)
            else:
                observed=result
            self.games[key]['moves'].append((op,args,self.action_proof(observed)))
            self.games[key]['observed'].clear()
        elif op in ('view','decision'):
            self.games[key]['observed'][op,args['seat']]=self.action_proof(result)
        elif op=='end':
            del self.games[key]
        if key and 'game' in result:
            result['game']=key
        return result

    def ai_snapshot(self: 'Table', data: dict[str, Any]) -> 'ai_worker.Snapshot | None':
        """Under the lock: the solo game this advance would move, when a worker can choose for it."""
        key = self.game
        if (self.conceded or self.workers() is None or not isinstance(key, str) or key not in self.games or data.get('op') != 'advance'
                or data.get('token') != self.token or 'lesson' in self.settings):
            return None
        game = self.games[key]
        ask = self.call('decision', game=key, seat=1)
        if ask['kind'] != 'waiting' or ask['decision'] != data.get('decision'):
            return None
        return ai_worker.Snapshot(key=key, setup=dict(game['setup']), moves=list(game['moves']),
                                  decision=ask['decision'], level=self.ai_level())

    def workers(self: 'Table') -> 'list[ai_worker.Worker] | None':
        """The engines that choose this match's computer moves outside the lock."""
        return self.admiral if self.game and self.ai_level() == play.ADMIRAL else self.ai

    def play_learned(self: 'Table', answer: Any, decision: int) -> list[dict[str, Any]]:
        """Play the Rust server's answer at the level Admiral. This table's engine checks it. One it refuses changes
        nothing, and the refusal never reaches the player: its text can name a card of the computer's hand."""
        assert self.game is not None and self.admiral is not None
        fits = (isinstance(answer, dict) and set(answer) == {'seat', 'decision', 'answer'} and answer['seat'] == 2
                and answer['decision'] == decision and isinstance(answer['answer'], dict))
        try:
            if not fits:
                raise ValueError('not an answer to this decision')
            self.call('act', game=self.game, **answer)
        except (RuntimeError, ValueError):
            if self.process.poll() is not None:
                raise  # this table's own engine ended: that is not the answer's fault
            ai_worker.forget(self.admiral, self.game)
            raise ValueError(NO_ANSWER) from None
        return [answer]

    def ai_level(self) -> str:
        """The engine AI level: the Guided First Game keeps the opponent its scripted moves were recorded against."""
        if self.settings.get('mode') == 'guided':
            return 'lesson'
        level = self.settings['level']
        style = self.settings.get('style')
        return f'{level}:{style}' if style else level

    def think(self: 'Table', data: dict[str, Any], host: 'host_store.Store | None' = None) -> dict[str, Any] | None:
        """An advance's computer move, chosen by a worker while the lock is free; None leaves the choice to step."""
        if (self.ai is None and self.admiral is None) or data.get('op') != 'advance':
            return None
        try:
            with self.lock:
                snap = host.ai_snapshot(data) if host else self.ai_snapshot(data)
        except (RuntimeError, ValueError, KeyError, OSError):
            return None  # the request itself reports the problem when it runs
        if not snap:
            return None
        if snap['level'] == play.ADMIRAL:
            # No other engine knows this level, so one that failed over a decision is started again and asked once more.
            ask = lambda: ai_worker.think(self.admiral, snap, ai_worker.ADMIRAL_LIMIT) if self.admiral else None
            return ask() or ask()
        return ai_worker.think(self.ai, snap) if self.ai else None

    def deck_spec(self: 'Table', deck: Any) -> str | dict[str, Any]:
        """Bound client input before the engine expands copy counts."""
        if isinstance(deck, str) and deck in ('ST-01', 'ST-02'):
            return deck
        if isinstance(deck, dict):
            lead, rows = deck.get('leader'), deck.get('cards')
            if ((lead is None or isinstance(lead, str) and lead in self.library)
                    and isinstance(rows, list) and len(rows) <= 50
                    and all(isinstance(r, list) and len(r) == 2 and isinstance(r[0], str)
                            and r[0] in self.library and type(r[1]) is int and 1 <= r[1] <= 50 for r in rows)
                    and sum(r[1] for r in rows) <= 50):
                return dict(leader=lead, cards=rows)
        raise ValueError('Choose a starter or a deck of up to 50 known cards.')

    def owned_verdict(self: 'Table', spec: Any, mode: str, owner: str | None) -> dict[str, Any]:
        """The format verdict, plus the cards a captain must still collect on a private host. Events and lessons are exempt."""
        result = formats.verdict(self, spec, mode)
        problem = self.ownership(owner, spec) if self.ownership and mode != 'guided' and mode not in formats.RUNS else None
        if problem:
            result = dict(result, legal=False, problems=[*result['problems'], problem])
        return result

    def start(self: 'Table', data: dict[str, Any], replay: bool = False, judged: bool = True) -> None:
        """A new solo match. A replayed save was checked when it began, so only a new match is checked for ownership.
        judged is off for a recording from another season, whose decks today's restrictions say nothing about."""
        mode = data.get('mode','bot')
        if mode not in formats.MODES:
            raise ValueError('Unknown format.')
        if mode=='guided':
            data=formats.lesson_match(data.get('lesson'))
        deck = self.deck_spec(data.get('deck', 'ST-01'))
        first = data.get('first', 'you')
        level = data.get('level', 'fast')
        style = data.get('style', '')
        if style not in ('', 'pressure', 'control', 'guard') or (style and mode!='bot') or (level in ('deckhand','sailor','mate','rookie') and mode!='bot'):
            raise ValueError('Choose a valid Bot Match rival and difficulty.')
        if level==play.ADMIRAL:
            if style:
                raise ValueError('Rivals do not play as Admiral. Choose Classic AI for that level.')
            if self.admiral is None and not replay:
                raise ValueError('The Admiral is not available on this table. Choose another level.')
        seed = data.get('seed')
        if seed is None:
            # 53 bits: the card ids are shuffled from the seed, and 31 bits could be searched for from them. The page
            # shows the seed after the match, so it stays a number a browser holds exactly.
            seed = random.SystemRandom().randrange(1, 2**53)
        if (first not in ('you', 'ai', 'roll')
                or level not in ('deckhand', 'sailor', 'mate', 'rookie', 'fast', 'full', play.ADMIRAL) or type(seed) is not int or not 0 <= seed < 2**53):
            raise ValueError('Invalid match settings.')
        opponent = self.deck_spec(data.get('opponent', 'ST-01' if deck == 'ST-02' else 'ST-02'))
        if mode=='draft':
            deck,opponent=formats.draft(self,data.get('draft'),launch=True)
        elif mode==pools.MODE:
            deck,opponent=pools.launch(self,data.get('pool'))
        else:
            # The computer's deck is never held to what the captain owns.
            for seat,candidate in enumerate((deck,opponent) if judged else ()):
                check=(self.owned_verdict(candidate,mode,data.get('_captain')) if seat==0 and not replay
                       else formats.verdict(self,candidate,mode))
                if not check['legal']:
                    raise ValueError(' '.join(p['message'] for p in check['problems']))
        # The browser gets the records of the player's own deck, and of other cards as the table shows them (step).
        own = next(d for d in self.starters if d['id'] == deck) if isinstance(deck, str) else deck
        numbers = {own['leader'], *(n for n, _ in own['cards'])}
        # The computer's seat is sealed: its hidden cards never decide whether it is asked (engine/PROTOCOL.md 5), so the
        # player cannot read them from the pace of the game. The Guided First Game replays a recorded line, and a save
        # made before sealing replays as it was played.
        sealed = mode != 'guided' and (not replay or bool(data.get('sealed')))
        game = self.call('start', decks=[deck, opponent], check_decks=False, seed=seed, seats=['human', 'ai'],
                         first={'you': 1, 'ai': 2, 'roll': None}[first], **({'sealed': [2]} if sealed else {}))['game']
        if self.game:
            self.call('end', game=self.game)
        self.cards: dict[str, dict[str, Any]] = {n: self.library[n] for n in numbers}
        self.game = game
        self.token = secrets.token_hex(12)
        self.settings: dict[str, Any] = dict(deck=deck, opponent=opponent, first=first, level=level, seed=seed, mode=mode)
        if style:
            self.settings['style']=style
        if sealed:
            self.settings['sealed']=True
        if mode in formats.RUNS:
            self.settings[mode]=data[mode]
        if mode=='guided' and data.get('lesson'):
            self.settings['lesson']=data['lesson']
        self.moves=[]
        self.conceded=False
        self.takebacks=0
        self.lesson_step=0
        self.ai_turns: dict[str, list[dict[str, Any]]] = {}
        self.history: list[str] = []
        self.names = {}
        self.board = None
        self.seq = 0
        if 'lesson' in self.settings:
            self.begin_lesson(formats.LESSONS[self.settings['lesson']]['line'])

    def begin_lesson(self: 'Table', line: list[Any]) -> None:
        """Play a guided game of the course up to its first step. The battle log then opens with the turn it begins in."""
        for at,choice in enumerate(itertools.takewhile(lambda entry: type(entry) is int, line)):
            waits = self.call('decision', game=self.game, seat=1)['kind']=='waiting'
            self.call('act', game=self.game, seat=2 if waits else 1, decision=at, choice=choice)
        if isinstance(line[0],dict):
            return
        seen = self.call('events', game=self.game, seat=1, since=0)['events']
        self.seq = max(e['seq'] for e in seen if e['kind']=='turn_started')-1
        self.board = play.board_of(self.call('view', game=self.game, seat=1))

    def script(self: 'Table', decision: int) -> Any:
        """What the line of this guided game of the course holds for a decision: a step, the computer's choice, or None at its end.
        Every decision of a match has its place in the line, so the engine's own count finds it."""
        line = formats.LESSONS[self.settings['lesson']]['line']
        return line[decision] if decision<len(line) else None

    def scripted(self: 'Table', decision: int) -> dict[str, Any]:
        """The computer's choice at this decision of a guided game, as the trace of a computer move would name it."""
        ask = self.call('decision', game=self.game, seat=2)
        answer = {k: v for k, v in ask['choices'][self.script(decision)].items() if k != 'n'}
        return dict(seat=2, decision=decision, answer=answer)

    def taught(self: 'Table', view: dict[str, Any]) -> bool:
        """Whether a guided game of the course has made its point before the match itself was won."""
        return 'lesson' in self.settings and not view['result'] and self.script(view['decision']) is None

    def seat_view(self: 'Table') -> dict[str, Any]:
        """The player's view of the match, with the end a concession or a finished lesson gives it."""
        view = self.call('view', game=self.game, seat=1)
        return conceded_view(view) if self.conceded else taught_view(view) if self.taught(view) else view

    def marked(self: 'Table', decision: int) -> int:
        """The one choice a guided game marks at this decision."""
        return self.script(decision)['n'] if 'lesson' in self.settings else formats.RULES['lesson'][self.lesson_step]

    def told(self: 'Table', view: dict[str, Any]) -> dict[str, Any]:
        """What the page shows of a guided game of the course: its name, how far it is, and the words of this step or of its end."""
        key = self.settings['lesson']
        game, entry = formats.LESSONS[key], self.script(view['decision'])
        words = dict(end=game['end']) if view['result'] and not self.conceded else dict(say=entry['say']) if isinstance(entry,dict) else {}
        return dict(id=key, title=game['title'], step=self.lesson_step+1, steps=len(formats.lesson_steps(key)), **words)

    def binding(self: 'Table') -> bool:
        """An event match and a ranked one are settled once: while such a match is open no other takes its place, or a losing one could be left
        for a fresh one. A match at the level Admiral where that level is gone cannot be finished, so it holds nobody."""
        mode = self.settings['mode']
        return (mode in formats.RUNS or mode.endswith('_ranked')) and (self.ai_level() != play.ADMIRAL or self.admiral is not None)

    def shown_settings(self: 'Table', over: bool) -> dict[str, Any]:
        """The settings the browser gets. The seed and the computer's deck list go only once the match is over: the
        history's Seed line and Replay button, Rematch and Next rival read them then. Before that, whoever holds the
        seed could work out every deck order, and the list tells what the computer can still draw."""
        return self.settings if over else {k: v for k, v in self.settings.items() if k not in ('seed', 'opponent')}

    @staticmethod
    def fingerprint(state: dict[str, Any]) -> str:
        # Game ids are assigned per process. Everything else must replay exactly.
        stable = [{k:v for k,v in state[part].items() if k!='game'} for part in ('view','ask')]
        return hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()

    def restore(self: 'Table') -> dict[str, Any]:
        saved=json.loads(self.checkpoint.read_text())
        if (saved['schema'] not in (1,2) or not isinstance(saved['moves'],list) or len(saved['moves'])>10000
                or not isinstance(saved['token'],str) or len(saved['token'])!=24):
            raise ValueError('Unrecognized match save')
        recorded=saved.get('ai_turns',{})
        if not isinstance(recorded,dict) or not all(isinstance(turn,list) for turn in recorded.values()):
            raise ValueError('Invalid AI history')
        self.start(saved['settings'],replay=True)
        self.token=saved['token']
        self.takebacks=int(saved.get('takebacks',0))
        state=self.step(dict(op='state'))
        # Replay each recorded computer decision in the step it was taken, then the player's next move.
        for index in range(len(saved['moves'])+1):
            for move in recorded.get(str(index),[]):
                state=self.step(dict(op='advance',token=self.token,decision=state['ask']['decision']),move)
            # A schema 1 save always ended on the player's turn. Its oldest form had no AI record.
            while saved['schema']==1 and state['ask']['kind']=='waiting' and not state['view']['result']:
                state=self.step(dict(op='advance',token=self.token,decision=state['ask']['decision']))
            if index==len(saved['moves']):
                break
            if state['view']['result']:
                raise ValueError('Match ended before final move')
            choice=saved['moves'][index]
            move={'answer':choice} if isinstance(choice,dict) else {'choice':choice}
            state=self.step(dict(op='move',token=self.token,decision=state['ask']['decision'],**move))
        if saved.get('conceded'):
            state=self.step(dict(op='concede',token=self.token))
        older=older_form(state['ask'])
        if self.fingerprint(state)!=saved['fingerprint'] and (
                older is None or self.fingerprint(dict(state,ask=older))!=saved['fingerprint']):
            raise ValueError('The engine replay differs from the saved table')
        self.moves=saved['moves']
        self.finished=bool(state['view']['result'])
        self.recovery='restored'
        return dict(state,events=[])

    def update(self: 'Table', data: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            op=data.get('op')
            if op in ('check','draft','pool'):
                return self.step(data)
            if self.checkpoint and op=='state' and not self.game and self.checkpoint.exists():
                try:
                    return self.restore()
                except play.Closing:
                    raise  # the app quit in the middle: nothing is wrong with the save
                except (KeyError,ValueError,TypeError,RuntimeError,OSError,IndexError,AttributeError):
                    if self.game:
                        self.call('end',game=self.game)
                        self.game=None
                    # Quarantine a failed save before any new game can overwrite it.
                    self.checkpoint.rename(self.checkpoint.with_suffix('.'+secrets.token_hex(8)+'.unreadable'))
                    self.recovery='incompatible'
            result=self.step(data)
            self.finished=bool(result['view']['result'])
            if op=='move':
                self.moves.append(data.get('answer',data.get('choice')))
            if self.checkpoint and op in ('move','new','advance','concede','takeback'):
                try:
                    operations.publish(dict(schema=2,token=self.token,settings=self.settings,
                                       moves=self.moves,ai_turns=self.ai_turns,conceded=self.conceded,takebacks=self.takebacks,
                                       fingerprint=self.fingerprint(result)),self.checkpoint)
                    self.recovery='saved'
                except OSError:
                    self.recovery='save failed'
            if self.recovery in ('save failed','incompatible'):
                result['saveWarning']=self.recovery
            return result

    def step(self: 'Table', data: dict[str, Any], recorded: dict[str, Any] | None = None) -> dict[str, Any]:
        """One table command. `advance` makes one computer decision, or replays `recorded` from a save. `concede` ends the
        match as the player's loss, whoever is deciding. `takeback` puts the player before the last question they answered."""
        op = data.get('op')
        if op == 'check':
            return self.owned_verdict(self.deck_spec(data.get('deck')),data.get('mode','extra'),data.get('_captain'))
        if op=='draft':
            return formats.draft(self,data.get('draft'))
        if op=='pool':
            return pools.state(self,data.get('pool'),bool(data.get('build')))
        if op not in ('state', 'new', 'move', 'advance', 'concede', 'takeback'):
            raise ValueError('Unknown table command.')
        before = self.seat_view() if op != 'state' and self.game else None
        # A concession names the match, not a decision: the computer may have moved on since the page last heard.
        if op != 'state' and (not before or data.get('token') != self.token
                              or (op != 'concede' and data.get('decision') != before['decision'])):
            raise ValueError('The table changed in another tab. Refresh to resume.')
        if op in ('move', 'advance', 'takeback') and before and (self.conceded or before['result'] and before['result']['reason']=='lesson'):
            raise ValueError('The match has ended.')
        if op == 'new' and before and not before['result'] and self.binding():
            raise ValueError(UNSETTLED)
        if before and self.seq and self.board is None:  # a host restored this match without its board
            self.board = play.board_of(before)
        if op == 'new' or not self.game:
            self.start(data if op == 'new' else {})
        if op == 'concede' and before and not before['result']:  # a match already over keeps the result it has
            self.conceded = True
        if op == 'takeback':
            replays.take_back(self)
        if op == 'move':
            move=play.move_args(data)
            if self.settings['mode']=='guided' and move.get('choice')!=self.marked(data['decision']):
                raise ValueError('Follow the marked lesson move.')
            self.call('act', game=self.game, seat=1, decision=data['decision'],**move)
            self.lesson_step+=1
        if op == 'advance':
            if self.call('decision', game=self.game, seat=1)['kind'] != 'waiting':
                raise ValueError('It is your turn. Refresh to resume.')
            fresh = recorded is None
            if fresh and 'lesson' in self.settings:
                recorded = self.scripted(data['decision'])
            elif fresh:
                recorded = data.get('_ai')  # chosen by a worker outside the lock; checked like a saved move
            learned = fresh and self.ai_level()==play.ADMIRAL
            if learned and recorded is None:
                raise ValueError(NO_ANSWER if self.admiral else
                                 'The Admiral is not available on this table. Your match is kept; you can start a new one at another level.')
            if learned:
                made=self.play_learned(recorded,data['decision'])
            elif recorded is None:
                made=self.call('ai',game=self.game,repeat=False,level=self.ai_level(),capture=True)['trace']
            elif (not isinstance(recorded,dict) or set(recorded)!={'seat','decision','answer'}
                  or recorded['seat']!=2):
                raise ValueError('Invalid AI seat')
            else:
                try:
                    self.call('act',game=self.game,**recorded)
                    made=[recorded]
                except RuntimeError:
                    if not fresh or not self.ai or not self.game or self.process.poll() is not None:
                        raise
                    # A worker's move this table does not take must not stop the match: the table's own engine chooses.
                    ai_worker.forget(self.ai,self.game)
                    made=self.call('ai',game=self.game,repeat=False,level=self.ai_level(),capture=True)['trace']
            self.ai_turns.setdefault(str(self.lesson_step),[]).extend(made)
        ask = self.call('decision', game=self.game, seat=1)
        view = self.seat_view()
        # Given up, or a guided game that has made its point: the engine's match is left where it stands.
        left = bool(view['result']) and ask['kind']!='game_over'
        # The page asks once before a turn ends with nothing done in it. The Guided First Game marks its own moves.
        told = self.call('events', game=self.game, seat=1, since=0)['events']
        idle = self.settings['mode']!='guided' and ask['kind']=='main' and play.untouched(ask, told)
        seen_hand = play.seen_hand(told, 1)
        offered = dict(ask)  # every legal choice, also where the lesson marks one
        if self.settings['mode']=='guided' and ask.get('choices') and not left:
            step = self.marked(ask['decision'])
            ask['choices']=[c for c in ask['choices'] if c['n']==step]
            ask['lesson']=self.lesson_step+1
        if left:
            ask = dict(game=ask['game'], kind='game_over', decision=view['decision'], seq=ask['seq'], yours=False,
                       deciding_seat=0, result=view['result'])
        unable = play.unable(view, offered, self.library)
        looked = play.looked_at(ask, told, 1) if ask.get('kind')=='pick_cards' else []
        news = self.call('events', game=self.game, seat=1, since=self.seq)
        self.seq = news['seq']
        for n in play.numbers_in([view, ask, news['events']]) | set(seen_hand):
            if n in self.library and n not in self.cards:
                self.cards[n] = self.library[n]
        names = {i: f"{play.name(self.cards, n)} #{i}" for i, n in play.visible_numbers(view, ask).items()}
        for choice in ask.get('choices', []):
            choice['label'] = play.choice_text(choice, names, self.cards, ask)
        self.names = {**self.names, **names}
        rival = RIVALS.get(self.settings.get('style', ''), 'Computer')
        lines, self.names = play.log_text(news['events'], self.names, self.cards, {1: 'You', 2: rival},
                                          self.board or play.opening_board(view, self.cards))
        self.board = play.board_of(view)
        self.history += [re.sub(r"^(Turn \d+ · .+)'s turn$", r'\1’s turn', line) for line in lines]
        back = replays.offer(self, ask)
        # A match given up, or finished after a move was taken back, pays nothing. A page that keeps its own captain is told
        # so here and has no rule about it.
        unpaid = self.conceded or bool(self.takebacks and view['result'])
        return dict(token=self.token, settings=self.shown_settings(bool(view['result'])), view=view, ask=ask,
                    history=self.history[-150:], cards=self.cards, events=news['events'] if op in ('move','advance') else [],
                    **({'course':self.told(view)} if 'lesson' in self.settings else {}),
                    **({'untouched':True} if idle and not left else {}), **({'looked':looked} if looked else {}),
                    **({'seen_hand':seen_hand} if seen_hand else {}),
                    **({'unable':unable} if unable and not left else {}),
                    **({} if back is None else {'takeback':back}), **({'takebacks':self.takebacks} if self.takebacks else {}),
                    **({'binding':True} if not view['result'] and self.binding() else {}), **({'earned':0} if unpaid else {}))


def offer_admiral(table: Table, workers: ExitStack, log: Any) -> bool:
    """Offer the level Admiral on this table when the Rust server is there and works; otherwise nothing changes."""
    binary = play.admiral_server()
    if binary is None or not play.knows_admiral(binary):
        return False
    closing = threading.Event()

    def end(process: subprocess.Popen) -> None:
        """It keeps nothing of its own, so quitting does not wait for its answer, nor for one started in its place."""
        closing.set()
        process.kill()

    def launch() -> subprocess.Popen:
        """Another engine, ended with the app."""
        if closing.is_set():
            raise OSError('the app is closing')
        process = workers.enter_context(play.open_server(log, binary))
        workers.callback(end, process)
        return process

    table.offer_admiral(launch)
    table.studies['launch'] = launch
    return True


@functools.lru_cache(maxsize=1024)
def packed(body: bytes) -> bytes:
    """A page file or card face, compressed once for all visitors."""
    return gzip.compress(body, 6)


def card_image(root, size, number, record, reading=False):
    """The scan of a card, or a drawn face where there is none. reading: draw the face of the early test, made to be read small."""
    full = root / (number + '.jpg')
    thumb = root / 'thumbs' / full.name
    if size == 'gold' and full.is_file():
        return illustrations.gilded(full.read_bytes()), 'image/svg+xml'
    for path in ((thumb, full) if size == 'thumb' else (full, thumb)):
        if path.is_file():
            return path.read_bytes(), 'image/jpeg'
    return (illustrations.reading(number,record,size=='gold') if reading else illustrations.face(number,record)), 'image/svg+xml'


class TableServer(ThreadingHTTPServer):
    """The server the handlers read: its table, the Host it answers to and, when set, the Origin a POST must carry.
    The values are set by whoever starts the server."""
    table: Table
    authority: str
    origin: str
    stopping = False

    def service_actions(self: 'TableServer') -> None:
        """Called by serve_forever on every pass, in the main thread: leave the loop once a stop was asked for."""
        if self.stopping:
            raise KeyboardInterrupt


def stop_on_signal(server: TableServer) -> None:
    """Ctrl+C and SIGTERM only mark the server stopping; the loop's next pass ends serve_forever."""
    # Raised from the handler, KeyboardInterrupt could land inside Thread.start or a lock and be lost.
    def asked(signum: int, frame: Any) -> None:
        """Record the stop and nothing else."""
        server.stopping = True
    signal.signal(signal.SIGINT, asked)
    signal.signal(signal.SIGTERM, asked)


class Handler(BaseHTTPRequestHandler):
    timeout = 12
    guest = False
    server: TableServer

    def log_message(self, *args):
        pass

    def held_back(self: 'Handler', kinds: list[str], login: str | None = None) -> bool:
        """Count this request on a host open to strangers, by address or for one sign-in name. True when it was answered
        here with a refusal."""
        limits = getattr(self.server, 'limits', None)
        if not limits:
            return False
        visitor = conduct.network(self.headers.get('X-Forwarded-For'))
        if not visitor:
            # Without the address every visitor would share one limit, so a proxy set up wrongly fails at once.
            self.send(b'{"error":"The proxy does not say who is asking (X-Forwarded-For)."}', status=503)
            return True
        wait = limits('login '+login if login else visitor, kinds)
        if wait:
            self.send(json.dumps({'error': f'Too many requests. Try again in {wait} seconds.'}).encode(), status=429)
        return bool(wait)

    def slim(self: 'Handler', body: bytes, mime: str) -> None:
        """An answer of a host open to a crowd: compressed, and not sent again to a browser that still has it."""
        same = self.command == 'GET'
        face = mime in ('image/svg+xml', 'image/jpeg') and self.path.startswith(('/art/', '/thumb/', '/gold/'))
        tag = '"'+hashlib.sha256(body).hexdigest()[:20]+'"' if same else ''
        known = same and self.headers.get('If-None-Match', '').removeprefix('W/') == tag
        small = len(body) > 1024 and mime not in ('image/jpeg', 'image/webp') and 'gzip' in self.headers.get('Accept-Encoding', '')
        if small and not known:
            body = packed(body) if same else gzip.compress(body, 1)
        self.send_response(304 if known else 200)
        for name, value in [('Cache-Control', 'public, max-age=86400' if face else 'no-cache' if same else 'no-store'),
                            *([('ETag', tag)] if same else []), *([('Vary', 'Accept-Encoding')] if same else []),
                            *([('Content-Encoding', 'gzip')] if small and not known else []),
                            # A new version of the page brings its pictures along: a browser keeps those of the old one for a day.
                            *([('Clear-Site-Data', '"cache"')] if self.path == '/' and not known else []),
                            *([] if known else [('Content-Type', mime), ('Content-Length', str(len(body)))])]:
            self.send_header(name, value)
        self.finish_headers(b'' if known else body)

    def send(self, body, mime='application/json', status=200):
        if status == 200 and getattr(self.server, 'limits', None):
            return self.slim(body, mime)
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'public, max-age=86400' if mime == 'image/jpeg' else 'no-store')
        self.finish_headers(body)

    def finish_headers(self: 'Handler', body: bytes) -> None:
        """The headers every answer has, then the answer."""
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):
            # Switching pages can cancel an in-flight thumbnail or poll.
            self.close_connection=True

    def trusted(self: 'Handler', post: bool = False) -> bool:
        """The Host is one of this listener's names, compared without case. A POST's Origin names that same host."""
        host = self.headers.get('Host') or ''
        names = getattr(self.server, 'authorities', None)
        if names is None:
            origin = getattr(self.server, 'origin', f'http://{self.server.authority}')
            return host == self.server.authority and (not post or self.headers.get('Origin') == origin)
        return host.lower() in names and (not post or (self.headers.get('Origin') or '').lower() == 'http://'+host.lower())

    def linked(self: 'Handler', data: dict, result: dict) -> None:
        """Called with the table lock held after a successful profile request. The Mac window adds to it."""

    def in_window(self: 'Handler') -> bool:
        """The request comes from the Mac app's own window. Only the Mac window's handler says so."""
        return False

    def address(self: 'Handler') -> str:
        """The origin this page was loaded from, which a payment provider sends the player back to. trusted() checked it."""
        if getattr(self.server,'authorities',None) is None and getattr(self.server,'origin',None):
            return self.server.origin
        return 'http://'+(self.headers.get('Host') or '')

    def payment_page(self: 'Handler', post: bool) -> bool:
        """The practice checkout and the page a provider returns to, served by the host. False when the path is neither."""
        host=self.server.table.host
        parts=self.path.split('?')[0].split('/')
        if not host or len(parts)!=3 or parts[1] not in ('practice','payment') or not re.fullmatch('[a-z0-9_]{1,64}',parts[2]):
            return False
        if post and (parts[1]!='practice' or self.headers.get('Content-Type')!='application/x-www-form-urlencoded'):
            self.send_error(403)
            return True
        try:
            size=int(self.headers.get('Content-Length','0'))
            action=urllib.parse.parse_qs(self.rfile.read(size).decode()).get('action',[''])[0] if post and 0<size<=200 else None
            with self.server.table.lock:
                page=host.practice(parts[2],action) if parts[1]=='practice' else host.returned(parts[2])
        except LookupError:
            self.send_error(404)
            return True
        except ValueError as error:
            page='<!doctype html><meta charset="utf-8"><p>'+html.escape(str(error))+'</p><p><a href="/#orders">Back to Grandline</a></p>'
        if post:
            self.send_response(303)
            self.send_header('Location',self.path)
            self.send_header('Content-Length','0')
            self.end_headers()
            return True
        self.send(page.encode(),'text/html; charset=utf-8')
        return True

    def replay(self: 'Handler', data: dict[str, Any]) -> dict[str, Any]:
        """Recorded solo matches and problem reports. Records are read under the table's lock; a replay runs without it,
        on an engine of its own, so nobody's match waits for it."""
        table, host, op = self.server.table, self.server.table.host, data.get('op')
        def captain() -> str | None:
            owner = host.profiles.owner(data.get('profileDevice')) if host and data.get('profileDevice') else None
            if self.guest and not owner and op != 'report':
                raise ValueError('Solo play is available in the host app.')
            return owner
        if op == 'report' and host and host.trial:
            with table.lock:
                owner = captain()
                found: dict[str, Any] = {}
                with contextlib.suppress(ValueError, RuntimeError, KeyError, TypeError, OSError):
                    found = host.evidence(owner, data)  # a match that cannot be written down still gets its report
                with host.db:
                    trial.keep(host.db, owner, dict(replays.report(data, table.app, found.get('match')), **found))
            return dict(sent=True)
        # An analysis or a practice position must never take the lock while it runs or look up
        # a practice token as if it were the captain's unfinished game.
        if op in ('example', 'coach', 'explore', 'practice', 'hint', 'cup'):
            with table.lock:
                owner = captain()
                lineup = study.cup_lineup(table, owner, data) if op == 'cup' and data.get('action') == 'begin' else None
            if op == 'cup':
                return study.tournament(table, owner, data, lineup)
            if op == 'example':
                return study.example(table, owner, data.get('exercise'))
            if op == 'practice':
                return study.practice(table, owner, data)
            if op == 'hint':
                return study.hint(table, owner, data)
            return study.analyze(table, owner, data)
        with table.lock:
            owner = captain()
            solo = host.solos.get(owner) if host and owner else None if self.guest else table
            mine = solo if solo and solo.game and solo.token == data.get('token') else None
            if op == 'list':
                return dict(rules=replays.rules(), kept=host.recordings(owner) if host and owner else {})
            if op not in ('record', 'watch', 'report'):
                raise ValueError('Unknown replay request.')
            # The record holds the seed and both decks. A page gets one only when its match is over; a report of a match
            # still going on holds it only where this Mac writes the file itself.
            if mine and not mine.finished and not (op == 'report' and self.in_window()):
                if op != 'report':
                    raise ValueError('The match is still going on.')
                mine = None
            line = data.get('record')
            if line is None and mine:
                record = replays.record_of(mine)
                line = replays.pack(record) if record else None
            elif line is None and host and owner:
                line = host.recording(owner, data.get('token'))
        if op == 'report':
            if line is not None:
                replays.unpack(line)
            return self.keep_report(replays.report_name(), replays.report(data, table.app, line))
        if line is None:
            raise ValueError('This match was not recorded.')
        if op == 'record':
            return dict(record=line, rules=replays.rules(), lasting=True)
        watched = replays.watch(table, line)
        if data.get('study') is True:
            study.offer(table, owner, line, watched)
        return watched

    def keep_report(self: 'Handler', name: str, report: dict[str, Any]) -> dict[str, Any]:
        """A browser downloads its report. The Mac window's handler writes the file instead."""
        return dict(name=name, whole=report['match'] is not None, report=report)

    def do_GET(self):
        if not self.trusted():
            return self.send_error(403)
        if self.server.table.host and self.server.table.host.failed:
            return self.send(b'{"ready":false}',status=503)
        if self.path=='/ready':
            table=self.server.table
            with table.lock:
                try:
                    ok=table.call('hello').get('cards')==len(table.library)
                except (OSError,ValueError,RuntimeError):
                    ok=False
            return self.send(json.dumps(dict(ready=ok)).encode(),status=200 if ok else 503)
        # A shared matchmaking link can preselect a format, and a private table's address carries its code. The page reads both.
        if self.path.startswith(('/?format=','/?code=')):
            self.path='/'
        files: dict[str, tuple[str, str]] = {'/': ('index.html', 'text/html; charset=utf-8'), '/table.css': ('table.css', 'text/css'),
                 '/table.js': ('table.js', 'text/javascript'), '/chart.svg': ('chart.svg', 'image/svg+xml')}
        for name in ('motion.js', 'library.js', 'menus.js', 'interface.css', 'crew.js', 'transfer.js', 'sound.js', 'lobby.js', 'crew.css'):
            files['/' + name] = (name, 'text/css' if name.endswith('.css') else 'text/javascript')
        files['/ports.webp'] = ('ports.webp', 'image/webp')
        for file in ('harbor.js','play.js','play.css','voyage.js','draft.js','pool.js','ops.js','store.js','effects.js','watch.js','study.js','study.css','records.js','keys.js','seas.js','course.js',
                     'islands.js','harborlight.js','arena.js','arena.css','coach.js','coach.css','cup.js','cup.css',
                     'training.js','training.css','draw-odds.js','draw-odds.css','trial.js','trial.css','crossing.js'):
            files['/'+file]=(file,'text/javascript' if file.endswith('.js') else 'text/css')
        if self.path == '/health':
            return self.send(json.dumps(operations.health(self.server.table,ART)).encode())
        if self.payment_page(post=False):
            return None
        if self.path == '/catalog':
            if self.guest:
                self.send(getattr(self.server, 'guest_catalog', self.server.table.guest_catalog))
            else:
                self.send(self.server.table.catalog)
        elif self.path in files:
            file, mime = files[self.path]
            self.send((WEB / file).read_bytes(), mime)
        elif self.path.startswith(('/art/', '/thumb/', '/gold/')):
            _, folder, number = self.path.split('/', 2)
            if number not in self.server.table.library and number not in self.server.table.held and number != 'DON':
                return self.send_error(404)
            self.send(*card_image(ART, folder, number, self.server.table.library.get(number) or self.server.table.held.get(number, {}),
                                  bool(self.server.table.host and self.server.table.host.trial)))
        else:
            self.send_error(404)

    def do_POST(self):
        host=self.server.table.host
        if host and host.failed:
            return self.send(b'{"error":"Storage unavailable. Restart the private host."}',status=503)
        if self.path.startswith('/practice/'):
            # The page is sent with no-referrer, so a browser posts its form with Origin null. The checkout's own random
            # reference in the path is what lets a press through, and only on this host's own names.
            if not self.trusted():
                return self.send_error(403)
            if self.payment_page(post=True):
                return None
        if (self.path not in (('/table','/list','/room','/replay','/profile') if host else ('/table','/list','/room','/replay')) or self.headers.get('Content-Type') != 'application/json'
                or not self.trusted(post=True)):
            return self.send_error(403)
        if self.held_back(['any']):
            return None
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= {'/profile':1048576,'/replay':262144,'/list':131072}.get(self.path,4096):
                raise ValueError('Invalid request length.')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('Expected a table command.')
            # Underscored fields are the server's own (the captain a host identified); a client never supplies them.
            data = {k: v for k, v in data.items() if not k.startswith('_')}
            if (counted:=conduct.kinds(self.path,data)) and self.held_back(counted):
                return None
            if host and host.trial and (closed:=trial.refused(self.path,data)):
                raise ValueError(closed)
            if self.path=='/profile' and host and host.public:
                if data.get('op')=='sign-in' and self.held_back(['login'],conduct.spelled(data.get('login'))):
                    return None
                data=host.seal(data)
            if self.path=='/profile':
                data['_origin']=self.address()
                if self.in_window():
                    data['_window']=True
            # A linked captain's deck check goes to the host too, which knows what that captain owns.
            personal=host and self.path=='/table' and data.get('profileDevice')
            if self.guest and self.path=='/table' and data.get('op')!='check' and not personal:
                return self.send(b'{"error":"Solo play is available in the host app."}',status=403)
            if self.path=='/table' and (move:=self.server.table.think(data, host if personal else None)):
                data['_ai']=move
            if self.path=='/list':
                result=lists.read(self.server.table.library,data)  # it reads the card list alone, so no match waits for it
            elif self.path=='/replay':
                result=self.replay(data)
            elif personal or self.path in ('/room','/profile'):
                with self.server.table.lock:
                    if host:
                        result=host.request(self.path,data)
                        if self.path=='/profile':
                            self.linked(data,result)
                    else:
                        result = self.server.table.rooms.update(data)
            else:
                result = self.server.table.update(data)
        except OSError:
            return self.send(b'{"error":"Local storage or engine unavailable. Please retry."}',status=503)
        except (ValueError, RuntimeError) as error:
            return self.send(json.dumps({'error': str(error)}).encode(), status=400)
        if host and self.path=='/profile' and isinstance(result,dict) and result.get('checkout'):
            # A new cash order goes to its payment desk after the lock is released, so a slow provider holds up no table.
            result=host.checkout(result)
        self.send(json.dumps(result).encode())


class GuestHandler(Handler):
    guest=True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--friend-file', type=Path, help='Persist mutual friend cards for this host')
    parser.add_argument('--https-origin', help='Exact HTTPS origin of a trusted, access-controlled reverse proxy. Binds loopback only.')
    parser.add_argument('--lan-address', help='Opt in to sharing the app at this private IPv4 address on a trusted LAN')
    parser.add_argument('--open', action='store_true', help='Open the table in the browser')
    args = parser.parse_args()
    address = '127.0.0.1'
    if args.https_origin:
        from urllib.parse import urlsplit
        origin=urlsplit(args.https_origin)
        if (args.lan_address or origin.scheme!='https' or not origin.hostname or origin.username is not None
                or args.https_origin!='https://'+origin.netloc or origin.port==0):
            parser.error('Use an HTTPS origin without a path, credentials or --lan-address')
    if args.lan_address:
        import ipaddress
        ip = ipaddress.IPv4Address(args.lan_address)
        if not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
            parser.error('Use a private LAN address.')
        address = str(ip)
    with TableServer((address, args.port), GuestHandler if args.https_origin else Handler) as server:
        server.authority = origin.netloc if args.https_origin else f'{address}:{server.server_port}'
        server.origin = args.https_origin or 'http://'+server.authority
        with tempfile.TemporaryFile() as log, ExitStack() as workers:
            def launch():
                return workers.enter_context(play.open_server(log))
            server.table = Table(launch(),restart=launch,friend_file=args.friend_file)
            server.table.ai = ai_worker.pool(launch)
            offered = offer_admiral(server.table, workers, log)
            stop_on_signal(server)
            print(f'Grandline  {server.origin}/  (Ctrl+C to stop)', flush=True)
            if play.admiral_server() and not offered:
                print('The level Admiral is left out: its Rust server does not start here. Build it again: tools/build_admiral.sh', flush=True)
            if args.open:
                import webbrowser
                webbrowser.open(server.origin+'/')
            try:
                server.serve_forever(poll_interval=.2)
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
