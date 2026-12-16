"""New-set integration, with the live rules subprocess and no account or network."""
import tempfile
import unittest
from xml.etree import ElementTree
from pathlib import Path
from typing import Any, cast

if __package__:
    from . import gui, formats
else:
    import gui, formats


class NewSets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        log=cls.enterClassContext(tempfile.TemporaryFile())
        cls.table=gui.Table(cls.enterClassContext(gui.play.open_server(log)))

    def test_missing_scans_have_distinct_art(self):
        with tempfile.TemporaryDirectory() as root:
            gallery=set()
            for n,card in self.table.library.items():
                if n.startswith(('ST37-','ST38-')) or n=='P-162':
                    svg,mime=gui.card_image(Path(root),'art',n,card)
                    self.assertEqual(mime,'image/svg+xml')
                    self.assertIn(n,''.join(ElementTree.fromstring(svg).itertext()))
                    gallery.add(svg.split(b'<text')[0])
            self.assertEqual(len(gallery),35)

    def test_alabasta_restriction_and_two_real_games(self):
        table=self.table
        lists=[d for d in formats.RULES['decks'] if d['id'] in ('deck_GL37','deck_GL38')]
        self.assertEqual(len(lists),2)
        specs=[cast(dict[str, Any], table.deck_spec(d)) for d in lists]  # a deck record, not a starter id
        for d in specs:
            self.assertTrue(formats.verdict(table,d,'standard')['legal'])
        illegal=dict(specs[0],cards=[['ST01-002',4],*specs[0]['cards'][1:]])
        self.assertFalse(formats.verdict(table,illegal,'extra')['legal'])
        for i in (0,1):
            table.start(dict(deck=specs[i],opponent=specs[1-i],mode='standard',seed=17+i))
            state=table.update(dict(op='state'))
            for step in range(1200):  # noqa: B007 - the count is printed after the loop
                if state['view']['result']:
                    break
                if state['ask']['kind']=='waiting':
                    state=table.update(dict(op='advance',token=state['token'],decision=state['ask']['decision']))
                    continue
                options=state['ask']['choices']
                move=next((x for x in options if x['do'] in ('attack','play')),options[0])
                state=table.update(dict(op='move',token=state['token'],decision=state['ask']['decision'],choice=move['n']))
            self.assertTrue(state['view']['result'])
            print(specs[i]['leader'],step,state['view']['result'])
