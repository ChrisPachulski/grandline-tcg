"""Isolated local friend cards, explicit consent and private admission."""
import secrets
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

if __package__:
    from . import gui, friends, rooms
else:
    import gui, friends, rooms


class FriendTests(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(tempfile.TemporaryDirectory()))/'friends.json'
        log=self.enterContext(tempfile.TemporaryFile())
        self.table=gui.Table(self.enterContext(gui.play.open_server(log)),friend_file=self.path)
        self.ids=[secrets.token_hex(32) for _ in range(3)]
        self.tags=[friends.tag(x) for x in self.ids]

    def action(self: 'FriendTests', who: int, action: str = 'list', peer: int | None = None,
               deck: str | dict[str, Any] = 'ST-01') -> dict[str, Any]:
        return self.table.rooms.update(dict(op='friends',action=action,device=self.ids[who],name='Test '+str(who),
                  friend=self.tags[peer] if peer is not None else '',deck=deck))

    def test_consent_restart_and_lost_admission_reply(self):
        with self.assertRaises(ValueError):
            self.action(0,'request',0)
        self.action(0,'request',1)
        self.assertEqual(self.action(2)['contacts'],[])
        for who,op,peer in [(0,'accept',1),(0,'challenge',1),(2,'accept',0)]:
            with self.assertRaises(ValueError):
                self.action(who,op,peer)
        self.action(1,'accept',0)
        self.table.rooms=rooms.Rooms(self.table,self.path)
        self.assertFalse(self.action(0)['contacts'][0]['online'])
        self.assertTrue(self.action(1)['contacts'][0]['online'])
        self.action(0,'challenge',1)
        with self.assertRaises(ValueError):
            self.action(1,'play',0,deck=dict(leader='ST01-001',cards=[]))
        self.assertFalse(self.table.rooms.rooms)
        self.action(1,'play',0,deck='ST-02')
        a,b=[self.action(i)['seat'] for i in range(2)]
        self.assertEqual(a['code'],b['code'])
        self.assertNotEqual(a['key'],b['key'])
        self.assertIsNone(self.action(2)['seat'])
        self.assertEqual(self.table.rooms.active_count(),1)
        for owner in (a,b):
            state=self.table.rooms.update(dict(op='poll',**owner))['state']
            self.assertIsNone(state['view']['opponent']['hand'])
        raw=self.path.read_text()
        self.assertFalse(any(s in raw for s in (*self.ids,a['key'],b['key'],'ST-01')))
        self.action(1,'remove',0)
        self.assertEqual(self.action(0)['contacts'],[])

    def test_expiry_and_unreadable_storage(self):
        self.action(0,'request',1)
        self.action(1,'accept',0)
        self.action(0,'challenge',1)
        with patch.object(friends.time,'monotonic',return_value=10**12):
            with self.assertRaises(ValueError):
                self.action(1,'play',0)
        self.path.write_text('unreadable')
        self.table.rooms=rooms.Rooms(self.table,self.path)
        with self.assertRaises(ValueError):
            self.action(1,'list')
        self.assertEqual(self.path.read_text(),'unreadable')

    def test_private_final_result_retained_and_rematch_heartbeat(self):
        # Exercise the boundary between an engine completion and rematch acceptance.
        request=self.table.rooms.update
        a=request(dict(op='create',deck='ST-01'))
        b=request(dict(op='join',deck='ST-02',code=a['code']))
        def seat(p,op):
            return request(dict(op=op,key=p['key'],code=p['code']))
        opening=seat(a,'start')
        room=self.table.rooms.rooms[a['code']]
        room['conceded']=1
        self.assertTrue(seat(b,'poll')['finished'])
        seat(a,'rematch')
        room['players'][0]['seen']-=30
        self.assertTrue(seat(b,'rematch')['finished'])
        resumed=seat(a,'poll')
        self.assertFalse(resumed['finished'])
        self.assertNotEqual(resumed['state']['token'],opening['state']['token'])
        room['conceded']=1
        seat(a,'poll')
        seat(a,'leave')
        self.assertEqual(seat(b,'poll')['state']['view']['result']['winner'],2)
        with self.assertRaises(ValueError):
            seat(b,'rematch')
        seat(b,'leave')
        self.assertFalse(self.table.rooms.rooms)
