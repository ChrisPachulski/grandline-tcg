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
