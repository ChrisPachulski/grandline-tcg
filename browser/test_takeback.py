"""Checks that taking a move back leads to the very position of that question, sends nothing else, and makes the match practice.
Run it bare, or through python3 -m unittest discover -s browser.
"""

###############
# Imports and constants
###############

import contextlib
import importlib
import io
import json
import os
import random
import re
import secrets
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

if __package__:
    from . import gui, host_store, replays
    from .test_concede import at, board, claim, engines, gains, profile, refused, solo
else:
    import gui
    import host_store
    import replays
    from test_concede import at, board, claim, engines, gains, profile, refused, solo

HARNESS = Path(__file__).with_name('gui_harness.cjs')
ENGINE = Path(__file__).resolve().parents[1] / 'engine'
KEPT = ('history', 'names', 'cards', 'board', 'seq', 'lesson_step', 'moves', 'ai_turns', 'settings')  # what a table knows of its match
SEEDED: tuple[dict[str, Any], ...] = tuple(
    dict(deck=deck, opponent=rival, first=first, level=level, style=style, seed=seed)
    for seed, (deck, rival, first, level, style) in enumerate((
        ('ST-01', 'ST-02', 'you', 'fast', ''), ('ST-02', 'ST-01', 'ai', 'fast', 'pressure'),
        ('ST-01', 'ST-01', 'roll', 'rookie', 'control'), ('ST-02', 'ST-02', 'roll', 'fast', 'guard'),
        ('ST-01', 'ST-02', 'ai', 'rookie', ''), ('ST-02', 'ST-01', 'you', 'rookie', 'pressure'),
        ('ST-02', 'ST-01', 'roll', 'fast', ''), ('ST-01', 'ST-02', 'you', 'rookie', 'guard')), 21))


###############
# Helpers
###############


def inside() -> tuple[gui.Table, dict[str, Any]]:
    """A table whose engine runs in this process, and that engine, so its whole state can be read."""
    os.environ['GRANDLINE_SKIP_CHECKS'] = '1'
    if str(ENGINE) not in sys.path:
        sys.path.append(str(ENGINE))
    with mock.patch.object(sys, 'stdin', io.StringIO('')), contextlib.redirect_stderr(io.StringIO()):
        serve = importlib.import_module('serve')  # it serves its stdin when it is loaded
    server, replies = serve.new_server(), []
    pipe: Any = SimpleNamespace(stdin=SimpleNamespace(write=lambda line: replies.append(json.dumps(serve.reply(server, line))),
                                                      flush=lambda: None),
                                stdout=SimpleNamespace(readline=lambda: replies.pop(0)), poll=lambda: None)
    return gui.Table(pipe, restart=lambda: pipe), server


def whole(table: gui.Table, server: dict[str, Any], state: dict[str, Any]) -> dict[str, str]:
    """Everything there is of a match, hidden cards and shuffles included, without the numbers and the name it goes by."""
    game = server['games'][table.games[str(table.game)]['engine_id']]
    parts = {f'engine {k}': v for k, v in game.items() if k != 'id'} | {f'table {k}': getattr(table, k) for k in KEPT}
    return {k: json.dumps(v, default=sorted) for k, v in (parts | {'reply': sent(state)}).items()}


def sent(state: dict[str, Any]) -> dict[str, Any]:
    """A reply without the match's name, the engine's number for the game, what just moved and the count of moves taken back."""
    plain = {k: v for k, v in state.items() if k not in ('token', 'events', 'takebacks')}
    return plain | {part: {k: v for k, v in state[part].items() if k != 'game'} for part in ('view', 'ask')}


def asks(table: gui.Table, command: dict[str, Any]) -> dict[str, Any]:
    """What the page reads in the reply. The table goes on changing the records it answered with."""
    return json.loads(json.dumps(table.update(command)))


def begin(table: gui.Table, **settings: Any) -> dict[str, Any]:
    """A new match. One that counts is given up for it."""
    now = asks(table, dict(op='state'))
    if now.get('binding'):
        now = asks(table, dict(op='concede', **at(now)))
    return asks(table, dict(op='new', **at(now), **settings))


def to_player(table: gui.Table, state: dict[str, Any]) -> dict[str, Any]:
    """The table once the computer has made its decisions."""
    while state['ask']['kind'] == 'waiting':
        state = asks(table, dict(op='advance', **at(state)))
    return state


def picked(state: dict[str, Any], rng: random.Random) -> int:
    """A random move that ends the turn only now and then, so that boards fill up."""
    moves = state['ask']['choices']
    return rng.choice([c['n'] for c in moves if c['do'] != 'end_turn'] or [moves[0]['n']])


