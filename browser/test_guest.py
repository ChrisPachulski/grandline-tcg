"""Private reverse-proxy handler contract, exercised entirely over loopback."""
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

if __package__:
    from . import gui
else:
    import gui


class GuestTests(unittest.TestCase):
    def test_guest_surface_and_deck_validation(self):
        log=self.enterContext(tempfile.TemporaryFile())
        worker=self.enterContext(gui.play.open_server(log))
        server=self.enterContext(ThreadingHTTPServer(('127.0.0.1',0),gui.GuestHandler))
        server.table=gui.Table(worker)
        server.authority='grandline.example.invalid'
        server.origin='https://'+server.authority
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(thread.join,4)
        self.addCleanup(server.shutdown)

        def call(path,body=None,origin=server.origin,host=server.authority):
            conn=http.client.HTTPConnection(*server.server_address,timeout=6)
            try:
                conn.request('POST' if body else 'GET',path,json.dumps(body) if body else None,
                             {'Host':host,'Origin':origin,'Content-Type':'application/json'})
                res=conn.getresponse()
                data=res.read()
                return res.status, json.loads(data) if res.status==200 else None
            finally:
                conn.close()

        self.assertEqual(call('/ready'),(200,{'ready':True}))
        self.assertTrue(call('/catalog')[1]['guest'])
        self.assertEqual(call('/catalog',host='wrong.invalid')[0],403)
        self.assertEqual(call('/table',dict(op='state'))[0],403)
        self.assertEqual(call('/table',dict(op='check',deck='ST-01'),origin='https://wrong.invalid')[0],403)
        self.assertTrue(call('/table',dict(op='check',deck='ST-01'))[1]['legal'])
        self.assertEqual(call('/desktop/share',dict(op='share'))[0],403)
        self.assertFalse(server.table.game)
        host=call('/room',dict(op='find',mode='extra',deck='ST-01'))[1]
        guest=call('/room',dict(op='find',mode='extra',deck='ST-02'))[1]
        self.assertEqual(host['code'],guest['code'])
        self.assertTrue(guest['started'])
        self.assertIsNone(guest['state']['view']['opponent']['hand'])
