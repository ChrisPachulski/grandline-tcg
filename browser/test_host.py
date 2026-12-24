"""Private host acceptance tests using disposable profiles and real subprocesses."""
from contextlib import closing
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

SCRIPT=Path(__file__).with_name('host.py').resolve()


def free_port() -> int:
    """A port nothing listens on now."""
    with socket.create_server(('127.0.0.1',0)) as taken:
        return taken.getsockname()[1]


class Host(unittest.TestCase):
    def setUp(self):
        self.dir=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state=self.dir/'private'
        self.env=dict(os.environ,HOME=str(self.dir))
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.start()
        self.addCleanup(self.halt)

    def cmd(self,*args,ok=True):
        proc=subprocess.run([sys.executable,'-B',SCRIPT,*args,'--state',self.state],env=self.env,
                            capture_output=True,text=True,timeout=20)
        if not ok:
            self.assertNotEqual(proc.returncode,0)
            return
        self.assertEqual(proc.returncode,0,proc.stderr)
        return json.loads(proc.stdout)

    def start(self):
        self.service=subprocess.Popen([sys.executable,'-Bu',SCRIPT,'run','--state',self.state,'--port','0'],
            env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        line=self.service.stdout.readline()
        if not line:
            self.fail(self.service.stderr.read())
        self.url=line.split()[-1].rstrip('/')

    def halt(self):
        if self.service.poll() is None:
            self.service.kill()
        self.service.wait(timeout=10)
        self.service.stdout.close()
        self.service.stderr.close()

    def call(self,path,body=None):
        req=urllib.request.Request(self.url+path,data=json.dumps(body).encode() if body else None,
            headers={'Origin':self.url,'Content-Type':'application/json'})
        with self.opener.open(req,timeout=8) as response:
            return json.load(response)

    def reject(self,path,**body):
        with self.assertRaises(urllib.error.HTTPError) as failure:
            self.call(path,body)
        self.assertEqual(failure.exception.code,400)
        failure.exception.close()

    def profile(self,key,op='read',**opts):
        return self.call('/profile',dict(device=key,op=op,**opts))

    def register(self,name):
        device=secrets.token_hex(32)
        self.profile(device,'enable',captain=dict(name=name,face='ST01-001'))
        return device

    def test_restart_backup_and_settlement(self: 'Host') -> None:
        keys=[self.register('Reef'),self.register('Sun')]
        def find(i):
            return self.call('/room',dict(op='find',mode='extra_ranked',deck=['ST-01','ST-02'][i],
                                          profileDevice=keys[i]))
        waiting=find(0)
        self.assertEqual(find(0)['key'],waiting['key'])
        seats=[waiting,find(1)]
        def request(i,op='poll',**params):
            return self.call('/room',dict(op=op,code=seats[i]['code'],key=seats[i]['key'],
                                         profileDevice=keys[i],**params))['state']
        def states():
            return [request(i) for i in range(2)]
        self.reject('/room',op='poll',code=waiting['code'],key=waiting['key'],profileDevice=keys[1])
        backup=self.dir/'backup.sqlite3'
        for step in range(600):
            both=states()
            self.assertEqual(both[0]['view']['result'],both[1]['view']['result'])
            if both[0]['view']['result']:
                break
            if step==12:
                self.cmd('backup','--file',backup)
                self.cmd('backup','--file',backup,ok=False)
                before=both
                self.halt()
                self.start()
                self.assertEqual(self.call('/health')['host']['restored'],1)
                both=states()
                for left,right in zip(before,both):
                    for k in ('view','ask','history','token','cards'):
                        self.assertEqual(left[k],right[k],k)
                self.cmd('drain')
                self.reject('/room',op='create',deck='ST-02')
            i=0 if both[0]['ask']['yours'] else 1
            s=both[i]
            self.assertIsNone(s['view']['opponent']['hand'])
            args=dict(token=s['token'],decision=s['ask']['decision'],choice=s['ask']['choices'][0]['n'])
            request(i,'move',**args)
            if step==13:
                self.reject('/room',op='move',profileDevice=keys[i],code=seats[i]['code'],key=seats[i]['key'],**args)
        else:
            self.fail('Did not finish')
        print('Ranked game completed after hard restart:',step,'decisions')
        self.halt()
        self.start()
        states()
        self.assertTrue(self.cmd('status')['draining'])
        self.assertEqual(self.cmd('status')['settlements'],1)
        for i in range(2):
            p=self.profile(keys[i])['profile']
            self.assertEqual(len(p['results']),1)
            win=both[0]['view']['result']['winner']==i+1
            self.assertEqual(p['results'][0]['first'],both[0]['view']['first_seat']==i+1)
            # A completed match pays Berries, not a pack.
            self.assertEqual((p['captain']['packs'],p['captain']['berries']),(1,150 if win else 100))
            self.assertEqual(p['captain']['xp'],150 if win else 100)
            self.assertEqual(p['rank'],int(win))
        self.cmd('resume')
        self.halt()
        self.state=self.dir/'restored'
        self.cmd('restore','--file',backup)
        self.cmd('restore','--file',backup,ok=False)
        self.start()
        self.assertEqual(states()[0]['view'],before[0]['view'])

    def test_link_merge_replay_and_revocation(self: 'Host') -> None:
        a=self.register('Reef')
        b=secrets.token_hex(32)
        code=self.profile(a,'pair')['code']
        linked=self.profile(b,'link',code=code)
        self.assertEqual(linked['devices'],2)
        self.reject('/profile',op='link',device=secrets.token_hex(32),code=code)
        deck=dict(id=secrets.token_hex(16),deck=dict(leader='ST01-001',cards=[['ST01-002',2]]))
        def save(key,name,version=0):
            return self.profile(key,'deck',entry=dict(deck,name=name),version=version,nonce=secrets.token_hex(16))
        initial=save(a,'Test')['profile']['revision']
        save(b,'From phone',initial)
        saved=save(a,'From Mac',initial)
        self.assertTrue(saved['conflict'])
        self.assertEqual(len(saved['profile']['decks']),2)
        nonce=secrets.token_hex(16)
        pull=self.profile(a,'buy',item='pack:OP-01',free=True,nonce=nonce)
        self.halt()
        self.start()
        self.assertEqual(self.profile(b,'buy',item='pack:OP-01',free=True,nonce=nonce)['opened'],pull['opened'])
        self.reject('/profile',op='buy',device=a,item='pack:OP-01',free=True,nonce=secrets.token_hex(16))
        self.assertEqual(sum(self.profile(a)['profile']['captain']['owned'].values()),12)
        self.profile(a,'revoke')
        self.reject('/profile',op='read',device=b)
        self.profile(a,'delete',confirm=linked['owner'])
        self.reject('/profile',op='read',device=a)

    def test_deck_removal_refuses_stale_unknown_and_reused_changes(self: 'Host') -> None:
        a=self.register('Reef')
        phone=secrets.token_hex(32)
        self.profile(phone,'link',code=self.profile(a,'pair')['code'])
        starter=self.call('/catalog')['formats']['decks'][0]
        spec=dict(leader=starter['leader'],cards=starter['cards'])
        key=secrets.token_hex(16)
        def save(device: str, name: str, version: int) -> int:
            reply=self.profile(device,'deck',entry=dict(id=key,name=name,deck=spec),version=version,nonce=secrets.token_hex(16))
            return reply['profile']['decks'][key]['version']
        def remove(device: str, version: int, nonce: str | None = None, deck: str = key) -> dict:
            return self.profile(device,'remove-deck',id=deck,version=version,nonce=nonce or secrets.token_hex(16))
        seen=save(a,'Reef deck',0)
        def play(op: str = 'state', **data: object) -> dict:
            return self.call('/table',dict(profileDevice=a,op=op,**data))
        s=play()
        s=play('new',token=s['token'],decision=s['ask']['decision'],deck=spec,first='you',seed=5,level='fast')
        run=play('draft',draft=dict(edition='OP-01',seed=14,picks=[]))['run']
        latest=save(phone,'Edited on the phone',seen)
        self.reject('/profile',op='remove-deck',device=a,id=key,version=seen,nonce=secrets.token_hex(16))
        self.reject('/profile',op='remove-deck',device=a,id=key,version=True,nonce=secrets.token_hex(16))
        self.reject('/profile',op='remove-deck',device=a,id=secrets.token_hex(16),version=latest,nonce=secrets.token_hex(16))
        self.reject('/profile',op='remove-deck',device=a,id=key,version=latest)
        self.assertEqual(self.profile(a)['profile']['decks'][key]['name'],'Edited on the phone')
        nonce=secrets.token_hex(16)
        removed=remove(a,latest,nonce)
        self.assertEqual(removed['removed'],key)
        self.assertNotIn(key,removed['profile']['decks'])
        revision=removed['profile']['revision']
        # A retried delivery returns the first outcome and changes nothing; the same nonce for another change is refused.
        self.halt()
        self.start()
        again=remove(phone,latest,nonce)
        self.assertEqual(again['removed'],key)
        self.assertEqual(again['profile']['revision'],revision)
        self.reject('/profile',op='remove-deck',device=a,id=key,version=latest+1,nonce=nonce)
        self.reject('/profile',op='remove-deck',device=a,id=key,version=latest,nonce=secrets.token_hex(16))
        after=play()
        self.assertEqual((after['view'],after['ask'],after['settings']['deck']),(s['view'],s['ask'],spec))
        self.assertEqual(self.profile(a)['profile']['drafts']['OP-01'],run)

    def test_damage_is_not_bootstrapped_as_a_new_game(self):
        self.call('/room',dict(op='create',deck='ST-01'))
        self.halt()
        with closing(sqlite3.connect(self.state/'grandline.sqlite3')) as db, db:
            db.execute("UPDATE snapshot SET body='{}'")
        self.cmd('run','--port','0',ok=False)
        self.cmd('status',ok=False)

    def test_open_games_of_another_build_are_refused_in_one_sentence(self: 'Host') -> None:
        """The strict host says what to do, ends with its own code and writes nothing; the supervisor does not try again."""
        host=self.call('/room',dict(op='create',deck='ST-01',first='host'))
        self.call('/room',dict(op='join',code=host['code'],deck='ST-02'))
        self.call('/room',dict(op='start',key=host['key'],code=host['code']))
        self.halt()
        db=self.state/'grandline.sqlite3'
        with closing(sqlite3.connect(db)) as store, store:
            body=json.loads(store.execute('SELECT body FROM snapshot').fetchone()[0])
            body.update(roster='ab'*32,version='cd'*32)
            text=json.dumps(body,separators=(',',':'),sort_keys=True)
            store.execute('UPDATE snapshot SET body=?, proof=?',(text,hashlib.sha256(text.encode()).hexdigest()))
        saved=db.read_bytes()
        for action in ('run','supervise'):
            port='0' if action=='run' else str(free_port())
            ended=subprocess.run([sys.executable,'-B',SCRIPT,action,'--state',self.state,'--port',port],env=self.env,
                                 capture_output=True,text=True,timeout=30)
            self.assertEqual((ended.returncode,ended.stdout,ended.stderr),(78,'',
                'Roster, season or engine has changed. Restart with the previous build and drain first.\n'))
            self.assertEqual(db.read_bytes(),saved)

    def test_single_writer_and_failed_commit_preserve_checkpoint(self):
        self.cmd('run','--port','0',ok=False)
        host=self.call('/room',dict(op='create',deck='ST-01',first='host'))
        self.call('/room',dict(op='join',code=host['code'],deck='ST-02'))
        def request(op,**args):
            return self.call('/room',dict(op=op,key=host['key'],code=host['code'],**args))['state']
        initial=request('start')
        # A test-only trigger simulates a failed synchronous write after the engine accepted the move.
        with closing(sqlite3.connect(self.state/'grandline.sqlite3')) as db, db:
            db.execute("CREATE TRIGGER no_write BEFORE INSERT ON snapshot BEGIN SELECT RAISE(ABORT,'full'); END")
        with self.assertRaises(urllib.error.HTTPError) as error:
            request('move',token=initial['token'],choice=0,decision=0)
        self.assertEqual(error.exception.code,503)
        error.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.call('/ready')
        self.assertEqual(error.exception.code,503)
        error.exception.close()
        self.halt()
        with closing(sqlite3.connect(self.state/'grandline.sqlite3')) as db, db:
            db.execute('DROP TRIGGER no_write')
        self.start()
        self.assertEqual(request('poll')['view'],initial['view'])

    def test_mcp_summary_and_repeated_grants(self: 'Host') -> None:
        a,b=self.register('Ace'),self.register('Rival')
        def find(device,deck):
            return self.call('/room',dict(op='find',profileDevice=device,deck=deck,mode='extra_ranked'))
        seat=find(a,'ST-01')
        find(b,'ST-02')
        self.call('/room',dict(op='leave',profileDevice=a,code=seat['code'],key=seat['key']))
        change=dict(nonce=secrets.token_hex(16),claim='First voyage')
        # The conceding captain's match paid 100 Berries; the bounty pays 100 more, once, however often it is delivered.
        for _ in range(2):
            self.assertEqual(self.profile(a,'claim',**change)['profile']['captain']['berries'],200)
        self.reject('/profile',op='claim',device=a,nonce=secrets.token_hex(16),claim='First voyage')
        self.reject('/profile',op='buy',device=a,nonce=change['nonce'],item='pack:OP-01')
        port=self.url.rsplit(':',1)[-1]
        message=json.dumps(dict(jsonrpc='2.0',id=1,method='tools/call',
                                params=dict(name='server_status',arguments={})))+'\n'
        reply=subprocess.check_output([sys.executable,'-B',SCRIPT.with_name('operations.py'),'mcp','--port',port],
                                      input=message,env=self.env,text=True,timeout=10)
        for private in ('Ace',seat['code'],seat['key'],a,b):
            self.assertNotIn(private,reply)
        status=json.loads(json.loads(reply)['result']['content'][0]['text'])
        self.assertEqual(status['host']['settled'],1)
        self.assertEqual(status['host']['active'],0)

    def test_recovery_invalidates_every_previous_device_and_pending_pair(self):
        first=self.register('Navigator')
        old=self.profile(first,'recovery-key')['code']
        current=self.profile(first,'recovery-key')['code']
        second=secrets.token_hex(32)
        self.profile(second,'link',code=self.profile(first,'pair')['code'])
        pending=self.profile(first,'pair')['code']
        self.halt()
        self.start()
        replacement=secrets.token_hex(32)
        self.reject('/profile',op='recover',device=replacement,code=old)
        recovered=self.profile(replacement,'recover',code=current)
        self.assertEqual(recovered['devices'],1)
        self.assertEqual(recovered['profile']['captain']['name'],'Navigator')
        for device in (first,second):
            self.reject('/profile',op='read',device=device)
            self.reject('/profile',op='recover',device=device,code=current)
            self.reject('/profile',op='link',device=device,code=pending)
        self.assertTrue(self.call('/ready')['ready'])

    def test_friends_persist_across_reboot_and_paired_device(self):
        a,b=self.register('Red'),self.register('Blue')
        def social(device,action='list',other=''):
            return self.call('/room',dict(op='friends',profileDevice=device,action=action,
                                friend=other,deck='ST-01'))
        alice,bob=social(a)['tag'],social(b)['tag']
        social(a,'request',bob)
        social(b,'accept',alice)
        tablet=secrets.token_hex(32)
        self.profile(tablet,'link',code=self.profile(a,'pair')['code'])
        self.halt()
        self.start()
        self.assertEqual(social(tablet)['contacts'][0]['status'],'friend')
        self.assertEqual(social(tablet)['tag'],alice)
        social(b)
        social(tablet,'challenge',bob)
        social(b,'play',alice)
        self.assertEqual(social(a)['seat'],social(tablet)['seat'])
        before=social(a)['seat']
        self.halt()
        self.start()
        self.assertEqual(social(tablet)['seat'],before)
        self.assertNotEqual(social(b)['seat']['key'],before['key'])

    def test_linked_solo_keeps_each_computer_step(self):
        device=self.register('Tide')
        def play(op='state',**data):
            return self.call('/table',dict(profileDevice=device,op=op,**data))
        s=play()
        s=play('new',token=s['token'],decision=s['ask']['decision'],first='ai',seed=21,level='fast')
        for _ in range(400):
            if s['ask']['kind']!='waiting':
                end=next((c for c in s['ask']['choices'] if c['do']=='end_turn'),s['ask']['choices'][0])
                s=play('move',token=s['token'],decision=s['ask']['decision'],choice=end['n'])
                continue
            s=play('advance',token=s['token'],decision=s['ask']['decision'])
            if s['ask']['kind']=='waiting' and s['view']['active_seat']==2 and s['view']['turn']>=3:
                break
        self.assertEqual((s['ask']['kind'],s['view']['active_seat']),('waiting',2))
        self.reject('/table',op='advance',profileDevice=device,token=s['token'],decision=s['ask']['decision']-1)
        self.halt()
        self.start()
        recovered=play()
        self.assertEqual((recovered['view'],recovered['ask']),(s['view'],s['ask']))
        while recovered['ask']['kind']=='waiting':
            before=recovered['view']['decision']
            recovered=play('advance',token=recovered['token'],decision=recovered['ask']['decision'])
            self.assertEqual(recovered['view']['decision'],before+1)
        self.assertEqual(recovered['view']['active_seat'],1)
        self.reject('/table',op='advance',profileDevice=device,token=recovered['token'],decision=recovered['ask']['decision'])

    def test_shared_solo_and_draft_are_isolated_by_captain(self):
        a=self.register('Dawn')
        b=self.register('Ocean')
        tablet=secrets.token_hex(32)
        self.profile(tablet,'link',code=self.profile(a,'pair')['code'])
        def play(device,op='state',**data):
            return self.call('/table',dict(profileDevice=device,op=op,**data))
        initial=play(a)
        other=play(b)
        self.assertNotEqual(initial['token'],other['token'])
        def change(device,s,op,**params):
            s=play(device,op,token=s['token'],decision=s['ask']['decision'],**params)
            while s['ask']['kind']=='waiting' and not s['view']['result']:
                s=play(device,'advance',token=s['token'],decision=s['ask']['decision'])
            return s
        s=change(a,initial,'new',mode='guided')
        for _ in range(20):
            s=change(a,s,'move',choice=s['ask']['choices'][0]['n'])
        self.reject('/table',op='move',profileDevice=b,token=s['token'],decision=s['ask']['decision'],choice=0)
        self.halt()
        self.start()
        recovered=play(tablet)
        self.assertEqual(recovered['view'],s['view'])
        self.assertEqual(recovered['ask'],s['ask'])
        self.assertEqual(play(b)['view'],other['view'])
        self.assertEqual(self.call('/health')['host']['solos'],2)
        s=recovered
        while not s['view']['result']:
            s=change(tablet,s,'move',choice=s['ask']['choices'][0]['n'])
        self.assertEqual(self.profile(a)['profile']['captain']['xp'],0)
        run=play(a,'draft',draft=dict(edition='OP-01',seed=14,picks=[]))['run']
        stale=dict(run)
        for _ in range(72):
            run=play(a,'draft',draft=dict(run,picks=run['picks']+[0]))['run']
        self.reject('/table',op='draft',profileDevice=tablet,draft=stale)
        self.assertEqual(self.profile(tablet)['profile']['drafts']['OP-01'],run)
        self.assertNotIn('OP-01',self.profile(b)['profile'].get('drafts',{}))
        self.assertTrue(play(b,'discard',token=other['token'])['discarded'])
        self.assertIsNone(self.profile(b)['solo'])
