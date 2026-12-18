"""Cheap unchanged room polls: zero engine calls on fast path, O(1) heartbeat handling, throttled expiry and 512-room latency."""

###############
# Imports and constants
###############

import contextlib
import secrets
import sqlite3
import subprocess
import tempfile
import time
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import gui, host_store, rooms
else:
    import gui
    import host_store
    import rooms

POLLS = 400


###############
# Store and match helpers
###############


@contextlib.contextmanager
def stores() -> Iterator[tuple[Path, Callable[..., host_store.Store]]]:
    """A temporary host folder and a function that opens a Store on it, each on its own engine."""
    with contextlib.ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'host'

        def launch() -> subprocess.Popen:
            return stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))

        def opened(strict: bool = True) -> host_store.Store:
            store = host_store.Store(folder, gui.Table(launch(), restart=launch), strict=strict)
            stack.callback(store.close)
            return store

        yield folder, opened


@contextlib.contextmanager
def count_calls(table: gui.Table) -> Iterator[list[str]]:
    """Wrap table.call to record every engine op invoked while this block is active."""
    ops: list[str] = []
    original = table.call

    def wrapped(op: str, **args: Any) -> dict[str, Any]:
        ops.append(op)
        return original(op, **args)

    table.call = wrapped  # type: ignore[method-assign]
    try:
        yield ops
    finally:
        table.call = original  # type: ignore[method-assign]


def new_captain(store: host_store.Store) -> str:
    """Register a linked captain with starter decks and return its device token."""
    device = secrets.token_hex(32)
    store.request('/profile', dict(op='enable', device=device, library={}))
    return device


def social(store: host_store.Store, device: str, action: str = 'list', other: str = '') -> dict[str, Any]:
    """One /room friends request for a linked captain."""
    return cast(dict[str, Any], store.request('/room', dict(op='friends', profileDevice=device,
                                                            action=action, friend=other, deck='ST-01')))


def start_room(store: host_store.Store) -> dict[str, Any]:
    """Create a two-player private room, join seat 2 and start the match."""
    host = store.request('/room', dict(op='create', deck='ST-01', first='host'))
    guest = store.request('/room', dict(op='join', code=host['code'], deck='ST-02'))
    store.request('/room', dict(op='start', code=host['code'], key=host['key']))
    code = cast(str, host['code'])
    game = cast(str, store.table.rooms.rooms[code]['game'])
    return dict(code=code, seats=[(cast(str, host['key']), None), (cast(str, guest['key']), None)], game=game)


def start_queued_room(store: host_store.Store, mode: str = 'extra') -> dict[str, Any]:
    """Match two players in a queue and return the room descriptor."""
    first = store.request('/room', dict(op='find', mode=mode, deck='ST-01'))
    second = store.request('/room', dict(op='find', mode=mode, deck='ST-02'))
    code = cast(str, first['code'])
    assert second['code'] == code and second['started'] is True
    game = cast(str, store.table.rooms.rooms[code]['game'])
    return dict(code=code, seats=[(cast(str, first['key']), None), (cast(str, second['key']), None)], game=game)


def start_friend_room(store: host_store.Store, alice: str, bob: str) -> dict[str, Any]:
    """Connect two captains as friends, challenge and start a direct match."""
    alice_tag = cast(str, social(store, alice)['tag'])
    bob_tag = cast(str, social(store, bob)['tag'])
    social(store, alice, 'request', bob_tag)
    social(store, bob, 'accept', alice_tag)
    social(store, bob)
    social(store, alice, 'challenge', bob_tag)
    bob_reply = social(store, bob, 'play', alice_tag)
    alice_reply = social(store, alice)
    code = cast(str, bob_reply['seat']['code'])
    assert alice_reply['seat']['code'] == code
    game = cast(str, store.table.rooms.rooms[code]['game'])
    return dict(
        code=code,
        seats=[(cast(str, alice_reply['seat']['key']), alice), (cast(str, bob_reply['seat']['key']), bob)],
        game=game,
    )


