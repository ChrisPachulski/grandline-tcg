"""Mutual, device-local friend cards for one trusted Grandline host.

There is no public directory. Only contacts who know a player's public tag
can ask to connect. The host persists relationships, never device proofs,
decks or seat keys. The caller holds the table lock for each operation.
"""
import hashlib
import json
import re
import secrets
import time

if __package__:
    from . import operations, play
else:
    import operations, play


def tag(proof):
    if not isinstance(proof,str) or not re.fullmatch('[0-9a-f]{64}',proof):
        raise ValueError('Reconnect this device to use Friends.')
    return hashlib.sha256(bytes.fromhex(proof)).hexdigest()[:16].upper()


class Book:
    def __init__(self, rooms, path=None):
        self.rooms=rooms
        self.path=path
        self.links={}
        self.seen={}
        self.pending={}
        self.loaded=False

    def load(self):
        if self.loaded:
            return
        if self.path and self.path.exists():
            data=json.loads(self.path.read_text())
            if (not isinstance(data,dict) or data.get('schema')!=1 or not isinstance(data.get('links'),dict)
                    or not all(isinstance(row,dict) and set(row)=={'from','to','accepted','names'}
                               and isinstance(row['names'],dict) and type(row['accepted']) is bool
                               and all(isinstance(row[k],str) and re.fullmatch('[A-F0-9]{16}',row[k])
                                       for k in ('from','to'))
                               and key==':'.join(sorted([row['from'],row['to']]))
                               for key,row in data['links'].items())):
                raise ValueError('Cannot read friend list. Original file preserved.')
            self.links=data['links']
        self.loaded=True

    def update(self,data):
        self.load()
        me=(data.get('_tag') if self.rooms.table.host else None) or tag(data.get('device'))
        other=data.get('friend','')
        task=data.get('action','list')
        now=time.monotonic()
        if not isinstance(other,str):
            raise ValueError('Invalid friend tag.')
        other=other.strip().upper()
        if task!='list' and (not re.fullmatch('[A-F0-9]{16}',other) or me==other):
            raise ValueError('Enter a different captain’s 16-character tag.')
        name=str(data.get('name') or 'Captain').strip()[:18] or 'Captain'
        key=':'.join(sorted([me,other]))
        row=self.links.get(key)
        self.seen={p:t for p,t in self.seen.items() if now-t<15}
        self.seen[me]=now
        self.pending={k:v for k,v in self.pending.items() if now-v['time']<90}
        if task not in ('list','remove','cancel') and self.rooms.apart(me,other):
            raise ValueError('This captain cannot be added.')
        if task in ('request','accept','remove'):
            updated=dict(self.links)
            if task=='request':
                if row:
                    raise ValueError('Already on your friend list.')
                if len(updated)>=2048 or any(sum(p in edge.split(':') for edge in updated)>=64 for p in (me,other)):
                    raise ValueError('Friend list full.')
                updated[key]={'from':me,'to':other,'names':{me:name},'accepted':False}
            elif task=='accept':
                if not row or row['to']!=me or row['accepted']:
                    raise ValueError('No incoming request.')
                updated[key]=dict(row,accepted=True,names={**row['names'],me:name})
            else:
                updated.pop(key,None)
            if self.path:
                operations.publish(dict(schema=1,links=updated),self.path)
            self.links=updated
            if task=='remove':
                self.pending.pop(key,None)
        elif task!='list':
            if not row or not row['accepted']:
                raise ValueError('Accept a friend request first.')
            if task=='challenge':
                if key in self.pending:
                    raise ValueError('Challenge already pending.')
                if other not in self.seen:
                    raise ValueError('Your friend must open Friends to play.')
                self.pending[key]=dict(sender=me,time=now,player=self.rooms.player(data))
            elif task=='cancel':
                self.pending.pop(key,None)
            elif task=='play':
                invitation=self.pending.get(key)
                if not invitation or invitation['sender']!=other or other not in self.seen:
                    raise ValueError('Challenge expired or friend offline.')
                if len(self.rooms.rooms)>=self.rooms.max_rooms:
                    self.rooms.sweep(now,force=True)
                if len(self.rooms.rooms)>=self.rooms.max_rooms:
                    raise ValueError('This server is full.')
                players=[invitation['player'].copy(),self.rooms.player(data)]
                for player,owner in zip(players,[other,me]):
                    player.update(owner=owner,seen=now)
                if any(self.live(p) for p in (me,other)):
                    raise ValueError('Finish the previous challenge first.')
                game=self.rooms.table.call('start',**play.PEOPLE,first=None,
                                           decks=[p['deck'] for p in players],check_decks=False)
                self.rooms.mutations+=1
                code=secrets.token_hex(16).upper()
                self.rooms.rooms[code]=dict(game=game['game'],players=players,first='roll',
                                             direct=True,token=secrets.token_hex(12),decision=0,complete=False)
                self.pending.pop(key)
            else:
                raise ValueError('Unknown friend action.')
        contacts=[]
        for pair,link in self.links.items():
            if me not in (link['from'],link['to']):
                continue
            peer=link['to'] if link['from']==me else link['from']
            status='friend' if link['accepted'] else 'sent' if link['from']==me else 'incoming'
            challenge=self.pending.get(pair)
            contacts.append(dict(tag=peer,name=link['names'].get(peer,'Pending'),status=status,
                                 online=status=='friend' and peer in self.seen,
                                 challenge=('sent' if challenge['sender']==me else 'incoming') if challenge else None))
        return dict(tag=me,contacts=contacts,seat=self.live(me),persistent=bool(self.path))

    def live(self,owner):
        for code,room in self.rooms.rooms.items():
            if room.get('direct'):
                for player in room['players']:
                    if player['owner']==owner and not player.get('released'):
                        return dict(code=code,key=player['key'])
        return None
