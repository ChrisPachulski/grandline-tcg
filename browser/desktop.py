"""Grandline.app starts one private server. Only a host action opens a LAN listener."""
import errno
import ipaddress
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from collections.abc import Callable
from typing import IO, cast
from pathlib import Path

if __package__:
    from . import roster_store
else:
    import roster_store
if __name__=='__main__':
    roster_store.desktop_release()

if __package__:
    from . import friends, gui, host_store, play, roster, trial
else:
    import friends
    import gui
    import host_store
    import play
    import roster
    import trial
import sqlite3
import time

TAILSCALE = Path('/Applications/Tailscale.app/Contents/MacOS/Tailscale')
TAILNET = ipaddress.ip_network('100.64.0.0/10')  # Tailscale hands each device one address in this range


def local_address():
    if os.environ.get('GRANDLINE_SHARE_ADDRESS'):  # tests share on loopback instead of Wi-Fi
        return os.environ['GRANDLINE_SHARE_ADDRESS']
    for interface in ('en0', 'en1', 'en2', 'en3'):
        read = subprocess.run(['/usr/sbin/ipconfig', 'getifaddr', interface], capture_output=True, text=True)
        if not read.stdout.strip():
            continue
        ip = ipaddress.IPv4Address(read.stdout.strip())
        if any(ip in ipaddress.ip_network(address) for address in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
            return str(ip)
    raise ValueError('Connect to a private network first.')


def tailnet() -> tuple[str, str | None] | None:
    """This Mac's Tailscale IPv4 address and name, as Tailscale itself reports them; None when it is off or missing.
    Only devices the owner let into the tailnet reach that address, so a phone hotspot's 100.x address never counts."""
    if 'GRANDLINE_TAILNET_ADDRESS' in os.environ:  # tests stand in for Tailscale on loopback
        ip = os.environ['GRANDLINE_TAILNET_ADDRESS']
        return (ip, os.environ.get('GRANDLINE_TAILNET_NAME', '').lower() or None) if ip else None
    if os.environ.get('GRANDLINE_SHARE_ADDRESS'):  # a test sharing on loopback never opens the real tailnet
        return None
    try:
        read = subprocess.run([str(TAILSCALE), 'status', '--json'], capture_output=True, text=True, timeout=10)
        status = json.loads(read.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    me = status.get('Self') or {}
    ips = [ip for ip in me.get('TailscaleIPs') or [] if '.' in ip and ipaddress.IPv4Address(ip) in TAILNET]
    if status.get('BackendState') != 'Running' or not ips:
        return None
    return ips[0], (me.get('DNSName') or '').rstrip('.').lower() or None


VERSION = '0.4.1'  # the app version in app/src-tauri/tauri.conf.json
PRIMARY_PORT = int(os.environ.get('GRANDLINE_PORT', '48787'))
STATE = Path.home()/'Library/Application Support/dev.grandline.client'
HOST = STATE/'host'
WINDOW = HOST/'window.key'
REPORTS = STATE/'reports'


def bonjour_name() -> str | None:
    """This Mac's .local name in lower case, or None."""
    name = os.environ.get('GRANDLINE_SHARE_NAME')
    if name is None:
        read = subprocess.run(['/usr/sbin/scutil', '--get', 'LocalHostName'], capture_output=True, text=True)
        name = read.stdout.strip() and read.stdout.strip()+'.local'
    return name.lower() or None


def window_key(store: 'host_store.Store | None') -> str | None:
    """The device key of the Mac window's captain, while that captain exists."""
    try:
        key = WINDOW.read_text().strip()
        return key if store and store.profiles.owner(key) else None
    except (OSError, ValueError):
        return None


def open_store(table: gui.Table, guard: IO[str]) -> 'tuple[host_store.Store | None, str | None]':
    """The captains' database, or None with the reason. An unreadable database is left exactly as it is."""
    db = HOST/host_store.DB
    try:
        fresh = not db.exists() or host_store.verify(db) is None
        store = host_store.Store(HOST, table, guard, strict=False)
        store.open_crossing()
    except (sqlite3.Error, ValueError, OSError, RuntimeError, KeyError, TypeError, IndexError, AttributeError) as error:
        # No saved state may stop the app from starting: the window plays from browser storage instead.
        print('Grandline.app: captains database unavailable:', error, file=sys.stderr, flush=True)
        return None, 'The saved captains could not be read. They are untouched. This window plays from browser storage.'
    if fresh and (STATE/'friends.json').exists():
        try:
            book = friends.Book(table.rooms, STATE/'friends.json')
            book.load()
            table.rooms.friends.links = {**book.links, **table.rooms.friends.links}
            with store.db:
                store.checkpoint()
        except (ValueError, OSError, sqlite3.Error) as error:
            print('Grandline.app: friends.json not imported:', error, file=sys.stderr, flush=True)
    try:
        store.daily_backup()
    except (OSError, ValueError, sqlite3.Error) as error:
        store.backup_issue = True
        print('Grandline.app: backup failed:', error, file=sys.stderr, flush=True)
    return store, None


class DesktopServer(ThreadingHTTPServer):
    next_sweep = 0
    sweeps = False                 # only the window's server sweeps, not the guest listener it shares
    authority: str
    table: gui.Table
    share_lock: threading.Lock
    check_lock: threading.Lock
    guest: 'DesktopServer | None' = None
    away: 'DesktopServer | None' = None    # the listener on this Mac's Tailscale address, for friends away from home
    catalog: Callable[[], bytes]
    guest_catalog: bytes
    permanent: str
    authorities: set[str]

    def share_table(self, table: gui.Table) -> None:
        """The two listeners share games, but each advertises its own reachable origin."""
        self.table=table
        self.guest_catalog=table.guest_catalog
        if table.host:
            self.guest_catalog=json.dumps(dict(json.loads(table.guest_catalog),
                autoLink=True, permanent='http://'+self.permanent)).encode()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def service_actions(self: 'DesktopServer') -> None:
        """Every ten seconds, drop rooms whose players left, as the private host does."""
        store = self.sweeps and self.table.host
        if not store or store.failed or time.monotonic() < self.next_sweep:
            return
        self.next_sweep = time.monotonic()+10
        with self.table.lock:
            try:
                store.maintain()
            except (OSError, sqlite3.Error, ValueError, RuntimeError, KeyError) as error:
                print('Grandline.app: expiry sweep failed:', error, file=sys.stderr, flush=True)


def server_for(address: str, port: int, handler: type[BaseHTTPRequestHandler], *, retries: int = 0,
               kind: type[DesktopServer] = DesktopServer) -> DesktopServer:
    # WebKit partitions local storage by port. A quitting window may still be
    # closing its socket while the next window starts.
    while True:
        try:
            server = kind((address, port), handler)
            break
        except OSError as err:
            if err.errno != errno.EADDRINUSE:
                raise
            if not retries:
                server = kind((address, 0), handler)
                break
            retries -= 1
            time.sleep(0.1)
    server.authority = f'{address}:{server.server_port}'
    return server


PREFERENCE = gui.operations.report_path().with_name('auto.json')
FULL = PREFERENCE.with_name('full.json')


def automatic():
    try:
        return json.loads(PREFERENCE.read_text()) is True
    except (OSError, ValueError):
        return False


def start_scan(server):
    if not server.check_lock.acquire(blocking=False):
        return False

    def run():
        try:
            with tempfile.TemporaryDirectory() as scratch:
                roster.refresh(Path(scratch)/'scan',publish=True)
        except Exception as error:  # noqa: BLE001 - a background roster check reports any failure, then frees its lock
            print('Roster check failed',error,file=sys.stderr,flush=True)
        finally:
            server.check_lock.release()

    threading.Thread(target=run,daemon=True).start()
    return True


def scheduled_checks(server):
    digest=gui.operations.roster_store.digest(gui.operations.ROSTER)
    while True:
        if automatic():
            try:
                due = (time.time()-FULL.stat().st_mtime >= 12*3600
                       or gui.operations.source_report(digest,FULL)["status"]=="stale")
            except FileNotFoundError:
                due = True
            if due:
                start_scan(server)
        time.sleep(60)


class DesktopHandler(gui.Handler):
    def desk(self: 'DesktopHandler') -> DesktopServer:
        """This handler's server, with the attributes serve_window gives it."""
        return cast(DesktopServer, self.server)

    def do_GET(self):
        server = self.desk()
        if self.headers.get('Host')!=server.authority:
            return self.send_error(403)
        if self.path=='/':
            print('Grandline.app: loading packaged interface',file=sys.stderr,flush=True)
        if self.path=='/desktop/scan':
            return self.send(json.dumps(dict(running=server.check_lock.locked(),auto=automatic())).encode())
        if self.path=='/catalog':
            return self.send(server.catalog())
        super().do_GET()

    def linked(self: 'DesktopHandler', data: dict, result: dict) -> None:
        """The first captain linked from this window becomes the Mac's own, kept apart from browser storage and port."""
        store = self.desk().table.host
        if not store or data.get('op') not in ('enable', 'link', 'recover') or not result.get('owner') or window_key(store):
            return
        try:
            HOST.mkdir(parents=True, exist_ok=True)
            spare = WINDOW.with_name('window.key.new')
            spare.unlink(missing_ok=True)
            with os.fdopen(os.open(spare, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as out:
                out.write(data['device'])
                out.flush()
                os.fsync(out.fileno())
            os.replace(spare, WINDOW)
            if store.adopt_solo(result['owner'], STATE/'solo.json'):
                result['solo'] = store.solo_summary(result['owner'])
        except (OSError, sqlite3.Error) as error:
            print('Grandline.app: window captain not saved:', error, file=sys.stderr, flush=True)

    def in_window(self: 'DesktopHandler') -> bool:
        """This listener serves the Mac window only; phones use the guest listener's plain handler."""
        return True

    def keep_report(self: 'DesktopHandler', name: str, report: dict) -> dict:
        """The Mac window cannot download, so this Mac writes the report: one new file, in a folder of its own."""
        REPORTS.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(REPORTS/name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as out:
            json.dump(report, out, ensure_ascii=False, indent=1)
        return dict(name=name, whole=report['match'] is not None, saved=str(REPORTS/name))

    def reveal(self: 'DesktopHandler') -> None:
        """Show one saved report in Finder."""
        try:
            size=int(self.headers.get('Content-Length','0'))
            body=json.loads(self.rfile.read(size)) if 0<size<=4096 else {}
            name=body.get('name') if isinstance(body,dict) else None
            # Only a report of this folder: the name must be one that the folder itself lists.
            if not REPORTS.is_dir() or name not in {path.name for path in REPORTS.iterdir()}:
                raise ValueError('That report is no longer there.')
            subprocess.run(['/usr/bin/open','-R',str(REPORTS/name)],check=True,timeout=10,capture_output=True)
        except (ValueError,OSError,subprocess.SubprocessError) as error:
            return self.send(json.dumps({'error':str(error)}).encode(),status=400)
        return self.send(b'{}')

    def open_payment(self: 'DesktopHandler', server: DesktopServer) -> None:
        """Open a payment page of the window's own captain in the Mac's browser: the window itself stays on Grandline."""
        # Only an order of that captain still waiting for payment, at the address its desk gave, is opened.
        store=server.table.host
        try:
            size=int(self.headers.get('Content-Length','0'))
            body=json.loads(self.rfile.read(size)) if 0<size<=4096 else {}
            with server.table.lock:
                owner=store.profiles.owner(window_key(store)) if store and not store.failed and window_key(store) else None
                row=store.db.execute('SELECT captain,state,url FROM orders WHERE id=?',(str(body.get('order','')),)).fetchone() if owner else None
            if not row or row[0]!=owner or row[1]!='waiting' or not str(row[2]).startswith(('https://','http://')):
                raise ValueError('That payment page is not open for this captain.')
            subprocess.run(['/usr/bin/open',row[2]],check=True,timeout=10,capture_output=True)
        except (ValueError,sqlite3.Error,OSError,subprocess.SubprocessError) as error:
            return self.send(json.dumps({'error':str(error)}).encode(),status=400)
        return self.send(b'{}')

    def do_POST(self):
        if self.path not in ('/desktop/share','/desktop/ready','/desktop/scan','/desktop/automatic/on','/desktop/automatic/off',
                             '/desktop/captains','/desktop/reconnect','/desktop/pay','/desktop/reveal'):
            return super().do_POST()
        server = self.desk()
        if (self.headers.get('Host')!=server.authority or
                self.headers.get('Origin')!='http://'+server.authority or
                self.headers.get('Content-Type')!='application/json'):
            return self.send_error(403)
        if self.path=='/desktop/pay':
            return self.open_payment(server)
        if self.path=='/desktop/reveal':
            return self.reveal()
        if self.path in ('/desktop/captains','/desktop/reconnect'):
            # Only the Mac's own window can list captains or hand out a reconnect code.
            store=server.table.host
            try:
                if not store or store.failed:
                    raise ValueError('Captains are unavailable in this window.')
                size=int(self.headers.get('Content-Length','0'))
                body=json.loads(self.rfile.read(size)) if 0<size<=4096 else {}
                with server.table.lock:
                    if self.path=='/desktop/captains':
                        result=dict(captains=store.profiles.captains())
                    else:
                        result=store.profiles.pair(str(body.get('captain','')))
            except (ValueError,sqlite3.Error) as error:
                return self.send(json.dumps({'error':str(error)}).encode(),status=400)
            return self.send(json.dumps(result).encode())
        if self.path=='/desktop/scan':
            return self.send(json.dumps(dict(started=start_scan(server))).encode())
        if self.path.startswith('/desktop/automatic/'):
            try:
                gui.operations.publish(self.path.endswith('/on'),PREFERENCE)
                return self.send(b'{}')
            except OSError:
                return self.send(b'{"error":"Could not save preference."}',status=500)
        if self.path=='/desktop/ready':
            print(f'Grandline.app {VERSION}: main menu rendered', file=sys.stderr, flush=True)
            return self.send(b'{}')
        with server.share_lock:
            problem=None
            try:
                if not server.guest:
                    guest=server_for(local_address(), server.server_port, gui.GuestHandler)
                    name=bonjour_name()
                    # Phones may use the Bonjour name or the number address, and nothing else.
                    guest.permanent=f'{name}:{guest.server_port}' if name else guest.authority
                    guest.authorities={guest.authority.lower(),guest.permanent}
                    guest.share_table(server.table)
                    server.guest=guest
            except (OSError, ValueError) as error:
                problem=error
            tail=None if server.away else tailnet()
            if tail:
                try:
                    away=server_for(tail[0], server.server_port, gui.GuestHandler)
                    # The link is the number address: Tailscale keeps it for this Mac, and it works on a friend's device
                    # whose Tailscale names are off. The tailnet name for this Mac is accepted too, and nothing else.
                    away.permanent=away.authority
                    away.authorities={away.authority.lower()}|({f'{tail[1]}:{away.server_port}'} if tail[1] else set())
                    away.share_table(server.table)
                    server.away=away
                except OSError as error:
                    problem=problem or error
            guest,away=server.guest,server.away
            if not guest and not away:
                return self.send(json.dumps({'error':str(problem or 'Connect to a private network first.')}).encode(),
                                 status=400)
            away_url='http://'+away.permanent+'/#lobby' if away else None
            self.send(json.dumps({'url':'http://'+guest.permanent+'/#lobby' if guest else away_url,
                                  'fallback':'http://'+guest.authority+'/#lobby' if guest else None,
                                  'away':away_url}).encode())


def serve_window():
    gui.ART = Path(os.environ['GRANDLINE_CARDS'])
    with server_for('127.0.0.1', PRIMARY_PORT, DesktopHandler, retries=15) as server:
        server.sweeps=True
        server.share_lock=threading.Lock()
        server.check_lock=threading.Lock()
        server.guest=None
        server.away=None
        try:
            guard=host_store.lock_directory(HOST)
        except (RuntimeError, OSError) as error:
            # Another Grandline window owns the saved captains: this one stays a session-only profile.
            print('Grandline.app: temporary profile:', error, file=sys.stderr, flush=True)
            guard=None
        with tempfile.TemporaryFile() as log, gui.ExitStack() as workers:
            def launch():
                return workers.enter_context(play.open_server(log))
            # Unlinked windows keep the browser-only solo table and its save, so a failed import still plays.
            server.table = table = gui.Table(launch(), STATE/'solo.json' if guard else None, restart=launch)
            table.app = 'Grandline '+VERSION
            table.ai = gui.ai_worker.pool(launch)
            gui.offer_admiral(table, workers, log)
            store, issue = open_store(table, guard) if guard else (None, None)
            if guard and not store:
                table.rooms.friends.path = STATE/'friends.json'

            def catalog() -> bytes:
                """This window's catalog, with the Mac window's key while its captain exists."""
                extra: dict[str, object] = dict(desktop=True, temporaryProfile=guard is None)
                if issue:
                    extra['storageIssue'] = issue
                if store:
                    with table.lock:
                        key = window_key(store)
                    extra.update(privateHost=True, autoLink=True, unfinished=store.unfinished)
                    if key:
                        extra['windowKey'] = key
                page = trial.catalog(table.catalog, early=False) if store else table.catalog
                return json.dumps({**json.loads(page), **extra}).encode()
            server.catalog = catalog

            def parent_closed():
                sys.stdin.buffer.read()
                server.shutdown()

            if guard:
                threading.Thread(target=scheduled_checks,args=(server,),daemon=True).start()
            threading.Thread(target=parent_closed, daemon=True).start()
            print(server.server_port, flush=True)
            try:
                server.serve_forever(poll_interval=0.1)
            finally:
                for listener in (server.guest, server.away):
                    if listener:
                        listener.shutdown()
                        listener.server_close()
                if store:
                    store.close()
                elif guard:
                    guard.close()

if __name__=='__main__':
    serve_window()
