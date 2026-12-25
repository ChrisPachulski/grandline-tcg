"""The guided games of the course on the engine: every recorded move is still legal and still what its words say, a lesson survives a
restart and can be watched again, it pays nothing, and what a captain has done of the course is kept on the Mac."""

###############
# Imports and constants
###############

import contextlib
import re
import secrets
import subprocess
import tempfile
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import formats, gui, host_store, replays
else:
    import formats
    import gui
    import host_store
    import replays

GAMES = formats.COURSE['games']
# "5000 against 4000", "5000 against your Leader's 5000": the powers of an attack as a step tells them.
POWERS = re.compile(r'(\d000) against (\d000)')
LONGEST = 170     # characters of one step, so that a phone shows it beside the table
SENTENCES = 2


###############
# Table helpers
###############


@contextlib.contextmanager
def tables() -> Iterator[tuple[Path, Callable[[], gui.Table]]]:
    """A temporary folder and a function that opens a table saving into it, each on its own engine."""
    with contextlib.ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))

        def launch() -> subprocess.Popen:
            return stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))

        yield folder, lambda: gui.Table(launch(), folder / 'solo.json', restart=launch)


def begin(table: gui.Table, **settings: object) -> dict[str, Any]:
    """Start a new match with these settings."""
    state = table.update(dict(op='state'))
    return table.update(dict(op='new', token=state['token'], decision=state['ask']['decision'], **settings))


def give(table: gui.Table, state: dict[str, Any], choice: int) -> dict[str, Any]:
    """One answer of the player."""
    return table.update(dict(op='move', token=state['token'], decision=state['ask']['decision'], choice=choice))


def settle(table: gui.Table, state: dict[str, Any]) -> dict[str, Any]:
    """The computer's recorded answers until the player decides or the lesson is over."""
    while state['ask']['kind'] == 'waiting' and not state['view']['result']:
        state = table.update(dict(op='advance', token=state['token'], decision=state['ask']['decision']))
    return state


def walk(table: gui.Table, state: dict[str, Any], steps: int | None = None) -> dict[str, Any]:
    """Follow the marked moves to the end, or for this many steps."""
    while not state['view']['result'] and steps != 0:
        state = settle(table, give(table, state, state['ask']['choices'][0]['n']))
        steps = None if steps is None else steps - 1
    return state


def refused(call: Callable[[], object], reason: str) -> bool:
    """Whether the call raises ValueError mentioning the reason."""
    try:
        call()
    except ValueError as error:
        return reason in str(error)
    return False