def poll_room(store: host_store.Store, code: str, key: str, device: str | None = None,
              **extra: Any) -> dict[str, Any]:
    """One /room poll request, returning the full reply dict."""
    body: dict[str, Any] = dict(op='poll', code=code, key=key, **extra)
    if device is not None:
        body['profileDevice'] = device
    return cast(dict[str, Any], store.request('/room', body))


def pending_room_turn(store: host_store.Store, room: dict[str, Any]) -> tuple[int, str, str | None, dict[str, Any]]:
    """Return (seat_index, key, device, state) for whichever seat holds the current decision."""
    for index, (key, device) in enumerate(room['seats']):
        state = cast(dict[str, Any], poll_room(store, room['code'], key, device)['state'])
        if state['ask']['yours']:
            return index, key, device, state
    raise AssertionError('No seat holds a pending decision.')


def move_room(store: host_store.Store, room: dict[str, Any]) -> dict[str, Any]:
    """Accept one legal move in a room and return the updated state."""
    _index, key, device, state = pending_room_turn(store, room)
    choice = state['ask']['choices'][0]['n']
    body: dict[str, Any] = dict(op='move', code=room['code'], key=key,
                                token=state['token'], decision=state['ask']['decision'], choice=choice)
    if device is not None:
        body['profileDevice'] = device
    return cast(dict[str, Any], store.request('/room', body)['state'])


def finish_room(store: host_store.Store, room: dict[str, Any]) -> dict[str, Any]:
    """Play a private ST-01 vs ST-02 match to a real game_over (seat 1 attacks, seat 2 passes)."""
    for _ in range(200):
        _index, key, device, state = pending_room_turn(store, room)
        if state['ask']['kind'] == 'game_over':
            return state
        seat_num = state['view']['seat']
        choices = state['ask']['choices']
        preferred = (
            ('keep_hand', 'attack', 'end_turn', 'no_block', 'no_counter', 'skip_trigger', 'no')
            if seat_num == 1 else
            ('keep_hand', 'no_block', 'no_counter', 'skip_trigger', 'no', 'end_turn')
        )
        pick = next((c['n'] for action in preferred for c in choices if c['do'] == action), choices[0]['n'])
        body: dict[str, Any] = dict(op='move', code=room['code'], key=key,
                                    token=state['token'], decision=state['ask']['decision'], choice=pick)
        if device is not None:
            body['profileDevice'] = device
        out = cast(dict[str, Any], store.request('/room', body))
        if out.get('finished'):
            return cast(dict[str, Any], out['state'])
    raise AssertionError('Match did not finish within 200 decisions.')


def table_keys(db: sqlite3.Connection, table: str, col: str) -> set[str]:
    """All primary keys currently stored in one row table."""
    return {row[0] for row in db.execute(f'SELECT {col} FROM {table}')}


def seat(key: str, now: float) -> dict[str, Any]:
    """A seated player without a captain, as a code-joined guest is recorded."""
    return dict(captain=None, key=key, deck='ST-01', name='P', leader='ST01-001', face='ST01-001', seen=now)


def assert_fast_matches_slow(store: host_store.Store, code: str, key: str, device: str | None = None,
                             token: str | None = None, decision: int | None = None) -> dict[str, Any]:
    """Prove an unchanged poll makes no engine call and returns the exact same dict as the slow path."""
    if token is None or decision is None:
        state = cast(dict[str, Any], poll_room(store, code, key, device)['state'])
        token = cast(str, state['token'])
        decision = cast(int, state['ask']['decision'])
    room_record = store.table.rooms.rooms[code]
    assert room_record['decision'] == decision

    with count_calls(store.table) as fast_calls:
        fast_reply = poll_room(store, code, key, device, token=token, decision=decision)
    assert fast_calls == [], fast_calls
    assert 'state' not in fast_reply

    # Clearing the remembered decision forces the exact same poll onto the engine slow path.
    room_record.pop('decision')
    with count_calls(store.table) as slow_calls:
        slow_reply = poll_room(store, code, key, device, token=token, decision=decision)
    assert slow_calls == ['decision'], slow_calls
    assert 'state' not in slow_reply
    assert fast_reply == slow_reply, (fast_reply, slow_reply)
    assert room_record['decision'] == decision
    return fast_reply


