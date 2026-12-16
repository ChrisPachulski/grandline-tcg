"""Replay real, privately held solo decisions in a second rules process."""
import json
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import gui
else:
    import gui


class Restart(unittest.TestCase):
    def setUp(self):
        self.save=Path(self.enterContext(tempfile.TemporaryDirectory()))/'solo.json'

    def open(self):
        log=self.enterContext(tempfile.TemporaryFile())
        proc=self.enterContext(gui.play.open_server(log))
        return gui.Table(proc,self.save)

    def change(self,table,state,op='move',**args):
        """One player command, then the computer's decisions one advance at a time."""
        state=table.update(dict(op=op,token=state['token'],decision=state['ask']['decision'],**args))
        while state['ask']['kind']=='waiting' and not state['view']['result']:
            state=table.update(dict(op='advance',token=state['token'],decision=state['ask']['decision']))
        return state

    def test_new_process_restores_decisions_and_preserves_receipt(self):
        table=self.open()
        state=table.update(dict(op='state'))
        state=self.change(table,state,'new',mode='guided')
        for _ in range(23):
            state=self.change(table,state,choice=state['ask']['choices'][0]['n'])
        before=self.save.read_bytes()
        with self.assertRaises(ValueError):
            self.change(table,state,choice=-1)
        self.assertEqual(before,self.save.read_bytes())
        table.process.stdin.close()
        table.process.wait(timeout=5)
        new=self.open()
        result=new.update(dict(op='state'))
        self.assertEqual(result['token'],state['token'])
        self.assertEqual(table.fingerprint(state),new.fingerprint(result))
        self.assertEqual(result['history'],state['history'])
        self.assertEqual(result['events'],[])
        while not result['view']['result']:
            result=self.change(new,result,choice=result['ask']['choices'][0]['n'])
        final=self.open().update(dict(op='state'))
        self.assertEqual(final['token'],state['token'])
        self.assertEqual(final['view']['result']['winner'],1)

    def test_damaged_replay_preserved(self):
        table=self.open()
        self.change(table,table.update(dict(op='state')),'new',seed=8)
        row=json.loads(self.save.read_text())
        row['fingerprint']='bad'
        self.save.write_text(json.dumps(row))
        recovered=self.open().update(dict(op='state'))
        self.assertEqual(recovered['saveWarning'],'incompatible')
        self.assertEqual(json.loads(next(self.save.parent.glob('*.unreadable')).read_text()),row)

    def test_worker_recovery_with_two_live_tables(self):
        def launch():
            log=self.enterContext(tempfile.TemporaryFile())
            return self.enterContext(gui.play.open_server(log))
        table=gui.Table(launch(),self.save,restart=launch)
        state=table.update(dict(op='state'))
        state=self.change(table,state,'new',mode='guided')
        for _ in range(8):
            state=self.change(table,state,choice=state['ask']['choices'][0]['n'])
        room=table.rooms.update
        host=room(dict(op='create',deck='ST-02',first='host'))
        guest=room(dict(op='join',deck='ST-01',code=host['code']))
        def request(p,op,**params):
            return room(dict(op=op,key=p['key'],code=host['code'],**params))['state']
        opening=request(host,'start')
        request(host,'move',token=opening['token'],decision=0,choice=0)
        other=request(guest,'poll')
        table.process.stdin.close()
        table.process.wait(timeout=5)
        self.assertEqual(other,request(guest,'poll'))
        self.assertEqual(table.restarts,1)
        self.assertEqual(table.fingerprint(state),table.fingerprint(table.update(dict(op='state'))))
        self.assertEqual(request(guest,'move',token=other['token'],decision=1,choice=0)['ask']['decision'],2)
