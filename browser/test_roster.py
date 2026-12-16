"""Regression tests with local source fragments and a disposable maintenance directory."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import roster, operations, roster_source
else:
    import roster, operations, roster_source


class Updates(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(operations,'report_path',return_value=self.root/'series.json'))
        self.cards,self.digest=operations.roster(operations.ROSTER)
        self.rules=json.loads((operations.ROOT/'web/formats.json').read_text())
        self.bans=dict(effective=self.rules['asOf'],restricted=[],banned=[[n,''] for n in self.rules['banned']],
                       banned_pairs=self.rules['pairs'])

    def test_product_buttons_are_not_part_of_set_name(self):
        block='<div class="getInfo"><h3>Set</h3>Blue <div class="getInfoBtnCol"><a>CARDS</a></div></div>'
        self.assertEqual(roster_source.field(block,'getInfo'),'Blue')

    def test_preserves_local_art_and_finds_errata_and_pairs(self):
        n=next(iter(self.cards))
        original=self.cards[n]
        incoming=dict(original,effect='changed',printings=[dict(id=p['id']) for p in original['printings']])
        del incoming['image_url']
        fresh=roster.merge(self.cards,[incoming])[0]
        self.assertEqual(original['printings'],fresh['printings'])
        self.assertEqual(original['image_url'],fresh['image_url'])
        delta=roster.differences({n:original},{n:fresh},self.rules,dict(self.bans,banned_pairs=[]))
        self.assertTrue(delta['restrictions_changed'])
        self.assertEqual(delta['errata'],{n:['effect']})

    def test_scan_failure_retry_and_stale_report(self):
        with patch.object(roster_source,'collect',side_effect=ValueError('incomplete')):
            with self.assertRaises(ValueError):
                roster.refresh(self.root/'failed',publish=True)
        self.assertEqual(operations.source_report(self.digest)['status'],'failed')
        with patch.object(roster_source,'collect',return_value=(list(self.cards.values()),[],self.bans)):
            roster.refresh(self.root/'good',publish=True)
        self.assertEqual(operations.source_report(self.digest)['status'],'checked')
        self.assertEqual(operations.source_report('other')['status'],'stale')
        with patch.object(operations,'formats_digest',return_value='different'):
            self.assertEqual(operations.source_report(self.digest)['status'],'stale')
        with self.assertRaises(ValueError):
            roster.refresh(self.root/'replay',self.root/'good',publish=True)
        self.assertEqual(operations.roster(operations.ROSTER)[1],self.digest)

    def test_removal_cannot_be_promoted(self):
        with patch.object(roster_source,'collect',return_value=(list(self.cards.values())[1:],[],self.bans)):
            with self.assertRaisesRegex(ValueError,'Review changes'):
                roster.refresh(self.root/'missing',validate=True)
        self.assertFalse((self.root/'missing/preview').exists())
        self.assertEqual(operations.roster(operations.ROSTER)[1],self.digest)

    def test_data_only_and_rollback(self):
        store=operations.roster_store
        source=self.root/'preview'
        area=self.root/'profiles'
        store.copy_data(store.ROOT,source)
        (source/'engine/serve.py').write_text('invalid executable')
        version=store.identity(source)
        record=self.root/'result.json'
        sample=dict(number='ZZ99-001',held=True)
        receipt=dict(ok=True,version='bad',collection={sample['number']:sample},held=[sample['number']])
        roster.save(record,receipt)
        with self.assertRaises(ValueError):
            store.select(area,source,version,record)
        roster.save(record,dict(receipt,version=version))
        store.select(area,source,version,record)
        with patch.object(store,'VERSION',version), patch.object(store,'STORE',area):
            self.assertEqual(operations.collection_only(),receipt['collection'])
        dest,tmp,active=store.resolve(area)
        self.assertEqual(active,version)
        assert tmp is not None, 'a selected roster runs from a temporary copy'
        with tmp:
            self.assertEqual(store.digest(dest/'engine/serve.py'),store.digest(store.ROOT/'engine/serve.py'))
            self.assertEqual(store.select(area),'bundled')
            self.assertEqual(store.resolve(area)[2],'bundled')
            self.assertTrue((dest/store.CORPUS).is_file())
        store.select(area)
        (area/version/store.CORPUS).write_text('[]')
        self.assertIn('unavailable',store.resolve(area)[2])
        self.assertEqual(store.select(area),'bundled')
        with self.assertRaises(ValueError):
            store.select(area)
        self.assertEqual(store.selection(area)['current'],'bundled')

    def test_verified_report_requires_same_live_candidate(self):
        scan=dict(ok=True,formats_sha256='format',candidate='first',corpus_sha256=self.digest,new_cards=['A','B'],restrictions_changed=False)
        result=dict(scan,held=['A'],ready=['B'],version='a'*64)
        operations.publish(result,self.root/'review.json')
        self.assertEqual(operations.reviewed_additions(scan,self.root/'full.json')['held'],['A'])
        for change in [dict(formats_sha256='changed'),dict(candidate='next'),dict(corpus_sha256='old'),dict(restrictions_changed=True),
                       dict(new_cards=['A','C'])]:
            self.assertFalse(operations.reviewed_additions(dict(scan,**change),self.root/'full.json'))

    def test_new_engine_can_recover_without_a_compatible_previous_version(self):
        store=operations.roster_store
        source=self.root/'trial'
        area=self.root/'versions'
        store.copy_data(store.ROOT,source)
        version=store.identity(source)
        store.save_selection(area,'a'*64,'b'*64)
        self.assertIn('unavailable',store.resolve(area)[2])
        store.select(area,source,version)
        self.assertEqual(store.selection(area),dict(current=version,previous='bundled'))
        self.assertEqual(store.use_bundled(area),'bundled')
        self.assertEqual(store.select(area),version)
        (area/'selection.json').write_text('bad json')
        self.assertEqual(store.use_bundled(area),'bundled')

    def test_index_scope_and_future_product_numbers(self):
        page='''<select name="other"><option value="1234">Ignored</option></select>
            <select id="s" name="series"><option value>No filter</option>
            <option selected value="5700001">Future [PRB-03]</option></select>'''
        self.assertEqual(operations.series_index(page),{'PRB-03':'5700001'})
        with self.assertRaises(ValueError):
            operations.series_index(page.replace('5700001','bad'))

    def test_season_boundary_and_unpublished_future(self):
        select=operations.roster_store.current_season
        self.assertEqual(select(self.rules,'2027-03-31')['first_block'],2)
        self.assertEqual(select(self.rules,'2027-04-01')['first_block'],3)
        self.assertFalse(select(self.rules,'2028-04-01')['published'])

    def test_blocked_preview_preserves_successful_comparison(self):
        bans=dict(self.bans,banned=[])
        with patch.object(roster_source,'collect',return_value=(list(self.cards.values()),[],bans)):
            with self.assertRaisesRegex(ValueError,'Review changes'):
                roster.refresh(self.root/'blocked',validate=True,publish=True)
        source=operations.source_report(self.digest)
        self.assertEqual(source['status'],'review')
        self.assertTrue(source['restrictions_changed'])
        self.assertIn('Preview blocked',source['reason'])

    def test_banned_section_cannot_silently_disappear(self):
        page="""<main class="mainCol"><h3>Banned/Restricted Cards effective from November 27, 2026</h3>
        <h4>Announced on November 17, 2026</h4><h3>Cards with Active Restrictions</h3>
        <h4>Banned Cards</h4>Loading
        <h4>Restricted Cards</h4>There are currently no cards in this category
        <h4>Banned Pair Cards</h4>There are currently no cards in this category</main>"""
        with self.assertRaisesRegex(ValueError,'banned section'):
            roster_source.parse_bans(page)
