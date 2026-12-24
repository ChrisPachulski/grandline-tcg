"""Store, Berries, set packs and collecting, against real private hosts with disposable homes. Never a player's own."""

###############
# Imports and constants
###############

import concurrent.futures
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

if __package__:
    from . import host_store
else:
    import host_store

BROWSER=Path(__file__).resolve().parent
ROOT=BROWSER.parent
STORE=json.loads((BROWSER/'web'/'store.json').read_text())
OLD_MAIN='d99e6b4'     # main just before the store: the build whose saved captains must come through unchanged
FIRST_STORE='c6815fa'  # the first store build, which kept Berries as a counter in the captain record


###############
# Hosts and requests
###############

def start_host(home: Path, code: Path = ROOT) -> tuple[subprocess.Popen, str]:
    """A private host on a free port, its state and rosters under home."""
    proc=subprocess.Popen([sys.executable,'-Bu',str(code/'browser'/'host.py'),'run','--state',str(home/'state'),'--port','0'],
                          env=dict(os.environ,HOME=str(home)),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    line=proc.stdout.readline() if proc.stdout else ''
    if not line:
        raise RuntimeError(proc.stderr.read() if proc.stderr else 'host did not start')
    return proc,line.split()[-1].rstrip('/')


def stop_host(proc: subprocess.Popen) -> None:
    """Stop a host the way the app does, so it writes its last checkpoint."""
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        # Never leave a host behind: kill it, then fail, since one SIGTERM must always stop it.
        proc.kill()
        proc.wait()
        raise AssertionError(f'host {proc.pid} ignored its stop: still running 15 s after SIGTERM, killed') from None
    finally:
        for stream in (proc.stdout,proc.stderr):
            if stream:
                stream.close()


def call(url: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """One request as the page makes it."""
    request=urllib.request.Request(url+path,data=json.dumps(body).encode() if body is not None else None,
                                   headers={'Origin':url,'Content-Type':'application/json'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request,timeout=30) as response:
        return json.load(response)


def refused(url: str, path: str, body: dict[str, Any]) -> str:
    """The message of a request the host must refuse."""
    try:
        call(url,path,body)
    except urllib.error.HTTPError as error:
        message=json.loads(error.read())['error']
        error.close()
        if error.code!=400:
            raise
        return message
    raise AssertionError(f'accepted: {path} {body.get("op")}')


def profile(url: str, device: str, op: str, **fields: Any) -> dict[str, Any]:
    """A captain change, with its own change identifier unless one is given."""
    if op not in ('read','enable','pair','link'):
        fields.setdefault('nonce',secrets.token_hex(16))
    return call(url,'/profile',dict(device=device,op=op,**fields))


def friends(url: str, device: str, **fields: Any) -> dict[str, Any]:
    """A friend-list action from a linked device."""
    return call(url,'/room',dict(op='friends',profileDevice=device,**fields))


def starter_cards(catalog: dict[str, Any], *ids: str) -> dict[str, int]:
    """Every card of these starter decks, as a browser captain brings them."""
    owned: Counter = Counter()
    for deck in catalog['formats']['decks']:
        if deck['id'] in ids:
            owned[deck['leader']]=1
            owned.update(dict(deck['cards']))
    return dict(owned)


def new_captain(url: str, catalog: dict[str, Any], name: str, owned: dict[str, int] | None = None) -> str:
    """A linked captain with the two first starter decks and one old pack, as a browser captain arrives."""
    device=secrets.token_hex(32)
    cards=starter_cards(catalog,'ST-01','ST-02') if owned is None else owned
    profile(url,device,'enable',captain=dict(name=name,face='ST01-001',owned=cards,packs=1,xp=0))
    return device


def deck_of(catalog: dict[str, Any], deck_id: str) -> dict[str, Any]:
    """A deck list from the catalog's templates."""
    deck=next(d for d in catalog['formats']['decks'] if d['id']==deck_id)
    return dict(leader=deck['leader'],cards=deck['cards'])


###############
# A roster with an invented set
###############

def in_home(home: Path, script: str) -> str:
    """Run Python with this home, so no module reads the player's own rosters or captains."""
    done=subprocess.run([sys.executable,'-B','-c',script],cwd=BROWSER,env=dict(os.environ,HOME=str(home)),
                        capture_output=True,text=True,timeout=300)
    if done.returncode:
        raise RuntimeError(done.stderr)
    return done.stdout.strip()


def invented_card(base: dict[str, Any], number: str, rarity: str, name: str) -> dict[str, Any]:
    """A printed card with its text removed, renumbered into an invented set, so the engine plays it as it is."""
    return dict(base,number=number,rarity=rarity,set=name,name='Invented '+number,effect=None,trigger=None,
                printings=[],block='9',blocks=['9'])


def invented_roster(home: Path) -> Path:
    """A reviewed roster built in a temp folder: today's cards, plus booster set OP-99 and starter deck ST-99."""
    # Nothing here is committed as card data; the folder goes with the test.
    preview=home/'preview'
    names='import json, roster_store\nprint(json.dumps([[str(f) for f in roster_store.FILES],str(roster_store.CORPUS),str(roster_store.RULES)]))'
    files,corpus_file,rules_file=json.loads(in_home(home,names))
    for rel in files:
        (preview/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/rel,preview/rel)
    corpus=json.loads((preview/corpus_file).read_text())
    plain=[c for c in corpus if c['category']=='Character' and not c.get('effect') and not c.get('trigger') and c['colors']==['Red']]
    leader=next(c for c in corpus if c['category']=='Leader' and c['colors']==['Red'])
    rarities=[r for r,count in (('L',2),('C',10),('UC',4),('R',4),('SR',2),('SEC',1)) for _ in range(count)]
    made=[invented_card(leader if r=='L' else plain[i],f'OP99-{i+1:03d}',r,'OP-99') for i,r in enumerate(rarities)]
    boxed=[invented_card(leader,'ST99-001','L','ST-99')]+[invented_card(plain[i],f'ST99-{i+2:03d}','C','ST-99') for i in range(13)]
    (preview/corpus_file).write_text(json.dumps(corpus+made+boxed))
    playable=json.loads((preview/'engine'/'playable.json').read_text())
    playable['cards'].update({c['number']:dict(engine_ok=True,tier='vanilla') for c in made+boxed})
    (preview/'engine'/'playable.json').write_text(json.dumps(playable))
    rules=json.loads((preview/rules_file).read_text())
    rules['decks'].append(dict(id='ST-99',name='Invented crew',leader='ST99-001',
                               cards=[[c['number'],4] for c in boxed[1:13]]+[[boxed[13]['number'],2]]))
    (preview/rules_file).write_text(json.dumps(rules))
    return preview


def select_roster(home: Path, preview: Path | None) -> str:
    """Activate a preview as the store does after review, or roll back to the previous roster with None."""
    if preview is None:
        return in_home(home,'import roster_store\nprint(roster_store.select(roster_store.STORE))')
    return in_home(home,f'''
from pathlib import Path
import roster_store
preview = Path({str(preview)!r})
print(roster_store.select(roster_store.STORE, preview, roster_store.identity(preview)))
''')


def give_berries(home: Path, amount: int) -> None:
    """Berries for every captain of a host, as a test needs them; written beside the running host."""
    with sqlite3.connect(home/'state'/'grandline.sqlite3') as conn:
        for (owner,) in conn.execute('SELECT id FROM captains').fetchall():
            conn.execute('INSERT OR IGNORE INTO ledger(captain,source,amount,at) VALUES(?,?,?,0)',(owner,f'test-gift:{owner}:{amount}',amount))
    conn.close()


def set_release(home: Path, name: str, day: date) -> None:
    """Move a set's recorded first day, as time passing would. The host is stopped."""
    with sqlite3.connect(home/'state'/'grandline.sqlite3') as db:
        db.execute('UPDATE releases SET day=? WHERE name=?',(day.isoformat(),name))
    db.close()


###############
# The economy
###############

class Economy(unittest.TestCase):
    def setUp(self: 'Economy') -> None:
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proc,self.url=start_host(self.home)
        self.addCleanup(stop_host,self.proc)
        self.catalog=call(self.url,'/catalog')

    def test_packs_starters_sleeves_and_receipts(self: 'Economy') -> None:
        url,catalog=self.url,self.catalog
        shop=catalog['shop']
        self.assertEqual(len(STORE['open']),64)
        self.assertEqual(shop['packs'][:2],['OP-18','OP-17'])
        self.assertNotIn('ST-01',shop['packs'])
        self.assertIn('P-001',shop['promo'])
        device=new_captain(url,catalog,'Reef')
        start=profile(url,device,'read')['profile']['captain']
        self.assertEqual((start.get('berries',0),start['packs']),(0,1))
        self.assertIn('Not enough Berries',refused(url,'/profile',dict(device=device,op='buy',item='pack:OP-18',nonce=secrets.token_hex(16))))
        # The old pack opens one pack of any set, once. A retried delivery answers again and charges nothing.
        nonce=secrets.token_hex(16)
        opened=profile(url,device,'buy',item='pack:EB-01',free=True,nonce=nonce)
        pack=opened['opened']
        self.assertEqual(len(pack['picks']),12)
        self.assertEqual(len(set(pack['picks'])),12)
        self.assertTrue(all(catalog['cards'][n]['set']=='EB-01' for n in pack['picks']))
        rarities=[catalog['cards'][n]['rarity'] for n in pack['picks']]
        self.assertEqual(rarities[:9],['C']*9,'EB-01 has no Uncommon, so those slots take Commons')
        self.assertIn(rarities[9],('L','C'))
        self.assertEqual(rarities[10],'R')
        self.assertIn(rarities[11],('R','SR','SEC'))
        again=profile(url,device,'buy',item='pack:EB-01',free=True,nonce=nonce)
        self.assertEqual((again['opened'],again['profile']['captain']['packs']),(pack,0))
        self.assertEqual(again['profile']['captain']['last'],pack)
        self.assertIn('No free packs',refused(url,'/profile',dict(device=device,op='buy',item='pack:EB-01',free=True,nonce=secrets.token_hex(16))))
        # Finishing a set pays 10 Berries a card, once.
        paid=profile(url,device,'claim',claim='set:ST-01')
        cards=sum(c['set']=='ST-01' for c in catalog['cards'].values())
        self.assertEqual(paid['paid'],10*cards)
        self.assertIn('already claimed',refused(url,'/profile',dict(device=device,op='claim',claim='set:ST-01',nonce=secrets.token_hex(16))))
        self.assertIn('every card',refused(url,'/profile',dict(device=device,op='claim',claim='set:OP-01',nonce=secrets.token_hex(16))))
        berries=profile(url,device,'claim',claim='set:ST-02')['profile']['captain']['berries']
        self.assertEqual(berries,10*cards+10*sum(c['set']=='ST-02' for c in catalog['cards'].values()))
        # A starter deck the captain already holds cannot be bought; another can, once.
        self.assertIn('already own',refused(url,'/profile',dict(device=device,op='buy',item='starter:ST-01',nonce=secrets.token_hex(16))))
        bought=profile(url,device,'buy',item='starter:ST-03')
        self.assertEqual(bought['profile']['captain']['berries'],berries-STORE['starter']['price'])
        owned=bought['profile']['captain']['owned']
        self.assertTrue(all(owned.get(n,0)>=q for n,q in deck_of(catalog,'ST-03')['cards']))
        self.assertIn('already own',refused(url,'/profile',dict(device=device,op='buy',item='starter:ST-03',nonce=secrets.token_hex(16))))
        # Sleeves past the free three are bought before they can be worn; the balance never goes below 0.
        record=bought['profile']
        style=dict(name='Reef',face='ST01-001',sky=0,mat=0,sleeve=3)
        self.assertIn('style',refused(url,'/profile',dict(device=device,op='style',version=record['appearance'],captain=style,nonce=secrets.token_hex(16))))
        left=record['captain']['berries']
        if left<STORE['styles']['price']:
            self.assertIn('Not enough Berries',refused(url,'/profile',dict(device=device,op='buy',item='sleeve:3',nonce=secrets.token_hex(16))))
        left=profile(url,device,'claim',claim='set:ST-03')['profile']['captain']['berries']
        promo=profile(url,device,'buy',item='pack:promo')
        self.assertTrue(set(promo['opened']['picks'])<=set(catalog['shop']['promo']))
        self.assertEqual(promo['profile']['captain']['berries'],left-STORE['promo']['price']+sum(promo['opened']['berries']))
        self.assertIn('not sold',refused(url,'/profile',dict(device=device,op='buy',item='pack:ST-01',nonce=secrets.token_hex(16))))
        self.assertIn('store sells',refused(url,'/profile',dict(device=device,op='buy',item='sleeve:1',nonce=secrets.token_hex(16))))

    def test_several_packs_at_once(self: 'Economy') -> None:
        url,catalog=self.url,self.catalog
        db=self.home/'state'/'grandline.sqlite3'
        def rows(owner: str) -> list[tuple[str, int]]:
            """One captain's ledger, read beside the running host."""
            with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as conn:
                found=conn.execute('SELECT source,amount FROM ledger WHERE captain=? ORDER BY id',(owner,)).fetchall()
            conn.close()
            return found
        device=new_captain(url,catalog,'Reef')
        owner=profile(url,device,'read')['owner']
        with sqlite3.connect(db) as conn:
            conn.execute("INSERT INTO ledger(captain,source,amount,at) VALUES(?,'test-gift',2000,0)",(owner,))
        conn.close()
        before=profile(url,device,'read')['profile']['captain']
        # Only 1, 5 or 10 packs bought with Berries; nothing else is charged or changed.
        price=STORE['pack']['price']
        for body in (dict(item='pack:OP-01',count=c) for c in (0,2,11,-5,True,'5',5.0,None,[5])):
            self.assertIn('packs at a time',refused(url,'/profile',dict(device=device,op='buy',nonce=secrets.token_hex(16),**body)))
        for body in (dict(item='pack:OP-01',count=1,free=True),dict(item='starter:ST-03',count=1),dict(item='sleeve:3',count=1)):
            self.assertIn('come in a count',refused(url,'/profile',dict(device=device,op='buy',nonce=secrets.token_hex(16),**body)))
        after=profile(url,device,'read')['profile']['captain']
        self.assertEqual((after['berries'],after['owned'],after['packs']),(before['berries'],before['owned'],before['packs']))
        self.assertEqual(len(rows(owner)),1)
        # Ten packs in one change: one charge, one row of extra-copy Berries, every pack granted before the next is drawn.
        nonce=secrets.token_hex(16)
        bought=profile(url,device,'buy',item='pack:OP-01',count=10,nonce=nonce)
        last=bought['opened']
        self.assertEqual((last['kind'],last['set'],len(last['packs'])),('pack','OP-01',10))
        self.assertNotIn('picks',last)
        self.assertEqual(bought['profile']['captain']['last'],last)
        for pack in last['packs']:
            self.assertEqual(len(set(pack['picks'])),12)
            self.assertEqual(len(pack['fresh']),12)
        picks=[n for p in last['packs'] for n in p['picks']]
        ledger=rows(owner)
        self.assertEqual([a for s,a in ledger if s.startswith('buy:')],[-10*price])
        extra=sum(sum(p['berries']) for p in last['packs'])
        self.assertEqual([a for s,a in ledger if s.startswith('convert:')],[extra] if extra else [])
        mine=bought['profile']['captain']
        self.assertEqual(mine['berries'],before['berries']-10*price+extra)
        for n in set(picks):
            card=catalog['cards'][n]
            limit=1 if card['category']=='leader' else 50 if card.get('copy_limit') is None else card['copy_limit']
            self.assertEqual(mine['owned'].get(n,0),min(before['owned'].get(n,0)+picks.count(n),limit))
        # A card is new only the first time it shows in the purchase.
        fresh=[f for p in last['packs'] for f in p['fresh']]
        self.assertEqual([n for n,f in zip(picks,fresh) if f],list(dict.fromkeys(n for n in picks if not before['owned'].get(n))))
        # Missing-first sees earlier packs of the same purchase: no Rare or Super Rare twice while the set has one not yet owned.
        for rarity in ('R','SR'):
            drawn=[n for n in picks if catalog['cards'][n]['rarity']==rarity]
            self.assertEqual(len(drawn),len(set(drawn)),rarity+' drawn twice')
        # The same change identifier answers again and charges nothing.
        again=profile(url,device,'buy',item='pack:OP-01',count=10,nonce=nonce)
        self.assertEqual((again['opened'],again['profile']['captain']['berries']),(last,mine['berries']))
        self.assertEqual(rows(owner),ledger)
        self.assertIn('different request',refused(url,'/profile',dict(device=device,op='buy',item='pack:OP-01',count=5,nonce=nonce)))
        # One pack keeps the shape captains saved before several could be bought, with the posters it brought beside it.
        one=profile(url,device,'buy',item='pack:OP-01',count=1)['opened']
        self.assertEqual(sorted(one),['berries','earned','found','fresh','id','kind','name','picks','set'])
        self.assertEqual(sorted(profile(url,device,'buy',item='pack:OP-01')['opened']),sorted(one))
        # Short of the full price, nothing is bought.
        left=profile(url,device,'read')['profile']['captain']
        if left['berries']<10*price:
            self.assertIn('Not enough Berries',refused(url,'/profile',dict(device=device,op='buy',item='pack:OP-01',count=10,nonce=secrets.token_hex(16))))
            self.assertEqual(profile(url,device,'read')['profile']['captain']['owned'],left['owned'])

    def test_matches_and_bounties_pay_berries(self: 'Economy') -> None:
        url,catalog=self.url,self.catalog
        a,b=new_captain(url,catalog,'Reef'),new_captain(url,catalog,'Sun')
        seats=[call(url,'/room',dict(op='find',mode='extra_ranked',deck='ST-01',profileDevice=device)) for device in (a,b)]
        call(url,'/room',dict(op='leave',code=seats[1]['code'],key=seats[1]['key'],profileDevice=b))
        call(url,'/room',dict(op='poll',code=seats[0]['code'],key=seats[0]['key'],profileDevice=a))
        winner,loser=(profile(url,device,'read')['profile']['captain'] for device in (a,b))
        self.assertEqual((winner['berries'],loser['berries']),(150,100))
        self.assertEqual((winner['xp'],loser['xp']),(150,100),'XP is unchanged')
        self.assertEqual((winner['packs'],loser['packs']),(1,1),'a match no longer pays a pack')
        claimed=profile(url,a,'claim',claim='First voyage')
        self.assertEqual((claimed['paid'],claimed['profile']['captain']['berries']),(STORE['bounty']['once'],250))
        self.assertEqual(claimed['profile']['captain']['packs'],1)
        for name in ('ST-01','ST-02'):
            profile(url,a,'claim',claim='set:'+name)
        bought=profile(url,a,'buy',item='sleeve:3')
        sets=sum(c['set'] in ('ST-01','ST-02') for c in catalog['cards'].values())
        self.assertEqual(bought['profile']['captain']['berries'],250+10*sets-STORE['styles']['price'])
        dressed=profile(url,a,'style',version=bought['profile']['appearance'],captain=dict(name='Reef',face='ST01-001',sky=0,mat=0,sleeve=3))
        self.assertEqual(dressed['profile']['captain']['sleeve'],3)
        # Every environment is free, and one that does not exist is refused.
        skies=len(STORE['styles']['sky'])
        look=dict(name='Reef',face='ST01-001',sky=skies-1,mat=0,sleeve=3)
        under=profile(url,a,'style',version=dressed['profile']['appearance'],captain=look)
        self.assertEqual(under['profile']['captain']['sky'],skies-1)
        self.assertIn('Invalid captain style',refused(url,'/profile',dict(device=a,op='style',version=under['profile']['appearance'],
                                                                         captain=dict(look,sky=skies),nonce=secrets.token_hex(16))))

    def test_the_ledger_is_the_balance(self: 'Economy') -> None:
        url,catalog=self.url,self.catalog
        db=self.home/'state'/'grandline.sqlite3'
        def rows(owner: str) -> list[tuple[str, int]]:
            """One captain's ledger, read beside the running host."""
            with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as conn:
                found=conn.execute('SELECT source,amount FROM ledger WHERE captain=? ORDER BY id',(owner,)).fetchall()
            conn.close()
            return found
        a=new_captain(url,catalog,'Reef')
        owner=profile(url,a,'read')['owner']
        for name in ('ST-01','ST-02'):
            profile(url,a,'claim',claim='set:'+name)
        tablet=secrets.token_hex(32)
        profile(url,tablet,'link',code=profile(url,a,'pair')['code'])
        # Six packs at once from two devices, with Berries for three: three are bought and the balance never dips below 0.
        def attempt(device: str) -> bool:
            """One purchase; False when the host refused it."""
            try:
                profile(url,device,'buy',item='pack:OP-01')
                return True
            except urllib.error.HTTPError as error:
                self.assertIn('Not enough Berries',json.loads(error.read())['error'])
                error.close()
                return False
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            bought=list(pool.map(attempt,[a,tablet]*3))
        self.assertEqual(bought.count(True),3)
        ledger=rows(owner)
        balance=profile(url,a,'read')['profile']['captain']['berries']
        self.assertEqual(balance,sum(amount for _,amount in ledger))
        self.assertEqual(balance,340-300+sum(amount for source,amount in ledger if source.startswith('convert:')))
        self.assertEqual(len({source for source,_ in ledger}),len(ledger),'every row has its own source')
        self.assertEqual(sum(source.startswith('buy:') for source,_ in ledger),3)
        # A bounty already in the ledger is never paid again, whatever the change identifier.
        self.assertIn('already',refused(url,'/profile',dict(device=a,op='claim',claim='set:ST-01',nonce=secrets.token_hex(16))))
        # A captain with Berries stays when its device moves to another captain; an unused one goes.
        c=new_captain(url,catalog,'Gull')
        other=profile(url,c,'read')['owner']
        profile(url,c,'claim',claim='set:ST-01')
        profile(url,c,'link',code=profile(url,a,'pair')['code'])
        self.assertEqual(sum(amount for _,amount in rows(other)),170,'its Berries stay with it')
        empty=new_captain(url,catalog,'Tide')
        gone=profile(url,empty,'read')['owner']
        profile(url,empty,'link',code=profile(url,a,'pair')['code'])
        self.assertEqual(rows(gone),[])
        # Deleting a captain deletes its Berries: the same device starts again at 0.
        lone=new_captain(url,catalog,'Spray')
        mine=profile(url,lone,'read')['owner']
        profile(url,lone,'claim',claim='set:ST-01')
        profile(url,lone,'delete',confirm=mine)
        self.assertEqual(rows(mine),[])
        again=profile(url,lone,'enable',captain=dict(name='Spray',face='ST01-001',owned=starter_cards(catalog,'ST-01','ST-02')))
        self.assertEqual((again['owner'],again['profile']['captain']['berries']),(mine,0))

    def test_duplicates_never_pay_back_a_pack(self: 'Economy') -> None:
        # A captain at the copy limit of every card gets Berries for each card. On average that must stay under the price.
        sample=self.home/'catalog.json'
        sample.write_text(json.dumps(self.catalog))
        worst=json.loads(in_home(self.home,f'''
import json, types
import host_profiles
catalog = json.loads(open({str(sample)!r}).read())
library = catalog['cards']
host = types.SimpleNamespace(table=types.SimpleNamespace(library=library, shop=catalog['shop']))
me = types.SimpleNamespace(host=host)
paid = {{}}
for name in catalog['shop']['packs']:
    total = 0
    for _ in range(400):
        c = dict(owned={{n: 50 for n in library}}, berries=0)
        host_profiles.Profiles.grant(me, c, host_profiles.Profiles.booster(me, c['owned'], name))
        total += c['berries']
    paid[name] = total/400
print(json.dumps(paid))
'''))
        self.assertEqual(sorted(worst),sorted(self.catalog['shop']['packs']))
        self.assertLess(max(worst.values()),STORE['pack']['price']*0.7)
        # The same bound from the odds alone, for every set: the most a slot can pay, weighted by its odds.
        convert=STORE['convert']
        top=sum(slot['count']*sum(p*convert[r] for r,p in slot['odds'].items()) for slot in STORE['pack']['slots'])
        self.assertLess(top,STORE['pack']['price'])


###############
# Sets that arrive later
###############

class FutureSets(unittest.TestCase):
    def test_a_new_set_is_collected_then_opens(self: 'FutureSets') -> None:
        home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        preview=invented_roster(home)
        select_roster(home,preview)
        proc,url=start_host(home)
        try:
            catalog=call(url,'/catalog')
            year=(date.today()+timedelta(days=STORE['collectDays'])).isoformat()
            self.assertEqual(catalog['shop']['packs'][0],'OP-99')
            self.assertIn('ST-99',catalog['shop']['starters'])
            self.assertEqual(catalog['collect'],{'OP-99':year,'ST-99':year})
            self.assertEqual(sum(c['set']=='OP-99' for c in catalog['cards'].values()),23)
            deck=deck_of(catalog,'ST-99')
            a=new_captain(url,catalog,'Reef')
            # Every door a deck comes through refuses what the captain has not collected, naming what is missing.
            check=call(url,'/table',dict(op='check',profileDevice=a,deck=deck))
            unowned=[p for p in check['problems'] if p['code']=='unowned']
            self.assertFalse(check['legal'])
            self.assertEqual(unowned[0]['missing']['ST99-002'],4)
            self.assertIn('ST99-014 (2 more)',unowned[0]['message'])
            saved=profile(url,a,'deck',entry=dict(id=secrets.token_hex(16),name='Invented',deck=deck),version=0)
            self.assertFalse(saved['profile']['decks'][saved['saved']]['legal'],'kept as a draft')
            state=call(url,'/table',dict(op='state',profileDevice=a))
            fresh=dict(op='new',profileDevice=a,token=state['token'],decision=state['ask']['decision'],deck=deck,seed=3)
            self.assertIn('Collect these cards',refused(url,'/table',fresh))
            self.assertIn('Collect these cards',refused(url,'/room',dict(op='find',mode='extra',deck=deck,profileDevice=a)))
            self.assertIn('Collect these cards',refused(url,'/room',dict(op='create',deck=deck,profileDevice=a)))
            self.assertIn('Collect these cards',refused(url,'/room',dict(op='create',deck=deck)))
            check=call(url,'/table',dict(op='check',deck=deck))
            self.assertFalse(check['legal'],'a deck brought without a captain owns no collectible card')
            # A friend challenge checks the deck of the captain who sends it and of the one who accepts it.
            g=new_captain(url,catalog,'Gull')
            tag_a,tag_g=friends(url,a,action='list')['tag'],friends(url,g,action='list')['tag']
            friends(url,a,action='request',friend=tag_g)
            friends(url,g,action='accept',friend=tag_a)
            friends(url,g,action='list')
            self.assertIn('Collect these cards',refused(url,'/room',dict(op='friends',action='challenge',friend=tag_g,deck=deck,profileDevice=a)))
            friends(url,g,action='challenge',friend=tag_a,deck=deck_of(catalog,'ST-01'))
            friends(url,a,action='list')
            self.assertIn('Collect these cards',refused(url,'/room',dict(op='friends',action='play',friend=tag_g,deck=deck,profileDevice=a)))
            friends(url,g,action='cancel',friend=tag_a)
            # Draft, lessons and the computer's deck are exempt.
            computer=dict(op='new',profileDevice=a,token=state['token'],decision=state['ask']['decision'],deck='ST-01',opponent=deck,seed=3)
            # The match starts with that deck across the table. Its list and the seed stay on the host while it is played.
            began=call(url,'/table',computer)
            self.assertEqual(began['view']['opponent']['leader']['number'],deck['leader'])
            self.assertEqual(sorted(began['settings']),['deck','first','level','mode','sealed'])
            # The new booster sells packs; the starter deck sells whole, and owning it opens the deck.
            opened=profile(url,a,'buy',item='pack:OP-99',free=True)['opened']
            self.assertTrue(all(n.startswith('OP99-') for n in opened['picks']))
            for name in ('ST-01','ST-02'):
                profile(url,a,'claim',claim='set:'+name)
            profile(url,a,'buy',item='starter:ST-99')
            self.assertTrue(call(url,'/table',dict(op='check',profileDevice=a,deck=deck))['legal'])
            room=call(url,'/room',dict(op='create',deck=deck,profileDevice=a))
            call(url,'/room',dict(op='leave',code=room['code'],key=room['key'],profileDevice=a))
            state=call(url,'/table',dict(op='state',profileDevice=a))
            started=call(url,'/table',dict(op='new',profileDevice=a,token=state['token'],decision=state['ask']['decision'],deck=deck,seed=4))
            self.assertEqual(started['settings']['deck'],deck)
            # An open game pins the roster it began on; end it so the rollback below can take effect.
            call(url,'/table',dict(op='discard',profileDevice=a,token=started['token']))
            b=new_captain(url,catalog,'Sun')
        finally:
            stop_host(proc)
        # A rollback leaves the first day where it was, and so does applying the roster again.
        earlier=date.today()-timedelta(days=30)
        set_release(home,'OP-99',earlier)
        select_roster(home,None)
        proc,url=start_host(home)
        try:
            catalog=call(url,'/catalog')
            self.assertNotIn('OP-99',catalog['shop']['packs'])
            self.assertEqual(catalog['collect'],{})
        finally:
            stop_host(proc)
        select_roster(home,preview)
        proc,url=start_host(home)
        try:
            catalog=call(url,'/catalog')
            self.assertEqual(catalog['collect']['OP-99'],(earlier+timedelta(days=STORE['collectDays'])).isoformat())
            self.assertFalse(call(url,'/table',dict(op='check',profileDevice=b,deck=deck))['legal'])
        finally:
            stop_host(proc)
        # A year after a set first arrived on this Mac it opens to everyone.
        for name in ('OP-99','ST-99'):
            set_release(home,name,date.today()-timedelta(days=STORE['collectDays']))
        proc,url=start_host(home)
        try:
            catalog=call(url,'/catalog')
            self.assertEqual(catalog['collect'],{})
            self.assertEqual(catalog['shop']['packs'][0],'OP-99','still sold, newest first')
            self.assertTrue(call(url,'/table',dict(op='check',profileDevice=b,deck=deck))['legal'])
            room=call(url,'/room',dict(op='create',deck=deck,profileDevice=b))
            self.assertEqual(room['seat'],1)
        finally:
            stop_host(proc)


###############
# Set names
###############

class SetNames(unittest.TestCase):
    def test_joint_boosters_and_a_written_name(self: 'SetNames') -> None:
        home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        found=json.loads(in_home(home,'''
import json
from collections import Counter
import formats, roster_store
corpus = roster_store.ACTIVE/roster_store.CORPUS
cards = json.loads(corpus.read_text())
old = {}
for card in cards:
    for p in card.get('printings') or []:
        if p.get('kind')=='base' and p.get('series')==[card['set']] and p.get('card_sets'):
            old.setdefault(card['set'],Counter())[p['card_sets']]+=1
old = {code: formats.set_name(c.most_common(1)[0][0]) for code,c in old.items()}
library = {c['number']: c for c in cards}
shop = formats.shop(library, formats.RULES)['names']
formats.STORE['names'] = dict(formats.STORE.get('names', {}), **{'OP-01': 'Written over'})
over = formats.shop(library, formats.RULES)['names']
formats.STORE['names'] = {}
bare = formats.shop(library, formats.RULES)['names']
print(json.dumps(dict(old=old, new=formats.set_names(corpus), shop=shop, over=over, bare=bare, sets=sorted({c['set'] for c in cards}))))
'''))
        old,new,shop=found['old'],found['new'],found['shop']
        # A joint booster names the set whose code comes first in its series; the other set takes neither title.
        self.assertEqual(new['OP-14'],'The Azure Sea’s Seven')
        self.assertEqual(new['OP-15'],"Adventure on Kami's Island")
        self.assertNotIn('EB-04',new)
        self.assertEqual({k:v for k,v in new.items() if k in old},old,'a name the card data already gave changed')
        self.assertEqual(sorted(new.keys()-old.keys()),['OP-14','OP-15'])
        # A written name fills a gap only: the card data wins, and a set named nowhere stays unnamed.
        self.assertEqual(shop['EB-04'],'Egghead Crisis')
        self.assertEqual(found['over']['OP-01'],'Romance Dawn')
        self.assertNotIn('EB-04',found['bare'])
        self.assertIn('P',found['sets'])
        self.assertNotIn('P',shop)
        self.assertEqual({k:v for k,v in shop.items() if k!='EB-04'},{k:v for k,v in new.items() if k in found['sets']})


###############
# A host database made by main
###############

def old_build(case: unittest.TestCase, home: Path, commit: str) -> Path:
    """The browser code of an old commit over today's engine and formats, so only the store differs. Skipped without history."""
    found=subprocess.run(['git','-C',str(ROOT),'archive',commit,'browser'],capture_output=True)
    if found.returncode:
        # A shallow clone, as CI's checkout makes by default, has no old commits to build from.
        case.skipTest(f'commit {commit} is not in this checkout (a shallow clone has no history); run in a full clone')
    old=home/f'build-{commit}'
    shutil.copytree(ROOT/'engine',old/'engine',ignore=shutil.ignore_patterns('__pycache__','.hypothesis'))
    subprocess.run(['tar','-x','-C',str(old)],input=found.stdout,check=True)
    shutil.copyfile(BROWSER/'web'/'formats.json',old/'browser'/'web'/'formats.json')
    return old


class Migration(unittest.TestCase):
    def test_berries_kept_as_a_counter_move_into_the_ledger_once(self: 'Migration') -> None:
        home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        old=old_build(self,home,FIRST_STORE)
        proc,url=start_host(home,old)
        try:
            catalog=call(url,'/catalog')
            a,b=new_captain(url,catalog,'Reef'),new_captain(url,catalog,'Sun')
            seats=[call(url,'/room',dict(op='find',mode='extra_ranked',deck=d,profileDevice=k)) for d,k in (('ST-01',a),('ST-02',b))]
            call(url,'/room',dict(op='leave',code=seats[1]['code'],key=seats[1]['key'],profileDevice=b))
            call(url,'/room',dict(op='poll',code=seats[0]['code'],key=seats[0]['key'],profileDevice=a))
            profile(url,a,'claim',claim='set:ST-01')
            profile(url,a,'buy',item='pack:OP-01')
            before=profile(url,a,'read')['profile']
        finally:
            stop_host(proc)
        counted=before['captain']
        self.assertEqual(sum(counted['paid'].values()),150,'the first store build paid the win into its counter')
        db=home/'state'/'grandline.sqlite3'
        def ledger() -> list[tuple[str, int]]:
            """Reef's ledger rows, by source."""
            with sqlite3.connect(db) as conn:
                rows=conn.execute("SELECT source,amount FROM ledger WHERE source LIKE ? ORDER BY id",('%:'+owner,)).fetchall()
            conn.close()
            return rows
        proc,url=start_host(home)
        try:
            reply=profile(url,a,'read')
            after,owner=reply['profile'],reply['owner']
            self.assertEqual((after['captain']['berries'],after['captain']['paid']),(counted['berries'],counted['paid']))
            self.assertEqual(after['captain']['owned'],counted['owned'])
        finally:
            stop_host(proc)
        rows=ledger()
        self.assertEqual(sum(amount for _,amount in rows),counted['berries'])
        self.assertEqual([s.split(':')[0] for s,_ in rows],['match','carried'])
        proc,url=start_host(home)
        try:
            self.assertEqual(profile(url,a,'read')['profile']['captain']['berries'],counted['berries'])
            with sqlite3.connect(db) as conn:
                record=json.loads(conn.execute('SELECT data FROM captains WHERE data LIKE ?',('%"Reef"%',)).fetchone()[0])
            conn.close()
            self.assertNotIn('berries',record['captain'],'the counter is gone from the record')
        finally:
            stop_host(proc)
        self.assertEqual(ledger(),rows,'a second start adds nothing')

    def test_a_host_from_main_keeps_every_field(self: 'Migration') -> None:
        home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        old=old_build(self,home,OLD_MAIN)
        proc,url=start_host(home,old)
        try:
            catalog=call(url,'/catalog')
            self.assertNotIn('shop',catalog,'the old build has no store')
            first=starter_cards(catalog,'ST-01')
            a,b=secrets.token_hex(32),secrets.token_hex(32)
            profile(url,a,'enable',captain=dict(name='Reef',face='ST01-001',owned=first,xp=0,packs=2))
            profile(url,b,'enable',captain=dict(name='Sun',face='ST02-001'))
            profile(url,a,'deck',entry=dict(id=secrets.token_hex(16),name='East Blue',deck=deck_of(catalog,'ST-01')),version=0)
            seats=[call(url,'/room',dict(op='find',mode='extra_ranked',deck=d,profileDevice=k)) for d,k in (('ST-01',a),('ST-02',b))]
            call(url,'/room',dict(op='leave',code=seats[1]['code'],key=seats[1]['key'],profileDevice=b))
            call(url,'/room',dict(op='poll',code=seats[0]['code'],key=seats[0]['key'],profileDevice=a))
            profile(url,a,'claim',claim='First voyage')
            profile(url,a,'pack',index=0)
            state=call(url,'/table',dict(op='state',profileDevice=a))
            state=call(url,'/table',dict(op='new',profileDevice=a,token=state['token'],decision=state['ask']['decision'],
                                         deck='ST-01',opponent='ST-02',first='you',seed=7,level='fast'))
            state=call(url,'/table',dict(op='move',profileDevice=a,token=state['token'],decision=state['ask']['decision'],
                                         choice=state['ask']['choices'][0]['n']))
            before=profile(url,a,'read')['profile']
        finally:
            stop_host(proc)
        self.assertEqual((before['captain']['packs'],before['captain']['claimed']),(3,{'First voyage':True}))
        db=home/'state'/'grandline.sqlite3'

        def players() -> list[Any]:
            """What a player owns or has done, table by table; the checkpoint's clock is left out."""
            with sqlite3.connect(db) as conn:
                present={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                rows=[conn.execute(f'SELECT * FROM {name} ORDER BY 1').fetchall() if name in present else []
                      for name in ('captains','devices','results','receipts','recovery','ledger')]
                body=host_store.read_snapshot(conn)
            conn.close()
            assert body is not None
            return [rows,{k:body[k] for k in ('version','roster','season','games','solos','friends')}]

        kept=players()
        proc,url=start_host(home)
        try:
            after=profile(url,a,'read')
            shown=after['profile']['captain']
            self.assertEqual((shown.pop('berries'),shown.pop('pearls'),shown.pop('paid')),(0,0,{}),'balances come from the ledger, which starts empty')
            self.assertEqual(after['profile'],before,'every field survives the first start')
            self.assertEqual(after['solo']['token'],state['token'])
            resumed=call(url,'/table',dict(op='state',profileDevice=a))
            self.assertEqual((resumed['view'],resumed['ask']),(state['view'],state['ask']))
        finally:
            stop_host(proc)
        self.assertEqual(players(),kept)
        proc,url=start_host(home)
        stop_host(proc)
        self.assertEqual(players(),kept,'a second start changes nothing')
        proc,url=start_host(home)
        try:
            # The old packs are now one free pack each, of any set, and the captain starts at 0 Berries.
            opened=profile(url,a,'buy',item='pack:OP-01',free=True)
            self.assertEqual(opened['profile']['captain']['packs'],2)
            claimed=profile(url,a,'claim',claim='set:ST-01')
            self.assertEqual(claimed['profile']['captain']['berries'],claimed['paid']+sum(opened['opened']['berries']))
        finally:
            stop_host(proc)
        # A backup holds the ledger exactly as the host does.
        copy=home/'copy.sqlite3'
        subprocess.run([sys.executable,'-B',str(BROWSER/'host.py'),'backup','--state',str(home/'state'),'--file',str(copy)],
                       env=dict(os.environ,HOME=str(home)),check=True,capture_output=True)
        with sqlite3.connect(db) as live, sqlite3.connect(copy) as saved:
            ledger=[c.execute('SELECT captain,source,amount FROM ledger ORDER BY id').fetchall() for c in (live,saved)]
        live.close()
        saved.close()
        self.assertTrue(ledger[0])
        self.assertEqual(ledger[0],ledger[1])
