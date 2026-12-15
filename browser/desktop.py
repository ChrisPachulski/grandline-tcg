"""Grandline.app starts one private server. Only a host action opens a LAN listener."""
import errno
import ipaddress
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import gui
import play
import roster
import time


def local_address():
    for interface in ('en0', 'en1', 'en2', 'en3'):
        read = subprocess.run(['/usr/sbin/ipconfig', 'getifaddr', interface], capture_output=True, text=True)
        if not read.stdout.strip():
            continue
        ip = ipaddress.IPv4Address(read.stdout.strip())
        if any(ip in ipaddress.ip_network(address) for address in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
            return str(ip)
    raise ValueError('Connect to a private network first.')


class GuestHandler(gui.Handler):
    def do_POST(self):
        # A guest can join a room but never use the desktop session's solo game.
        if self.path=='/table':
            if (self.headers.get('Host') != self.server.authority or
                    self.headers.get('Origin') != 'http://'+self.server.authority):
                return self.send_error(403)
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0 < size <= 4096:
                    raise ValueError
                data=json.loads(self.rfile.read(size))
                if not isinstance(data, dict) or data.get('op')!='check':
                    raise ValueError
                result=self.server.table.update(data)
                return self.send(json.dumps(result).encode())
            except (ValueError, RuntimeError):
                return self.send(b'{"error":"Use Multiplayer to join the Mac host."}',status=400)
        super().do_POST()


def server_for(address, port, handler):
    try:
        server = ThreadingHTTPServer((address, port), handler)
    except OSError as err:
        if err.errno != errno.EADDRINUSE:
            raise
        server = ThreadingHTTPServer((address, 0), handler)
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
        except Exception as error:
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
    def do_GET(self):
        if self.path=='/':
            print('Grandline.app: loading packaged interface',file=sys.stderr,flush=True)
        if self.path=='/desktop/scan':
            return self.send(json.dumps(dict(running=self.server.check_lock.locked(),auto=automatic())).encode())
        if self.path=='/catalog':
            return self.send(self.server.local_catalog)
        super().do_GET()

    def do_POST(self):
        if self.path not in ('/desktop/share','/desktop/ready','/desktop/scan','/desktop/automatic/on','/desktop/automatic/off'):
            return super().do_POST()
        if (self.headers.get('Host')!=self.server.authority or
                self.headers.get('Origin')!='http://'+self.server.authority or
                self.headers.get('Content-Type')!='application/json'):
            return self.send_error(403)
        if self.path=='/desktop/scan':
            return self.send(json.dumps(dict(started=start_scan(self.server))).encode())
        if self.path.startswith('/desktop/automatic/'):
            try:
                gui.operations.publish(self.path.endswith('/on'),PREFERENCE)
                return self.send(b'{}')
            except OSError:
                return self.send(b'{"error":"Could not save preference."}',status=500)
        if self.path=='/desktop/ready':
            print('Grandline.app 0.3.0: main menu rendered', file=sys.stderr, flush=True)
            return self.send(b'{}')
        with self.server.share_lock:
            try:
                if not self.server.guest:
                    guest=server_for(local_address(), self.server.server_port, GuestHandler)
                    guest.table=self.server.table
                    threading.Thread(target=guest.serve_forever, daemon=True).start()
                    self.server.guest=guest
                self.send(json.dumps({'url':'http://'+self.server.guest.authority+'/#lobby'}).encode())
            except (OSError, ValueError) as error:
                self.send(json.dumps({'error':str(error)}).encode(),status=400)


def serve_window():
    gui.ART = Path(os.environ['GRANDLINE_CARDS'])
    with server_for('127.0.0.1', 48787, DesktopHandler) as server:
        server.share_lock=threading.Lock()
        server.check_lock=threading.Lock()
        server.guest=None
        with tempfile.TemporaryFile() as log, gui.ExitStack() as workers:
            def launch():
                return workers.enter_context(play.open_server(log))
            checkpoint=Path.home()/'Library/Application Support/dev.grandline.client/solo.json'
            # An extra window on a fallback port must never replace the primary save.
            server.table = gui.Table(launch(),checkpoint if server.server_port==48787 else None,restart=launch)
            server.local_catalog=json.dumps({**json.loads(server.table.catalog),'desktop':True}).encode()

            def parent_closed():
                sys.stdin.buffer.read()
                server.shutdown()

            if server.server_port==48787:
                threading.Thread(target=scheduled_checks,args=(server,),daemon=True).start()
            threading.Thread(target=parent_closed, daemon=True).start()
            print(server.server_port, flush=True)
            try:
                server.serve_forever(poll_interval=0.1)
            finally:
                if server.guest:
                    server.guest.shutdown()
                    server.guest.server_close()


if __name__=='__main__':
    serve_window()
