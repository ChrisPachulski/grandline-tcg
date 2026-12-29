"""The rules a host keeps once it is open to strangers: names, request limits, blocks, reports and the operator's answers."""
import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

if __package__:
    from . import conduct, gui, host_store, operations
else:
    import conduct, gui, host_store, operations

SCRIPT = Path(__file__).with_name('host.py').resolve()
AUTHORITY = 'grandline.example.invalid'


class Names(unittest.TestCase):
    def test_every_card_name_that_fits_can_be_a_captain(self: 'Names') -> None:
        cards = operations.roster(operations.ROSTER)[0].values()
        names = {card['name'] for card in cards if len(card['name']) <= 18}
        self.assertGreater(len(names), 500)
        self.assertEqual([name for name in names if conduct.name_problem(name)], [])

    def test_ordinary_names_pass(self: 'Names') -> None:
        for name in ('Captain', 'Reef', 'Scunthorpe', 'Badminton', 'Nigeria', 'Takeshita', 'Grape', 'Zoë', 'ルフィ', 'Mr. 2', 'Tycoon',
                     'Modesty', 'Yousef', 'Raccoon', 'Kuma 007'):
            with self.subTest(name=name):
                self.assertIsNone(conduct.name_problem(name))

    def test_slurs_and_disguises_are_refused(self: 'Names') -> None:
        for name in ('fuck', 'F.u.c.k', 'FUUUCK you', 'fück', 'fu\u0441k', 'sh1t', 's h i t', 'N4zi', 'Hitler', 'n1gg3r'):
            with self.subTest(name=name):
                self.assertTrue(conduct.name_problem(name))

    def test_names_that_pass_for_the_host_are_refused(self: 'Names') -> None:
        for name in ('Admin', 'ADM1N', 'Grandline', 'Grandline Staff', 'Moderator', 'You', 'a\u200bdmin', '\u202enimda'):
            with self.subTest(name=name):
                self.assertTrue(conduct.name_problem(name))


class Limits(unittest.TestCase):
    def test_a_waiting_household_is_never_held_back(self: 'Limits') -> None:
        now = [0.0]
        spend = conduct.limiter(lambda: now[0])
        for _ in range(8*600):  # two waiting pages for ten minutes
            now[0] += 1/8
            self.assertEqual(spend('192.0.2.1', ['any']), 0)

    def test_a_flood_waits_and_no_one_else_does(self: 'Limits') -> None:
        now = [0.0]
        spend = conduct.limiter(lambda: now[0])
        self.assertEqual({spend('192.0.2.1', ['captain']) for _ in range(10)}, {0})
        wait = spend('192.0.2.1', ['captain'])
        self.assertGreater(wait, 300)
        self.assertEqual(spend('192.0.2.2', ['captain']), 0)
        now[0] += wait
        self.assertEqual(spend('192.0.2.1', ['captain']), 0)
        self.assertGreater(spend('192.0.2.1', ['captain']), 0)

    def test_only_what_the_proxy_wrote_counts(self: 'Limits') -> None:
        self.assertEqual(conduct.network('203.0.113.9, 192.0.2.1'), '192.0.2.1')
        self.assertEqual(conduct.network('::ffff:192.0.2.1'), '192.0.2.1')
        self.assertEqual(conduct.network('2001:db8:1:2::9'), conduct.network('2001:db8:1:2:ffff::1'))
        self.assertNotEqual(conduct.network('2001:db8:1:2::9'), conduct.network('2001:db8:1:3::9'))
        for broken in (None, '', 'unknown', '192.0.2.1, x'):
            self.assertIsNone(conduct.network(broken))


