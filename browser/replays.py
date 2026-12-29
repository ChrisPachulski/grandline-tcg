"""Records of solo matches: what one stores, its replay step by step through the rules engine, taking a move back, and problem reports.
A record is the match's settings and every accepted decision in order. The engine works everything else out again.
One made under other rules is shown only where today's engine brings it to the very end it was saved with."""

###############
# Imports and constants
###############

import base64
import copy
import functools
import hashlib
import itertools
import json
import tempfile
import threading
import time
import zlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if __package__:
    from . import formats, play, roster_store
else:
    import formats
    import play
    import roster_store
if TYPE_CHECKING:
    import gui

FORMAT = 'grandline-match'
REPORT = 'grandline-report'
VERSION = 1
KEEP = 100                                                                                    # recordings kept for each captain: the matches that Match history lists
MOST_MOVES = 5000                                                                             # far beyond the longest match; a longer list is not one
MOST_BYTES = 2_000_000                                                                        # what a packed record may unfold to
MOST_WORDS = 4000                                                                             # characters of a report's text
OLDER = 'This match was recorded with older rules, so it cannot be shown again as it was played.'
DAMAGED = 'This recording is damaged or was changed. It does not lead to the position it was saved with.'
WATCHED = ('kind', 'purpose', 'text', 'decision', 'seq', 'yours', 'deciding_seat', 'result')  # a decision without its choices
SETTINGS = ('mode', 'level', 'style')                                                         # what the page needs to name the two sides
PRACTICE = ('bot',)                                                                           # the solo matches in which moves can be taken back: Bot Match, any rival, any level
MATCH = ('game', 'token', 'settings', 'cards', 'lesson_step', 'ai_turns', 'history', 'names', 'board', 'seq')  # what a table knows of the match on it
NO_MOVE = 'No move can be taken back now.'
AS_IT_WAS = 'That move could not be taken back. Your match is as it was.'
ONE_AT_A_TIME = threading.Lock()                                                              # a replay has an engine process of its own; two at once would only slow both


###############
# Records
###############


@functools.cache
def rules() -> str:
    """The cards, engine and season in play: the same test by which a host refuses open games begun on others (Store.version)."""
    return hashlib.sha256((roster_store.identity(roster_store.ACTIVE)+formats.SEASON['id']).encode()).hexdigest()


def outcome(table: 'gui.Table', state: dict[str, Any]) -> str:
    """A digest of how a match stands, for other builds to be held to: the position with its result, the computer's hand and every event of
    the battle log. The engine's own events count, not their words, so a build may word a line of the log differently."""
    log = table.call('events', game=table.game, seat=1, since=0)['events']
    hand = [c['number'] for c in table.call('view', game=table.game, seat=2)['you']['hand']]
    view = {k: v for k, v in state['view'].items() if k != 'game'}
    return hashlib.sha256(json.dumps([view, hand, log], sort_keys=True).encode()).hexdigest()


def decisions(moves: list[tuple[str, dict[str, Any], bytes]]) -> list[list[Any]] | None:
    """A game's accepted decisions as [seat, choice number or answer], or None where the log does not name them all."""
    if any(op == 'ai' and 'trace' not in args for op, args, _ in moves):
        return None
    acts = [act for op, args, _ in moves for act in (args['trace'] if op == 'ai' else [args])]
    return [[act['seat'], act['answer'] if 'answer' in act else act['choice']] for act in acts]


def record_of(table: 'gui.Table') -> dict[str, Any] | None:
    """The record of the table's solo match up to now, or None without one. Call it with the table's lock held."""
    game = table.games.get(table.game) if table.game else None
    moves = decisions(game['moves']) if game else None
    if moves is None:
        return None
    state = table.step(dict(op='state'))
    return dict(format=FORMAT, version=VERSION, rules=rules(), settings=table.settings, moves=moves,
                conceded=table.conceded, proof=table.fingerprint(state), outcome=outcome(table, state))


def pack(record: dict[str, Any]) -> str:
    """A record as one short line of text."""
    return base64.b64encode(zlib.compress(json.dumps(record, separators=(',', ':')).encode(), 9)).decode()


