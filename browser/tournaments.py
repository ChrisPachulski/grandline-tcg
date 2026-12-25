"""Rebuilds browser/web/tournaments.json, the tournament decks of Set sail and My decks, from browser/test_pages/tournament-*.html.
Run it by hand: python3 browser/tournaments.py. It reads the kept pages only, never the network. Each Leader gets the best
placed list, then the newest, that passes the engine's deck check for Standard; an event under Japanese card dates counts
only for a Leader no other event has. Lists refused on the way are named under "left"."""

###############
# Imports and constants
###############

import json
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

if __package__:
    from . import formats, gui
else:
    import formats
    import gui

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / 'test_pages'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'web' / 'tournaments.json'
FACTS = ('name', 'event', 'date', 'region', 'source')


###############
# Kept pages
###############


def read(page: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """A kept page's facts about its event, and each deck on it: placing, Leader and [card number, copies] rows."""
    reader = HTMLParser()
    facts: dict[str, str] = {}
    decks: list[dict[str, Any]] = []

    def start(tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """An event, a deck in it, or a card in that."""
        found = {k.removeprefix('data-'): v or '' for k, v in attrs}
        if tag == 'main':
            facts.update({k: found[k] for k in FACTS})
        elif tag == 'section':
            decks.append(dict(place=int(found['place']), leader=found['leader'], cards=[]))
        elif tag == 'li':
            decks[-1]['cards'].append([found['card'], int(found['copies'])])

    reader.handle_starttag = start
    reader.feed(page)
    return facts, decks


def placed(pages: Path) -> list[dict[str, Any]]:
    """Every deck of every kept page: events outside Japan first, then by placing, the newest first among equals."""
    rows = [dict(deck, **facts) for path in sorted(pages.glob('tournament-*.html'))
            for facts, decks in [read(path.read_text(encoding='utf-8'))] for deck in decks]
    return sorted(sorted(rows, key=lambda d: d['date'], reverse=True), key=lambda d: (d['region'] == 'Japan', d['place']))


###############
# The shelf
###############


def refusal(table: Any, deck: dict[str, Any]) -> str:
    """Why the client cannot offer a list; empty when it can."""
    unknown = [n for n in (deck['leader'], *(n for n, _ in deck['cards'])) if n not in table.library]
    if unknown:
        return 'Not in the card data: ' + ', '.join(unknown)
    result = formats.verdict(table, dict(leader=deck['leader'], cards=deck['cards']), 'standard')
    return ' '.join(' '.join((p['message'], *p['cards'])) for p in result['problems'])


def shelf(table: Any, rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """One list for each Leader, newest event first, and the lists refused on the way with the reason."""
    chosen: dict[str, dict[str, Any]] = {}
    left: list[dict[str, Any]] = []
    for deck in rows:
        if deck['leader'] in chosen:
            continue
        reason = refusal(table, deck)
        if reason:
            left.append(dict({k: deck[k] for k in ('leader', 'place', 'name', 'date', 'source')}, reason=reason))
        else:
            chosen[deck['leader']] = dict(id='event_' + deck['leader'], **deck)
    return dict(decks=sorted(chosen.values(), key=lambda d: d['date'], reverse=True), left=left)


###############
# Build the file
###############

with tempfile.TemporaryFile() as LOG, gui.play.open_server(LOG) as SERVER:
    SHELF = shelf(gui.Table(SERVER), placed(PAGES))
LINES = [',\n'.join('  ' + json.dumps(row, ensure_ascii=False) for row in SHELF[part]) for part in ('decks', 'left')]
OUT.write_text(f'{{"decks": [\n{LINES[0]}\n], "left": [\n{LINES[1]}\n]}}\n', encoding='utf-8')
