"""Single-writer private match storage. All mutations run under Table.lock."""
import contextlib
import copy
import hashlib
import html
import importlib
import itertools
import os
import json
import sqlite3
import time
import tempfile
import threading
import shutil
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import ai_worker
if __package__:
    from . import conduct, formats, replays, roster_store, trial
else:
    import conduct
    import formats
    import replays
    import roster_store
    import trial
try:
    payments: Any = importlib.import_module(f'{__package__}.payments' if __package__ else 'payments')
except ImportError:  # a packaged app that does not list payments.py sells for Berries only
    payments=None

SOLO_FIELDS=('game','token','settings','lesson_step','history','seq','finished','summary')
ORDER_FIELDS=('id','captain','item','name','amount','currency','mode','provider','origin','reference','payment','url','state','created')
CREATED_LIMIT=23*3600  # an order never sent to the provider is begun again only inside Stripe's 24 hours of idempotency
DISPUTED_FIRST='The payment is disputed. Nothing is given until the bank decides.'
SCHEMA = 2
DB = 'grandline.sqlite3'
FULL_CHECKPOINT_INTERVAL = 60
# What a saved record that is damaged, or was made by another build, raises while it is brought back.
DAMAGE = (ValueError, RuntimeError, KeyError, TypeError, IndexError, AttributeError, OSError)
ROW_TABLES = (('room_rows', 'code'), ('game_rows', 'key'), ('solo_rows', 'owner'))


def encode(value):
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


EMPTY_CHAIN = digest('')


def move_chain(chain: str, n: int, op: str, args: str, proof: str) -> str:
    return digest(encode([chain, n, op, args, proof]))


def row_entry(table: str, key: str, body: str) -> str:
    return encode([table, key, digest(body)])


def row_checksum(entries: dict[tuple[str, str], str]) -> str:
    return digest('\n'.join(entries[k] for k in sorted(entries)))


class OlderGames(ValueError):
    """Open games of the private host were begun on another roster, season or engine. Nothing has been written."""

    def __init__(self: 'OlderGames') -> None:
        super().__init__('Roster, season or engine has changed. Restart with the previous build and drain first.')


def lock_directory(folder):
    import fcntl
    folder.mkdir(parents=True,mode=0o700,exist_ok=True)
    guard=(folder/'host.lock').open('a')
    try:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError as exc:
        guard.close()
        raise RuntimeError('Another host owns this state directory') from exc
    return guard


def prepare(folder, releases=None):
    """Run before importing the game. Restore data only, never executable code, from a backup."""
    db=folder/DB
    if releases is not None:
        roster_store.STORE=releases
        roster_store.ACTIVE,roster_store._scratch,roster_store.VERSION=roster_store.resolve(releases)
    if db.exists():
        with contextlib.closing(connect(db,True)) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='snapshot'").fetchone():
                state=read_snapshot(conn)
                if state and (any(leased(room,state) for room in state['rooms'].values())
                              or any(not s.get('finished') for s in state.get('solos',{}).values())):
                    version=state['roster']
                    if version!=roster_store.identity(roster_store.ACTIVE):
                        scratch=tempfile.TemporaryDirectory(prefix='grandline-pin-')
                        dest=Path(scratch.name)
                        try:
                            shutil.copytree(roster_store.ROOT/'engine',dest/'engine',
                                            ignore=shutil.ignore_patterns('__pycache__'))
                            for rel in roster_store.FILES:
                                row=conn.execute('SELECT data FROM roster WHERE path=?',(rel,)).fetchone()
                                if not row:
                                    raise ValueError('Missing pinned data')
                                (dest/rel).parent.mkdir(parents=True,exist_ok=True)
                                (dest/rel).write_bytes(zlib.decompress(row[0]))
                            if roster_store.identity(dest)!=version:
                                raise OlderGames  # the pinned cards are here, the engine they were pinned for is not
                            roster_store.check(dest,version)
                        except Exception:
                            scratch.cleanup()
                            raise
                        roster_store.ACTIVE,roster_store._scratch,roster_store.VERSION=dest,scratch,version
                    roster_store.PINNED_SEASON=state['season']
                    return
    if releases is not None:
        roster_store.desktop_release()


def leased(room,state):
    if room.get('queue') and not room['game']:
        return False
    elapsed=max(0,time.time()-state['saved'])
    now=state['clock']+elapsed
    return (now-max(p['seen'] for p in room['players'])<7200
            and now-room.get('finished_at',now)<300)



def connect(path, readonly=False):
    if readonly:
        return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    return sqlite3.connect(path,check_same_thread=False,timeout=5)


