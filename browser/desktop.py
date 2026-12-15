"""Native window's private table. Its lifetime follows the Tauri parent's stdin."""
import os
import sys
import tempfile
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer

import gui
import play

gui.ART = Path(os.environ['GRANDLINE_CARDS'])
with ThreadingHTTPServer(('127.0.0.1', 48787), gui.Handler) as server:
    server.authority = f'127.0.0.1:{server.server_port}'
    with tempfile.TemporaryFile() as log, play.open_server(log) as process:
        server.table = gui.Table(process)
        def parent_closed():
            sys.stdin.buffer.read()
            server.shutdown()
        threading.Thread(target=parent_closed, daemon=True).start()
        print(server.server_port, flush=True)
        server.serve_forever(poll_interval=0.1)
