"""Standalone private Grandline host and local operator commands."""
import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import tempfile
import signal
import sqlite3
import subprocess
import sys
import time
from http.server import ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if __package__:
    from . import host_store
else:
    import host_store
if TYPE_CHECKING:
    import gui


class PrivateServer(ThreadingHTTPServer):
    request_queue_size=64
    next_backup=0
    next_sweep=0
    # Set by serve() once the server is listening (gui is imported only after host_store.prepare).
    table: 'gui.Table'
    authority: str
    origin: str
    backup_interval: float

    def service_actions(self):
        store=self.table.host
        now=time.monotonic()
        if store.failed:
            return
        if now>=self.next_sweep:
            with self.table.lock:
                store.maintain()
            self.next_sweep=now+10
        if self.backup_interval and now>=self.next_backup:
            self.next_backup=now+self.backup_interval
            try:
                store.backup()
            except (OSError,sqlite3.Error,ValueError):
                store.backup_issue=True
                print('Automatic backup failed. Check the local state directory.',file=sys.stderr)


def supervise(args):
    """Local foreground supervisor. No login item or system service is installed."""
    if not args.port:
        raise ValueError('A stable port is required for a supervised host')
    command=[sys.executable,'-Bu',str(Path(__file__).resolve()),'run','--port',str(args.port),
             '--state',str(args.state),'--backup-hours',str(args.backup_hours)]
    if args.origin:
        command.extend(['--origin',args.origin])
    if args.roster_dir:
        command.extend(['--roster-dir',str(args.roster_dir)])
    failures=[]
    def stop(*unused):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    while True:
        child=subprocess.Popen(command,start_new_session=True)
        try:
            status=child.wait()
            if not status:
                return
        except KeyboardInterrupt:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            return
        now=time.monotonic()
        failures=[t for t in failures if now-t<120]+[now]
        if len(failures)>3:
            raise RuntimeError('Host stopped repeatedly. Inspect its state before restarting.')
        print('Host exited. Restarting from the last committed checkpoint.',file=sys.stderr)
        time.sleep(2**(len(failures)-1))


def serve(args,guard):
    signal.signal(signal.SIGINT,signal.default_int_handler)
    signal.signal(signal.SIGTERM,signal.default_int_handler)
    host_store.prepare(args.state,args.roster_dir)
    if __package__:
        from . import gui,play
    else:
        import gui,play
    if args.origin:
        origin=urlsplit(args.origin)
        if (origin.scheme!='https' or not origin.hostname or origin.username is not None
                or args.origin!='https://'+origin.netloc or origin.port==0):
            raise ValueError('Supply the exact HTTPS origin of the private proxy')
    with PrivateServer(('127.0.0.1',args.port),gui.GuestHandler) as server:
        server.backup_interval=args.backup_hours*3600
        server.authority=origin.netloc if args.origin else f'127.0.0.1:{server.server_port}'
        server.origin=args.origin or 'http://'+server.authority
        with ExitStack() as workers, tempfile.TemporaryFile() as log:
            def launch():
                return workers.enter_context(play.open_server(log))
            server.table=gui.Table(launch(),restart=launch)
            store=host_store.Store(args.state,server.table,guard)
            try:
                print(f'Grandline private host  {server.origin}/',flush=True)
                server.serve_forever(poll_interval=.2)
            except KeyboardInterrupt:
                pass
            finally:
                with server.table.lock:
                    store.failed=True
                    store.close()


def set_payments(db: Path, mode: str, provider: str) -> dict[str, str]:
    """The payment setting, kept in the host database like draining. Only the person at the host sets it; no page can."""
    provider='stripe' if mode=='live' else provider
    with closing(host_store.connect(db)) as connection, connection:
        connection.execute('CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        connection.executemany('INSERT OR REPLACE INTO settings VALUES(?,?)',[('payments',mode),('provider',provider)])
    return dict(payments=mode,provider=provider)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['run','supervise','status','backup','restore','drain','resume','payments'])
    parser.add_argument('--state',type=Path,required=True,help='Directory private to this host')
    parser.add_argument('--backup-hours',type=int,default=0,choices=range(0,25),metavar='0..24',
                        help='Snapshot at startup and every N hours. Zero disables automatic copies.')
    parser.add_argument('--port',type=int,default=48800)
    parser.add_argument('--roster-dir',type=Path,help='Opt into approved scheduled releases from this private store')
    parser.add_argument('--origin',help='Optional exact origin of an access-controlled HTTPS proxy')
    parser.add_argument('--file',type=Path,help='Backup destination or restore source')
    parser.add_argument('--mode',choices=['off','test','live'],help='payments: off (the default), test or live')
    parser.add_argument('--provider',choices=['practice','stripe'],default='practice',
                        help='payments in test mode: the practice desk or Stripe with a test key. Live always uses Stripe.')
    args=parser.parse_args()
    os.umask(0o077)
    db=args.state/host_store.DB
    if args.action=='supervise':
        return supervise(args)
    if args.action=='run':
        with host_store.lock_directory(args.state) as guard:
            return serve(args,guard)
    if args.action in ('backup','restore'):
        if not args.file:
            parser.error('Specify --file')
        if args.action=='restore':
            if args.state.exists():
                parser.error('Restore into a new state directory, leaving current files intact')
            result=host_store.copy_database(args.file,db)
        else:
            result=host_store.copy_database(db,args.file)
    elif args.action=='payments':
        if not db.is_file():
            parser.error('Host state not found. Start the host once first.')
        if args.mode is None:
            parser.error('Specify --mode off, test or live')
        result=set_payments(db,args.mode,args.provider)
    else:
        if not db.is_file():
            parser.error('Host state not found')
        with closing(host_store.connect(db,args.action=='status')) as connection:
            if args.action!='status':
                with connection:
                    connection.execute('UPDATE control SET drain=?',(int(args.action=='drain'),))
            result=host_store.inspect(connection)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    run()
