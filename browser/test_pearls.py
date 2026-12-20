"""Two currencies and Wanted posters against real private hosts with disposable homes. No account, key or connection to Stripe."""

###############
# Imports and constants
###############

import concurrent.futures
import json
import random
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import host_profiles

from test_payments import (LIVE_KEY, SHIPPED, call, captain, captain_record, database, page, pay, practice_reference, profile,
                           refused, session_of, setting, stand_in, start, stop, wait)
from test_store import OLD_MAIN, invented_roster, old_build, select_roster, start_host, stop_host

BROWSER=Path(__file__).resolve().parent
MAIN_STORE='0b8e3f1'  # the shipped store: one currency, Berries
PEARLS=SHIPPED['pearls']['name']
SWITCHED=dict(SHIPPED,pearls=dict(SHIPPED['pearls'],packs=False))  # the catalog with packs taken off sale for Pearls


###############
# Helpers
###############

def gift(home: Path, amount: int, currency: str = 'berries') -> None:
    """Berries, or live Pearls, for every captain of a host, written beside it as a test needs them."""
    with sqlite3.connect(home/'state'/'grandline.sqlite3') as db:
        for (owner,) in db.execute('SELECT id FROM captains').fetchall():
            db.execute('INSERT INTO ledger(captain,source,amount,at,currency,test) VALUES(?,?,?,0,?,0)',
                       (owner,f'test-gift:{owner}:{currency}:{secrets.token_hex(4)}',amount,currency))
    db.close()


def rows(home: Path, *columns: str) -> list[tuple]:
    """Every ledger row, oldest first, with these columns."""
    with database(home) as db:
        found=db.execute(f"SELECT {','.join(columns)} FROM ledger ORDER BY id").fetchall()
    db.close()
    return found


def tables(home: Path) -> list[Any]:
    """Every table a player's things live in, row by row, for a before and after."""
    with database(home) as db:
        present=sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        found=[(name,db.execute(f'SELECT * FROM {name} ORDER BY 1').fetchall()) for name in present if name!='snapshot']
    db.close()
    return found


def pearls_bought(url: str, home: Path, device: str, item: str = 'bundle:pearls-500') -> tuple[str, str]:
    """A Pearl bundle bought on the practice desk: its order and its practice page."""
    made=profile(url,device,'order',item=item)
    path='/practice/'+practice_reference(made['order']['url'])
    assert page(url,path,'pay')[0]==200
    wait(home,made['checkout'],'delivered')
    return made['checkout'],path


def wallet(url: str, device: str) -> tuple[int, int]:
    """A captain's Berries and Pearls as the page reads them."""
    c=captain_record(url,device)
    return c['berries'],c['pearls']


def buy(url: str, device: str, item: str, **fields: Any) -> dict[str, Any]:
    """One purchase in the store, in the currency given, Berries without one."""
    return profile(url,device,'buy',item=item,**fields)


def posters(home: Path, owner: str, held: dict[str, int]) -> None:
    """Set a captain's posters while its host is stopped."""
    with sqlite3.connect(home/'state'/'grandline.sqlite3') as db:
        record=json.loads(db.execute('SELECT data FROM captains WHERE id=?',(owner,)).fetchone()[0])
        record['captain']['posters']=held
        db.execute('UPDATE captains SET data=? WHERE id=?',(json.dumps(record),owner))
    db.close()


###############
# The ledger: two currencies, never mixed
###############

def test_a_shipped_database_keeps_every_balance_as_berries() -> None:
    """A host made by the shipped store opens with every row as Berries, its source and time unchanged; a second start changes nothing."""
    case=unittest.TestCase()
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        old=old_build(case,home,MAIN_STORE)
        proc,url=start_host(home,old)
        try:
            device=captain(url)
            gift_old=home/'state'/'grandline.sqlite3'
            with sqlite3.connect(gift_old) as db:
                for (owner,) in db.execute('SELECT id FROM captains').fetchall():
                    db.execute("INSERT INTO ledger(captain,source,amount,at) VALUES(?,?,500,0)",(owner,'test-gift:'+owner))
            db.close()
            profile(url,device,'buy',item='pack:OP-01',count=1)
            before=captain_record(url,device)
        finally:
            stop_host(proc)
        kept=rows(home,'id','captain','source','amount','at')
        assert len(kept)>=2
        proc,url=start_host(home)
        try:
            after=captain_record(url,device)
            assert (after['berries'],after['pearls'])==(before['berries'],0)
            assert after['owned']==before['owned']
        finally:
            stop_host(proc)
        assert rows(home,'id','captain','source','amount','at')==kept, 'every row keeps its balance, source and time'
        assert set(rows(home,'currency','test'))=={('berries',0)}
        first=tables(home)
        proc,url=start_host(home)
        stop_host(proc)
        assert tables(home)==first, 'a second start changes nothing'