###############
# Cases
###############


def test_unchanged_poll_skips_engine_and_matches_slow_path() -> None:
    """An unchanged poll makes zero engine calls and matches the slow path across private, queued and friend rooms."""
    with stores() as (_, opened):
        store = opened()
        private = start_room(store)
        queued = start_queued_room(store)
        alice = new_captain(store)
        bob = new_captain(store)
        direct = start_friend_room(store, alice, bob)

        for room in (private, queued, direct):
            for key, device in room['seats']:
                reply = assert_fast_matches_slow(store, room['code'], key, device)
                assert reply['finished'] is False

        # After real moves, unchanged polls still skip the engine and match the slow path.
        for _ in range(3):
            move_room(store, private)
            move_room(store, direct)
        for room in (private, direct):
            for key, device in room['seats']:
                reply = assert_fast_matches_slow(store, room['code'], key, device)
                assert reply['finished'] is False


def test_opponent_move_reaches_engine_and_returns_new_state() -> None:
    """After a move by the other player, polling with the prior decision calls the engine and returns new state."""
    with stores() as (_, opened):
        store = opened()
        room = start_room(store)
        mover_idx, mover_key, mover_device, mover_state = pending_room_turn(store, room)
        other_key, other_device = room['seats'][1 - mover_idx]
        other_initial = cast(dict[str, Any], poll_room(store, room['code'], other_key, other_device)['state'])
        token = cast(str, other_initial['token'])
        d0 = cast(int, other_initial['ask']['decision'])

        # Before the move, the waiting seat's poll makes no engine call.
        with count_calls(store.table) as calls:
            unchanged = poll_room(store, room['code'], other_key, other_device, token=token, decision=d0)
        assert calls == [], calls
        assert 'state' not in unchanged

        # Acting seat makes a legal move.
        move_body: dict[str, Any] = dict(op='move', code=room['code'], key=mover_key,
                                         token=mover_state['token'], decision=mover_state['ask']['decision'],
                                         choice=mover_state['ask']['choices'][0]['n'])
        if mover_device is not None:
            move_body['profileDevice'] = mover_device
        store.request('/room', move_body)
        assert store.table.rooms.rooms[room['code']]['decision'] == d0 + 1

        # Waiting seat polls with its stale decision and gets the fresh state from the engine.
        with count_calls(store.table) as calls:
            updated = poll_room(store, room['code'], other_key, other_device, token=token, decision=d0)
        assert 'decision' in calls and 'view' in calls and 'events' in calls, calls
        assert 'state' in updated
        assert updated['state']['ask']['decision'] == d0 + 1

        # Subsequent poll with the updated decision returns to the zero-engine-call fast path.
        with count_calls(store.table) as calls:
            quiet = poll_room(store, room['code'], other_key, other_device, token=token, decision=d0 + 1)
        assert calls == [], calls
        assert 'state' not in quiet