def unpack(line: Any) -> dict[str, Any]:
    """The record in a packed line. ValueError for anything else, and for one made under other rules that does not say how it ended."""
    try:
        unfold = zlib.decompressobj()
        body = unfold.decompress(base64.b64decode(line, validate=True), MOST_BYTES)
        record = json.loads(body) if unfold.eof else None
    except (TypeError, ValueError, zlib.error):
        record = None
    if not isinstance(record, dict) or record.get('format') != FORMAT:
        raise ValueError('This is not a recorded match.')
    if record.get('version') != VERSION or (record.get('rules') != rules() and not isinstance(record.get('outcome'), str)):
        raise ValueError(OLDER)
    moves = record.get('moves')
    if (not isinstance(record.get('settings'), dict) or not isinstance(moves, list) or len(moves) > MOST_MOVES
            or not all(isinstance(m, list) and len(m) == 2 and m[0] in (1, 2) and (type(m[1]) is int or isinstance(m[1], dict))
                       for m in moves)):
        raise ValueError(DAMAGED)
    return record


def watchable(line: str) -> bool:
    """Whether a kept record can be tried here. One made under other rules may still come out differently, and is refused then."""
    try:
        unpack(line)
    except ValueError:
        return False
    return True


###############
# Replay
###############


def seated(table: 'gui.Table', process: Any) -> 'gui.Table':
    """A table of its own over a fresh engine: it shares the card list and nothing of any match."""
    own = copy.copy(table)
    own.process, own.ids, own.restart, own.host = process, itertools.count(), None, None
    own.game = own.token = own.checkpoint = own.ai = own.admiral = own.ownership = None
    own.games, own.names, own.board = {}, {}, None
    return own


def again(own: 'gui.Table', state: dict[str, Any], seat: int, move: Any) -> dict[str, Any]:
    """The next decision of a record, given as it was given then."""
    at = dict(token=own.token, decision=state['ask']['decision'])
    if seat == 2:
        return own.step(dict(at, op='advance'), dict(seat=2, decision=at['decision'], answer=move))
    return own.step(dict(at, op='move', **({'answer': move} if isinstance(move, dict) else {'choice': move})))


def answered(state: dict[str, Any], move: Any, own: 'gui.Table') -> str:
    """The player's own answer in the words its button had."""
    ask = state['ask']
    listed = next((c for c in ask['choices'] if c['n'] == move), None) if isinstance(move, int) else None
    names = {i: f'{play.name(own.cards, n)} #{i}' for i, n in play.visible_numbers(state['view'], ask).items()}
    return listed['label'] if listed else play.choice_text(move, names, own.cards, ask) if isinstance(move, dict) else ''


def shown(own: 'gui.Table', state: dict[str, Any], logged: int, did: str = '') -> dict[str, Any]:
    """One step as the page draws it: this seat's view, the events that led to it and the lines they added to the log."""
    ask = {k: state['ask'][k] for k in WATCHED if k in state['ask']}
    return dict(view=state['view'], ask=ask, events=state['events'], log=own.history[logged:], **({'did': did} if did else {}))


def steps(own: 'gui.Table', record: dict[str, Any]) -> list[dict[str, Any]]:
    """Every position of a recorded match from the player's seat, with the computer's hand beside it once a match is over."""
    older = record['rules'] != rules()
    own.start(record['settings'], replay=True, judged=not older)  # its decks were legal in their own season
    state = own.step(dict(op='state'))
    rival = lambda: [c['number'] for c in own.call('view', game=own.game, seat=2)['you']['hand']]
    frames, hands = [shown(own, state, 0)], [rival()]
    # A guided game of the course begins in the middle of its match: what came before its first step is played already.
    turns = [*record['moves'][state['ask']['decision']:], *([[0, None]] if record['conceded'] else [])]
    for seat, move in turns:
        logged, did = len(own.history), 'Concede' if not seat else answered(state, move, own) if seat == 1 else ''
        state = again(own, state, seat, move) if seat else own.step(dict(op='concede', token=own.token))
        frames.append(shown(own, state, logged, did))
        hands.append(rival())
    # The proof covers the words of the last decision as well, which another build may put differently.
    if (not older and own.fingerprint(state) != record['proof']) or ('outcome' in record and outcome(own, state) != record['outcome']):
        raise ValueError(DAMAGED)
    # While a match goes on the computer's hand is still at stake, also in a report made in the middle of it.
    return [dict(f, rival=hand) for f, hand in zip(frames, hands)] if state['view']['result'] else frames


def isolated(table: 'gui.Table', work: Callable[['gui.Table'], dict[str, Any]], *, learned: bool = False) -> dict[str, Any]:
    """Run a read-only task on a disposable engine. Try the fast local server first. A failed replay,
    including one whose result disagrees with the recording, is checked by the reference engine."""
    binary = play.admiral_server() if table.admiral else None
    if binary:
        try:
            with tempfile.TemporaryFile() as log, play.open_server(log, binary) as process:
                stop = threading.Timer(60, process.kill)
                stop.daemon = True
                stop.start()
                try:
                    return work(seated(table, process))
                finally:
                    stop.cancel()
        except play.Closing:
            raise
        except (ValueError, OSError, RuntimeError, KeyError, TypeError, IndexError, AttributeError):
            if learned:
                raise
    if learned:
        raise ValueError('Admiral is not available.')
    if table.restart is None:
        raise ValueError('This table cannot show a recorded match.')
    with table.restart() as process:
        return work(seated(table, process))