def passed(state: dict[str, Any]) -> int:
    """The move of a player who does nothing."""
    passing = ('end_turn', 'no_block', 'no_counter', 'skip_trigger')
    return next((c for c in state['ask']['choices'] if c['do'] in passing), state['ask']['choices'][0])['n']


def winning_line() -> list[int]:
    """The recorded moves with which ST-01 beats ST-02 in the browser scenarios: seed 11, going first, level fast."""
    listed = re.search(r'winningLine = \[([^\]]+)\]', HARNESS.read_text())
    assert listed
    return [int(n) for n in listed[1].split(',')]


def won(send: Callable[..., dict[str, Any]], state: dict[str, Any], back: int = 0) -> dict[str, Any]:
    """The winning line played to its end; back: after the tenth move the last so many are taken back and made again."""
    line = winning_line()
    order = [*line[:10], *[-1]*back, *line[10-back:]]
    for n in order:
        state = send('takeback', **at(state)) if n < 0 else send('move', **at(state), choice=n)
        while state['ask']['kind'] == 'waiting':
            state = send('advance', **at(state))
    assert state['view']['result']['winner'] == 1, state['view']['result']
    return state


@contextlib.contextmanager
def hosted() -> Iterator[tuple[Callable[[], host_store.Store], str]]:
    """A way to open a captain's store, again after a restart, and the device of the captain in it."""
    with engines() as (folder, opened):
        device = secrets.token_hex(32)
        store = host_store.Store(folder / 'host', opened())
        profile(store, device, 'enable', library={})
        store.close()
        yield lambda: host_store.Store(folder / 'host', opened()), device


###############
# The position
###############


def test_a_take_back_is_the_exact_position_of_that_question() -> None:
    """Over seeded matches, one to seven moves taken back at random moments: the engine's whole state, the table's and the
    reply are the ones saved when that question was asked."""
    compared = 0
    for settings in SEEDED:
        table, server = inside()
        rng = random.Random(settings['seed'])
        state = to_player(table, begin(table, **settings))
        asked = [whole(table, server, state)]
        taken = 0
        for _ in range(60):
            if len(asked) > 1 and rng.random() < .25:
                for _ in range(min(rng.randint(1, 7), len(asked) - 1)):
                    state = asks(table, dict(op='takeback', **at(state)))
                    asked.pop()
                    taken += 1
                    now = whole(table, server, state)
                    assert [k for k in now if now[k] != asked[-1][k]] == [], (settings, len(asked))
                    assert state['takebacks'] == taken and state['events'] == []
                    compared += 1
            state = to_player(table, asks(table, dict(op='move', **at(state), choice=picked(state, rng))))
            if state['view']['result']:
                break
            asked.append(whole(table, server, state))
        assert len(server['games']) == 1, 'the lines left are ended in the engine'
    assert compared > 150, compared


def test_back_to_the_opening_hand_and_no_further() -> None:
    """A match can be taken back question by question to its first one, where there is nothing left to take back."""
    table, server = inside()
    rng = random.Random(3)
    state = to_player(table, begin(table, first='ai', seed=8))
    asked = [whole(table, server, state)]
    assert state['ask']['kind'] == 'mulligan' and state['takeback'] is False
    for _ in range(25):
        state = to_player(table, asks(table, dict(op='move', **at(state), choice=picked(state, rng))))
        assert state['takeback'] is True and not state['view']['result']
        asked.append(whole(table, server, state))
    for before in reversed(asked[:-1]):
        state = asks(table, dict(op='takeback', **at(state)))
        now = whole(table, server, state)
        assert [k for k in now if now[k] != before[k]] == [], state['ask']
    assert state['takeback'] is False and state['takebacks'] == 25
    assert refused(lambda command: asks(table, command), dict(op='takeback', **at(state)), replays.NO_MOVE)


###############
# Where it is allowed
###############


def test_only_an_open_bot_match_on_the_players_question() -> None:
    """No other kind of match offers it or takes it, nor does one that is over or waits for the computer."""
    with engines() as (_, opened):
        table = opened()
        for mode in ('guided', 'extra', 'extra_ranked', 'bot'):
            state = begin(table, mode=mode, seed=4)
            state = to_player(table, asks(table, dict(op='move', **at(state), choice=state['ask']['choices'][0]['n'])))
            assert state.get('takeback') is (True if mode == 'bot' else None), mode
            assert mode == 'bot' or refused(lambda command: asks(table, command), dict(op='takeback', **at(state)), replays.NO_MOVE), mode
        # The same position as every kind of match there is, the runs of the events and Standard included.
        for mode in gui.formats.MODES:
            with mock.patch.dict(table.settings, mode=mode):
                assert replays.offer(table, state['ask']) is (True if mode == 'bot' else None), mode
        state = begin(table, first='you', seed=4)
        while state['ask']['kind'] != 'waiting':
            state = asks(table, dict(op='move', **at(state), choice=passed(state)))
        assert state['takeback'] is False
        assert refused(lambda command: asks(table, command), dict(op='takeback', **at(state)), replays.NO_MOVE)
        assert refused(lambda command: asks(table, command), dict(op='takeback', token='another match', decision=0), 'changed')
        over = asks(table, dict(op='concede', **at(state)))
        assert 'takeback' not in over and refused(lambda command: asks(table, command), dict(op='takeback', **at(over)), 'ended')


