"""Integration checks for the graphical table with a real rules process."""
import tempfile
import unittest

if __package__:
    from . import gui
else:
    import gui


def settle(table, state):
    """Advance the computer one decision at a time until the player decides, keeping every event."""
    events = list(state['events'])
    while state['ask']['kind'] == 'waiting' and not state['view']['result']:
        state = table.update(dict(op='advance', token=state['token'], decision=state['ask']['decision']))
        events += state['events']
    return dict(state, events=events)


class TableTests(unittest.TestCase):
    def setUp(self):
        log = self.enterContext(tempfile.TemporaryFile())
        proc = self.enterContext(gui.play.open_server(log))
        self.table = gui.Table(proc)
        self.initial = self.table.update({'op': 'state'})

    def test_invalid_settings_and_moves_preserve_match(self):
        current = dict(token=self.initial['token'], decision=self.initial['ask']['decision'])
        for command in (dict(op='new', deck='missing'), dict(op='new', level='missing'),
                        dict(op='move', choice=True), dict(op='move', choice=999),
                        dict(op='truth'), dict(op='new', seed=-1)):
            with self.subTest(command=command):
                with self.assertRaises((ValueError, RuntimeError)):
                    self.table.update({**current, **command})
                self.assertEqual(self.table.update({'op': 'state'})['view'], self.initial['view'])

    def test_stale_move_does_not_advance_table(self):
        keep = dict(token=self.initial['token'], decision=self.initial['ask']['decision'], op='move', choice=0)
        view = settle(self.table, self.table.update(keep))['view']
        self.assertEqual(view['turn'], 1)
        with self.assertRaises(ValueError):
            self.table.update(keep)
        self.assertEqual(self.table.update({'op': 'state'})['view'], view)

    def test_view_is_for_human_even_when_client_requests_ai(self):
        state = self.table.update(dict(op='state', seat=2, allow_truth=True))
        self.assertEqual(state['view']['seat'], 1)
        self.assertIsNone(state['view']['opponent']['hand'])
        self.assertEqual(len(state['view']['you']['hand']), 5)
        self.assertNotIn('truth', state)

    def test_custom_deck_checked_before_replacing_match(self):
        catalog = self.table.library
        self.assertEqual(set(catalog), set(gui.operations.roster(gui.operations.ROSTER)[0]))
        deck = self.table.starters[0]
        args = dict(op='new', token=self.initial['token'], decision=self.initial['ask']['decision'])
        with self.assertRaises((RuntimeError, ValueError)):
            self.table.update({**args, 'deck': dict(leader=deck['leader'], cards=deck['cards'][:-1])})
        self.assertEqual(self.table.update({'op':'state'})['view'], self.initial['view'])
        custom = {'leader':'OP01-060', 'cards':[['OP01-075',50]]}
        self.assertTrue(self.table.update(dict(op='check',deck=custom))['legal'])
        started = self.table.update({**args, 'deck':custom,'opponent':'ST-01'})
        self.assertEqual(started['view']['you']['leader']['number'], 'OP01-060')
        self.assertEqual(started['view']['opponent']['leader']['number'], 'ST01-001')
        self.assertIn('OP01-075', started['cards'])
        self.assertNotIn('OP02-024', started['cards'])

    def test_move_cues_are_seat_filtered_and_not_replayed(self):
        state = settle(self.table, self.table.update(dict(op='move', token=self.initial['token'],
                                                          decision=self.initial['ask']['decision'],choice=0)))
        self.assertTrue(any(e['kind']=='turn_started' for e in state['events']))
        self.assertFalse(any(e.get('seat')==2 and e.get('to')=='life' and e.get('card')
                             for e in state['events']))
        self.assertEqual(self.table.update({'op':'state'})['events'], [])

    def test_room_uses_distinct_private_views(self):
        room = self.table.rooms.update
        host = room(dict(op='create', first='host', name='One', deck='ST-01'))
        code = host['code']
        guest = room(dict(op='join', code=code, name='Two', deck='ST-02'))
        def request(player, op, **args):
            return room(dict(op=op, code=code, key=player['key'], **args))
        with self.assertRaises(ValueError):
            request(guest, 'start')
        with self.assertRaises(ValueError):
            room(dict(op='join', code=code, deck='ST-01'))
        first = request(host, 'start')['state']
        second = request(guest, 'poll', seat=1)['state']
        self.assertEqual(first['view']['seat'], 1)
        self.assertEqual(second['view']['seat'], 2)
        for own, other in ((first, second), (second, first)):
            self.assertIsNone(own['view']['opponent']['hand'])
            self.assertEqual(own['settings'], {'level':'human'})
            self.assertEqual(len(own['view']['you']['hand']), 5)
            self.assertNotIn(other['view']['you']['hand'][0]['number'], own['cards'])
        self.assertEqual(second['ask']['kind'], 'waiting')
        self.assertNotIn('choices', second['ask'])
        move = dict(choice=0, decision=0, token=first['token'])
        with self.assertRaises(RuntimeError):
            request(guest, 'move', **move)
        kept = request(host, 'move', **move)
        self.assertEqual(kept['state']['ask']['kind'], 'waiting')
        self.assertEqual(request(guest, 'poll')['state']['ask']['kind'], 'mulligan')
        self.assertEqual(request(host,'leave'), {'left': True})
        with self.assertRaises(ValueError):
            request(guest,'poll')
        self.assertEqual(self.table.update({'op':'state'})['view'], self.initial['view'])

    def test_room_requires_legal_decks_and_active_membership(self):
        room = self.table.rooms.update
        host = room(dict(op='create', deck='ST-01'))
        with self.assertRaises(ValueError):
            room(dict(op='poll', code=host['code']))
        with self.assertRaises(ValueError):
            room(dict(op='join', code=host['code'], deck={'leader':'ST01-001','cards':[]}))
        self.assertEqual(len(room(dict(op='poll',code=host['code'],key=host['key']))['players']),1)

    def test_source_checkout_can_display_cards_without_local_art(self):
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            card = self.table.library['ST01-001']
            data, mime = gui.card_image(root, 'thumb', card['number'], card)
            self.assertEqual(mime, 'image/svg+xml')
            self.assertIn(b'Monkey.D.Luffy', data)
            (root / 'ST01-001.jpg').write_bytes(b'full size')
            self.assertEqual(gui.card_image(root, 'thumb', card['number'], card), (b'full size', 'image/jpeg'))

    def test_collection_only_never_reaches_engine(self):
        from unittest.mock import patch
        number='ZZ99-001'
        held={number:dict(number=number,held=True)}
        with patch.object(gui.operations,'collection_only',return_value=held):
            table=gui.Table(self.table.process)
        self.assertIn(number,table.held)
        self.assertNotIn(number,table.library)
        deck=dict(leader='ST01-001',cards=[[number,1]])
        with self.assertRaises(ValueError):
            table.deck_spec(deck)
        with self.assertRaises(ValueError):
            table.rooms.player(dict(deck=deck))

    def test_discovery_pairs_only_the_same_format(self):
        room=self.table.rooms.update
        private=room(dict(op='create',deck='ST-01'))
        self.assertFalse(any(room(dict(op='available'))['waiting'].values()))
        host=room(dict(op='find',mode='extra',deck='ST-01'))
        with self.assertRaises(ValueError):
            room(dict(op='join',code=host['code'],deck='ST-02'))
        with self.assertRaises(ValueError):
            room(dict(op='find',mode='standard',deck='ST-01'))
        ranked=room(dict(op='find',mode='extra_ranked',deck='ST-02'))
        self.assertFalse(ranked['started'])
        self.assertEqual(room(dict(op='available'))['waiting'],dict(extra=1,extra_ranked=1,standard=0,standard_ranked=0))
        guest=room(dict(op='find',mode='extra',deck='ST-02'))
        self.assertTrue(guest['started'])
        self.assertEqual(guest['code'],host['code'])
        self.assertIsNone(guest['state']['view']['opponent']['hand'])
        self.assertEqual(guest['state']['settings'],dict(level='human',mode='extra'))
        self.assertTrue(room(dict(op='cancel',code=host['code'],key=host['key']))['started'])
        self.assertTrue(room(dict(op='cancel',code=ranked['code'],key=ranked['key']))['left'])
        self.assertFalse(any(room(dict(op='available'))['waiting'].values()))
        self.assertFalse(room(dict(op='poll',code=private['code'],key=private['key']))['started'])

    def test_disconnected_search_expires(self):
        from unittest.mock import patch
        room=self.table.rooms.update
        old=room(dict(op='find',mode='extra',deck='ST-02'))
        with patch.object(gui.rooms.time,'monotonic',return_value=10**12):
            self.assertEqual(self.table.rooms.active_count(),0)
            new=room(dict(op='find',mode='extra',deck='ST-01'))
            self.assertFalse(new['started'])
            self.assertNotEqual(old['code'],new['code'])

    def test_ranked_concession_preserves_results_for_both_seats(self):
        room=self.table.rooms.update
        seats=[room(dict(op='find',mode='extra_ranked',deck=d)) for d in ('ST-01','ST-02')]
        def act(i,op,**args):
            return room(dict(op=op,code=seats[i]['code'],key=seats[i]['key'],**args))
        loss=act(0,'leave')['state']
        self.assertEqual(loss['view']['result'],dict(draw=False,winner=2,reason='concession'))
        self.assertEqual(loss['ask']['kind'],'game_over')
        with self.assertRaises(ValueError):
            act(1,'move',token=loss['token'],decision=0,choice=0)
        act(0,'leave')
        win=act(1,'poll')['state']
        self.assertEqual(win['token'],loss['token'])
        self.assertEqual(win['view']['result'],loss['view']['result'])
        self.assertIsNone(win['view']['opponent']['hand'])
        act(1,'leave')
        self.assertEqual(self.table.rooms.active_count(),0)

    def matched(self, mode='extra_ranked', private=False):
        """Two seats in one game, and a request made by one of them at a given second."""
        from unittest.mock import patch
        start = gui.rooms.time.monotonic()
        def at(second, i, op='poll', **args):
            with patch.object(gui.rooms.time, 'monotonic', return_value=start+second):
                return self.table.rooms.update(dict(op=op, code=seats[i]['code'], key=seats[i]['key'], **args))
        if private:
            seats = [self.table.rooms.update(dict(op='create', first='host', deck='ST-01'))]
            seats.append(self.table.rooms.update(dict(op='join', code=seats[0]['code'], deck='ST-02')))
            at(0, 0, 'start')
        else:
            seats = [self.table.rooms.update(dict(op='find', mode=mode, deck=d)) for d in ('ST-01', 'ST-02')]
        return at

    def test_a_matched_rival_who_stays_away_loses(self):
        at = self.matched()
        at(1, 0)
        at(1, 1)
        self.assertEqual(at(20, 0)['away'], 120)
        self.assertEqual(at(80, 0).get('away'), 120, 'this seat was away too, so its own wait begins again')
        for second in range(90, 200, 10):
            self.assertFalse(at(second, 0)['finished'])
        won = at(200, 0)
        self.assertEqual(won['state']['view']['result'], dict(draw=False, winner=1, reason='concession', cause='away'))
        self.assertNotIn('away', won)
        self.assertEqual(at(300, 1)['state']['view']['result']['winner'], 1, 'and is told so on coming back')

    def test_a_matched_rival_who_returns_in_time_plays_on(self):
        at = self.matched()
        at(1, 0)
        at(1, 1)
        for second in range(10, 111, 10):
            at(second, 0)
        self.assertNotIn('away', at(111, 1))
        self.assertNotIn('away', at(112, 0))
        for second in range(120, 170, 10):
            self.assertFalse(at(second, 1)['finished'] or at(second, 0)['finished'])

    def test_a_matched_player_who_never_chooses_loses(self):
        at = self.matched()
        first = at(1, 0)
        slow = first['clock']['seat']
        self.assertEqual(at(1, 1)['clock'], dict(seat=slow, left=179))
        for second in range(10, 180, 10):
            for i in (0, 1):
                self.assertFalse(at(second, i)['finished'])
        self.assertEqual(at(175, 0)['clock'], dict(seat=slow, left=5))
        at(180, 1)
        lost = at(182, 0)
        self.assertEqual(lost['state']['view']['result'], dict(draw=False, winner=3-slow, reason='concession', cause='clock'))

    def test_a_choice_starts_the_clock_again(self):
        at = self.matched()
        state = at(1, 0)['state']
        slow = at(1, 1)['clock']['seat']-1
        state = at(2, slow)['state']
        for second in range(10, 170, 10):
            at(second, 0)
            at(second, 1)
        moved = at(170, slow, 'move', token=state['token'], decision=state['ask']['decision'], choice=0)
        self.assertGreater(moved['clock']['left'], 170)
        self.assertFalse(at(171, 1-slow)['finished'] or at(184, slow)['finished'])

    def test_slow_choices_add_up_over_a_match(self):
        from unittest.mock import patch
        at = self.matched()
        with patch.object(gui.rooms, 'THINKING', 400):
            states = [at(0, i)['state'] for i in (0, 1)]
            spent, second = [0, 0], 0  # the match starts at second 0
            while True:
                chooser = at(second, 0)['clock']['seat']
                i = chooser-1
                if spent[i]+150 >= 400:
                    break
                for later in range(second+10, second+150, 10):
                    self.assertFalse(at(later, 0)['finished'] or at(later, 1)['finished'])
                second, spent[i] = second+150, spent[i]+150
                states[i] = at(second, i).get('state') or states[i]
                ask = at(second, i, token=None)['state']['ask']
                at(second, i, 'move', token=states[i]['token'], decision=ask['decision'], choice=0)
            left = 400-spent[i]
            self.assertEqual(at(second, 0)['clock'], dict(seat=chooser, left=left), 'less than one decision may take')
            for later in range(second+10, second+left, 10):
                self.assertFalse(at(later, 0)['finished'] or at(later, 1)['finished'])
            at(second+left-1, 1)
            lost = at(second+left+1, 0, token=None)
        self.assertEqual(lost['state']['view']['result'], dict(draw=False, winner=3-chooser, reason='concession', cause='clock'))

    def test_friends_tables_have_no_clock(self):
        at = self.matched(private=True)
        at(1, 0)
        at(1, 1)
        for second in range(10, 900, 10):
            seen = at(second, 0)
        self.assertFalse(seen['finished'] or 'away' in seen or 'clock' in seen)

    def test_only_host_can_release_offline_guest_before_play(self):
        room=self.table.rooms.update
        host=room(dict(op='create',deck='ST-01'))
        guest=room(dict(op='join',code=host['code'],deck='ST-02'))
        release=dict(op='release_guest',code=host['code'],key=host['key'])
        with self.assertRaises(ValueError):
            room(release)
        self.table.rooms.rooms[host['code']]['players'][1]['seen']-=30
        self.assertEqual(len(room(release)['players']),1)
        self.assertEqual(room(dict(op='join',code=host['code'],deck='ST-02'))['seat'],2)
        with self.assertRaises(ValueError):
            room(dict(op='poll',code=host['code'],key=guest['key']))
