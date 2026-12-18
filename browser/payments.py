"""Payment desks for the store: a practice desk for trying the store and for tests, and Stripe Checkout.
A desk only reports what the provider says; the host decides what is sold, for how much, and what is delivered."""

###############
# Imports and constants
###############

import html
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

MODES=('off','test','live')
PROVIDERS=('practice','stripe')
STRIPE_API='https://api.stripe.com'
STRIPE_VERSION='2026-11-18.endive'                       # pinned; changing it is a reviewed change
KEYCHAIN='dev.grandline.payments'                        # macOS Keychain service name of the host Mac
TIMEOUT=10                                               # seconds for one call to Stripe
SECRET=re.compile(r'(?:sk|rk)_(?:test|live)_[0-9A-Za-z]+')
CHANGES=('charge.refunded','charge.dispute.created','charge.dispute.closed')
OVERLAP=300                                              # seconds of events read again before the cursor; each is handled once
CLOSED_DISPUTES=('won','lost','warning_closed','prevented')
PRACTICE="""
  CREATE TABLE IF NOT EXISTS practice (reference TEXT PRIMARY KEY, ord TEXT NOT NULL, amount INTEGER NOT NULL,
      currency TEXT NOT NULL, name TEXT NOT NULL, state TEXT NOT NULL, payment TEXT, declined INTEGER NOT NULL DEFAULT 0,
      created REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS practice_events (id INTEGER PRIMARY KEY, payment TEXT NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL);
"""
ACTIONS={'open':('pay','decline','expire'),'paid':('refund','dispute'),'disputed':('win','lose'),'expired':(),'refunded':()}


###############
# Prices
###############

def product(store: dict[str, Any], starters: dict[str, str], item: Any) -> dict[str, Any]:
    """What an item costs in money, from store.json: a Pearl bundle, or a starter deck or style with a direct price. Packs never."""
    cash=store['cash']
    kind,_,key=item.partition(':') if isinstance(item,str) else ('','','')
    # A direct price of null, as the shipped catalog has, sells nothing; a number brings the item back with no new code.
    if kind=='starter' and key in starters and cash.get('starter') is not None:
        return dict(item=item,name=f'{key} {starters[key]}',amount=cash['starter'],currency=cash['currency'])
    styles=store['styles']
    if (kind in ('sleeve','mat') and key.isdigit() and styles['free']<=int(key)<len(styles[kind]) and cash.get('style') is not None):
        return dict(item=item,name=styles[kind][int(key)]+(' sleeve' if kind=='sleeve' else ' playmat'),
                    amount=cash['style'],currency=cash['currency'])
    bundle=next((b for b in cash.get('bundles',[]) if kind=='bundle' and b['id']==key),None)
    if bundle:
        return dict(item=item,name=f"{bundle['pearls']:,} {store['pearls']['name']}",amount=bundle['amount'],
                    currency=cash['currency'],pearls=bundle['pearls'])
    raise ValueError('That is not sold for money.')


###############
# The practice desk: no money, reachable only in test mode
###############

def setup(db: sqlite3.Connection) -> None:
    """The practice desk's tables. Run once when the host opens its database, never inside a transaction."""
    db.executescript(PRACTICE)


def practice_begin(db: sqlite3.Connection, order: dict[str, Any]) -> dict[str, str]:
    """A practice checkout for one order. The same order always gets the same checkout."""
    row=db.execute('SELECT reference FROM practice WHERE ord=?',(order['id'],)).fetchone()
    reference=row[0] if row else 'pr_'+secrets.token_hex(12)
    if not row:
        db.execute('INSERT INTO practice(reference,ord,amount,currency,name,state,created) VALUES(?,?,?,?,?,?,?)',
                   (reference,order['id'],order['amount'],order['currency'],order['name'],'open',time.time()))
    return dict(reference=reference,url=f"{order['origin']}/practice/{reference}")


def practice_look(db: sqlite3.Connection, reference: str) -> dict[str, Any]:
    """The practice checkout as a provider reports it: open, paid, refunded, disputed or expired, with its amount."""
    row=db.execute('SELECT state,amount,currency,payment FROM practice WHERE reference=?',(reference,)).fetchone()
    if not row:
        return dict(state='expired',amount=0,currency='',payment=None)
    return dict(state=row[0],amount=row[1],currency=row[2],payment=row[3])


