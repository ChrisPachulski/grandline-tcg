"""The early test: a small part of Grandline that anyone can open without signing up. This file says what is in it, refuses the
rest at the server, and keeps the problem reports players send. Only a host started with --trial uses it."""

############### Imports and constants

import json
import random
import sqlite3
import time
from collections.abc import Iterable
from typing import Any

DECKS = ('ST-01', 'ST-02', 'ST-03', 'ST-04', 'ST-06', 'ST-07')  # one for each color
LEVELS = ('deckhand', 'rookie', 'fast', 'full')
QUEUE = 'extra'          # one queue, so that a small crowd meets
MOST_SOLO = 300          # matches against the computer open at once
IDLE = 3600              # seconds after which one that nobody plays is closed
DONE = 600               # and one that is over
MOST_PROBLEMS = 2000     # reports kept; the operator clears them
CAPTAINS = (60.0, 1/30)  # new captains by one address: a phone network can put thousands of people behind one
OPS = {'/table': ('state', 'new', 'move', 'advance', 'concede', 'discard', 'takeback'),
       '/room': ('available', 'find', 'poll', 'cancel', 'move', 'leave', 'report', 'block'),
       '/profile': ('enable', 'read', 'style', 'blocked', 'unblock', 'recruit'),
       '/replay': ('report',)}
# What each crew can recruit, by its Leader: three cards for each of three jobs. One of each job is offered after the first win over a rival.
RECRUITS = {
    'ST01-001': (('OP01-019', 'OP02-012', 'OP05-013'), ('OP01-025', 'OP04-010', 'OP04-003'), ('OP01-026', 'OP06-019', 'OP01-029')),
    'ST02-001': (('OP01-039', 'OP02-038', 'OP05-024'), ('OP01-054', 'EB01-012', 'OP05-023'), ('OP01-058', 'OP02-046', 'OP01-057')),
    'ST03-001': (('OP01-078', 'OP01-073', 'OP06-054'), ('EB01-023', 'OP01-068', 'OP05-050'), ('OP01-086', 'OP01-089', 'OP06-059')),
    'ST04-001': (('OP01-100', 'ST05-003', 'OP04-067'), ('OP01-114', 'OP01-113', 'ST05-002'), ('OP01-119', 'EB01-039', 'OP05-077')),
    'ST06-001': (('OP02-108', 'OP04-089', 'OP03-088'), ('OP02-096', 'OP02-099', 'EB01-049'), ('OP02-117', 'ST08-015', 'EB01-051')),
    'ST07-001': (('OP03-107', 'OP04-104', 'OP05-113'), ('OP03-108', 'OP03-110', 'OP04-106'), ('OP03-118', 'OP04-117', 'OP03-119'))}
RIVALS = ('pressure', 'control', 'guard')
COPIES = 2               # of the recruit that join, and of the card that leaves
CLOSED = 'This is not part of the early test.'
FULL = 'Every table is taken right now. Try again in a few minutes.'


############### What is in the test

def plain(deck: Any) -> str:
    """A deck as text that is the same for the same deck: a starter's name, or its Leader and sorted cards."""
    if isinstance(deck, dict) and isinstance(deck.get('cards'), list):
        return json.dumps([deck.get('leader'), sorted(map(str, deck['cards']))])
    return str(deck)


def ready(decks: Iterable[dict[str, Any]]) -> frozenset[str]:
    """Every form in which a page may name one of the test's decks."""
    chosen = [deck for deck in decks if deck['id'] in DECKS]
    return frozenset([plain(deck) for deck in chosen]+[deck['id'] for deck in chosen if deck['id'] in ('ST-01', 'ST-02')])


def leader(deck: Any) -> str | None:
    """The Leader of a deck a page names, if it leads one of the test's crews."""
    lead = {'ST-01': 'ST01-001', 'ST-02': 'ST02-001'}.get(deck) if isinstance(deck, str) else deck.get('leader') if isinstance(deck, dict) else None
    return lead if isinstance(lead, str) and lead in RECRUITS else None


def refused(path: str, data: dict[str, Any], decks: frozenset[str]) -> str | None:
    """Why the test does not answer this request, or None."""
    op = data.get('op')
    if op not in OPS.get(path, ()):
        return CLOSED
    if path == '/table' and op == 'new' and (data.get('mode') != 'bot' or data.get('level') not in LEVELS
                                             or not leader(data.get('deck')) or plain(data.get('opponent')) not in decks):
        return CLOSED
    if path == '/room' and op == 'find' and (data.get('mode') != QUEUE or plain(data.get('deck')) not in decks):
        return CLOSED
    if path == '/profile' and op == 'enable' and ('library' in data or data.get('decks') or 'login' in data):
        return CLOSED
    return None


