"""Private practice without touching a live table or a captain's progress.

Rehearsal starts only when watch has verified the entire recording. The Harbor Cup starts fresh, validated
Bot Matches in the same isolated workspace, without time travel. Each ticket has a separate game
on one lazy, private engine. The original actions stay on the server. A fresh answer comes from the normal computer
player, never from the recording. No practice action uses the live game's update path.
"""

import copy
import itertools
import json
import math
import os
import secrets
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict

if __package__:
    from . import ai_worker, formats, play, replays
else:
    import ai_worker
    import formats
    import play
    import replays
if TYPE_CHECKING:
    import gui

LIMIT = 12              # bounded even if the page closes without saying goodbye
LIFETIME = 2 * 60 * 60  # seconds since the last use
EXPIRED = 'Reopen the replay to practice this match.'
STALE = 'This practice position has changed. Return to the replay and try again.'
NOT_YOURS = 'Choose a step where you had a decision to make.'
NO_REVIEW = 'Admiral could not review this match. You can still try your own moves.'
NO_ATTACK = 'Choose one of your recorded attacks.'
ANALYSIS = threading.Lock()                     # never block the live table or a practice turn with analysis
FORECASTS = threading.BoundedSemaphore(2)


class Session(TypedDict):
    owner: str | None
    used: float
    line: str
    steps: dict[int, int]
    positions: dict[int, bytes]
    attacks: dict[int, tuple[int, int]]
    review: bool
    report: dict[str, Any] | None
    trials: dict[int, dict[str, Any]]
    game: 'gui.Table | None'
    anchor: int
    moves: list[str]
    cup: NotRequired[dict[str, Any]]


class Desk(TypedDict):
    lock: threading.Lock
    sessions: dict[str, Session]
    engine: 'gui.Table | None'
    launch: Callable[[], subprocess.Popen] | None


def workspace() -> Desk:
    return Desk(lock=threading.Lock(), sessions={}, engine=None, launch=None)


def discard(session: Session) -> None:
    own = session['game']
    if own and own.game:
        own.call('end', game=own.game)
    session.update(game=None, moves=[], anchor=0)


def expire(desk: Desk) -> None:
    """Drop idle sessions first. Insertion order is recency under the desk lock."""
    sessions = desk['sessions']
    while sessions:
        first = next(iter(sessions))
        if len(sessions) <= LIMIT and sessions[first]['used'] + LIFETIME > time.monotonic():
            break
        discard(sessions.pop(first))


def offer(table: 'gui.Table', owner: str | None, line: str, watched: dict[str, Any]) -> None:
    """Called only after a successful replay. Older watch requests get their ordinary reply, without any ticket."""
    frames = watched['frames']
    if watched['settings']['mode'] == 'guided' or not frames[-1]['view']['result']:
        return
    steps = {f['ask']['decision']: f['view']['turn'] for f in frames if f['ask']['yours'] and not f['view']['result']}
    if not steps:
        return
    ticket = secrets.token_urlsafe(24)
    desk = table.studies
    # The attack belongs to the decision *before* the frame where it was declared.
    attacks = {before['ask']['decision']: (e['attacker'], e['target'])
               for before, after in zip(frames, frames[1:]) if before['ask']['kind'] == 'main' and before['ask']['yours']
               for e in after['events'] if e['kind'] == 'attack_declared' and e['seat'] == 1 and e['attacker'] and e['target']}
    review = bool(table.admiral) and frames[-1]['view']['result']['reason'] != 'concession'
    positions = {f['ask']['decision']: table.action_proof(f['view']) for f in frames if f['ask']['decision'] in steps}
    with desk['lock']:
        desk['sessions'][ticket] = Session(owner=owner, used=time.monotonic(), line=line, steps=steps, game=None, anchor=0,
                                            moves=[], review=review, report=None, attacks=attacks, positions=positions, trials={})
        expire(desk)
    watched['study'] = dict(ticket=ticket, review=review, attacks=list(attacks))


