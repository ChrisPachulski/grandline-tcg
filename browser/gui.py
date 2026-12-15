"""Local Grandline table. Run python3 browser/gui.py and open the printed URL."""
from contextlib import ExitStack
import argparse
import hashlib
import itertools
import html
import textwrap
import json
import random
import secrets
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if __package__:
    from . import play, rooms, formats, operations
else:
    import play, rooms, formats, operations

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'web'
ART = ROOT.parent / 'assets' / 'cards'


class Table:
    """One shared local match. Only the human seat's view crosses the HTTP boundary."""

    def __init__(self, process, checkpoint=None, restart=None):
        self.restart=restart
        self.restarts=0
        self.games={}
        self.next_game=itertools.count(1)
        self.checkpoint = checkpoint
        self.recovery = None
        self.finished = False
        self.moves = []
        self.process = process
        self.ids = itertools.count()
        self.lock = threading.Lock()
        self.rooms = rooms.Rooms(self)
        self.game = None
        self.token = None
        self.library = {c['number']: c for c in self.call('card_list')['cards']}
        self.starters = self.call('decks')['decks']
        for n, card in self.library.items():
            card.update(standard=n not in formats.ROTATED, banned=n in formats.BANNED)
        self.held = {n:c for n,c in operations.collection_only().items() if n not in self.library}
        self.catalog = json.dumps(dict(cards=self.library, held=self.held, starters=self.starters, formats=formats.library(self))).encode()

    def recover_worker(self):
        """Replay only accepted actions in a fresh worker before serving another choice."""
        candidate=self.restart()
        mapping={}
        try:
            for key,game in self.games.items():
                gid=play.call(candidate,self.ids,'start',**game['setup'])['game']
                for op,args,proof in game['moves']:
                    outcome=play.call(candidate,self.ids,op,game=gid,**args)
                    if self.action_proof(outcome)!=proof:
                        raise RuntimeError('Recovered actions differ. Restart the app to restore the solo save.')
                for (query,seat),proof in game['observed'].items():
                    state=play.call(candidate,self.ids,query,game=gid,seat=seat)
                    if self.action_proof(state)!=proof:
                        raise RuntimeError('Recovered board differs from the last visible state.')
                mapping[key]=gid
            for key,gid in mapping.items():
                self.games[key]['engine_id']=gid
        except Exception:
            candidate.stdin.close()
            candidate.wait(timeout=5)
            raise
        self.process=candidate
        self.restarts+=1

    @staticmethod
    def action_proof(outcome):
        return hashlib.sha256(json.dumps({k:v for k,v in outcome.items() if k not in ('game','seconds')},sort_keys=True).encode()).digest()

    def call(self, op, **args):
        if self.restart is None:
            return play.call(self.process,self.ids,op,**args)
        key=args.pop('game',None)
        def request():
            if key is None:
                return play.call(self.process,self.ids,op,**args)
            return play.call(self.process,self.ids,op,game=self.games[key]['engine_id'],**args)
        if self.process.poll() is not None:
            self.recover_worker()
        try:
            result=request()
        except (BrokenPipeError,RuntimeError):
            if self.process.poll() is None:
                raise
            self.recover_worker()
            result=request()
        if op=='start':
            key='g'+str(next(self.next_game))
            self.games[key]=dict(engine_id=result['game'],setup=dict(args,seed=result['seed']),moves=[],observed={})
        elif op in ('act','ai'):
            self.games[key]['moves'].append((op,args,self.action_proof(result)))
            self.games[key]['observed'].clear()
        elif op in ('view','decision'):
            self.games[key]['observed'][op,args['seat']]=self.action_proof(result)
        elif op=='end':
            del self.games[key]
        if key and 'game' in result:
            result['game']=key
        return result

    def deck_spec(self, deck):
        """Bound client input before the engine expands copy counts."""
        if isinstance(deck, str) and deck in ('ST-01', 'ST-02'):
            return deck
        if isinstance(deck, dict):
            lead, rows = deck.get('leader'), deck.get('cards')
            if ((lead is None or isinstance(lead, str) and lead in self.library)
                    and isinstance(rows, list) and len(rows) <= 50
                    and all(isinstance(r, list) and len(r) == 2 and isinstance(r[0], str)
                            and r[0] in self.library and type(r[1]) is int and 1 <= r[1] <= 50 for r in rows)
                    and sum(r[1] for r in rows) <= 50):
                return dict(leader=lead, cards=rows)
        raise ValueError('Choose a starter or a deck of up to 50 known cards.')

    def start(self, data):
        mode = data.get('mode','bot')
        if mode not in formats.MODES:
            raise ValueError('Unknown format.')
        if mode=='guided':
            data=dict(deck='ST-01',opponent='ST-02',first='you',level='fast',seed=11)
        deck = self.deck_spec(data.get('deck', 'ST-01'))
        first = data.get('first', 'you')
        level = data.get('level', 'fast')
        seed = data.get('seed')
        if seed is None:
            seed = random.SystemRandom().randrange(1, 2**31)
        if (first not in ('you', 'ai', 'roll')
                or level not in ('fast', 'full') or type(seed) is not int or not 0 <= seed < 2**31):
            raise ValueError('Invalid match settings.')
        opponent = self.deck_spec(data.get('opponent', 'ST-01' if deck == 'ST-02' else 'ST-02'))
        if mode=='draft':
            deck,opponent=formats.draft(self,data.get('draft'),launch=True)
        else:
            for candidate in (deck,opponent):
                check=formats.verdict(self,candidate,mode)
                if not check['legal']:
                    raise ValueError(' '.join(p['message'] for p in check['problems']))
        numbers = set()
        for spec in (deck, opponent):
            if isinstance(spec, str):
                spec = next(d for d in self.starters if d['id'] == spec)
            numbers.add(spec['leader'])
            numbers.update(n for n, _ in spec['cards'])
        game = self.call('start', decks=[deck, opponent], check_decks=False, seed=seed, seats=['human', 'ai'],
                         first={'you': 1, 'ai': 2, 'roll': None}[first])['game']
        if self.game:
            self.call('end', game=self.game)
        self.cards = {n: self.library[n] for n in numbers}
        self.game = game
        self.token = secrets.token_hex(12)
        self.settings = dict(deck=deck, opponent=opponent, first=first, level=level, seed=seed, mode=mode)
        if mode=='draft':
            self.settings['draft']=data['draft']
        self.moves=[]
        self.lesson_step=0
        self.history = []
        self.seq = 0

    @staticmethod
    def fingerprint(state):
        # Game ids are assigned per process. Everything else must replay exactly.
        stable = [{k:v for k,v in state[part].items() if k!='game'} for part in ('view','ask')]
        return hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()

    def restore(self):
        saved=json.loads(self.checkpoint.read_text())
        if (saved['schema']!=1 or not isinstance(saved['moves'],list) or len(saved['moves'])>10000
                or not isinstance(saved['token'],str) or len(saved['token'])!=24):
            raise ValueError('Unrecognized match save')
        self.start(saved['settings'])
        self.token=saved['token']
        state=self.step(dict(op='state'))
        for choice in saved['moves']:
            if state['view']['result']:
                raise ValueError('Match ended before final move')
            state=self.step(dict(op='move',token=self.token,decision=state['ask']['decision'],choice=choice))
        if self.fingerprint(state)!=saved['fingerprint']:
            raise ValueError('The engine replay differs from the saved table')
        self.moves=saved['moves']
        self.finished=bool(state['view']['result'])
        self.recovery='restored'
        return dict(state,events=[])

    def update(self, data):
        with self.lock:
            op=data.get('op')
            if op in ('check','draft'):
                return self.step(data)
            if self.checkpoint and op=='state' and not self.game and self.checkpoint.exists():
                try:
                    return self.restore()
                except (KeyError,ValueError,TypeError,RuntimeError,OSError,IndexError,AttributeError):
                    if self.game:
                        self.call('end',game=self.game)
                        self.game=None
                    # Quarantine a failed save before any new game can overwrite it.
                    self.checkpoint.rename(self.checkpoint.with_suffix('.'+secrets.token_hex(8)+'.unreadable'))
                    self.recovery='incompatible'
            result=self.step(data)
            self.finished=bool(result['view']['result'])
            if op=='move':
                self.moves.append(data['choice'])
            if self.checkpoint and op in ('move','new'):
                try:
                    operations.publish(dict(schema=1,token=self.token,settings=self.settings,
                                       moves=self.moves,fingerprint=self.fingerprint(result)),self.checkpoint)
                    self.recovery='saved'
                except OSError:
                    self.recovery='save failed'
            if self.recovery in ('save failed','incompatible'):
                result['saveWarning']=self.recovery
            return result

    def step(self, data):
        op = data.get('op')
        if op == 'check':
            return formats.verdict(self,self.deck_spec(data.get('deck')),data.get('mode','extra'))
        if op=='draft':
            return formats.draft(self,data.get('draft'))
        if op not in ('state', 'new', 'move'):
            raise ValueError('Unknown table command.')
        if op != 'state' and (not self.game or data.get('token') != self.token
                              or data.get('decision') != self.call('view', game=self.game, seat=1)['decision']):
            raise ValueError('The table changed in another tab. Refresh to resume.')
        if op == 'new' or not self.game:
            self.start(data if op == 'new' else {})
        if op == 'move':
            if type(data.get('choice')) is not int:
                raise ValueError('Choose a listed move.')
            if self.settings['mode']=='guided' and data['choice']!=formats.RULES['lesson'][self.lesson_step]:
                raise ValueError('Follow the marked lesson move.')
            self.call('act', game=self.game, seat=1, choice=data['choice'], decision=data['decision'])
            self.lesson_step+=1
        ask = self.call('decision', game=self.game, seat=1)
        if ask['kind'] == 'waiting':
            self.call('ai', game=self.game, repeat=True, level=self.settings['level'])
            ask = self.call('decision', game=self.game, seat=1)
        if self.settings['mode']=='guided' and ask.get('choices'):
            step = formats.RULES['lesson'][self.lesson_step]
            ask['choices']=[c for c in ask['choices'] if c['n']==step]
            ask['lesson']=self.lesson_step+1
        view = self.call('view', game=self.game, seat=1)
        news = self.call('events', game=self.game, seat=1, since=self.seq)
        self.seq = news['seq']
        names = {i: f"{play.name(self.cards, n)} #{i}" for i, n in play.visible_numbers(view, ask).items()}
        for choice in ask.get('choices', []):
            choice['label'] = play.choice_text(choice, names, self.cards, ask)
        for event in news['events']:
            if event['kind'] in ('card_moved', 'phase_started', 'card_rested', 'card_set_active',
                                 'don_taken_back', 'power_changed', 'damage_dealt'):
                continue
            if event['kind'] == 'turn_started':
                side = 'Your turn' if event['seat'] == 1 else 'Computer’s turn'
                self.history.append(f"Turn {event['turn']} · {side}")
                continue
            if event['kind'] in ('cards_looked_at', 'cards_revealed'):
                who = 'You' if event['seat'] == 1 else 'AI'
                verb = 'looked at' if event['kind'] == 'cards_looked_at' else 'revealed'
                cards = event['cards']
                detail = (', '.join(play.name(self.cards, c['number']) for c in cards)
                          if cards else f"{event.get('count', 0)} cards")
                self.history.append(f'{who} {verb} {detail}')
                continue
            line = play.event_text(event, names, self.cards)
            if line:
                self.history.append(line.replace('seat 1', 'You').replace('seat 2', 'AI').strip('- '))
        return dict(token=self.token, settings=self.settings, view=view, ask=ask,
                    history=self.history[-150:], cards=self.cards, events=news['events'] if op=='move' else [])