class Rewards(unittest.TestCase):
    """What a match between two strangers pays, settled straight from its result on a store of its own."""

    def setUp(self: 'Rewards') -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        worker = self.enterContext(gui.play.open_server(self.enterContext(tempfile.TemporaryFile())))
        self.store = host_store.Store(folder/'state', gui.Table(worker))
        self.addCleanup(self.store.close)
        self.store.open_to_public()
        self.owners = []
        for name in ('Sun', 'Reef', 'Kelp'):
            reply = self.store.request('/profile', dict(device=secrets.token_hex(32), op='enable', captain=dict(name=name, face='ST01-001')))
            self.owners.append(reply['owner'])

    def settle(self: 'Rewards', one: int, other: int, turn: int, **result: object) -> list[tuple[int, int]]:
        """One ranked match the first captain wins. What each gained: XP and rank."""
        players = [dict(captain=self.owners[i], leader='ST01-001', face='ST01-001', name='Any') for i in (one, other)]
        state = dict(token=secrets.token_hex(12), settings=dict(level='human', mode='extra_ranked'), players=players,
                     view=dict(turn=turn, result=dict(dict(winner=1, draw=False, reason='life'), **result)))
        before = [self.store.profiles.read(self.owners[i]) for i in (one, other)]
        with self.store.db:
            self.store.profiles.settle(dict(players=players), state, 0)
        return [(now['captain']['xp']-was['captain']['xp'], now['rank']-was['rank'])
                for was, now in zip(before, [self.store.profiles.read(self.owners[i]) for i in (one, other)])]

    def test_a_match_given_up_at_once_pays_nobody(self: 'Rewards') -> None:
        self.assertEqual(self.settle(0, 1, 1, reason='concession'), [(0, 0), (0, 0)])
        self.assertEqual(self.settle(0, 1, 7, reason='concession'), [(150, 1), (100, 0)], 'conceding a real match is fine')

    def test_who_leaves_or_stalls_is_not_paid(self: 'Rewards') -> None:
        self.assertEqual(self.settle(0, 1, 7, reason='concession', cause='away'), [(150, 1), (0, 0)])

    def test_the_same_two_are_paid_three_times_a_day(self: 'Rewards') -> None:
        gained = [self.settle(0, 1, 7)[0] for _ in range(5)]
        self.assertEqual(gained, [(150, 1)]*3+[(0, 0)]*2)
        self.assertEqual(self.settle(0, 2, 7)[0], (150, 1), 'another rival still counts')

    def test_a_private_host_pays_as_before(self: 'Rewards') -> None:
        self.store.public = False
        self.assertEqual([self.settle(0, 1, 1, reason='concession')[0] for _ in range(5)], [(150, 1)]*5)