def find(desk: Desk, owner: str | None, key: Any) -> Session:
    expire(desk)
    sessions = desk['sessions']
    if not isinstance(key, str) or key not in sessions or sessions[key]['owner'] != owner:
        raise ValueError(EXPIRED)
    item = sessions.pop(key)
    item['used'] = time.monotonic()
    sessions[key] = item
    return item


def accelerated(table: 'gui.Table') -> subprocess.Popen | None:
    """Use the already verified binary on the private desk. The host owns the process and its lifetime."""
    launch = table.studies['launch']
    if not launch or not table.admiral or not play.admiral_server():
        return None
    try:
        process = launch()
    except (OSError, RuntimeError):
        return None
    timer = threading.Timer(play.ADMIRAL_START, process.kill)
    timer.daemon = True
    timer.start()
    try:
        hello = play.call(process, itertools.count(1), 'hello')
        if hello['protocol'] == 1 and hello['cards'] == len(table.library) and play.ADMIRAL in hello['ai_levels']:
            return process
    except play.Closing:
        raise
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, AttributeError):
        pass
    finally:
        timer.cancel()
    if process.poll() is None:
        process.kill()
    return None


def separate(table: 'gui.Table') -> 'gui.Table':
    """Like Store.personal_table, share immutable resources and dispatch, here on a separate process and game registry."""
    engine = table.studies['engine']
    if engine is None:
        if table.restart is None:
            raise ValueError(EXPIRED)
        # A failed native worker is recovered by the normal game server, which replays every accepted
        # move and checks the stored proofs before it can be used for another practice decision.
        engine = replays.seated(table, accelerated(table) or table.restart())
        engine.restart = table.restart
        engine.lock = threading.Lock()
        # The Admiral workers also answer live matches. Their mirror keys must never collide.
        engine.next_game = itertools.count(-1, -1)
        engine.admiral = table.admiral
        table.studies['engine'] = engine
    own = copy.copy(engine)
    own.call = engine.call
    return own