def watch(table: 'gui.Table', line: Any) -> dict[str, Any]:
    """A packed record as the page plays it. It uses an engine of its own, so call it without the table's lock."""
    record = unpack(line)

    def verify(own: 'gui.Table') -> dict[str, Any]:
        try:
            frames = steps(own, record)
        except play.Closing:
            raise
        except (ValueError, RuntimeError, KeyError, TypeError, IndexError, AttributeError) as error:
            raise ValueError(DAMAGED if record['rules'] == rules() else OLDER) from error
        seen = {*own.cards, *(n for f in frames for n in f.get('rival', []))}
        return dict(frames=frames, cards={n: table.library[n] for n in seen if n in table.library},
                    settings={k: own.settings[k] for k in SETTINGS if k in own.settings})

    with ONE_AT_A_TIME:
        return isolated(table, verify)


###############
# Taking a move back
###############


def line_before(table: 'gui.Table') -> list[list[Any]] | None:
    """The match's decisions up to the last one the player gave, which is left out. None while they gave none."""
    game = table.games.get(table.game) if table.game else None
    moves = (decisions(game['moves']) if game else None) or []
    given = [at for at, (seat, _) in enumerate(moves) if seat == 1]
    return moves[:given[-1]] if given else None


def offer(table: 'gui.Table', ask: dict[str, Any]) -> bool | None:
    """Whether the player can take a move back now, or None where they never can: only an open practice match lets them."""
    if table.settings['mode'] not in PRACTICE or table.conceded or ask['kind'] == 'game_over':
        return None
    return ask['kind'] != 'waiting' and line_before(table) is not None


def take_back(table: 'gui.Table') -> None:
    """Put the table back to the question the player answered last, by playing the record again up to it. It is played in a
    game beside the match, which goes on as it is if anything fails. The new token refuses every command meant for the line left."""
    line, left = line_before(table), table.game
    if line is None or not offer(table, table.call('decision', game=left, seat=1)):
        raise ValueError(NO_MOVE)
    own = copy.copy(table)
    own.call, own.game = table.call, None
    try:
        own.start(table.settings, replay=True, judged=False)  # its decks were legal when it began
        state = own.step(dict(op='state'))
        for seat, move in line:
            state = again(own, state, seat, move)
    except play.Closing:
        raise
    except (ValueError, RuntimeError, KeyError, TypeError, IndexError, AttributeError) as error:
        if own.game:
            table.call('end', game=own.game)
        raise ValueError(AS_IT_WAS) from error  # the engine's own words can name a card the player may not see
    vars(table).update({k: getattr(own, k) for k in MATCH}, moves=[move for seat, move in line if seat == 1],
                       takebacks=table.takebacks + 1)
    table.call('end', game=left)


###############
# Problem reports
###############


def screen(data: Any) -> dict[str, Any]:
    """The window a problem was seen in: its size, its screen of the app and the table's own settings, and nothing else."""
    data = data if isinstance(data, dict) else {}
    sizes = {k: data[k] for k in ('width', 'height', 'scale') if isinstance(data.get(k), (int, float))}
    words = {k: data[k][:40] for k in ('page', 'view', 'moves', 'motion', 'water') if isinstance(data.get(k), str)}
    return {**sizes, **words}


def report(data: dict[str, Any], app: str, line: str | None) -> dict[str, Any]:
    """A problem report: the player's words, the versions in play, what the page showed, and the match itself when given."""
    text, log, view, step = data.get('text'), data.get('log'), data.get('view'), data.get('step')
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Write what went wrong first.')
    return dict(format=REPORT, version=VERSION, made=time.strftime('%Y-%m-%d %H:%M %Z'), text=text.strip()[:MOST_WORDS], app=app,
                rules=rules(), window=screen(data.get('window')), match=line, step=step if type(step) is int and step >= 0 else None,
                log=[one for one in log if isinstance(one, str)] if isinstance(log, list) else [],
                view=view if isinstance(view, dict) else None)


def report_name() -> str:
    """The name of a report made now."""
    return time.strftime('Grandline report %Y-%m-%d %H.%M.%S.json')
