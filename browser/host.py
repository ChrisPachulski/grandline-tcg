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
from collections.abc import Callable, Iterable
from http.server import ThreadingHTTPServer
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if __package__:
    from . import conduct,host_store,trial
else:
    import conduct,host_store,trial
if TYPE_CHECKING:
    import gui


OLDER_GAMES=78  # the exit code of a host that will not open games another build began; starting it again cannot help


class Stopped(Exception):
    """Raised by the serving loop itself, never by a signal handler, to leave serve_forever."""


def stop_on_signal(server: 'PrivateServer') -> None:
    """From now on SIGINT and SIGTERM only mark the server stopping; its loop's next pass ends serve_forever."""
    # A handler that raises lands wherever the main thread is: inside a lock, a weakref callback or Thread.start,
    # where Python drops it or turns it into another error, and the host serves on. A flag cannot be lost.
    def asked(signum: int, frame: Any) -> None:
        """Record the stop. Nothing else happens inside a signal handler."""
        server.stopping=True
    signal.signal(signal.SIGINT,asked)
    signal.signal(signal.SIGTERM,asked)


def serve_until_stopped(server: 'PrivateServer', store: Any) -> None:
    """Serve until a stop is asked for, then close the store, whichever way the loop ended."""
    try:
        server.serve_forever(poll_interval=.2)
    except (Stopped,KeyboardInterrupt):
        pass
    finally:
        store.close()


class PrivateServer(ThreadingHTTPServer):
    request_queue_size=64
    next_backup=0
    next_sweep=0
    stopping=False
    # Set by serve() once the server is listening (gui is imported only after host_store.prepare).
    table: 'gui.Table'
    authority: str
    origin: str
    backup_interval: float
    limits: Callable[[str, Iterable[str]], int] | None = None  # set only for a host open to strangers

    def service_actions(self: 'PrivateServer') -> None:
        """Called by serve_forever on every pass, in the main thread: stop when asked, sweep expired rooms, back up."""
        if self.stopping:
            raise Stopped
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


def host_command(args: Any) -> list[str]:
    """The command line of the supervised host; a test puts its own child here."""
    command=[sys.executable,'-Bu',str(Path(__file__).resolve()),'run','--port',str(args.port),
             '--state',str(args.state),'--backup-hours',str(args.backup_hours)]
    if args.origin:
        command.extend(['--origin',args.origin])
    if args.public:
        command.append('--public')
    if args.trial:
        command.append('--trial')
    if args.roster_dir:
        command.extend(['--roster-dir',str(args.roster_dir)])
    return command


def supervise(args: Any) -> None:
    """Local foreground supervisor. No login item or system service is installed."""
    if not args.port:
        raise ValueError('A stable port is required for a supervised host')
    command=host_command(args)
    failures=[]
    stopping: list[float] = []  # when each stop was asked, by the monotonic clock
    child: subprocess.Popen | None = None
    def stop(signum: int, frame: Any) -> None:
        """Record the stop and pass it to the running host; raising here could land inside Popen and lose the child."""
        stopping.append(time.monotonic())
        if child is not None:
            child.send_signal(signal.SIGTERM)
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    while not stopping:
        child=subprocess.Popen(command,start_new_session=True)
        if stopping:
            child.send_signal(signal.SIGTERM)  # asked between the start and the line above
        status=None
        while status is None:
            try:
                status=child.wait(timeout=.2)
            except subprocess.TimeoutExpired:
                # The host stops itself within a second; one still running 8 s after the stop is killed.
                if stopping and time.monotonic()-stopping[0]>=8:
                    child.kill()
                    status=child.wait()
        if stopping:
            return
        if not status:
            return
        if status==OLDER_GAMES:
            sys.exit(status)  # the host has said what to do
        now=time.monotonic()
        failures=[t for t in failures if now-t<120]+[now]
        if len(failures)>3:
            raise RuntimeError('Host stopped repeatedly. Inspect its state before restarting.')
        print('Host exited. Restarting from the last committed checkpoint.',file=sys.stderr)
        # Short naps, so a stop asked during the wait is seen within a fifth of a second.
        until=time.monotonic()+2**(len(failures)-1)
        while not stopping and time.monotonic()<until:
            time.sleep(.2)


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
    if (args.public or args.trial) and not args.origin:
        raise ValueError('A host open to everyone needs --origin, the HTTPS address of its proxy')
    with PrivateServer(('127.0.0.1',args.port),gui.GuestHandler) as server:
        server.backup_interval=args.backup_hours*3600
        server.authority=origin.netloc if args.origin else f'127.0.0.1:{server.server_port}'
        server.origin=args.origin or 'http://'+server.authority
        with ExitStack() as workers, tempfile.TemporaryFile() as log:
            def launch():
                return workers.enter_context(play.open_server(log))
            server.table=gui.Table(launch(),restart=launch)
            server.table.ai=gui.ai_worker.pool(launch)
            if args.trial:
                gui.ART=Path(os.environ['GRANDLINE_CARDS']) if os.environ.get('GRANDLINE_CARDS') else args.state/'no-pictures'  # none: drawn faces
            gui.offer_admiral(server.table,workers,log)  # on the test it only gives hints and reviews: trial.py has no such level
            store=host_store.Store(args.state,server.table,guard)
            if args.trial:
                store.open_trial()
                server.limits=conduct.limiter(limits={**conduct.LIMITS,'captain':trial.CAPTAINS})
            elif args.public:
                store.open_to_public()
                server.limits=conduct.limiter()
            # Until here a signal ends the process as before; from here it is only recorded and the loop ends cleanly.
            stop_on_signal(server)
            print(f'Grandline private host  {server.origin}/',flush=True)
            serve_until_stopped(server,store)