def card_image(root, size, number, record):
    """Keep a source-only checkout playable without uploading private scans."""
    full = root / (number + '.jpg')
    thumb = root / 'thumbs' / full.name
    for path in ((thumb, full) if size == 'thumb' else (full, thumb)):
        if path.is_file():
            return path.read_bytes(), 'image/jpeg'
    palette={'red':'#ab383b','blue':'#23549b','green':'#196850','purple':'#6f4182',
             'black':'#303340','yellow':'#b37b20'}
    colors=[palette.get(c.lower(),'#24516a') for c in record.get('colors',[])] or ['#24516a']
    def label(x,y,value,size=16,fill='#fff1d1',weight='normal'):
        return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}"'
                f' text-anchor="middle">{html.escape(str(value))}</text>')
    title=record.get('name') or number
    lines=textwrap.wrap(title,width=18)[:4]
    stats=[(k,record[k]) for k in ('cost','life','power','counter') if record.get(k) is not None]
    image=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 407" font-family="Georgia,serif">'
           '<defs><linearGradient id="sea" x2="1" y2="1">'
           f'<stop stop-color="{colors[0]}"/><stop offset="1" stop-color="{colors[-1]}"/>'
           '</linearGradient></defs><rect width="300" height="407" rx="16" fill="#071c2b"/>'
           '<rect x="8" y="8" width="284" height="391" rx="12" fill="url(#sea)" stroke="#e7be76" stroke-width="2"/>'
           '<path d="M17 59H283V337H17Z" fill="#041b2d" fill-opacity=".76"/>'
           '<g fill="none" stroke="#efcd90" opacity=".65">'
           '<circle cx="150" cy="132" r="51"/><circle cx="150" cy="132" r="45" stroke-dasharray="1 5"/>'
           '<path d="M150 72L160 122L210 132L160 142L150 192L140 142L90 132L140 122Z"/>'
           '<path d="M150 72L150 132L160 122ZM210 132H150L160 142ZM150 192V132L140 142ZM90 132H150L140 122Z" fill="#f2ca80"/>'
           '<path d="M36 292H264"/></g>'+label(150,42,number,23,weight='bold'))
    for i,line in enumerate(lines):
        image+=label(150,248+(i-(len(lines)-1)/2)*22,line,20,weight='bold')
    image+=label(150,320,record.get('category','').upper(),17,'#efca82')
    for i,(key,value) in enumerate(stats):
        x=round(18+(i+.5)*264/len(stats))
        image+=label(x,357,key.upper(),11)+label(x,384,value,21,weight='bold')
    image+='</svg>'
    return image.encode(), 'image/svg+xml'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, mime='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'public, max-age=86400' if mime == 'image/jpeg' else 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):
            # Switching pages can cancel an in-flight thumbnail or poll.
            self.close_connection=True

    def do_GET(self):
        # A shared matchmaking link can preselect a format. The engine checks the deck on find.
        if self.path.startswith('/?format='):
            self.path='/'
        files = {'/': ('index.html', 'text/html; charset=utf-8'), '/table.css': ('table.css', 'text/css'),
                 '/table.js': ('table.js', 'text/javascript'), '/chart.svg': ('chart.svg', 'image/svg+xml')}
        for name in ('motion.js', 'library.js', 'menus.js', 'interface.css', 'crew.js', 'sound.js', 'lobby.js', 'crew.css'):
            files['/' + name] = (name, 'text/css' if name.endswith('.css') else 'text/javascript')
        for file in ('play.js','play.css','voyage.js','draft.js','ops.js'):
            files['/'+file]=(file,'text/javascript' if file.endswith('.js') else 'text/css')
        if self.path in ('/design/cloth_sheet.png','/design/wall_timber.png','/design/tack_red.png',
                          '/design/rope.png','/design/pennant_red.png','/design/fonts/Fondamento-Regular.ttf',
                          '/design/fonts/AlegreyaSans-Medium.ttf','/design/fonts/StardosStencil-Bold.ttf'):
            picture=ROOT.parent/'app'/'public'/self.path.removeprefix('/design/')
            return self.send(picture.read_bytes(),'font/ttf' if picture.suffix=='.ttf' else 'image/png')
        if self.path == '/health':
            return self.send(json.dumps(operations.health(self.server.table,ART)).encode())
        if self.path == '/catalog':
            self.send(self.server.table.catalog)
        elif self.path in files:
            file, mime = files[self.path]
            self.send((WEB / file).read_bytes(), mime)
        elif self.path.startswith(('/art/', '/thumb/')):
            _, folder, number = self.path.split('/', 2)
            if number not in self.server.table.library and number not in self.server.table.held and number != 'DON':
                return self.send_error(404)
            self.send(*card_image(ART, folder, number, self.server.table.library.get(number) or self.server.table.held.get(number, {})))
        else:
            self.send_error(404)

    def do_POST(self):
        if (self.path not in ('/table','/room') or self.headers.get('Content-Type') != 'application/json'
                or self.headers.get('Host') != self.server.authority
                or self.headers.get('Origin') != f'http://{self.server.authority}'):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096:
                raise ValueError('Invalid request length.')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('Expected a table command.')
            if self.path == '/room':
                with self.server.table.lock:
                    result = self.server.table.rooms.update(data)
            else:
                result = self.server.table.update(data)
        except (ValueError, RuntimeError) as error:
            return self.send(json.dumps({'error': str(error)}).encode(), status=400)
        self.send(json.dumps(result).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--lan-address', help='Opt in to sharing the app at this private IPv4 address on a trusted LAN')
    args = parser.parse_args()
    address = '127.0.0.1'
    if args.lan_address:
        import ipaddress
        ip = ipaddress.IPv4Address(args.lan_address)
        if not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
            parser.error('Use a private LAN address.')
        address = str(ip)
    with ThreadingHTTPServer((address, args.port), Handler) as server:
        server.authority = f'{address}:{server.server_port}'
        with tempfile.TemporaryFile() as log, ExitStack() as workers:
            def launch():
                return workers.enter_context(play.open_server(log))
            server.table = Table(launch(),restart=launch)
            print(f'Grandline  http://{server.authority}/  (Ctrl+C to stop)', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
