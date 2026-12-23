"""Progress kept on the Mac: whole-library import, captains, reconnect codes, open games and the desktop server."""

###############
# Imports and constants
###############

import contextlib
import functools
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import desktop, friends, gui, host_profiles, host_store
else:
    import desktop
    import friends
    import gui
    import host_profiles
    import host_store

ROOT = Path(__file__).resolve().parents[1]
STATE = 'Library/Application Support/dev.grandline.client'


###############
# Library records as a browser keeps them
###############


def match(token: str, finished: int, winner: int = 1, mode: str = 'bot', level: str = 'fast') -> dict:
    """A finished game as the browser's match list stores it."""
    return dict(token=token, settings=dict(mode=mode, level=level, deck='ST-01', opponent='ST-02', first='you', seed=3),
                seat=1, turn=7, you='ST01-001', opponent='ST02-001', finished=finished,
                result=dict(draw=False, winner=winner, reason='life'))


def receipt(mode: str, won: bool, completed: int, kind: str | None = None, before: int = 0, after: int = 0,
            opponent: str | None = None, face: str | None = None) -> dict:
    """A Voyage receipt as the browser stores it."""
    return dict(mode=mode, won=won, kind=kind, before=before, after=after, you='ST01-001', turn=7, completed=completed,
                draw=False, opponent=opponent, face=face, conceded=False)


def library(table: gui.Table) -> dict:
    """A browser library with a captain, a deck, three matches, a receipt-only ranked win and a started draft."""
    starter = host_profiles.starter_collection(table)
    return dict(
        captain=dict(name='Reef', face='ST01-001', xp=350, packs=2, owned={**starter, 'OP01-025': 2},
                     awards={'a1': 150, 'a2': 100}, claimed={'First voyage': True},
                     last=dict(name='Sunrise', picks=['OP01-025']), sky=1, mat=0, sleeve=2, started=True),
        decks=[dict(id='a'*32, name='East Blue', deck=dict(leader='ST01-001', cards=[['ST01-002', 4]]), legal=False, dirty=False)],
        matches=[match('a2', 2000, winner=2), match('a1', 1000), match('a0', 500, mode='guided')],
        voyage=dict(deck=3, draft=0, swap='2026-12-16', receipts={
            'a0': receipt('guided', True, 501), 'a1': receipt('bot', True, 1001), 'a2': receipt('bot', False, 2001),
            'a9': receipt('extra_ranked', True, 3000, 'deck', 2, 3, 'Dawn', 'ST02-001')}),
        drafts={'OP-01': dict(edition='OP-01', seed=14, picks=[0]*12, results={}, chosen=[], opponent=1), 'OP-04': None})


###############
# Store helpers
###############


@contextlib.contextmanager
def stores() -> Iterator[tuple[Path, Callable[..., host_store.Store]]]:
    """A temporary folder and a function that opens the captains' store there on one engine."""
    with contextlib.ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        proc = stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))

        def opened(strict: bool = True) -> host_store.Store:
            store = host_store.Store(folder/'host', gui.Table(proc, restart=lambda: proc), strict=strict)
            stack.callback(store.close)
            return store

        yield folder, opened


def profile(store: host_store.Store, op: str, device: str, **body: Any) -> dict:
    """One /profile request."""
    return cast(dict, store.request('/profile', dict(op=op, device=device, **body)))


def enable(store: host_store.Store, lib: dict | None = None) -> tuple[str, dict]:
    """A new device sends its library and gets a captain."""
    device = secrets.token_hex(32)
    return device, profile(store, 'enable', device, library=library(store.table) if lib is None else lib)


def captains(store: host_store.Store) -> int:
    """How many captains the store holds."""
    return store.db.execute('SELECT count(*) FROM captains').fetchone()[0]


def solo(store: host_store.Store, device: str, op: str = 'state', **data: Any) -> dict:
    """One /table request for this device's captain."""
    return cast(dict, store.request('/table', dict(profileDevice=device, op=op, **data)))


def refused(call: Callable[[], object], reason: str) -> bool:
    """Whether the call raises ValueError (or RuntimeError) mentioning the reason."""
    try:
        call()
    except (ValueError, RuntimeError) as error:
        return reason in str(error)
    return False


###############
# Desktop server helpers
###############


def play(table: gui.Table, **command: Any) -> dict:
    """One command to a browser-only solo table."""
    return cast(dict, table.update(command))


