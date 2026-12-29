"""The early test at the server: what it answers, what it closes, whom it lets go, and what a problem report holds."""
import contextlib
import json
import secrets
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from datetime import date, timedelta
from pathlib import Path
from typing import Any

if __package__:
    from . import conduct, formats, gui, host_store, illustrations, replays, trial
else:
    import conduct, formats, gui, host_store, illustrations, replays, trial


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
                      for d in json.loads(self.table.guest_catalog)['formats']['decks'] if d['id'] in trial.DECKS}

    def captain(self: 'EarlyTest') -> tuple[str, str]:
        """A new visitor: the device key and the captain."""
        device = secrets.token_hex(32)
        return device, self.store.request('/profile', dict(op='enable', device=device, captain=dict(name='Captain', face='ST01-001')))['owner']

    def begin(self: 'EarlyTest', device: str, deck: str = 'ST-01') -> dict:
        """A match against the computer, asked for without naming an earlier one."""
        return self.store.request('/table', dict(op='new', profileDevice=device, mode='bot', level='mate', first='you',
                                                 deck=self.decks[deck], opponent=self.decks['ST-02']))

    def act(self: 'EarlyTest', device: str, op: str, **more: object) -> dict:
        """One change to a captain, with an identifier of its own."""
        return self.store.request('/profile', dict(dict(op=op, device=device, nonce=secrets.token_hex(16)), **more))

    def end(self: 'EarlyTest', owner: str, winner: int = 1, style: str = 'pressure', level: str = 'deckhand', **more: Any) -> dict:
        """A Bot Match of this captain as the host settles one; its line in the history."""
        token = more.pop('token', secrets.token_hex(12))
        deck = more.pop('deck', self.decks['ST-01'])
        lead = deck['leader'] if isinstance(deck, dict) else 'ST01-001'
        view = dict(result=dict(winner=winner, draw=False, reason=more.pop('reason', 'life')), turn=more.pop('turn', 9), you=dict(life_count=more.pop('life', 4)))
        opponent = more.pop('opponent', self.store.meetings[trial.MEETINGS[f'{style} {level}'][0]])
        state = dict(dict(token=token, view=view, settings=dict(mode='bot', level=level, style=style, deck=deck, opponent=opponent)), **more)
        with self.store.db:
            self.store.record_result(dict(state=state), dict(players=[dict(captain=owner, leader=lead), dict(name='Computer', leader='ST02-001', face='ST02-001')]))
        return self.store.profiles.read(owner)['results'][-1]

    def fund(self: 'EarlyTest', owner: str) -> None:
        """Enough Berries for whatever this test buys."""
        with self.store.db:
            self.store.profiles.credit(owner, 'test:'+secrets.token_hex(4), 5000)

    def berries(self: 'EarlyTest', owner: str) -> int:
        """What the ledger says this captain has."""
        return self.store.profiles.balance(owner)

    def test_the_catalog_holds_every_card_and_names_the_first_six_decks(self: 'EarlyTest') -> None:
        page = json.loads(self.table.guest_catalog)
        self.assertEqual(page['trial']['decks'], list(trial.DECKS))
        self.assertGreater(len(page['cards']), 3000)
        self.assertEqual(set(self.store.crews), set(trial.RECRUITS))

    def test_only_what_is_not_ready_is_refused(self: 'EarlyTest') -> None:
        new = dict(op='new', mode='bot', level='fast', deck='ST-01', opponent='ST-02')
        for path, data in [('/table', new), ('/table', dict(new, mode='guided', level=None)), ('/room', dict(op='find', mode='extra')), ('/profile', dict(op='buy')),
                           ('/replay', dict(op='watch')), ('/replay', dict(op='coach')), ('/table', dict(new, mode='draft', level=None)), ('/list', dict(text='x'))]:
            self.assertIsNone(trial.refused(path, data), (path, data))
        for path, data in [('/table', dict(new, level='admiral')), ('/table', dict(new, level='rookie')), ('/table', dict(new, mode='friendly')), ('/table', dict(new, mode='extra_ranked', level='admiral')), ('/table', dict(op='replay')),
                           ('/table', {}), ('/room', dict(op='kick')), ('/room', dict(op='find', mode='draft')),
                           ('/room', dict(op=['find'])), ('/profile', dict(op='order')), ('/profile', dict(op='enable', library={})),
                           ('/replay', dict(op='cup')), ('/other', dict(op='x'))]:
            with self.subTest(path=path, data=data):
                self.assertEqual(trial.refused(path, data), trial.CLOSED)

    def test_the_chosen_recruits_fit_their_crews(self: 'EarlyTest') -> None:
        library = self.table.library
        for lead, jobs in trial.RECRUITS.items():
            self.assertEqual(len({number for job in jobs for number in job}), 9)
            for kind, numbers in enumerate(jobs):
                for number in numbers:
                    self.assertNotIn(number, self.store.crews[lead])
                    self.assertEqual((library[number]['colors'], trial.job(library[number])), (library[lead]['colors'], kind), number)

    def test_a_first_win_pays_offers_three_and_does_so_once(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        self.assertEqual(self.end(owner, winner=2).get('bounty'), None)
        self.assertEqual((self.berries(owner), self.store.profiles.read(owner).get('crews')), (50, None), 'a loss pays little and brings nobody')
        self.assertEqual(self.end(owner)['bounty'], 50)
        self.assertEqual(self.berries(owner), 250)
        offer = self.store.profiles.read(owner)['crews']['ST01-001']['pressure deckhand']['cards']
        self.assertEqual([trial.job(self.table.library[number]) for number in offer], [0, 1, 2])
        self.assertNotIn('bounty', self.end(owner))
        self.assertEqual(self.berries(owner), 325, 'a rival beaten before pays half')
        self.assertEqual(self.store.profiles.read(owner)['crews']['ST01-001'], {'pressure deckhand': dict(cards=offer)})
        for wrong in (dict(leader='ST01-001', offer='pressure deckhand', card='ST01-002'), dict(leader='ST01-001', offer='guard deckhand', card=offer[0]),
                      dict(leader=[1], offer={}, card=offer[0])):
            with self.assertRaises(ValueError):
                self.act(device, 'recruit', **wrong)
        self.act(device, 'recruit', leader='ST01-001', offer='pressure deckhand', card=offer[1])
        self.assertEqual(self.store.profiles.read(owner)['captain']['owned'][offer[1]], 2)
        with self.assertRaisesRegex(ValueError, 'already chose'):
            self.act(device, 'recruit', leader='ST01-001', offer='pressure deckhand', card=offer[0])

    def test_a_deck_of_cards_not_owned_plays_and_takes_no_rival(self: 'EarlyTest') -> None:
        _, owner = self.captain()
        deck = dict(leader='ST01-001', cards=[['OP01-025', 4], *self.store.crews['ST01-001'].items()][:12])
        line = self.end(owner, deck=deck)
        self.assertTrue(line['open'])
        self.assertEqual((self.berries(owner), self.store.profiles.read(owner).get('crews')), (150, None))

    def test_all_three_rivals_of_a_level_bring_one_poster(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        for style in (*trial.RIVALS, *trial.RIVALS):
            self.end(owner, style=style, level='sailor')
        self.assertEqual(self.store.profiles.read(owner)['captain']['posters'], {'R': 1})
        rare = next(n for n, c in self.table.library.items() if c['rarity'] == 'R' and c['category'] == 'character')
        self.act(device, 'poster', card=rare)
        with self.assertRaises(ValueError):
            self.act(device, 'poster', card=rare)

    def test_a_crate_suits_its_crew_and_a_look_costs_more_each_time(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        with self.assertRaisesRegex(ValueError, 'Not enough'):
            self.act(device, 'buy', item='crate:ST03-001')
        self.end(owner)
        self.fund(owner)
        for lead in trial.RECRUITS:
            before = self.berries(owner)
            opened = self.act(device, 'buy', item='crate:'+lead)['opened'] if before >= 200 else None
            if opened:
                self.assertEqual(self.berries(owner), before-200+sum(opened['berries']))
                self.assertEqual(len(set(opened['picks'])), 6)
                self.assertTrue(all(self.table.library[n]['colors'] == self.table.library[lead]['colors'] for n in opened['picks']))
                self.assertIn(self.table.library[opened['picks'][-1]]['rarity'], ('R', 'SR', 'SEC'))
        for price in (50, 100, 200):
            before, old = self.berries(owner), self.store.profiles.read(owner)['crews']['ST01-001']['pressure deckhand']['cards']
            self.act(device, 'look', leader='ST01-001', offer='pressure deckhand')
            new = self.store.profiles.read(owner)['crews']['ST01-001']['pressure deckhand']['cards']
            self.assertEqual((before-self.berries(owner), set(old) & set(new)), (price, set()))
        with self.assertRaises(ValueError):
            self.act(device, 'buy', item='crate:ST01-002')
        with self.assertRaises(ValueError):
            self.act(device, 'buy', item='crate:ST01-001', currency='pearls')

    def test_a_cup_is_three_matches_paid_once(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        for _ in range(2):
            self.end(owner)
        with self.assertRaisesRegex(ValueError, 'cards you own'):
            self.act(device, 'cup', level='sailor', deck=dict(leader='ST01-001', cards=[['OP01-025', 4], ['ST01-002', 4]]))
        self.act(device, 'cup', level='sailor', deck='ST-01')
        with self.assertRaisesRegex(ValueError, 'Finish the cup'):
            self.act(device, 'cup', level='sailor', deck='ST-01')
        before = self.berries(owner)
        styles = []
        for turn in range(3):
            state = self.store.request('/table', dict(op='new', profileDevice=device, cup=True, mode='bot', level='full', style='guard', deck='ST-02', opponent='ST-01'))
            styles.append((state['settings']['style'], state['settings']['level'], state['view']['you']['leader']['number']))
            self.end(owner, winner=1 if turn else 2, token=state['token'], style=styles[-1][0], level='sailor', deck='ST-01')
            self.store.request('/table', dict(op='discard', profileDevice=device, token=state['token']))
        self.assertEqual(styles, [(style, 'sailor', 'ST01-001') for style in trial.RIVALS])
        after = self.store.profiles.read(owner)
        self.assertEqual((after['lastCup']['played'], after['lastCup']['prize'], 'cup' in after), ([False, True, True], 125, False))
        self.assertTrue(all(row['staked'] for row in after['results'][-3:]))
        self.assertEqual(self.berries(owner)-before, 125, 'a cup pays its prize and nothing else')

    def test_a_second_sweep_in_a_week_only_pays_the_entry_and_cards_change_for_berries(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        self.fund(owner)
        other = dict(leader='ST01-001', cards=[list(row) for row in self.store.meetings['ST-01']['cards']])
        prizes, posters = [], []
        for sweep in range(2):
            self.act(device, 'cup', level='deckhand', deck='ST-01')
            with self.assertRaisesRegex(ValueError, 'between two matches'):
                self.act(device, 'refit', deck=other)
            for turn in range(3):
                state = self.store.request('/table', dict(op='new', profileDevice=device, cup=True, mode='bot', level='deckhand'))
                self.end(owner, token=state['token'], style=trial.RIVALS[turn], level='deckhand')
                self.store.request('/table', dict(op='discard', profileDevice=device, token=state['token']))
                if not sweep and not turn:
                    with self.assertRaisesRegex(ValueError, 'deck you are playing'):
                        self.act(device, 'refit', deck=other)
                    with self.assertRaisesRegex(ValueError, 'Leader stays'):
                        self.act(device, 'refit', deck='ST-02')
                    record = self.store.profiles.read(owner)
                    record['captain']['owned']['OP01-025'] = 4
                    with self.store.db:
                        self.store.profiles.save(owner, record)
                    changed: dict[str, Any] = dict(other, cards=[[number, int(copies)-(number == 'ST01-006')*2] for number, copies in other['cards']]+[['OP01-025', 2]])
                    before = self.berries(owner)
                    self.act(device, 'refit', deck=changed)
                    self.assertEqual((before-self.berries(owner), self.store.profiles.read(owner)['cup']['deck']), (10, changed))
            last = self.store.profiles.read(owner)['lastCup']
            prizes.append(last['prize'])
            posters.append(last['poster'])
        self.assertEqual((prizes, posters), ([150, 50], ['UC', None]))

    def test_an_expedition_pays_for_the_ways_taken_and_ends_after_two_losses(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        self.fund(owner)
        with self.assertRaisesRegex(ValueError, 'Veteran or below'):
            self.act(device, 'expedition', level='full', deck='ST-01')
        start = dict(op='new', profileDevice=device, cup=True, mode='bot', level='deckhand')
        for ways, winners, prize, poster in (((1, 1, 0, 1), (1, 1, 1, 1), 350, 'R'), ((1, 1, 0, 1), (1, 1, 1, 1), 116, None), ((1, 0), (2, 2), 0, None)):
            self.act(device, 'expedition', level='sailor', deck='ST-01')
            route = self.store.profiles.read(owner)['cup']['route']
            self.assertEqual([[way['level'] for way in stage] for stage in route], [['sailor', 'mate']]*trial.STAGES)
            before = self.berries(owner)
            for stage, (way, winner) in enumerate(zip(ways, winners)):
                with self.assertRaisesRegex(ValueError, 'Choose a way'):
                    self.store.request('/table', start)
                self.act(device, 'route', way=1-way)
                self.act(device, 'route', way=way)
                state = self.store.request('/table', start)
                self.assertEqual((state['settings']['style'], state['settings']['level']), (route[stage][way]['style'], route[stage][way]['level']))
                self.assertRaises(ValueError, self.act, device, 'route', way=0)
                self.end(owner, winner=winner, token=state['token'], style=state['settings']['style'], level=state['settings']['level'])
                self.store.request('/table', dict(op='discard', profileDevice=device, token=state['token']))
            after = self.store.profiles.read(owner)
            self.assertEqual((after['lastCup']['prize'], after['lastCup']['poster'], 'cup' in after, self.berries(owner)-before), (prize, poster, False, prize))

    def test_a_leader_is_mastered_and_the_chest_counts_rivals(self: 'EarlyTest') -> None:
        _, owner = self.captain()
        for level in ('deckhand', 'sailor'):
            for style in trial.RIVALS:
                self.end(owner, style=style, level=level)
        record = self.store.profiles.read(owner)
        self.assertEqual((len(record['mastery']['ST01-001']), record['captain']['posters']), (6, {'UC': 1, 'R': 2}))
        self.assertEqual(self.store.profiles.shown(owner, record)['chest'], 6)

    def test_a_contract_is_judged_by_its_rule_and_pays_once(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        self.fund(owner)
        whole = dict(id='2026w53-whole', rule='whole', style='guard')
        with unittest.mock.patch.object(trial, 'contracts', return_value=('2026w53', [whole, dict(id='2026w53-events', rule='events', style='control')])):
            with self.assertRaisesRegex(ValueError, 'No Events'):
                self.act(device, 'contract', level='mate', contract='2026w53-events', deck='ST-01')
            for life, pays, open_offer in ((2, -100, False), (3, 200, True)):
                before = self.berries(owner)
                self.act(device, 'contract', level='mate', contract=whole['id'], deck='ST-01')
                state = self.store.request('/table', dict(op='new', profileDevice=device, cup=True, mode='bot', level='deckhand'))
                self.assertEqual((state['settings']['style'], state['settings']['level']), ('guard', 'mate'))
                self.end(owner, token=state['token'], style='control', level='mate', opponent='ST-02', life=life)
                self.store.request('/table', dict(op='discard', profileDevice=device, token=state['token']))
                self.assertEqual(self.berries(owner)-before, pays)
                self.assertEqual('2026w53-whole mate' in self.store.profiles.read(owner).get('crews', {}).get('ST01-001', {}), open_offer)
            with self.assertRaisesRegex(ValueError, 'not open'):
                self.act(device, 'contract', level='mate', contract=whole['id'], deck='ST-01')

    def test_every_meeting_has_a_legal_deck_and_a_week_three_contracts(self: 'EarlyTest') -> None:
        self.assertEqual(set(trial.MEETINGS), {f'{style} {level}' for style in trial.RIVALS for level in trial.LEVELS})
        for deck, *_ in trial.MEETINGS.values():
            self.assertTrue(formats.verdict(self.table, self.store.meetings[deck], 'bot')['legal'], deck)
        for week in range(60):
            _, three = trial.contracts(date(2027, 1, 1)+timedelta(weeks=week))
            self.assertEqual((len({one['rule'] for one in three}), {one['style'] for one in three}), (3, set(trial.RIVALS)))

    def test_a_rival_counts_only_with_the_deck_that_waits_there(self: 'EarlyTest') -> None:
        _, owner = self.captain()
        self.assertTrue(self.end(owner, opponent='ST-01')['open'])
        self.assertNotIn('beaten', self.store.profiles.read(owner)['captain'])

    def test_engraving_costs_berries_and_changes_only_the_face(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        self.fund(owner)
        self.act(device, 'engrave', card='ST01-001')
        self.assertEqual((self.berries(owner), self.store.profiles.read(owner)['captain']['engraved']), (4600, ['ST01-001']))
        for number in ('ST01-001', 'OP01-120', None):
            with self.assertRaises(ValueError):
                self.act(device, 'engrave', card=number)
        record = self.table.library['ST01-001']
        self.assertNotEqual(illustrations.reading('ST01-001', record), illustrations.reading('ST01-001', record, True))

    def test_a_cup_match_left_behind_is_a_loss(self: 'EarlyTest') -> None:
        device, owner = self.captain()
        for _ in range(2):
            self.end(owner)
        self.act(device, 'cup', level='deckhand', deck='ST-01')
        start = dict(op='new', profileDevice=device, cup=True, mode='bot', level='deckhand')
        for _ in range(3):
            state = self.store.request('/table', start)
            self.store.request('/table', dict(op='discard', profileDevice=device, token=state['token']))
        with self.assertRaisesRegex(ValueError, 'last one'):
            self.store.request('/table', start)
        self.assertEqual(self.store.profiles.read(owner)['lastCup']['played'], [False]*3)

    def test_a_captain_of_the_first_weeks_keeps_wins_and_recruits(self: 'EarlyTest') -> None:
        _, owner = self.captain()
        self.end(owner)
        old = self.store.profiles.read(owner)
        old['captain'].pop('beaten')
        old['captain']['owned'] = {'ST01-001': 1}
        old['crews'] = {'ST01-001': dict(pressure=dict(cards=['OP05-013', 'OP01-025', 'OP01-029'], card='OP01-025', out='ST01-006'), control=dict(cards=['OP01-019', 'OP04-010', 'OP01-026']))}
        with self.store.db:
            self.store.profiles.save(owner, old)
            self.store.profiles.board()
            once = self.store.profiles.read(owner)
            self.store.profiles.board()
        now = self.store.profiles.read(owner)
        self.assertEqual(once, now)
        self.assertEqual((now['captain']['beaten'], now['captain']['owned']['OP01-025'], now['captain']['owned']['ST07-002']), ({'pressure deckhand': True}, 2, 4))
        self.assertEqual(set(now['crews']['ST01-001']), {'pressure deckhand', 'control deckhand'})

    def test_a_face_prints_a_counter_only_on_a_character(self: 'EarlyTest') -> None:
        page = json.loads(self.table.guest_catalog)['cards']
        for make in (illustrations.reading, illustrations.face):
            for number, record in page.items():
                if 'counter' in record['name'].lower():
                    continue  # an Event named for one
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
        self.assertEqual(replays.unpack(found['match'])['settings']['level'], 'mate')
        self.assertEqual(self.store.evidence(self.captain()[1], dict(token=state['token'])), {}, 'only for who plays it')
        with self.store.db:
            trial.keep(self.store.db, owner, dict(replays.report(dict(text='Wrong ruling'), 'test', None), **found))
        self.assertEqual([(p['text'], p['match']) for p in trial.waiting(self.store.db)], [('Wrong ruling', True)])

    def test_the_mac_app_has_the_crossing_without_the_limits_for_strangers(self: 'EarlyTest') -> None:
        """A captain from before the crossing keeps every card and win; crates, contracts and cups are open, and so is all the rest."""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        log = self.enterContext(tempfile.TemporaryFile())
        table = gui.Table(self.enterContext(gui.play.open_server(log)))
        store = host_store.Store(folder/'state', table, strict=False)
        self.addCleanup(store.close)
        old = secrets.token_hex(32)
        owner = store.request('/profile', dict(op='enable', device=old, captain=dict(name='Before', face='ST01-001', owned={'OP01-025': 3})))['owner']
        with self.assertRaisesRegex(ValueError, 'Unknown profile'):
            store.request('/profile', dict(op='cup', device=old, nonce=secrets.token_hex(16), level='deckhand', deck='ST-01'))
        before = store.profiles.read(owner)
        store.open_crossing()
        after = store.profiles.read(owner)
        self.assertFalse(store.trial or store.public)
        self.assertTrue(all(after['captain']['owned'][number] >= copies for number, copies in before['captain']['owned'].items()))
        self.assertEqual({k: v for k, v in after['captain'].items() if k not in ('owned', 'beaten')}, {k: v for k, v in before['captain'].items() if k != 'owned'})
        fresh = secrets.token_hex(32)
        newcomer = store.request('/profile', dict(op='enable', device=fresh, captain=dict(name='New', face='ST01-001')))['owner']
        for captain, device in ((owner, old), (newcomer, fresh)):
            self.assertFalse(trial.short(store.profiles.read(captain)['captain']['owned'], self.decks['ST-04']))
            with store.db:
                store.profiles.credit(captain, 'test:'+captain, 1000)
            store.request('/profile', dict(op='buy', device=device, nonce=secrets.token_hex(16), item='crate:ST01-001'))
            store.request('/profile', dict(op='cup', device=device, nonce=secrets.token_hex(16), level='deckhand', deck=self.decks['ST-01']))
        page = json.loads(trial.catalog(table.catalog, early=False))
        self.assertFalse(page['trial']['early'])
        self.assertTrue(json.loads(self.table.guest_catalog)['trial']['early'])

    def test_a_phone_network_is_not_locked_out(self: 'EarlyTest') -> None:
        spend = conduct.limiter(lambda: 0.0, {**conduct.LIMITS, 'captain': trial.CAPTAINS})
        self.assertEqual([spend('192.0.2.1', ['captain']) for _ in range(60)], [0]*60)
        self.assertGreater(spend('192.0.2.1', ['captain']), 0)


if __name__ == '__main__':
    unittest.main()
