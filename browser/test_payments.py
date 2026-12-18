"""Cash orders against real private hosts with disposable homes: the practice desk, and Stripe Checkout played by a stand-in
on this machine that checks every request it gets. No account, key or connection to Stripe is used."""

###############
# Imports and constants
###############

import atexit
import concurrent.futures
import json
import os
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

BROWSER=Path(__file__).resolve().parent
SHIPPED=json.loads((BROWSER/'web'/'store.json').read_text())
# The shipped catalog sells only Pearls for money; these tests keep the direct price path working from a test catalog.
STORE=dict(SHIPPED,cash=dict(SHIPPED['cash'],starter=499,style=199))
VERSION='2026-11-18.endive'
TEST_KEY='sk_test_'+'4eC39HqLyjWDarjtT1zdp7dc'           # an invented key; never a real one
LIVE_KEY='sk_live_'+'9fQ20WqLyjWDarjtT1zdp7dc'


###############
# Hosts, captains and requests
###############

def keychain(home: Path, key: str) -> Path:
    """A folder holding a stand-in for the macOS security tool that answers with this key for the payments service only."""
    folder=home/'bin'
    folder.mkdir(parents=True,exist_ok=True)
    tool=folder/'security'
    tool.write_text('#!/bin/sh\n[ "$1 $2 $3" = "find-generic-password -s dev.grandline.payments" ] && [ "$4" = "-w" ] '
                    f'&& echo {key} && exit 0\nexit 44\n')
    tool.chmod(0o700)
    return folder


BUILDS: dict[str, Path] = {}


def build(store: dict[str, Any]) -> Path:
    """Today's code in a temporary folder with this catalog as its store.json, made once per catalog and test run."""
    # Only the copy changes: the repository's own store.json is never written.
    name=json.dumps(store,sort_keys=True)
    if name not in BUILDS:
        folder=Path(tempfile.mkdtemp(prefix='grandline-catalog-'))
        atexit.register(shutil.rmtree,folder,True)
        root=BROWSER.parent
        shutil.copytree(root/'engine',folder/'engine',ignore=shutil.ignore_patterns('__pycache__','.hypothesis'))
        shutil.copytree(BROWSER,folder/'browser',ignore=shutil.ignore_patterns('__pycache__'))
        (folder/'browser'/'web'/'store.json').write_text(json.dumps(store,indent=1))
        BUILDS[name]=folder
    return BUILDS[name]


def start(home: Path, poll: float = .3, api: str = '', key: str = TEST_KEY,
          store: dict[str, Any] | None = None) -> tuple[subprocess.Popen, str]:
    """A private host on a free port with its reconciler every poll seconds, its output kept in home/host.log."""
    # Unless told otherwise, the host runs the test catalog, whose starter decks and styles have direct prices.
    env=dict(os.environ,HOME=str(home),GRANDLINE_PAYMENTS_POLL=str(poll),GRANDLINE_STRIPE_API=api,
             PATH=f"{keychain(home,key)}:{os.environ.get('PATH','')}")
    log=(home/'host.log').open('a')
    code=BROWSER if store==SHIPPED else build(store or STORE)/'browser'
    proc=subprocess.Popen([sys.executable,'-Bu',str(code/'host.py'),'run','--state',str(home/'state'),'--port','0'],
                          env=env,stdout=subprocess.PIPE,stderr=log,text=True)
    log.close()
    line=proc.stdout.readline() if proc.stdout else ''
    if not line:
        raise RuntimeError((home/'host.log').read_text())
    return proc,line.split()[-1].rstrip('/')


def stop(proc: subprocess.Popen, kill: bool = False) -> None:
    """Stop a host the way the app does, or kill it outright."""
    if kill:
        proc.send_signal(signal.SIGKILL)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        # Never leave a host behind: kill it, then fail, since one SIGTERM must always stop it.
        proc.kill()
        proc.wait()
        raise AssertionError(f'host {proc.pid} ignored its stop: still running 15 s after SIGTERM, killed') from None
    finally:
        if proc.stdout:
            proc.stdout.close()


def setting(home: Path, mode: str, provider: str = 'practice') -> dict[str, str]:
    """The operator's command that sets payments on this host."""
    done=subprocess.run([sys.executable,'-B',str(BROWSER/'host.py'),'payments','--state',str(home/'state'),'--mode',mode,
                         '--provider',provider],env=dict(os.environ,HOME=str(home)),capture_output=True,text=True,check=True)
    return json.loads(done.stdout)