def practice_changes(db: sqlite3.Connection, since: str) -> tuple[list[dict[str, str]], str]:
    """Refunds and disputes after a cursor, oldest first, each with its own id, and the next cursor."""
    rows=db.execute('SELECT id,payment,kind FROM practice_events WHERE id>? ORDER BY id',(int(since or 0),)).fetchall()
    return [dict(id=f'practice:{n}',kind=kind,payment=payment) for n,payment,kind in rows],str(rows[-1][0] if rows else since or 0)


def practice_cancel(db: sqlite3.Connection, reference: str) -> None:
    """Close a practice checkout nobody paid."""
    db.execute("UPDATE practice SET state='expired' WHERE reference=? AND state='open'",(reference,))


def practice_act(db: sqlite3.Connection, reference: str, action: str) -> None:
    """One button on the practice page: pay, decline or expire a checkout; refund, dispute, win or lose a payment."""
    row=db.execute('SELECT state,payment FROM practice WHERE reference=?',(reference,)).fetchone()
    if not row or action not in ACTIONS[row[0]]:
        raise ValueError('That is not possible for this checkout.')
    payment=row[1]
    if action=='pay':
        db.execute("UPDATE practice SET state='paid',payment=? WHERE reference=?",('pi_practice_'+secrets.token_hex(8),reference))
    elif action=='decline':
        db.execute('UPDATE practice SET declined=declined+1 WHERE reference=?',(reference,))
    elif action=='expire':
        db.execute("UPDATE practice SET state='expired' WHERE reference=?",(reference,))
    else:
        after={'refund':'refunded','dispute':'disputed','win':'paid','lose':'refunded'}[action]
        kind={'refund':'refund','dispute':'dispute','win':'won','lose':'lost'}[action]
        db.execute('UPDATE practice SET state=? WHERE reference=?',(after,reference))
        db.execute('INSERT INTO practice_events(payment,kind,at) VALUES(?,?,?)',(payment,kind,time.time()))


def practice_page(db: sqlite3.Connection, reference: str, window: bool = False) -> str:
    """The practice checkout page: what is bought, for how much, and a button for each thing that can happen next."""
    row=db.execute('SELECT name,amount,currency,state,declined,ord FROM practice WHERE reference=?',(reference,)).fetchone()
    if not row:
        raise ValueError('No such practice checkout.')
    name,amount,currency,state,declined,order=row
    look='font:600 15px system-ui;padding:11px 17px;margin:0 8px 8px 0;border-radius:7px;border:1px solid #7595aa70;background:#102c40;color:#eff4ed'
    gold='font:600 15px system-ui;padding:11px 17px;margin:0 8px 8px 0;border-radius:7px;border:1px solid #ffe2ad;background:#f3cc86;color:#281908'
    buttons=''.join(f'<button name="action" value="{a}" style="{gold if a=="pay" else look}">{a.capitalize()}</button>'
                    for a in ACTIONS[state])
    note={'open':'Declined '+str(declined)+' time'+('' if declined==1 else 's')+'.' if declined else 'Waiting for payment.',
          'paid':'Paid. Grandline delivers it within a few seconds.','disputed':'The payment is disputed.',
          'expired':'This checkout has expired. Nothing was charged.','refunded':'Refunded. Grandline takes back what this order gave.'}[state]
    return ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Practice payment</title><body style="font:16px system-ui;background:#071725;color:#eff4ed;'
            'max-width:520px;margin:40px auto;padding:0 20px"><p style="color:#f3cc86;font-weight:700;letter-spacing:.1em">'
            'TEST PAYMENTS · NO MONEY MOVES</p><h1 style="font:500 29px Georgia">'+html.escape(name)+'</h1>'
            f'<p>{amount/100:.2f} {html.escape(currency.upper())} · order {html.escape(order)}</p><p>{note}</p>'
            f'<form method="post" action="/practice/{html.escape(reference)}">{buttons}</form>'
            +back(window)+'</body>')


