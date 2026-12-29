"""Launch the same child as the desktop window, without writing to its resources."""
import json
import os
import socket
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request


class DesktopTests(unittest.TestCase):
    def test_busy_port_retries_then_isolates_second_window(self):
        if __package__:
            from . import desktop
        else:
            import desktop
        address = '127.0.0.1'
        def listen(port, retries=0):
            return desktop.server_for(address, port, desktop.DesktopHandler, retries=retries)
        with listen(0) as prior:
            port = prior.server_port
            with patch.object(desktop.time, 'sleep', side_effect=lambda _: prior.server_close()) as pause:
                with listen(port, retries=2) as restarted:
                    self.assertEqual(restarted.server_port, port)
                    pause.assert_called_once()
                    with patch.object(desktop.time, 'sleep') as busy:
                        with listen(port, retries=2) as extra:
                            self.assertNotEqual(extra.server_port, port)
                            self.assertEqual(busy.call_count, 2)

    def test_packaged_startup_and_shutdown(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as scratch:
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                free = probe.getsockname()[1]
            env = dict(os.environ, HOME=scratch, GRANDLINE_CARDS=str(root / 'assets/cards'), PYTHONPYCACHEPREFIX=scratch,
                       GRANDLINE_PORT=str(free))
            with subprocess.Popen([sys.executable, '-B', '-u', str(root / 'browser/desktop.py')],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env) as app:
                try:
                    port = int(app.stdout.readline())
                    url = f'http://127.0.0.1:{port}'
                    with urllib.request.urlopen(url, timeout=8) as response:
                        self.assertIn(b'src="/menus.js"',response.read())
                    with urllib.request.urlopen(url+'/catalog', timeout=8) as response:
                        catalog=json.load(response)
                    self.assertTrue(catalog['desktop'])
                    self.assertEqual(port, free)
                    self.assertFalse(catalog['temporaryProfile'])
                    self.assertTrue(catalog['privateHost'])
                    self.assertFalse(catalog['trial']['early'])  # the crossing, without the limits of the website's test
                    self.assertGreater(len(catalog['cards']),2900)
                    def schedule(toggle=None):
                        path='/desktop/scan' if toggle is None else '/desktop/automatic/'+toggle
                        request=urllib.request.Request(url+path,data=None if toggle is None else b'{}',
                                   headers={'Content-Type':'application/json','Origin':url})
                        with urllib.request.urlopen(request, timeout=8) as response:
                            return json.load(response)
                    self.assertEqual(schedule(),dict(running=False,auto=False))
                    schedule('on')
                    self.assertTrue(schedule()['auto'])
                    schedule('off')
                    self.assertFalse(schedule()['auto'])
                    req=urllib.request.Request(url+'/table', data=b'{"op":"state"}',
                                               headers={'Content-Type':'application/json','Origin':url})
                    with urllib.request.urlopen(req, timeout=8) as response:
                        self.assertEqual(json.load(response)['ask']['kind'],'mulligan')
                finally:
                    app.stdin.close()
                    self.assertEqual(app.wait(timeout=8),0)
            self.assertFalse(list(Path(scratch).rglob('*.pyc')))