def _read_snapshot(db: sqlite3.Connection) -> tuple[dict[str, Any] | None, dict[str, tuple[int, str]], dict[tuple[str, str], str]]:
    row=db.execute('SELECT body,proof FROM snapshot WHERE id=1').fetchone()
    if not row:
        return None,{},{}
    if digest(row[0])!=row[1]:
        raise ValueError('Checkpoint checksum mismatch. Restore a verified backup.')
    state=json.loads(row[0])
    if not isinstance(state,dict) or state.get('schema') not in (1,SCHEMA):
        raise ValueError('Unsupported private host checkpoint')
    entries: dict[tuple[str, str], str] = {}
    has_rows='rows' in state
    present: set[str] = set()
    if has_rows:
        if state.get('schema')!=SCHEMA:
            raise ValueError('Unsupported private host checkpoint')
        expected_rows=state.pop('rows')
        if not isinstance(expected_rows,str) or any(k in state for k in ('rooms','games','solos')):
            raise ValueError('Invalid row checkpoint.')
        present={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if any(table not in present for table,_ in ROW_TABLES) or 'game_moves' not in present:
            raise ValueError('Missing checkpoint row table.')
        raw_tables: dict[str, list[tuple[Any, Any]]] = {}
        for table,col in ROW_TABLES:
            rows=db.execute(f'SELECT {col}, body FROM {table} ORDER BY {col}').fetchall()
            for key,raw_body in rows:
                if not isinstance(key,str) or not isinstance(raw_body,str):
                    raise ValueError('Invalid checkpoint row.')
                entries[table,key]=row_entry(table,key,raw_body)
            raw_tables[table]=rows
        if row_checksum(entries)!=expected_rows:
            raise ValueError('Checkpoint row checksum mismatch. Restore a verified backup.')
        for field,(table,_) in zip(('rooms','games','solos'),ROW_TABLES):
            bucket: dict[str, Any] = {}
            for key,raw_body in raw_tables[table]:
                try:
                    parsed=json.loads(raw_body)
                except ValueError as exc:
                    raise ValueError('Invalid checkpoint row.') from exc
                if not isinstance(parsed,dict) or (table=='game_rows' and 'moves' in parsed):
                    raise ValueError('Invalid checkpoint row.')
                bucket[key]=parsed
            state[field]=bucket
    elif state.get('schema')==SCHEMA and 'rooms' not in state:
        raise ValueError('Missing row checksum in private host checkpoint.')
    games=state.get('games')
    if games is None:
        return state,{},entries
    if not isinstance(games,dict):
        raise ValueError('Invalid games in private host checkpoint.')
    if any(not isinstance(entry,dict) or ('moves' in entry and ('count' in entry or 'chain' in entry)) for entry in games.values()):
        raise ValueError('Invalid game entry in private host checkpoint.')
    logged=[k for k,entry in games.items() if 'moves' not in entry]
    on_disk: dict[str, tuple[int, str]] = {}
    if logged:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='game_moves'").fetchone():
            raise ValueError('Missing game move log.')
        rows_by_key: dict[str, list[tuple[Any, Any, Any, Any]]] = {}
        for key,n,op,raw_args,proof in db.execute('SELECT key,n,op,args,proof FROM game_moves ORDER BY key,n'):
            rows_by_key.setdefault(key,[]).append((n,op,raw_args,proof))
        if rows_by_key.keys()-set(logged):
            raise ValueError('Unexpected game move row.')
        for key in logged:
            entry=games[key]
            count,expected=entry.get('count'),entry.get('chain')
            if (type(count) is not int or count<0 or not isinstance(expected,str)
                    or 'setup' not in entry or 'observed' not in entry):
                raise ValueError('Invalid game move header.')
            rows=rows_by_key.get(key,[])
            if len(rows)!=count:
                raise ValueError('Game move count mismatch.')
            chain=EMPTY_CHAIN
            for idx,(n,op,raw_args,proof) in enumerate(rows):
                if (type(n) is not int or n!=idx or not isinstance(op,str)
                        or not isinstance(raw_args,str) or not isinstance(proof,str)):
                    raise ValueError('Invalid game move row.')
                chain=move_chain(chain,n,op,raw_args,proof)
            if chain!=expected:
                raise ValueError('Game move checksum mismatch.')
            moves=[[op,json.loads(raw_args),proof] for _,op,raw_args,proof in rows]
            games[key]=dict(setup=entry['setup'],moves=moves,observed=entry['observed'])
            on_disk[key]=(count,chain)
    elif has_rows and db.execute('SELECT 1 FROM game_moves LIMIT 1').fetchone():
        raise ValueError('Unexpected game move row.')
    return state,on_disk,entries


def read_snapshot(db: sqlite3.Connection) -> dict[str, Any] | None:
    return _read_snapshot(db)[0]


def verify(path: Path) -> dict | None:
    """Read an existing database without writing to it. Raises sqlite3.Error or ValueError when it cannot be used."""
    with contextlib.closing(connect(path,True)) as db:
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):
            raise ValueError('The database failed its integrity check.')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='snapshot'").fetchone():
            return read_snapshot(db)
        return None


