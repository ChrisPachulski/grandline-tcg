"""Incremental move log in host_store: per-move appends, round trips, old-format upgrades, tamper checks and cleanup."""

###############
# Imports and constants
###############

import contextlib
import json
import secrets
import sqlite3
import subprocess
import tempfile
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import gui, host_store
else:
    import gui
    import host_store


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


def track_inserts(store: host_store.Store) -> list[tuple[str, int]]:
    """Record every (key, n) row inserted into game_moves on this connection."""
    inserted: list[tuple[str, int]] = []

    def record(key: str, n: int) -> None:
        inserted.append((key, n))

    store.db.create_function('log_move_insert', 2, record)
    store.db.execute(
        'CREATE TEMP TRIGGER IF NOT EXISTS count_move_inserts AFTER INSERT ON game_moves '
        'BEGIN SELECT log_move_insert(NEW.key, NEW.n); END'
    )
    return inserted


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
    return dict(code=code, keys=[cast(str, host['key']), cast(str, guest['key'])], game=game)


def poll_room(store: host_store.Store, code: str, key: str) -> dict[str, Any]:
    """Read one seat's full room state."""
    return cast(dict[str, Any], store.request('/room', dict(op='poll', code=code, key=key))['state'])


def pending_room_turn(store: host_store.Store, room: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Return the (key, state) for whichever seat holds the current decision."""
    for key in room['keys']:
        state = poll_room(store, room['code'], key)
        if state['ask']['yours']:
            return key, state
    raise AssertionError('No seat holds a pending decision.')


def move_room(store: host_store.Store, room: dict[str, Any]) -> dict[str, Any]:
    """Accept one legal move in a multiplayer room."""
    key, state = pending_room_turn(store, room)
    choice = state['ask']['choices'][0]['n']
    reply = store.request('/room', dict(op='move', code=room['code'], key=key,
                                        token=state['token'], decision=state['ask']['decision'], choice=choice))
    return cast(dict[str, Any], reply['state'])


def move_rows(db: sqlite3.Connection, key: str | None = None) -> int:
    """How many rows game_moves currently holds, overall or for one game key."""
    if key is None:
        return cast(int, db.execute('SELECT count(*) FROM game_moves').fetchone()[0])
    return cast(int, db.execute('SELECT count(*) FROM game_moves WHERE key=?', (key,)).fetchone()[0])


###############
# Cases
###############


def test_one_move_inserts_one_row_regardless_of_open_games() -> None:
    """A checkpoint after one move inserts exactly one game_moves row, however many games are open."""
    with stores() as (_, opened):
        store = opened()
        target = start_room(store)
        for _ in range(3):
            move_room(store, target)
        inserted = track_inserts(store)

        # Polling writes a checkpoint without adding moves, so zero game_moves rows are inserted.
        key, state = pending_room_turn(store, target)
        assert inserted == [], inserted
        store.request('/room', dict(op='move', code=target['code'], key=key,
                                    token=state['token'], decision=state['ask']['decision'],
                                    choice=state['ask']['choices'][0]['n']))
        assert inserted == [(target['game'], 3)], inserted

        # Open many more rooms and linked solo games with moves of their own.
        for _ in range(5):
            extra = start_room(store)
            for _ in range(3):
                move_room(store, extra)
        solos: list[tuple[str, dict[str, Any], str]] = []
        for seed in (21, 33):
            device = new_captain(store)
            s = start_solo(store, device, first='ai', seed=seed)
            for _ in range(3):
                s = step_solo(store, device, s)
            owner = cast(str, store.profiles.owner(device))
            solos.append((device, s, cast(str, store.solos[owner].game)))

        total_moves = sum(len(g['moves']) for g in store.table.games.values())
        assert len(store.table.games) == 8 and total_moves >= 25, (len(store.table.games), total_moves)
        assert move_rows(store.db) == total_moves

        # One more move in the first room still inserts exactly one row.
        inserted.clear()
        key, state = pending_room_turn(store, target)
        assert inserted == [], inserted
        expected_n = len(store.table.games[target['game']]['moves'])
        store.request('/room', dict(op='move', code=target['code'], key=key,
                                    token=state['token'], decision=state['ask']['decision'],
                                    choice=state['ask']['choices'][0]['n']))
        assert inserted == [(target['game'], expected_n)], inserted

        # One more move in a linked solo game also inserts exactly one row.
        device, s, solo_key = solos[0]
        expected_solo_n = len(store.table.games[solo_key]['moves'])
        inserted.clear()
        step_solo(store, device, s)
        assert inserted == [(solo_key, expected_solo_n)], inserted

        # Each game_rows entry carries count and chain instead of inline moves.
        game_rows = {k: json.loads(b) for k, b in store.db.execute('SELECT key, body FROM game_rows')}
        assert set(game_rows) == set(store.table.games), (set(game_rows), set(store.table.games))
        for g_key, entry in game_rows.items():
            assert 'moves' not in entry, g_key
            assert entry['count'] == len(store.table.games[g_key]['moves']), g_key
            assert isinstance(entry['chain'], str) and len(entry['chain']) == 64, g_key

        # After closing and reopening, in-memory saved tracking matches disk: startup rewrites zero rows,
        # and the next move still inserts exactly one row.
        rowids_before = store.db.execute('SELECT key, n, rowid FROM game_moves ORDER BY key, n').fetchall()
        store.close()
        reopened = opened()
        assert reopened.restored == 8
        assert reopened.db.execute('SELECT key, n, rowid FROM game_moves ORDER BY key, n').fetchall() == rowids_before
        reopened_inserts = track_inserts(reopened)
        key, state = pending_room_turn(reopened, target)
        assert reopened_inserts == [], reopened_inserts
        next_n = len(reopened.table.games[target['game']]['moves'])
        reopened.request('/room', dict(op='move', code=target['code'], key=key,
                                       token=state['token'], decision=state['ask']['decision'],
                                       choice=state['ask']['choices'][0]['n']))
        assert reopened_inserts == [(target['game'], next_n)], reopened_inserts


def test_round_trip_preserves_open_games_and_boards() -> None:
    """Open multiplayer rooms and solo games survive close and reopen with identical boards and proofs."""
    with stores() as (_, opened):
        store = opened()
        rooms = [start_room(store), start_room(store)]
        for _ in range(5):
            move_room(store, rooms[0])
        for _ in range(4):
            move_room(store, rooms[1])

        alice = new_captain(store)
        alice_state = start_solo(store, alice, first='ai', seed=21)
        for _ in range(4):
            alice_state = step_solo(store, alice, alice_state)

        bob = new_captain(store)
        bob_state = start_solo(store, bob, first='you', seed=7)
        for _ in range(3):
            bob_state = step_solo(store, bob, bob_state)

        room_prints = [
            [gui.Table.fingerprint(poll_room(store, r['code'], k)) for k in r['keys']]
            for r in rooms
        ]
        solo_prints = [gui.Table.fingerprint(solo(store, d)) for d in (alice, bob)]
        observed_before = {k: dict(g['observed']) for k, g in store.table.games.items()}
        counts_before = {k: len(g['moves']) for k, g in store.table.games.items()}

        store.close()
        reopened = opened()
        assert reopened.restored == 4
        assert {k: len(g['moves']) for k, g in reopened.table.games.items()} == counts_before
        assert {k: dict(g['observed']) for k, g in reopened.table.games.items()} == observed_before

        for room, expected in zip(rooms, room_prints):
            actual = [gui.Table.fingerprint(poll_room(reopened, room['code'], k)) for k in room['keys']]
            assert actual == expected
        for device, expected in zip((alice, bob), solo_prints):
            assert gui.Table.fingerprint(solo(reopened, device)) == expected

        # Continuing after reopen also survives a second restart.
        move_room(reopened, rooms[0])
        alice_next = step_solo(reopened, alice, solo(reopened, alice))
        after_room = [gui.Table.fingerprint(poll_room(reopened, rooms[0]['code'], k)) for k in rooms[0]['keys']]
        after_alice = gui.Table.fingerprint(alice_next)

        reopened.close()
        third = opened()
        assert [gui.Table.fingerprint(poll_room(third, rooms[0]['code'], k)) for k in rooms[0]['keys']] == after_room
        assert gui.Table.fingerprint(solo(third, alice)) == after_alice


def test_old_format_snapshot_restores_and_converts() -> None:
    """An old-format snapshot body with inline moves restores cleanly and converts on checkpoint."""
    with stores() as (folder, opened):
        store = opened()
        room = start_room(store)
        for _ in range(4):
            move_room(store, room)
        device = new_captain(store)
        s = start_solo(store, device, first='ai', seed=21)
        for _ in range(3):
            s = step_solo(store, device, s)

        room_prints = [gui.Table.fingerprint(poll_room(store, room['code'], k)) for k in room['keys']]
        solo_print = gui.Table.fingerprint(solo(store, device))
        owner = cast(str, store.profiles.owner(device))
        expected_counts = {
            room['game']: len(store.table.games[room['game']]['moves']),
            cast(str, store.solos[owner].game): len(store.table.games[cast(str, store.solos[owner].game)]['moves']),
        }
        store.close()

        # Rewrite the database into the previous build's format: inline moves and no game_moves table.
        db_path = folder / host_store.DB
        with contextlib.closing(host_store.connect(db_path)) as db, db:
            legacy = host_store.read_snapshot(db)
            assert legacy is not None
            assert all('moves' in entry and 'count' not in entry for entry in legacy['games'].values())
            legacy_body = host_store.encode(legacy)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (legacy_body, host_store.digest(legacy_body)))
            db.execute('DROP TABLE game_moves')

        with contextlib.closing(host_store.connect(db_path, True)) as ro:
            loaded = host_store.read_snapshot(ro)
            assert loaded is not None and loaded['games'] == legacy['games']
        legacy_content = host_store.content(db_path)

        # Opening the Store restores both games and its startup checkpoint converts them to the move log.
        reopened = opened()
        assert reopened.restored == 2
        assert host_store.content(db_path) == legacy_content
        assert [gui.Table.fingerprint(poll_room(reopened, room['code'], k)) for k in room['keys']] == room_prints
        assert gui.Table.fingerprint(solo(reopened, device)) == solo_print

        game_rows = {k: json.loads(b) for k, b in reopened.db.execute('SELECT key, body FROM game_rows')}
        assert set(game_rows) == set(expected_counts), (set(game_rows), set(expected_counts))
        for g_key, count in expected_counts.items():
            assert 'moves' not in game_rows[g_key]
            assert game_rows[g_key]['count'] == count
            assert move_rows(reopened.db, g_key) == count

        # The next move after conversion appends a single row and survives another restart.
        inserted = track_inserts(reopened)
        key, state = pending_room_turn(reopened, room)
        assert inserted == [], inserted
        reopened.request('/room', dict(op='move', code=room['code'], key=key,
                                       token=state['token'], decision=state['ask']['decision'],
                                       choice=state['ask']['choices'][0]['n']))
        assert inserted == [(room['game'], expected_counts[room['game']])], inserted
        final_prints = [gui.Table.fingerprint(poll_room(reopened, room['code'], k)) for k in room['keys']]

        reopened.close()
        final = opened()
        assert [gui.Table.fingerprint(poll_room(final, room['code'], k)) for k in room['keys']] == final_prints
        assert gui.Table.fingerprint(solo(final, device)) == solo_print


def test_tampered_or_missing_move_row_makes_read_snapshot_raise() -> None:
    """Missing, extra, renumbered or altered game_moves rows make read_snapshot raise ValueError."""
    with stores() as (folder, opened):
        store = opened()
        room = start_room(store)
        for _ in range(4):
            move_room(store, room)
        g_key = cast(str, room['game'])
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

        check_rejected('missing middle row', lambda db: db.execute('DELETE FROM game_moves WHERE key=? AND n=1', (g_key,)))
        check_rejected('missing last row', lambda db: db.execute('DELETE FROM game_moves WHERE key=? AND n=3', (g_key,)))
        check_rejected('altered op', lambda db: db.execute("UPDATE game_moves SET op='ai' WHERE key=? AND n=0", (g_key,)))
        check_rejected('altered args', lambda db: db.execute("UPDATE game_moves SET args='{}' WHERE key=? AND n=0", (g_key,)))
        check_rejected('altered proof', lambda db: db.execute('UPDATE game_moves SET proof=? WHERE key=? AND n=0', ('00' * 32, g_key)))
        check_rejected('extra row', lambda db: db.execute(
            "INSERT INTO game_moves VALUES(?, 4, 'act', '{}', ?)", (g_key, '00' * 32)))
        check_rejected('renumbered n', lambda db: db.execute('UPDATE game_moves SET n=99 WHERE key=? AND n=3', (g_key,)))
        check_rejected('dropped table', lambda db: db.execute('DROP TABLE game_moves'))

        def corrupt_chain(db: sqlite3.Connection) -> None:
            body = json.loads(db.execute('SELECT body FROM game_rows WHERE key=?', (g_key,)).fetchone()[0])
            body['chain'] = '00' * 32
            db.execute('UPDATE game_rows SET body=? WHERE key=?', (host_store.encode(body), g_key))
            # Re-sign the row set so the move-chain check itself, not only the row checksum, must reject it.
            entries = {
                (table, k): host_store.row_entry(table, k, b)
                for table, col in host_store.ROW_TABLES
                for k, b in db.execute(f'SELECT {col}, body FROM {table}')
            }
            snap = json.loads(db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
            snap['rows'] = host_store.row_checksum(entries)
            encoded = host_store.encode(snap)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (encoded, host_store.digest(encoded)))

        check_rejected('mismatched chain in game_rows', corrupt_chain)

        # The untouched database still reads cleanly.
        db_path.write_bytes(clean)
        with contextlib.closing(host_store.connect(db_path, True)) as ro:
            restored = host_store.read_snapshot(ro)
            assert restored is not None and len(restored['games'][g_key]['moves']) == 4


def test_dropped_room_rows_are_deleted_at_next_checkpoint() -> None:
    """Rows for rooms and solo games dropped by leave, expiry, restart expiry or discard are deleted."""
    with stores() as (folder, opened):
        store = opened()
        first = start_room(store)
        second = start_room(store)
        for _ in range(3):
            move_room(store, first)
            move_room(store, second)
        assert (move_rows(store.db, first['game']), move_rows(store.db, second['game'])) == (3, 3)

        # Leaving the first room deletes only its rows at the next checkpoint.
        store.request('/room', dict(op='leave', code=first['code'], key=first['keys'][0]))
        assert (move_rows(store.db, first['game']), move_rows(store.db, second['game'])) == (0, 3)

        # Expiring the second room via maintain() deletes its rows too.
        for player in store.table.rooms.rooms[second['code']]['players']:
            player['seen'] -= 10**6
        store.maintain()
        assert move_rows(store.db) == 0

        # Discarding a solo game deletes its rows.
        device = new_captain(store)
        s = start_solo(store, device, first='ai', seed=21)
        for _ in range(2):
            s = step_solo(store, device, s)
        assert move_rows(store.db) == 2
        store.request('/table', dict(op='discard', profileDevice=device, token=s['token']))
        assert move_rows(store.db) == 0

        # A room that expires while the host is stopped has its rows cleaned up at startup checkpoint.
        third = start_room(store)
        for _ in range(3):
            move_room(store, third)
        assert move_rows(store.db, third['game']) == 3
        store.close()

        db_path = folder / host_store.DB
        with contextlib.closing(host_store.connect(db_path)) as db, db:
            body = json.loads(db.execute('SELECT body FROM snapshot WHERE id=1').fetchone()[0])
            body['saved'] -= 10000
            encoded = host_store.encode(body)
            db.execute('UPDATE snapshot SET body=?, proof=? WHERE id=1', (encoded, host_store.digest(encoded)))

        reopened = opened()
        assert reopened.restored == 0
        assert move_rows(reopened.db) == 0


###############
# Discovery (python3 -m unittest discover -s browser)
###############

CASES = (
    test_one_move_inserts_one_row_regardless_of_open_games,
    test_round_trip_preserves_open_games_and_boards,
    test_old_format_snapshot_restores_and_converts,
    test_tampered_or_missing_move_row_makes_read_snapshot_raise,
    test_dropped_room_rows_are_deleted_at_next_checkpoint,
)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
