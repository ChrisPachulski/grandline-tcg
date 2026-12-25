"""The tournament decks: every list loads, is legal, names an existing Leader, has its source, and comes from a kept page."""

###############
# Imports and constants
###############

import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import Any

if __package__:
    from . import formats, gui
else:
    import formats
    import gui

ROOT = Path(__file__).resolve().parent
SHELF = ROOT / 'web' / 'tournaments.json'
SOURCE = re.compile(r'https://d\.bandai-tcg-plus\.com/(open|opja)/tournament/single/[0-9A-Z]{26}')
NUMBER = r'[A-Z0-9]+(?:-\d+)?'
# All a kept page may hold. Anything else on Bandai's page, a player's name above all, is left out before it is kept.
KEPT = re.compile('|'.join((
    r'<!doctype html>', r'<meta charset="utf-8">', r'<title>[^<>]+</title>', r"<!-- Placings and deck lists as Bandai's page gives them\.[^<>]+-->",
    r'<main data-name="[^"<>]+" data-event="[^"<>]+" data-date="[\d-]+" data-region="[^"<>]+" data-source="[^"<>]+">', r'</main>',
    rf'<section data-place="\d+" data-leader="{NUMBER}"><ul>', rf'<li data-card="{NUMBER}" data-copies="\d+">\d+ {NUMBER}</li>', r'</ul></section>')))


###############
# Cases
###############


class Tournaments(unittest.TestCase):
    """One table over the whole file: its server takes a second to start."""

    @classmethod
    def setUpClass(cls: type['Tournaments']) -> None:
        """A table on the shipped card data."""
        log = cls.enterClassContext(tempfile.TemporaryFile())
        cls.table = gui.Table(cls.enterClassContext(gui.play.open_server(log)))
        cls.file: dict[str, Any] = json.loads(SHELF.read_text())
        cls.decks: list[dict[str, Any]] = cls.file['decks']

    def test_every_list_is_legal(self: 'Tournaments') -> None:
        """Fifty cards the client has, under a Leader it has, legal in Standard and in Extra."""
        self.assertGreaterEqual(len(self.decks), 12)
        for deck in self.decks:
            with self.subTest(deck=deck['id']):
                self.assertEqual(self.table.library[deck['leader']]['category'], 'leader')
                self.assertEqual(sum(k for _, k in deck['cards']), 50)
                for mode in ('standard', 'extra', 'bot'):
                    self.assertEqual(formats.verdict(self.table, self.table.deck_spec(deck), mode)['problems'], [])

    def test_every_list_names_its_event(self: 'Tournaments') -> None:
        """The event, its day, the placing and Bandai's page; one list for a Leader, the newest event first."""
        for deck in self.decks:
            with self.subTest(deck=deck['id']):
                self.assertTrue(deck['name'] and deck['event'] and deck['region'])
                self.assertLessEqual(date.fromisoformat(deck['date']), date.today())
                self.assertIn(deck['place'], range(1, 17))
                self.assertRegex(deck['source'], SOURCE)
                self.assertEqual(deck['id'], 'event_' + deck['leader'])
        self.assertEqual(len({d['leader'] for d in self.decks}), len(self.decks))
        days = [d['date'] for d in self.decks]
        self.assertEqual(days, sorted(days, reverse=True))
        self.assertTrue(all(d['reason'] for d in self.file['left']))

    def test_the_catalog_offers_them(self: 'Tournaments') -> None:
        """Set sail and My decks get them with the other lists, and the Store does not sell them."""
        catalog = json.loads(self.table.catalog)
        shown = [d for d in catalog['formats']['decks'] if d['id'].startswith('event_')]
        self.assertEqual([d['id'] for d in shown], [d['id'] for d in self.decks])
        self.assertTrue(all(d['standard'] and not d['problems'] for d in shown))
        self.assertFalse([d for d in catalog['shop']['starters'] if d.startswith('event_')])

    def test_the_command_rebuilds_the_file(self: 'Tournaments') -> None:
        """tournaments.py makes the shipped file from the kept pages, and prints nothing."""
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'tournaments.json'
            run = subprocess.run([sys.executable, '-B', str(ROOT / 'tournaments.py'), str(out)], capture_output=True, text=True, timeout=100)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, '', ''))
            self.assertEqual(out.read_text(), SHELF.read_text())

    def test_kept_pages_name_nobody(self: 'Tournaments') -> None:
        """A kept page holds the event, placings, card numbers and copies, and not one word more."""
        pages = sorted((ROOT / 'test_pages').glob('tournament-*.html'))
        self.assertGreaterEqual(len(pages), 1)
        for page in pages:
            for line in page.read_text().splitlines():
                self.assertTrue(KEPT.fullmatch(line), f'{page.name}: {line}')
