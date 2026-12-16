"""Decisions outside the example list and time-independent Full AI recovery."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import gui, play
else:
    import gui, play


def settle(table, state):
    """Advance the computer one decision at a time until the player decides."""
    while state['ask']['kind'] == 'waiting' and not state['view']['result']:
        state = table.update(dict(op='advance', token=state['token'], decision=state['ask']['decision']))
    return state


class Parity(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'solo.json'
        self.table = self.open()

    def launch(self):
        log = self.enterContext(tempfile.TemporaryFile())
        return self.enterContext(play.open_server(log))

    def open(self):
        return gui.Table(self.launch(), self.path, restart=self.launch)

    def spec(self):
        starter = next(d for d in self.table.starters if d['id'] == 'ST-01')
        return dict(leader=starter['leader'], cards=[
            ['OP01-016' if n == 'ST01-002' else n, count] for n, count in starter['cards']])

    def move(self, state, **args):
        return self.table.update(dict(op='move', token=state['token'], decision=state['ask']['decision'], **args))

    def test_unlisted_order_and_checkpoint(self):
        self.table.start(dict(deck=self.spec(), seed=4))
        state = self.table.update(dict(op='state'))
        for index in (0, 1, 2):
            state = settle(self.table, self.move(state, choice=index))
        ask = state['ask']
        self.assertEqual((ask['kind'], len(ask['choices'])), ('order', 24))
        order = [item['id'] for item in reversed(ask['cards'])]
        self.assertNotIn(order, [move['order'] for move in ask['choices']])
        with patch('builtins.input', return_value='a '+' '.join(map(str, order))):
            answer = play.read_choice(ask, {}, {}, '', state['view'])
        self.assertEqual(answer, dict(do='order', order=order))
        for bad in ([True], [0], [order[0]]*5, order[:-1], [999999]):
            with self.assertRaises((RuntimeError, ValueError)):
                self.move(state, answer=dict(do='order', order=bad))
            self.assertEqual(self.table.update(dict(op='state'))['view'], state['view'])
        after = self.move(state, answer=answer)
        self.assertEqual(after['ask']['decision'], ask['decision']+1)
        restored = self.open().update(dict(op='state'))
        self.assertEqual(self.table.fingerprint(after), self.table.fingerprint(restored))

    def test_private_seat_unlisted_order(self):
        room = self.table.rooms.update
        host = room(dict(op='create', first='host', deck=self.spec()))
        guest = room(dict(op='join', code=host['code'], deck='ST-02'))
        def send(p, op, **kw):
            return room(dict(op=op, key=p['key'], code=p['code'], **kw))['state']
        original = self.table.call
        def seeded(op, **kw):
            if op == 'start':
                kw['seed'] = 4
            return original(op, **kw)
        with patch.object(self.table, 'call', seeded):
            state = send(host, 'start')
        for i, (seat, choice) in enumerate(((host, 0), (guest, 0), (host, 1), (host, 2))):
            state = send(seat, 'move', token=state['token'], decision=i, choice=choice)
        ids = [item['id'] for item in reversed(state['ask']['cards'])]
        move = dict(token=state['token'], decision=4, answer=dict(do='order', order=ids))
        with self.assertRaises(RuntimeError):
            send(guest, 'move', **move)
        self.assertEqual(send(host, 'move', **move)['ask']['decision'], 5)
        self.assertIsNone(send(guest,'poll')['view']['opponent']['hand'])

    def test_full_search_is_not_rerun_on_restore(self):
        state=self.table.update(dict(op='state'))
        state=self.table.update(dict(op='new',token=state['token'],decision=state['ask']['decision'],
                                     seed=9,first='ai',level='full'))
        state=settle(self.table,state)
        state=settle(self.table,self.move(state,choice=0))
        end=next(c for c in state['ask']['choices'] if c['do']=='end_turn')
        state=settle(self.table,self.move(state,choice=end['n']))
        self.assertNotIn('trace',state)
        self.assertTrue(self.table.ai_turns)
        original=play.call
        def forbid_search(proc,ids,op,**params):
            self.assertNotEqual(op,'ai','a time-budgeted AI was invoked during replay')
            return original(proc,ids,op,**params)
        with patch.object(play,'call',forbid_search):
            self.table.process.stdin.close()
            self.table.process.wait(timeout=8)
            for t in (self.table,self.open()):
                result=t.update(dict(op='state'))
                self.assertEqual(t.fingerprint(result),t.fingerprint(state))
                self.assertEqual(result['history'],state['history'])