def catalog(page: bytes) -> bytes:
    """The catalog of the test: its decks and the cards in them."""
    whole = json.loads(page)
    decks = [deck for deck in whole['formats']['decks'] if deck['id'] in DECKS]
    numbers = {deck['leader'] for deck in decks} | {row[0] for deck in decks for row in deck['cards']}
    numbers |= {number for jobs in RECRUITS.values() for job in jobs for number in job}
    return json.dumps(dict(whole, trial=True, held={}, cards={n: card for n, card in whole['cards'].items() if n in numbers},
                           starters=[deck for deck in whole['starters'] if deck['id'] in DECKS],
                           formats=dict(whole['formats'], decks=decks))).encode()


############### Recruits: the cards a captain's crews gain against the computer

def crew(record: dict[str, Any], lead: str, base: dict[str, int]) -> dict[str, int]:
    """The captain's own deck for this Leader: the ready-made one with every swap made so far."""
    cards = dict(base)
    for offer in record.get('crews', {}).get(lead, {}).values():
        if 'card' in offer:
            cards[offer['card']] = cards.get(offer['card'], 0)+COPIES
            cards[offer['out']] -= COPIES
    return {number: copies for number, copies in cards.items() if copies}


def won(record: dict[str, Any], lead: str, rival: str | None) -> None:
    """The first win of a crew over a rival brings an offer: one card for each job, none of them offered to this crew before."""
    offers = record.setdefault('crews', {}).setdefault(lead, {}) if lead in RECRUITS and rival in RIVALS else None
    if offers is None or rival in offers:
        return
    seen = {number for offer in offers.values() for number in offer['cards']}
    offers[rival] = dict(cards=[random.SystemRandom().choice([number for number in job if number not in seen]) for job in RECRUITS[lead]])


def recruit(record: dict[str, Any], data: dict[str, Any], bases: dict[str, dict[str, int]]) -> None:
    """Take one offered card into the crew for one that leaves it."""
    lead, rival, card, out = (data.get(key) for key in ('leader', 'rival', 'card', 'out'))
    offer = record.get('crews', {}).get(lead, {}).get(rival) if isinstance(lead, str) and isinstance(rival, str) else None
    if not offer or card not in offer['cards']:
        raise ValueError('That recruit is not on offer.')
    if 'card' in offer:
        raise ValueError('You already chose this recruit.')
    if not isinstance(out, str) or crew(record, str(lead), bases[str(lead)]).get(out, 0) < COPIES:
        raise ValueError('Choose a card that is in the crew.')
    offer.update(card=card, out=out)


############### Problem reports

def setup(db: sqlite3.Connection) -> None:
    """The table of problem reports."""
    db.execute('CREATE TABLE IF NOT EXISTS problems (id INTEGER PRIMARY KEY, captain TEXT, at REAL NOT NULL, body TEXT NOT NULL)')


def keep(db: sqlite3.Connection, captain: str | None, report: dict[str, Any]) -> None:
    """Keep one report. A full table refuses new ones and loses none it has."""
    if db.execute('SELECT count(*) FROM problems').fetchone()[0] >= MOST_PROBLEMS:
        raise ValueError('The report box is full. Please try again tomorrow.')
    db.execute('INSERT INTO problems(captain, at, body) VALUES(?, ?, ?)', (captain, time.time(), json.dumps(report)))


def waiting(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """The reports for the operator, newest first: when, what was written, and whether the match is in it."""
    rows = db.execute('SELECT id, captain, at, body FROM problems ORDER BY id DESC').fetchall()
    read = [(number, captain, at, json.loads(body)) for number, captain, at, body in rows]
    return [dict(id=number, captain=captain, at=time.strftime('%Y-%m-%d %H:%M %Z', time.localtime(at)), text=body['text'],
                 match=bool(body.get('match') or body.get('game'))) for number, captain, at, body in read]


def one(db: sqlite3.Connection, number: int) -> dict[str, Any]:
    """One whole report, in the form Match history opens."""
    row = db.execute('SELECT body FROM problems WHERE id=?', (number,)).fetchone()
    if not row:
        raise ValueError('No report has that number.')
    return json.loads(row[0])