def back(window: bool) -> str:
    """The way back from a payment page. In the Mac's browser a link would open a second Grandline with no captain."""
    if window:
        return '<p>You can close this page and go back to the Grandline app.</p>'
    return '<p><a style="color:#f3cc86" href="/#orders">Back to Grandline</a></p>'


def practice(db: sqlite3.Connection) -> dict[str, Any]:
    """The practice desk over the host database. Called with the host lock held."""
    return dict(local=True,begin=lambda order:practice_begin(db,order),look=lambda ref:practice_look(db,ref),
                changes=lambda since:practice_changes(db,since),cancel=lambda ref:practice_cancel(db,ref))


###############
# Stripe Checkout
###############

def stripe_base() -> str:
    """Stripe's address, or a stand-in on this machine for tests. Nothing else may receive the key."""
    base=os.environ.get('GRANDLINE_STRIPE_API','')
    parts=urllib.parse.urlsplit(base)
    try:
        local=parts.scheme in ('http','https') and (parts.hostname=='localhost' or ipaddress.ip_address(parts.hostname or '').is_loopback)
    except ValueError:
        local=False
    return base.rstrip('/') if local else STRIPE_API


def stripe_key(mode: str) -> str:
    """The restricted key from the host Mac's Keychain, read only when a call needs it. A key for the other mode is refused."""
    try:
        done=subprocess.run(['security','find-generic-password','-s',KEYCHAIN,'-w'],capture_output=True,text=True,timeout=10)
    except (OSError,subprocess.TimeoutExpired) as error:
        raise RuntimeError('The Keychain could not be read.') from error
    key=done.stdout.strip()
    if done.returncode or not SECRET.fullmatch(key):
        raise RuntimeError(f'No payment key in the Keychain under {KEYCHAIN}.')
    if ('_live_' in key)!=(mode=='live'):
        raise RuntimeError(f"The payment key is for {'live' if '_live_' in key else 'test'} mode and the host is set to {mode}.")
    return key


def scrub(text: str) -> str:
    """Text with anything shaped like a key removed, for messages and logs."""
    return SECRET.sub('[key]',text)[:300]


def stripe_call(mode: str, method: str, path: str, form: dict[str, str] | None = None,
                idempotency: str | None = None) -> dict[str, Any]:
    """One Stripe API call with the pinned version and a timeout. Errors name the status, never the key."""
    key=stripe_key(mode)
    headers={'Authorization':'Bearer '+key,'Stripe-Version':STRIPE_VERSION}
    data=None
    if form is not None:
        data=urllib.parse.urlencode(form).encode()
        headers['Content-Type']='application/x-www-form-urlencoded'
    if idempotency:
        headers['Idempotency-Key']=idempotency
    request=urllib.request.Request(stripe_base()+path,data=data,headers=headers,method=method)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request,timeout=TIMEOUT) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            detail=json.loads(error.read()).get('error',{})
        except ValueError:
            detail={}
        error.close()
        raise RuntimeError(scrub(f"Stripe refused the request ({error.code}): {detail.get('message') or detail.get('type') or 'no detail'}")) from None
    except (urllib.error.URLError,TimeoutError,OSError):
        raise RuntimeError('Stripe could not be reached.') from None


def stripe_begin(mode: str, order: dict[str, Any]) -> dict[str, str]:
    """A hosted Checkout Session for one order: one card payment at the price the host set. The order id is the idempotency key."""
    back=f"{order['origin']}/payment/{order['id']}"
    form={'mode':'payment','payment_method_types[0]':'card','line_items[0][quantity]':'1',
          'line_items[0][price_data][currency]':order['currency'],'line_items[0][price_data][unit_amount]':str(order['amount']),
          'line_items[0][price_data][product_data][name]':order['name'],'client_reference_id':order['id'],
          'metadata[order]':order['id'],'success_url':back,'cancel_url':back}
    session=stripe_call(mode,'POST','/v1/checkout/sessions',form,idempotency=order['id'])
    return dict(reference=session['id'],url=session['url'])