def rewrite(db_path: Path, change: Callable[[dict], None]) -> dict:
    """Change the saved snapshot in place, with a matching checksum, and return it."""
    with contextlib.closing(host_store.connect(db_path)) as db, db:
        state = host_store.read_snapshot(db)
        assert state is not None
        change(state)
        body = host_store.encode(state)
        db.execute('UPDATE snapshot SET body=?, proof=?', (body, host_store.digest(body)))
        db.execute('DELETE FROM game_moves')
    return state


def open_game(store: host_store.Store, device: str) -> None:
    """Start a linked solo game and make one move, so the snapshot holds an engine game."""
    s = solo(store, device)
    s = solo(store, device, 'new', token=s['token'], decision=s['ask']['decision'], seed=4)
    solo(store, device, 'move', token=s['token'], decision=s['ask']['decision'], choice=0)


def free_port() -> int:
    """A loopback port nobody listens on now."""
    with contextlib.closing(socket.socket()) as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def launch(stack: contextlib.ExitStack, home: Path, port: int | None = None) -> tuple[subprocess.Popen, str]:
    """The packaged server with a temporary home, a test port and loopback standing in for Wi-Fi."""
    env = dict(os.environ, HOME=str(home), GRANDLINE_CARDS=str(ROOT/'assets/cards'), GRANDLINE_PORT=str(port or free_port()),
               PYTHONDONTWRITEBYTECODE='1', GRANDLINE_SHARE_ADDRESS='127.0.0.1', GRANDLINE_SHARE_NAME='LocalHost')
    app = subprocess.Popen([sys.executable, '-B', '-u', str(ROOT/'browser/desktop.py')], stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)

    def finish() -> None:
        if app.poll() is None:
            app.stdin.close()
            app.wait(timeout=15)
        app.stdout.close()
        app.stderr.close()

    stack.callback(finish)
    line = app.stdout.readline()
    assert line, app.stderr.read().decode()
    return app, f'http://127.0.0.1:{int(line)}'


