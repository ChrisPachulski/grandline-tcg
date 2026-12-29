"""Opt-in private captain profiles. No external identity service or directory."""
import hashlib
import importlib
import json
import re
import secrets
import time
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any, Literal, cast, overload

if __package__:
    from . import conduct, formats, friends, pools, trial
else:
    import conduct, formats, friends, pools, trial
try:
    payments: Any = importlib.import_module(f'{__package__}.payments' if __package__ else 'payments')
except ImportError:  # a packaged app that does not list payments.py sells for Berries only
    payments=None

PACKS=(('Sunrise','Red','Yellow'),('Deep sea','Blue','Purple'),('Wild tide','Green','Black'))
DAY=re.compile('[0-9]{4}-[0-9]{2}-[0-9]{2}')
STORE=formats.STORE
CURRENCIES=('berries','pearls')  # Berries are earned by playing, Pearls bought with money; the ledger never mixes them
STYLES=('pressure','control','guard')
LEVELS=('deckhand','sailor','mate','rookie','fast','full','admiral')
COURSE_MARKS=formats.COURSE_MARKS
BROUGHT_PACKS=10                 # free packs a new captain may bring; more are dropped, not refused


def device_hash(value):
    friends.tag(value)  # validate before decoding
    return hashlib.sha256(bytes.fromhex(value)).hexdigest()


def starter_collection(table: Any) -> dict[str, int]:
    """What a new browser captain owns: every card of both starter decks."""
    owned={}
    for d in table.starters:
        owned[d['leader']]=1
        owned.update(dict(d['cards']))
    return owned


def whole(value: Any, low: int, high: int) -> bool:
    """An integer, not a bool, from low to high."""
    return type(value) is int and low<=value<=high


def text(value: Any, limit: int) -> bool:
    """A non-empty string of at most limit characters."""
    return isinstance(value,str) and 0<len(value)<=limit


def opens(day: str) -> date:
    """The day a collectible set opens to everyone: one collecting period after this host first had it."""
    return date.fromisoformat(day)+timedelta(days=STORE['collectDays'])


def bounty(key: str) -> int:
    """Berries for a claimed bounty, by its kind: daily, weekly, monthly or once."""
    kind=key.split('-',1)[0]
    return STORE['bounty'][kind if kind in ('day','week','month') else 'once']


def roll(rng: secrets.SystemRandom, odds: dict[str, float]) -> str:
    """One rarity drawn by the slot's odds."""
    point=rng.random()*sum(odds.values())
    for rarity,weight in odds.items():
        point-=weight
        if point<0:
            return rarity
    return rarity


def faced(settings: dict[str, Any]) -> dict[str, str]:
    """The rival captain and level of a Bot Match, for its result; nothing for any other match."""
    if settings.get('mode','bot')!='bot' or settings.get('level') not in LEVELS:
        return {}
    return dict(level=settings['level'],**({'style':settings['style']} if settings.get('style') in STYLES else {}))


def ruled(draft: dict[str, Any]) -> dict[str, int]:
    """The rules a draft was dealt under, kept with it so it always replays the same; nothing for one saved before drafts had them."""
    return {} if draft.get('rules') is None else dict(rules=draft['rules'])


def named(currency: str) -> str:
    """A currency's name as players read it, from store.json."""
    return STORE['pearls']['name'] if currency=='pearls' else STORE['currency']


def limit(card: dict[str, Any]) -> int:
    """How many copies of a card a captain keeps: what a deck can hold, 1 for a Leader."""
    return 1 if card['category']=='leader' else 50 if card.get('copy_limit') is None else card['copy_limit']


def poster_for(card: dict[str, Any]) -> str | None:
    """The poster rarity that turns into this card: its own, or Rare for a Leader or a promo card. None if no poster does."""
    rule=STORE['posters']
    rarity='L' if card['category']=='leader' else card['rarity']
    rarity=rule['for'].get(rarity,rarity)
    return rarity if rarity in rule['rarities'] else None


def found(rng: Any, odds: dict[str, int]) -> str | None:
    """The poster a set pack may hold beside its cards: one draw, each rarity 1 in N, or none."""
    point=rng.random()
    for rarity,n in odds.items():
        point-=1/n
        if point<0:
            return rarity
    return None


def earned(opened: int) -> list[str]:
    """Posters the counter gives when a captain's set packs reach this many: one of each listed rarity every few packs."""
    rule=STORE['posters']
    if opened<=0 or opened%rule['every']:
        return []
    times=opened//rule['every']
    up=rule['upgrade']
    # Every fifth time the Rare is a Super Rare.
    return [up['to'] if r==up['from'] and times%up['every']==0 else r for r in rule['give']]


def pearl_price(kind: str, key: str) -> int | None:
    """An item's price in Pearls, or None when it is not sold for Pearls. One switch takes every pack off sale for Pearls."""
    rule=STORE['pearls']
    if kind=='pack':
        return rule['promo' if key=='promo' else 'pack'] if rule.get('packs') else None
    return rule.get('starter' if kind=='starter' else 'style')


def in_pearls(berries: int) -> int:
    """What extra copies pay in Pearls: their Berries value at the ratio of a pack's two prices, so no Pearl becomes a Berry."""
    return berries*STORE['pearls']['pack']//STORE['pack']['price']


def moved(label: str, check: Callable[..., Any], value: Any) -> Any:
    """Check one part of an imported library, naming that part when it fails so the player knows what stays local."""
    try:
        return check(value)
    except (ValueError,TypeError,KeyError,AttributeError) as error:
        raise ValueError(f'{label} could not be moved: {error}') from error


