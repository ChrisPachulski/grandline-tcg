"""Opt-in private captain profiles. No external identity service or directory."""
import hashlib
import json
import re
import secrets
import time
from collections.abc import Callable
from typing import Any, Literal, cast, overload

if __package__:
    from . import formats, friends
else:
    import formats, friends

PACKS=(('Sunrise','Red','Yellow'),('Deep sea','Blue','Purple'),('Wild tide','Green','Black'))
DAY=re.compile('[0-9]{4}-[0-9]{2}-[0-9]{2}')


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
        """)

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

    def live(self,owner):
        for code,room in self.host.table.rooms.rooms.items():
            for player in room['players']:
                if player.get('captain')==owner and not player.get('released'):
                    return dict(code=code,key=player['key'],started=bool(room['game']))
        return None

    def identify(self,body):
        # Never take a client-supplied internal owner or drain flag.
        data={k:v for k,v in body.items() if not k.startswith('_')}
        proof=data.pop('profileDevice',None)
        owner=self.lookup(device_hash(proof)) if proof else None
        if proof and not owner:
            raise ValueError('This device is no longer linked.')
        if owner:
            self.seen[owner]=time.time()
            data['_captain']=owner
            record=self.read(owner)
            data.update(name=record['captain']['name'],face=record['captain']['face'])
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

    def deck(self,entry):
        if not isinstance(entry,dict) or not isinstance(entry.get('name'),str):
            raise ValueError('Expected a named deck.')
        key=entry.get('id')
        if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{32}',key):
            raise ValueError('Invalid deck identifier.')
        spec=self.host.table.deck_spec(entry.get('deck'))
        if not isinstance(spec,dict):
            raise ValueError('Save a copy of the starter first.')
        verdict=formats.verdict(self.host.table,spec)
        return dict(id=key,name=entry['name'][:100],deck=spec,legal=verdict['legal'],dirty=False)

    def appearance(self,values):
        if not isinstance(values,dict):
            raise ValueError('Missing captain.')
        name=values.get('name')
        face=values.get('face')
        if (not isinstance(name,str) or not name.strip() or len(name)>18
                or not isinstance(face,str) or face not in self.host.table.library):
            raise ValueError('Invalid captain name or portrait.')
        options={k:values.get(k,0) for k in ('sky','mat','sleeve')}
        if any(type(v) is not int or v not in range(3) for v in options.values()):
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
        decks={d['id']:dict(d,version=1) for d in map(self.deck,lists)}
        if len(decks)!=len(lists):
            raise ValueError('Duplicate deck IDs.')
        # Preserve the chosen local starting balance for private play only.
        xp,packs=c.get('xp',0),c.get('packs',1)
        if any(type(x) is not int or not 0<=x<=100000000 for x in (xp,packs)):
            raise ValueError('Invalid opening balance.')
        return dict(revision=1,appearance=1,captain=dict(appearance,owned=owned,xp=xp,packs=packs,
                     started=True,awards={},claimed={}),decks=decks,rank=0,results=[])

    def library(self: 'Profiles', body: dict) -> dict:
        """A whole browser library, sent once: captain, decks, results, ranks and drafts."""
        lib=body.get('library')
        if not isinstance(lib,dict):
            raise ValueError('Missing library.')
        voyage=moved('Voyage',self.voyage,lib.get('voyage') or {})
        record=dict(revision=1,appearance=1,captain=moved('Captain',self.captain,lib.get('captain')),
                    decks=moved('Decks',self.decks,lib.get('decks') or []),rank=voyage['deck'],draftRank=voyage['draft'],
                    results=moved('History',lambda m:self.history(m,voyage['receipts']),lib.get('matches') or []),
                    drafts=moved('Drafts',self.drafts,lib.get('drafts') or {}),used=time.time())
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
        xp,packs=c.get('xp',0),c.get('packs',1)
        if not whole(xp,0,100000000) or not whole(packs,0,100000):
            raise ValueError('unreadable balance')
        captain=dict(appearance,owned=owned,xp=xp,packs=packs,started=True,awards=awards,claimed=claimed)
        if last:
            captain['last']=dict(name=last['name'],picks=last['picks'])
        return captain

    def decks(self: 'Profiles', lists: Any) -> dict:
        """Saved decks by id, each checked by the engine."""
        if not isinstance(lists,list) or len(lists)>200:
            raise ValueError('too many decks')
        decks={d['id']:dict(d,version=1) for d in map(self.deck,lists)}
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
                    or not text(m.get('you'),20) or not text(m.get('opponent'),20) or not whole(m.get('finished'),0,10**14)):
                raise ValueError('unreadable match')
            extra=ticket(receipts.get(m['token']))
            rows.setdefault(m['token'],dict(token=m['token'],mode=mode,seat=seat,result=outcome(m['result']),
                turn=m.get('turn',0),finished=m['finished'],you=m['you'],opponent=m['opponent'],
                name=(extra['name'] or 'Opponent') if human else 'Computer',face=extra['face'] or m['opponent'],
                before=extra['before'],after=extra['after'],human=human))
        for token,r in receipts.items():
            if token in rows:
                continue
            if (not text(token,64) or not isinstance(r,dict) or not text(r.get('mode'),24) or not text(r.get('you'),20)
                    or not whole(r.get('completed',0),0,10**14) or not whole(r.get('turn',0),0,10000)):
                raise ValueError('unreadable receipt')
            draw=bool(r.get('draw'))
            extra=ticket(r)
            rows[token]=dict(token=token,mode=r['mode'],seat=1,
                result=dict(draw=draw,winner=0 if draw else 1 if r.get('won') else 2,
                            reason='concession' if r.get('conceded') else 'imported'),
                turn=r.get('turn',0),finished=r.get('completed',0),you=r['you'],opponent=None,
                name=extra['name'] or 'Computer',face=extra['face'],before=extra['before'],after=extra['after'],
                human=bool(extra['name']),unlisted=True)
        return sorted(rows.values(),key=lambda row:row['finished'])

    def drafts(self: 'Profiles', runs: Any) -> dict:
        """Both drafts replayed from their seeds; picks, chosen cards and Leader must fit the pool."""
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
                               results=results,version=1)
        return kept

    def untouched(self: 'Profiles', owner: str) -> bool:
        """Only a captain nobody has used yet may be removed when its last device moves to another captain."""
        record=self.read(owner)
        c=record['captain']
        solo=self.host.solos.get(owner)
        book=self.host.table.rooms.friends
        return (not self.db.execute('SELECT 1 FROM devices WHERE captain=?',(owner,)).fetchone()
                and c['xp']==0 and c['packs']==1 and not c.get('awards') and not c.get('claimed') and not c.get('last')
                and c['owned']==starter_collection(self.host.table) and not record['results'] and not record['decks']
                and not record.get('drafts') and not record.get('rank') and not record.get('draftRank')
                and not (solo and solo.game) and not any(owner in k.split(':') for k in [*book.links,*book.pending]))

    def remove(self: 'Profiles', owner: str) -> None:
        """Delete a captain with its pairing codes, solo game and friendships."""
        self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
        solo=self.host.solos.pop(owner,None)
        if solo and solo.game:
            solo.call('end',game=solo.game)
        book=self.host.table.rooms.friends
        book.links={k:v for k,v in book.links.items() if owner not in k.split(':')}
        book.pending={k:v for k,v in book.pending.items() if owner not in k.split(':')}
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
            c['xp']+=amount
            c['packs']+=1
            c['awards'][token]=amount
            track='draftRank' if mode=='draft' else 'rank'
            before=entry.get(track,0)
            if mode=='draft':
                run=entry['drafts'][state['settings']['draft']['edition']]
                run['results'][token]=None if result['draw'] else win
                run['version']+=1
                entry['draftRank']=before
            if (mode.endswith('_ranked') or mode=='draft') and not result['draw']:
                entry[track]=min(96,before+(1 if win else -1 if before%6 else 0))
            entry['results'].append(dict(token=token,mode=mode,seat=seat,result=result,
                turn=state['view']['turn'],finished=stamp,you=player['leader'],opponent=other['leader'],
                name=other['name'],face=other['face'],before=before,after=entry[track],human='players' in state))
            self.save(owner,entry)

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
        old=prior and prior['seed']==draft['seed']
        results=prior['results'] if old else {}
        if prior:
            outcomes=list(prior['results'].values())
            finished=outcomes.count(True)>=3 or outcomes.count(False)>=2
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
                     leader=draft.get('leader'),results=results,version=version)
        if updated!=prior:
            updated['version']+=1
            runs[edition]=updated
            with self.db:
                self.save(owner,entry)
        return dict(pool,run=updated)

    def open_pack(self,c,index):
        if type(index) is not int or not 0<=index<len(PACKS) or c['packs']<1:
            raise ValueError('No available pack of this type.')
        name,*colors=PACKS[index]
        pool=[n for n,card in self.host.table.library.items() if not card['banned']
              and any(color in colors for color in card['colors'])]
        picks=[]
        for _ in range(5):
            n=secrets.choice([k for k in pool if not c['owned'].get(k)] or pool)
            picks.append(n)
            pool.remove(n)
            c['owned'][n]=c['owned'].get(n,0)+1
        c['packs']-=1
        c['last']=dict(name=name,picks=picks)
        return c['last']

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
                data=self.library(body) if 'library' in body else self.initial(body)
                self.db.execute('INSERT INTO captains VALUES(?,?)',(owner,json.dumps(data)))
                self.db.execute('INSERT INTO devices VALUES(?,?)',(proof,owner))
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
                self.db.execute('DELETE FROM devices WHERE captain=?',(owner,))
                self.db.execute('INSERT INTO devices VALUES(?,?)',(proof,owner))
                self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
            if op=='link':
                code=str(body.get('code','')).strip().upper()
                if code not in self.pairs:
                    raise ValueError('Pairing code expired or already used.')
                if owner and self.live(owner):
                    raise ValueError('Finish your current battle first.')
                target=self.pairs.pop(code)[0]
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
            if op in ('revoke','delete'):
                self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
                if op=='delete':
                    if self.live(owner) or body.get('confirm')!=owner:
                        raise ValueError('Leave the table and confirm deletion first.')
                    self.remove(owner)
                    return dict(deleted=True)
                self.db.execute('DELETE FROM devices WHERE captain=? AND proof!=?',(owner,proof))
                self.db.execute('DELETE FROM recovery WHERE captain=?',(owner,))
            elif op in ('deck','remove-deck','style','pack','claim','swap'):
                nonce=body.get('nonce')
                if not isinstance(nonce,str) or not re.fullmatch('[0-9a-f]{32}',nonce):
                    raise ValueError('Missing change identifier.')
                signature=hashlib.sha256(json.dumps({k:v for k,v in body.items() if k!='device'},
                                                     sort_keys=True).encode()).hexdigest()
                prior=self.db.execute('SELECT outcome FROM receipts WHERE captain=? AND nonce=?',(owner,nonce)).fetchone()
                if prior:
                    receipt=json.loads(prior[0])
                    if receipt.get('signature')!=signature:
                        raise ValueError('Change identifier already used for a different request.')
                    result=receipt['result']
                else:
                    result=self.mutate(op,data,body)
                    self.save(owner,data)
                    self.db.execute('INSERT INTO receipts VALUES(?,?,?)',(owner,nonce,json.dumps(dict(signature=signature,result=result))))
            elif op not in ('enable','link','read','recover'):
                raise ValueError('Unknown profile operation.')
            count=self.db.execute('SELECT count(*) FROM devices WHERE captain=?',(owner,)).fetchone()[0]
            return dict(profile=data,owner=owner,devices=count,seat=self.live(owner),solo=self.host.solo_summary(owner),**result)

    def mutate(self,op,data,body):
        if op=='deck':
            deck=self.deck(body.get('entry'))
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
            data['captain'].update(self.appearance(body.get('captain')))
            data['appearance']=data['revision']+1
            return {}
        if op=='pack':
            return dict(pull=self.open_pack(data['captain'],body.get('index')))
        if op=='swap':
            from datetime import date
            today=date.today().isoformat()
            if data.get('swap')==today or 'day-'+today in data['captain']['claimed']:
                raise ValueError('Daily swap unavailable.')
            data['swap']=today
            return {}
        return self.claim(data,body.get('claim'))

    def claim(self,data,key):
        from datetime import date, datetime, timedelta
        games=[g for g in data['results'] if g['mode']!='guided']  # lessons never count toward a bounty
        goals={'First voyage':bool(games),'Draft crew':any(g['mode']=='draft' for g in games),'Helmsman':sum(g['result']['winner']==g['seat'] for g in games)>=3,
               'New waters':len({g['mode'] for g in games})>=3,'Captain':len({g['you'] for g in games})>=5}
        today=date.today()
        week=today-timedelta(days=today.weekday())
        eligible=[(datetime.fromtimestamp(g['finished']/1000).date(),g) for g in games
                  if g['result']['reason']!='concession']
        daily=[g for d,g in eligible if d==today]
        goals['day-'+today.isoformat()]=[len(daily)>=2,any(g['result']['winner']==g['seat'] for g in daily),
            len({g['you'] for g in daily})>=2][((today-date(1970,1,1)).days+int(data.get('swap')==today.isoformat()))%3]
        goals['week-'+week.isoformat()]=sum(d>=week and g['result']['winner']==g['seat']
                and g['mode'] in ('standard','extra','draft','standard_ranked','extra_ranked') for d,g in eligible)>=3
        goals['month-'+today.isoformat()[:7]]=sum(d.replace(day=1)==today.replace(day=1) for d,_ in eligible)>=10
        if not isinstance(key,str) or not goals.get(key) or key in data['captain']['claimed']:
            raise ValueError('Bounty is unavailable or already claimed.')
        data['captain']['claimed'][key]=True
        data['captain']['packs']+=1
        return {}