def call(url: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """One JSON request as the page makes it."""
    request=urllib.request.Request(url+path,data=json.dumps(body).encode() if body is not None else None,
                                   headers={'Origin':url,'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request,timeout=30) as response:
        return json.load(response)


def page(url: str, path: str, action: str | None = None) -> tuple[int, str]:
    """A host page, or a button pressed on the practice page, with its status."""
    data=urllib.parse.urlencode({'action':action}).encode() if action else None
    request=urllib.request.Request(url+path,data=data,headers={'Origin':url,'Content-Type':'application/x-www-form-urlencoded'})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request,timeout=30) as response:
            return response.status,response.read().decode()
    except urllib.error.HTTPError as error:
        body=error.read().decode()
        error.close()
        return error.code,body


def profile(url: str, device: str, op: str, **fields: Any) -> dict[str, Any]:
    """A captain request, with its own change identifier unless one is given."""
    if op in ('buy','order','claim','style'):
        fields.setdefault('nonce',secrets.token_hex(16))
    return call(url,'/profile',dict(device=device,op=op,**fields))


def refused(url: str, device: str, op: str, **fields: Any) -> str:
    """The message of a captain request the host refuses."""
    try:
        profile(url,device,op,**fields)
    except urllib.error.HTTPError as error:
        message=json.loads(error.read())['error']
        error.close()
        return message
    raise AssertionError(f'accepted: {op}')


def captain(url: str, owned: dict[str, int] | None = None) -> str:
    """A linked captain with the first two starter decks, or with these cards."""
    catalog=call(url,'/catalog')
    cards: Counter = Counter()
    for deck in catalog['formats']['decks']:
        if deck['id'] in ('ST-01','ST-02'):
            cards[deck['leader']]=1
            cards.update(dict(deck['cards']))
    device=secrets.token_hex(32)
    profile(url,device,'enable',captain=dict(name='Reef',face='ST01-001',owned=owned or dict(cards)))
    return device


def database(home: Path) -> sqlite3.Connection:
    """The host database, read only, beside the running host."""
    return sqlite3.connect((home/'state'/'grandline.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)


def order_state(home: Path, key: str) -> str:
    """One order's state as the host keeps it."""
    with database(home) as db:
        row=db.execute('SELECT state FROM orders WHERE id=?',(key,)).fetchone()
    db.close()
    return row[0] if row else 'missing'


def wait(home: Path, key: str, state: str, seconds: float = 20) -> None:
    """Until the reconciler brings the order to this state."""
    end=time.monotonic()+seconds
    while order_state(home,key)!=state:
        if time.monotonic()>end:
            raise AssertionError(f'order {key} is {order_state(home,key)}, not {state}')
        time.sleep(.1)


def practice_reference(url: str) -> str:
    """The practice checkout in a payment page address."""
    return url.rsplit('/',1)[1]


def captain_record(url: str, device: str) -> dict[str, Any]:
    """The captain as the page reads it."""
    return profile(url,device,'read')['profile']['captain']


###############
# A stand-in for Stripe that checks what it is sent
###############

def stand_in() -> tuple[ThreadingHTTPServer, dict[str, Any]]:
    """Stripe's checkout and event calls on a loopback port, with the state a test changes and every request it refused."""
    state: dict[str, Any] = dict(sessions={},keys={},events=[],requests=[],charges={},creates=0,lose=0,fail=0,problems=[],
                                 lock=threading.Lock())

    def reply(handler: BaseHTTPRequestHandler, status: int, body: dict[str, Any]) -> None:
        """A JSON answer."""
        data=json.dumps(body).encode()
        handler.send_response(status)
        handler.send_header('Content-Type','application/json')
        handler.send_header('Content-Length',str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def checked(handler: BaseHTTPRequestHandler) -> str | None:
        """What is wrong with a request's headers, or None."""
        if handler.headers.get('Authorization') not in ('Bearer '+TEST_KEY,'Bearer '+LIVE_KEY):
            return 'authorization'
        if handler.headers.get('Stripe-Version')!=VERSION:
            return 'version'
        return None

    def create(handler: BaseHTTPRequestHandler, form: dict[str, str]) -> None:
        """POST /v1/checkout/sessions, replayed for a key already used, as Stripe does."""
        key=handler.headers.get('Idempotency-Key')
        need={'mode':'payment','payment_method_types[0]':'card','line_items[0][quantity]':'1','client_reference_id':key,
              'metadata[order]':key}
        wrong=[k for k,v in need.items() if form.get(k)!=v]+[k for k in ('success_url','cancel_url') if not form.get(k,'').startswith('http')]
        if not key or wrong or not form.get('line_items[0][price_data][unit_amount]','').isdigit():
            state['problems'].append(dict(form=form,wrong=wrong))
            return reply(handler,400,dict(error=dict(type='invalid_request_error',message='bad session')))
        if state['fail']:
            state['fail']-=1
            return reply(handler,500,dict(error=dict(type='api_error',message='unavailable')))
        if key not in state['keys']:
            state['creates']+=1
            sid=f"cs_test_{len(state['sessions'])+1:04d}"
            state['sessions'][sid]=dict(id=sid,object='checkout.session',url=f'https://checkout.example/{sid}',status='open',
                payment_status='unpaid',amount_total=int(form['line_items[0][price_data][unit_amount]']),
                currency=form['line_items[0][price_data][currency]'],client_reference_id=key,payment_intent=None,
                metadata={'order':key},success_url=form['success_url'])
            state['keys'][key]=sid
        if state['lose']:
            state['lose']-=1
            return reply(handler,500,dict(error=dict(type='api_error',message='the reply was lost')))
        return reply(handler,200,state['sessions'][state['keys'][key]])

    def expanded(session: dict[str, Any], query: str) -> dict[str, Any]:
        """A session read with its payment intent and that intent's charge, which the host must ask for."""
        if urllib.parse.parse_qs(query).get('expand[]')!=['payment_intent.latest_charge']:
            state['problems'].append(dict(lookup=query))
        payment=session['payment_intent']
        if not payment:
            return session
        charge=state['charges'].get(payment,{})
        return dict(session,payment_intent=dict(id=payment,object='payment_intent',latest_charge=dict(id='ch_'+payment[3:],
                    object='charge',refunded=charge.get('refunded',False),disputed=bool(charge.get('disputes')))))

    def answer(handler: BaseHTTPRequestHandler) -> None:
        """Every request: headers first, then the call."""
        size=int(handler.headers.get('Content-Length','0') or 0)
        raw=handler.rfile.read(size).decode() if size else ''
        form={k:v[0] for k,v in urllib.parse.parse_qs(raw).items()}
        parts=urllib.parse.urlsplit(handler.path)
        with state['lock']:
            state['requests'].append(dict(method=handler.command,path=parts.path,query=parts.query,form=form,
                                          headers=dict(handler.headers.items())))
            problem=checked(handler)
            if problem:
                state['problems'].append(problem)
                return reply(handler,401,dict(error=dict(type='invalid_request_error',message='Invalid API Key provided: '
                                                                                       +(handler.headers.get('Authorization') or '')[7:])))
            bits=parts.path.strip('/').split('/')
            if handler.command=='POST' and parts.path=='/v1/checkout/sessions':
                return create(handler,form)
            if bits[:3]==['v1','checkout','sessions'] and len(bits)>=4 and bits[3] in state['sessions']:
                session=state['sessions'][bits[3]]
                if handler.command=='POST' and bits[4:]==['expire'] and session['status']=='open':
                    session['status']='expired'
                if handler.command=='GET':
                    return reply(handler,200,expanded(session,parts.query))
                return reply(handler,200,session)
            if handler.command=='GET' and parts.path=='/v1/disputes':
                payment=urllib.parse.parse_qs(parts.query).get('payment_intent',[''])[0]
                found=[dict(id=f'dp_{n}',object='dispute',payment_intent=payment,status=s)
                       for n,s in enumerate(state['charges'].get(payment,{}).get('disputes',[]))]
                return reply(handler,200,dict(object='list',data=found,has_more=False))
            if handler.command=='GET' and parts.path=='/v1/events':
                query=urllib.parse.parse_qs(parts.query)
                after=int(query.get('created[gt]',['0'])[0])
                kinds=set(query.get('types[]',[]))
                found=[e for e in state['events'] if e['created']>after and e['type'] in kinds]
                return reply(handler,200,dict(object='list',data=sorted(found,key=lambda e:-e['created']),has_more=False))
            return reply(handler,404,dict(error=dict(type='invalid_request_error',message='no such route')))

    handler=type('StandIn',(BaseHTTPRequestHandler,),dict(do_GET=answer,do_POST=answer,log_message=lambda *a:None))
    server=ThreadingHTTPServer(('127.0.0.1',0),handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server,state


def pay(state: dict[str, Any], session: str, amount: int | None = None, currency: str | None = None) -> str:
    """The customer pays on Stripe's page, in full unless told otherwise; returns the payment."""
    with state['lock']:
        found=state['sessions'][session]
        found.update(status='complete',payment_status='paid',payment_intent='pi_'+session[8:],
                     amount_total=found['amount_total'] if amount is None else amount,currency=currency or found['currency'])
        return found['payment_intent']


def event(state: dict[str, Any], kind: str, payment: str, same_second: bool = False, **fields: Any) -> None:
    """A refund or dispute event, one second after the last or in the same second, with the charge changed to match."""
    with state['lock']:
        created=state['events'][-1]['created'] if same_second else max([int(time.time())]+[e['created']+1 for e in state['events']])
        thing=dict(payment_intent=payment,**fields)
        state['events'].append(dict(id=f"evt_{len(state['events'])}",type=kind,created=created,data=dict(object=thing)))
        charge=state['charges'].setdefault(payment,dict(refunded=False,disputes=[]))
        if kind=='charge.refunded' and fields.get('refunded'):
            charge['refunded']=True
        elif kind=='charge.dispute.created':
            charge['disputes'].append(fields.get('status','needs_response'))
        elif kind=='charge.dispute.closed':
            charge['disputes'][-1]=fields['status']


def session_of(state: dict[str, Any], order: str) -> str:
    """The Checkout Session made for an order."""
    with state['lock']:
        return state['keys'][order]


###############
# The practice desk
###############

def test_practice_order_double_click_paid_with_the_browser_closed_then_refunded() -> None:
    """One order for a double click, a repeated nonce and two devices at once; the reconciler delivers it with no page open."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home)
        try:
            device=captain(url)
            assert 'Payments are off' in refused(url,device,'order',item='sleeve:3')
            setting(home,'test')
            tablet=secrets.token_hex(32)
            profile(url,tablet,'link',code=profile(url,device,'pair')['code'])
            nonce=secrets.token_hex(16)
            jobs=[(device,nonce),(device,nonce),(device,secrets.token_hex(16)),(tablet,secrets.token_hex(16))]
            with concurrent.futures.ThreadPoolExecutor(4) as pool:
                replies=list(pool.map(lambda job:profile(url,job[0],'order',item='sleeve:3',nonce=job[1]),jobs))
            assert len({r['checkout'] for r in replies})==1, replies
            key=replies[0]['checkout']
            shown=replies[0]['order']
            assert (shown['state'],shown['amount'],shown['currency'],shown['mode'])==('waiting',STORE['cash']['style'],'usd','test')
            with database(home) as db:
                assert db.execute('SELECT count(*) FROM practice').fetchone()[0]==1
                assert db.execute('SELECT count(*) FROM orders').fetchone()[0]==1
            db.close()
            path='/practice/'+practice_reference(shown['url'])
            status,text=page(url,path)
            assert status==200 and 'TEST PAYMENTS' in text and 'Kraken sleeve' in text
            assert page(url,path,'pay')[0]==200
            wait(home,key,'delivered')
            assert 'sleeve:3' in captain_record(url,device)['styles']
            assert profile(url,device,'orders')['orders'][0]['state']=='delivered'
        finally:
            stop(proc)
        proc,url=start(home)
        try:
            time.sleep(1)
            assert captain_record(url,device)['styles']==['sleeve:3'], 'delivered once, whatever restarts'
            profile(url,device,'style',version=profile(url,device,'read')['profile']['appearance'],
                    captain=dict(name='Reef',face='ST01-001',sky=0,mat=0,sleeve=3))
            assert page(url,path,'refund')[0]==200
            wait(home,key,'refunded')
            back=captain_record(url,device)
            assert (back.get('styles'),back['sleeve'])==([],0), 'a refund takes the sleeve back and puts the first one on'
        finally:
            stop(proc)


def test_practice_decline_expire_and_the_desk_closed_off_and_live() -> None:
    """A declined card leaves the order open; an expired page gives nothing; off and live never reach the practice desk."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home)
        try:
            setting(home,'test')
            device=captain(url)
            before=captain_record(url,device)['owned']
            first=profile(url,device,'order',item='starter:ST-03')
            path='/practice/'+practice_reference(first['order']['url'])
            for _ in range(2):
                assert page(url,path,'decline')[0]==200
            time.sleep(1)
            assert order_state(home,first['checkout'])=='waiting'
            assert page(url,path,'expire')[0]==200
            wait(home,first['checkout'],'expired')
            assert captain_record(url,device)['owned']==before
            second=profile(url,device,'order',item='mat:4')
            other='/practice/'+practice_reference(second['order']['url'])
            for mode in ('off','live'):
                setting(home,mode)
                assert page(url,other)[0]==404
                assert page(url,other,'pay')[0]==404
            wait(home,second['checkout'],'expired')
            assert 'styles' not in captain_record(url,device) or not captain_record(url,device)['styles']
        finally:
            stop(proc)


def test_host_killed_after_paying_and_before_delivery() -> None:
    """The payment happened; the host died before it delivered. The next start delivers, once."""
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,poll=3600)
        try:
            setting(home,'test')
            device=captain(url)
            catalog=call(url,'/catalog')
            deck=next(d for d in catalog['formats']['decks'] if d['id']=='ST-03')
            made=profile(url,device,'order',item='starter:ST-03')
            assert page(url,'/practice/'+practice_reference(made['order']['url']),'pay')[0]==200
        finally:
            stop(proc,kill=True)
        assert order_state(home,made['checkout'])=='waiting'
        for _ in range(2):
            proc,url=start(home)
            try:
                wait(home,made['checkout'],'delivered')
                owned=captain_record(url,device)['owned']
                assert owned[deck['leader']]==1 and all(owned[n]==q for n,q in deck['cards'])
            finally:
                stop(proc)


###############
# Stripe Checkout, played by the stand-in
###############

def test_stripe_session_is_made_as_the_host_decides_and_the_key_never_shows() -> None:
    """The host sets the price; the order id is the client reference, the metadata and the idempotency key; nothing shows the key."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            made=profile(url,device,'order',item='sleeve:4',amount=1,currency='eur')
            key=made['checkout']
            assert made['order']['url']=='https://checkout.example/'+session_of(state,key)
            create=[r for r in state['requests'] if r['method']=='POST'][0]
            assert create['headers']['Idempotency-Key']==key and create['headers']['Stripe-Version']==VERSION
            assert create['form']['line_items[0][price_data][unit_amount]']==str(STORE['cash']['style'])
            assert create['form']['line_items[0][price_data][currency]']=='usd'
            assert create['form']['line_items[0][price_data][product_data][name]']=='Lantern sleeve'
            assert create['form']['success_url']==f'{url}/payment/{key}'
            pay(state,session_of(state,key))
            wait(home,key,'delivered')
            status,text=page(url,f'/payment/{key}')
            assert status==200 and 'in your collection' in text
            seen=[call(url,p) for p in ('/catalog',)]+[profile(url,device,'orders'),profile(url,device,'read')]
            pages=json.dumps(seen)+text+page(url,'/')[1]
        finally:
            stop(proc)
        stored=b''.join(p.read_bytes() for p in (home/'state').glob('grandline.sqlite3*'))
        for secret in (TEST_KEY,TEST_KEY[8:]):
            assert secret.encode() not in stored and secret not in (home/'host.log').read_text() and secret not in pages
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_stripe_lost_reply_and_host_killed_before_sending() -> None:
    """A reply lost after Stripe made the session, and a host killed before it reached Stripe: one session each, after restarts."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,poll=3600,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            state['lose']=1
            lost=profile(url,device,'order',item='sleeve:5')
            assert 'reply was lost' in lost['paymentError'] and lost['order']['state']=='created'
        finally:
            stop(proc,kill=True)
        proc,url=start(home,poll=3600,api='http://127.0.0.1:9')
        try:
            unsent=profile(url,device,'order',item='mat:3')
            assert unsent['paymentError']=='Stripe could not be reached.' and unsent['order']['state']=='created'
        finally:
            stop(proc,kill=True)
        assert state['creates']==1
        proc,url=start(home,api=api)
        try:
            wait(home,lost['checkout'],'waiting')
            wait(home,unsent['checkout'],'waiting')
            assert state['creates']==2, 'the lost reply was replayed, not made again'
            assert {o['state'] for o in profile(url,device,'orders')['orders']}=={'waiting'}
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_stripe_wrong_amount_expiry_and_disputes() -> None:
    """A payment in the wrong amount or currency is held, not delivered; an expired page gives nothing; disputes won and lost."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            short=profile(url,device,'order',item='sleeve:3')['checkout']
            pay(state,session_of(state,short),amount=STORE['cash']['style']-1)
            wait(home,short,'review')
            other=profile(url,device,'order',item='sleeve:4')['checkout']
            pay(state,session_of(state,other),currency='eur')
            wait(home,other,'review')
            lapsed=profile(url,device,'order',item='sleeve:5')['checkout']
            state['sessions'][session_of(state,lapsed)]['status']='expired'
            wait(home,lapsed,'expired')
            assert not captain_record(url,device).get('styles')
            won=profile(url,device,'order',item='mat:3')['checkout']
            lost=profile(url,device,'order',item='mat:4')['checkout']
            payments={k:pay(state,session_of(state,k)) for k in (won,lost)}
            wait(home,won,'delivered')
            wait(home,lost,'delivered')
            for k in (won,lost):
                event(state,'charge.dispute.created',payments[k],status='needs_response')
            wait(home,won,'disputed')
            wait(home,lost,'disputed')
            assert set(captain_record(url,device)['styles'])=={'mat:3','mat:4'}, 'goods stay while a dispute is open'
            event(state,'charge.dispute.closed',payments[won],status='won')
            event(state,'charge.dispute.closed',payments[lost],status='lost')
            wait(home,won,'delivered')
            wait(home,lost,'refunded')
            assert captain_record(url,device)['styles']==['mat:3']
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()


def test_refund_takes_back_only_what_the_order_gave() -> None:
    """A starter deck bought by a captain who already had some of its cards: the refund leaves those, and takes its Berries."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            catalog=call(url,'/catalog')
            deck=next(d for d in catalog['formats']['decks'] if d['id']=='ST-03')
            (a,_),(b,_)=deck['cards'][0],deck['cards'][1]
            had={a:2,b:4,'ST01-001':1}
            device=captain(url,had)
            key=profile(url,device,'order',item='starter:ST-03')['checkout']
            paid=pay(state,session_of(state,key))
            wait(home,key,'delivered')
            mine=captain_record(url,device)
            assert (mine['owned'][a],mine['owned'][b],mine['owned'][deck['leader']])==(4,4,1)
            converted=mine['berries']
            assert converted>0, 'copies past the limit became Berries'
            event(state,'charge.refunded',paid,refunded=True)
            wait(home,key,'refunded')
            mine=captain_record(url,device)
            assert mine['owned']==had and mine['berries']==0 and 'ST-03' not in mine.get('bought',{})
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()


def test_a_key_for_the_wrong_mode_is_refused_and_errors_never_name_a_key() -> None:
    """A live key with the host set to test, or a test key set to live, never reaches Stripe; Stripe's own errors are scrubbed."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    for mode,key in (('test',LIVE_KEY),('live',TEST_KEY)):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder)
            proc,url=start(home,api=api,key=key)
            try:
                setting(home,mode,'stripe')
                device=captain(url)
                made=profile(url,device,'order',item='sleeve:3')
                assert made['paymentError']==(f"The payment key is for {'live' if mode=='test' else 'test'} mode and the host is set to {mode}.")
            finally:
                stop(proc)
    assert state['requests']==[]
    unknown='sk_test_'+'0000UnknownKeyFromNowhere'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api,key=unknown)
        try:
            setting(home,'test','stripe')
            made=profile(url,captain(url),'order',item='sleeve:3')
            assert made['paymentError'].startswith('Stripe refused the request (401)') and unknown not in made['paymentError']
            time.sleep(1)
        finally:
            stop(proc)
        assert unknown not in (home/'host.log').read_text()
    server.shutdown()
    server.server_close()


###############
# Money paths found in review: each one once failed against a real host
###############

def gift(home: Path, amount: int) -> None:
    """Berries for every captain, written while the host is stopped."""
    with sqlite3.connect(home/'state'/'grandline.sqlite3') as db:
        for (owner,) in db.execute('SELECT id FROM captains').fetchall():
            db.execute('INSERT INTO ledger(captain,source,amount,at) VALUES(?,?,?,0)',(owner,'test-gift:'+owner,amount))
    db.close()


def note_of(home: Path, key: str) -> str:
    """The note an order shows."""
    with database(home) as db:
        row=db.execute('SELECT note FROM orders WHERE id=?',(key,)).fetchone()
    db.close()
    return row[0] if row else ''


def test_refunded_before_delivery_gives_nothing() -> None:
    """Paid and refunded before the host saw it paid, with the refund event read first: refunded, nothing given."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            key=profile(url,device,'order',item='sleeve:4')['checkout']
            sid=session_of(state,key)
            with state['lock']:
                hidden=state['sessions'].pop(sid)  # the lookup fails for a while; events still answer
                hidden.update(status='complete',payment_status='paid',payment_intent='pi_late')
            event(state,'charge.refunded','pi_late',refunded=True)
            time.sleep(1.5)
            with state['lock']:
                state['sessions'][sid]=hidden
            wait(home,key,'refunded')
            assert not captain_record(url,device).get('styles') and 'Nothing was given' in note_of(home,key)
        finally:
            stop(proc)
        proc,url=start(home,poll=3600)
        try:
            setting(home,'test')
            made=profile(url,device,'order',item='sleeve:5')
            path='/practice/'+practice_reference(made['order']['url'])
            assert page(url,path,'pay')[0]==200 and page(url,path,'refund')[0]==200
        finally:
            stop(proc)
        proc,url=start(home)
        try:
            wait(home,made['checkout'],'refunded')
            assert not captain_record(url,device).get('styles')
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_refunds_in_one_second_and_a_dispute_read_again() -> None:
    """Two refunds in the same second both count; events read again never undo a won dispute or a refund."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            keys=[profile(url,device,'order',item=i)['checkout'] for i in ('sleeve:3','sleeve:4','mat:3')]
            paid=[pay(state,session_of(state,k)) for k in keys]
            for k in keys:
                wait(home,k,'delivered')
            event(state,'charge.refunded',paid[0],refunded=True)
            wait(home,keys[0],'refunded')
            event(state,'charge.refunded',paid[1],same_second=True,refunded=True)
            wait(home,keys[1],'refunded')
            event(state,'charge.dispute.created',paid[2],status='needs_response')
            wait(home,keys[2],'disputed')
            event(state,'charge.dispute.closed',paid[2],status='won')
            wait(home,keys[2],'delivered')
            time.sleep(2)
            assert [order_state(home,k) for k in keys]==['refunded','refunded','delivered']
            assert captain_record(url,device)['styles']==['mat:3']
            reads=[r['query'] for r in state['requests'] if r['path']=='/v1/events']
            assert len(reads)>3 and all('created%5Bgt%5D=' in q for q in reads)
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_paid_for_what_berries_already_bought() -> None:
    """A Berries purchase closes the open checkout for the same item; a payment that lands anyway is held and gives nothing."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            device=captain(url)
        finally:
            stop(proc)
        gift(home,STORE['starter']['price']+STORE['styles']['price'])
        proc,url=start(home,api=api,poll=3600)
        try:
            setting(home,'test','stripe')
            style=profile(url,device,'order',item='sleeve:3')['checkout']
            deck=profile(url,device,'order',item='starter:ST-03')['checkout']
            pay(state,session_of(state,deck))
            profile(url,device,'buy',item='starter:ST-03')
            wait(home,deck,'review')
            assert 'Nothing was given' in note_of(home,deck)
            mine=captain_record(url,device)
            profile(url,device,'buy',item='sleeve:3')
            wait(home,style,'expired')
            assert state['sessions'][session_of(state,style)]['status']=='expired', 'the checkout was closed at Stripe'
            assert 'Berries' in note_of(home,style)
            pay(state,session_of(state,style))
            time.sleep(1)
            after=captain_record(url,device)
            assert (after['owned'],after['berries'])==(mine['owned'],mine['berries']-STORE['styles']['price']), 'the held payment gave nothing'
            assert after['styles']==['sleeve:3'] and order_state(home,style)=='expired'
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_held_orders_refunded_at_the_provider_end_refunded() -> None:
    """A payment held for review, and one made after its captain was deleted, end refunded once the provider refunds them."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            held=profile(url,device,'order',item='sleeve:3')['checkout']
            short=pay(state,session_of(state,held),amount=100)
            wait(home,held,'review')
            event(state,'charge.refunded',short,refunded=True)
            wait(home,held,'refunded')
            gone=captain(url)
            orphan=profile(url,gone,'order',item='sleeve:4')['checkout']
            profile(url,gone,'delete',confirm=profile(url,gone,'read')['owner'])
            late=pay(state,session_of(state,orphan))
            wait(home,orphan,'unclaimed')
            event(state,'charge.refunded',late,refunded=True)
            wait(home,orphan,'refunded')
            assert not captain_record(url,device).get('styles')
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_a_new_desk_or_mode_starts_its_own_order() -> None:
    """After the desk or mode changes, buying again starts a new order; a test order left behind expires, a live one waits."""
    server,state=stand_in()
    api=f'http://127.0.0.1:{server.server_port}'
    with tempfile.TemporaryDirectory() as folder:
        home=Path(folder)
        proc,url=start(home,api=api)
        try:
            setting(home,'test','stripe')
            device=captain(url)
            first=profile(url,device,'order',item='sleeve:3')['checkout']
            setting(home,'test','practice')
            again=profile(url,device,'order',item='sleeve:3')
            assert again['checkout']!=first and '/practice/' in again['order']['url']
            wait(home,first,'expired')
        finally:
            stop(proc)
        proc,url=start(home,api=api,key=LIVE_KEY)
        try:
            setting(home,'live','stripe')
            live=profile(url,device,'order',item='mat:3')['checkout']
            setting(home,'test','practice')
            other=profile(url,device,'order',item='mat:3')['checkout']
            assert other!=live
            time.sleep(1.5)
            assert order_state(home,live)=='waiting', 'a live order may be paid: it never expires because the setting moved'
            setting(home,'live','stripe')
            pay(state,session_of(state,live))
            wait(home,live,'delivered')
            wait(home,other,'expired')
            assert 'mat:3' in captain_record(url,device)['styles']
        finally:
            stop(proc)
    server.shutdown()
    server.server_close()
    assert state['problems']==[], state['problems']


def test_pages_opened_from_the_mac_window_point_back_to_the_app() -> None:
    """The Mac window opens payment pages in the Mac's browser, where a link back would start a second Grandline."""
    sys.path.insert(0,str(BROWSER))
    import payments
    db=sqlite3.connect(':memory:')
    payments.setup(db)
    opened=payments.practice_begin(db,dict(id='o1',amount=199,currency='usd',name='Kraken sleeve',origin='http://127.0.0.1:1'))
    window=payments.practice_page(db,opened['reference'],True)
    plain=payments.practice_page(db,opened['reference'])
    db.close()
    assert 'go back to the Grandline app' in window and '/#orders' not in window
    assert '/#orders' in plain and 'go back to the Grandline app' not in plain


###############
# What money can buy
###############

def test_only_starters_styles_and_configured_bundles_are_sold_for_money() -> None:
    """The shipped catalog sells only Pearl bundles for money; a direct price for a starter deck or a style comes back from the catalog alone."""
    sys.path.insert(0,str(BROWSER))
    import payments
    starters={'ST-03':'The Seven Warlords of the Sea'}
    assert payments.product(STORE,starters,'starter:ST-03')['amount']==STORE['cash']['starter']
    assert payments.product(STORE,starters,'mat:5')['name']=='Starboard playmat'
    for item in ('pack:OP-01','pack:promo','sleeve:0','bundle:chest','starter:ST-99',None):
        try:
            payments.product(STORE,starters,item)
        except ValueError:
            continue
        raise AssertionError(f'{item} was sold for money')
    for item in ('starter:ST-03','mat:5','sleeve:3'):
        try:
            payments.product(SHIPPED,starters,item)
        except ValueError:
            continue
        raise AssertionError(f'{item} has a direct price in the shipped catalog')
    bundles=[payments.product(SHIPPED,starters,'bundle:'+b['id']) for b in SHIPPED['cash']['bundles']]
    assert [(b['pearls'],b['amount'],b['name']) for b in bundles]==[(500,499,'500 Pearls'),(1000,999,'1,000 Pearls'),
                                                                  (2000,1999,'2,000 Pearls'),(5000,4999,'5,000 Pearls')]
    assert all('berries' not in b for b in bundles), 'money never buys Berries'


CASES=(test_practice_order_double_click_paid_with_the_browser_closed_then_refunded,
       test_practice_decline_expire_and_the_desk_closed_off_and_live,test_host_killed_after_paying_and_before_delivery,
       test_stripe_session_is_made_as_the_host_decides_and_the_key_never_shows,test_stripe_lost_reply_and_host_killed_before_sending,
       test_stripe_wrong_amount_expiry_and_disputes,test_refund_takes_back_only_what_the_order_gave,
       test_a_key_for_the_wrong_mode_is_refused_and_errors_never_name_a_key,test_refunded_before_delivery_gives_nothing,
       test_refunds_in_one_second_and_a_dispute_read_again,test_paid_for_what_berries_already_bought,
       test_held_orders_refunded_at_the_provider_end_refunded,test_a_new_desk_or_mode_starts_its_own_order,
       test_pages_opened_from_the_mac_window_point_back_to_the_app,test_only_starters_styles_and_configured_bundles_are_sold_for_money)


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """The cases above, for unittest discovery."""
    return unittest.TestSuite(map(unittest.FunctionTestCase,CASES))
