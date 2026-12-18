"""Per-row checkpoint storage in host_store and 512-room cap: incremental writes, round trips, upgrades, tamper checks and cleanup."""

###############
# Imports and constants
###############

import contextlib
import json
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


def track_writes(store: host_store.Store) -> dict[str, list[Any]]:
    """Record every row written to room_rows, game_rows, solo_rows and game_moves on this connection."""
    writes: dict[str, list[Any]] = dict(room_rows=[], game_rows=[], solo_rows=[], game_moves=[])

    def log_row(table: str, key: str) -> None:
        writes[table].append(key)

    def log_move(key: str, n: int) -> None:
        writes['game_moves'].append((key, n))

    store.db.create_function('log_row_write', 2, log_row)
    store.db.create_function('log_move_write', 2, log_move)
    for table, col in host_store.ROW_TABLES:
        for op in ('INSERT', 'UPDATE'):
            store.db.execute(
                f'CREATE TEMP TRIGGER IF NOT EXISTS track_{table}_{op.lower()} '
                f'AFTER {op} ON {table} BEGIN SELECT log_row_write({table!r}, NEW.{col}); END'
            )
    for op in ('INSERT', 'UPDATE'):
        store.db.execute(
            f'CREATE TEMP TRIGGER IF NOT EXISTS track_game_moves_{op.lower()} '
            f'AFTER {op} ON game_moves BEGIN SELECT log_move_write(NEW.key, NEW.n); END'
        )
    return writes


def clear_writes(writes: dict[str, list[Any]]) -> None:
    """Reset all tracked write lists."""
    for rows in writes.values():
        rows.clear()


def new_captain(store: host_store.Store) -> str:
    """Register a linked captain with starter decks and return its device token."""
    device = secrets.token_hex(32)
    store.request('/profile', dict(op='enable', device=device, library={}))
    return device


def solo(store: host_store.Store, device: str, op: str = 'state', **data: Any) -> dict[str, Any]:
    """One /table request for a linked captain."""
    return cast(dict[str, Any], store.request('/table', dict(profileDevice=device, op=op, **data)))


def start_solo(store: host_store.Store, device: str, first: str = 'ai', seed: int = 21) -> dict[str, Any]:
    """Start a deterministic solo game for this captain."""
    initial = solo(store, device)
    return solo(store, device, 'new', token=initial['token'], decision=initial['ask']['decision'],
                first=first, seed=seed, level='fast')


def step_solo(store: host_store.Store, device: str, state: dict[str, Any]) -> dict[str, Any]:
    """Make one solo move or one computer advance, depending on whose decision is pending."""
    if state['ask']['kind'] == 'waiting':
        return solo(store, device, 'advance', token=state['token'], decision=state['ask']['decision'])
    choice = state['ask']['choices'][0]['n']
    return solo(store, device, 'move', token=state['token'], decision=state['ask']['decision'], choice=choice)


def start_room(store: host_store.Store) -> dict[str, Any]:
    """Create a two-player private room, join seat 2 and start the match."""
    host = store.request('/room', dict(op='create', deck='ST-01', first='host'))
    guest = store.request('/room', dict(op='join', code=host['code'], deck='ST-02'))
    store.request('/room', dict(op='start', code=host['code'], key=host['key']))
    code = cast(str, host['code'])
    game = cast(str, store.table.rooms.rooms[code]['game'])
    return dict(code=code, seats=[(cast(str, host['key']), None), (cast(str, guest['key']), None)], game=game)


def social(store: host_store.Store, device: str, action: str = 'list', other: str = '') -> dict[str, Any]:
    """One /room friends request for a linked captain."""
    return cast(dict[str, Any], store.request('/room', dict(op='friends', profileDevice=device,
                                                            action=action, friend=other, deck='ST-01')))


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


