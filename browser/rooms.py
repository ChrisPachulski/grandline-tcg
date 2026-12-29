"""Two-player tables, separate from solo play. Call while holding Table.lock."""
import secrets
import time
from typing import Any

if __package__:
    from . import conduct, play, friends
else:
    import conduct, play, friends


QUEUES = ('standard', 'extra', 'standard_ranked', 'extra_ranked')
QUEUE_TTL = 15
MAX_ROOMS = 512
ONLINE = 15       # seconds without a request after which a player counts as disconnected
AWAY = 120        # a matched rival who stays disconnected this long, while the other waits at the table, loses the match
CHOOSING = 180    # and so does a player who leaves one decision open this long; friends' tables have no clock
THINKING = 1800   # or whose own decisions add up to this in one match: a whole official round is 2100 s for both players


def time_left(room: dict[str, Any], now: float) -> float:
    """Seconds the deciding player still has: for this decision, or for the match when that is less."""
    held = now-room['asked']
    return min(CHOOSING-held, THINKING-held-room.get('spent', [0, 0])[room['chooser']-1])


def forfeit(room: dict[str, Any], seat: int, gap: bool, now: float) -> tuple[int, str] | None:
    """The seat that has just lost a matched game by staying away or by not choosing, and which of the two. gap: this
    seat itself was away until now, so its wait for the other begins again."""
    viewer, rival = room['players'][seat-1], room['players'][2-seat]
    if gap or (not rival.get('offline') and now-rival['seen']<ONLINE):
        viewer.pop('alone', None)
    if rival.get('offline') or now-rival['seen']>=ONLINE:
        if now-viewer.setdefault('alone', now)>=AWAY:
            return 3-seat, 'away'
        return None
    if room.get('chooser') and time_left(room, now)<=0:
        return room['chooser'], 'clock'
    return None


def rival_name(players: list[dict[str, Any]], seat: int) -> str:
    """The other captain's name as the board shows it (playerName in web/table.js): 'You' and a shared name are 'Opponent'."""
    own, other = players[seat-1]['name'], players[2-seat]['name']
    return 'Opponent' if other==own or other.lower()=='you' else other