def test_a_decks1_database_starts_both_currencies_and_posters_at_zero() -> None:
    """A host from before the store opens with 0 Berries, 0 Pearls, no posters and a counter of 0, and then earns all of them."""
    case=unittest.TestCase()
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        old=old_build(case,home,OLD_MAIN)
        proc,url=start_host(home,old)
        try:
            device=secrets.token_hex(32)
            catalog=call(url,'/catalog')
            first={d['leader']:1 for d in catalog['formats']['decks'] if d['id']=='ST-01'}
            profile(url,device,'enable',captain=dict(name='Reef',face='ST01-001',owned=first,xp=0,packs=1))
        finally:
            stop_host(proc)
        proc,url=start_host(home)
        try:
            c=captain_record(url,device)
            assert (c['berries'],c['pearls'],c.get('posters',{}),c.get('packsOpened',0))==(0,0,{},0)
            card=next(n for n,x in call(url,'/catalog')['cards'].items() if x['rarity']=='R' and not c['owned'].get(n))
            assert 'no poster' in refused(url,device,'poster',card=card,nonce=secrets.token_hex(16))
            gift(home,1000)
            opened=buy(url,device,'pack:OP-01',count=5)['opened']
            free=buy(url,device,'pack:OP-02',free=True)['opened']
            c=captain_record(url,device)
            assert c['packsOpened']==6 and free['earned']==['UC','R'] and all(not p['earned'] for p in opened['packs'])
        finally:
            stop_host(proc)
        first=tables(home)
        proc,url=start_host(home)
        stop_host(proc)
        assert tables(home)==first, 'a second start changes nothing'


def full_stack(card: dict[str, Any]) -> int:
    # Independent of grant(): a Leader takes its own slot, an unrestricted card can fill the entire deck.
    if card['category']=='leader':
        return 1
    return 50 if card['copy_limit'] is None else int(card['copy_limit'])


def test_duplicate_boundary_for_every_printing() -> None:
    """A fifth unlimited card stays in the collection. Only the copy beyond a full stack converts."""
    with tempfile.TemporaryDirectory() as folder:
        proc,url=start(Path(folder),store=SHIPPED)
        try:
            cards=call(url,'/catalog')['cards']
        finally:
            stop(proc)
    profiles=cast(Any,SimpleNamespace(host=SimpleNamespace(table=SimpleNamespace(library=cards))))
    owned={n:full_stack(card)-1 for n,card in cards.items()}
    assert owned['OP01-075']==49
    captain={'owned':owned}
    numbers=list(cards)
    _,kept=host_profiles.Profiles.grant(profiles,captain,numbers)
    assert not any(kept)
    assert owned=={n:full_stack(card) for n,card in cards.items()}
    before=dict(owned)
    _,converted=host_profiles.Profiles.grant(profiles,captain,numbers)
    assert owned==before
    assert converted==[SHIPPED['convert'].get(card['rarity'],SHIPPED['convert']['C']) for card in cards.values()]


def test_balances_are_never_added_or_converted() -> None:
    """Each balance sums one currency; a Pearl purchase spends only Pearls and its extra copies pay in Pearls, never Berries."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            cards=call(url,'/catalog')['cards']
            # Every card of OP-01 at its limit already, so each one a pack brings is an extra copy.
            device=captain(url,{n:full_stack(x) for n,x in cards.items() if x['set']=='OP-01'})
            gift(home,700)
            gift(home,300,'pearls')
            assert wallet(url,device)==(700,300)
            for _ in range(3):
                buy(url,device,'pack:OP-01',currency='pearls')
            berries,pearls=wallet(url,device)
            spent=[r for r in rows(home,'source','amount','currency') if r[0].startswith(('buy:','convert:'))]
            assert berries==700 and {c for _,_,c in spent}=={'pearls'}, 'nothing in Berries moved'
            assert pearls==sum(a for _,a,c in rows(home,'source','amount','currency') if c=='pearls')
            assert any(s.startswith('convert:') and a>0 for s,a,_ in spent), 'extra copies paid in Pearls'
            assert 'Not enough Pearls' in refused(url,device,'buy',item='pack:OP-01',currency='pearls',count=10)
            buy(url,device,'pack:OP-02')
            assert wallet(url,device)==(600,pearls)
        finally:
            stop(proc)
    # Every sum over the ledger names its currency, so no query can add the two.
    for name in ('host_profiles.py','host_store.py'):
        text=(BROWSER/name).read_text()
        for query in re.findall(r"SELECT[^'\"]*SUM\(amount\)[^'\"]*",text):
            assert 'currency=?' in query, (name,query)
        assert 'SUM(amount)' not in text.replace('SELECT COALESCE(SUM(amount),0) FROM ledger WHERE captain=? AND currency=? AND test=?','')


def test_every_purchase_names_a_currency_and_refusals_change_nothing() -> None:
    """No currency is Berries; an unknown one, Pearls with no Pearl price, or a nonce replayed in another currency is refused."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            device=captain(url)
            gift(home,500)
            gift(home,500,'pearls')
            before=(captain_record(url,device),rows(home,'id','amount'))
            assert 'Pay with Berries or Pearls' in refused(url,device,'buy',item='pack:OP-01',currency='gold')
            assert 'free pack costs nothing' in refused(url,device,'buy',item='pack:OP-01',currency='pearls',free=True)
            assert (captain_record(url,device),rows(home,'id','amount'))==before, 'a refusal changes nothing'
            nonce=secrets.token_hex(16)
            reply=buy(url,device,'pack:OP-01',nonce=nonce)
            assert wallet(url,device)==(400,500), 'a page that sends no currency pays in Berries'
            assert 'different request' in refused(url,device,'buy',item='pack:OP-01',currency='pearls',nonce=nonce)
            again=buy(url,device,'pack:OP-01',nonce=nonce)
            assert again['opened']==reply['opened'] and wallet(url,device)==(400,500), 'the same request is answered, not repeated'
        finally:
            stop(proc)


