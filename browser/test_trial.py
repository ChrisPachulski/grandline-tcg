"""The early test at the server: what it answers, what it closes, whom it lets go, and what a problem report holds."""
import contextlib
import json
import secrets
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

if __package__:
    from . import conduct, gui, host_store, illustrations, replays, trial
else:
    import conduct, gui, host_store, illustrations, replays, trial


class EarlyTest(unittest.TestCase):
    def setUp(self: 'EarlyTest') -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        log = self.enterContext(tempfile.TemporaryFile())
        def launch() -> subprocess.Popen:
            """An engine, as the host starts them: with a way to start another."""
            return self.enterContext(gui.play.open_server(log))
        self.table = gui.Table(launch(), restart=launch)
        self.store = host_store.Store(folder/'state', self.table)
        self.addCleanup(self.store.close)
        self.store.open_trial()
        self.decks = {d['id']: d['id'] if d['id'] in ('ST-01', 'ST-02') else dict(leader=d['leader'], cards=d['cards'])
                      for d in json.loads(self.table.guest_catalog)['formats']['decks']}

    def captain(self: 'EarlyTest') -> tuple[str, str]:
        """A new visitor: the device key and the captain."""
        device = secrets.token_hex(32)
        return device, self.store.request('/profile', dict(op='enable', device=device, captain=dict(name='Captain', face='ST01-001')))['owner']

    def begin(self: 'EarlyTest', device: str, deck: str = 'ST-01') -> dict:
        """A match against the computer, asked for without naming an earlier one."""
        return self.store.request('/table', dict(op='new', profileDevice=device, mode='bot', level='rookie', first='you',
                                                 deck=self.decks[deck], opponent=self.decks['ST-02']))

    def test_the_catalog_holds_the_test_and_no_more(self: 'EarlyTest') -> None:
        page = json.loads(self.table.guest_catalog)
        self.assertEqual({d['id'] for d in page['formats']['decks']}, set(trial.DECKS))
        self.assertEqual([d['problems'] for d in page['formats']['decks']], [[]]*len(trial.DECKS))
        self.assertEqual(len({page['cards'][d['leader']]['colors'][0] for d in page['formats']['decks']}), 6)
        self.assertLess(len(page['cards']), 160)

    def win(self: 'EarlyTest', owner: str, lead: str, style: str, **more: object) -> None:
        """A match this captain's crew won against a rival, as the host settles one."""
        token = secrets.token_hex(12)
        view = dict(result=dict(winner=1, draw=False, reason='life'), turn=9)
        settings = dict(mode='bot', level='deckhand', style=style)
        players = [dict(captain=owner, leader=lead), dict(name='Computer', leader='ST02-001', face='ST02-001')]
        with self.store.db:
            self.store.record_result(dict(state=dict(dict(token=token, view=view, settings=settings), **more)), dict(players=players))

    def test_every_crew_can_only_recruit_cards_that_fit_it(self: 'EarlyTest') -> None:
        for lead, jobs in trial.RECRUITS.items():
            base, library = self.store.crews[lead], self.table.library
            numbers = [number for job in jobs for number in job]
            self.assertEqual(len(set(numbers)), 9)
            for number in numbers:
                self.assertNotIn(number, base)
                self.assertEqual(library[number]['colors'], library[lead]['colors'])
            self.assertTrue(all('[Blocker]' in library[number]['effect'] for number in jobs[0]))
            self.assertEqual([library[number]['category'] for number in jobs[1]+jobs[2]], ['character']*3+['event']*3)
            out = next(number for number, copies in base.items() if copies == 4)
            for number in numbers:
                record = dict(crews={lead: dict(guard=dict(cards=[number], card=number, out=out))})
                cards = [list(row) for row in trial.crew(record, lead, base).items()]
                self.assertTrue(gui.formats.verdict(self.table, self.table.deck_spec(dict(leader=lead, cards=cards)), 'bot')['legal'], number)

    def test_a_first_win_offers_three_and_the_host_keeps_the_deck(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        def crews() -> dict:
            """What the captain's record says of the crews."""
            return self.store.profiles.read(owner).get('crews', {})
        def take(**change: object) -> dict:
            """One request to recruit."""
            return self.store.request('/profile', dict(dict(op='recruit', device=device, nonce=secrets.token_hex(16), leader='ST01-001', rival='pressure'), **change))
        self.win(owner, 'ST01-001', 'pressure', takebacks=1)
        self.assertEqual(crews(), {}, 'practice brings nobody')
        self.win(owner, 'ST01-001', 'pressure')
        first = crews()['ST01-001']['pressure']['cards']
        self.assertTrue(all(number in job for number, job in zip(first, trial.RECRUITS['ST01-001'], strict=True)))
        self.win(owner, 'ST01-001', 'pressure')
        self.assertEqual(crews()['ST01-001'], dict(pressure=dict(cards=first)), 'one offer for one rival')
        for wrong in (dict(card='ST01-002', out='ST01-006'), dict(card=first[0], out='ST02-002'), dict(card=first[0], out=None), dict(card=first[0], out=['x']),
                      dict(card=first[0], out='ST01-006', rival='guard'), dict(card=first[0], out='ST01-006', leader='ST02-001'), dict(card=first[0], out='ST01-006', leader=[1])):
            with self.assertRaises(ValueError):
                take(**wrong)
        take(card=first[1], out='ST01-011')
        with self.assertRaisesRegex(ValueError, 'already chose'):
            take(card=first[0], out='ST01-006')
        self.win(owner, 'ST01-001', 'control')
        self.assertFalse(set(crews()['ST01-001']['control']['cards']) & set(first), 'nobody is offered twice')
        # Whatever cards a page names, the captain's own crew plays, and only against the computer.
        state = self.store.request('/table', dict(op='new', profileDevice=device, mode='bot', level='deckhand', first='you', deck=dict(leader='ST01-001', cards=[['ST01-006', 50]]),
                                                  opponent='ST-02'))
        played = dict(state['settings']['deck']['cards'])
        self.assertEqual((played[first[1]], played.get('ST01-011'), sum(played.values())), (2, None, 50))
        self.assertEqual(trial.refused('/room', dict(op='find', mode='extra', deck=state['settings']['deck']), self.store.trial or frozenset()), trial.CLOSED)
        self.assertIsNone(trial.refused('/table', dict(state['settings'], op='new', opponent='ST-02'), self.store.trial or frozenset()))

    def test_a_face_prints_a_counter_only_on_a_character(self: 'EarlyTest') -> None:
        page = json.loads(self.table.guest_catalog)['cards']
        for make in (illustrations.reading, illustrations.face):
            for number, record in page.items():
                self.assertEqual(b'counter' in make(number, dict(record, effect='', trigger='')).lower(),
                                 record['category'] == 'character' and bool(record.get('counter')) or
                                 make is illustrations.face and record['category'] == 'character' and record.get('counter') is not None, (number, record['category']))

    def test_moves_are_saved_quickly_and_a_copy_holds_them(self: 'EarlyTest') -> None:
        self.assertEqual([self.store.db.execute('PRAGMA '+name).fetchone()[0] for name in ('journal_mode', 'synchronous')], ['wal', 1])
        self.begin(self.captain()[0])
        copy = self.store.folder/'copy.sqlite3'
        host_store.copy_database(self.store.folder/host_store.DB, copy)
        with contextlib.closing(host_store.connect(copy)) as kept:
            self.assertEqual(kept.execute('SELECT count(*) FROM solo_rows').fetchone(), (1,))

    def test_everything_else_is_refused(self: 'EarlyTest') -> None:
        decks = self.store.trial or frozenset()
        for deck in self.decks.values():
            self.assertIsNone(trial.refused('/table', dict(op='new', mode='bot', level='full', deck=deck, opponent='ST-02'), decks))
            self.assertIsNone(trial.refused('/room', dict(op='find', mode='extra', deck=deck), decks))
        new = dict(op='new', mode='bot', level='fast', deck='ST-01', opponent='ST-02')
        for path, data in [('/table', dict(new, level='admiral')), ('/table', dict(new, mode='standard_ranked')), ('/table', dict(new, mode='draft')),
                           ('/table', dict(new, deck='ST-05')), ('/table', dict(new, opponent=dict(leader='ST01-001', cards=[['ST01-006', 50]]))),
                           ('/table', dict(new, deck=dict(leader=None, cards='x'))), ('/table', dict(op='check')), ('/table', dict(op='draft')),
                           ('/room', dict(op='create')), ('/room', dict(op='friends')), ('/room', dict(op='find', mode='standard', deck='ST-01')),
                           ('/profile', dict(op='buy')), ('/profile', dict(op='order')), ('/profile', dict(op='enable', library={})),
                           ('/profile', dict(op='enable', login='reef')), ('/replay', dict(op='hint')), ('/replay', dict(op='watch')),
                           ('/list', dict(text='x')), ('/table', {}), ('/room', dict(op=['find']))]:
            with self.subTest(path=path, data=data):
                self.assertEqual(trial.refused(path, data, decks), trial.CLOSED)

    def test_every_deck_begins_and_a_new_match_needs_no_old_one(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        for deck in trial.DECKS:
            state = self.begin(device, deck)
            self.assertEqual(state['settings']['mode'], 'bot')
            self.store.request('/table', dict(op='discard', profileDevice=device, token=state['token']))
        self.assertNotIn(owner, self.store.solos)

    def test_a_page_opened_after_a_match_begins_the_next(self: 'EarlyTest') -> None:
        device, _ = self.captain()
        first = self.begin(device)
        with self.assertRaisesRegex(ValueError, 'another tab'):
            self.begin(device)
        over = self.store.request('/table', dict(op='concede', profileDevice=device, token=first['token'], decision=first['view']['decision']))
        self.assertTrue(over['view']['result'])
        self.assertNotEqual(self.begin(device)['token'], first['token'])

    def test_an_illegal_move_from_a_worker_does_not_stop_the_match(self: 'EarlyTest') -> None:
        device, _ = self.captain()
        state = self.begin(device)
        self.table.ai = gui.ai_worker.pool(lambda: self.table.process)
        for solo in self.store.solos.values():
            solo.ai = self.table.ai
        while state['ask']['kind'] != 'waiting':
            state = self.store.request('/table', dict(op='move', profileDevice=device, token=state['token'], decision=state['ask']['decision'], choice=0))
        wrong = dict(seat=2, decision=state['ask']['decision'], answer=dict(do='pick_cards', cards=[12345]))
        after = self.store.request('/table', dict(op='advance', profileDevice=device, token=state['token'], decision=state['ask']['decision'], _ai=wrong))
        self.assertGreater(after['ask']['decision'], state['ask']['decision'])

    def test_a_match_nobody_plays_is_closed_and_its_engine_game_with_it(self: 'EarlyTest') -> None:
        gone, _ = self.captain()
        here, stays = self.captain()
        self.begin(gone)
        self.begin(here)
        self.assertEqual(len(self.table.games), 2)
        now = time.monotonic()+trial.IDLE+1
        self.store.touched[stays] = now
        self.store.tidy(now)
        self.assertEqual(set(self.store.solos), {stays})
        self.assertEqual(len(self.table.games), 1)
        with self.assertRaisesRegex(ValueError, 'nobody was playing'):
            self.store.request('/table', dict(op='state', profileDevice=gone))
        self.assertEqual(self.begin(gone)['view']['turn'], 0)
        self.assertFalse(self.store.failed)

    def test_a_full_house_says_so_and_keeps_the_others(self: 'EarlyTest') -> None:
        first, second = self.captain()[0], self.captain()[0]
        self.begin(first)
        with unittest.mock.patch.object(trial, 'MOST_SOLO', 1):
            with self.assertRaisesRegex(ValueError, 'Every table is taken'):
                self.begin(second)
            self.assertTrue(self.store.request('/table', dict(op='state', profileDevice=first))['token'])

    def test_a_report_holds_the_match_for_the_operator(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        state = self.begin(device)
        found = self.store.evidence(owner, dict(token=state['token']))
        self.assertEqual(replays.unpack(found['match'])['settings']['level'], 'rookie')
        self.assertEqual(self.store.evidence(self.captain()[1], dict(token=state['token'])), {}, 'only for who plays it')
        with self.store.db:
            trial.keep(self.store.db, owner, dict(replays.report(dict(text='Wrong ruling'), 'test', None), **found))
        self.assertEqual([(p['text'], p['match']) for p in trial.waiting(self.store.db)], [('Wrong ruling', True)])

    def test_a_phone_network_is_not_locked_out(self: 'EarlyTest') -> None:
        spend = conduct.limiter(lambda: 0.0, {**conduct.LIMITS, 'captain': trial.CAPTAINS})
        self.assertEqual([spend('192.0.2.1', ['captain']) for _ in range(60)], [0]*60)
        self.assertGreater(spend('192.0.2.1', ['captain']), 0)


if __name__ == '__main__':
    unittest.main()