def set_payments(db: Path, mode: str, provider: str) -> dict[str, str]:
    """The payment setting, kept in the host database like draining. Only the person at the host sets it; no page can."""
    provider='stripe' if mode=='live' else provider
    with closing(host_store.connect(db)) as connection, connection:
        connection.execute('CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        connection.executemany('INSERT OR REPLACE INTO settings VALUES(?,?)',[('payments',mode),('provider',provider)])
    return dict(payments=mode,provider=provider)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['run','supervise','status','backup','restore','drain','resume','payments','reports','problems',*conduct.ACTIONS])
    parser.add_argument('--state',type=Path,required=True,help='Directory private to this host')
    parser.add_argument('--backup-hours',type=int,default=0,choices=range(0,25),metavar='0..24',
                        help='Snapshot at startup and every N hours. Zero disables automatic copies.')
    parser.add_argument('--port',type=int,default=48800)
    parser.add_argument('--roster-dir',type=Path,help='Opt into approved scheduled releases from this private store')
    parser.add_argument('--origin',help='Optional exact origin of an access-controlled HTTPS proxy')
    parser.add_argument('--public',action='store_true',
                        help='Open to strangers: a captain is required, names are checked, requests are limited. Needs --origin')
    parser.add_argument('--trial',action='store_true',
                        help='Open only the early test to strangers: ready decks, the computer, Find match and no sign-up. Needs --origin')
    parser.add_argument('--number',type=int,help='problems: one report, written whole to --file')
    parser.add_argument('--captain',help='ban, hide-name, lift or dismiss: the captain, as reports lists it')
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
            try:
                return serve(args,guard)
            except host_store.OlderGames as error:
                print(error,file=sys.stderr)
                sys.exit(OLDER_GAMES)
    if args.action in ('backup','restore'):
        if not args.file:
            parser.error('Specify --file')
        if args.action=='restore':
            if args.state.exists():
                parser.error('Restore into a new state directory, leaving current files intact')
            result=host_store.copy_database(args.file,db)
        else:
            result=host_store.copy_database(db,args.file)
    elif args.action=='reports' or args.action in conduct.ACTIONS:
        if not db.is_file():
            parser.error('Host state not found. Start the host once first.')
        if args.action!='reports' and not args.captain:
            parser.error('Specify --captain')
        with closing(host_store.connect(db)) as connection, connection:
            conduct.setup(connection)
            result=(dict(reports=conduct.waiting(connection)) if args.action=='reports'
                    else conduct.decide(connection,args.action,args.captain.strip().upper()))
    elif args.action=='problems':
        if not db.is_file():
            parser.error('Host state not found. Start the host once first.')
        with closing(host_store.connect(db)) as connection, connection:
            trial.setup(connection)
            if args.number is None:
                result=dict(problems=trial.waiting(connection))
            elif not args.file or args.file.exists():
                parser.error('Specify --file, a new file for the report')
            else:
                args.file.write_text(json.dumps(trial.one(connection,args.number),ensure_ascii=False,indent=1),encoding='utf-8')
                result=dict(saved=str(args.file))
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