def test_the_packs_switch_takes_only_packs_off_sale_for_pearls() -> None:
    """With packs off for Pearls, a pack for Pearls is refused; Berries packs and Pearl prices of everything else stay."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SWITCHED)
        try:
            assert call(url,'/catalog')['store']['pearls']['packs'] is False
            device=captain(url)
            gift(home,500)
            gift(home,900,'pearls')
            for item in ('pack:OP-01','pack:promo'):
                assert 'not sold for Pearls' in refused(url,device,'buy',item=item,currency='pearls')
            assert wallet(url,device)==(500,900)
            buy(url,device,'mat:3',currency='pearls')
            buy(url,device,'starter:ST-03',currency='pearls')
            buy(url,device,'pack:OP-01')
            assert wallet(url,device)==(400,900-SHIPPED['pearls']['style']-SHIPPED['pearls']['starter'])
        finally:
            stop(proc)


def test_the_catalog_prices_are_whole_packs_at_a_flat_rate() -> None:
    """Every bundle is a whole number of packs at 100 Pearls for 1.00, the promo pack keeps its Berries ratio, and posters are never sold."""
    rule,cash=SHIPPED['pearls'],SHIPPED['cash']
    assert all(b['pearls']%rule['pack']==0 for b in cash['bundles'])
    assert all(abs(b['amount']-b['pearls']*rule['worth']['amount']/rule['worth']['pearls'])<=1 for b in cash['bundles'])
    assert rule['promo']*SHIPPED['pack']['price']==rule['pack']*SHIPPED['promo']['price']
    assert (rule['pack'],rule['starter'],rule['style'],cash['starter'],cash['style'])==(100,500,200,None,None)
    assert 'poster' not in json.dumps([rule,cash]).lower()


###############
# Refunds, disputes and settings
###############

def test_refunds_take_back_every_pearl_and_a_debt_blocks_only_pearls() -> None:
    """Refunded before spending, after part and after all of it: the Pearl balance goes below 0 and only Pearls stop until it is made good."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            setting(home,'test')
            device=captain(url)
            gift(home,300)
            key,path=pearls_bought(url,home,device)
            assert wallet(url,device)==(300,500)
            assert page(url,path,'refund')[0]==200
            wait(home,key,'refunded')
            assert wallet(url,device)==(300,0), 'refunded before spending'
            key,path=pearls_bought(url,home,device)
            buy(url,device,'pack:OP-01',currency='pearls',count=1)
            buy(url,device,'sleeve:3',currency='pearls')
            spent=500-wallet(url,device)[1]
            assert page(url,path,'refund')[0]==200
            wait(home,key,'refunded')
            berries,pearls=wallet(url,device)
            assert (berries,pearls)==(300,-spent), f'refunded after part spending: the balance owes what was spent: {(berries,pearls)}, spent {spent}'
            assert 'already spent' in profile(url,device,'orders')['orders'][0]['note']
            assert 'sleeve:3' in captain_record(url,device)['styles'], 'goods bought with Pearls stay'
            assert 'made good' in refused(url,device,'buy',item='pack:OP-01',currency='pearls')
            # A second pack can repeat a Leader from the first. It converts into Berries even while Pearls are owed.
            bought=buy(url,device,'pack:OP-01')
            expected=300-SHIPPED['pack']['price']+sum(bought['opened']['berries'])
            assert wallet(url,device)==(expected,-spent), 'Berries pay for the pack only, never a Pearl debt'
            key,path=pearls_bought(url,home,device)
            assert wallet(url,device)==(expected,500-spent), 'a new bundle makes it good'
            buy(url,device,'pack:OP-01',currency='pearls',count=1)
            left=wallet(url,device)[1]
            for _ in range(left//100):
                buy(url,device,'pack:OP-01',currency='pearls',count=1)
            assert page(url,path,'refund')[0]==200
            wait(home,key,'refunded')
            assert wallet(url,device)[1]<=-(500-100), 'refunded after full spending'
        finally:
            stop(proc)


def test_concurrent_pack_refund_and_reward() -> None:
    """Two devices retry a purchase, refund a Pearl order and claim a set together. Each pays once, even after restart."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            setting(home,'test')
            cards=call(url,'/catalog')['cards']
            # Every pick converts, including any repeated Leader. Price the return independently of the response.
            owned={n:full_stack(x) for n,x in cards.items() if x['set']=='OP-01'}
            owned.update({n:1 for n,x in cards.items() if x['set']=='ST-01'})
            device=captain(url,owned)
            tablet=secrets.token_hex(32)
            profile(url,tablet,'link',code=profile(url,device,'pair')['code'])
            gift(home,300)
            key,path=pearls_bought(url,home,device)
            buy(url,device,'sleeve:3',currency='pearls')
            nonce=secrets.token_hex(16)
            barrier=threading.Barrier(6,timeout=10)

            def attempt(job: tuple[str,str]) -> Any:
                action,client=job
                barrier.wait()
                if action=='refund':
                    return page(url,path,'refund')[0]
                if action=='claim':
                    return claim(url,client,'ST-01')
                return buy(url,client,'pack:OP-01',nonce=nonce)['opened']

            jobs=[(action,client) for action in ('refund','claim','buy') for client in (device,tablet)]
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                a,b,c,d,opened,retry=pool.map(attempt,jobs)
            wait(home,key,'refunded')
            assert a==b==200
            reward=SHIPPED['complete']*sum(x['set']=='ST-01' for x in cards.values())
            assert sum(isinstance(r,dict) and r['paid']==reward for r in (c,d))==1
            assert sum(isinstance(r,str) and 'already claimed' in r for r in (c,d))==1
            assert opened==retry
            converted=[SHIPPED['convert'][cards[n]['rarity']] for n in opened['picks']]
            assert opened['berries']==converted
            expected=(300+reward-SHIPPED['pack']['price']+sum(converted),-SHIPPED['pearls']['style'])
            assert wallet(url,device)==wallet(url,tablet)==expected
            ledger=rows(home,'source','amount','currency')
            assert Counter(source.split(':')[0] for source,_,_ in ledger)==Counter(
                {'test-gift':1,'order':1,'buy':2,'convert':1,'reverse':1,'claim':1})
        finally:
            stop(proc)
        proc,url=start(home,store=SHIPPED)
        try:
            assert buy(url,tablet,'pack:OP-01',nonce=nonce)['opened']==opened
            assert wallet(url,tablet)==expected
            assert rows(home,'source','amount','currency')==ledger
        finally:
            stop(proc)


def test_a_dispute_holds_the_pearls_until_it_is_won_or_lost() -> None:
    """Disputed: the Pearls are held at once. Won: they come back. Lost: they are taken once, never twice."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            setting(home,'test')
            device=captain(url)
            key,path=pearls_bought(url,home,device)
            buy(url,device,'pack:OP-01',currency='pearls',count=1)
            assert page(url,path,'dispute')[0]==200
            wait(home,key,'disputed')
            assert wallet(url,device)[1]==-100
            assert page(url,path,'win')[0]==200
            wait(home,key,'delivered')
            assert wallet(url,device)[1]==400, 'a won dispute restores it'
            other,second=pearls_bought(url,home,device)
            assert wallet(url,device)[1]==900
            assert page(url,second,'dispute')[0]==200
            wait(home,other,'disputed')
            assert page(url,second,'lose')[0]==200
            wait(home,other,'refunded')
            time.sleep(1)
            assert wallet(url,device)[1]==400, 'a lost dispute takes the bundle back once'
        finally:
            stop(proc)


def test_payments_off_keeps_live_pearls_usable_and_test_pearls_never_go_live() -> None:
    """Live Pearls stay spendable when payments go off; test Pearls count only in test and never once the host is live."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api,key=LIVE_KEY,store=SHIPPED)
        try:
            setting(home,'test')
            device=captain(url)
            pearls_bought(url,home,device)
            buy(url,device,'pack:OP-01',currency='pearls',count=1)
            assert wallet(url,device)[1]==400
            setting(home,'live','stripe')
            assert wallet(url,device)[1]==0, 'test Pearls do not count in live'
            assert 'Not enough Pearls' in refused(url,device,'buy',item='pack:OP-01',currency='pearls')
            key=profile(url,device,'order',item='bundle:pearls-1000')['checkout']
            pay(state,session_of(state,key))
            wait(home,key,'delivered')
            assert wallet(url,device)[1]==1000
            assert {(c,t) for c,t in rows(home,'currency','test') if c=='pearls'}=={('pearls',0),('pearls',1)}
            setting(home,'off')
            assert wallet(url,device)[1]==1000, 'live Pearls stay when payments go off'
            bought=buy(url,device,'pack:OP-01',currency='pearls',count=1)
            assert wallet(url,device)[1]==900+sum(bought['opened']['pearls'])
            assert 'Payments are off' in refused(url,device,'order',item='bundle:pearls-500')
            setting(home,'test')
            assert wallet(url,device)[1]==400, 'test Pearls are kept apart, never added to live ones'
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()


###############
# Captains deleted, moved and brought in
###############

def test_no_path_copies_a_balance_and_deleting_one_names_it() -> None:
    """Pairing, recovery and a library brought in never copy Berries or Pearls; deleting a captain removes its rows and keeps its orders."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            setting(home,'test')
            device=captain(url)
            gift(home,250)
            key,_=pearls_bought(url,home,device)
            total=rows(home,'amount')
            tablet=secrets.token_hex(32)
            profile(url,tablet,'link',code=profile(url,device,'pair')['code'])
            assert wallet(url,tablet)==wallet(url,device)==(250,500)
            code=profile(url,device,'recovery-key')['code']
            phone=secrets.token_hex(32)
            profile(url,phone,'recover',code=code)
            assert wallet(url,phone)==(250,500)
            other=secrets.token_hex(32)
            brought=profile(url,other,'enable',library=dict(captain=dict(name='Copy',face='ST01-001',berries=999,pearls=999,
                                                                          sky=0,mat=0,sleeve=0,owned={}),decks=[]))
            assert (brought['profile']['captain']['berries'],brought['profile']['captain']['pearls'])==(0,0)
            fresh=profile(url,secrets.token_hex(32),'enable',captain=dict(name='Copy',face='ST01-001',berries=999,pearls=999,paid={}))
            assert (fresh['profile']['captain']['berries'],fresh['profile']['captain']['pearls'])==(0,0)
            assert rows(home,'amount')==total, 'no path made a second balance'
            owner=profile(url,phone,'read')['owner']
            profile(url,phone,'delete',confirm=owner)
            with database(home) as db:
                assert not db.execute('SELECT 1 FROM ledger WHERE captain=?',(owner,)).fetchone()
                assert db.execute('SELECT captain FROM orders WHERE id=?',(key,)).fetchone()==(None,)
            db.close()
        finally:
            stop(proc)


###############
# Wanted posters
###############

def test_poster_odds_and_counter_with_a_fixed_seed() -> None:
    """One draw per set pack at the store.json odds, and one Uncommon and one Rare every six packs, a Super Rare every fifth time."""
    sys.path.insert(0,str(BROWSER))
    import host_profiles
    rng=random.Random(2026)
    draws=120000
    seen=Counter(host_profiles.found(rng,SHIPPED['posters']['pack']) for _ in range(draws))
    for rarity,n in SHIPPED['posters']['pack'].items():
        expected=draws/n
        assert abs(seen[rarity]-expected)<5*expected**.5, (rarity,seen[rarity],expected)
    assert abs(seen[None]-draws*(1-sum(1/n for n in SHIPPED['posters']['pack'].values())))<1000
    given={n:host_profiles.earned(n) for n in range(1,61) if host_profiles.earned(n)}
    assert sorted(given)==[6,12,18,24,30,36,42,48,54,60]
    assert [g[1] for g in given.values()]==['R','R','R','R','SR','R','R','R','R','SR'] and all(g[0]=='UC' for g in given.values())


def test_the_counter_across_single_five_and_ten_packs() -> None:
    """Free and bought set packs count, one at a time or ten; promo packs and starter decks do not. Every poster is kept."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            device=captain(url)
            gift(home,5000)
            gift(home,300,'pearls')
            opened=[buy(url,device,'pack:OP-01',free=True)['opened']]
            for item,fields in (('pack:OP-02',dict(count=5)),('pack:promo',{}),('starter:ST-03',{}),('pack:OP-03',dict(count=10)),
                                ('pack:OP-04',dict(count=1,currency='pearls')),('pack:OP-05',dict(count=10)),('pack:OP-06',dict(count=5))):
                one=buy(url,device,item,**fields)['opened']
                if item=='pack:promo':
                    assert 'found' not in one and 'earned' not in one, 'a promo pack holds no poster'
                if item.startswith('pack:') and item!='pack:promo':
                    opened+=one.get('packs',[one])
            c=captain_record(url,device)
            assert c['packsOpened']==len(opened)==32
            earned=[(i+1,p['earned']) for i,p in enumerate(opened) if p['earned']]
            assert earned==[(6,['UC','R']),(12,['UC','R']),(18,['UC','R']),(24,['UC','R']),(30,['UC','SR'])]
            assert all(len(p['found'])<=1 for p in opened)
            assert c['posters']==dict(Counter(r for p in opened for r in p['found']+p['earned']))
        finally:
            stop(proc)


def test_redeeming_a_poster() -> None:
    """A poster turns into one chosen card of its rarity, once per request, never past the copy limit or below none."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            catalog=call(url,'/catalog')
            cards=catalog['cards']
            # A starter set with a Rare: the captain has every card of it but that one.
            deck=next(d for d in catalog['formats']['decks'] if any(x['set']==d['id'] and x['rarity']=='R' for x in cards.values()))
            code=deck['id']
            missing=next(n for n,x in cards.items() if x['set']==code and x['rarity']=='R')
            owned={n:1 for n,x in cards.items() if x['set']==code}
            owned.update(dict(deck['cards']),**{deck['leader']:1})
            owned.pop(missing)
            device=captain(url,owned)
            owner=profile(url,device,'read')['owner']
        finally:
            stop(proc)
        posters(home,owner,dict(R=2,UC=1,C=1))
        proc,url=start(home,store=SHIPPED)
        try:
            nonce=secrets.token_hex(16)
            reply=profile(url,device,'poster',card=missing,nonce=nonce)
            assert (reply['redeemed'],reply['rarity'])==(missing,'R')
            again=profile(url,device,'poster',card=missing,nonce=nonce)
            c=captain_record(url,device)
            assert again['redeemed']==missing and c['owned'][missing]==1 and c['posters']['R']==1, 'replayed, not repeated'
            assert 'different request' in refused(url,device,'poster',card=deck['leader'],nonce=nonce)
            assert profile(url,device,'claim',claim='set:'+code)['paid']>0, 'a card from a poster counts for the set'
            leader=next(n for n,x in cards.items() if x['category']=='leader' and not c['owned'].get(n))
            assert profile(url,device,'poster',card=leader,nonce=secrets.token_hex(16))['rarity']=='R', 'a Leader takes a Rare poster'
            rare=next(n for n,x in cards.items() if x['rarity']=='R' and not captain_record(url,device)['owned'].get(n))
            assert 'no poster' in refused(url,device,'poster',card=rare,nonce=secrets.token_hex(16)), 'none left'
            full=next(n for n,q in deck['cards'] if q>=4 and cards[n]['rarity'] in ('C','UC'))
            assert 'as many copies' in refused(url,device,'poster',card=full,nonce=secrets.token_hex(16))
            assert 'No poster turns' in refused(url,device,'poster',card='ST99-001',nonce=secrets.token_hex(16))
            c=captain_record(url,device)
            assert (c['posters'],c['owned'][full])==(dict(R=0,UC=1,C=1),4), 'a refusal takes no poster'
        finally:
            stop(proc)


###############
# Captains brought in: what they arrive with
###############

def claim(url: str, device: str, code: str, nonce: str | None = None) -> Any:
    """A finished set's reward: the reply, or the host's refusal."""
    try:
        return profile(url,device,'claim',claim='set:'+code,nonce=nonce or secrets.token_hex(16))
    except urllib.error.HTTPError as error:
        message=json.loads(error.read())['error']
        error.close()
        return message


def test_a_brought_in_collection_drops_sets_still_collected_and_claims_nothing() -> None:
    """A library or an opening collection owning every card starts without the set in its collecting year and claims 0 for every set."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        select_roster(home,invented_roster(home))
        proc,url=start_host(home)
        try:
            catalog=call(url,'/catalog')
            cards=catalog['cards']
            assert sorted(catalog['collect'])==['OP-99','ST-99']
            everything={n:full_stack(x) for n,x in cards.items()}
            kept={n:q for n,q in everything.items() if cards[n]['set'] not in catalog['collect']}
            invented=dict(leader='OP99-001',cards=[[f'OP99-{i:03d}',4] for i in range(3,15)]+[['OP99-015',2]])
            library=secrets.token_hex(32)
            made=profile(url,library,'enable',library=dict(captain=dict(name='Copy',face='ST01-001',owned=everything,sky=0,mat=0,sleeve=0),
                                                            decks=[dict(id=secrets.token_hex(16),name='Invented',deck=invented)]))
            opening=secrets.token_hex(32)
            begun=profile(url,opening,'enable',captain=dict(name='Copy',face='ST01-001',owned=everything,packs=1,xp=0))
            for reply in (made,begun):
                assert reply['profile']['captain']['owned']==kept, 'cards of a set still collected are dropped, the rest kept'
            deck=next(iter(made['profile']['decks'].values()))
            assert deck['deck']['leader']=='OP99-001' and deck['legal'] is False, 'a deck that used them stays as a draft'
            # The two starter decks every captain is given here count as gained here, as for a captain made with nothing.
            given={'ST-01','ST-02'}
            sets=sorted({x['set'] for x in cards.values()}-set(catalog['collect'])-given)
            for device in (library,opening):
                answers={code:claim(url,device,code) for code in sets}
                wrong=sorted(k for k,v in answers.items() if not isinstance(v,str) or 'Nothing to claim' not in v)
                assert not wrong, wrong
                assert captain_record(url,device)['berries']==0
                assert sum(claim(url,device,code)['paid'] for code in sorted(given))==SHIPPED['complete']*sum(x['set'] in given for x in cards.values())
        finally:
            stop_host(proc)


def test_a_set_finished_here_pays_only_for_the_cards_gained_here() -> None:
    """Half a set brought in, the other half gained from posters here: the reward pays for that half, once."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            cards=call(url,'/catalog')['cards']
            code='ST-03'
            numbers=sorted(n for n,x in cards.items() if x['set']==code)
            half=numbers[:len(numbers)//2]
            device=secrets.token_hex(32)
            profile(url,device,'enable',library=dict(captain=dict(name='Half',face='ST01-001',owned=dict.fromkeys(half,1),sky=0,mat=0,sleeve=0),
                                                     decks=[]))
            owner=profile(url,device,'read')['owner']
            rest=[n for n in numbers if n not in half]
            assert 'Collect one copy' in claim(url,device,code)
        finally:
            stop(proc)
        import host_profiles
        posters(home,owner,dict(Counter(str(host_profiles.poster_for(cards[n])) for n in rest)))
        proc,url=start(home,store=SHIPPED)
        try:
            for n in rest:
                profile(url,device,'poster',card=n,nonce=secrets.token_hex(16))
            nonce=secrets.token_hex(16)
            paid=claim(url,device,code,nonce)
            assert isinstance(paid,dict) and paid['paid']==SHIPPED['complete']*len(rest), paid
            again=claim(url,device,code,nonce)
            assert isinstance(again,dict) and again['paid']==paid['paid'] and captain_record(url,device)['berries']==paid['paid'], 'a replay pays once'
            assert 'already claimed' in claim(url,device,code)
            assert captain_record(url,device)['arrived']==half, 'the cards it arrived with are kept, and only those'
            profile(url,device,'style',version=profile(url,device,'read')['profile']['appearance'],
                    captain=dict(name='Half',face='ST01-001',sky=0,mat=0,sleeve=0,arrived=[]))
            assert captain_record(url,device)['arrived']==half, 'never taken from a client afterwards'
        finally:
            stop(proc)


def test_captains_of_earlier_builds_claim_the_whole_reward() -> None:
    """A captain made by the shipped store or by decks1 arrived with nothing on record, so a finished set pays in full."""
    case=unittest.TestCase()
    for commit in (MAIN_STORE,OLD_MAIN):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            old=old_build(case,home,commit)
            proc,url=start_host(home,old)
            try:
                cards=call(url,'/catalog')['cards']
                numbers=[n for n,x in cards.items() if x['set']=='ST-01']
                device=secrets.token_hex(32)
                profile(url,device,'enable',captain=dict(name='Reef',face='ST01-001',owned=dict.fromkeys(numbers,4),packs=1,xp=0))
            finally:
                stop_host(proc)
            proc,url=start_host(home)
            try:
                paid=claim(url,device,'ST-01')
                assert isinstance(paid,dict) and paid['paid']==SHIPPED['complete']*len(numbers), (commit,paid)
                assert 'arrived' not in captain_record(url,device)
            finally:
                stop_host(proc)


###############
# Brought-in history: kept in Match history, never paid
###############

def crafted(catalog: dict[str, Any], count: int, finished: int) -> list[dict[str, Any]]:
    """Wins a client could invent: every mode and many Leaders, all finished at this time in ms."""
    leaders=[d['leader'] for d in catalog['formats']['decks']][:6]
    modes=['standard','extra','draft','standard_ranked','extra_ranked']
    return [dict(token=f'made-{n:04d}',settings=dict(mode=modes[n%len(modes)]),seat=1,turn=7,you=leaders[n%len(leaders)],
                 opponent=leaders[(n+1)%len(leaders)],finished=finished,result=dict(draw=False,winner=1,reason='life')) for n in range(count)]


def bounties() -> list[str]:
    """Every bounty key a captain could claim today."""
    from datetime import date, timedelta
    today=date.today()
    week=today-timedelta(days=today.weekday())
    return ['First voyage','Draft crew','Helmsman','New waters','Captain','day-'+today.isoformat(),'week-'+week.isoformat(),
            'month-'+today.isoformat()[:7]]


def bounty(url: str, device: str, key: str) -> Any:
    """A bounty claimed: the reply, or the host's refusal."""
    try:
        return profile(url,device,'claim',claim=key)
    except urllib.error.HTTPError as error:
        message=json.loads(error.read())['error']
        error.close()
        return message


def finish_a_game(url: str, device: str) -> None:
    """One real ranked game recorded by this host: the captain wins when the opponent leaves."""
    other=secrets.token_hex(32)
    profile(url,other,'enable',captain=dict(name='Gull',face='ST02-001'))
    seats=[call(url,'/room',dict(op='find',mode='extra_ranked',deck=d,profileDevice=k)) for d,k in (('ST-01',device),('ST-02',other))]
    call(url,'/room',dict(op='leave',code=seats[1]['code'],key=seats[1]['key'],profileDevice=other))
    call(url,'/room',dict(op='poll',code=seats[0]['code'],key=seats[0]['key'],profileDevice=device))


def test_brought_in_history_is_kept_but_earns_no_bounty() -> None:
    """A thousand invented wins dated today stay in history and pay nothing; a game played here pays as always."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            catalog=call(url,'/catalog')
            device=secrets.token_hex(32)
            made=profile(url,device,'enable',library=dict(captain=dict(name='Copy',face='ST01-001',owned={},sky=0,mat=0,sleeve=0),
                                                         decks=[],matches=crafted(catalog,1000,int(time.time()*1000))))
            results=made['profile']['results']
            assert len(results)==1000 and all(r['brought'] for r in results), 'kept in history, each marked once as brought in'
            answers={key:bounty(url,device,key) for key in bounties()}
            assert all(isinstance(a,str) for a in answers.values()), answers
            assert captain_record(url,device)['berries']==0
            finish_a_game(url,device)
            first=bounty(url,device,'First voyage')
            assert isinstance(first,dict) and first['paid']==SHIPPED['bounty']['once'], first
            assert isinstance(bounty(url,device,'Helmsman'),str), 'one game here is one win, not three'
            played=[r for r in profile(url,device,'read')['profile']['results'] if not r.get('brought')]
            assert len(played)==1 and 'brought' not in played[0]
        finally:
            stop(proc)


def test_history_dated_after_it_arrives_is_refused() -> None:
    """A result or a receipt dated next year makes the history unreadable: no captain is made."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            catalog=call(url,'/catalog')
            later=int((time.time()+366*86400)*1000)
            soon=int((time.time()+12*3600)*1000)  # inside the allowance for a clock that runs ahead
            for voyage,matches in ((None,crafted(catalog,1,later)),
                                   (dict(receipts={'made-r':dict(mode='extra',you='ST01-001',completed=later,won=True)}),[])):
                device=secrets.token_hex(32)
                library: dict[str, Any]=dict(captain=dict(name='Copy',face='ST01-001',owned={},sky=0,mat=0,sleeve=0),decks=[],matches=matches)
                if voyage:
                    library['voyage']=voyage
                assert 'History could not be moved' in refused(url,device,'enable',library=library)
                assert 'Link this device' in refused(url,device,'read')
            ahead=secrets.token_hex(32)
            profile(url,ahead,'enable',library=dict(captain=dict(name='Copy',face='ST01-001',owned={},sky=0,mat=0,sleeve=0),
                                                      decks=[],matches=crafted(catalog,1,soon)))
            with database(home) as db:
                assert db.execute('SELECT count(*) FROM captains').fetchone()[0]==1, 'only the captain within the allowance was made'
            db.close()
        finally:
            stop(proc)


def test_captains_of_earlier_builds_keep_their_bounties() -> None:
    """A game recorded by the shipped store or by decks1 still earns its bounty after the update."""
    case=unittest.TestCase()
    for commit in (MAIN_STORE,OLD_MAIN):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            old=old_build(case,home,commit)
            proc,url=start_host(home,old)
            try:
                device=secrets.token_hex(32)
                profile(url,device,'enable',captain=dict(name='Reef',face='ST01-001',packs=1,xp=0))
                finish_a_game(url,device)
            finally:
                stop_host(proc)
            proc,url=start_host(home)
            try:
                first=bounty(url,device,'First voyage')
                assert isinstance(first,dict) and first['paid']==SHIPPED['bounty']['once'], (commit,first)
            finally:
                stop_host(proc)



def test_a_new_captain_brings_at_most_ten_free_packs() -> None:
    """A library or a bare enable declaring 100,000 free packs starts with 10; one declaring 5 keeps 5."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,store=SHIPPED)
        try:
            for packs,kept in ((100000,10),(5,5)):
                lib=secrets.token_hex(32)
                profile(url,lib,'enable',library=dict(captain=dict(name='Copy',face='ST01-001',owned={},sky=0,mat=0,sleeve=0,packs=packs),
                                                     decks=[],matches=[]))
                bare=secrets.token_hex(32)
                profile(url,bare,'enable',captain=dict(name='Reef',face='ST01-001',packs=packs,xp=0))
                for device in (lib,bare):
                    assert profile(url,device,'read')['profile']['captain']['packs']==kept, (packs,device==lib)
        finally:
            stop(proc)


CASES=(test_duplicate_boundary_for_every_printing,test_concurrent_pack_refund_and_reward,test_a_shipped_database_keeps_every_balance_as_berries,test_a_decks1_database_starts_both_currencies_and_posters_at_zero,
       test_balances_are_never_added_or_converted,test_every_purchase_names_a_currency_and_refusals_change_nothing,
       test_the_packs_switch_takes_only_packs_off_sale_for_pearls,test_the_catalog_prices_are_whole_packs_at_a_flat_rate,
       test_refunds_take_back_every_pearl_and_a_debt_blocks_only_pearls,test_a_dispute_holds_the_pearls_until_it_is_won_or_lost,
       test_payments_off_keeps_live_pearls_usable_and_test_pearls_never_go_live,test_no_path_copies_a_balance_and_deleting_one_names_it,
       test_poster_odds_and_counter_with_a_fixed_seed,test_the_counter_across_single_five_and_ten_packs,test_redeeming_a_poster,
       test_a_brought_in_collection_drops_sets_still_collected_and_claims_nothing,test_a_set_finished_here_pays_only_for_the_cards_gained_here,
       test_captains_of_earlier_builds_claim_the_whole_reward,test_brought_in_history_is_kept_but_earns_no_bounty,
       test_history_dated_after_it_arrives_is_refused,test_captains_of_earlier_builds_keep_their_bounties,
       test_a_new_captain_brings_at_most_ten_free_packs)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase,CASES))