def test_nothing_meant_for_the_line_left_is_taken() -> None:
    """A second tab's move and the computer's answer thought out before a take-back are refused, though the number fits."""
    with engines() as (_, opened):
        table = opened()
        rng = random.Random(5)
        state = to_player(table, begin(table, seed=6))
        for _ in range(8):
            state = to_player(table, asks(table, dict(op='move', **at(state), choice=picked(state, rng))))
        left = state
        state = asks(table, dict(op='takeback', **at(state)))
        assert state['token'] != left['token']
        while state['ask']['decision'] < left['ask']['decision']:
            state = asks(table, dict(op='advance' if state['ask']['kind'] == 'waiting' else 'move', **at(state), choice=0))
        for op in ('move', 'advance', 'takeback', 'concede'):
            stale = dict(op=op, choice=0, token=left['token'], decision=state['ask']['decision'],
                         _ai=dict(seat=2, decision=state['ask']['decision'], answer=dict(do='end_turn')))
            assert refused(lambda command: asks(table, command), stale, 'changed'), op
        assert board(asks(table, dict(op='state'))) == board(state)


def test_a_replay_that_fails_costs_the_match_nothing() -> None:
    """When the record cannot be played again the match goes on as it was, and the engine's own words stay on the server."""
    with engines() as (_, opened):
        table = opened()
        state = to_player(table, begin(table, seed=6))
        for _ in range(4):
            state = to_player(table, asks(table, dict(op='move', **at(state), choice=passed(state))))
        games = list(table.games)
        line = replays.line_before(table) or []
        with mock.patch.object(replays, 'line_before', lambda _: [*line[:3], [2, dict(do='play_card', card=1)]]):
            assert refused(lambda command: asks(table, command), dict(op='takeback', **at(state)), replays.AS_IT_WAS)
        assert list(table.games) == games and table.takebacks == 0
        assert asks(table, dict(op='state')) == dict(state, events=[])


###############
# What the page is sent
###############


def test_the_page_gets_the_reply_it_had_at_that_question() -> None:
    """The one message of a take-back is the state it was sent then, to the letter, but for the match's new name and the count."""
    with engines() as (_, opened):
        table = opened()
        rng = random.Random(9)
        state = to_player(table, begin(table, seed=12, style='guard'))
        replies = [state]
        for _ in range(30):
            state = to_player(table, asks(table, dict(op='move', **at(state), choice=picked(state, rng))))
            replies.append(state)
        assert not state['view']['result']
        seed = str(table.settings['seed'])
        assert seed == '12' and 'seed' not in state['settings']
        for before in reversed(replies[:-1]):
            state = asks(table, dict(op='takeback', **at(state)))
            assert json.dumps(sent(state)) == json.dumps(sent(before))
            assert set(state) - set(before) == {'takebacks'} and set(before) <= set(state)
            assert state['view']['opponent']['hand'] is None and not {'seed', 'opponent'} & set(state['settings'])


###############
# The recording and the save
###############


def test_the_recording_is_the_line_that_was_played() -> None:
    """Watched again, a match with take-backs shows the moves that counted and none that were taken back."""
    with contextlib.ExitStack() as stack:
        log = stack.enter_context(tempfile.TemporaryFile())
        launch = lambda: stack.enter_context(gui.play.open_server(log))
        table = gui.Table(launch(), restart=launch)
        rng = random.Random(2)
        state = begin(table, seed=17, level='rookie', style='control')
        line = [state]
        while not state['view']['result']:
            if state['takeback'] and rng.random() < .1:
                state = asks(table, dict(op='takeback', **at(state)))
                while sent(line[-1]) != sent(state):
                    line.pop()
                continue
            state = asks(table, dict(op='advance', **at(state)) if state['ask']['kind'] == 'waiting'
                                 else dict(op='move', **at(state), choice=picked(state, rng)))
            line.append(state)
        assert state['takebacks'] > 3 and state['earned'] == 0
        record = replays.pack(replays.record_of(table) or {})
        frames = replays.watch(table, record)['frames']
        assert [board(f) for f in frames] == [board(s) for s in line]
        assert [f['events'] for f in frames] == [s['events'] for s in line]
        assert [text for f in frames for text in f['log']] == table.history
        assert replays.watchable(record)