def printed(state: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    """The marked choice with card numbers in place of ids, as the course file names it."""
    numbers = gui.play.visible_numbers(state['view'], state['ask'])
    choice = state['ask']['choices'][0]
    return {key: [numbers[i] for i in choice[key]] if key == 'cards' else numbers[choice[key]] if key in ('card', 'target') else choice[key]
            for key in entry if key != 'say'}


def powers(state: dict[str, Any], entry: dict[str, Any]) -> tuple[int, int] | None:
    """The power of the attacker and of its target, in the battle under way or in the attack this step declares."""
    view, choice = state['view'], state['ask']['choices'][0]
    now = {c['id']: c.get('power') for side in ('you', 'opponent') for c in (view[side]['leader'], *view[side]['character_area'])}
    pair = view['battle'] or (dict(attacker=choice['card'], target=choice['target']) if entry['do'] == 'attack' else None)
    return (now[pair['attacker']], now[pair['target']]) if pair else None


###############
# Cases: the lines
###############


def test_every_step_is_legal_and_as_written() -> None:
    """Each line plays through on today's engine; each step is the one legal move it names, and its words give the real powers."""
    with tables() as (_, opened):
        table = opened()
        for game in GAMES:
            steps = [entry for entry in game['line'] if isinstance(entry, dict)]
            state = begin(table, mode='guided', lesson=game['id'])
            assert state['settings']['lesson'] == game['id'] and 'seed' not in state['settings'], game['id']
            for n, entry in enumerate(steps, 1):
                where = f"{game['id']} step {n}"
                assert len(state['ask']['choices']) == 1 and state['ask']['lesson'] == n, where
                assert printed(state, entry) == {k: v for k, v in entry.items() if k != 'say'}, (where, printed(state, entry))
                assert state['course'] == dict(id=game['id'], title=game['title'], step=n, steps=len(steps), say=entry['say']), where
                told = [tuple(map(int, pair)) for pair in POWERS.findall(entry['say'])]
                before = powers(state, entry)
                state = give(table, state, entry['n'])
                # A step that raises the defender tells the powers it leads to, and they stand in the battle right after it. Attacker first
                # while the attack is still open, defender first once it holds.
                after = powers(state, entry) if state['view']['battle'] and state['ask'].get('choices') else None
                for pair in told:
                    assert pair in (before, before and before[::-1], after, after and after[::-1]), (where, pair, before, after)
                state = settle(table, state)
            result = state['view']['result']
            assert result and result['winner'] == 1 and result['reason'] in ('lesson', 'life'), game['id']
            assert state['course']['end'] == game['end'] and 'say' not in state['course'] and state['ask']['kind'] == 'game_over'
            assert state['settings']['seed'] == game['seed']
            # The computer is never asked: a change to how it thinks cannot break a line.
            assert {op for op, _, _ in table.games[cast(str, table.game)]['moves']} == {'act'}


def test_the_words() -> None:
    """Six games with a name of their own, every step at most two sentences long and short enough for a phone."""
    assert len(GAMES) == len(formats.LESSONS) == 6 and len(formats.COURSE['texts']) == 7
    for game in GAMES:
        assert all(game[k].strip() for k in ('title', 'topic', 'about', 'end')), game['id']
        for entry in (e for e in game['line'] if isinstance(e, dict)):
            say = entry['say'].replace('K.O.', 'KO')
            assert len(say) <= LONGEST and len(re.findall(r'[.!?](?= |$)', say.replace('DON!!', 'DON'))) <= SENTENCES, say
    shown = formats.course()
    assert [g['steps'] for g in shown['games']] == [len(formats.lesson_steps(g['id'])) for g in GAMES] and 'line' not in str(shown['games'])


def test_a_wrong_move_is_refused() -> None:
    """Only the marked move is taken, nothing goes on after the end, and a lesson that does not exist cannot be started."""
    with tables() as (_, opened):
        table = opened()
        state = begin(table, mode='guided', lesson='don')
        assert refused(lambda: give(table, state, 1), 'Follow the marked lesson move.')
        over = walk(table, state)
        assert refused(lambda: give(table, over, 0), 'The match has ended.')
        assert refused(lambda: table.update(dict(op='advance', token=over['token'], decision=over['ask']['decision'])), 'The match has ended.')
        for lesson in ('nothing', 3, ['don']):
            assert refused(lambda lesson=lesson: begin(table, mode='guided', lesson=lesson), 'Unknown guided game.')
        # A key beside any other mode means nothing, and the first game stays the one without a key.
        assert 'lesson' not in begin(table, mode='bot', lesson='don')['settings']
        first = begin(table, mode='guided')
        assert 'lesson' not in first['settings'] and 'course' not in first and first['ask']['lesson'] == 1


def test_a_lesson_survives_a_restart_and_a_concession() -> None:
    """Saved at its start, in the middle and at its end, a game comes back exactly; one given up is not finished."""
    with tables() as (_, opened):
        for game in (GAMES[0], GAMES[2], GAMES[-1]):
            table = opened()
            state = begin(table, mode='guided', lesson=game['id'])
            for steps in (0, 3, None):
                state = walk(table, state, steps)
                again = opened()
                back = again.update(dict(op='state'))
                assert again.recovery == 'restored' and back['token'] == state['token'], game['id']
                assert again.fingerprint(back) == again.fingerprint(state) and back['course'] == state['course'], (game['id'], steps)
        table = opened()
        state = begin(table, mode='guided', lesson='rested')
        lost = table.update(dict(op='concede', token=state['token']))
        assert lost['view']['result']['reason'] == 'concession' and 'end' not in lost['course'] and lost['earned'] == 0


def test_a_lesson_can_be_watched() -> None:
    """The record of a guided game that begins in the middle of a match shows its own steps and ends where it ended."""
    with tables() as (_, opened):
        table = opened()
        for game in GAMES:
            state = walk(table, begin(table, mode='guided', lesson=game['id']))
            record = replays.record_of(table)
            assert record is not None
            frames = replays.watch(table, replays.pack(record))['frames']
            first = next(at for at, entry in enumerate(game['line']) if isinstance(entry, dict))
            assert len(frames) == len(game['line']) - first + 1, game['id']
            assert frames[0]['view']['decision'] == first and frames[-1]['view']['result'] == state['view']['result'], game['id']


###############
# Cases: a captain on the Mac
###############


def profile(store: host_store.Store, op: str, device: str, **body: Any) -> dict[str, Any]:
    """One /profile request."""
    return cast(dict, store.request('/profile', dict(op=op, device=device, **body)))


def mark(store: host_store.Store, device: str, step: Any, on: Any = True) -> dict[str, Any]:
    """One mark of the course, as the page sends it."""
    return profile(store, 'course', device, nonce=secrets.token_hex(16), step=step, on=on)['profile']['captain']


def test_the_mac_keeps_the_course() -> None:
    """A captain without the field is as before; a text, the pointer and a finished game are kept through a restart and pay nothing."""
    with contextlib.ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        proc = stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))

        def opened() -> host_store.Store:
            store = host_store.Store(folder / 'host', gui.Table(proc, restart=lambda: proc), strict=True)
            stack.callback(store.close)
            return store

        def solo(store: host_store.Store, op: str = 'state', **data: Any) -> dict[str, Any]:
            return cast(dict, store.request('/table', dict(profileDevice=device, op=op, **data)))

        def played(store: host_store.Store, **settings: Any) -> dict[str, Any]:
            """A guided game from its start to its end."""
            state = solo(store)
            state = solo(store, 'new', token=state['token'], decision=state['ask']['decision'], mode='guided', **settings)
            while not state['view']['result']:
                at = dict(token=state['token'], decision=state['ask']['decision'])
                state = solo(store, 'advance', **at) if state['ask']['kind'] == 'waiting' else solo(
                    store, 'move', **at, choice=state['ask']['choices'][0]['n'])
            return state

        store, device = opened(), secrets.token_hex(32)
        captain = profile(store, 'enable', device, library={})['profile']['captain']
        assert 'course' not in captain
        assert mark(store, device, 'text:play')['course'] == {'text:play': True}
        assert mark(store, device, 'hidden')['course'] == {'text:play': True, 'hidden': True}
        assert mark(store, device, 'hidden', False)['course'] == {'text:play': True}
        assert 'course' not in mark(store, device, 'text:play', False)
        # The host alone says that a game is finished.
        for step, on in (('game:don', True), ('text:nothing', True), (None, True), ('hidden', 1)):
            assert refused(lambda step=step, on=on: mark(store, device, step, on), 'Unknown step of the course.')
        mark(store, device, 'text:don')
        played(store, lesson='rested')
        played(store)
        state = solo(store)
        state = solo(store, 'new', token=state['token'], decision=state['ask']['decision'], mode='guided', lesson='effects')
        solo(store, 'concede', token=state['token'])
        after = profile(store, 'read', device)['profile']
        assert after['captain']['course'] == {'text:don': True, 'game:rested': True, 'game:first': True}
        assert after['results'] == [] and all(after['captain'][k] == captain[k] for k in ('xp', 'packs', 'berries', 'awards', 'claimed'))
        store.close()
        again = opened()
        assert profile(again, 'read', device)['profile']['captain']['course'] == after['captain']['course']
        # A browser's captain brings what it has done; a mark this build does not know stays behind.
        own = dict(name='Reef', face='ST01-001', owned={}, xp=0, packs=1, course={'text:play': True, 'game:life': True, 'game:gone': True})
        other = profile(again, 'enable', secrets.token_hex(32), library=dict(captain=own))['profile']['captain']
        assert other['course'] == {'text:play': True, 'game:life': True}


###############
# Discovery
###############


CASES = (test_every_step_is_legal_and_as_written, test_the_words, test_a_wrong_move_is_refused, test_a_lesson_survives_a_restart_and_a_concession,
         test_a_lesson_can_be_watched, test_the_mac_keeps_the_course)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
