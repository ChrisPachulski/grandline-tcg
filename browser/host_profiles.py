"""Opt-in private captain profiles. No external identity service or directory."""
import hashlib
import json
import re
import secrets
import time

if __package__:
    from . import formats, friends
else:
    import formats, friends

PACKS=(('Sunrise','Red','Yellow'),('Deep sea','Blue','Purple'),('Wild tide','Green','Black'))


def device_hash(value):
    friends.tag(value)  # validate before decoding
    return hashlib.sha256(bytes.fromhex(value)).hexdigest()


class Profiles:
    def __init__(self,host):
        self.host=host
        self.db=host.db
        self.pairs={}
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
        if any(type(v)!=int or v not in range(3) for v in options.values()):
            raise ValueError('Invalid captain style.')
        return dict(name=name.strip(),face=face,**options)

    def initial(self,body):
        c=body.get('captain')
        appearance=self.appearance(c)
        owned=c.get('owned',{})
        if not isinstance(owned,dict) or any(n not in self.host.table.library or type(q)!=int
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
        if any(type(x)!=int or not 0<=x<=100000000 for x in (xp,packs)):
            raise ValueError('Invalid opening balance.')
        return dict(revision=1,appearance=1,captain=dict(appearance,owned=owned,xp=xp,packs=packs,
                     started=True,awards={},claimed={}),decks=decks,rank=0,results=[])

    def settle(self,room,state,stamp):
        result=state['view']['result']
        mode=state['settings'].get('mode','friendly')
        for seat,player in enumerate(room['players'],1):
            owner=player.get('captain')
            if not owner:
                continue
            entry=self.read(owner)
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

    def draft(self,owner,data,launch=False):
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
        if type(index)!=int or not 0<=index<len(PACKS) or c['packs']<1:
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
        now=time.monotonic()
        self.pairs={k:v for k,v in self.pairs.items() if v[1]>now}
        with self.db:
            if op=='enable' and not owner:
                owner=proof[:16].upper()
                if self.db.execute('SELECT 1 FROM captains WHERE id=?',(owner,)).fetchone():
                    raise ValueError('This device was disconnected. Pair it again to resume.')
                data=self.initial(body)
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
            if op=='link' and owner:
                raise ValueError('Device already linked. Refresh this captain.')
            if op=='link' and not owner:
                code=str(body.get('code','')).strip().upper()
                if code not in self.pairs:
                    raise ValueError('Pairing code expired or already used.')
                owner=self.pairs.pop(code)[0]
                self.db.execute('INSERT INTO devices VALUES(?,?)',(proof,owner))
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
                self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
                code=secrets.token_hex(8).upper()
                self.pairs[code]=(owner,now+120)
                return dict(code=code,expires=120)
            if op in ('revoke','delete'):
                self.pairs={k:v for k,v in self.pairs.items() if v[0]!=owner}
                if op=='delete':
                    if self.live(owner) or body.get('confirm')!=owner:
                        raise ValueError('Leave the table and confirm deletion first.')
                    solo=self.host.solos.pop(owner,None)
                    if solo and solo.game:
                        solo.call('end',game=solo.game)
                    book=self.host.table.rooms.friends
                    book.links={k:v for k,v in book.links.items() if owner not in k.split(':')}
                    book.pending={k:v for k,v in book.pending.items() if owner not in k.split(':')}
                    self.db.execute('DELETE FROM captains WHERE id=?',(owner,))
                    self.host.checkpoint()
                    return dict(deleted=True)
                self.db.execute('DELETE FROM devices WHERE captain=? AND proof!=?',(owner,proof))
                self.db.execute('DELETE FROM recovery WHERE captain=?',(owner,))
            elif op in ('deck','style','pack','claim','swap'):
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
        games=data['results']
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
