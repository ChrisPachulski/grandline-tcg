"""Verify format rules, lesson playback, draft ownership and operations."""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from collections import Counter
from typing import Any

if __package__:
    from . import gui, formats, play, operations
else:
    import gui, formats, play, operations


def settle(table,state):
    """Advance the computer one decision at a time until the player decides."""
    while state['ask']['kind']=='waiting' and not state['view']['result']:
        state=table.update(dict(op='advance',token=state['token'],decision=state['ask']['decision']))
    return state


class Formats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        log=cls.enterClassContext(tempfile.TemporaryFile())
        proc=cls.enterClassContext(play.open_server(log))
        cls.table=gui.Table(proc)
        cls.table.update({'op':'state'})

    def start(self,**params):
        s=self.table.update({'op':'state'})
        return self.table.update(dict(op='new',token=s['token'],decision=s['ask']['decision'],**params))

    def test_rotation_bans_and_reprints(self):
        self.assertTrue(formats.verdict(self.table,'ST-01','extra')['legal'])
        self.assertFalse(formats.verdict(self.table,'ST-01','standard')['legal'])
        self.assertNotIn('ST01-011',formats.ROTATED)
        self.assertIn('OP03-040',formats.BANNED)
        self.assertFalse(self.table.library['OP02-024']['banned'])
        for mode in ('standard','standard_ranked'):
            with self.assertRaises(ValueError):self.start(mode=mode)
        preset={d['id']:d for d in formats.RULES['decks']}
        self.start(mode='standard',deck=preset['ST-21'],opponent=preset['ST-22'])
        pair=formats.verdict(self.table,{'leader':'OP11-040','cards':[['OP11-067',2]]})
        self.assertIn('pair',[p['code'] for p in pair['problems']])
        for number in ('OP13-001','OP01-002'):
            pair=formats.verdict(self.table,{'leader':'EB05-001','cards':[[number,1]]})
            self.assertIn('pair',[p['code'] for p in pair['problems']])

    def test_lesson(self):
        s=self.start(mode='guided')
        for i in range(58):
            self.assertEqual(s['ask']['lesson'],i+1)
            self.assertEqual(len(s['ask']['choices']),1)
            s=settle(self.table,self.table.update(dict(op='move',token=s['token'],decision=s['ask']['decision'],
                                                       choice=s['ask']['choices'][0]['n'])))
        self.assertEqual(s['view']['result']['winner'],1)

    def test_pod_and_draft_limits(self):
        for edition in formats.EVENTS:
            data: dict[str, Any]=dict(edition=edition,seed=111,picks=[])
            for i in range(72):
                state=formats.draft(self.table,data)
                self.assertEqual(len(state['pack']),12-i%12)
                self.assertEqual(len(state['pool']),i)
                data['picks'].append(0)
            state=formats.draft(self.table,data)
            available=lambda lead,state=state:[n for n in state['pool'] if set(self.table.library[n]['colors'])&set(self.table.library[lead]['colors'])]
            leader=max(state['leaders'],key=lambda n:len(available(n)))
            data.update(leader=leader,chosen=available(leader)[:30],opponent=0)
            start=self.start(mode='draft',draft=data)
            self.assertEqual(start['view']['you']['deck_count'],25)
            with self.assertRaises(ValueError):self.start(mode='draft',draft=dict(data,chosen=data['chosen'][:1]*30))
            self.assertEqual(sum(Counter(state['pool']).values()),72)

    def test_failed_source_check_is_not_current(self):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/'report.json'
            self.assertEqual(operations.source_report('a',file)['status'],'unknown')
            file.write_text(json.dumps(dict(ok=False,summary='nothing to bring in')))
            self.assertEqual(operations.source_report('a',file)['status'],'failed')
            file.write_text(json.dumps(dict(ok=True,checked=datetime.now(timezone.utc).isoformat(),corpus_sha256='b')))
            self.assertEqual(operations.source_report('a',file)['status'],'stale')
            self.assertEqual(operations.compare(operations.ROSTER)['verdict'],'same records')

    def test_mcp_stdio(self):
        requests=[dict(jsonrpc='2.0',id=i,method=method,params={'name':'roster_status','arguments':{}})
                  for i,method in enumerate(['initialize','tools/list','tools/call','bad'])]
        output=subprocess.check_output([sys.executable,'-B',operations.__file__,'mcp'],
            input=''.join(json.dumps(d)+'\n' for d in requests),text=True)
        init,listing,result,error=map(json.loads,output.splitlines())
        self.assertEqual(init['result']['serverInfo']['name'],'grandline-maintenance')
        self.assertEqual(len(listing['result']['tools']),3)
        self.assertEqual(json.loads(result['result']['content'][0]['text'])['cards'],len(self.table.library))
        self.assertEqual(error['error']['code'],-32601)

    def test_result_count_changes_are_checked(self):
        for suffix in ('Results','results','Result'):
            page=f'<div class="countCol"> 1 {suffix} </div><dl class="modalCol" id="ST37-001"></dl>'
            self.assertEqual(operations.printing_ids(page),['ST37-001'])
            with self.assertRaises(ValueError):
                operations.printing_ids(page.replace(' 1 ',' 2 '))
        with self.assertRaises(ValueError): operations.printing_ids('<div>not a card list</div>')