def poll_room(store: host_store.Store, code: str, key: str, device: str | None = None) -> dict[str, Any]:
    """Read one seat's full room state."""
    body: dict[str, Any] = dict(op='poll', code=code, key=key)
    if device is not None:
        body['profileDevice'] = device
    return cast(dict[str, Any], store.request('/room', body)['state'])


def pending_room_turn(store: host_store.Store, room: dict[str, Any]) -> tuple[str, str | None, dict[str, Any]]:
    """Return (key, device, state) for whichever seat holds the current decision."""
    for key, device in room['seats']:
        state = poll_room(store, room['code'], key, device)
        if state['ask']['yours']:
            return key, device, state
    raise AssertionError('No seat holds a pending decision.')


def move_room(store: host_store.Store, room: dict[str, Any]) -> dict[str, Any]:
    """Accept one legal move in a multiplayer or direct friend room."""
    key, device, state = pending_room_turn(store, room)
    choice = state['ask']['choices'][0]['n']
    body: dict[str, Any] = dict(op='move', code=room['code'], key=key,
                                token=state['token'], decision=state['ask']['decision'], choice=choice)
    if device is not None:
        body['profileDevice'] = device
    return cast(dict[str, Any], store.request('/room', body)['state'])


def starter_spec(store: host_store.Store, deck_id: str) -> dict[str, Any]:
    """A full 50-card deck spec copied from a starter, as a player submits."""
    deck = next(d for d in store.table.starters if d['id'] == deck_id)
    return dict(leader=deck['leader'], cards=[list(pair) for pair in deck['cards']])


def inject_rooms(store: host_store.Store, count: int, with_games: bool = True) -> None:
    """Populate realistic room records directly in memory and flush them with one full checkpoint."""
    d1 = starter_spec(store, 'ST-01')
    d2 = starter_spec(store, 'ST-02')
    now = time.monotonic()
    for i in range(count):
        code = f'INJ{i:04d}'
        players = [
            dict(captain=None, key=f'k1_{i}', deck=d1, name=f'CapA{i}', leader=d1['leader'], face=d1['leader'], seen=now),
            dict(captain=None, key=f'k2_{i}', deck=d2, name=f'CapB{i}', leader=d2['leader'], face=d2['leader'], seen=now),
        ]
        if with_games:
            gkey = f'g{10000 + i}'
            store.table.rooms.rooms[code] = dict(players=players, first='host', game=gkey, token=f't{i:023d}')
            store.table.games[gkey] = dict(
                engine_id=f'fake_{i}',
                setup=dict(seats=['human', 'human'], first=1, check_decks=False, decks=[d1, d2], seed=i + 1),
                moves=[],
                observed={},
            )
        else:
            store.table.rooms.rooms[code] = dict(players=[players[0]], first='roll', game=None)
    with store.db:
        store.checkpoint()


def table_keys(db: sqlite3.Connection, table: str, col: str) -> set[str]:
    """All primary keys currently stored in one row table."""
    return {row[0] for row in db.execute(f'SELECT {col} FROM {table}')}


def move_rows(db: sqlite3.Connection, key: str | None = None) -> int:
    """How many rows game_moves currently holds, overall or for one game key."""
    if key is None:
        return cast(int, db.execute('SELECT count(*) FROM game_moves').fetchone()[0])
    return cast(int, db.execute('SELECT count(*) FROM game_moves WHERE key=?', (key,)).fetchone()[0])


###############
# Cases
###############