def restore(table: 'gui.Table', item: Session, step: int, undo: bool, boost: Any = 0) -> dict[str, Any]:
    """A move back never crosses the chosen step. Build the replacement first, so failure leaves the position playable."""
    if type(step) is not int or step not in item['steps']:
        raise ValueError(NOT_YOURS)
    if type(boost) is not int or not 0 <= boost <= 10 or boost and step not in item['attacks']:
        raise ValueError(NO_ATTACK)
    record = replays.unpack(item['line'])
    moves = record['moves'][:step]
    labels: list[str] = []
    if undo:
        current = item['game']
        prior = replays.line_before(current) if current and item['moves'] else None
        if prior is None or len(prior) < step:
            raise ValueError('You are already at the start of this practice.')
        moves, labels = prior, item['moves'][:-1]
    own = separate(table)
    settings = record['settings']
    if settings['level'] == play.ADMIRAL and not own.admiral:
        settings = dict(settings, level='full')
    try:
        own.start(settings, replay=True, judged=False)
        state = own.step(dict(op='state'))
        for seat, choice in moves:
            state = replays.again(own, state, seat, choice)
        if len(moves) == step and own.action_proof(state['view']) != item['positions'][step]:
            raise ValueError(replays.DAMAGED)
        if boost:
            state = give(own, state, item['attacks'][step], boost, labels)
        if not state['ask']['yours'] or state['view']['result']:
            raise ValueError(NOT_YOURS)
    except play.Closing:
        raise
    except (RuntimeError, ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
        if own.game:
            own.call('end', game=own.game)
        raise ValueError('That decision could not be restored. Your match is unchanged.') from error
    discard(item)
    item.update(game=own, anchor=step, moves=labels)
    return dict(state, events=[])


###############
# Three fresh matches, played only on the private practice engine
###############


def cup_clock() -> float:
    return time.monotonic()


def cup_lineup(table: 'gui.Table', owner: str | None, data: dict[str, Any]) -> dict[str, Any]:
    """The only entry. Validate the user's constructed deck and all three named lists under the live lock."""
    chosen = table.deck_spec(data.get('deck'))
    verdict = table.owned_verdict(chosen, 'bot', owner)
    if not verdict['legal']:
        raise ValueError(' '.join(problem['message'] for problem in verdict['problems']))
    shelf = {d['id']: d for d in formats.PLACED}
    opponents, level = data.get('opponents'), data.get('level')
    if (not isinstance(opponents, list) or len(opponents) != 3 or
            not all(isinstance(n, str) and n in shelf for n in opponents) or len(set(opponents)) != 3):
        raise ValueError('Choose three different tournament lists.')
    rivals = [table.deck_spec(shelf[n]) for n in opponents]
    if any(not formats.verdict(table, deck, 'bot')['legal'] for deck in rivals):
        raise ValueError('One of the tournament lists is unavailable in these rules.')
    if level not in ('fast', 'full', 'admiral') or (level == play.ADMIRAL and not table.admiral):
        raise ValueError('Choose a computer level available on this table.')
    minutes, assisted = data.get('minutes'), data.get('assisted', False)
    if type(minutes) is not int or minutes not in (0, 10, 25, 35) or type(assisted) is not bool:
        raise ValueError('Choose a round length and coach setting.')
    return dict(deck=chosen, leader=verdict['leader'], opponents=[shelf[n]['leader'] for n in opponents],
                rivals=rivals, level=level, minutes=minutes, assisted=assisted, round=0, results=[], records=[])


def cup_deal(table: 'gui.Table', item: Session, cup: dict[str, Any]) -> None:
    own = separate(table)
    try:
        own.start(dict(deck=cup['deck'], opponent=cup['rivals'][cup['round']], mode='bot', first='roll', level=cup['level']))
    except Exception:
        if own.game:
            own.call('end', game=own.game)
        raise
    discard(item)
    item['game'] = own
    cup['round'] += 1
    cup['started'] = cup_clock()
    cup['deadline'] = cup['started'] + cup['minutes'] * 60 if cup['minutes'] else None


def cup_overdue(cup: dict[str, Any]) -> bool:
    return bool(len(cup['results']) < cup['round'] and cup['deadline'] is not None and cup_clock() >= cup['deadline'])


def cup_result(cup: dict[str, Any], own: 'gui.Table | None', state: dict[str, Any], timed_out: bool) -> None:
    result = state['view']['result']
    if own is None or not result or len(cup['results']) == cup['round']:
        return
    # Ended games only. The recording is returned on a separate, owner-checked request.
    record = replays.record_of(own)
    cup['records'].append(replays.pack(record) if record else None)
    cup['results'].append(dict(winner=result['winner'], draw=result['draw'], turn=state['view']['turn'],
                               reason='time' if timed_out else result['reason'], replay=bool(record),
                               seconds=max(0, int(cup_clock() - cup['started']))))
    cup['deadline'] = None


def cup_view(cup: dict[str, Any]) -> dict[str, Any]:
    remaining = None if cup['deadline'] is None else max(0, math.ceil(cup['deadline']-cup_clock()))
    keys = ('round', 'leader', 'opponents', 'level', 'minutes', 'assisted', 'results')
    return dict({k: copy.deepcopy(cup[k]) for k in keys}, remaining=remaining)


def tournament(table: 'gui.Table', owner: str | None, data: dict[str, Any], lineup: dict[str, Any] | None) -> dict[str, Any]:
    desk, key, action = table.studies, data.get('ticket'), data.get('action')
    with desk['lock']:
        if action == 'begin' and lineup is not None:
            key = secrets.token_urlsafe(24)
            item = Session(owner=owner, used=time.monotonic(), line='', steps={}, positions={}, attacks={}, review=False,
                           report=None, trials={}, game=None, anchor=0, moves=[], cup=lineup)
            cup = lineup
            cup_deal(table, item, cup)
            desk['sessions'][key] = item
            expire(desk)
        else:
            item = find(desk, owner, key)
            if 'cup' not in item or item['game'] is None:
                raise ValueError(EXPIRED)
            cup, game = item['cup'], item['game']
            if cup_overdue(cup):
                cup_result(cup, game, game.step(dict(op='concede', token=game.token)), True)
            if action == 'record':
                n = data.get('number')
                if type(n) is not int or not 1 <= n <= len(cup['records']) or not cup['records'][n-1]:
                    raise ValueError('Only a finished round can be reviewed.')
                return dict(record=cup['records'][n-1])
            if action == 'next':
                n = data.get('after')
                if type(n) is not int or n != cup['round'] or len(cup['results']) != n or n >= 3:
                    raise ValueError('Only the next unplayed round can begin.')
                cup_deal(table, item, cup)
            elif action != 'status':
                raise ValueError('Unknown cup action.')
        return dict(cup_view(cup), ticket=key)


def practice(table: 'gui.Table', owner: str | None, data: dict[str, Any]) -> dict[str, Any]:
    """One command for a practice game. All commands for this engine are serialized separately from live matches."""
    desk = table.studies
    with desk['lock']:
        item = find(desk, owner, data.get('ticket'))
        action = data.get('action')
        own = item['game']
        if action == 'release':
            discard(item)
            del desk['sessions'][data['ticket']]
            return dict(closed=True)
        cup = item.get('cup')
        if cup and action not in ('state', 'move', 'advance', 'concede'):
            raise ValueError('A cup round must be played as dealt.')
        timed_out = bool(cup and cup_overdue(cup))
        if cup and len(cup['results']) == cup['round'] and action != 'state':
            raise ValueError('This round has finished.')
        if action == 'start':
            result = restore(table, item, data.get('step', -1), False, data.get('boost', 0))
        elif own is None:
            raise ValueError(EXPIRED)
        elif timed_out:
            result = own.step(dict(op='concede', token=own.token))
        elif action == 'state':
            result = own.step(dict(op='state'))
        else:
            at = dict(token=data.get('token'), decision=data.get('decision'))
            if at['token'] != own.token or type(at['decision']) is not int or at['decision'] != own.seat_view()['decision']:
                raise ValueError(STALE)
            if action == 'leave':
                discard(item)
                return dict(closed=True)
            if action == 'concede' and cup:
                result = own.step(dict(op='concede', **at))
            elif action in ('reset', 'undo'):
                result = restore(table, item, item['anchor'], action == 'undo')
            elif action == 'move':
                if at['decision'] >= replays.MOST_MOVES:
                    raise ValueError('This line is too long. Restart practice to try another.')
                move = play.move_args(data)
                before = own.step(dict(op='state'))
                if not before['ask']['yours']:
                    raise ValueError(NOT_YOURS)
                label = replays.answered(before, move.get('answer', move.get('choice')), own)
                try:
                    result = own.step(dict(at, op='move', **move))
                except RuntimeError as error:
                    # Do not quote internal engine details or a card the player cannot see.
                    raise ValueError('That move is unavailable. Choose a move on this table.') from error
                item['moves'].append(label)
            elif action == 'advance':
                command = dict(at, op='advance')
                command['_ai'] = own.think(command)
                result = own.step(command)
            else:
                raise ValueError('Unknown practice request.')
        # Never forward a seed, an event pool, the rival's list, a live token, or a chance to collect a reward.
        shown = {k: result[k] for k in ('token', 'view', 'ask', 'history', 'cards', 'events', 'unable', 'untouched', 'looked', 'seen_hand') if k in result}
        settings = {k: result['settings'][k] for k in replays.SETTINGS if k in result['settings']}
        if cup:
            cup_result(cup, own, result, timed_out)
            shown['cup'] = cup_view(cup)
        return dict(shown, settings=settings, earned=0,
                    practice=dict(step=item['anchor'], count=len(item['moves']), moves=item['moves'][-12:]))


###############
# Reviewing a verified game
###############


EXERCISES = {'search': ('search', 2), 'pick': ('search', 3), 'pressure': ('duel', 58),
             'defend': ('duel', 79), 'finish': ('duel', 121), 'counter': ('duel', 31),
             'order': ('cup3', 0), 'mulligan': ('cup1', 2), 'curve': ('cup3', 7),
             'cost': ('cup2', 39), 'rescue': ('cup2', 40)}


def example(table: 'gui.Table', owner: str | None, exercise: Any = None) -> dict[str, Any]:
    """A recorded game, opened at one decision without creating a match or a result in the player's name."""
    folder = Path(__file__).resolve().parent/'web'
    if exercise is None or exercise == 'attack':
        sample = json.loads((folder/'study-example.json').read_text(encoding='utf-8'))
        record, step = sample['record'], sample['step']
    else:
        if not isinstance(exercise, str) or exercise not in EXERCISES:
            raise ValueError('Choose a practice position from the list.')
        match, step = EXERCISES[exercise]
        record = json.loads((folder/'study-exercises.json').read_text(encoding='utf-8'))[match]
    line = replays.pack(record)
    shown = replays.watch(table, line)
    if not shown['frames'][step]['ask']['yours']:
        raise ValueError('That position is unavailable with these rules.')
    offer(table, owner, line, shown)
    return dict(shown, example=step)


def replay_to(own: 'gui.Table', record: dict[str, Any], step: int) -> None:
    """Reapply only accepted actions, never make an AI choose again on the way to a decision."""
    own.start(record['settings'], replay=True, judged=False)
    for i, (seat, move) in enumerate(record['moves'][:step]):
        answer = {'answer': move} if isinstance(move, dict) else {'choice': move}
        own.call('act', game=own.game, seat=seat, decision=i, **answer)


def judge(table: 'gui.Table', item: Session) -> dict[str, Any]:
    """A one-shot Rust process, separate even from live Admiral workers. Only turn and move estimates go to the page."""
    if not item['review']:
        raise ValueError(NO_REVIEW)
    record = replays.unpack(item['line'])

    def measure(own: 'gui.Table') -> dict[str, Any]:
        replay_to(own, record, len(record['moves']))
        return own.call('review', game=own.game, seat=1, quick=True, top=3)

    report = replays.isolated(table, measure, learned=True)
    if report['seat'] != 1:
        raise ValueError(NO_REVIEW)
    for turn in report['turns']:
        worst = turn['worst']
        if worst and item['steps'].get(worst['step']) != turn['turn']:
            raise ValueError(NO_REVIEW)
    return report


def give(own: 'gui.Table', state: dict[str, Any], attack: tuple[int, int], count: int, labels: list[str]) -> dict[str, Any]:
    """Use only offered gifts. Stop at any intervening decision, including one caused by an attachment."""
    for _ in range(count):
        gift = next((c for c in state['ask'].get('choices', []) if c['do'] == 'give_don' and c['card'] == attack[0]), None)
        if not gift:
            raise ValueError(NO_ATTACK)
        labels.append(gift['label'])
        state = replays.again(own, state, 1, gift['n'])
    if not strike(state, attack):
        raise ValueError(NO_ATTACK)
    return state


def strike(state: dict[str, Any], attack: tuple[int, int]) -> dict[str, Any] | None:
    return next((c for c in state['ask'].get('choices', []) if c['do'] == 'attack'
                 and (c['card'], c['target']) == attack), None)


def trial(own: 'gui.Table', state: dict[str, Any], attack: tuple[int, int], amount: int) -> dict[str, Any]:
    """Use the regular, repeatable Veteran response. End at a player decision, never answer it on their behalf."""
    move = strike(state, attack)
    if not move:
        raise ValueError(NO_ATTACK)
    board = play.board_of(state['view'])
    left = state['view']['you']['don_active']
    own.settings['level'] = 'fast'
    own.settings.pop('style', None)
    state = replays.again(own, state, 1, move['n'])
    events = list(state['events'])
    for _ in range(40):
        if state['ask']['kind'] != 'waiting' or any(e['kind'] == 'battle_ended' for e in events):
            break
        state = own.step(dict(op='advance', token=own.token, decision=state['ask']['decision']))
        events.extend(state['events'])
    clash = next((e for e in events if e['kind'] == 'battle_result'), {})
    block = next((e for e in events if e['kind'] == 'block_declared'), None)
    other = state['view']['opponent']
    return dict(don=amount, left=left, power=clash.get('attacker_power', board['power'][attack[0]]),
                defense=clash.get('target_power', board['power'][attack[1]]), blocked=bool(block),
                blocker=play.name(own.cards, board['number'].get(block['blocker'])) if block else None,
                counters=sum(e['kind'] == 'counter_used' for e in events), life=other['life_count'], hand=other['hand_count'],
                ko=any(e['kind'] == 'knocked_out' and e['seat'] == 2 for e in events),
                landed=clash.get('attacker_won'), result=state['view']['result'])


def explore(table: 'gui.Table', item: Session, step: int) -> dict[str, Any]:
    """Play each reachable amount from exactly the same prefix, in a disposable engine away from the practice board."""
    if type(step) is not int or step not in item['attacks']:
        raise ValueError(NO_ATTACK)
    record = replays.unpack(item['line'])
    attack = item['attacks'][step]
    def simulate(own: 'gui.Table') -> dict[str, Any]:
        lines = []
        for amount in range(11):
            replay_to(own, record, step)
            start = own.step(dict(op='state'))
            if own.action_proof(start['view']) != item['positions'][step]:
                raise ValueError(replays.DAMAGED)
            try:
                ready = give(own, start, attack, amount, [])
            except ValueError as error:
                if str(error) != NO_ATTACK or not lines:
                    raise
                break
            lines.append(trial(own, ready, attack, amount))
            if amount >= start['view']['you']['don_active']:
                break
        return dict(step=step, level='fast', lines=lines)

    return replays.isolated(table, simulate)


def analyze(table: 'gui.Table', owner: str | None, data: dict[str, Any]) -> dict[str, Any]:
    """Cache analysis only within this replay. Slow work holds neither the live lock nor the practice lock."""
    desk = table.studies
    coach = data['op'] == 'coach'
    step = data.get('step', -1)
    with desk['lock']:
        session = find(desk, owner, data.get('ticket'))
        if not coach and (type(step) is not int or step not in session['attacks']):
            raise ValueError(NO_ATTACK)
        cached = session['report'] if coach else session['trials'].get(step)
        if cached is not None:
            return cached
    if not ANALYSIS.acquire(blocking=False):
        raise ValueError('Another position is being reviewed. Try again in a moment.')
    try:
        result = judge(table, session) if coach else explore(table, session, step)
    except play.Closing:
        raise
    except (RuntimeError, ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError(NO_REVIEW if coach else 'This attack could not be compared. Try it on the practice table.') from error
    finally:
        ANALYSIS.release()
    with desk['lock']:
        if coach:
            session['report'] = result
        else:
            session['trials'][step] = result
    return result


def compare_moves(snap: ai_worker.Snapshot, ask: dict[str, Any], focus: int | None) -> dict[str, Any] | None:
    """The one-shot helper takes only the host's accepted actions. It never receives a request from the page.

    The numbered answers must agree in both engines. Keep only estimates and local indices. An older or
    unavailable executable simply leaves the usual guide available.
    """
    binary = play.admiral_server()
    if binary is None or not FORECASTS.acquire(blocking=False):
        return None
    try:
        history = [step for op, args, _ in snap['moves'] for step in (args['trace'] if op == 'ai' else [args])]
        command = dict(setup=snap['setup'], history=history, decision=snap['decision'], focus=focus)
        env = {'GRANDLINE_ENGINE_DIR': str(play.SERVE.parent), **os.environ}
        env.pop('GRANDLINE_REPLAY_DIR', None)
        done = subprocess.run([str(binary), 'forecast'], input=json.dumps(command), capture_output=True, text=True,
                              encoding='utf-8', env=env, timeout=12, check=True)
        result = json.loads(done.stdout)
        if result['decision'] != ask['decision'] or result['samples'] != 40 or result['turns'] != 2:
            return None
        legal = {c['n']: c for c in ask['choices']}
        rows = []
        used: set[int] = set()
        limits = dict(chance=1, hand=60, board=5, life=60, rivalLife=60, rivalHand=60, rivalBoard=5)
        for choice in result['rows']:
            offered = choice['answer']
            index = offered['n']
            if type(index) is not int or legal.get(index) != offered or index in used:
                continue
            if type(choice['close']) is not bool or not all(
                type(choice[k]) in (int, float) and math.isfinite(choice[k]) and 0 <= choice[k] <= maximum
                for k, maximum in limits.items()
            ):
                return None
            raw = choice['outcomes']
            counts = {k: raw[k] for k in ('frequency', 'searches', 'blocks', 'counters', 'lifeHits', 'wins', 'losses')}
            if not all(type(n) is int and 0 <= n <= result['samples'] for n in counts.values()):
                return None
            follow = raw['next']
            if follow is not None and (type(follow) is not int or follow not in legal or not counts['frequency']):
                return None
            rows.append(dict(choice=index, close=choice['close'], outcomes=dict(counts, next=follow),
                             **{k: choice[k] for k in limits}))
            used.add(index)
        if not rows or (focus is not None and focus not in used):
            return None
        return dict(decision=ask['decision'], choice=rows[0]['choice'], forecast=dict(samples=40, turns=2, rows=rows))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    finally:
        FORECASTS.release()


def hint(table: 'gui.Table', owner: str | None, data: dict[str, Any]) -> dict[str, Any]:
    """Ask Admiral to take the player's seat on a mirror. Answers always index the player's current legal list.

    Each position gets a fresh mirror key. The next move at the real table need not be the one suggested. A hint
    cannot enter the other player's seat, a guided lesson or a match that counts for rank or an event.
    """
    trying = 'ticket' in data
    with table.studies['lock'] if trying else table.lock:
        if trying:
            item = find(table.studies, owner, data['ticket'])
            if 'cup' in item and (not item['cup']['assisted'] or cup_overdue(item['cup'])):
                raise ValueError('Coaching is off for this cup.')
            own = item['game']
        elif table.host and owner:
            own = table.host.solos.get(owner)
        else:
            own = table
        if (not own or not own.game or own.conceded or own.token != data.get('token')
                or (not trying and own.settings['mode'] != 'bot')):
            raise ValueError('Hints are available during Bot Match and replay practice.')
        ask = own.call('decision', game=own.game, seat=1)
        if not ask['yours'] or type(data.get('decision')) is not int or data['decision'] != ask['decision']:
            raise ValueError('Only your current decision can be reviewed.')
        focus = data.get('focus')
        if focus is not None and (type(focus) is not int or not any(c['n'] == focus for c in ask['choices'])):
            raise ValueError('Choose a move currently on the table.')
        reply = dict(decision=ask['decision'], choice=None)
        if not own.admiral or own.game not in own.games:
            return reply
        workers = own.admiral
        game = own.games[own.game]
        snap = ai_worker.Snapshot(key=f"hint:{own.token}:{ask['decision']}", level=play.ADMIRAL,
                                  setup=dict(game['setup'], seats=['ai', 'ai']), moves=list(game['moves']),
                                  decision=ask['decision'])
    if data.get('forecast') is True:
        forecast = compare_moves(snap, ask, focus)
        if forecast:
            return forecast
    # The mirror uses the same visible-information search as Admiral, with no access to a truth request.
    candidate = ai_worker.think(workers, snap, ai_worker.ADMIRAL_LIMIT)
    if candidate and candidate.get('seat') == 1 and candidate.get('decision') == ask['decision']:
        for c in ask['choices']:
            if {k: v for k, v in c.items() if k != 'n'} == candidate.get('answer'):
                return dict(decision=ask['decision'], choice=c['n'])
    return reply