class PublicHost(unittest.TestCase):
    def setUp(self: 'PublicHost') -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = folder/'private'
        self.env = dict(os.environ, HOME=str(folder))
        self.port = 0
        for _ in range(5):
            self.port = 20000+secrets.randbelow(20000)
            self.service = subprocess.Popen([sys.executable, '-Bu', SCRIPT, 'run', '--state', self.state, '--port', str(self.port),
                                             '--origin', 'https://'+AUTHORITY, '--public'], env=self.env,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            self.addCleanup(self.stop, self.service)
            if self.service.stdout and self.service.stdout.readline():
                return
        self.fail('The host did not start.')

    def stop(self: 'PublicHost', service: subprocess.Popen) -> None:
        service.kill()
        service.wait(timeout=10)
        if service.stdout:
            service.stdout.close()

    def call(self: 'PublicHost', path: str, visitor: str | None = '192.0.2.1', **body: object) -> tuple[int, dict]:
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            headers = {'Host': AUTHORITY, 'Origin': 'https://'+AUTHORITY, 'Content-Type': 'application/json'}
            connection.request('POST' if body else 'GET', path, json.dumps(body) if body else None,
                               headers | ({'X-Forwarded-For': visitor} if visitor else {}))
            reply = connection.getresponse()
            return reply.status, json.loads(reply.read())
        finally:
            connection.close()

    def captain(self: 'PublicHost', name: str) -> str:
        device = secrets.token_hex(32)
        status, reply = self.call('/profile', device=device, op='enable', captain=dict(name=name, face='ST01-001'))
        self.assertEqual(status, 200, reply)
        return device

    def find(self: 'PublicHost', device: str, mode: str = 'extra') -> dict:
        status, reply = self.call('/room', op='find', mode=mode, deck='ST-01', profileDevice=device)
        self.assertEqual(status, 200, reply)
        return reply

    def operator(self: 'PublicHost', *args: str) -> dict:
        done = subprocess.run([sys.executable, '-B', SCRIPT, *args, '--state', self.state], env=self.env,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_strangers_need_a_captain_with_a_decent_name(self: 'PublicHost') -> None:
        self.assertTrue(self.call('/catalog')[1]['publicHost'])
        self.assertEqual(self.call('/room', op='find', mode='extra', deck='ST-01', name='Reef'), (400, dict(error=conduct.ENTER_FIRST)))
        self.assertEqual(self.call('/profile', device=secrets.token_hex(32), op='enable', captain=dict(name='Admin', face='ST01-001')),
                         (400, dict(error=conduct.BAD_NAME)))
        self.assertEqual(self.call('/room', op='available', visitor=None)[0], 503)

    def test_too_many_new_captains_from_one_address(self: 'PublicHost') -> None:
        for number in range(10):
            self.captain(f'Reef {number}')
        fresh: dict[str, Any] = dict(device=secrets.token_hex(32), op='enable', captain=dict(name='Reef', face='ST01-001'))
        self.assertEqual(self.call('/profile', **fresh)[0], 429)
        self.assertEqual(self.call('/profile', visitor='192.0.2.2', **fresh)[0], 200)

    def test_a_captain_is_reached_from_any_device(self: 'PublicHost') -> None:
        face, word = 'ST01-001', 'tidal lantern 9'
        first, second, third, thief = (secrets.token_hex(32) for _ in range(4))
        made: dict[str, Any] = dict(op='enable', login='Reef_King', password=word,
                    captain=dict(name='Reef', face=face, xp=99999, packs=50, owned={face: 90}))
        status, home = self.call('/profile', device=first, **made)
        self.assertEqual((status, home['login'], home['profile']['captain']['xp']), (200, 'reef_king', 0), 'progress starts fresh')
        self.assertLess(home['profile']['captain']['packs'], 50)
        self.assertEqual(home['profile']['captain']['owned'][face], 1)
        for word_tried, login in (('tidal lantern 8', 'reef_king'), (word, 'nobody')):
            self.assertEqual(self.call('/profile', device=thief, op='sign-in', login=login, password=word_tried),
                             (400, dict(error=conduct.NO_MATCH)))
        self.assertEqual(self.call('/profile', device=thief, op='sign-in', login='reef_king', _proof='00')[0], 400)
        status, away = self.call('/profile', device=second, op='sign-in', login='REEF_KING', password=word)
        self.assertEqual((status, away['owner'], away['devices']), (200, home['owner'], 2))
        # A name somebody has cannot be taken, and a refused one leaves no half-made captain behind.
        self.assertIn('taken', self.call('/profile', device=third, **made)[1]['error'])
        self.assertEqual(self.call('/profile', device=third, op='read')[0], 400)
        for weak in ('short', 'reef_king 123', 'aaaaaaaaaaaa'):
            self.assertEqual(self.call('/profile', device=first, op='set-login', login='reef_king', password=weak)[0], 400)
        self.assertEqual(self.call('/profile', device=second, op='set-login', login='reef_king', password='new moon harbor')[0], 200)
        self.assertEqual(self.call('/profile', visitor='192.0.2.2', device=third, op='sign-in', login='reef_king', password=word)[0], 400)
        self.assertEqual(self.call('/profile', device=second, op='sign-out'), (200, dict(left=True)))
        self.assertEqual(self.call('/profile', device=second, op='read')[0], 400)
        # A recovery key shuts out whoever knows the password.
        code = self.call('/profile', device=first, op='recovery-key')[1]['code']
        self.assertEqual(self.call('/profile', visitor='192.0.2.3', device=third, op='recover', code=code)[1]['login'], None)
        self.assertEqual(self.call('/profile', visitor='192.0.2.3', device=thief, op='sign-in', login='reef_king',
                                   password='new moon harbor')[0], 400)
        self.assertEqual(self.call('/profile', device=third, op='sign-out')[0], 400, 'the last way in is kept')
        kept = b''.join(path.read_bytes() for path in self.state.rglob('*') if path.is_file())
        self.assertFalse(any(secret.encode() in kept for secret in (word, 'new moon harbor')), 'no password is written down')

    def test_guessing_a_password_is_slowed_for_everyone(self: 'PublicHost') -> None:
        guess: dict[str, Any] = dict(op='sign-in', login='reef_king', password='guess after guess')
        codes = [self.call('/profile', visitor=f'192.0.2.{number}', device=secrets.token_hex(32), **guess)[0] for number in range(31)]
        self.assertEqual(codes, [400]*30+[429])

    def test_report_block_and_suspend(self: 'PublicHost') -> None:
        sun, reef, kelp = (self.captain(name) for name in ('Sun', 'Reef', 'Kelp'))
        self.find(sun)
        seat = self.find(reef)
        self.assertTrue(seat['started'] and seat['conduct'])
        here = dict(code=seat['code'], key=seat['key'], profileDevice=reef)
        self.assertEqual(self.call('/room', op='report', reason='rude', **here)[0], 400)
        self.assertEqual(self.call('/room', op='report', reason='name', **dict(here, profileDevice=kelp))[0], 400)
        self.assertEqual(self.call('/room', op='report', reason='name', **here), (200, dict(noted=True)))
        self.assertEqual(self.call('/room', op='report', reason='stalling', block=True, **here), (200, dict(noted=True)))
        self.assertFalse(self.call('/room', op='poll', **here)[1]['finished'], 'the match goes on')
        found, = self.operator('reports')['reports']
        self.assertEqual((found['name'], found['people'], found['reports'], found['reasons']), ('Sun', 1, 1, dict(stalling=1)))
        # Both leave. The two who are apart now wait side by side, and a third captain still meets the first of them.
        self.call('/room', op='leave', **here)
        self.call('/room', op='leave', **here)
        first = self.call('/profile', device=sun, op='read')[1]['seat']
        self.call('/room', op='leave', code=first['code'], key=first['key'], profileDevice=sun)
        self.assertFalse(self.find(sun)['started'])
        waiting = self.find(reef)
        self.assertFalse(waiting['started'])
        self.assertTrue(self.find(kelp)['started'])
        self.assertFalse(self.call('/room', op='poll', code=waiting['code'], key=waiting['key'], profileDevice=reef)[1]['started'])
        self.assertEqual(self.call('/profile', device=sun, op='blocked')[1], dict(blocked=[]), 'the other side is not told')
        mine = self.call('/profile', device=reef, op='blocked')[1]['blocked']
        self.assertEqual([entry['name'] for entry in mine], ['Sun'])
        self.assertEqual(self.call('/profile', device=reef, op='unblock', other=mine[0]['id'])[1], dict(blocked=[]))
        # The operator answers while the host runs.
        self.assertEqual(self.operator('ban', '--captain', found['captain'])['closed'], 1)
        self.assertEqual(self.operator('reports')['reports'], [])
        self.assertEqual(self.call('/room', op='find', mode='standard', deck='ST-01', profileDevice=sun), (400, dict(error=conduct.SUSPENDED)))
        self.assertFalse(self.operator('lift', '--captain', found['captain'])['banned'])

    def test_a_hidden_name_is_shown_as_captain(self: 'PublicHost') -> None:
        sun, reef = self.captain('Sun'), self.captain('Reef')
        owner = self.call('/profile', device=sun, op='read')[1]['owner']
        self.operator('hide-name', '--captain', owner)
        self.find(sun)
        self.assertEqual([player['name'] for player in self.find(reef)['players']], ['Captain', 'Reef'])


if __name__ == '__main__':
    unittest.main()