def content(path: Path) -> str:
    """Digest of what players would miss: captains, devices, results and open games, not timestamps."""
    with contextlib.closing(connect(path,True)) as db:
        state=read_snapshot(db) or {}
        present={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        tables=[db.execute(f'SELECT * FROM {name} ORDER BY 1').fetchall()
                for name in ('captains','devices','results','receipts','recovery','ledger','orders','settings','moderation','blocks','reports','logins')
                if name in present]
    kept={k:state.get(k) for k in ('version','games','solos','friends')}
    return digest(json.dumps([kept,sorted(state.get('rooms',{})),tables],separators=(',',':'),ensure_ascii=False,allow_nan=False,sort_keys=True))


def inspect(db):
    state=read_snapshot(db)
    return dict(schema=SCHEMA,draining=bool(db.execute('SELECT drain FROM control').fetchone()[0]),
                rooms=len(state['rooms']) if state else 0,
                matches=len(state['games']) if state else 0,
                saved=state['saved'] if state else None,
                settlements=db.execute('SELECT count(*) FROM results').fetchone()[0])


def copy_database(source, destination):
    """Consistent online backup. Never overwrite an existing file or restore target."""
    destination.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with contextlib.closing(connect(source,True)) as src:
        read_snapshot(src)
        fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
        try:
            with contextlib.closing(connect(destination)) as target:
                src.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()!=('ok',):
                    raise ValueError('Backup integrity check failed')
                return inspect(target)
        except Exception:
            destination.unlink(missing_ok=True)
            raise


class Store:
    public = False  # open to strangers: a captain is required to play, names are checked, blocks and reports count

    def open_to_public(self: 'Store') -> None:
        """Turn on the rules for strangers and tell the page, which then offers reports and blocks."""
        self.public=True
        self.seal=conduct.sealer(self.db)
        self.table.guest_catalog=encode(dict(json.loads(self.table.guest_catalog),publicHost=True)).encode()

    def open_trial(self: 'Store') -> None:
        """Open the early test to strangers (trial.py): no account, the computer, the crossing and one queue."""
        # Strangers' matches are saved without waiting for the disk each time: a stopped host loses nothing, a power cut the last moves.
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=NORMAL')
        self.open_to_public()
        with self.db:
            trial.setup(self.db)
        self.trial=True
        self.table.guest_catalog=trial.catalog(self.table.guest_catalog)
        self.open_crossing()

    def open_crossing(self: 'Store') -> None:
        """The rivals, recruits, crates, cups and contracts (trial.py), for the test and for the Mac app."""
        decks=json.loads(self.table.catalog)['formats']['decks']
        self.crossing=True
        self.crews={deck['leader']:dict(deck['cards']) for deck in decks if deck['id'] in trial.DECKS}
        waiting={deck for deck,*_ in trial.MEETINGS.values()}
        self.meetings={deck['id']:dict(leader=deck['leader'],cards=deck['cards']) for deck in decks if deck['id'] in waiting or deck['id'] in trial.DECKS}
        with self.db:
            self.profiles.board()

    def __init__(self,folder,table,guard=None,strict: bool = True) -> None:
        if __package__:
            from . import formats,host_profiles
        else:
            import formats,host_profiles
        borrowed=guard is not None
        self.guard=guard or lock_directory(folder)
        try:
            self.strict=strict
            self.unfinished: dict[str, Any] | None = None  # the open games the Mac app set aside at this start
            self.db=connect(folder/DB)
            self.table=table
            self.solos={}
            self.trial = False                             # the early test (trial.py)
            self.crossing = False                          # its rivals, recruits, crates and cups, which the Mac app has too
            self.crews: dict[str, dict[str, int]] = {}     # the cards in each of its ready-made decks, by Leader
            self.meetings: dict[str, dict[str, Any]] = {}  # the decks that wait on the crossing, by their id
            self.touched: dict[str, float] = {}            # when each captain last played the computer, by the monotonic clock
            self.saved: dict[str, tuple[int, str]] = {}
            self.saved_rooms: set[str] = set()
            self.saved_solos: set[str] = set()
            self.row_entries: dict[tuple[str, str], str] = {}
            self.last_full=0.0
            self.failed=False
            self.started=time.time()
            self.folder=folder
            self.last_backup=None
            self.backup_issue=False
            self.requests=0
            self.rejects=0
            self.last_ms=0
            self.roster=roster_store.identity(roster_store.ACTIVE)
            self.season=formats.SEASON['id']
            self.version=digest(self.roster+self.season)
            self.restored=0
            self.writes=0
            self.last_write=0
            self.setup()
            self.profiles=host_profiles.Profiles(self)
            # A set this host has not seen before starts its collecting year today, once.
            with self.db:
                self.profiles.mark_releases()
                self.profiles.carry()
            self.restore()
            with self.db:
                prior=read_snapshot(self.db)
                if not prior or prior.get('roster')!=self.roster:
                    for rel in roster_store.FILES:
                        data=zlib.compress((roster_store.ACTIVE/rel).read_bytes(),1)
                        self.db.execute('INSERT OR REPLACE INTO roster(path,data) VALUES(?,?)',(rel,data))
                self.checkpoint()
            backups=list((folder/'backups').glob('*.sqlite3'))
            if backups:
                self.last_backup=max(b.stat().st_mtime for b in backups)
            self.table.host=self
            # Set only once the store is open: a store that failed to open must not answer for any deck.
            for table in (self.table,*self.solos.values()):
                table.ownership=self.profiles.unowned
            collect=self.profiles.collecting()
            self.table.catalog=encode(dict(json.loads(self.table.catalog),collect=collect)).encode()
            catalog=json.loads(self.table.guest_catalog)
            self.table.guest_catalog=encode(dict(catalog,privateHost=True,collect=collect)).encode()
            self.closing=threading.Event()
            self.wake=threading.Event()
            self.payment_issue=None
            self.poll=max(.2,float(os.environ.get('GRANDLINE_PAYMENTS_POLL','15')))
            if payments:
                threading.Thread(target=self.reconcile_forever,daemon=True).start()
        except Exception:
            if hasattr(self,'db'):
                self.db.close()
            if not borrowed:
                self.guard.close()
            raise

    def setup(self: 'Store') -> None:
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS roster (path TEXT PRIMARY KEY, data BLOB NOT NULL);
          CREATE TABLE IF NOT EXISTS control (id INTEGER PRIMARY KEY CHECK(id=1), drain INTEGER NOT NULL);
          INSERT OR IGNORE INTO control VALUES(1,0);
          CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL, proof TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS game_moves (
              key TEXT NOT NULL, n INTEGER NOT NULL, op TEXT NOT NULL, args TEXT NOT NULL, proof TEXT NOT NULL,
              PRIMARY KEY(key, n));
          CREATE TABLE IF NOT EXISTS room_rows (code TEXT PRIMARY KEY, body TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS game_rows (key TEXT PRIMARY KEY, body TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS solo_rows (owner TEXT PRIMARY KEY, body TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS results (
              token TEXT PRIMARY KEY, completed INTEGER NOT NULL, mode TEXT NOT NULL, result TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS replays (
              captain TEXT NOT NULL, token TEXT NOT NULL, rules TEXT NOT NULL, body TEXT NOT NULL, at REAL NOT NULL,
              PRIMARY KEY(captain, token));
        """)

    def close(self: 'Store') -> None:
        """Stop the reconciler and close the database, under the table lock: a pass never meets a database closing under it."""
        with self.table.lock:
            try:
                if not self.failed:
                    with self.db:
                        self.checkpoint()
            finally:
                self.failed=True
                self.closing.set()
                self.wake.set()
                self.db.close()
        self.guard.close()

    def order_row(self: 'Store', key: str) -> dict[str, Any]:
        """One order as the desks read it."""
        row=self.db.execute(f"SELECT {','.join(ORDER_FIELDS)} FROM orders WHERE id=?",(key,)).fetchone()
        if not row:
            raise ValueError('No such order.')
        return dict(zip(ORDER_FIELDS,row))

    def desk_for(self: 'Store', order: dict[str, Any]) -> dict[str, Any] | None:
        """The desk that can answer for this order under the host's current setting."""
        return payments.desk(self.db,self.profiles.setting(),order['provider'],order['mode']) if payments else None

    def ask(self: 'Store', found: dict[str, Any], call: str, value: Any) -> Any:
        """One desk call: under the table lock and in its own transaction for the practice desk, which lives in this database."""
        if found['local']:
            with self.table.lock, self.db:
                return found[call](value)
        return found[call](value)

    def view(self: 'Store', order: dict[str, Any]) -> dict[str, Any] | None:
        """An order as its owner's order history shows it."""
        return next((o for o in self.profiles.orders(order['captain']) if o['id']==order['id']),None) if order['captain'] else None

    def begun(self: 'Store', key: str, opened: dict[str, str]) -> None:
        """Keep the provider's checkout for an order still waiting to be sent."""
        with self.db:
            self.db.execute("UPDATE orders SET reference=?,url=?,state='waiting',updated=? WHERE id=? AND state='created'",
                            (opened['reference'],opened['url'],time.time(),key))

    def checkout(self: 'Store', result: dict[str, Any]) -> dict[str, Any]:
        """Send a new order to its desk and add the payment page to the reply. Called without the table lock: Stripe may be slow."""
        # The order is already saved, so a failure here leaves it for a retry or for the reconciler.
        key=result['checkout']
        with self.table.lock:
            order=self.order_row(key)
            found=self.desk_for(order)
        if order['state']=='created' and found:
            try:
                opened=self.ask(found,'begin',order)
                with self.table.lock:
                    self.begun(key,opened)
            except (RuntimeError,ValueError,OSError,KeyError) as error:
                result=dict(result,paymentError=str(error))
        with self.table.lock:
            return dict(result,order=self.view(self.order_row(key)))

    def had(self: 'Store', order: dict[str, Any]) -> bool:
        """The order's captain owns its item already, bought with Berries since the order was made."""
        owner=order['captain']
        if not owner or not self.db.execute('SELECT 1 FROM captains WHERE id=?',(owner,)).fetchone():
            return False
        return self.profiles.already(self.profiles.read(owner)['captain'],order['item'])

    def settle_order(self: 'Store', order: dict[str, Any]) -> None:
        """Ask about one unfinished order: deliver it once paid in full, expire it, or begin it again if it was never sent."""
        with self.table.lock:
            found=self.desk_for(order)
            if not found:
                # A live order may have been paid, so it waits for live to be set again; a test one moves no money.
                if order['mode']!='live':
                    with self.db:
                        self.profiles.mark(order['id'],'expired','Its payment desk is no longer set on this host. Nothing was charged.')
                return
            had=self.had(order)
            if order['state']=='created' and (had or time.time()-order['created']>CREATED_LIMIT):
                with self.db:
                    self.profiles.mark(order['id'],'expired','Bought with Berries instead. Nothing was charged.' if had else
                                       'It never reached the payment page. Nothing was charged.')
                return
        if order['state']=='created':
            opened=self.ask(found,'begin',order)
            with self.table.lock:
                self.begun(order['id'],opened)
            return
        if had:
            try:
                self.ask(found,'cancel',order['reference'])
            except (RuntimeError,ValueError,OSError,KeyError):
                pass  # a checkout already paid or closed cannot be cancelled; the lookup below says which
        seen=self.ask(found,'look',order['reference'])
        with self.table.lock, self.db:
            current=self.order_row(order['id'])['state']
            if current!='waiting':
                return
            if seen.get('payment'):
                self.db.execute('UPDATE orders SET payment=? WHERE id=?',(seen['payment'],order['id']))
            if seen['state']=='expired':
                self.profiles.mark(order['id'],'expired','Closed after it was bought with Berries. Nothing was charged.' if had else
                                   'The payment page expired. Nothing was charged.')
            elif seen['state']=='refunded':
                self.profiles.mark(order['id'],'refunded','Refunded before it was delivered. Nothing was given.')
            elif seen['state']=='disputed':
                self.db.execute("UPDATE orders SET note=? WHERE id=? AND note!=?",(DISPUTED_FIRST,order['id'],DISPUTED_FIRST))
            elif seen['state']=='paid':
                if seen['amount']!=order['amount'] or str(seen['currency'] or '').lower()!=order['currency']:
                    self.profiles.mark(order['id'],'review',f"Paid {seen['amount']} {seen['currency']} instead of "
                                       f"{order['amount']} {order['currency']}. Not delivered: refund it from the provider.")
                else:
                    self.profiles.deliver(order['id'])

    def follow(self: 'Store', provider: str, setting: dict[str, str]) -> None:
        """Apply refunds and disputes the desk reports after the last point read."""
        with self.table.lock:
            found=payments.desk(self.db,setting,provider,setting['mode'])
            if not found:
                return
            cursor=f"changes:{provider}:{setting['mode']}"
            row=self.db.execute('SELECT value FROM settings WHERE name=?',(cursor,)).fetchone()
        changes,after=self.ask(found,'changes',row[0] if row else '')
        now=time.time()
        with self.table.lock, self.db:
            for change in changes:
                # Events are read again from a little before the cursor; each one is handled once.
                if not self.db.execute('INSERT OR IGNORE INTO payment_events VALUES(?,?)',(change['id'],now)).rowcount:
                    continue
                hit=self.db.execute('SELECT id,state FROM orders WHERE payment=?',(change['payment'],)).fetchone()
                if not hit:
                    continue
                key,state=hit
                if change['kind']=='refund' and state in ('delivered','disputed','review','unclaimed'):
                    self.profiles.reverse(key,'Refunded.')
                elif change['kind']=='dispute' and state=='delivered':
                    # Pearls are held at once, as goods cannot be: they could otherwise be spent before the bank decides.
                    self.profiles.hold(key)
                    self.profiles.mark(key,'disputed','Disputed with the bank. Its Pearls are held, and any other goods stay, until the dispute ends.'
                                       if self.profiles.pearls_given(key) else 'Disputed with the bank. What it gave stays until the dispute ends.')
                elif change['kind']=='won' and state=='disputed':
                    self.profiles.release(key)
                    self.profiles.mark(key,'delivered','The dispute was decided for the store.')
                elif change['kind']=='lost' and state in ('delivered','disputed','review','unclaimed'):
                    self.profiles.reverse(key,'The dispute was lost.')
            self.db.execute('DELETE FROM payment_events WHERE at<?',(now-2*86400,))
            self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(cursor,after))

    def reconcile(self: 'Store') -> None:
        """One pass over every unfinished order and every paid one a refund or dispute could touch."""
        with self.table.lock:
            if self.failed:
                return
            setting=self.profiles.setting()
            waiting=[self.order_row(k) for (k,) in self.db.execute("SELECT id FROM orders WHERE state IN ('created','waiting')")]
            providers=[p for (p,) in self.db.execute("SELECT DISTINCT provider FROM orders WHERE state IN ('delivered','disputed','review','unclaimed')")]
        issues=[]
        for order in waiting:
            try:
                self.settle_order(order)
            except (RuntimeError,ValueError,OSError,KeyError) as error:
                issues.append(str(error))
        for provider in providers:
            try:
                self.follow(provider,setting)
            except (RuntimeError,ValueError,OSError,KeyError) as error:
                issues.append(str(error))
        self.payment_issue=issues[0] if issues else None

    def reconcile_forever(self: 'Store') -> None:
        """The reconciler: at start and every few seconds, so a closed browser or a lost reply never loses a paid order."""
        while not self.closing.is_set():
            try:
                self.reconcile()
            except (sqlite3.Error,ValueError,RuntimeError,OSError) as error:
                self.payment_issue=str(error)[:200]
            # A Berries purchase wakes it early, so an open checkout for the same item is closed at once.
            self.wake.wait(self.poll)
            self.wake.clear()

    def practice(self: 'Store', reference: str, action: str | None = None) -> str:
        """The practice checkout page, after an optional button press. Only while the host is set to test with practice."""
        setting=self.profiles.setting()
        if not payments or setting['mode']!='test' or setting['provider']!='practice':
            raise LookupError('Practice payments are off.')
        if action:
            with self.db:
                payments.practice_act(self.db,reference,action)
        return payments.practice_page(self.db,reference,self.window(reference=reference))

    def window(self: 'Store', key: str | None = None, reference: str | None = None) -> bool:
        """The order, by id or by its practice checkout, was begun in the Mac window, whose browser has no way back to it."""
        if reference is not None:
            row=self.db.execute('SELECT ord FROM practice WHERE reference=?',(reference,)).fetchone()
            key=row[0] if row else None
        row=self.db.execute('SELECT mac_window FROM orders WHERE id=?',(key,)).fetchone()
        return bool(row and row[0])

    def returned(self: 'Store', key: str) -> str:
        """The page a payment provider sends the player back to. It shows the order; only the reconciler delivers."""
        row=self.db.execute('SELECT name,state FROM orders WHERE id=?',(key,)).fetchone()
        text={'delivered':'It is in your collection.','refunded':'It was refunded.','expired':'Nothing was charged.'}.get(
            row[1] if row else '','Grandline is checking the payment. Your order history shows when it arrives.')
        name=html.escape(row[0]) if row else 'Your order'
        return ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>Grandline order</title><body style="font:16px system-ui;background:#071725;color:#eff4ed;max-width:520px;'
                f'margin:40px auto;padding:0 20px"><h1 style="font:500 29px Georgia">{name}</h1><p>{text}</p>'
                +(payments.back(self.window(key=key)) if payments else '')+'</body>')

    def restore(self: 'Store') -> None:
        state,on_disk,entries=_read_snapshot(self.db)
        self.saved=on_disk
        self.row_entries=entries
        self.saved_rooms={k for t,k in entries if t=='room_rows'}
        self.saved_solos={k for t,k in entries if t=='solo_rows'}
        if not state:
            return
        lost: dict[str, str] = {}
        try:
            self.reopen(state,lost)
        except DAMAGE as error:
            if self.strict:
                raise
            # Not one game but the record around them: no open game can be told apart, so all are set aside.
            self.table.rooms.rooms.clear()
            self.solos.clear()
            self.table.games.clear()
            self.table.rooms.friends.links=state['friends']
            self.table.rooms.friends.loaded=True
            self.restored=0
            lost={'':str(error)}
        if lost:
            # A saved game must never lock out the captains. Keep the raw record and drop only the games that failed.
            body=encode(_read_snapshot(self.db)[0])
            target=self.folder/f"unfinished-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()%10**6}.json"
            fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,'w',encoding='utf-8') as out:
                out.write(body)
                out.flush()
                os.fsync(out.fileno())
            self.unfinished=dict(file=target.name,reason=next(iter(lost.values()))[:200],
                                 count=None if '' in lost else len(lost),kept=self.restored)

    @contextlib.contextmanager
    def apart(self: 'Store', lost: dict[str, str], game: str) -> Iterator[None]:
        """One saved game's part of a restore. The strict host stops at the first fault; the Mac app notes it and goes on."""
        try:
            yield
        except DAMAGE as error:
            if self.strict:
                raise
            lost[game]=str(error) or type(error).__name__

    def reopen(self: 'Store', state: dict, lost: dict[str, str]) -> None:
        """Bring back rooms, solo games and friends from a snapshot and replay every open game. The games that fail go
        into lost and are not opened; the others are."""
        now=time.monotonic()
        delta=now-state['clock']-max(0,time.time()-state['saved'])
        manager=self.table.rooms
        manager.friends.links=state['friends']
        manager.friends.loaded=True
        for code,room in state['rooms'].items():
            with self.apart(lost,'room '+code):
                for p in room['players']:
                    p['seen']+=delta
                    p['offline']=True
                if 'finished_at' in room:
                    room['finished_at']+=delta
                if (room.get('queue') and not room['game']) or manager.is_expired(room,now):
                    continue  # nobody is in it, or a waiting peer, who must reconnect before it can be paired again
                manager.rooms[code]=room
        for owner,entry in state.get('solos',{}).items():
            with self.apart(lost,'solo '+owner):
                if entry['finished'] and (state['version']!=self.version or time.time()-state['saved']>300):
                    continue
                fields={field:entry[field] for field in SOLO_FIELDS}
                cards={n:self.table.library[n] for n in entry['numbers']}
                solo=self.personal_table(owner)
                for field,value in fields.items():
                    setattr(solo,field,value)
                solo.cards=cards
                solo.conceded=bool(entry.get('conceded'))     # written only for a match that was given up
                solo.takebacks=int(entry.get('takebacks',0))  # and this only for one in which a move was taken back
        if self.strict and (manager.rooms or self.solos) and state['version']!=self.version:
            raise OlderGames
        for name,key in [('room '+code,r['game']) for code,r in manager.rooms.items()]+[('solo '+o,s.game) for o,s in self.solos.items()]:
            if not key:
                continue
            with self.apart(lost,name):
                saved=state['games'][key]
                game=dict(setup=saved['setup'],
                    moves=[(op,args,bytes.fromhex(proof)) for op,args,proof in saved['moves']],
                    observed={(op,seat):bytes.fromhex(proof) for op,seat,proof in saved['observed']})
                if self.table.process.poll() is not None:
                    self.table.recover_worker()  # the game before this one ended the engine: replay the good ones again
                game['engine_id']=self.table.replay_game(self.table.process,game)
                self.table.games[key]=game
            if name in lost:
                kind,which=name.split(' ',1)
                del (manager.rooms if kind=='room' else self.solos)[which]
        self.table.next_game=itertools.count(1+max((int(k[1:]) for k in self.table.games),default=0))
        self.restored=len(self.table.games)

    def checkpoint(self: 'Store', changed: dict[str, set[str]] | None = None) -> None:
        now=time.monotonic()
        full=changed is None or now-self.last_full>=FULL_CHECKPOINT_INTERVAL
        manager=self.table.rooms
        rooms=manager.rooms
        live_solos={owner:s for owner,s in self.solos.items() if s.game}
        live_games={r['game'] for r in rooms.values() if r.get('game')}|{s.game for s in live_solos.values()}
        next_saved=dict(self.saved)
        next_rooms=set(self.saved_rooms)
        next_solos=set(self.saved_solos)
        next_entries=dict(self.row_entries)
        if full:
            self.db.execute('DELETE FROM room_rows')
            self.db.execute('DELETE FROM game_rows')
            self.db.execute('DELETE FROM solo_rows')
            next_rooms.clear()
            next_solos.clear()
            next_entries.clear()
            for key in next_saved.keys()-live_games:
                self.db.execute('DELETE FROM game_moves WHERE key=?',(key,))
                next_saved.pop(key,None)
            if not live_games:
                self.db.execute('DELETE FROM game_moves')
            else:
                on_disk_moves={k for (k,) in self.db.execute('SELECT DISTINCT key FROM game_moves')}
                for key in on_disk_moves-live_games:
                    self.db.execute('DELETE FROM game_moves WHERE key=?',(key,))
            write_rooms=set(rooms)
            write_solos=set(live_solos)
            write_games=set(live_games)
        else:
            for code in next_rooms-rooms.keys():
                self.db.execute('DELETE FROM room_rows WHERE code=?',(code,))
                next_rooms.discard(code)
                next_entries.pop(('room_rows',code),None)
            for owner in next_solos-live_solos.keys():
                self.db.execute('DELETE FROM solo_rows WHERE owner=?',(owner,))
                next_solos.discard(owner)
                next_entries.pop(('solo_rows',owner),None)
            for key in next_saved.keys()-live_games:
                self.db.execute('DELETE FROM game_rows WHERE key=?',(key,))
                self.db.execute('DELETE FROM game_moves WHERE key=?',(key,))
                next_saved.pop(key,None)
                next_entries.pop(('game_rows',key),None)
            write_rooms=(set(changed.get('rooms',())) & rooms.keys()) | (rooms.keys()-next_rooms)
            write_solos=(set(changed.get('solos',())) & live_solos.keys()) | (live_solos.keys()-next_solos)
            write_games=(set(changed.get('games',())) & live_games) | (live_games-next_saved.keys())
        if write_rooms:
            room_batch=[]
            for code in write_rooms:
                room_body=encode(rooms[code])
                room_batch.append((code,room_body))
                next_rooms.add(code)
                next_entries['room_rows',code]=row_entry('room_rows',code,room_body)
            self.db.executemany('INSERT OR REPLACE INTO room_rows VALUES(?,?)',room_batch)
        if write_solos:
            solo_batch=[]
            for owner in write_solos:
                s=live_solos[owner]
                # A match without a concession or a take-back is saved exactly as before, so a save reads the same on either side of an update.
                solo_body=encode(dict({field:getattr(s,field) for field in SOLO_FIELDS},numbers=list(s.cards),
                                      **({'conceded':True} if s.conceded else {}),
                                      **({'takebacks':s.takebacks} if s.takebacks else {})))
                solo_batch.append((owner,solo_body))
                next_solos.add(owner)
                next_entries['solo_rows',owner]=row_entry('solo_rows',owner,solo_body)
            self.db.executemany('INSERT OR REPLACE INTO solo_rows VALUES(?,?)',solo_batch)
        if write_games:
            game_batch=[]
            for key in write_games:
                g=self.table.games[key]
                moves=g['moves']
                prev=next_saved.get(key)
                if prev is None or len(moves)<prev[0]:
                    self.db.execute('DELETE FROM game_moves WHERE key=?',(key,))
                    start,chain=0,EMPTY_CHAIN
                else:
                    start,chain=prev
                if start<len(moves):
                    rows=[]
                    for n in range(start,len(moves)):
                        op,args,proof=moves[n]
                        raw_args,proof_hex=encode(args),proof.hex()
                        chain=move_chain(chain,n,op,raw_args,proof_hex)
                        rows.append((key,n,op,raw_args,proof_hex))
                    self.db.executemany('INSERT INTO game_moves VALUES(?,?,?,?,?)',rows)
                next_saved[key]=(len(moves),chain)
                game_body=encode(dict(setup=g['setup'],count=len(moves),chain=chain,
                                      observed=[[op,s,h.hex()] for (op,s),h in g['observed'].items()]))
                game_batch.append((key,game_body))
                next_entries['game_rows',key]=row_entry('game_rows',key,game_body)
            self.db.executemany('INSERT OR REPLACE INTO game_rows VALUES(?,?)',game_batch)
        body=encode(dict(schema=SCHEMA,version=self.version,roster=self.roster,season=self.season,saved=time.time(),clock=now,
                         friends=manager.friends.links,rows=row_checksum(next_entries)))
        self.db.execute('INSERT OR REPLACE INTO snapshot VALUES(1,?,?)',(body,digest(body)))
        self.saved=next_saved
        self.saved_rooms=next_rooms
        self.saved_solos=next_solos
        self.row_entries=next_entries
        if full:
            self.last_full=now

    @property
    def draining(self):
        return bool(self.db.execute('SELECT drain FROM control').fetchone()[0])

    def maintain(self: 'Store') -> None:
        """Called with the table lock held. Expiry must work even on an idle server."""
        manager=self.table.rooms
        now=time.monotonic()
        manager._last_sweep=now
        if self.trial:
            self.tidy(now)
        expired=list(manager.expired(now))
        if expired:
            try:
                for code in expired:
                    manager.drop(code)
                with self.db:
                    self.checkpoint()
            except Exception:
                self.failed=True
                raise

    def tidy(self: 'Store', now: float) -> None:
        """Close the matches against the computer that strangers walked away from, which would otherwise stay open for good."""
        left=[owner for owner,solo in self.solos.items() if solo.game
              and now-self.touched.setdefault(owner,now)>=(trial.DONE if solo.finished else trial.IDLE)]
        if not left:
            return
        try:
            for owner in left:
                self.solos[owner].call('end',game=self.solos[owner].game)
                del self.solos[owner], self.touched[owner]
            with self.db:
                self.checkpoint(dict(solos=set(left),games=set()))
        except Exception:
            self.failed=True
            raise

    def evidence(self: 'Store', owner: str | None, data: dict[str, Any]) -> dict[str, Any]:
        """The match a problem report is about, whole. Only the operator reads it: it holds both hands and the shuffle."""
        solo=self.solos.get(owner) if owner else None
        if solo and solo.game and solo.token==data.get('token'):
            record=replays.record_of(solo)
            return dict(match=replays.pack(record)) if record else {}
        room=self.table.rooms.rooms.get(str(data.get('code','')).upper())
        if room and room['game'] and any(p['key']==data.get('key') for p in room['players']):
            game=self.table.games[room['game']]
            return dict(game=dict(setup=game['setup'],moves=[[op,args] for op,args,_ in game['moves']]))
        return {}

    def backup(self):
        """Never rotate by deleting old user copies. Alert when the backup budget is full."""
        folder=self.folder/'backups'
        if len(list(folder.glob('*.sqlite3')))>=30:
            self.backup_issue=True
            return
        now=time.time()
        copy_database(self.folder/DB,folder/f'{time.time_ns()}.sqlite3')
        self.last_backup=now
        self.backup_issue=False

    def daily_backup(self: 'Store', keep: int = 14) -> Path | None:
        """At most one app copy a day, and only when something changed. Removes app copies beyond the newest `keep`."""
        if not self.db.execute('SELECT 1 FROM captains').fetchone():
            return None
        folder=self.folder/'backups'
        made=sorted(folder.glob('app-*.sqlite3'))
        if made and (time.time()-made[-1].stat().st_mtime<86400 or content(made[-1])==content(self.folder/DB)):
            return None
        copy=folder/f'app-{time.time_ns()}.sqlite3'
        copy_database(self.folder/DB,copy)
        self.last_backup=time.time()
        for old in sorted(folder.glob('app-*.sqlite3'))[:-keep]:
            old.unlink()
        return copy

    def adopt_solo(self: 'Store', owner: str, path: Path) -> bool:
        """Replay an unfinished solo.json for this captain. Rename it only after the store holds the game."""
        if not path.is_file() or (owner in self.solos and self.solos[owner].game):
            return False
        solo=self.personal_table(owner)
        solo.checkpoint=path
        try:
            state=solo.restore()
        except (KeyError,ValueError,TypeError,RuntimeError,OSError,IndexError,AttributeError):
            state=None
        finally:
            solo.checkpoint=None
        if not state or state['view']['result']:
            # A finished game already paid its rewards in the browser. It stays where it is.
            if solo.game:
                solo.call('end',game=solo.game)
            del self.solos[owner]
            return False
        solo.finished=False
        solo.summary=dict(token=solo.token,turn=state['view']['turn'],you=state['view']['you']['leader']['number'])
        with self.db:
            self.checkpoint()
        moved=path.with_name(path.name+'.moved')
        n=1
        while moved.exists():
            moved=path.with_name(f'{path.name}.moved.{n}')
            n+=1
        path.rename(moved)
        if self.table.game and self.table.token==solo.token:
            # The unlinked table must not write this game back to solo.json.
            self.table.call('end',game=self.table.game)
            self.table.game=None
        return True

    def status(self):
        return dict(durable=True,unfinished=self.unfinished,mode='paused' if self.failed else 'draining' if self.draining else 'online',
                    solos=sum(bool(s.game) and not s.finished for s in self.solos.values()),
                    uptime=int(time.time()-self.started),restored=self.restored,checkpoints=self.writes,
                    active=sum(bool(r['game']) and not r.get('complete') for r in self.table.rooms.rooms.values()),
                    settled=self.db.execute('SELECT count(*) FROM results').fetchone()[0],
                    version=self.version[:12],requests=self.requests,rejected=self.rejects,
                    lastRequestMs=self.last_ms,backupAt=self.last_backup,backupAttention=self.backup_issue,
                    payments=self.profiles.setting()['mode'],paymentIssue=getattr(self,'payment_issue',None))

    def personal_table(self,owner):
        if owner not in self.solos:
            # Share immutable catalog and worker dispatch only. No shared match or file checkpoints.
            solo=copy.copy(self.table)
            solo.game=solo.token=solo.checkpoint=solo.summary=None
            solo.call=self.table.call
            solo.ai_turns={}
            solo.names={}
            solo.board=None
            self.solos[owner]=solo
        return self.solos[owner]

    def ai_snapshot(self: 'Store', data: dict[str, Any]) -> 'ai_worker.Snapshot | None':
        """Under the lock: a linked captain's solo advance, for a worker to choose while the lock is free."""
        if self.failed:
            return None
        solo=self.solos.get(self.profiles.owner(data.get('profileDevice')))
        return solo.ai_snapshot(data) if solo else None

    def solo_summary(self,owner):
        """The captain's open solo match as the menu shows it, whether it has to be settled, and the event it belongs to."""
        game=self.solos.get(owner)
        if not game or not game.summary or game.finished:
            return None
        mode=game.settings['mode']
        run={mode:dict(edition=game.settings[mode]['edition'])} if mode in formats.RUNS else {}
        return dict(game.summary,binding=game.binding(),settings=dict(mode=mode,**run))

    def solo(self: 'Store', data: dict[str, Any]) -> dict[str, Any]:
        owner=data.get('_captain')
        if data.get('op')=='check':
            return self.table.owned_verdict(self.table.deck_spec(data.get('deck')),data.get('mode','extra'),owner)
        if not owner:
            raise ValueError('A linked captain is required.')
        op=data.get('op')
        solo=self.personal_table(owner)
        if self.draining and (op=='new' or not solo.game) and op!='discard':
            raise ValueError('The host is draining. Finish existing games first.')
        cup=self.crossing and op=='new' and data.get('cup') is True
        if cup:
            data=self.profiles.cup_round(owner,data)
        if self.crossing and op=='takeback' and self.profiles.in_cup(owner,solo.token):
            raise ValueError('A cup match is played without taking moves back.')
        if self.trial:
            self.touched[owner]=time.monotonic()
            if not solo.game and op!='new':
                raise ValueError('That match was closed because nobody was playing it. Start a new one from the main menu.')
            if not solo.game and sum(bool(s.game) for s in self.solos.values())>=trial.MOST_SOLO:
                raise ValueError(trial.FULL)
            # A page opened after the last match ended does not know that one either.
            if not solo.game or (op=='new' and solo.finished and 'token' not in data):
                # The page had no match to name, so the new one takes the place of an untouched one.
                opened=solo.step(dict(op='state'))
                data=dict(data,token=opened['token'],decision=opened['view']['decision'])
        if op=='draft':
            return self.profiles.draft(owner,data)
        if op=='pool':
            return self.profiles.sealed_run(owner,data)
        if op=='new' and data.get('mode')=='draft':
            self.profiles.draft(owner,data,launch=True)
        if op=='new' and data.get('mode')=='pool':
            self.profiles.sealed_run(owner,data,launch=True)
        if op=='discard' and solo.game and not solo.finished and solo.binding():
            op,data='concede',dict(data,op='concede')  # one that has to be settled is given up, not lost sight of
        if op=='discard':
            if not solo.game or data.get('token')!=solo.token:
                raise ValueError('The game has changed.')
            solo.call('end',game=solo.game)
            del self.solos[owner]
            result={'discarded':True}
        else:
            was=solo.game
            previous={k:len(g['moves']) for k,g in self.table.games.items()}
            try:
                reply=solo.step(data)
            except (RuntimeError,OSError,ValueError):
                if previous!={k:len(g['moves']) for k,g in self.table.games.items()}:
                    self.failed=True
                raise
            if op=='state' and was:
                return reply
            solo.finished=bool(reply['view']['result'])
            solo.summary=dict(token=solo.token,turn=reply['view']['turn'],you=reply['view']['you']['leader']['number'])
            result=reply
        changed=dict(solos={owner},games=set() if op=='discard' or not solo.game else {solo.game})
        over=op!='discard' and solo.finished and solo.settings['mode']!='guided'
        taught=op in ('move','advance') and solo.finished and solo.settings['mode']=='guided' and result['view']['result']['winner']==1
        record=None
        if over:
            with contextlib.suppress(*DAMAGE):  # a match that cannot be recorded still counts
                record=replays.record_of(solo)
        try:
            with self.db:
                if record:
                    self.keep_recording(owner,solo.token,record)
                if over:
                    actors=[dict(captain=owner,leader=solo.summary['you']),
                            dict(name='Computer',leader=result['view']['opponent']['leader']['number'],
                                 face=result['view']['opponent']['leader']['number'])]
                    self.record_result(dict(state=result),dict(players=actors))
                if taught:
                    self.profiles.learned(owner,'game:'+solo.settings.get('lesson','first'))
                if cup:
                    self.profiles.cup_started(owner,solo.token)
                self.checkpoint(changed)
            self.writes+=1
            self.last_write=time.monotonic()
        except Exception as error:
            self.failed=True
            raise OSError('Could not save solo game.') from error
        return result

    def keep_recording(self: 'Store', owner: str, token: str, record: dict[str, Any]) -> None:
        """A finished solo match, to be watched again: the newest ones of each captain, as many as Match history lists."""
        self.db.execute('INSERT OR IGNORE INTO replays VALUES(?,?,?,?,?)',(owner,token,record['rules'],replays.pack(record),time.time()))
        self.db.execute('DELETE FROM replays WHERE captain=? AND token NOT IN (SELECT token FROM replays WHERE captain=? ORDER BY at DESC LIMIT ?)',
                        (owner,owner,replays.KEEP))

    def recording(self: 'Store', owner: str, token: Any) -> str | None:
        """This captain's packed record of a match, or None."""
        try:
            row=self.db.execute('SELECT body FROM replays WHERE captain=? AND token=?',(owner,str(token))).fetchone()
        except sqlite3.Error as error:
            raise OSError('Storage unavailable') from error
        return row[0] if row else None

    def recordings(self: 'Store', owner: str) -> dict[str, bool]:
        """The matches this captain has a record of, and whether each can be tried here (replays.watchable)."""
        try:
            rows=self.db.execute('SELECT token,rules,body FROM replays WHERE captain=?',(owner,)).fetchall()
        except sqlite3.Error as error:
            raise OSError('Storage unavailable') from error
        return {token:made==replays.rules() or replays.watchable(body) for token,made,body in rows}

    def record_result(self,reply,personal=None):
        state=reply.get('state')
        if not state or not state['view']['result']:
            return
        token=state['token']
        result=state['view']['result']
        mode=state['settings'].get('mode','friendly')
        stamp=int(time.time()*1000)
        inserted=self.db.execute('INSERT OR IGNORE INTO results VALUES(?,?,?,?)',
                                 (token,stamp,mode,encode(result))).rowcount
        if inserted and personal and (result['reason']=='concession' or state.get('takebacks')):
            self.record_unpaid(personal,state,stamp)
        elif inserted:
            self.profiles.settle(personal or self.table.rooms.rooms[reply['code']],state,stamp)

    def record_unpaid(self: 'Store', personal: dict[str, Any], state: dict[str, Any], stamp: int) -> None:
        """A solo match that pays nothing: its line in the history, and no gain. One its captain conceded is also a loss of the
        event's run and the rank; otherwise starting a match and giving it up at once would pay every time. One with moves
        taken back is practice, which only Bot Match allows (replays.offer), so it has no run and no rank."""
        player,other=personal['players']
        entry=self.profiles.read(player['captain'])
        if any(r['token']==state['token'] for r in entry['results']):
            return
        settings=state['settings']
        mode=settings['mode']
        shelf=formats.RUNS.get(mode)
        track='draftRank' if shelf else 'rank'
        before=entry.get(track,0)
        entry[track]=before-1 if (mode.endswith('_ranked') or shelf) and before%6 else before
        if shelf:
            run=entry[shelf][settings[mode]['edition']]
            run['results'][state['token']]=False
            run['version']+=1
        # brought: the mark of a result that is history only, which no bounty or achievement counts (Profiles.claim).
        entry['results'].append(dict(token=state['token'],mode=mode,seat=1,result=state['view']['result'],
            turn=state['view']['turn'],finished=stamp,you=player['leader'],opponent=other['leader'],name=other['name'],
            face=other['face'],before=before,after=entry[track],human=False,brought=True,
            **({'takebacks':state['takebacks']} if state.get('takebacks') else {}),
            **self.profiles.conditions(state,1)))
        if self.profiles.in_cup(player['captain'],state['token']):
            entry['results'][-1]['staked']=True
        self.profiles.cup_result(player['captain'],entry,state['token'],False,None)
        self.profiles.save(player['captain'],entry)

    def request(self: 'Store', path: str, body: dict[str, Any]) -> dict[str, Any]:
        if self.failed:
            raise OSError('Host paused')
        started=time.monotonic()
        self.requests+=1
        try:
            return self._request(path,body)
        except (ValueError,RuntimeError):
            self.rejects+=1
            raise
        except sqlite3.Error as error:
            self.failed=True
            raise OSError('Storage unavailable') from error
        finally:
            self.last_ms=round((time.monotonic()-started)*1000,2)

    def complain(self: 'Store', body: dict[str, Any]) -> dict[str, Any]:
        """Report or block the other captain of a match this captain sits in. Neither changes the match being played."""
        if not self.public:
            raise ValueError('Reports are for hosts open to everyone.')
        data,_=self.profiles.identify(body)
        me=str(data['_captain'])
        room=self.table.rooms.rooms.get(str(data.get('code','')).upper())
        players=room['players'] if room and room['game'] else []
        seat=next((i for i,p in enumerate(players) if p['key']==data.get('key') and p.get('captain')==me),None)
        if seat is None or not players[1-seat].get('captain'):
            raise ValueError('That match is no longer open.')
        rival=players[1-seat]
        with self.db:
            if data['op']=='report':
                conduct.report(self.db,me,rival['captain'],rival['name'],data.get('reason'),room['token'])
            if data['op']=='block' or data.get('block') is True:
                conduct.block(self.db,me,rival['captain'],rival['name'])
                book=self.table.rooms.friends
                pair=':'.join(sorted([me,rival['captain']]))
                book.pending.pop(pair,None)
                if book.links.pop(pair,None):
                    self.checkpoint(dict(rooms=set(),games=set()))
        return dict(noted=True)

    def _request(self: 'Store', path: str, body: dict[str, Any]) -> dict[str, Any]:
        if path=='/profile':
            return self.profiles.request(body)
        if path=='/table':
            proof=body.get('profileDevice')
            owner=self.profiles.owner(proof)
            return self.solo(dict(body,_captain=owner))
        op=body.get('op')
        if op in ('report','block'):
            return self.complain(body)
        admission=op in ('create','join','find','rematch','start') or (
            op=='friends' and body.get('action') in ('challenge','play'))
        if admission and self.draining:
            raise ValueError('Host is draining. Finish existing matches before new ones start.')
        manager=self.table.rooms
        now=time.monotonic()
        expired=manager.sweep(now)
        body_code=str(body.get('code','')).upper()
        if body_code in manager.rooms and manager.is_expired(manager.rooms[body_code],now):
            manager.drop(body_code)
            expired.append(body_code)
        data,existing=self.profiles.identify(body)
        req_code=str(data.get('code','')).upper()
        req_room=manager.rooms.get(req_code)
        if op=='poll' and req_room and req_room.get('complete') and not req_room.get('queue') and self.draining:
            data=dict(data,_draining=True)
        before=len(manager.rooms)
        before_games=len(self.table.games)
        before_mutations=manager.mutations
        before_game=req_room.get('game') if req_room else None
        before_moves=len(self.table.games[before_game]['moves']) if before_game and before_game in self.table.games else None
        try:
            reply=manager.update(data)
            if existing:
                reply['key']=existing
        except ValueError:
            if expired or manager.mutations!=before_mutations:
                try:
                    with self.db:
                        self.checkpoint(dict(rooms=set(),games=set()))
                    self.writes+=1
                    self.last_write=time.monotonic()
                except Exception as exc:
                    self.failed=True
                    raise OSError('Checkpoint failed. Restart required.') from exc
            raise
        except (RuntimeError,OSError):
            after_moves=len(self.table.games[before_game]['moves']) if before_game and before_game in self.table.games else None
            if (manager.mutations!=before_mutations or len(self.table.games)!=before_games
                    or after_moves!=before_moves):
                self.failed=True
            raise
        # Pure presence updates are coalesced. Polls can also start rematches or finish games.
        heartbeat=op=='available' or (op=='friends' and body.get('action')=='list') or (
            op=='poll' and not reply.get('finished') and not reply.get('state'))
        if (heartbeat and not expired and before==len(manager.rooms)
                and manager.mutations==before_mutations and time.monotonic()-self.last_write<10):
            return reply
        changed_rooms: set[str] = set()
        if req_code in manager.rooms:
            changed_rooms.add(req_code)
        reply_code=reply.get('code')
        if isinstance(reply_code,str) and reply_code in manager.rooms:
            changed_rooms.add(reply_code)
        if op=='friends' and body.get('action')=='play':
            seat=reply.get('seat')
            if isinstance(seat,dict) and isinstance(seat.get('code'),str) and seat['code'] in manager.rooms:
                changed_rooms.add(seat['code'])
        changed_games={manager.rooms[code]['game'] for code in changed_rooms if manager.rooms[code].get('game')}
        try:
            with self.db:
                self.record_result(reply)
                self.checkpoint(dict(rooms=changed_rooms,games=changed_games))
            self.writes+=1
            self.last_write=time.monotonic()
        except Exception as exc:
            self.failed=True
            raise OSError('Checkpoint failed. Restart required.') from exc
        return reply