def test_concession_rematch_and_departure_show_up_on_poll() -> None:
    """Concession, rematch readiness/start and a departed player all appear on the opponent's next poll."""
    with stores() as (_, opened):
        store = opened()

        # 1. Concession in a queued match bumps the decision so the opponent receives the game-over state.
        queued = start_queued_room(store)
        q_code = queued['code']
        q_key1, _ = queued['seats'][0]
        q_key2, _ = queued['seats'][1]
        q_state2 = cast(dict[str, Any], poll_room(store, q_code, q_key2)['state'])
        q_token, q_d0 = cast(str, q_state2['token']), cast(int, q_state2['ask']['decision'])
        assert_fast_matches_slow(store, q_code, q_key2, token=q_token, decision=q_d0)

        concede_reply = store.request('/room', dict(op='leave', code=q_code, key=q_key1))
        assert concede_reply['finished'] is True
        assert concede_reply['state']['view']['result'] == dict(winner=2, reason='concession', draw=False)
        assert store.table.rooms.rooms[q_code]['decision'] == q_d0 + 1

        with count_calls(store.table) as calls:
            opp_concede = poll_room(store, q_code, q_key2, token=q_token, decision=q_d0)
        assert 'decision' in calls and 'view' in calls, calls
        assert opp_concede['finished'] is True
        assert opp_concede['state']['ask']['decision'] == q_d0 + 1
        assert opp_concede['state']['view']['result'] == dict(winner=2, reason='concession', draw=False)
        assert_fast_matches_slow(store, q_code, q_key2, token=q_token, decision=q_d0 + 1)

        # 2. Rematch readiness and rematch launch in a finished private room.
        priv = start_room(store)
        p_code = priv['code']
        p_key1, _ = priv['seats'][0]
        p_key2, _ = priv['seats'][1]
        end_state = finish_room(store, priv)
        t1, d_end = cast(str, end_state['token']), cast(int, end_state['ask']['decision'])
        poll_room(store, p_code, p_key2)

        store.request('/room', dict(op='rematch', code=p_code, key=p_key1))
        ready_reply = assert_fast_matches_slow(store, p_code, p_key2, token=t1, decision=d_end)
        assert ready_reply['finished'] is True
        assert ready_reply['rematch'] == [True, False]
        assert ready_reply['departed'] is False

        # Second player accepts rematch -> new game with a fresh token; seat 1's old poll fetches the new state.
        launched = store.request('/room', dict(op='rematch', code=p_code, key=p_key2))
        assert launched['finished'] is False
        t2 = cast(str, launched['state']['token'])
        assert t2 != t1 and launched['state']['ask']['decision'] == 0

        with count_calls(store.table) as calls:
            seat1_new = poll_room(store, p_code, p_key1, token=t1, decision=d_end)
        assert 'decision' in calls and 'view' in calls, calls
        assert seat1_new['finished'] is False
        assert seat1_new['state']['token'] == t2
        assert seat1_new['state']['ask']['decision'] == 0

        # 3. Departed player in a finished private room shows up on the remaining seat's next poll.
        end_state2 = finish_room(store, priv)
        t2_end, d_end2 = cast(str, end_state2['token']), cast(int, end_state2['ask']['decision'])
        poll_room(store, p_code, p_key2)

        left = store.request('/room', dict(op='leave', code=p_code, key=p_key1))
        assert left == {'left': True}
        dep_reply = assert_fast_matches_slow(store, p_code, p_key2, token=t2_end, decision=d_end2)
        assert dep_reply['finished'] is True
        assert dep_reply['departed'] is True
        assert dep_reply['rematch'] == [False, False]