def stripe_look(mode: str, reference: str) -> dict[str, Any]:
    """A Checkout Session as open, paid, refunded, disputed or expired, with the amount and currency Stripe took."""
    query=urllib.parse.urlencode({'expand[]':'payment_intent.latest_charge'})
    session=stripe_call(mode,'GET','/v1/checkout/sessions/'+urllib.parse.quote(reference,safe='')+'?'+query)
    paid=session.get('status')=='complete' and session.get('payment_status')=='paid'
    state='paid' if paid else 'expired' if session.get('status')=='expired' else 'open'
    intent=session.get('payment_intent')
    payment=intent.get('id') if isinstance(intent,dict) else intent
    charge=intent.get('latest_charge') if isinstance(intent,dict) else None
    if paid and isinstance(charge,dict):
        # A full refund, or a dispute lost or still open, is read here too: its event may have come before this lookup.
        if charge.get('refunded'):
            state='refunded'
        elif charge.get('disputed'):
            listed=stripe_call(mode,'GET','/v1/disputes?'+urllib.parse.urlencode({'payment_intent':payment,'limit':'100'}))
            statuses=[d.get('status') for d in listed.get('data',[])]
            state='refunded' if 'lost' in statuses else 'disputed' if any(s not in CLOSED_DISPUTES for s in statuses) else 'paid'
    return dict(state=state,amount=session.get('amount_total'),currency=session.get('currency'),payment=payment)


def stripe_change(event: dict[str, Any]) -> dict[str, str] | None:
    """A refund or a dispute from one Stripe event, by its payment."""
    thing=event['data']['object']
    payment=thing.get('payment_intent')
    if event['type']=='charge.refunded' and thing.get('refunded'):
        return dict(id=event['id'],kind='refund',payment=payment)
    if event['type']=='charge.dispute.created':
        return dict(id=event['id'],kind='dispute',payment=payment)
    if event['type']=='charge.dispute.closed' and thing.get('status') in ('won','lost'):
        return dict(id=event['id'],kind=thing['status'],payment=payment)
    return None


def stripe_changes(mode: str, since: str) -> tuple[list[dict[str, str]], str]:
    """Refunds and disputes from a little before a point in time, oldest first, with the next point."""
    # Events of the same second as the cursor may arrive after it was read, so the last minutes are read again.
    query=[('types[]',t) for t in CHANGES]+[('created[gt]',str(max(0,int(since or 0)-OVERLAP))),('limit','100')]
    events: list[dict[str, Any]] = []
    for _ in range(10):
        page=stripe_call(mode,'GET','/v1/events?'+urllib.parse.urlencode(query))
        events+=page.get('data',[])
        if not page.get('has_more') or not page.get('data'):
            break
        query=[q for q in query if q[0]!='starting_after']+[('starting_after',page['data'][-1]['id'])]
    events.reverse()
    events.sort(key=lambda e:e['created'])
    found=[change for change in map(stripe_change,events) if change and change['payment']]
    return found,str(max([int(since or 0)]+[e['created'] for e in events]))


def stripe_cancel(mode: str, reference: str) -> None:
    """Expire a Checkout Session that is no longer wanted."""
    stripe_call(mode,'POST',f"/v1/checkout/sessions/{urllib.parse.quote(reference,safe='')}/expire",{})


def stripe(mode: str) -> dict[str, Any]:
    """The Stripe desk for one mode. The key is read on every call and never kept."""
    return dict(local=False,begin=lambda order:stripe_begin(mode,order),look=lambda ref:stripe_look(mode,ref),
                changes=lambda since:stripe_changes(mode,since),cancel=lambda ref:stripe_cancel(mode,ref))


###############
# Which desk
###############

def desk(db: sqlite3.Connection, setting: dict[str, str], provider: str, mode: str) -> dict[str, Any] | None:
    """The desk for an order made with this provider in this mode, if the host's setting still allows it."""
    # The practice desk exists only while the host is set to test with practice; nothing reaches it in live or off.
    if setting['mode']=='off' or mode!=setting['mode']:
        return None
    if provider=='practice':
        return practice(db) if mode=='test' and setting['provider']=='practice' else None
    if provider=='stripe':
        return stripe(mode) if setting['provider']=='stripe' else None
    return None