class Rooms:
    def __init__(self, table, friend_file=None):
        self.friends = friends.Book(self,friend_file)
        self.table = table
        self.rooms: dict[str, dict[str, Any]] = {}
        self._last_sweep: float | None = None
        self.mutations = 0

    @property
    def max_rooms(self: 'Rooms') -> int:
        return MAX_ROOMS

    def player(self: 'Rooms', data: dict[str, Any], mode: str = 'extra') -> dict[str, Any]:
        """A seat for every door into a two-player table: queue, private room, friend challenge and its answer."""
        deck = self.table.deck_spec(data.get('deck'))
        check = self.table.owned_verdict(deck,mode,data.get('_captain'))
        unowned = next((p for p in check['problems'] if p['code']=='unowned'),None)
        if unowned:
            raise ValueError(unowned['message'])
        if not check['legal']:
            raise ValueError('Choose a legal deck.')
        face = data.get('face')
        if not isinstance(face, str) or face not in self.table.library:
            face = check['leader']
        return dict(captain=data.get('_captain') if self.table.host else None,key=secrets.token_urlsafe(24), deck=deck, name=str(data.get('name') or 'Captain')[:18],
                    leader=check['leader'], face=face, seen=time.monotonic())

    def apart(self: 'Rooms', one: str | None, other: str | None) -> bool:
        """On a host open to strangers: one of these two captains has blocked the other."""
        host = self.table.host
        return bool(host and host.public and one and other and conduct.apart(host.db, one, other))

    def drop(self, code):
        room = self.rooms.pop(code)
        self.mutations += 1
        if room.get('game'):
            self.table.call('end', game=room['game'])

    def is_expired(self: 'Rooms', room: dict[str, Any], now: float) -> bool:
        ttl = QUEUE_TTL if room.get('queue') and not room['game'] else 7200
        return (now-max(p['seen'] for p in room['players'])>=ttl
                or now-room.get('finished_at',now)>300)

    def expired(self, now):
        for code, room in self.rooms.items():
            if self.is_expired(room, now):
                yield code

    def sweep(self: 'Rooms', now: float | None = None, force: bool = False) -> list[str]:
        now = time.monotonic() if now is None else now
        if not force and self._last_sweep is not None and now-self._last_sweep<1:
            return []
        self._last_sweep = now
        dropped = list(self.expired(now))
        for code in dropped:
            self.drop(code)
        return dropped

    def active_count(self):
        return len(self.rooms)-len(list(self.expired(time.monotonic())))

    def update(self: 'Rooms', data: dict[str, Any]) -> dict[str, Any]:
        now = time.monotonic()
        op = data.get('op')
        code = str(data.get('code', '')).upper()
        self.sweep(now)
        if op=='friends':
            return self.friends.update(data)
        if op in ('available','find'):
            waiting: dict[str, list[str]] = {}
            for k,r in self.rooms.items():
                if r.get('queue') and not r['game'] and not self.is_expired(r, now):
                    waiting.setdefault(r['queue'],[]).append(k)
        if op=='available':
            return dict(waiting={mode:int(mode in waiting) for mode in QUEUES})
        if op=='find':
            mode=data.get('mode')
            if mode not in QUEUES:
                raise ValueError('Select a matchmaking format.')
            player=self.player(data,mode)
            met=next((k for k in waiting.get(mode,[])
                      if not self.apart(player['captain'],self.rooms[k]['players'][0]['captain'])),None)
            if met:
                code=met
                room=self.rooms[code]
                # Commit the pair only once the engine has accepted both decks.
                game=self.table.call('start',**play.PEOPLE,first=None,check_decks=False,
                                     decks=[room['players'][0]['deck'],player['deck']])
                self.mutations+=1
                room['players'].append(player)
                room.update(game=game['game'],token=secrets.token_hex(12),decision=0,complete=False)
                seat=2
            else:
                if len(self.rooms)>=MAX_ROOMS:
                    self.sweep(now,force=True)
                if len(self.rooms)>=MAX_ROOMS:
                    raise ValueError('This server is full.')
                code=secrets.token_hex(16).upper()
                room: dict[str, Any] | None=dict(players=[player],first='roll',game=None,queue=mode)
                self.rooms[code]=room
                self.mutations+=1
                seat=1
        elif op == 'create':
            if len(self.rooms) >= MAX_ROOMS:
                self.sweep(now, force=True)
            if len(self.rooms) >= MAX_ROOMS:
                raise ValueError('This server is full.')
            code = ''
            while not code or code in self.rooms:
                code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
            first = data.get('first', 'roll')
            if first not in ('host', 'guest', 'roll'):
                raise ValueError('Choose who goes first.')
            room = dict(players=[self.player(data)], first=first, game=None)
            self.rooms[code] = room
            self.mutations += 1
            seat = 1
        else:
            room = self.rooms.get(code)
            if not room:
                raise ValueError('Room closed or code not found.')
            if self.is_expired(room, now):
                self.drop(code)
                raise ValueError('Room closed or code not found.')
            if op == 'join':
                if room.get('queue') or room.get('direct'):
                    raise ValueError('Only private challenges accept codes.')
                if len(room['players']) != 1:
                    raise ValueError('Both seats are taken.')
                guest = self.player(data)
                if self.apart(guest['captain'], room['players'][0]['captain']):
                    raise ValueError('Room closed or code not found.')
                room['players'].append(guest)
                seat = 2
            else:
                seat = next((i for i,p in enumerate(room['players'],1) if p['key']==data.get('key')),0)
                if not seat or room['players'][seat-1].get('released') or (
                        room['players'][seat-1].get('captain') and
                        room['players'][seat-1]['captain']!=data.get('_captain')):
                    raise ValueError('Rejoin this room to play.')
        players = room['players']
        viewer = players[seat-1]
        gap = bool(viewer.get('offline')) or now-viewer['seen']>=ONLINE
        viewer['seen'] = now
        if viewer.pop('offline',None) and 'asked' in room:
            room['asked'] = now  # the host itself was down: nobody pays for that time
        matched = bool(room.get('queue') and room['game'] and not room.get('conceded') and 'finished_at' not in room)
        lost = forfeit(room, seat, gap, now) if matched and op=='poll' else None
        if lost:
            room['conceded'], room['cause'] = lost
            room.pop('decision',None)
            self.mutations += 1
            matched = False
        if op=='release_guest':
            if (seat!=1 or room['game'] or room.get('queue') or len(players)!=2
                    or now-players[1]['seen']<QUEUE_TTL):
                raise ValueError('Only a disconnected guest can be released before play.')
            players.pop()
            op='poll'
        if op=='cancel':
            if not room.get('queue'):
                raise ValueError('Not queued.')
            if not room['game']:
                self.drop(code)
                return {'left':True}
            # A simultaneous match takes priority over a stale waiting-screen cancel.
            op='poll'
        if op=='leave' and room.get('queue') and room['game'] and 'finished_at' not in room:
            # Concession is a table result independent of whose decision is pending.
            room['conceded']=seat
            room.pop('decision',None)
            op='poll'
        if op == 'leave':
            if 'finished_at' in room:
                # Keep the final view available until the other player has collected it.
                viewer.update(released=True,ready=False)
                if all(p.get('released') for p in players):
                    self.drop(code)
            elif seat == 1 or room['game']:
                self.drop(code)
            else:
                players.pop()
            return {'left': True}
        if op=='rematch':
            if (room.get('queue') or not room.get('complete') or len(players)!=2
                    or any(p.get('released') for p in players)):
                raise ValueError('Complete the current friend challenge first.')
            viewer['ready']=True
            op='poll'
        if (op=='poll' and room.get('complete') and not room.get('queue') and not data.get('_draining')
                and all(p.get('ready') and not p.get('offline') and now-p['seen']<15 for p in players)):
            next_game=self.table.call('start',**play.PEOPLE,decks=[p['deck'] for p in players],
                                      check_decks=False,first={'host':1,'guest':2,'roll':None}[room['first']])
            self.mutations+=1
            self.table.call('end',game=room['game'])
            room.pop('finished_at',None)
            room.pop('conceded',None)
            room.update(game=next_game['game'],token=secrets.token_hex(12),complete=False,decision=0)
            for player in players:
                player.pop('ready',None)
        if op == 'start':
            if seat != 1 or len(players) != 2 or room['game'] or players[1].get('offline') or now-players[1]['seen']>15:
                raise ValueError('The host needs two connected players to start.')
            game = self.table.call('start', **play.PEOPLE, decks=[p['deck'] for p in players],
                                   check_decks=False, first={'host':1,'guest':2,'roll':None}[room['first']])
            self.mutations += 1
            room.update(game=game['game'], token=secrets.token_hex(12), decision=0, complete=False)
        if op not in ('create','join','start','poll','move','find'):
            raise ValueError('Unknown room action.')
        out: dict[str, Any] = dict(code=code, seat=seat, first=room['first'], started=bool(room['game']),
                   players=[dict(name=p['name'],face=p['face'],leader=p['leader'],online=not p.get('offline') and now-p['seen']<15)
                            for p in players])
        if room.get('direct'):
            out['direct']=True
        if room['game'] and self.table.host and self.table.host.public and all(p.get('captain') for p in players):
            out['conduct']=True  # the page may offer to report or block the other captain
        if room.get('queue'):
            out['queue']=room['queue']
        if matched and not room.get('conceded'):
            if 'alone' in viewer:
                out['away'] = max(0, round(AWAY-(now-viewer['alone'])))
            elif room.get('chooser'):
                out['clock'] = dict(seat=room['chooser'], left=max(0, round(time_left(room, now))))
        if op in ('create','join','find'):
            out['key'] = viewer['key']
        if not room['game']:
            if op=='move':
                raise ValueError('The game has not started.')
            return out
        if (op=='poll' and data.get('token')==room.get('token')
                and type(data.get('decision')) is int and data.get('decision')==room.get('decision')
                and 'complete' in room and not (room.get('conceded') and not room['complete'])):
            out['finished'] = bool(room['complete'])
            if out['finished'] and not room.get('queue'):
                out['rematch']=[bool(p.get('ready')) for p in players]
                out['departed']=any(p.get('released') for p in players)
            if out['finished']:
                room.setdefault('finished_at',now)
            return out
        args = dict(game=room['game'],seat=seat)
        if op=='move' and room.get('conceded'):
            raise ValueError('The battle has ended.')
        if op=='move':
            if data.get('token')!=room['token'] or type(data.get('decision')) is not int:
                raise ValueError('Refresh the match before choosing.')
            acted = self.table.call('act', **args, decision=data['decision'], **play.move_args(data))
            self.mutations += 1
            room['decision'] = acted['decision']
            room.pop('complete', None)
        ask = self.table.call('decision', **args)
        if room.get('queue') and room.get('asked_for')!=ask['decision']:
            spent = list(room.get('spent', [0, 0]))
            if room.get('chooser'):
                spent[room['chooser']-1] += now-room['asked']
            room.update(asked_for=ask['decision'], asked=now, chooser=ask.get('deciding_seat') or 0, spent=spent)
            if matched and 'alone' not in viewer and room['chooser']:
                out['clock'] = dict(seat=room['chooser'], left=max(0, round(time_left(room, now))))
        if room.get('conceded'):
            result=dict(winner=3-room['conceded'],reason='concession',draw=False,
                        **({'cause':room['cause']} if room.get('cause') else {}))
            ask=dict(game=room['game'],kind='game_over',decision=ask['decision']+1,seq=ask['seq'],
                     yours=False,deciding_seat=0,result=result)
        out['finished'] = ask['kind']=='game_over'
        room['complete']=out['finished']
        room['decision']=ask['decision']
        if out['finished'] and not room.get('queue'):
            out['rematch']=[bool(p.get('ready')) for p in players]
            out['departed']=any(p.get('released') for p in players)
        if out['finished']:
            room.setdefault('finished_at',now)
        if op=='poll' and data.get('token')==room['token'] and data.get('decision')==ask['decision']:
            return out
        view = self.table.call('view', **args)
        if room.get('conceded'):
            view.update(result=ask['result'],decision=ask['decision'],phase='game_over',battle=None)
        # Public card records only. Never send either deck list or the shuffle seed.
        shown = play.visible_numbers(view, ask)
        cards = {n:self.table.library[n] for n in set(shown.values()) if n in self.table.library}
        names = {i:f'{play.name(cards,n)} #{i}' for i,n in shown.items()}
        for choice in ask.get('choices',[]):
            choice['label']=play.choice_text(choice,names,cards,ask)
        events = self.table.call('events', **args, since=0)['events']
        looked = play.looked_at(ask, events, seat)
        cards.update({c['number']: self.table.library[c['number']] for c in looked if c['number'] in self.table.library})
        seen_hand = play.seen_hand(events, seat)
        cards.update({n: self.table.library[n] for n in seen_hand if n in self.table.library})
        unable = play.unable(view,ask,self.table.library)
        history,_ = play.log_text(events,names,self.table.library,{seat:'You',3-seat:rival_name(players,seat)},
                                  play.opening_board(view,self.table.library))
        since = data.get('since')
        cues = [e for e in events if e['seq']>since] if type(since) is int else []
        # An Event, Trigger or Counter card can leave the public zones at once; its cue still shows its face.
        for number in {c['number'] for e in cues for c in [e.get('card'),*(e.get('cards') or [])] if isinstance(c,dict)}:
            if number in self.table.library:
                cards[number] = self.table.library[number]
        out['state'] = dict(token=room['token'],settings=dict(level='human',mode=room['queue']) if room.get('queue') else {'level':'human'},view=view,ask=ask,cards=cards,
                            events=cues,history=history[-150:],players=out['players'],**({'looked':looked} if looked else {}),
                            **({'seen_hand':seen_hand} if seen_hand else {}),
                            **({'untouched':True} if play.untouched(ask,events) else {}),**({'unable':unable} if unable else {}))
        return out
