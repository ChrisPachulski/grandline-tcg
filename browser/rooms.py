"""Two-player tables, separate from solo play. Call while holding Table.lock."""
import secrets
import time

if __package__:
    from . import play, formats
else:
    import play, formats


class Rooms:
    def __init__(self, table):
        self.table = table
        self.rooms = {}

    def player(self, data):
        deck = self.table.deck_spec(data.get('deck'))
        check = formats.verdict(self.table,deck)
        if not check['legal']:
            raise ValueError('Choose a legal deck.')
        face = data.get('face')
        if not isinstance(face, str) or face not in self.table.library:
            face = check['leader']
        return dict(key=secrets.token_urlsafe(24), deck=deck, name=str(data.get('name') or 'Captain')[:18],
                    leader=check['leader'], face=face, seen=time.monotonic())

    def drop(self, code):
        room = self.rooms.pop(code)
        if room.get('game'):
            self.table.call('end', game=room['game'])

    def update(self, data):
        now = time.monotonic()
        op = data.get('op')
        code = str(data.get('code', '')).upper()
        for old, room in list(self.rooms.items()):
            if now-max(p['seen'] for p in room['players']) > 7200:
                self.drop(old)
        if op == 'create':
            if len(self.rooms) >= 32:
                raise ValueError('This server is full.')
            code = ''
            while not code or code in self.rooms:
                code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
            first = data.get('first', 'roll')
            if first not in ('host', 'guest', 'roll'):
                raise ValueError('Choose who goes first.')
            room = dict(players=[self.player(data)], first=first, game=None)
            self.rooms[code] = room
            seat = 1
        else:
            room = self.rooms.get(code)
            if not room:
                raise ValueError('Room closed or code not found.')
            if op == 'join':
                if len(room['players']) != 1:
                    raise ValueError('Both seats are taken.')
                room['players'].append(self.player(data))
                seat = 2
            else:
                seat = next((i for i,p in enumerate(room['players'],1) if p['key']==data.get('key')),0)
                if not seat:
                    raise ValueError('Rejoin this room to play.')
        players = room['players']
        viewer = players[seat-1]
        viewer['seen'] = now
        if op == 'leave':
            if seat == 1 or room['game']:
                self.drop(code)
            else:
                players.pop()
            return {'left': True}
        if op == 'start':
            if seat != 1 or len(players) != 2 or room['game'] or now-players[1]['seen']>15:
                raise ValueError('The host needs two connected players to start.')
            game = self.table.call('start', seats=['human','human'], decks=[p['deck'] for p in players],
                                   check_decks=False, first={'host':1,'guest':2,'roll':None}[room['first']])
            room.update(game=game['game'], token=secrets.token_hex(12))
        if op not in ('create','join','start','poll','move'):
            raise ValueError('Unknown room action.')
        out = dict(code=code, seat=seat, first=room['first'], started=bool(room['game']),
                   players=[dict(name=p['name'],face=p['face'],leader=p['leader'],online=now-p['seen']<15)
                            for p in players])
        if op in ('create','join'):
            out['key'] = viewer['key']
        if not room['game']:
            if op=='move':
                raise ValueError('The game has not started.')
            return out
        args = dict(game=room['game'],seat=seat)
        if op=='move':
            if data.get('token')!=room['token'] or type(data.get('choice')) is not int or type(data.get('decision')) is not int:
                raise ValueError('Refresh the match before choosing.')
            self.table.call('act', **args, decision=data['decision'], choice=data['choice'])
        ask = self.table.call('decision', **args)
        out['finished'] = ask['kind']=='game_over'
        if op=='poll' and data.get('decision')==ask['decision']:
            return out
        view = self.table.call('view', **args)
        # Public card records only. Never send either deck list or the shuffle seed.
        shown = play.visible_numbers(view, ask)
        cards = {n:self.table.library[n] for n in set(shown.values()) if n in self.table.library}
        names = {i:f'{play.name(cards,n)} #{i}' for i,n in shown.items()}
        for choice in ask.get('choices',[]):
            choice['label']=play.choice_text(choice,names,cards,ask)
        events = self.table.call('events', **args, since=0)['events']
        history = []
        for e in events:
            if e['kind'] in ('card_moved','card_rested','card_set_active','don_taken_back','power_changed','phase_started'):
                continue
            line = play.event_text(e,names,cards)
            if line:
                history.append(line.replace(f'seat {seat}','You').replace(f'seat {3-seat}','Opponent').strip('- '))
        since = data.get('since')
        cues = [e for e in events if e['seq']>since] if type(since) is int else []
        out['state'] = dict(token=room['token'],settings={'level':'human'},view=view,ask=ask,cards=cards,
                            events=cues,history=history[-150:],players=out['players'])
        return out