def test_one_move_with_200_rooms_writes_only_changed_rows() -> None:
    """With 200 rooms open, one move writes at most one room_rows row, one game_rows row and one game_moves row."""
    with stores() as (_, opened):
        store = opened()
        target = start_room(store)
        for _ in range(3):
            move_room(store, target)

        device = new_captain(store)
        solo_state = start_solo(store, device, first='ai', seed=21)
        for _ in range(2):
            solo_state = step_solo(store, device, solo_state)
        owner = cast(str, store.profiles.owner(device))
        solo_key = cast(str, store.solos[owner].game)

        inject_rooms(store, 199, with_games=True)
        assert len(store.table.rooms.rooms) == 200
        assert len(table_keys(store.db, 'room_rows', 'code')) == 200
        assert len(table_keys(store.db, 'game_rows', 'key')) == 201
        assert len(table_keys(store.db, 'solo_rows', 'owner')) == 1

        # Snapshot body carries only global metadata and the row-set checksum.
        snap = json.loads(store.db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
        assert snap['schema'] == host_store.SCHEMA
        assert isinstance(snap['rows'], str) and len(snap['rows']) == 64
        for moved in ('rooms', 'games', 'solos'):
            assert moved not in snap, moved

        writes = track_writes(store)

        # Polling the target room touches only its room and game rows, never any of the 199 untouched rooms.
        key, seat_device, state = pending_room_turn(store, target)
        assert set(writes['room_rows']) <= {target['code']}, writes
        assert set(writes['game_rows']) <= {target['game']}, writes
        assert writes['solo_rows'] == [], writes
        assert writes['game_moves'] == [], writes

        # One move in the target room writes at most 1 room_rows row, 1 game_rows row and 1 game_moves row.
        clear_writes(writes)
        expected_n = len(store.table.games[target['game']]['moves'])
        move_body: dict[str, Any] = dict(op='move', code=target['code'], key=key,
                                         token=state['token'], decision=state['ask']['decision'],
                                         choice=state['ask']['choices'][0]['n'])
        if seat_device is not None:
            move_body['profileDevice'] = seat_device
        store.request('/room', move_body)
        assert len(writes['room_rows']) <= 1 and writes['room_rows'] == [target['code']], writes
        assert writes['game_rows'] == [target['game']], writes
        assert writes['game_moves'] == [(target['game'], expected_n)], writes
        assert writes['solo_rows'] == [], writes

        # One move in a solo game writes zero room rows and only that captain's solo/game/move rows.
        clear_writes(writes)
        expected_solo_n = len(store.table.games[solo_key]['moves'])
        step_solo(store, device, solo_state)
        assert writes['room_rows'] == [], writes
        assert writes['solo_rows'] == [owner], writes
        assert writes['game_rows'] == [solo_key], writes
        assert writes['game_moves'] == [(solo_key, expected_solo_n)], writes

        # The 60-second safety net forces one full checkpoint without rewriting existing game_moves,
        # then returns to incremental writes on the following move.
        key, seat_device, state = pending_room_turn(store, target)
        store.last_full -= host_store.FULL_CHECKPOINT_INTERVAL
        clear_writes(writes)
        expected_n = len(store.table.games[target['game']]['moves'])
        store.request('/room', dict(op='move', code=target['code'], key=key,
                                    token=state['token'], decision=state['ask']['decision'],
                                    choice=state['ask']['choices'][0]['n']))
        assert len(writes['room_rows']) == 200
        assert len(writes['game_rows']) == 201
        assert len(writes['solo_rows']) == 1
        assert writes['game_moves'] == [(target['game'], expected_n)], writes

        key, seat_device, state = pending_room_turn(store, target)
        clear_writes(writes)
        expected_n = len(store.table.games[target['game']]['moves'])
        store.request('/room', dict(op='move', code=target['code'], key=key,
                                    token=state['token'], decision=state['ask']['decision'],
                                    choice=state['ask']['choices'][0]['n']))
        assert writes['room_rows'] == [target['code']], writes
        assert writes['game_rows'] == [target['game']], writes
        assert writes['game_moves'] == [(target['game'], expected_n)], writes
        assert writes['solo_rows'] == [], writes


def test_round_trip_with_rooms_solo_and_friend_challenge() -> None:
    """Private rooms, linked solo games and direct friend challenge rooms survive close and reopen identically."""
    with stores() as (_, opened):
        store = opened()
        private = start_room(store)
        for _ in range(4):
            move_room(store, private)

        alice = new_captain(store)
        bob = new_captain(store)
        alice_solo = start_solo(store, alice, first='ai', seed=21)
        for _ in range(4):
            alice_solo = step_solo(store, alice, alice_solo)

        direct = start_friend_room(store, alice, bob)
        assert direct['code'] in table_keys(store.db, 'room_rows', 'code')
        assert direct['game'] in table_keys(store.db, 'game_rows', 'key')
        for _ in range(4):
            move_room(store, direct)

        private_prints = [gui.Table.fingerprint(poll_room(store, private['code'], k, d)) for k, d in private['seats']]
        direct_prints = [gui.Table.fingerprint(poll_room(store, direct['code'], k, d)) for k, d in direct['seats']]
        solo_print = gui.Table.fingerprint(solo(store, alice))
        alice_seat = social(store, alice)['seat']
        bob_seat = social(store, bob)['seat']
        observed_before = {k: dict(g['observed']) for k, g in store.table.games.items()}
        counts_before = {k: len(g['moves']) for k, g in store.table.games.items()}

        store.close()
        reopened = opened()
        assert reopened.restored == 3
        assert {k: len(g['moves']) for k, g in reopened.table.games.items()} == counts_before
        assert {k: dict(g['observed']) for k, g in reopened.table.games.items()} == observed_before
        assert [gui.Table.fingerprint(poll_room(reopened, private['code'], k, d)) for k, d in private['seats']] == private_prints
        assert [gui.Table.fingerprint(poll_room(reopened, direct['code'], k, d)) for k, d in direct['seats']] == direct_prints
        assert gui.Table.fingerprint(solo(reopened, alice)) == solo_print
        assert social(reopened, alice)['seat'] == alice_seat
        assert social(reopened, bob)['seat'] == bob_seat

        # Continuing all three games survives another restart.
        move_room(reopened, private)
        move_room(reopened, direct)
        next_solo = step_solo(reopened, alice, solo(reopened, alice))
        after_private = [gui.Table.fingerprint(poll_room(reopened, private['code'], k, d)) for k, d in private['seats']]
        after_direct = [gui.Table.fingerprint(poll_room(reopened, direct['code'], k, d)) for k, d in direct['seats']]
        after_solo = gui.Table.fingerprint(next_solo)

        reopened.close()
        third = opened()
        assert third.restored == 3
        assert [gui.Table.fingerprint(poll_room(third, private['code'], k, d)) for k, d in private['seats']] == after_private
        assert [gui.Table.fingerprint(poll_room(third, direct['code'], k, d)) for k, d in direct['seats']] == after_direct
        assert gui.Table.fingerprint(solo(third, alice)) == after_solo


def test_both_older_formats_restore_and_convert() -> None:
    """Both inline-moves snapshots and count/chain snapshots restore cleanly and convert to per-row tables."""
    with stores() as (folder, opened):
        store = opened()
        private = start_room(store)
        for _ in range(4):
            move_room(store, private)
        alice = new_captain(store)
        bob = new_captain(store)
        direct = start_friend_room(store, alice, bob)
        for _ in range(3):
            move_room(store, direct)
        s = start_solo(store, alice, first='ai', seed=21)
        for _ in range(3):
            s = step_solo(store, alice, s)

        private_prints = [gui.Table.fingerprint(poll_room(store, private['code'], k, d)) for k, d in private['seats']]
        direct_prints = [gui.Table.fingerprint(poll_room(store, direct['code'], k, d)) for k, d in direct['seats']]
        solo_print = gui.Table.fingerprint(solo(store, alice))
        owner = cast(str, store.profiles.owner(alice))
        expected_counts = {k: len(g['moves']) for k, g in store.table.games.items()}
        store.close()

        db_path = folder / host_store.DB
        expected_content = host_store.content(db_path)
        clean_row_format = db_path.read_bytes()

        # Older format 1: schema 1 with inline rooms, games (inline moves) and solos; no move or row tables.
        with contextlib.closing(host_store.connect(db_path)) as db, db:
            inline_state = host_store.read_snapshot(db)
            assert inline_state is not None
            inline_state['schema'] = 1
            assert all('moves' in entry and 'count' not in entry for entry in inline_state['games'].values())
            inline_body = host_store.encode(inline_state)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (inline_body, host_store.digest(inline_body)))
            for table in ('game_moves', 'room_rows', 'game_rows', 'solo_rows'):
                db.execute(f'DROP TABLE IF EXISTS {table}')

        with contextlib.closing(host_store.connect(db_path, True)) as ro:
            loaded = host_store.read_snapshot(ro)
            assert loaded == inline_state
        assert host_store.content(db_path) == expected_content

        from_inline = opened()
        assert from_inline.restored == 3
        assert host_store.content(db_path) == expected_content
        assert [gui.Table.fingerprint(poll_room(from_inline, private['code'], k, d)) for k, d in private['seats']] == private_prints
        assert [gui.Table.fingerprint(poll_room(from_inline, direct['code'], k, d)) for k, d in direct['seats']] == direct_prints
        assert gui.Table.fingerprint(solo(from_inline, alice)) == solo_print

        raw = json.loads(from_inline.db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
        assert raw['schema'] == host_store.SCHEMA and 'rows' in raw and 'rooms' not in raw and 'games' not in raw
        assert table_keys(from_inline.db, 'room_rows', 'code') == {private['code'], direct['code']}
        assert table_keys(from_inline.db, 'game_rows', 'key') == set(expected_counts)
        assert table_keys(from_inline.db, 'solo_rows', 'owner') == {owner}
        for g_key, count in expected_counts.items():
            assert move_rows(from_inline.db, g_key) == count
        from_inline.close()

        # Older format 2: schema 1 with inline rooms/solos, count/chain games in snapshot body and game_moves table.
        db_path.write_bytes(clean_row_format)
        with contextlib.closing(host_store.connect(db_path)) as db, db:
            snap2 = json.loads(db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
            snap2['schema'] = 1
            snap2.pop('rows')
            snap2['rooms'] = {c: json.loads(b) for c, b in db.execute('SELECT code, body FROM room_rows ORDER BY code DESC')}
            snap2['games'] = {k: json.loads(b) for k, b in db.execute('SELECT key, body FROM game_rows ORDER BY key DESC')}
            snap2['solos'] = {o: json.loads(b) for o, b in db.execute('SELECT owner, body FROM solo_rows ORDER BY owner DESC')}
            body2 = host_store.encode(snap2)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (body2, host_store.digest(body2)))
            for table in ('room_rows', 'game_rows', 'solo_rows'):
                db.execute(f'DROP TABLE IF EXISTS {table}')
            rowids_before = db.execute('SELECT key, n, rowid FROM game_moves ORDER BY key, n').fetchall()

        with contextlib.closing(host_store.connect(db_path, True)) as ro:
            loaded2 = host_store.read_snapshot(ro)
            assert loaded2 is not None and loaded2['games'] == inline_state['games']
        assert host_store.content(db_path) == expected_content

        from_logged = opened()
        assert from_logged.restored == 3
        assert host_store.content(db_path) == expected_content
        assert from_logged.db.execute('SELECT key, n, rowid FROM game_moves ORDER BY key, n').fetchall() == rowids_before
        assert [gui.Table.fingerprint(poll_room(from_logged, private['code'], k, d)) for k, d in private['seats']] == private_prints
        assert [gui.Table.fingerprint(poll_room(from_logged, direct['code'], k, d)) for k, d in direct['seats']] == direct_prints
        assert gui.Table.fingerprint(solo(from_logged, alice)) == solo_print

        # Next move after conversion writes only the touched room, game and move rows.
        writes = track_writes(from_logged)
        key, _seat_device, state = pending_room_turn(from_logged, private)
        clear_writes(writes)
        from_logged.request('/room', dict(op='move', code=private['code'], key=key,
                                          token=state['token'], decision=state['ask']['decision'],
                                          choice=state['ask']['choices'][0]['n']))
        assert writes['room_rows'] == [private['code']], writes
        assert writes['game_rows'] == [private['game']], writes
        assert writes['game_moves'] == [(private['game'], expected_counts[private['game']])], writes
        assert writes['solo_rows'] == [], writes


def test_tampered_or_missing_rows_are_refused() -> None:
    """Any missing, extra, renamed or altered row in room_rows, game_rows, solo_rows or game_moves raises ValueError."""
    with stores() as (folder, opened):
        store = opened()
        first = start_room(store)
        second = start_room(store)
        for _ in range(3):
            move_room(store, first)
            move_room(store, second)
        device = new_captain(store)
        s = start_solo(store, device, first='ai', seed=21)
        for _ in range(2):
            s = step_solo(store, device, s)
        owner = cast(str, store.profiles.owner(device))
        r_code = cast(str, first['code'])
        g_key = cast(str, first['game'])
        store.close()

        db_path = folder / host_store.DB
        clean = db_path.read_bytes()

        def check_rejected(label: str, mutate: Callable[[sqlite3.Connection], object]) -> None:
            db_path.write_bytes(clean)
            with contextlib.closing(host_store.connect(db_path)) as db, db:
                mutate(db)
            with contextlib.closing(host_store.connect(db_path, True)) as ro:
                try:
                    host_store.read_snapshot(ro)
                except ValueError:
                    return
            raise AssertionError(f'read_snapshot accepted tampered database: {label}')

        def alter_room_json(db: sqlite3.Connection) -> None:
            body = json.loads(db.execute('SELECT body FROM room_rows WHERE code=?', (r_code,)).fetchone()[0])
            body['first'] = 'guest'
            db.execute('UPDATE room_rows SET body=? WHERE code=?', (host_store.encode(body), r_code))

        def alter_game_chain(db: sqlite3.Connection) -> None:
            body = json.loads(db.execute('SELECT body FROM game_rows WHERE key=?', (g_key,)).fetchone()[0])
            body['chain'] = '00' * 32
            db.execute('UPDATE game_rows SET body=? WHERE key=?', (host_store.encode(body), g_key))

        def alter_solo_json(db: sqlite3.Connection) -> None:
            body = json.loads(db.execute('SELECT body FROM solo_rows WHERE owner=?', (owner,)).fetchone()[0])
            body['finished'] = True
            db.execute('UPDATE solo_rows SET body=? WHERE owner=?', (host_store.encode(body), owner))

        def alter_rows_checksum(db: sqlite3.Connection) -> None:
            snap = json.loads(db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
            snap['rows'] = '00' * 32
            encoded = host_store.encode(snap)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (encoded, host_store.digest(encoded)))

        def strip_rows_key(db: sqlite3.Connection) -> None:
            snap = json.loads(db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
            snap.pop('rows')
            encoded = host_store.encode(snap)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (encoded, host_store.digest(encoded)))

        check_rejected('missing room row', lambda db: db.execute('DELETE FROM room_rows WHERE code=?', (r_code,)))
        check_rejected('tampered room row JSON', alter_room_json)
        check_rejected('corrupt room row text', lambda db: db.execute("UPDATE room_rows SET body='not json' WHERE code=?", (r_code,)))
        check_rejected('extra room row', lambda db: db.execute("INSERT INTO room_rows VALUES('EXTRA1', '{}')"))
        check_rejected('renamed room row', lambda db: db.execute("UPDATE room_rows SET code='OTHER1' WHERE code=?", (r_code,)))
        check_rejected('missing game row', lambda db: db.execute('DELETE FROM game_rows WHERE key=?', (g_key,)))
        check_rejected('tampered game row', alter_game_chain)
        check_rejected('extra game row', lambda db: db.execute("INSERT INTO game_rows VALUES('g999', '{}')"))
        check_rejected('missing solo row', lambda db: db.execute('DELETE FROM solo_rows WHERE owner=?', (owner,)))
        check_rejected('tampered solo row', alter_solo_json)
        check_rejected('extra solo row', lambda db: db.execute("INSERT INTO solo_rows VALUES('FFFF0000FFFF0000', '{}')"))
        check_rejected('dropped room_rows table', lambda db: db.execute('DROP TABLE room_rows'))
        check_rejected('dropped game_rows table', lambda db: db.execute('DROP TABLE game_rows'))
        check_rejected('dropped solo_rows table', lambda db: db.execute('DROP TABLE solo_rows'))
        check_rejected('dropped game_moves table', lambda db: db.execute('DROP TABLE game_moves'))
        check_rejected('altered rows checksum', alter_rows_checksum)
        check_rejected('stripped rows checksum', strip_rows_key)
        check_rejected('missing move row', lambda db: db.execute('DELETE FROM game_moves WHERE key=? AND n=1', (g_key,)))
        check_rejected('orphan move row', lambda db: db.execute(
            "INSERT INTO game_moves VALUES('g999', 0, 'act', '{}', ?)", ('00' * 32,)))

        # The untouched database still reads cleanly.
        db_path.write_bytes(clean)
        with contextlib.closing(host_store.connect(db_path, True)) as ro:
            restored = host_store.read_snapshot(ro)
            assert restored is not None
            assert set(restored['rooms']) == {first['code'], second['code']}
            assert len(restored['games'][g_key]['moves']) == 3


def test_dropped_room_rows_are_deleted_at_next_checkpoint() -> None:
    """Rows in room_rows, game_rows, solo_rows and game_moves disappear once a room or solo is dropped."""
    with stores() as (folder, opened):
        store = opened()
        first = start_room(store)
        second = start_room(store)
        for _ in range(3):
            move_room(store, first)
            move_room(store, second)

        assert table_keys(store.db, 'room_rows', 'code') == {first['code'], second['code']}
        assert table_keys(store.db, 'game_rows', 'key') == {first['game'], second['game']}
        assert (move_rows(store.db, first['game']), move_rows(store.db, second['game'])) == (3, 3)

        # Leaving the first room deletes its room_rows, game_rows and game_moves rows while leaving the second intact.
        store.request('/room', dict(op='leave', code=first['code'], key=first['seats'][0][0]))
        assert table_keys(store.db, 'room_rows', 'code') == {second['code']}
        assert table_keys(store.db, 'game_rows', 'key') == {second['game']}
        assert (move_rows(store.db, first['game']), move_rows(store.db, second['game'])) == (0, 3)
        assert host_store.read_snapshot(store.db) is not None

        # Expiring the second room via maintain() removes its rows too.
        for player in store.table.rooms.rooms[second['code']]['players']:
            player['seen'] -= 10**6
        store.maintain()
        assert table_keys(store.db, 'room_rows', 'code') == set()
        assert table_keys(store.db, 'game_rows', 'key') == set()
        assert move_rows(store.db) == 0
        assert host_store.read_snapshot(store.db) is not None

        # Discarding a solo game removes its solo_rows, game_rows and game_moves rows.
        device = new_captain(store)
        s = start_solo(store, device, first='ai', seed=21)
        for _ in range(2):
            s = step_solo(store, device, s)
        owner = cast(str, store.profiles.owner(device))
        assert table_keys(store.db, 'solo_rows', 'owner') == {owner}
        assert move_rows(store.db) == 2
        store.request('/table', dict(op='discard', profileDevice=device, token=s['token']))
        assert table_keys(store.db, 'solo_rows', 'owner') == set()
        assert table_keys(store.db, 'game_rows', 'key') == set()
        assert move_rows(store.db) == 0
        assert host_store.read_snapshot(store.db) is not None

        # A room that expires while the host is stopped is cleaned from every row table on startup.
        third = start_room(store)
        for _ in range(3):
            move_room(store, third)
        store.close()

        db_path = folder / host_store.DB
        with contextlib.closing(host_store.connect(db_path)) as db, db:
            snap = json.loads(db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
            snap['saved'] -= 10000
            encoded = host_store.encode(snap)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (encoded, host_store.digest(encoded)))

        reopened = opened()
        assert reopened.restored == 0
        assert table_keys(reopened.db, 'room_rows', 'code') == set()
        assert table_keys(reopened.db, 'game_rows', 'key') == set()
        assert move_rows(reopened.db) == 0


def test_room_cap_accepts_512_and_refuses_513() -> None:
    """Room MAX_ROOMS (512) is accepted and room MAX_ROOMS + 1 (513) is refused for create, find and friend play."""
    assert rooms.MAX_ROOMS == 512
    with stores() as (_, opened):
        store = opened()
        alice = new_captain(store)
        bob = new_captain(store)
        alice_tag = cast(str, social(store, alice)['tag'])
        bob_tag = cast(str, social(store, bob)['tag'])
        social(store, alice, 'request', bob_tag)
        social(store, bob, 'accept', alice_tag)
        social(store, bob)
        social(store, alice, 'challenge', bob_tag)

        inject_rooms(store, rooms.MAX_ROOMS - 2, with_games=False)
        assert len(store.table.rooms.rooms) == rooms.MAX_ROOMS - 2

        room_511 = store.request('/room', dict(op='create', deck='ST-01'))
        assert len(store.table.rooms.rooms) == rooms.MAX_ROOMS - 1

        room_512 = store.request('/room', dict(op='create', deck='ST-01'))
        assert len(store.table.rooms.rooms) == rooms.MAX_ROOMS
        assert len(table_keys(store.db, 'room_rows', 'code')) == rooms.MAX_ROOMS

        def expect_full(fn: Callable[[], object]) -> None:
            try:
                fn()
            except ValueError as err:
                assert 'This server is full.' in str(err), str(err)
                return
            raise AssertionError('Expected server-full refusal at MAX_ROOMS + 1')

        # Room 513 is refused by create, find and friend challenge play.
        expect_full(lambda: store.request('/room', dict(op='create', deck='ST-01')))
        expect_full(lambda: store.request('/room', dict(op='find', mode='extra', deck='ST-01')))
        social(store, alice)
        expect_full(lambda: social(store, bob, 'play', alice_tag))
        assert len(store.table.rooms.rooms) == rooms.MAX_ROOMS

        # Leaving one room opens slot 512 for a friend challenge, and 513 is refused again.
        store.request('/room', dict(op='leave', code=room_512['code'], key=room_512['key']))
        assert len(store.table.rooms.rooms) == rooms.MAX_ROOMS - 1
        social(store, alice)
        played = social(store, bob, 'play', alice_tag)
        assert played['seat']['code'] in table_keys(store.db, 'room_rows', 'code')
        assert len(store.table.rooms.rooms) == rooms.MAX_ROOMS
        expect_full(lambda: store.request('/room', dict(op='create', deck='ST-01')))
        assert room_511['code'] in table_keys(store.db, 'room_rows', 'code')
        assert host_store.read_snapshot(store.db) is not None


###############
# Discovery (python3 -m unittest discover -s browser)
###############

CASES = (
    test_one_move_with_200_rooms_writes_only_changed_rows,
    test_round_trip_with_rooms_solo_and_friend_challenge,
    test_both_older_formats_restore_and_convert,
    test_tampered_or_missing_rows_are_refused,
    test_dropped_room_rows_are_deleted_at_next_checkpoint,
    test_room_cap_accepts_512_and_refuses_513,
)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