def test_expiry_drops_unpolled_room_within_a_second_and_saves() -> None:
    """Throttled expiry drops an unpolled expired room after ~1 s and checkpoints the deletion to SQLite."""
    with stores() as (_, opened):
        store = opened()
        active = start_room(store)
        idle = start_room(store)
        a_code, a_key = active['code'], active['seats'][0][0]
        a_state = cast(dict[str, Any], poll_room(store, a_code, a_key)['state'])
        token, decision = cast(str, a_state['token']), cast(int, a_state['ask']['decision'])

        assert table_keys(store.db, 'room_rows', 'code') == {active['code'], idle['code']}
        assert table_keys(store.db, 'game_rows', 'key') == {active['game'], idle['game']}

        # Reset the sweep timer right before aging idle so the immediate poll is guaranteed inside the 1 s window.
        store.maintain()
        # Age the idle room past its expiry deadline while nobody polls it.
        for player in store.table.rooms.rooms[idle['code']]['players']:
            player['seen'] -= 10**6

        # Within the 1-second sweep interval, polling the active room skips the full sweep and makes no engine call.
        with count_calls(store.table) as calls:
            poll_room(store, a_code, a_key, token=token, decision=decision)
        assert calls == [], calls
        assert idle['code'] in store.table.rooms.rooms

        # Once a second has elapsed, an unchanged poll of the active room drops the idle room and saves the drop.
        time.sleep(1.05)
        with count_calls(store.table) as calls:
            poll_room(store, a_code, a_key, token=token, decision=decision)
        assert calls == ['end'], calls
        assert idle['code'] not in store.table.rooms.rooms
        assert idle['game'] not in store.table.games
        assert table_keys(store.db, 'room_rows', 'code') == {active['code']}
        assert table_keys(store.db, 'game_rows', 'key') == {active['game']}
        assert host_store.read_snapshot(store.db) is not None

        # maintain() still sweeps immediately even inside the 1-second interval.
        idle2 = start_room(store)
        poll_room(store, a_code, a_key, token=token, decision=decision)
        for player in store.table.rooms.rooms[idle2['code']]['players']:
            player['seen'] -= 10**6
        store.maintain()
        assert idle2['code'] not in store.table.rooms.rooms
        assert table_keys(store.db, 'room_rows', 'code') == {active['code']}
        assert table_keys(store.db, 'game_rows', 'key') == {active['game']}


def test_512_rooms_unchanged_poll_median_under_015_ms() -> None:
    """With 512 rooms open, unchanged polls make zero engine calls and stay well under 0.15 ms median."""
    with stores() as (_, opened):
        store = opened()
        codes: list[str] = []
        for i in range(rooms.MAX_ROOMS):
            key = store.table.call('start', seats=['human', 'human'], decks=['ST-01', 'ST-02'],
                                   check_decks=False, seed=100 + i)['game']
            code = f'R{i:05d}'
            now = time.monotonic()
            store.table.rooms.rooms[code] = dict(
                players=[seat(f'a{i}', now), seat(f'b{i}', now)],
                first='roll',
                game=key,
                token='t' * 24,
                decision=0,
                complete=False,
            )
            codes.append(code)
        assert store.table.call('decision', game=store.table.rooms.rooms[codes[0]]['game'], seat=1)['decision'] == 0
        with store.db:
            store.checkpoint()

        # One steady-state warmup poll sets last_write and _last_sweep before timing.
        warm = dict(op='poll', code=codes[0], key='a0', token='t' * 24, decision=0)
        with store.table.lock:
            store.request('/room', warm)

        times: list[float] = []
        with count_calls(store.table) as calls:
            for n in range(POLLS):
                code = codes[n % len(codes)]
                body = dict(op='poll', code=code, key=f'a{int(code[1:])}', token='t' * 24, decision=0)
                started = time.perf_counter()
                with store.table.lock:
                    reply = store.request('/room', body)
                times.append((time.perf_counter() - started) * 1000)
                assert 'state' not in reply and reply['finished'] is False

        assert calls == [], calls
        times.sort()
        median, p95 = times[POLLS // 2], times[int(POLLS * 0.95)]
        assert median < 0.15, f'512-room unchanged poll median {median:.3f} ms (p95 {p95:.3f} ms) >= 0.15 ms'


###############
# Discovery (python3 -m unittest discover -s browser)
###############

CASES = (
    test_unchanged_poll_skips_engine_and_matches_slow_path,
    test_opponent_move_reaches_engine_and_returns_new_state,
    test_concession_rematch_and_departure_show_up_on_poll,
    test_expiry_drops_unpolled_room_within_a_second_and_saves,
    test_512_rooms_unchanged_poll_median_under_015_ms,
)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