def call(url: str, path: str, body: dict | None = None, host: str | None = None, origin: str | None = None) -> dict:
    """A JSON request to the desktop server or its guest listener."""
    headers = {'Content-Type': 'application/json', 'Origin': origin or url, **({'Host': host} if host else {})}
    req = urllib.request.Request(url+path, data=None if body is None else json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.load(response)


def status(url: str, path: str, host: str, origin: str | None = None, body: dict | None = None) -> int:
    """The HTTP status of a request with exactly these Host and Origin headers."""
    port = int(url.rsplit(':', 1)[1])
    with contextlib.closing(http.client.HTTPConnection('127.0.0.1', port, timeout=10)) as conn:
        headers = {'Host': host, 'Content-Type': 'application/json', **({'Origin': origin} if origin else {})}
        conn.request('GET' if body is None else 'POST', path, body=None if body is None else json.dumps(body), headers=headers)
        response = conn.getresponse()
        response.read()
        return response.status


def stop(app: subprocess.Popen) -> int:
    """Close the app's input, as the window does on quit, and return its exit status."""
    app.stdin.close()
    return app.wait(timeout=15)


###############
# Store cases
###############


def test_whole_library_is_kept() -> None:
    """Every part of an imported library is stored, with results oldest first and receipt-only rows marked."""
    with stores() as (_, opened):
        store = opened()
        device, reply = enable(store)
        record = reply['profile']
        source = library(store.table)
        assert {k: record['captain'][k] for k in source['captain']} == source['captain']
        assert (record['decks']['a'*32]['name'], record['decks']['a'*32]['version']) == ('East Blue', 1)
        assert [r['token'] for r in record['results']] == ['a0', 'a1', 'a2', 'a9']
        by = {r['token']: r for r in record['results']}
        assert (by['a1']['name'], by['a1']['human'], by['a1']['result']['winner']) == ('Computer', False, 1)
        assert by['a0']['mode'] == 'guided' and by['a9']['unlisted'] is True
        assert (by['a9']['name'], by['a9']['face'], by['a9']['after'], by['a9']['human']) == ('Dawn', 'ST02-001', 3, True)
        assert (record['rank'], record['draftRank'], record['swap']) == (3, 0, '2026-12-16')
        assert record['drafts'] == {'OP-01': dict(edition='OP-01', seed=14, picks=[0]*12, chosen=[], leader=None,
                                                  results={}, version=1)}
        assert profile(store, 'read', device)['owner'] == reply['owner']


def test_drawn_matches_move_with_the_library() -> None:
    """The engine reports a draw as winner 0. It moves as a draw, listed or known only from its receipt."""
    with stores() as (_, opened):
        store = opened()
        lib = library(store.table)
        lib['matches'].append(dict(match('a5', 3000), result=dict(draw=True, winner=0, reason='draw')))
        lib['voyage']['receipts']['a6'] = dict(receipt('bot', False, 4000), draw=True)
        _, reply = enable(store, lib)
        by = {r['token']: r['result'] for r in reply['profile']['results']}
        assert by['a5'] == dict(draw=True, winner=0, reason='draw')
        assert (by['a6']['draw'], by['a6']['winner']) == (True, 0)
        lib['matches'][-1]['result']['winner'] = False
        assert refused(lambda: enable(store, lib), 'History could not be moved')


def test_retry_after_a_lost_reply_adds_nothing() -> None:
    """Sending the same library again from the same device returns the same captain and adds nothing."""
    with stores() as (_, opened):
        store = opened()
        device, first = enable(store)
        again = profile(store, 'enable', device, library=library(store.table))
        assert (again['owner'], again['profile']) == (first['owner'], first['profile'])
        assert captains(store) == 1


def test_invalid_library_stores_nothing() -> None:
    """A part that fails its check is named, and no captain is stored."""
    with stores() as (_, opened):
        store = opened()
        lib = library(store.table)
        lib['decks'][0]['deck']['cards'] = [['ZZ99-999', 4]]
        assert refused(lambda: enable(store, lib), 'Decks could not be moved')
        lib = library(store.table)
        lib['captain']['xp'] = 'lots'
        assert refused(lambda: enable(store, lib), 'Captain could not be moved')
        assert captains(store) == 0


def test_new_captain_has_the_starter_cards() -> None:
    """A browser with nothing local gets the starter collection, one pack and no results."""
    with stores() as (_, opened):
        store = opened()
        _, reply = enable(store, {})
        captain = reply['profile']['captain']
        assert captain['owned'] == host_profiles.starter_collection(store.table) and len(captain['owned']) > 20
        assert (captain['packs'], captain['xp'], reply['profile']['results']) == (1, 0, [])


def test_guided_match_never_counts_toward_a_claim() -> None:
    """Lessons never open a bounty; a claimed bounty stays claimed after import."""
    with stores() as (_, opened):
        store = opened()
        lessons = dict(matches=[match('g1', 1000, mode='guided')], voyage=dict(receipts={'g1': receipt('guided', True, 1000)}))
        device, _ = enable(store, lessons)
        claim = dict(claim='First voyage', nonce=secrets.token_hex(16))
        assert refused(lambda: profile(store, 'claim', device, **claim), 'unavailable')
        device, reply = enable(store)
        assert reply['profile']['captain']['claimed']['First voyage'] is True
        assert refused(lambda: profile(store, 'claim', device, **dict(claim, nonce=secrets.token_hex(16))), 'already claimed')


def test_imported_result_is_never_paid_twice() -> None:
    """A match token already in a captain's results is not settled again; a new one is."""
    with stores() as (_, opened):
        store = opened()
        _, reply = enable(store)
        owner = reply['owner']
        room = dict(players=[dict(captain=owner, leader='ST01-001'), dict(name='Computer', leader='ST02-001', face='ST02-001')])

        def settle(token: str) -> dict:
            state = dict(token=token, settings=dict(mode='bot'), view=dict(turn=5, result=dict(draw=False, winner=1, reason='life')))
            with store.db:
                store.profiles.settle(room, state, 4000)
            return store.profiles.read(owner)

        before = store.profiles.read(owner)
        after = settle('a1')
        assert (after['captain']['xp'], len(after['results'])) == (before['captain']['xp'], len(before['results']))
        after = settle('fresh')
        assert (after['captain']['xp'], len(after['results'])) == (before['captain']['xp']+150, len(before['results'])+1)


def test_reconnect_code_moves_devices_and_removes_only_untouched_leftovers() -> None:
    """A code puts a fresh device or a linked one on an old captain; only an unused captain it leaves is removed."""
    with stores() as (_, opened):
        store = opened()
        _, reply = enable(store)
        owner = reply['owner']
        assert [c['name'] for c in store.profiles.captains()] == ['Reef']
        fresh = secrets.token_hex(32)
        assert profile(store, 'link', fresh, code=store.profiles.pair(owner)['code'])['owner'] == owner
        automatic, _ = enable(store, {})
        assert captains(store) == 2
        moved = profile(store, 'link', automatic, code=store.profiles.pair(owner)['code'])
        assert (moved['owner'], moved['devices']) == (owner, 3)
        assert captains(store) == 1, 'the untouched captain it left is gone'
        played, kept = enable(store, dict(captain=dict(name='Tide', face='ST01-001', xp=100, packs=2, owned={})))
        profile(store, 'link', played, code=store.profiles.pair(owner)['code'])
        assert captains(store) == 2, 'a captain with progress stays and is listed on the Mac'
        assert 'Tide' in [c['name'] for c in store.profiles.captains()]
        assert refused(lambda: profile(store, 'link', played, code='0'*16), 'expired')
        assert store.profiles.read(owner)['captain']['xp'] == 350
        assert store.profiles.read(kept['owner'])['captain']['xp'] == 100


def test_changed_card_data_with_an_open_game_keeps_captains() -> None:
    """An open game that no longer replays is set aside whole; captains, results and friends stay."""
    with stores() as (folder, opened):
        store = opened()
        device, reply = enable(store)
        s = solo(store, device)
        s = solo(store, device, 'new', token=s['token'], decision=s['ask']['decision'], seed=4)
        solo(store, device, 'move', token=s['token'], decision=s['ask']['decision'], choice=0)
        link = 'A'*16+':'+reply['owner']
        store.table.rooms.friends.links[link] = {'from': 'A'*16, 'to': reply['owner'], 'accepted': True, 'names': {}}
        with store.db:
            store.checkpoint()
        store.close()
        def changed(state: dict) -> None:
            state['version'] = 'an earlier card update'
            next(iter(state['games'].values()))['moves'][-1][2] = '00'*32
        state = rewrite(folder/'host'/host_store.DB, changed)
        assert refused(lambda: opened(strict=True), ''), 'the private host stays strict'
        store = opened(strict=False)
        assert profile(store, 'read', device)['owner'] == reply['owner']
        assert profile(store, 'read', device)['profile']['results'] == reply['profile']['results']
        assert store.solos == {}
        assert json.loads((folder/'host'/store.unfinished['file']).read_text()) == state
        assert link in store.table.rooms.friends.links
        assert solo(store, device)['ask']['kind'] == 'mulligan'


def test_solo_json_unfinished_moves_and_finished_stays() -> None:
    """An unfinished solo.json moves to the captain and is renamed; a finished one stays and pays nothing."""
    with stores() as (folder, opened):
        store = opened()
        save = folder/'solo.json'
        old = gui.Table(store.table.process, save)
        s = play(old, **dict(op='state'))
        s = play(old, **dict(op='new', token=s['token'], decision=s['ask']['decision'], seed=5))
        s = play(old, **dict(op='move', token=s['token'], decision=s['ask']['decision'], choice=0))
        device, reply = enable(store)
        assert store.adopt_solo(reply['owner'], save)
        assert not save.exists() and (folder/'solo.json.moved').exists()
        resumed = solo(store, device)
        assert (resumed['token'], gui.Table.fingerprint(resumed)) == (s['token'], gui.Table.fingerprint(s))
        assert store.solo_summary(reply['owner'])['token'] == s['token']
        s = play(old, **dict(op='new', token=s['token'], decision=s['ask']['decision'], mode='guided'))
        while not s['view']['result']:
            waiting = s['ask']['kind'] == 'waiting'
            s = play(old, **dict(op='advance' if waiting else 'move', token=s['token'], decision=s['ask']['decision'],
                                **({} if waiting else dict(choice=s['ask']['choices'][0]['n']))))
        finished = save.read_bytes()
        _, second = enable(store, {})
        assert not store.adopt_solo(second['owner'], save)
        assert save.read_bytes() == finished
        assert store.profiles.read(second['owner'])['captain']['xp'] == 0
        assert store.solo_summary(second['owner']) is None


def test_one_app_copy_a_day_only_when_changed_keeping_fourteen() -> None:
    """At most one app backup a day, only after a change; old app copies go, the owner's own copies stay."""
    with stores() as (folder, opened):
        store = opened()
        backups = folder/'host'/'backups'
        assert store.daily_backup() is None, 'nothing to keep yet'
        enable(store)
        first = store.daily_backup()
        assert first and first.is_file()
        assert store.daily_backup() is None, 'one copy a day'
        os.utime(first, (0, 0))
        assert store.daily_backup() is None, 'nothing changed since that copy'
        enable(store)
        (backups/'mine.sqlite3').write_bytes(b'a copy the owner made')
        for _ in range(20):
            made = store.daily_backup()
            assert made
            os.utime(made, (0, 0))
            enable(store)
        made = sorted(backups.glob('app-*.sqlite3'))
        assert len(made) == 14
        assert (backups/'mine.sqlite3').read_bytes() == b'a copy the owner made'
        with contextlib.closing(host_store.connect(made[-1], True)) as db:
            assert db.execute('SELECT count(*) FROM captains').fetchone()[0] == 21


def test_wrong_typed_saved_game_is_set_aside() -> None:
    """A saved game with a field of the wrong type is set aside like any other that cannot replay."""
    with stores() as (folder, opened):
        store = opened()
        device, reply = enable(store)
        open_game(store, device)
        store.close()

        def wrong(state: dict) -> None:
            next(iter(state['games'].values()))['moves'][0][2] = 12345
        state = rewrite(folder/'host'/host_store.DB, wrong)
        store = opened(strict=False)
        assert profile(store, 'read', device)['profile']['results'] == reply['profile']['results']
        assert store.solos == {} and store.unfinished
        assert json.loads((folder/'host'/store.unfinished['file']).read_text()) == state


def room_state(store: host_store.Store, keys: list[str], code: str) -> list[dict]:
    """Both players' own look at a room."""
    return [store.request('/room', dict(op='poll', code=code, key=key))['state'] for key in keys]


def two_people(store: host_store.Store, moves: int = 0, seed: int = 9) -> tuple[list[str], str]:
    """A room between two people after some moves: the players' keys and the room's code."""
    host = store.request('/room', dict(op='create', deck='ST-01', first='host', name='A'))
    guest = store.request('/room', dict(op='join', code=host['code'], deck='ST-02', name='B'))
    keys = [host['key'], guest['key']]
    call = store.table.call
    store.table.call = lambda op, **args: call(op, **(dict(args, seed=seed) if op == 'start' else args))
    store.request('/room', dict(op='start', code=host['code'], key=keys[0]))
    store.table.call = call
    for _ in range(moves):
        move_in_room(store, keys, host['code'])
    return keys, host['code']


def move_in_room(store: host_store.Store, keys: list[str], code: str) -> None:
    """The deciding player's last listed choice."""
    seat, state = next((n, s) for n, s in enumerate(room_state(store, keys, code)) if s['ask']['yours'])
    store.request('/room', dict(op='move', code=code, key=keys[seat], token=state['token'],
                                decision=state['ask']['decision'], choice=state['ask']['choices'][-1]['n']))


def test_only_the_game_that_fails_is_set_aside() -> None:
    """One open game that no longer replays, whatever is wrong with it, leaves every other open game open."""
    def wrong_proof(state: dict, owner: str) -> None:
        state['games'][state['solos'][owner]['game']]['moves'][-1][2] = '00'*32

    def lost_card(state: dict, owner: str) -> None:
        state['solos'][owner]['numbers'] = ['XX99-999']

    def lost_field(state: dict, owner: str) -> None:
        del state['solos'][owner]['history']

    def lost_game(state: dict, owner: str) -> None:
        del state['games'][state['solos'][owner]['game']]

    for damage in (wrong_proof, lost_card, lost_field, lost_game):
        with stores() as (folder, opened):
            store = opened()
            linked = [enable(store) for _ in range(3)]
            for device, _ in linked:
                open_game(store, device)
            before = [gui.Table.fingerprint(solo(store, device)) for device, _ in linked]
            keys, code = two_people(store, 6)
            seen = [gui.Table.fingerprint(s) for s in room_state(store, keys, code)]
            with store.db:
                store.checkpoint()
            store.close()
            state = rewrite(folder/'host'/host_store.DB, functools.partial(damage, owner=linked[1][1]['owner']))
            store = opened(strict=False)
            name = damage.__name__
            assert store.unfinished and (store.unfinished['count'], store.unfinished['kept']) == (1, 3), (name, store.unfinished)
            assert json.loads((folder/'host'/store.unfinished['file']).read_text()) == state, name
            assert [linked[1][1]['owner'] in store.solos, len(store.solos), len(store.table.games)] == [False, 2, 3], name
            assert [gui.Table.fingerprint(s) for s in room_state(store, keys, code)] == seen, name
            for n in (0, 2):
                again = solo(store, linked[n][0])
                assert gui.Table.fingerprint(again) == before[n], name
                op = 'advance' if again['ask']['kind'] == 'waiting' else 'move'
                solo(store, linked[n][0], op, token=again['token'], decision=again['ask']['decision'],
                     **({} if op == 'advance' else dict(choice=0)))
            move_in_room(store, keys, code)
            assert solo(store, linked[1][0])['ask']['kind'] == 'mulligan', name
            store.close()
            store = opened(strict=False)
            assert store.unfinished is None and store.restored == 4, (name, 'the games that stayed open are saved again')


def test_a_game_that_ends_the_engine_takes_no_other_with_it() -> None:
    """An engine that dies over one saved game is started again for the games before and after it."""
    with stores() as (folder, opened), contextlib.ExitStack() as stack:
        store = opened()
        linked = [enable(store) for _ in range(3)]
        for device, _ in linked:
            open_game(store, device)
        store.close()
        start = lambda: stack.enter_context(gui.play.open_server(stack.enter_context(tempfile.TemporaryFile())))
        table = gui.Table(start(), restart=start)
        replay, calls = table.replay_game, []

        def deadly(candidate: subprocess.Popen, game: dict) -> str:
            calls.append(game)
            if len(calls) == 2:
                candidate.kill()
                candidate.wait()
                raise RuntimeError('the engine ended')
            return replay(candidate, game)
        table.replay_game = deadly
        store = host_store.Store(folder/'host', table, strict=False)
        stack.callback(store.close)
        assert store.unfinished and (store.unfinished['count'], store.restored, len(store.solos)) == (1, 2, 2), store.unfinished
        for device, _ in linked:
            assert solo(store, device)['view']


def test_a_match_begun_before_seats_were_sealed_goes_on() -> None:
    """Builds before sealing recorded no `sealed` and sealed nobody: that match between two people goes on as it began.
    A match that says its seats are sealed never comes back unsealed, and a new match always says."""
    with stores() as (folder, opened):
        store = opened()
        call = store.table.call
        store.table.call = lambda op, **args: call(op, **(dict(args, sealed=[]) if op == 'start' else args))
        keys, code = two_people(store, 20)
        store.table.call = call
        with store.db:
            store.checkpoint()
        seen = [gui.Table.fingerprint(s) for s in room_state(store, keys, code)]
        store.close()

        def older(state: dict) -> None:
            for game in state['games'].values():
                game['setup'].pop('sealed', None)
        rewrite(folder/'host'/host_store.DB, older)
        for strict in (False, True):
            store = opened(strict=strict)
            assert store.unfinished is None and store.restored == 1, store.unfinished
            assert [gui.Table.fingerprint(s) for s in room_state(store, keys, code)] == seen
            move_in_room(store, keys, code)
            seen = [gui.Table.fingerprint(s) for s in room_state(store, keys, code)]
            store.close()

        def claims(state: dict) -> None:
            for game in state['games'].values():
                game['setup']['sealed'] = [1, 2]
        rewrite(folder/'host'/host_store.DB, claims)
        store = opened(strict=False)
        assert store.unfinished and store.table.rooms.rooms == {}
        two_people(store)
        assert [g['setup']['sealed'] for g in store.table.games.values()] == [[1, 2]]


def test_sweep_drops_expired_rooms_and_survives_errors() -> None:
    """The desktop server drops a room nobody is in without any request, and a failing sweep stops nothing."""
    with stores() as (_, opened):
        store = opened()
        table = store.table
        found = table.rooms.update(dict(op='find', mode='extra', deck='ST-01'))
        for player in table.rooms.rooms[found['code']]['players']:
            player['seen'] -= 10**6
        with desktop.DesktopServer(('127.0.0.1', 0), desktop.DesktopHandler) as server:
            server.table, server.sweeps = table, True
            server.service_actions()
            assert found['code'] not in table.rooms.rooms
            snap = host_store.read_snapshot(store.db)
            assert snap is not None and snap['rooms'] == {}
            assert store.db.execute('SELECT count(*) FROM room_rows').fetchone()[0] == 0

            def broken() -> None:
                raise RuntimeError('sweep failed')
            store.maintain = broken
            server.next_sweep = 0
            server.service_actions()
            assert server.next_sweep > 0 and not store.failed


###############
# Desktop server cases
###############


def test_port_change_keeps_the_mac_captain() -> None:
    """The Mac window's key outlives its port: a busy port moves the window, not its captain."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        app, url = launch(stack, home)
        catalog = call(url, '/catalog')
        assert (catalog['privateHost'], catalog['autoLink'], catalog['temporaryProfile']) == (True, True, False)
        assert 'windowKey' not in catalog
        device = secrets.token_hex(32)
        owner = call(url, '/profile', dict(op='enable', device=device, library={}))['owner']
        assert oct((home/STATE/'host/window.key').stat().st_mode & 0o777) == '0o600'
        assert stop(app) == 0
        port = int(url.rsplit(':', 1)[1])
        busy = stack.enter_context(contextlib.closing(socket.socket()))
        busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        busy.bind(('127.0.0.1', port))
        busy.listen()
        _, moved = launch(stack, home, port)
        assert moved != url
        catalog = call(moved, '/catalog')
        assert (catalog['temporaryProfile'], catalog['windowKey']) == (False, device)
        assert call(moved, '/profile', dict(op='read', device=catalog['windowKey']))['owner'] == owner


def test_second_window_stays_temporary() -> None:
    """A second window cannot take the captains' lock and stays a session-only profile that still plays."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        first, url = launch(stack, home)
        second, other = launch(stack, home)
        catalog = call(other, '/catalog')
        assert catalog['temporaryProfile'] and 'privateHost' not in catalog
        assert call(url, '/catalog')['privateHost']
        assert call(other, '/table', dict(op='state'))['ask']['kind'] == 'mulligan'
        assert (stop(second), stop(first)) == (0, 0)


def test_unreadable_database_is_left_untouched() -> None:
    """A database that cannot be read is left byte for byte; the window says so and plays from the browser."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        db = home/STATE/'host'/host_store.DB
        db.parent.mkdir(parents=True)
        damaged = b'SQLite format 3\x00' + secrets.token_bytes(5000)
        db.write_bytes(damaged)
        app, url = launch(stack, home)
        catalog = call(url, '/catalog')
        assert 'could not be read' in catalog['storageIssue'] and 'privateHost' not in catalog
        assert call(url, '/table', dict(op='state'))['ask']['kind'] == 'mulligan'
        assert stop(app) == 0
        assert db.read_bytes() == damaged
        assert sorted(p.name for p in db.parent.iterdir()) == ['grandline.sqlite3', 'host.lock']


def test_friendship_made_before_the_update_still_works() -> None:
    """friends.json links come into the store on first run, keyed by the same tags; the file is left as it was."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        mac, phone = secrets.token_hex(32), secrets.token_hex(32)
        me, them = friends.tag(mac), friends.tag(phone)
        links = {':'.join(sorted([me, them])): {'from': them, 'to': me, 'accepted': True, 'names': {me: 'Mac', them: 'Phone'}}}
        (home/STATE).mkdir(parents=True)
        original = json.dumps(dict(schema=1, links=links))
        (home/STATE/'friends.json').write_text(original)
        _, url = launch(stack, home)
        call(url, '/profile', dict(op='enable', device=mac, library={}))
        book = call(url, '/room', dict(op='friends', action='list', device=mac, profileDevice=mac, name='Mac'))
        assert book['tag'] == me
        assert [(c['tag'], c['status']) for c in book['contacts']] == [(them, 'friend')]
        assert (home/STATE/'friends.json').read_text() == original


def test_unfinished_solo_continues_for_the_mac_window() -> None:
    """The first link from the Mac window takes over an unfinished solo.json and renames it."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        (home/STATE).mkdir(parents=True)
        with tempfile.TemporaryFile() as log, gui.play.open_server(log) as proc:
            old = gui.Table(proc, home/STATE/'solo.json')
            s = play(old, **dict(op='state'))
            s = play(old, **dict(op='new', token=s['token'], decision=s['ask']['decision'], seed=6))
            s = play(old, **dict(op='move', token=s['token'], decision=s['ask']['decision'], choice=0))
            proc.stdin.close()
        _, url = launch(stack, home)
        device = secrets.token_hex(32)
        assert call(url, '/profile', dict(op='enable', device=device, library={}))['solo']['token'] == s['token']
        assert not (home/STATE/'solo.json').exists() and (home/STATE/'solo.json.moved').exists()
        resumed = call(url, '/table', dict(op='state', profileDevice=device))
        assert (resumed['token'], gui.Table.fingerprint(resumed)) == (s['token'], gui.Table.fingerprint(s))


def test_unusable_saved_state_never_stops_the_app() -> None:
    """A snapshot that cannot even be set aside leaves the database as it is and the window still starts and plays."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        folder = home/STATE/'host'
        with tempfile.TemporaryFile() as log, gui.play.open_server(log) as proc:
            store = host_store.Store(folder, gui.Table(proc, restart=lambda: proc))
            device, _ = enable(store)
            open_game(store, device)
            store.close()
            proc.stdin.close()
        rewrite(folder/host_store.DB, lambda state: state.pop('friends'))
        saved = (folder/host_store.DB).read_bytes()
        app, url = launch(stack, home)
        catalog = call(url, '/catalog')
        assert 'could not be read' in catalog['storageIssue'] and 'privateHost' not in catalog
        assert call(url, '/table', dict(op='state'))['ask']['kind'] == 'mulligan'
        assert stop(app) == 0
        assert (folder/host_store.DB).read_bytes() == saved


def test_phones_use_two_names_and_never_reach_mac_only_endpoints() -> None:
    """Phones reach the Mac by its .local name in any case or by its number, nothing else, and never list captains."""
    with contextlib.ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        _, url = launch(stack, home)
        share = call(url, '/desktop/share', {})
        port = share['fallback'].split(':')[2].split('/')[0]
        guest = f'http://127.0.0.1:{port}'
        assert share['url'] == f'http://localhost:{port}/#lobby'
        for host, expected in ((f'localhost:{port}', 200), (f'LocalHost:{port}', 200), (f'127.0.0.1:{port}', 200),
                               (f'other.local:{port}', 403), (f'192.0.2.1:{port}', 403)):
            assert status(guest, '/catalog', host) == expected, host
        assert status(guest, '/room', f'LOCALHOST:{port}', f'http://localhost:{port}', dict(op='available')) == 200
        assert status(guest, '/room', f'localhost:{port}', f'http://127.0.0.1:{port}', dict(op='available')) == 403
        catalog = call(guest, '/catalog', host=f'localhost:{port}', origin=f'http://localhost:{port}')
        assert (catalog['guest'], catalog['autoLink'], catalog['permanent']) == (True, True, f'http://localhost:{port}')
        assert 'windowKey' not in catalog
        for path in ('/desktop/reconnect', '/desktop/captains'):
            assert status(guest, path, f'localhost:{port}', f'http://localhost:{port}', {}) == 403, path
        owner = call(url, '/profile', dict(op='enable', device=secrets.token_hex(32), library={}))['owner']
        assert len(call(url, '/desktop/reconnect', dict(captain=owner))['code']) == 16
        assert [c['id'] for c in call(url, '/desktop/captains', {})['captains']] == [owner]


###############
# Discovery (python3 -m unittest discover -s browser)
###############

CASES = (test_whole_library_is_kept, test_drawn_matches_move_with_the_library, test_retry_after_a_lost_reply_adds_nothing, test_invalid_library_stores_nothing,
         test_new_captain_has_the_starter_cards, test_guided_match_never_counts_toward_a_claim,
         test_imported_result_is_never_paid_twice, test_reconnect_code_moves_devices_and_removes_only_untouched_leftovers,
         test_changed_card_data_with_an_open_game_keeps_captains, test_solo_json_unfinished_moves_and_finished_stays,
         test_one_app_copy_a_day_only_when_changed_keeping_fourteen, test_port_change_keeps_the_mac_captain,
         test_second_window_stays_temporary, test_unreadable_database_is_left_untouched,
         test_friendship_made_before_the_update_still_works, test_unfinished_solo_continues_for_the_mac_window,
         test_phones_use_two_names_and_never_reach_mac_only_endpoints, test_wrong_typed_saved_game_is_set_aside, test_only_the_game_that_fails_is_set_aside,
         test_a_game_that_ends_the_engine_takes_no_other_with_it, test_a_match_begun_before_seats_were_sealed_goes_on,
         test_sweep_drops_expired_rooms_and_survives_errors, test_unusable_saved_state_never_stops_the_app)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