class Profiles:
    def __init__(self,host):
        self.host=host
        self.db=host.db
        self.pairs={}
        self.seen={}
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS captains (id TEXT PRIMARY KEY, data TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS devices (proof TEXT PRIMARY KEY, captain TEXT NOT NULL
              REFERENCES captains(id) ON DELETE CASCADE);
          CREATE TABLE IF NOT EXISTS recovery (proof TEXT PRIMARY KEY, captain TEXT UNIQUE NOT NULL
              REFERENCES captains(id) ON DELETE CASCADE);
          CREATE TABLE IF NOT EXISTS receipts (captain TEXT REFERENCES captains(id) ON DELETE CASCADE,
              nonce TEXT, outcome TEXT NOT NULL, PRIMARY KEY(captain,nonce));
          CREATE TABLE IF NOT EXISTS releases (name TEXT PRIMARY KEY, day TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY, captain TEXT NOT NULL, source TEXT NOT NULL UNIQUE,
              amount INTEGER NOT NULL, at REAL NOT NULL);
          CREATE INDEX IF NOT EXISTS ledger_captain ON ledger(captain);
          CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, captain TEXT, nonce TEXT NOT NULL, item TEXT NOT NULL,
              name TEXT NOT NULL, amount INTEGER NOT NULL, currency TEXT NOT NULL, mode TEXT NOT NULL, provider TEXT NOT NULL,
              origin TEXT NOT NULL, reference TEXT, payment TEXT, url TEXT, state TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
              given TEXT, created REAL NOT NULL, updated REAL NOT NULL, mac_window INTEGER NOT NULL DEFAULT 0);
          CREATE UNIQUE INDEX IF NOT EXISTS order_nonce ON orders(captain,nonce);
          CREATE TABLE IF NOT EXISTS payment_events (id TEXT PRIMARY KEY, at REAL NOT NULL);
        """)
        # Orders saved by the first payments build have no mac_window column.
        if 'mac_window' not in [r[1] for r in self.db.execute('PRAGMA table_info(orders)')]:
            self.db.execute('ALTER TABLE orders ADD COLUMN mac_window INTEGER NOT NULL DEFAULT 0')
        # Rows saved before Pearls are Berries, with their source and time; a second start finds both columns and changes nothing.
        columns=[r[1] for r in self.db.execute('PRAGMA table_info(ledger)')]
        if 'currency' not in columns:
            self.db.execute("ALTER TABLE ledger ADD COLUMN currency TEXT NOT NULL DEFAULT 'berries'")
        if 'test' not in columns:
            self.db.execute('ALTER TABLE ledger ADD COLUMN test INTEGER NOT NULL DEFAULT 0')
        if payments:
            payments.setup(self.db)
        conduct.setup(self.db)

    def pool(self: 'Profiles') -> int:
        """1 while the host is set to test payments, whose Pearls are test Pearls; 0 for the live Pearls of off and live."""
        return int(self.setting()['mode']=='test')

    def held(self: 'Profiles', owner: str, currency: str, test: int) -> int:
        """The sum of one currency's ledger rows, and for Pearls of one pool only. Two currencies are never added."""
        return self.db.execute('SELECT COALESCE(SUM(amount),0) FROM ledger WHERE captain=? AND currency=? AND test=?',
                               (owner,currency,test if currency=='pearls' else 0)).fetchone()[0]

    def balance(self: 'Profiles', owner: str, currency: str = 'berries') -> int:
        """A captain's Berries, or its Pearls as the host's setting counts them: test Pearls in test, live Pearls otherwise."""
        return self.held(owner,currency,self.pool())

    def credit(self: 'Profiles', owner: str, source: str, amount: int, currency: str = 'berries',
               test: int | None = None, owe: bool = False) -> int:
        """One ledger row, in the caller's transaction. A source already in the ledger adds nothing; a spend never goes below 0."""
        # Only taking back a refunded Pearl purchase may owe (owe=True): the balance goes below 0 until it is made good.
        if not amount:
            return 0
        if currency not in CURRENCIES:
            raise ValueError('Unknown currency.')
        pool=0 if currency=='berries' else self.pool() if test is None else int(test)
        have=self.held(owner,currency,pool)
        if amount<0 and not owe and have+amount<0:
            if have<0:
                raise ValueError(f'{named(currency)} cannot be spent until the {-have:,} owed for a refunded purchase is made good.')
            raise ValueError(f'Not enough {named(currency)}.')
        return amount if self.db.execute('INSERT OR IGNORE INTO ledger(captain,source,amount,at,currency,test) VALUES(?,?,?,?,?,?)',
                                         (owner,source,amount,time.time(),currency,pool)).rowcount else 0

    def carry(self: 'Profiles') -> None:
        """Move a Berries counter kept in a captain record (an early store build) into the ledger, once."""
        for owner,body in self.db.execute('SELECT id,data FROM captains').fetchall():
            record=json.loads(body)
            c=record['captain']
            if 'berries' in c or 'paid' in c:
                # What each match paid keeps its own row, so results still show it; the rest is the counter's difference.
                paid={k:v for k,v in c.pop('paid',{}).items() if isinstance(k,str) and whole(v,0,10**6)}
                for token,amount in paid.items():
                    self.credit(owner,f'match:{token}:{owner}',amount)
                self.credit(owner,f'carried:{owner}',c.pop('berries',0)-sum(paid.values()))
                self.db.execute('UPDATE captains SET data=? WHERE id=?',(json.dumps(record),owner))

    def setting(self: 'Profiles') -> dict[str, str]:
        """The payment setting made on the host: off, test or live, and the desk test mode uses. Off without payments.py."""
        values=dict(self.db.execute("SELECT name,value FROM settings WHERE name IN ('payments','provider')").fetchall())
        mode=values.get('payments','off') if payments else 'off'
        mode=mode if mode in ('off','test','live') else 'off'
        provider='stripe' if mode=='live' else values.get('provider','practice')
        return dict(mode=mode,provider=provider if provider in ('practice','stripe') else 'practice')

    def needs(self: 'Profiles', key: str) -> Counter | None:
        """Every card of a starter deck the store sells, or None."""
        deck=next((d for d in formats.RULES['decks'] if d['id']==key and key in self.host.table.shop['starters']),None)
        if not deck:
            return None
        need=Counter({deck['leader']:1})
        for n,q in deck['cards']:
            need[n]+=q
        return need

    def owns(self: 'Profiles', c: dict[str, Any], item: str) -> bool:
        """A starter deck bought or held whole, or a sleeve or playmat bought."""
        kind,_,key=item.partition(':')
        if kind=='starter':
            need=self.needs(key) or Counter()
            return key in c.get('bought',{}) or all(c['owned'].get(n,0)>=q for n,q in need.items())
        return item in c.get('styles',[])

    def already(self: 'Profiles', c: dict[str, Any], item: str) -> bool:
        """A cash item this captain owns already, so paying for it again would give nothing. A bundle never is."""
        return not item.startswith('bundle:') and self.owns(c,item)

    def order(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """A cash order, saved before any provider is called. A second click on the same item answers with the open order."""
        setting=self.setting()
        if setting['mode']=='off':
            raise ValueError('Payments are off on this host.')
        starters={d['id']:d['name'] for d in formats.RULES['decks'] if d['id'] in self.host.table.shop['starters']}
        goods=payments.product(STORE,starters,body.get('item'))
        if not goods['item'].startswith('bundle:') and self.owns(data['captain'],goods['item']):
            raise ValueError('You already own this.')
        # Only an open order on the desk and mode set now is answered again; one left on another desk never blocks a new one.
        found=self.db.execute("SELECT id FROM orders WHERE captain=? AND item=? AND mode=? AND provider=? AND state IN ('created','waiting')",
                              (owner,goods['item'],setting['mode'],setting['provider'])).fetchone()
        if found:
            return dict(checkout=found[0])
        origin=body.get('_origin')
        if not isinstance(origin,str) or not re.fullmatch(r'https?://[^/\s]+',origin):
            raise ValueError('Open the store from Grandline to buy.')
        key=secrets.token_hex(12)
        now=time.time()
        self.db.execute('INSERT INTO orders(id,captain,nonce,item,name,amount,currency,mode,provider,origin,state,created,updated,'
                        'mac_window) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(key,owner,body['nonce'],goods['item'],goods['name'],
                        goods['amount'],goods['currency'],setting['mode'],setting['provider'],origin,'created',now,now,
                        1 if body.get('_window') is True else 0))
        return dict(checkout=key)

    def orders(self: 'Profiles', owner: str) -> list[dict[str, Any]]:
        """A captain's orders, newest first, as the order history shows them. A payment page only while it can be paid."""
        rows=self.db.execute('SELECT id,item,name,amount,currency,mode,state,url,note,created,updated FROM orders'
                             ' WHERE captain=? ORDER BY created DESC LIMIT 100',(owner,)).fetchall()
        return [dict(id=r[0],item=r[1],name=r[2],amount=r[3],currency=r[4],mode=r[5],state=r[6],
                     url=r[7] if r[6]=='waiting' else None,note=r[8],created=r[9],updated=r[10]) for r in rows]

    def deliver(self: 'Profiles', key: str) -> str:
        """Give a paid order's goods once, in the caller's transaction, and record exactly what was given."""
        row=self.db.execute('SELECT captain,item,state,mode FROM orders WHERE id=?',(key,)).fetchone()
        if not row or row[2] not in ('created','waiting'):
            return row[2] if row else 'missing'
        owner,item,_,mode=row
        if not owner or not self.db.execute('SELECT 1 FROM captains WHERE id=?',(owner,)).fetchone():
            self.mark(key,'unclaimed','Paid after its captain was deleted. Refund it from the provider.')
            return 'unclaimed'
        data=self.read(owner)
        c=data['captain']
        if self.already(c,item):
            self.mark(key,'review','Paid for something this captain already had. Nothing was given: refund it from the provider.')
            return 'review'
        kind,_,name=item.partition(':')
        given: dict[str, Any] = dict(cards=[],styles=[],berries=0,pearls=0,bought=False)
        if kind=='starter':
            numbers=[n for n,q in (self.needs(name) or Counter()).items() for _ in range(q)]
            _,paid=self.grant(c,numbers)
            given.update(cards=[n for n,p in zip(numbers,paid) if not p],berries=sum(paid),bought=name not in c.get('bought',{}))
            c.setdefault('bought',{})[name]=True
        elif kind in ('sleeve','mat'):
            if item not in c.get('styles',[]):
                c.setdefault('styles',[]).append(item)
                given['styles']=[item]
        elif kind=='bundle':
            given['pearls']=payments.product(STORE,{},item)['pearls']
        self.credit(owner,f'order:{key}',given['berries'])
        # Pearls from a test order are test Pearls: they never count once the host is set to live.
        self.credit(owner,f'order:{key}:pearls',given['pearls'],'pearls',test=int(mode=='test'))
        self.save(owner,data)
        self.db.execute("UPDATE orders SET state='delivered',given=?,updated=? WHERE id=?",(json.dumps(given),time.time(),key))
        return 'delivered'

    def reverse(self: 'Profiles', key: str, why: str) -> None:
        """Take back only what one order gave: its copies, its sleeve or playmat, and its Berries as far as the balance holds."""
        row=self.db.execute('SELECT captain,item,given FROM orders WHERE id=?',(key,)).fetchone()
        if not row:
            return
        if not row[2]:
            self.mark(key,'refunded',why+' Nothing had been given.')
            return
        owner,item,given=row[0],row[1],json.loads(row[2])
        note=why
        if owner and self.db.execute('SELECT 1 FROM captains WHERE id=?',(owner,)).fetchone():
            data=self.read(owner)
            c=data['captain']
            for n,k in Counter(given['cards']).items():
                left=c['owned'].get(n,0)-k
                if left>0:
                    c['owned'][n]=left
                else:
                    c['owned'].pop(n,None)
            if given['bought']:
                c.get('bought',{}).pop(item.partition(':')[2],None)
            for style in given['styles']:
                c['styles'].remove(style)
                kind,_,index=style.partition(':')
                if c.get(kind)==int(index):
                    c[kind]=0
                    data['appearance']=data['revision']+1
            taken=self.credit(owner,f'reverse:{key}',-min(given['berries'],self.balance(owner)))
            if -taken<given['berries']:
                note+=f" {given['berries']+taken} of its {given['berries']} Berries were already spent."
            note+=self.take_pearls(owner,key,given)
            self.save(owner,data)
        self.mark(key,'refunded',note)

    def order_pool(self: 'Profiles', key: str) -> int:
        """The Pearl pool an order paid into: 1 for a test order."""
        row=self.db.execute('SELECT mode FROM orders WHERE id=?',(key,)).fetchone()
        return int(bool(row) and row[0]=='test')

    def take_pearls(self: 'Profiles', owner: str, key: str, given: dict[str, Any]) -> str:
        """Take back all the Pearls an order gave, below 0 if they were spent, unless a dispute holds them already."""
        pearls=given.get('pearls',0)
        sources={s for (s,) in self.db.execute("SELECT source FROM ledger WHERE source IN (?,?)",(f'hold:{key}',f'release:{key}'))}
        if not pearls or (f'hold:{key}' in sources and f'release:{key}' not in sources):
            return ''
        pool=self.order_pool(key)
        self.credit(owner,f'reverse:{key}:pearls',-pearls,'pearls',test=pool,owe=True)
        short=-self.held(owner,'pearls',pool)
        return (f" {short:,} of its {named('pearls')} were already spent: no {named('pearls')} can be spent until that is made good."
                if short>0 else '')

    def pearls_given(self: 'Profiles', key: str) -> int:
        """The Pearls a delivered order gave, 0 for anything else."""
        row=self.db.execute('SELECT given FROM orders WHERE id=?',(key,)).fetchone()
        return json.loads(row[0]).get('pearls',0) if row and row[0] else 0

    def hold(self: 'Profiles', key: str) -> None:
        """A disputed Pearl purchase: its Pearls are taken until the bank decides, below 0 if they were spent."""
        row=self.db.execute('SELECT captain FROM orders WHERE id=?',(key,)).fetchone()
        pearls=self.pearls_given(key)
        if pearls and row[0] and self.db.execute('SELECT 1 FROM captains WHERE id=?',(row[0],)).fetchone():
            self.credit(row[0],f'hold:{key}',-pearls,'pearls',test=self.order_pool(key),owe=True)

    def release(self: 'Profiles', key: str) -> None:
        """A dispute decided for the store gives back the Pearls its hold took."""
        row=self.db.execute("SELECT captain,amount,test FROM ledger WHERE source=?",(f'hold:{key}',)).fetchone()
        if row:
            self.credit(row[0],f'release:{key}',-row[1],'pearls',test=row[2])

    def mark(self: 'Profiles', key: str, state: str, note: str = '') -> None:
        """An order's new state, with a note the order history shows."""
        self.db.execute('UPDATE orders SET state=?,note=?,updated=? WHERE id=?',(state,note,time.time(),key))

    def shown(self: 'Profiles', owner: str, data: dict[str, Any]) -> dict[str, Any]:
        """The record as a page reads it: the balance, and what each match paid, read from the ledger."""
        rows=self.db.execute("SELECT source,amount FROM ledger WHERE captain=? AND source LIKE 'match:%'",(owner,)).fetchall()
        paid={source.split(':')[1]:amount for source,amount in rows}
        week: dict[str, Any] = {}
        if self.host.crossing:
            name,offers=trial.contracts(date.today())
            monday=datetime.combine(date.today()-timedelta(days=date.today().weekday()),datetime.min.time())
            week=dict(chest=self.chest(data['results'],monday.timestamp()),week=offers,sweptNow=data.get('swept',{}).get(name,[]))
        return dict(data,**week,captain=dict(data['captain'],berries=self.balance(owner),pearls=self.balance(owner,'pearls'),paid=paid))

    def mark_releases(self: 'Profiles') -> None:
        """Record the first day this host has each set outside the open list. Never moved by a rollback or restart."""
        today=date.today().isoformat()
        for name in sorted({c['set'] for c in self.host.table.library.values()}-formats.OPEN):
            self.db.execute('INSERT OR IGNORE INTO releases VALUES(?,?)',(name,today))

    def collecting(self: 'Profiles') -> dict[str, str]:
        """Sets still collectible today, with the day each opens to everyone."""
        present={c['set'] for c in self.host.table.library.values()}
        today=date.today()
        return {name:opens(day).isoformat() for name,day in self.db.execute('SELECT name,day FROM releases')
                if name in present and name not in formats.OPEN and today<opens(day)}

    def missing(self: 'Profiles', owned: dict[str, int], spec: Any) -> dict[str, Any] | None:
        """An 'unowned' problem for the collectible cards a deck needs beyond what the captain owns."""
        collect=self.collecting()
        if not collect:
            return None
        table=self.host.table
        if isinstance(spec,str):
            spec=next(d for d in table.starters if d['id']==spec)
        need=Counter({spec['leader']:1} if spec.get('leader') else {})
        for n,q in spec['cards']:
            need[n]+=q
        short={n:q-owned.get(n,0) for n,q in sorted(need.items())
               if table.library[n]['set'] in collect and owned.get(n,0)<q}
        if not short:
            return None
        listed=', '.join(f'{n} ({k} more)' for n,k in short.items())
        return dict(code='unowned',message='Collect these cards in the Store first: '+listed+'.',
                    cards=sorted(short),missing=short)

    def unowned(self: 'Profiles', owner: str | None, spec: Any) -> dict[str, Any] | None:
        """The same problem for a linked captain, or for a deck brought without one, which owns no collectible card."""
        return self.missing(self.read(owner)['captain']['owned'] if owner else {},spec)

    def lookup(self,proof):
        row=self.db.execute('SELECT captain FROM devices WHERE proof=?',(proof,)).fetchone()
        return row[0] if row else None

    def owner(self,proof):
        return self.lookup(device_hash(proof))

    def read(self,owner):
        record=self.db.execute('SELECT data FROM captains WHERE id=?',(owner,)).fetchone()
        if not record:
            raise ValueError('Profile is unavailable on this host.')
        return json.loads(record[0])

    def save(self,owner,record):
        record['revision']+=1
        record['used']=time.time()
        self.db.execute('UPDATE captains SET data=? WHERE id=?',(json.dumps(record),owner))

    def learned(self: 'Profiles', owner: str, step: str) -> None:
        """A finished guided game is a step of the course the captain has done. It pays nothing."""
        entry=self.read(owner)
        if step not in entry['captain'].get('course',{}):
            entry['captain'].setdefault('course',{})[step]=True
            self.save(owner,entry)

    def live(self,owner):
        for code,room in self.host.table.rooms.rooms.items():
            for player in room['players']:
                if player.get('captain')==owner and not player.get('released'):
                    return dict(code=code,key=player['key'],started=bool(room['game']))
        return None

    def display(self: 'Profiles', owner: str, record: dict[str, Any]) -> str:
        """The captain's name as other players see it."""
        name=record['captain']['name']
        return conduct.shown_name(self.db,owner,name) if self.host.public else name

    def identify(self,body):
        # Never take a client-supplied internal owner or drain flag.
        data={k:v for k,v in body.items() if not k.startswith('_')}
        proof=data.pop('profileDevice',None)
        owner=self.lookup(device_hash(proof)) if proof else None
        if proof and not owner:
            raise ValueError('This device is no longer linked.')
        if self.host.public and data.get('op') in ('create','join','find','friends','report','block'):
            if not owner:
                raise ValueError(conduct.ENTER_FIRST)
            if conduct.standing(self.db,owner)['banned']:
                raise ValueError(conduct.SUSPENDED)
        if owner:
            self.seen[owner]=time.time()
            data['_captain']=owner
            record=self.read(owner)
            data.update(name=self.display(owner,record),face=record['captain']['face'])
            if data.get('op') in ('create','join','find') or data.get('action') in ('challenge','play'):
                live=self.live(owner)
                if live:
                    if data.get('op')=='friends':
                        raise ValueError('Finish your current battle first.')
                    # Returning to the same seat is safe after an interrupted admission.
                    return dict(op='poll',key=live['key'],code=live['code'],_captain=owner),live['key']
            if data.get('op')=='friends':
                data['_tag']=owner
        return data,None

    def deck(self: 'Profiles', entry: Any, owned: dict[str, int] | None = None) -> dict[str, Any]:
        """A saved deck checked by the engine. One with cards still to collect is kept as a draft."""
        if not isinstance(entry,dict) or not isinstance(entry.get('name'),str):
            raise ValueError('Expected a named deck.')
        key=entry.get('id')
        if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{32}',key):
            raise ValueError('Invalid deck identifier.')
        spec=self.host.table.deck_spec(entry.get('deck'))
        if not isinstance(spec,dict):
            raise ValueError('Save a copy of the starter first.')
        verdict=formats.verdict(self.host.table,spec)
        legal=verdict['legal'] and not self.missing(owned or {},spec)
        return dict(id=key,name=entry['name'][:100],deck=spec,legal=legal,dirty=False)

    def appearance(self: 'Profiles', values: Any, styles: list[str] | None = None) -> dict[str, Any]:
        """Name, portrait and style. Every environment is free; sleeves and playmats past the free ones must have been bought."""
        if not isinstance(values,dict):
            raise ValueError('Missing captain.')
        name=values.get('name')
        face=values.get('face')
        if (not isinstance(name,str) or not name.strip() or len(name)>18
                or not isinstance(face,str) or face not in self.host.table.library):
            raise ValueError('Invalid captain name or portrait.')
        if self.host.public and conduct.name_problem(name):
            raise ValueError(conduct.BAD_NAME)
        options={k:values.get(k,0) for k in ('sky','mat','sleeve')}
        free=STORE['styles']['free']
        def allowed(kind: str, index: Any) -> bool:
            """Free, or bought by this captain."""
            if type(index) is not int:
                return False
            if kind=='sky':
                return 0<=index<len(STORE['styles']['sky'])
            if index<free:
                return index in range(3)
            return index<len(STORE['styles'][kind]) and f'{kind}:{index}' in (styles or [])
        if not all(allowed(k,v) for k,v in options.items()):
            raise ValueError('Invalid captain style.')
        return dict(name=name.strip(),face=face,**options)

    def initial(self,body):
        c=body.get('captain')
        appearance=self.appearance(c)
        owned=c.get('owned',{})
        if not isinstance(owned,dict) or any(n not in self.host.table.library or type(q) is not int
                                               or not 0<=q<=100000 for n,q in owned.items()):
            raise ValueError('Invalid collection.')
        lists=body.get('decks',[])
        if not isinstance(lists,list) or len(lists)>200:
            raise ValueError('Too many decks.')
        if self.host.public:  # a stranger's browser is not believed: everyone starts with the same cards and packs
            owned,c=starter_collection(self.host.table),dict(xp=0,packs=1)
            for lead,cards in self.host.crews.items():  # the early test: every ready-made crew belongs to everyone
                owned.update({lead:1,**cards})
        owned,arrived=self.arrival(owned)
        decks={d['id']:dict(d,version=1) for d in (self.deck(e,owned) for e in lists)}
        if len(decks)!=len(lists):
            raise ValueError('Duplicate deck IDs.')
        # Preserve the chosen local starting balance for private play only.
        xp,packs=c.get('xp',0),c.get('packs',1)
        if any(type(x) is not int or not 0<=x<=100000000 for x in (xp,packs)):
            raise ValueError('Invalid opening balance.')
        return dict(revision=1,appearance=1,captain=dict(appearance,owned=owned,xp=xp,packs=min(packs,BROUGHT_PACKS),
                     started=True,awards={},claimed={},**({'arrived':arrived} if arrived else {})),decks=decks,rank=0,results=[])

    def arrival(self: 'Profiles', owned: dict[str, int]) -> tuple[dict[str, int], list[str]]:
        """What a new captain keeps of the cards it brings, and the numbers it arrived with beyond the host's starter collection."""
        # A set still in its collecting year is collected here only: its cards are dropped, every other card kept.
        collect=self.collecting()
        table=self.host.table
        def where(n: str) -> str | None:
            """The set a card belongs to, for cards in play and collection-only ones."""
            card=table.library.get(n) or table.held.get(n) or {}
            return card.get('set')
        kept={n:q for n,q in owned.items() if where(n) not in collect}
        given=starter_collection(table)
        return kept,sorted(n for n,q in kept.items() if q>0 and n not in given)

    def library(self: 'Profiles', body: dict) -> dict:
        """A whole browser library, sent once: captain, decks, results, ranks and drafts."""
        lib=body.get('library')
        if not isinstance(lib,dict):
            raise ValueError('Missing library.')
        voyage=moved('Voyage',self.voyage,lib.get('voyage') or {})
        captain=moved('Captain',self.captain,lib.get('captain'))
        # Written once, here: what the captain arrived with is never taken from a client afterwards.
        captain['owned'],arrived=self.arrival(captain['owned'])
        if arrived:
            captain['arrived']=arrived
        record=dict(revision=1,appearance=1,captain=captain,
                    decks=moved('Decks',lambda lists:self.decks(lists,captain['owned']),lib.get('decks') or []),
                    rank=voyage['deck'],draftRank=voyage['draft'],
                    results=moved('History',lambda m:self.history(m,voyage['receipts']),lib.get('matches') or []),
                    drafts=moved('Drafts',self.drafts,lib.get('drafts') or {}),used=time.time())
        runs=moved('Sealed runs',self.sealed_runs,lib.get('pools') or {})
        if runs:
            record['pools']=runs
        if voyage['swap']:
            record['swap']=voyage['swap']
        return record

    def captain(self: 'Profiles', c: Any) -> dict:
        """The captain record, or a new one with the starter collection and one pack."""
        table=self.host.table
        if c is None:
            return dict(name='Captain',face='ST01-001',sky=0,mat=0,sleeve=0,owned=starter_collection(table),
                        xp=0,packs=1,started=True,awards={},claimed={})
        if not isinstance(c,dict):
            raise ValueError('unreadable record')
        appearance=self.appearance(dict(c,name=c.get('name','Captain'),face=c.get('face','ST01-001')))
        owned,awards,claimed,last=(c.get(k,{}) for k in ('owned','awards','claimed','last'))
        known=lambda n:n in table.library or n in table.held
        if (not isinstance(owned,dict) or len(owned)>20000
                or any(not known(n) or not whole(q,0,100000) for n,q in owned.items())):
            raise ValueError('unknown cards in the collection')
        if (not isinstance(awards,dict) or len(awards)>100000
                or any(not text(k,64) or not whole(v,0,1000) for k,v in awards.items())):
            raise ValueError('unreadable rewards')
        if not isinstance(claimed,dict) or len(claimed)>100000 or any(not text(k,64) or v is not True for k,v in claimed.items()):
            raise ValueError('unreadable bounties')
        names=[p[0] for p in PACKS]
        if last is not None and last!={} and (not isinstance(last,dict) or last.get('name') not in names
                                              or not isinstance(last.get('picks'),list) or len(last['picks'])>5
                                              or not all(known(n) for n in last['picks'])):
            raise ValueError('unreadable last pack')
        # Progress in the course is worth no refusal: a mark this build does not know is left behind.
        course=c.get('course')
        course={k:True for k in sorted(COURSE_MARKS) if isinstance(course,dict) and course.get(k) is True}
        xp,packs=c.get('xp',0),c.get('packs',1)
        if not whole(xp,0,100000000) or not whole(packs,0,100000):
            raise ValueError('unreadable balance')
        captain=dict(appearance,owned=owned,xp=xp,packs=min(packs,BROUGHT_PACKS),started=True,awards=awards,claimed=claimed)
        if course:
            captain['course']=course
        if last:
            captain['last']=dict(name=last['name'],picks=last['picks'])
        return captain

    def decks(self: 'Profiles', lists: Any, owned: dict[str, int]) -> dict:
        """Saved decks by id, each checked by the engine and against the cards the captain brings."""
        if not isinstance(lists,list) or len(lists)>200:
            raise ValueError('too many decks')
        decks={d['id']:dict(d,version=1) for d in (self.deck(e,owned) for e in lists)}
        if len(decks)!=len(lists):
            raise ValueError('duplicate deck identifiers')
        return decks

    def voyage(self: 'Profiles', v: Any) -> dict:
        """Ranks, today's swap and the match receipts."""
        if not isinstance(v,dict):
            raise ValueError('unreadable record')
        receipts=v.get('receipts',{})
        if not isinstance(receipts,dict) or len(receipts)>100000:
            raise ValueError('unreadable receipts')
        deck,draft,swap=v.get('deck',0),v.get('draft',0),v.get('swap')
        if not whole(deck,0,96) or not whole(draft,0,96) or not (swap is None or isinstance(swap,str) and DAY.fullmatch(swap)):
            raise ValueError('unreadable ranks')
        return dict(deck=deck,draft=draft,swap=swap,receipts=receipts)

    def history(self: 'Profiles', matches: Any, receipts: dict) -> list[dict]:
        """Results oldest first. A receipt with no match entry is kept for counts and left out of History."""
        if not isinstance(matches,list) or len(matches)>1000:
            raise ValueError('unreadable match list')
        # Nothing can have finished after it arrives here; a day's allowance covers a clock that runs ahead.
        latest=int((time.time()+86400)*1000)
        def outcome(r: Any) -> dict:
            """A game result as the engine reports it."""
            if (not isinstance(r,dict) or type(r.get('draw')) is not bool or not isinstance(r.get('reason'),str)
                    or type(r.get('winner')) is bool or r.get('winner') not in (None,0,1,2)):  # the engine's draw is winner 0
                raise ValueError('unreadable result')
            return dict(draw=r['draw'],winner=r['winner'],reason=r['reason'][:40])
        def ticket(r: Any) -> dict:
            """Rank steps, opponent name and portrait from a match receipt, when there is one."""
            r=r if isinstance(r,dict) else {}
            def rank(k: str) -> int:
                return r.get(k,0) if whole(r.get(k,0),0,96) else 0
            name=r.get('opponent')
            return dict(before=rank('before'),after=rank('after'),
                        name=name[:18] if isinstance(name,str) and name else None,
                        face=r['face'] if isinstance(r.get('face'),str) and len(r['face'])<=20 else None)
        rows={}
        for m in matches:
            if not isinstance(m,dict) or not text(m.get('token'),64) or not isinstance(m.get('settings'),dict):
                raise ValueError('unreadable match')
            settings=m['settings']
            human=settings.get('level')=='human'
            mode=settings.get('mode') or ('friendly' if human else 'bot')
            seat=m.get('seat') or 1
            if (not text(mode,24) or seat not in (1,2) or not whole(m.get('turn',0),0,10000)
                    or not text(m.get('you'),20) or not text(m.get('opponent'),20) or not whole(m.get('finished'),0,latest)):
                raise ValueError('unreadable match')
            extra=ticket(receipts.get(m['token']))
            rows.setdefault(m['token'],dict(token=m['token'],mode=mode,seat=seat,result=outcome(m['result']),
                turn=m.get('turn',0),finished=m['finished'],you=m['you'],opponent=m['opponent'],
                name=(extra['name'] or 'Opponent') if human else 'Computer',face=extra['face'] or m['opponent'],
                before=extra['before'],after=extra['after'],human=human,brought=True,**faced(settings),
                **({'takebacks':m['takebacks']} if whole(m.get('takebacks'),1,10000) else {})))
            # Before results said who went first, only a solo match that did not roll for it could tell.
            first=m.get('first',{'you':True,'ai':False}.get(str(settings.get('first'))))
            if type(first) is bool:
                rows[m['token']]['first']=first
        for token,r in receipts.items():
            if token in rows:
                continue
            if (not text(token,64) or not isinstance(r,dict) or not text(r.get('mode'),24) or not text(r.get('you'),20)
                    or not whole(r.get('completed',0),0,latest) or not whole(r.get('turn',0),0,10000)):
                raise ValueError('unreadable receipt')
            draw=bool(r.get('draw'))
            extra=ticket(r)
            rows[token]=dict(token=token,mode=r['mode'],seat=1,
                result=dict(draw=draw,winner=0 if draw else 1 if r.get('won') else 2,
                            reason='concession' if r.get('conceded') else 'imported'),
                turn=r.get('turn',0),finished=r.get('completed',0),you=r['you'],opponent=None,
                name=extra['name'] or 'Computer',face=extra['face'],before=extra['before'],after=extra['after'],
                human=bool(extra['name']),unlisted=True,brought=True)
        return sorted(rows.values(),key=lambda row:row['finished'])

    def drafts(self: 'Profiles', runs: Any) -> dict:
        """Every draft replayed from its seed; picks, chosen cards and Leader must fit the pool."""
        if not isinstance(runs,dict):
            raise ValueError('unreadable record')
        kept={}
        for edition,run in runs.items():
            if run is None:
                continue
            if not isinstance(run,dict) or run.get('edition')!=edition:
                raise ValueError('unreadable draft')
            pool=cast(dict,formats.draft(self.host.table,run))
            chosen,leader,results=run.get('chosen',[]),run.get('leader'),run.get('results',{})
            if (not isinstance(chosen,list) or len(chosen)>30 or any(chosen.count(n)>pool['pool'].count(n) for n in chosen)
                    or leader is not None and leader not in pool['leaders']):
                raise ValueError('cards outside the drafted pool')
            if (not isinstance(results,dict) or len(results)>10
                    or any(not text(k,64) or v not in (True,False,None) for k,v in results.items())):
                raise ValueError('unreadable draft results')
            kept[edition]=dict(edition=edition,seed=run['seed'],picks=run['picks'],chosen=chosen,leader=leader,
                               results=results,version=1,**ruled(run))
        return kept

    def sealed_runs(self: 'Profiles', runs: Any) -> dict:
        """Every Sealed run dealt again from its seed; the deck and Leader must fit the packs."""
        if not isinstance(runs,dict):
            raise ValueError('unreadable record')
        for edition,run in runs.items():
            if run is not None and (not isinstance(run,dict) or run.get('edition')!=edition):
                raise ValueError('unreadable Sealed run')
        return {edition:dict(pools.kept(self.host.table,run),results=pools.recorded(run.get('results',{})),version=1)
                for edition,run in runs.items() if run is not None}

    def untouched(self: 'Profiles', owner: str) -> bool:
        """Only a captain nobody has used yet may be removed when its last device moves to another captain."""
        record=self.read(owner)
        c=record['captain']
        solo=self.host.solos.get(owner)
        book=self.host.table.rooms.friends
        return (not self.db.execute('SELECT 1 FROM devices WHERE captain=?',(owner,)).fetchone()
                and c['xp']==0 and c['packs']==1 and not c.get('awards') and not c.get('claimed') and not c.get('last') and not c.get('course')
                and not self.db.execute('SELECT 1 FROM ledger WHERE captain=?',(owner,)).fetchone()
                and not self.db.execute('SELECT 1 FROM orders WHERE captain=?',(owner,)).fetchone()
                and not c.get('bought') and not c.get('styles')
                and c['owned']==starter_collection(self.host.table) and not record['results'] and not record['decks']
                and not record.get('drafts') and not record.get('pools') and not record.get('rank') and not record.get('draftRank')
                and not (solo and solo.game) and not any(owner in k.split(':') for k in [*book.links,*book.pending]))

    def remove(self: 'Profiles', owner: str) -> None:
        """Delete a captain with its pairing codes, solo game, friendships and Berries."""
        # The ledger rows go too: the same device could enable a captain with this id again, and must start at 0.
        self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
        solo=self.host.solos.pop(owner,None)
        if solo and solo.game:
            solo.call('end',game=solo.game)
        book=self.host.table.rooms.friends
        book.links={k:v for k,v in book.links.items() if owner not in k.split(':')}
        book.pending={k:v for k,v in book.pending.items() if owner not in k.split(':')}
        self.db.execute('DELETE FROM ledger WHERE captain=?',(owner,))
        self.db.execute('DELETE FROM replays WHERE captain=?',(owner,))
        self.db.execute('DELETE FROM blocks WHERE captain=?',(owner,))
        # Orders are a record of money and stay; a later delivery finds no captain and waits for a refund.
        self.db.execute('UPDATE orders SET captain=NULL WHERE captain=?',(owner,))
        self.db.execute('DELETE FROM captains WHERE id=?',(owner,))
        self.host.checkpoint()

    def captains(self: 'Profiles') -> list[dict]:
        """Every captain on this Mac, most recently used first."""
        devices=dict(self.db.execute('SELECT captain,count(*) FROM devices GROUP BY captain').fetchall())
        listed=[]
        for owner,body in self.db.execute('SELECT id,data FROM captains').fetchall():
            record=json.loads(body)
            used=max([self.seen.get(owner,0),record.get('used',0)]+[r['finished']/1000 for r in record['results']])
            listed.append(dict(id=owner,name=record['captain']['name'],face=record['captain']['face'],used=used,
                               devices=devices.get(owner,0),xp=record['captain']['xp'],matches=len(record['results'])))
        return sorted(listed,key=lambda row:-row['used'])

    def pair(self: 'Profiles', owner: str) -> dict:
        """A one-use code, valid two minutes, that puts another device on this captain."""
        self.read(owner)
        self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
        code=secrets.token_hex(8).upper()
        self.pairs[code]=(owner,time.monotonic()+120)
        return dict(code=code,expires=120)

    def settle(self,room,state,stamp):
        result=state['view']['result']
        mode=state['settings'].get('mode','friendly')
        pair=[p.get('captain') for p in room['players']]
        strangers=self.host.public and 'players' in state and all(pair)
        void=strangers and conduct.worthless(result,state['view']['turn'],conduct.meet(self.db,*pair))
        for seat,player in enumerate(room['players'],1):
            owner=player.get('captain')
            if not owner:
                continue
            entry=self.read(owner)
            if any(r['token']==state['token'] for r in entry['results']):
                continue  # an imported or earlier result is never paid twice
            other=room['players'][2-seat]
            win=result['winner']==seat
            amount=150 if win else 100
            token=state['token']
            c=entry['captain']
            # Leaving a stranger, or letting the clock run out on them, is not paid; conceding a real match is.
            unpaid=void or bool(strangers and result.get('cause') and not win)
            if not unpaid:
                c['xp']+=amount
                # A completed match pays Berries where it used to pay a pack.
                pay=STORE['match']['completed']+(STORE['match']['win'] if win else 0)
                self.credit(owner,f'match:{token}:{owner}',pay*self.share(owner,entry,state)//2)
                c['awards'][token]=amount
            # Draft and Sealed share one rank, and each match belongs to a run.
            shelf=formats.RUNS.get(mode)
            track='draftRank' if shelf else 'rank'
            before=entry.get(track,0)
            if shelf:
                run=entry[shelf][state['settings'][mode]['edition']]
                run['results'][token]=None if result['draw'] else win
                run['version']+=1
                entry['draftRank']=before
            if (mode.endswith('_ranked') or shelf) and not result['draw'] and not (void and win):
                entry[track]=min(96,before+(1 if win else -1 if before%6 else 0))
            entry['results'].append(dict(token=token,mode=mode,seat=seat,result=result,
                turn=state['view']['turn'],finished=stamp,you=player['leader'],opponent=other['leader'],
                name=other['name'],face=other['face'],before=before,after=entry[track],human='players' in state,
                **({'brought':True} if unpaid else {}),**self.conditions(state,seat)))  # brought: history only, no bounty
            if self.host.crossing:
                self.crossing(owner,entry,state,win)
            self.save(owner,entry)

    def board(self: 'Profiles') -> None:
        """Bring the captains made before the crossing along."""
        for (owner,) in self.db.execute('SELECT id FROM captains').fetchall():
            entry=self.read(owner)
            if 'beaten' not in entry['captain']:
                self.save(owner,self.aboard(entry))

    def aboard(self: 'Profiles', entry: dict[str, Any]) -> dict[str, Any]:
        """A captain made before the crossing, ready for it: the ready-made crews are theirs, rivals already beaten stay beaten, and
        recruits taken in the test's first weeks are owned now. Nothing they had is taken away."""
        c=entry['captain']
        for lead,cards in self.host.crews.items():
            for number,copies in {lead:1,**cards}.items():
                c['owned'][number]=max(c['owned'].get(number,0),copies)
        c['beaten']={f'{r["style"]} {r["level"]}':True for r in entry['results']
                     if r.get('style') and not r.get('brought') and r['result']['winner']==r['seat']}
        crews: dict[str, dict[str, Any]] = {}
        for lead,offers in entry.get('crews',{}).items():
            for key,offer in offers.items():
                crews.setdefault(lead,{})[key if ' ' in key else f'{key} {trial.LEVELS[0]}']={k:v for k,v in offer.items() if k!='out'}
                if 'card' in offer and ' ' not in key:
                    c['owned'][offer['card']]=min(4,c['owned'].get(offer['card'],0)+trial.COPIES)
        if crews:
            entry['crews']=crews
        return entry

    def share(self: 'Profiles', owner: str, entry: dict[str, Any], state: dict[str, Any]) -> int:
        """How much of a match's Berries it pays, in halves. On the test a match with a stake pays its own prize and nothing else. A loss and
        a rival beaten before pay half, so that the way on is worth more than the way back."""
        settings=state['settings']
        if not self.host.crossing or settings.get('mode')!='bot':
            return 2
        if self.in_cup(owner,state['token']):
            return 0
        seat=state['view'].get('seat',1)
        return 2 if state['view']['result']['winner']==seat and f"{settings.get('style')} {settings.get('level')}" not in entry['captain'].get('beaten',{}) else 1

    def met(self: 'Profiles', settings: dict[str, Any]) -> bool:
        """Whether this match was one of the fifteen meetings: that rival at that level, with the deck that waits there."""
        meeting=trial.MEETINGS.get(f"{settings.get('style')} {settings.get('level')}")
        if not meeting:
            return False
        deck,given=self.host.meetings[meeting[0]],self.host.table.deck_spec(settings.get('opponent'))
        return given in (meeting[0],deck) or isinstance(given,dict) and given.get('leader')==deck['leader'] and dict(given['cards'])==dict(deck['cards'])

    def crossing(self: 'Profiles', owner: str, entry: dict[str, Any], state: dict[str, Any], win: bool) -> None:
        """What a finished Bot Match means on the crossing: a rival beaten with cards the captain owns brings Berries once, an offer
        for this crew, and a poster when it was the last rival of its level."""
        settings=state['settings']
        level,style,lead=settings.get('level'),settings.get('style'),entry['results'][-1]['you']
        staked=self.in_cup(owner,state['token'])
        self.cup_result(owner,entry,state['token'],win,state['view'])
        if staked:
            entry['results'][-1]['staked']=True
        run=entry[formats.RUNS[settings['mode']]][state['settings'][settings['mode']]['edition']] if win and settings.get('mode') in formats.RUNS else None
        if run and list(run['results'].values()).count(True)==len(trial.RIVALS):
            self.reward(entry,trial.DRAFTED)
        if staked or settings.get('mode')!='bot' or style not in trial.RIVALS or level not in trial.LEVELS:
            return
        c=entry['captain']
        if trial.short(c['owned'],settings.get('deck')) or not self.met(settings):
            entry['results'][-1]['open']=True  # any two decks may play; a rival falls to the captain's own cards, with the deck that waits there
            return
        if not win:
            return
        beaten=c.setdefault('beaten',{})
        if f'{style} {level}' not in beaten:
            beaten[f'{style} {level}']=True
            step=trial.LEVELS.index(level)+1
            entry['results'][-1]['bounty']=self.credit(owner,f'rival:{owner}:{style}:{level}',50*step)
            if all(f'{rival} {level}' in beaten for rival in trial.RIVALS):
                self.reward(entry,trial.CLEARED[level])
        learned=entry.setdefault('mastery',{}).setdefault(lead,[])
        if f'{style} {level}' not in learned:
            learned.append(f'{style} {level}')
            if len(learned) in trial.MASTERY:
                self.reward(entry,trial.MASTERY[len(learned)])
        offers=entry.get('crews',{}).get(lead,{})
        if f'{style} {level}' not in offers:
            seen={number for offer in offers.values() for number in offer['cards']}
            trial.won(entry,lead,style,level,trial.three(self.host.table.library,lead,self.host.crews.get(lead,{}),c['owned'],level,seen))

    def reward(self: 'Profiles', entry: dict[str, Any], rarity: str) -> None:
        """A poster for this captain, named in the result of the match that brought it."""
        posters=entry['captain'].setdefault('posters',{})
        posters[rarity]=posters.get(rarity,0)+1
        entry['results'][-1].setdefault('posters',[]).append(rarity)

    def chest(self: 'Profiles', results: list[dict[str, Any]], since: float) -> int:
        """Wins that fill the weekly chest: online, Draft and Sealed, and on the test a rival met with the captain's own cards."""
        modes=('standard','extra','standard_ranked','extra_ranked',*formats.RUNS)
        return sum(g['finished']/1000>=since and g['result']['winner']==g['seat'] and g['result']['reason']!='concession' and not g.get('brought')
                   and (g['mode'] in modes or self.host.crossing and g['mode']=='bot' and bool(g.get('style')) and not g.get('open')) for g in results)

    def staked(self: 'Profiles', data: dict[str, Any], body: dict[str, Any]) -> tuple[str, Any]:
        """The level and the deck of a cup or a contract, if this captain may start one with them."""
        if data.get('cup'):
            raise ValueError('Finish the cup or contract you are in first.')
        level=body.get('level')
        if level not in trial.LEVELS:
            raise ValueError('Choose a level.')
        return str(level),self.own_deck(data,body)

    def own_deck(self: 'Profiles', data: dict[str, Any], body: dict[str, Any]) -> Any:
        """The deck a request names, if it is legal and every card of it is the captain's."""
        deck=self.host.table.deck_spec(body.get('deck'))
        if not formats.verdict(self.host.table,deck,'bot')['legal'] or trial.short(data['captain']['owned'],deck):
            raise ValueError('This takes a whole deck of cards you own.')
        return deck

    def expedition(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Pay for an expedition. Its ways are drawn now and shown from the start, so that a deck can be planned for them."""
        level,deck=self.staked(data,body)
        if level==trial.LEVELS[-1]:
            raise ValueError('An expedition starts at Veteran or below.')
        self.credit(owner,f'cup:{owner}:{body["nonce"]}',-trial.CUP[level][0])
        data['cup']=dict(id=body['nonce'],level=level,deck=deck,played=[],token=None,against=[],route=trial.ways(level,secrets.SystemRandom()))
        return {}

    def route(self: 'Profiles', data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Choose the way at this stage. It can be changed until the match begins."""
        cup,way=data.get('cup'),body.get('way')
        if not cup or not cup.get('route') or cup['token'] or type(way) is not int or way not in (0,1):
            raise ValueError('There is no way to choose here.')
        stage=len(cup['played'])
        cup['against']=[*cup['against'][:stage],dict(cup['route'][stage][way],marks=way+1)]
        return {}

    def refit(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Change cards between two matches of a cup. Each new card costs Berries, and the Leader stays."""
        cup=data.get('cup')
        if not cup or cup.get('contract') or cup['token'] or not cup['played']:
            raise ValueError('Cards change between two matches of a cup.')
        deck=self.own_deck(data,body)
        old,new=(one if isinstance(one,dict) else self.host.meetings[one] for one in (cup['deck'],deck))
        if old['leader']!=new['leader']:
            raise ValueError('The Leader stays for the whole cup.')
        fresh=(Counter(dict(new['cards']))-Counter(dict(old['cards']))).total()
        if not fresh:
            raise ValueError('This is the deck you are playing.')
        self.credit(owner,f'refit:{owner}:{body["nonce"]}',-fresh*(trial.CUP[cup['level']][0]//trial.REFIT))
        cup['deck']=deck
        return {}

    def cup_enter(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Pay for a cup: the three rivals in a row at one level, with one deck of the captain's own cards."""
        level,deck=self.staked(data,body)
        self.credit(owner,f'cup:{owner}:{body["nonce"]}',-trial.CUP[level][0])
        data['cup']=dict(id=body['nonce'],level=level,deck=deck,played=[],token=None,
                         against=[dict(style=style,deck=trial.MEETINGS[f'{style} {level}'][0]) for style in trial.RIVALS])
        return {}

    def contract(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Stake Berries on one match under a rule. Each contract of a week pays once; a broken one can be tried again for a new stake."""
        level,deck=self.staked(data,body)
        _,offers=trial.contracts(date.today())
        task=next((one for one in offers if one['id']==body.get('contract')),None)
        if not task or task['id'] in data.get('contracts',[]):
            raise ValueError('That contract is not open.')
        spec=deck if isinstance(deck,dict) else dict(leader=self.host.meetings[deck]['leader'],cards=self.host.meetings[deck]['cards'])
        if not trial.allowed(self.host.table.library,task['rule'],spec):
            raise ValueError('This deck breaks the contract: '+trial.RULES[task['rule']]+'.')
        self.credit(owner,f'stake:{owner}:{body["nonce"]}',-trial.STAKES[level])
        data['cup']=dict(id=body['nonce'],level=level,deck=deck,played=[],token=None,contract=task,
                         against=[dict(style=task['style'],deck=trial.MEETINGS[f'{task["style"]} {level}'][0])])
        return {}

    def engrave(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Give one owned card a gold face, for good. It changes how the card looks and nothing else."""
        number,c=body.get('card'),data['captain']
        if not isinstance(number,str) or not c['owned'].get(number):
            raise ValueError('Choose a card you own.')
        if number in c.setdefault('engraved',[]):
            raise ValueError('This card is engraved already.')
        self.credit(owner,f'engrave:{owner}:{number}',-trial.ENGRAVE.get(self.host.table.library[number]['rarity'],trial.ENGRAVE['C']))
        c['engraved'].append(number)
        return {}

    def cup_round(self: 'Profiles', owner: str, data: dict[str, Any]) -> dict[str, Any]:
        """The next match of the captain's cup or contract, whatever decks the page named."""
        entry=self.read(owner)
        cup=entry.get('cup')
        if not cup:
            raise ValueError('Enter a cup or take a contract first.')
        if cup['token']:  # a match with a stake that was left counts as lost
            with self.db:
                self.cup_result(owner,entry,cup['token'],False,None)
                self.save(owner,entry)
            cup=entry.get('cup')
            if not cup:
                raise ValueError('The match you left was the last one.')
        if len(cup['played'])>=len(cup['against']):
            raise ValueError('Choose a way first.')
        rival=cup['against'][len(cup['played'])]
        waiting=self.host.meetings.get(rival['deck'])
        opponent=waiting or dict(leader=rival['deck'],cards=[list(row) for row in self.host.crews[rival['deck']].items()])
        return dict(data,mode='bot',deck=cup['deck'],opponent=opponent,style=rival['style'],level=rival.get('level',cup['level']),first='roll',seed=None)

    def cup_started(self: 'Profiles', owner: str, token: str) -> None:
        """Remember which match is the cup's."""
        entry=self.read(owner)
        entry['cup']['token']=token
        self.save(owner,entry)

    def in_cup(self: 'Profiles', owner: str, token: str | None) -> bool:
        """Whether this match belongs to a cup."""
        cup=self.read(owner).get('cup')
        return bool(cup and token and cup['token']==token)

    def cup_result(self: 'Profiles', owner: str, entry: dict[str, Any], token: str, win: bool, view: dict[str, Any] | None) -> None:
        """Count a match with a stake. The last one pays the prize and closes the cup or contract."""
        cup=entry.get('cup')
        if not cup or cup['token']!=token:
            return
        cup['played'].append(win)
        cup['token']=None
        route=cup.get('route')
        if len(cup['played'])<len(route or cup['against']) and not (route and cup['played'].count(False)>=trial.LOSSES):
            return
        del entry['cup']
        level,task,wins,again,proud,marks=cup['level'],cup.get('contract'),sum(cup['played']),False,False,0
        if task:
            done=bool(win and view and trial.kept(task['rule'],view))
            prize=trial.STAKES[level]*trial.PAYS if done else 0
            if done:
                entry['contracts']=[*entry.get('contracts',[]),task['id']][-60:]
                spec=cup['deck'] if isinstance(cup['deck'],dict) else self.host.meetings[cup['deck']]
                lead,crews=spec['leader'],entry.get('crews',{})
                seen={number for offer in crews.get(lead,{}).values() for number in offer['cards']}
                trial.won(entry,lead,task['id'],level,trial.three(self.host.table.library,lead,self.host.crews.get(lead,{}),entry['captain']['owned'],level,seen))
        else:
            marks=sum(rival.get('marks',0) for rival,won in zip(cup['against'],cup['played']) if won)
            prize=trial.CUP[level][0]*marks//trial.PER if route else trial.CUP[level][1][wins]
            week=trial.contracts(date.today())[0]
            swept=entry.get('swept',{}).get(week,[])
            name=f'expedition {level}' if route else level
            proud=marks>=trial.PROUD if route else wins==len(trial.RIVALS)
            again=name in swept
            if again:
                prize//=trial.AGAIN
            elif proud:
                entry['swept']={week:[*swept,name]}
        self.credit(owner,f'prize:{owner}:{cup["id"]}',prize)
        poster=trial.CLEARED[level] if proud and not again else None
        if poster:
            posters=entry['captain'].setdefault('posters',{})
            posters[poster]=posters.get(poster,0)+1
        entry['lastCup']=dict(id=cup['id'],token=token,level=level,played=cup['played'],prize=prize,poster=poster,**({'contract':task} if task else {}),**({'marks':marks} if route else {}))

    def look_again(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Three other recruits for one offer, for Berries; each further look at the same offer costs more."""
        lead,offer=trial.offered(data,body)
        looks=offer.get('looks',0)
        level=str(body['offer']).split()[1]
        seen={number for other in data['crews'][lead].values() for number in (*other['cards'],*other.get('past',()))}
        cards=trial.three(self.host.table.library,lead,self.host.crews.get(lead,{}),data['captain']['owned'],level,seen)
        if len(cards)<3:
            raise ValueError('There is nobody else to meet for this crew.')
        self.credit(owner,f'look:{owner}:{body["nonce"]}',-trial.LOOKS[min(looks,len(trial.LOOKS)-1)])
        offer.update(past=[*offer.get('past',[]),*offer['cards']],cards=cards,looks=looks+1)
        return {}

    def recruit(self: 'Profiles', owner: str, data: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Take one offered card: its copies join what the captain owns. Copies past a deck's limit turn into Berries."""
        lead,offer=trial.offered(data,body)
        if body.get('card') not in offer['cards']:
            raise ValueError('That recruit is not on offer.')
        _,paid=self.grant(data['captain'],[body['card']]*trial.COPIES)
        self.credit(owner,f'convert:{owner}:{body["nonce"]}',sum(paid))
        offer['card']=body['card']
        return dict(joined=body['card'],leader=lead)

    def crate(self: 'Profiles', owned: dict[str, int], lead: str) -> list[str]:
        """Six cards that suit one Leader, the last one Rare or better; those the captain lacks come first."""
        library=self.host.table.library
        if lead not in library or library[lead]['category']!='leader':
            raise ValueError('Choose the crew the crate is for.')
        pool=trial.suited(library,lead,self.host.crews.get(lead,{}))
        rng=secrets.SystemRandom()
        picks: list[str] = []
        for rarity in (*(rarity for rarity,count in trial.CRATE['slots'] for _ in range(count)),roll(rng,trial.CRATE['last'])):
            found=next((n for rarities in ((rarity,),('R','UC'),('C',)) if (n:=trial.draw(library,pool,owned,rarities,picks))),None)
            if not found:
                raise ValueError('There are no crates for this Leader yet.')
            picks.append(found)
        return picks

    def conditions(self: 'Profiles', state: dict[str, Any], seat: int) -> dict[str, Any]:
        """What a result says beside its outcome: whether this seat went first, once that was settled, and whom a Bot Match was against."""
        first=state['view'].get('first_seat')
        return {**({'first':first==seat} if first else {}),**faced(state['settings'])}

    @overload
    def draft(self: 'Profiles', owner: str, data: Any, launch: Literal[False] = False) -> dict[str, Any]: ...
    @overload
    def draft(self: 'Profiles', owner: str, data: Any, launch: Literal[True]) -> None: ...
    def draft(self: 'Profiles', owner: str, data: Any, launch: bool = False) -> dict[str, Any] | None:
        draft=data.get('draft')
        pool=formats.draft(self.host.table,draft,launch=launch)
        entry=self.read(owner)
        runs=entry.setdefault('drafts',{})
        edition=draft['edition']
        prior=runs.get(edition)
        version=prior['version'] if prior else 0
        if draft.get('version',0)!=version:
            raise ValueError('Draft changed on another device. Reload to continue.')
        old=prior and prior['seed']==draft['seed'] and ruled(prior)==ruled(draft)
        results=prior['results'] if old else {}
        if prior:
            outcomes=list(prior['results'].values())
            finished=outcomes.count(True)>=3 or outcomes.count(False)>=2
            if not finished and not old and len(prior['picks'])==formats.DRAFT_PICKS:
                finished=not formats.buildable(formats.draft(self.host.table,prior))
            if (finished and old and launch) or (not finished and not old):
                raise ValueError('Complete the current draft before replacing it.')
        if old and draft['picks'][:len(prior['picks'])]!=prior['picks']:
            raise ValueError('Cannot rewrite previous picks.')
        if launch:
            if not old or draft.get('picks')!=prior['picks'] or draft.get('opponent')!=len(results)%3:
                raise ValueError('Start from the active draft.')
            data['draft']=dict(draft,results=results)
            return
        chosen=draft.get('chosen',[])
        if (not isinstance(chosen,list) or len(chosen)>30 or any(not isinstance(n,str) or n not in pool['pool'] for n in chosen)
                or draft.get('leader') is not None and draft.get('leader') not in pool['leaders']):
            raise ValueError('Invalid draft selection.')
        if (old and len(draft['picks'])>len(prior['picks'])+1) or (not old and draft['picks']):
            raise ValueError('Choose one draft card at a time.')
        updated=dict(edition=edition,seed=draft['seed'],picks=draft['picks'],chosen=chosen,
                     leader=draft.get('leader'),results=results,version=version,**ruled(draft))
        if updated!=prior:
            updated['version']+=1
            runs[edition]=updated
            with self.db:
                self.save(owner,entry)
        return dict(pool,run=updated)

    def sealed_run(self: 'Profiles', owner: str, data: Any, launch: bool = False) -> dict[str, Any]:
        """A captain's Sealed run for one set, kept like a draft: a pack once opened stays open, and a run under way is never replaced."""
        run=data.get('pool')
        updated=pools.kept(self.host.table,run)
        entry=self.read(owner)
        runs=entry.setdefault('pools',{})
        prior=runs.get(updated['edition'])
        version=prior['version'] if prior else 0
        if run.get('version',0)!=version:
            raise ValueError('This run changed on another device. Reload to continue.')
        old=bool(prior) and (prior['seed'],prior['rules'])==(updated['seed'],updated['rules'])
        over=bool(prior) and pools.finished(prior)
        results=prior['results'] if old else {}
        if prior and (over and launch if old else not over):
            raise ValueError('Finish the Sealed run you have in this set before you start another.')
        if old and updated['opened']<prior['opened']:
            raise ValueError('A pack you opened stays open.')
        if launch:
            if not old or run.get('opponent')!=len(results)%pools.EVENT['captains']:
                raise ValueError('Start from the active Sealed run.')
            data['pool']=dict(run,results=results)
            return {}
        reply=pools.state(self.host.table,dict(updated,results=results),bool(data.get('build')))
        updated.update(results=results,version=version)
        if updated!=prior:
            updated['version']+=1
            runs[updated['edition']]=updated
            with self.db:
                self.save(owner,entry)
        return dict(reply,run=updated)

    def booster(self: 'Profiles', owned: dict[str, int], name: str) -> list[str]:
        """Twelve different cards from one set, slot by slot. A rarity the set lacks falls to the nearest lower one."""
        rule=STORE['pack']
        by: dict[str, list[str]] = {}
        for n,card in self.host.table.library.items():
            if card['set']==name:
                by.setdefault(card['rarity'],[]).append(n)
        rng=secrets.SystemRandom()
        picks: list[str] = []
        for slot in rule['slots']:
            for _ in range(slot['count']):
                rarity=roll(rng,slot['odds'])
                left=[n for n in by.get(rarity,[]) if n not in picks]
                while not left and rarity in rule['lower']:
                    rarity=rule['lower'][rarity]
                    left=[n for n in by.get(rarity,[]) if n not in picks]
                if rarity in rule['missingFirst']:
                    left=[n for n in left if not owned.get(n)] or left
                if not left:
                    raise ValueError('This set cannot fill a pack.')
                picks.append(rng.choice(left))
        return picks

    def promo(self: 'Profiles', owned: dict[str, int]) -> list[str]:
        """Twelve different cards from the pool no pack or starter deck sells, those the captain lacks first."""
        rng=secrets.SystemRandom()
        pool=self.host.table.shop['promo']
        lacking=[n for n in pool if not owned.get(n)]
        rest=[n for n in pool if owned.get(n)]
        size=STORE['promo']['size']
        picks=rng.sample(lacking,min(size,len(lacking)))
        return picks+rng.sample(rest,min(size-len(picks),len(rest)))

    def grant(self: 'Profiles', c: dict[str, Any], numbers: list[str]) -> tuple[list[bool], list[int]]:
        """Add copies. One past what a deck can hold is worth Berries, which the caller credits; owned copies are never touched."""
        library=self.host.table.library
        fresh: list[bool] = []
        paid: list[int] = []
        for n in numbers:
            card=library[n]
            have=c['owned'].get(n,0)
            fresh.append(not have)
            if have>=limit(card):
                paid.append(STORE['convert'].get(card['rarity'],STORE['convert']['C']))
            else:
                c['owned'][n]=have+1
                paid.append(0)
        return fresh,paid

    def count(self: 'Profiles', body: dict[str, Any], kind: str, free: bool) -> int:
        """How many packs one purchase opens: 1 unless a count of 1, 5 or 10 is sent for bought packs, not a free one."""
        if 'count' not in body:
            return 1
        value=body['count']
        if kind!='pack' or free:
            raise ValueError('Only bought packs come in a count.')
        if type(value) is not int or value not in STORE['pack']['counts']:
            raise ValueError('Buy '+', '.join(map(str,STORE['pack']['counts'][:-1]))+f" or {STORE['pack']['counts'][-1]} packs at a time.")
        return value

    def buy(self: 'Profiles', owner: str, c: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Spend Berries or Pearls, or an old free pack, on a pack, a starter deck or a sleeve or playmat. Never below 0."""
        shop=self.host.table.shop
        item=body.get('item')
        kind,_,key=item.partition(':') if isinstance(item,str) else ('','','')
        free=body.get('free') is True
        nonce=body['nonce']
        # A page from before Pearls sends no currency and pays in Berries.
        currency=body.get('currency','berries')
        if currency not in CURRENCIES:
            raise ValueError('Pay with '+' or '.join(map(named,CURRENCIES))+'.')
        if free and currency!='berries':
            raise ValueError('A free pack costs nothing.')
        count=self.count(body,kind,free)
        if kind=='pack':
            if key!='promo' and key not in shop['packs']:
                raise ValueError('That pack is not sold here.')
            if free and c['packs']<1:
                raise ValueError('No free packs left.')
            each=STORE['promo' if key=='promo' else 'pack']['price'] if currency=='berries' else pearl_price(kind,key)
        elif kind=='crate' and self.host.crossing and currency=='berries':
            each=trial.CRATE['price']
        elif kind=='starter':
            need=self.needs(key)
            if need is None:
                raise ValueError('That starter deck is not sold here.')
            if self.owns(c,f'starter:{key}'):
                raise ValueError('You already own this starter deck.')
            each=STORE['starter']['price'] if currency=='berries' else pearl_price(kind,key)
        elif kind in ('sleeve','mat') and key.isdigit() and STORE['styles']['free']<=int(key)<len(STORE['styles'][kind]):
            if item in c.get('styles',[]):
                raise ValueError('You already own this.')
            each=STORE['styles']['price'] if currency=='berries' else pearl_price(kind,key)
        else:
            raise ValueError('Choose something the store sells.')
        if each is None:
            raise ValueError(f'That is not sold for {named(currency)}.')
        price=0 if free else each*count
        # The spend and what it buys share the request's transaction: a refusal later rolls the spend back.
        self.credit(owner,f'buy:{owner}:{nonce}',-price,currency)
        if kind!='pack' and self.db.execute("SELECT 1 FROM orders WHERE captain=? AND item=? AND state IN ('created','waiting')",
                                            (owner,item)).fetchone():
            # A checkout for the same item is still open: the reconciler closes it as soon as this request is done.
            wake=getattr(self.host,'wake',None)
            if wake:
                wake.set()
        # Extra copies pay in the currency spent: Pearls never turn into Berries.
        back=(lambda paid:paid) if currency=='berries' else (lambda paid:[in_pearls(p) for p in paid])
        if kind=='pack':
            if free:
                c['packs']-=1
            opened=[]
            rng=secrets.SystemRandom()
            for _ in range(count):
                # Each pack is granted before the next is drawn, so missing-first sees the cards of earlier packs.
                numbers=self.promo(c['owned']) if key=='promo' else self.booster(c['owned'],key)
                fresh,paid=self.grant(c,numbers)
                one=dict(picks=numbers,fresh=fresh,**{currency:back(paid)})
                if key!='promo':
                    one.update(self.posters(c,rng))
                opened.append(one)
            self.credit(owner,f'convert:{owner}:{nonce}',sum(sum(p[currency]) for p in opened),currency)
            # One pack keeps the shape saved captains already have; several are listed in order.
            c['last']=dict(id=nonce,kind='pack',set=key,name='Promo pack' if key=='promo' else key,
                           **(opened[0] if count==1 else dict(packs=opened)))
            return dict(opened=c['last'])
        if kind=='crate':
            numbers=self.crate(c['owned'],key)
            fresh,paid=self.grant(c,numbers)
            self.credit(owner,f'convert:{owner}:{nonce}',sum(paid))
            c['last']=dict(id=nonce,kind='pack',set=key,name='Crew crate',picks=numbers,fresh=fresh,berries=paid)
            return dict(opened=c['last'])
        if kind=='starter':
            numbers=[n for n,q in need.items() for _ in range(q)]
            fresh,paid=self.grant(c,numbers)
            self.credit(owner,f'convert:{owner}:{nonce}',sum(back(paid)),currency)
            c.setdefault('bought',{})[key]=True
            return dict(opened=dict(kind='starter',set=key,picks=numbers,fresh=fresh,**{currency:back(paid)}))
        c.setdefault('styles',[]).append(item)
        return {}

    def posters(self: 'Profiles', c: dict[str, Any], rng: Any) -> dict[str, list[str]]:
        """One set pack opened: the poster it may hold, and those the counter gives every few packs. Both are kept."""
        extra=found(rng,STORE['posters']['pack'])
        c['packsOpened']=c.get('packsOpened',0)+1
        given=earned(c['packsOpened'])
        held=c.setdefault('posters',{})
        for rarity in ([extra] if extra else [])+given:
            held[rarity]=held.get(rarity,0)+1
        return dict(found=[extra] if extra else [],earned=given)

    def redeem(self: 'Profiles', c: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """Turn one poster into one copy of the chosen card of its rarity. Never past a deck's copies, never below 0 posters."""
        number=body.get('card')
        card=self.host.table.library.get(number) if isinstance(number,str) else None
        rarity=poster_for(card) if card else None
        if not card or not rarity:
            raise ValueError('No poster turns into that card.')
        if c['owned'].get(number,0)>=limit(card):
            raise ValueError('You have as many copies of this card as a deck can hold.')
        held=c.setdefault('posters',{})
        if held.get(rarity,0)<1:
            raise ValueError('You have no poster of that rarity.')
        held[rarity]-=1
        c['owned'][number]=c['owned'].get(number,0)+1
        return dict(redeemed=number,rarity=rarity)

    def request(self,body):
        proof=device_hash(body.get('device'))
        op=body.get('op')
        owner=self.lookup(proof)
        if owner:
            self.seen[owner]=time.time()
        now=time.monotonic()
        self.pairs={k:v for k,v in self.pairs.items() if v[1]>now}
        with self.db:
            if op=='enable' and not owner:
                owner=proof[:16].upper()
                if self.db.execute('SELECT 1 FROM captains WHERE id=?',(owner,)).fetchone():
                    raise ValueError('This device was disconnected. Pair it again to resume.')
                data=self.library(body) if 'library' in body and not self.host.public else self.initial(body)
                if self.host.crossing and not self.host.public:
                    data=self.aboard(data)
                self.db.execute('INSERT INTO captains VALUES(?,?)',(owner,json.dumps(data)))
                self.db.execute('INSERT INTO devices VALUES(?,?)',(proof,owner))
                if self.host.public and body.get('_proof'):
                    conduct.set_login(self.db,owner,body['login'],body['_proof'])
            if op in ('sign-in','set-login','sign-out') and not self.host.public:
                raise ValueError('This host has no sign-in names. Use a device code.')
            if op in ('sign-in','set-login') and not body.get('_proof'):
                raise ValueError(conduct.NO_MATCH)
            if op=='set-login' and owner:
                conduct.set_login(self.db,owner,body['login'],body['_proof'])
            if op=='sign-out' and owner:
                if self.live(owner):
                    raise ValueError('Finish your current battle first.')
                others=self.db.execute('SELECT 1 FROM devices WHERE captain=? AND proof!=?',(owner,proof)).fetchone()
                if not others and not conduct.login_of(self.db,owner):
                    raise ValueError('Set a sign-in name first, or nobody could open this captain again.')
                self.db.execute('DELETE FROM devices WHERE proof=?',(proof,))
                return dict(left=True)
            if op=='recover':
                if owner:
                    raise ValueError('Use a device that is not linked.')
                code=str(body.get('code','')).strip().upper()
                hashed=hashlib.sha256(code.encode()).hexdigest()
                row=self.db.execute('SELECT captain FROM recovery WHERE proof=?',(hashed,)).fetchone()
                if not row:
                    raise ValueError('Recovery key invalid or already used.')
                owner=row[0]
                self.db.execute('DELETE FROM recovery WHERE captain=?',(owner,))
                self.db.execute('DELETE FROM logins WHERE captain=?',(owner,))  # whoever had the password is out too
                self.db.execute('DELETE FROM devices WHERE captain=?',(owner,))
                self.db.execute('INSERT INTO devices VALUES(?,?)',(proof,owner))
                self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
            if op in ('link','sign-in'):
                code=str(body.get('code','')).strip().upper()
                if op=='link' and code not in self.pairs:
                    raise ValueError('Pairing code expired or already used.')
                target=self.pairs[code][0] if op=='link' else conduct.signed_in(self.db,body['login'],body['_proof'])
                if owner and self.live(owner):
                    raise ValueError('Finish your current battle first.')
                self.pairs.pop(code,None)
                if owner!=target:
                    # A linked device may switch captains. The one it leaves goes only if nobody has used it.
                    self.db.execute('DELETE FROM devices WHERE proof=?',(proof,))
                    self.db.execute('INSERT INTO devices VALUES(?,?)',(proof,target))
                    if owner and self.untouched(owner):
                        self.remove(owner)
                owner=target
            if not owner:
                raise ValueError('Link this device to the host first.')
            data=self.read(owner)
            if op=='read' and body.get('revision')==data['revision'] and body.get('owner')==owner:
                return dict(unchanged=True,seat=self.live(owner),solo=self.host.solo_summary(owner),
                    devices=self.db.execute('SELECT count(*) FROM devices WHERE captain=?',(owner,)).fetchone()[0])
            result={}
            if op=='recovery-key':
                code=secrets.token_hex(24).upper()
                hashed=hashlib.sha256(code.encode()).hexdigest()
                self.db.execute('INSERT OR REPLACE INTO recovery VALUES(?,?)',(hashed,owner))
                return dict(code=code)
            if op=='pair':
                return self.pair(owner)
            if op in ('blocked','unblock'):
                if op=='unblock':
                    conduct.unblock(self.db,owner,str(body.get('other')))
                return dict(blocked=conduct.blocked(self.db,owner))
            if op=='orders':
                return dict(orders=self.orders(owner),payments=self.setting()['mode'])
            if op in ('revoke','delete'):
                self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
                if op=='delete':
                    if self.live(owner) or body.get('confirm')!=owner:
                        raise ValueError('Leave the table and confirm deletion first.')
                    self.remove(owner)
                    return dict(deleted=True)
                self.db.execute('DELETE FROM devices WHERE captain=? AND proof!=?',(owner,proof))
                self.db.execute('DELETE FROM recovery WHERE captain=?',(owner,))
            elif op in ('deck','remove-deck','style','buy','claim','swap','order','poster','course','recruit','look','cup','expedition','route','refit','contract','engrave'):
                nonce=body.get('nonce')
                if not isinstance(nonce,str) or not re.fullmatch('[0-9a-f]{32}',nonce):
                    raise ValueError('Missing change identifier.')
                # The device and the host's own fields (the page's origin) are left out: a retry may come from another device.
                signature=hashlib.sha256(json.dumps({k:v for k,v in body.items() if k!='device' and not k.startswith('_')},
                                                     sort_keys=True).encode()).hexdigest()
                prior=self.db.execute('SELECT outcome FROM receipts WHERE captain=? AND nonce=?',(owner,nonce)).fetchone()
                if prior:
                    receipt=json.loads(prior[0])
                    if receipt.get('signature')!=signature:
                        raise ValueError('Change identifier already used for a different request.')
                    result=receipt['result']
                else:
                    result=self.mutate(op,data,body,owner)
                    self.save(owner,data)
                    self.db.execute('INSERT INTO receipts VALUES(?,?,?)',(owner,nonce,json.dumps(dict(signature=signature,result=result))))
            elif op not in ('enable','link','read','recover','sign-in','set-login'):
                raise ValueError('Unknown profile operation.')
            count=self.db.execute('SELECT count(*) FROM devices WHERE captain=?',(owner,)).fetchone()[0]
            return dict(profile=self.shown(owner,data),owner=owner,devices=count,seat=self.live(owner),
                        solo=self.host.solo_summary(owner),payments=self.setting()['mode'],
                        **({'login':conduct.login_of(self.db,owner)} if self.host.public else {}),**result)

    def mutate(self: 'Profiles', op: str, data: dict[str, Any], body: dict[str, Any], owner: str) -> dict[str, Any]:
        """One change to a captain's record, inside the nonce receipt: a retried request is answered, never repeated."""
        if op=='deck':
            deck=self.deck(body.get('entry'),data['captain']['owned'])
            old=data['decks'].get(deck['id'])
            conflict=bool(old and body.get('version')!=old['version'])
            if conflict:
                deck.update(id=secrets.token_hex(16),name=deck['name'][:86]+' (conflict)')
            if len(data['decks'])>=200 and (conflict or not old):
                raise ValueError('The deck library is full.')
            deck['version']=data['revision']+1
            data['decks'][deck['id']]=deck
            return dict(conflict=conflict,saved=deck['id'])
        if op=='remove-deck':
            # The version the player saw must still be the saved one, so an edit made on another device is never lost.
            key=body.get('id')
            old=data['decks'].get(key) if isinstance(key,str) else None
            if not old:
                raise ValueError('That deck is no longer saved.')
            if type(body.get('version')) is not int or body['version']!=old['version']:
                raise ValueError('This deck changed on another device. Reload before deleting it.')
            del data['decks'][key]
            return dict(removed=key)
        if op=='style':
            if body.get('version')!=data['appearance']:
                raise ValueError('Captain changed elsewhere. Refresh before editing.')
            data['captain'].update(self.appearance(body.get('captain'),data['captain'].get('styles',[])))
            data['appearance']=data['revision']+1
            return {}
        if op=='buy':
            return self.buy(owner,data['captain'],body)
        if op in ('recruit','look','cup','expedition','route','refit','contract','engrave') and not self.host.crossing:
            raise ValueError('Unknown profile operation.')
        if op=='recruit':
            return self.recruit(owner,data,body)
        if op=='look':
            return self.look_again(owner,data,body)
        if op=='cup':
            return self.cup_enter(owner,data,body)
        if op=='expedition':
            return self.expedition(owner,data,body)
        if op=='route':
            return self.route(data,body)
        if op=='refit':
            return self.refit(owner,data,body)
        if op=='contract':
            return self.contract(owner,data,body)
        if op=='engrave':
            return self.engrave(owner,data,body)
        if op=='poster':
            return self.redeem(data['captain'],body)
        if op=='order':
            return self.order(owner,data,body)
        if op=='course':
            # A text read, or the pointer on the main menu put away or called back. A guided game is marked by the host itself (learned).
            step,on=body.get('step'),body.get('on')
            if not isinstance(step,str) or step not in COURSE_MARKS or step.startswith('game:') or type(on) is not bool:
                raise ValueError('Unknown step of the course.')
            marks={k:True for k in (*data['captain'].get('course',{}),step) if on or k!=step}
            data['captain'].pop('course',None)
            if marks:
                data['captain']['course']=marks
            return {}
        if op=='swap':
            from datetime import date
            today=date.today().isoformat()
            if data.get('swap')==today or 'day-'+today in data['captain']['claimed']:
                raise ValueError('Daily swap unavailable.')
            data['swap']=today
            return {}
        return self.claim(owner,data,body.get('claim'))

    def claim(self: 'Profiles', owner: str, data: dict[str, Any], key: Any) -> dict[str, int]:
        """A bounty or a finished set, paid once into the ledger."""
        # Lessons never count toward a bounty, nor results brought in with a library: only games this host recorded.
        games=[g for g in data['results'] if g['mode']!='guided' and not g.get('brought')]
        goals={'First voyage':bool(games),'Draft crew':any(g['mode'] in formats.RUNS for g in games),'Helmsman':sum(g['result']['winner']==g['seat'] for g in games)>=3,
               'New waters':len({g['mode'] for g in games})>=3,'Captain':len({g['you'] for g in games})>=5}
        today=date.today()
        week=today-timedelta(days=today.weekday())
        eligible=[(datetime.fromtimestamp(g['finished']/1000).date(),g) for g in games
                  if g['result']['reason']!='concession']
        daily=[g for d,g in eligible if d==today]
        goals['day-'+today.isoformat()]=[len(daily)>=2,any(g['result']['winner']==g['seat'] for g in daily),
            len({g['you'] for g in daily})>=2][((today-date(1970,1,1)).days+int(data.get('swap')==today.isoformat()))%3]
        goals['week-'+week.isoformat()]=self.chest(games,datetime.combine(week,datetime.min.time()).timestamp())>=3
        goals['month-'+today.isoformat()[:7]]=sum(d.replace(day=1)==today.replace(day=1) for d,_ in eligible)>=10
        c=data['captain']
        if isinstance(key,str) and key.startswith('set:'):
            # A finished set pays once. Cards the set gains later never take the claim back.
            cards=[n for n,card in self.host.table.library.items() if card['set']==key[4:]]
            if key in c['claimed']:
                raise ValueError('That set reward is already claimed.')
            if not cards or any(not c['owned'].get(n) for n in cards):
                raise ValueError('Collect one copy of every card in the set first.')
            # The reward pays only for cards gained on this host, not for those the captain arrived with.
            came=set(c.get('arrived',[]))
            gained=[n for n in cards if n not in came]
            if not gained:
                raise ValueError('Nothing to claim: every card of this set came with this captain, and the reward is only for cards gained here.')
            c['claimed'][key]=True
            paid=STORE['complete']*len(gained)
        elif not isinstance(key,str) or not goals.get(key) or key in c['claimed']:
            raise ValueError('Bounty is unavailable or already claimed.')
        else:
            c['claimed'][key]=True
            paid=bounty(key)
        self.credit(owner,f'claim:{owner}:{key}',paid)
        return dict(paid=paid)