def test_a_saved_match_keeps_its_count_and_can_be_taken_back_further() -> None:
    """After the app starts again the match is still practice, from its own save file and from a captain's store."""
    with engines() as (folder, opened):
        table = opened()
        table.checkpoint = folder / 'solo.json'
        state = begin(table, seed=11)
        for _ in range(4):
            state = to_player(table, asks(table, dict(op='move', **at(state), choice=passed(state))))
        state = asks(table, dict(op='takeback', **at(state)))
        again = opened()
        again.checkpoint = table.checkpoint
        back = asks(again, dict(op='state'))
        assert again.recovery == 'restored' and sent(back) == sent(state) and back['takebacks'] == 1
        assert asks(again, dict(op='takeback', **at(back)))['takebacks'] == 2
    with hosted() as (opens, device):
        store = opens()
        state = solo(store, device, 'new', **at(solo(store, device)), seed=11)
        for n in winning_line()[:6]:
            state = solo(store, device, 'move', **at(state), choice=n)
            while state['ask']['kind'] == 'waiting':
                state = solo(store, device, 'advance', **at(state))
        state = solo(store, device, 'takeback', **at(state))
        store.close()
        store = opens()
        assert store.unfinished is None
        back = solo(store, device)
        assert sent(back) == sent(state) and (back['token'], back['takebacks']) == (state['token'], 1)
        assert solo(store, device, 'takeback', **at(back))['takebacks'] == 2
        store.close()


###############
# What a match pays
###############


def test_a_win_pays_as_before_and_one_with_a_move_taken_back_pays_nothing() -> None:
    """The same winning line twice: once as it is, once with two moves taken back. A captain's store pays only the first."""
    with hosted() as (opens, device):
        store = opens()
        send = lambda op, **data: solo(store, device, op, **data)
        before = profile(store, device)
        over = won(send, send('new', **at(send('state')), seed=11), back=2)
        assert (over['takebacks'], over['earned']) == (2, 0)
        after = profile(store, device)
        assert gains(after) == gains(before)
        row = after['profile']['results'][-1]
        assert (row['takebacks'], row['brought'], row['result']['winner'], row['token']) == (2, True, 1, over['token'])
        # Nothing of it counts: no achievement, no bounty. The recording is kept like any other.
        assert refused(lambda command: profile(store, device, **command), claim('First voyage'), 'unavailable')
        owner = store.profiles.owner(device)
        assert owner and store.recordings(owner) == {over['token']: True}
        assert after['solo'] is None

        paid = won(send, send('new', **at(over), seed=11))
        assert 'takebacks' not in paid and 'earned' not in paid
        final = profile(store, device)['profile']
        assert final['captain']['xp'] == before['profile']['captain']['xp'] + 150
        assert final['captain']['berries'] == before['profile']['captain']['berries'] + 150
        assert final['captain']['awards'] == {paid['token']: 150}
        assert not {'takebacks', 'brought'} & set(final['results'][-1])
        assert profile(store, device, **claim('First voyage'))['paid'] == 100
        store.close()


def test_giving_up_a_practice_match_is_said_with_its_count() -> None:
    """A conceded match with a move taken back is a loss in the history, keeps the count and pays nothing."""
    with hosted() as (opens, device):
        store = opens()
        before = profile(store, device)
        state = solo(store, device, 'new', **at(solo(store, device)), seed=11)
        state = solo(store, device, 'move', **at(state), choice=0)
        while state['ask']['kind'] == 'waiting':
            state = solo(store, device, 'advance', **at(state))
        state = solo(store, device, 'takeback', **at(state))
        solo(store, device, 'concede', token=state['token'])
        after = profile(store, device)
        row = after['profile']['results'][-1]
        assert (row['takebacks'], row['brought'], row['result']['reason']) == (1, True, 'concession')
        assert gains(after) == gains(before)
        store.close()


###############
# Run
###############

CASES = (test_a_take_back_is_the_exact_position_of_that_question, test_back_to_the_opening_hand_and_no_further,
         test_only_an_open_bot_match_on_the_players_question, test_nothing_meant_for_the_line_left_is_taken,
         test_a_replay_that_fails_costs_the_match_nothing, test_the_page_gets_the_reply_it_had_at_that_question,
         test_the_recording_is_the_line_that_was_played, test_a_saved_match_keeps_its_count_and_can_be_taken_back_further,
         test_a_win_pays_as_before_and_one_with_a_move_taken_back_pays_nothing,
         test_giving_up_a_practice_match_is_said_with_its_count)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
