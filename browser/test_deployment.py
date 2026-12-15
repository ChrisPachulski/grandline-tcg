"""No network, no live selection. Exercise the actual seven-file promotion and rollback."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import roster_store as store
else:
    import roster_store as store


class Deployment(unittest.TestCase):
    def setUp(self):
        self.directory=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store=self.directory/'store'
        self.preview=self.directory/'reviewed'
        base=self.directory/'base'
        store.copy_data(store.ROOT,self.preview)
        store.copy_data(store.ROOT,base)
        self.enterContext(patch.object(store,'ROOT',base))
        cards=json.loads((base/store.CORPUS).read_text())
        ready=[c['number'] for c in cards if c['number'].startswith(('ST37-','ST38-'))]
        store.write_json(base/store.CORPUS,[c for c in cards if c['number'] not in ready])
        rules=json.loads((base/store.RULES).read_text())
        for season in rules['seasons']:
            season['legal']-=len(ready)
        store.write_json(base/store.RULES,rules)
        self.review=self.directory/'receipt.json'
        self.version=store.identity(self.preview)
        store.write_json(self.review,dict(ok=True,ready=ready,held=[],collection={},version=self.version,
            restrictions_changed=False,removed_cards=[],removed_printings=[],removed_series=[],card_changes=[],
            corpus_sha256=store.digest(base/store.CORPUS),formats_sha256=store.digest(base/store.RULES)))

    def stage(self):
        return store.stage(self.store,self.preview,self.version,self.review,'2027-01-01')

    def test_activation_after_release_and_rollback(self):
        self.stage()
        self.assertIsNone(store.deploy_due(self.store,date(2026,12,31)))
        self.assertEqual(store.selection(self.store)['current'],'bundled')
        self.assertEqual(store.deploy_due(self.store,date(2027,1,1)),self.version)
        self.assertIsNone(store.deploy_due(self.store,date(2027,1,1)))
        self.assertEqual(store.select(self.store),'bundled')
        self.assertIsNone(store.deploy_due(self.store,date(2027,1,2)))
        self.assertEqual(store.selection(self.store)['current'],'bundled')

    def test_tamper_and_review_fail_closed(self):
        self.stage()
        with self.assertRaisesRegex(ValueError,'already scheduled'):
            self.stage()
        root=self.store/'queue'/self.version
        (root/store.CORPUS).write_text('[]')
        with self.assertRaises(ValueError):
            store.deploy_due(self.store,date(2027,1,2))
        self.assertEqual(store.selection(self.store)['current'],'bundled')
        self.assertTrue((self.store/'queue/pending.json').exists())

    def test_new_restrictions_require_review(self):
        report=json.loads(self.review.read_text())
        report['restrictions_changed']=True
        store.write_json(self.review,report)
        with self.assertRaisesRegex(ValueError,'authorize'):
            self.stage()
        self.assertIsNone(store.scheduled(self.store))
