"""The early test: Grandline as anyone can open it without signing up. This file says what is in it, refuses the rest at the
server, holds the rules of the crossing (rivals, recruits, crates and the cup), and keeps the problem reports players send.
Only a host started with --trial uses it."""

############### Imports and constants

import json
import random
import re
import sqlite3
import time
from collections.abc import Iterable
from typing import Any

DECKS = ('ST-01', 'ST-02', 'ST-03', 'ST-04', 'ST-06', 'ST-07')  # one for each color
LEVELS = ('deckhand', 'sailor', 'mate', 'fast', 'full')
QUEUE = 'extra'          # one queue, so that a small crowd meets
MOST_SOLO = 300          # matches against the computer open at once
IDLE = 3600              # seconds after which one that nobody plays is closed
DONE = 600               # and one that is over
MOST_PROBLEMS = 2000     # reports kept; the operator clears them
CAPTAINS = (60.0, 1/30)  # new captains by one address: a phone network can put thousands of people behind one
MODES = ('bot', 'guided', 'draft', 'pool')
OPS = {'/table': ('state', 'new', 'move', 'advance', 'concede', 'discard', 'takeback', 'check', 'draft', 'pool'),
       '/room': ('available', 'find', 'poll', 'cancel', 'move', 'leave', 'report', 'block'),
       '/profile': ('enable', 'read', 'style', 'blocked', 'unblock', 'recruit', 'look', 'cup', 'deck', 'remove-deck', 'buy', 'claim', 'swap', 'orders',
                    'poster', 'course', 'sign-in', 'set-login', 'sign-out', 'recovery-key', 'recover'),
       '/replay': ('report', 'list', 'record', 'watch', 'hint', 'coach', 'explore', 'practice', 'example'), '/list': (None,)}
# What each crew can recruit, by its Leader: three cards for each of three jobs. One of each job is offered after the first win over a rival.
RECRUITS = {
    'ST01-001': (('OP01-019', 'OP02-012', 'OP05-013'), ('OP01-025', 'OP04-010', 'OP04-003'), ('OP01-026', 'OP06-019', 'OP01-029')),
    'ST02-001': (('OP01-039', 'OP02-038', 'OP05-024'), ('OP01-054', 'EB01-012', 'OP05-023'), ('OP01-058', 'OP02-046', 'OP01-057')),
    'ST03-001': (('OP01-078', 'OP01-073', 'OP06-054'), ('EB01-023', 'OP01-068', 'OP05-050'), ('OP01-086', 'OP01-089', 'OP06-059')),
    'ST04-001': (('OP01-100', 'ST05-003', 'OP04-067'), ('OP01-114', 'OP01-113', 'ST05-002'), ('OP01-119', 'EB01-039', 'OP05-077')),
    'ST06-001': (('OP02-108', 'OP04-089', 'OP03-088'), ('OP02-096', 'OP02-099', 'EB01-049'), ('OP02-117', 'ST08-015', 'EB01-051')),
    'ST07-001': (('OP03-107', 'OP04-104', 'OP05-113'), ('OP03-108', 'OP03-110', 'OP04-106'), ('OP03-118', 'OP04-117', 'OP03-119'))}
RIVALS = ('pressure', 'control', 'guard')
COPIES = 2               # of a recruit that join the captain's cards
LOOKS = (50, 100, 200)   # Berries for the first, second and every later fresh look at one offer
CRATE: dict[str, Any] = dict(price=200, slots=(('C', 3), ('UC', 2)), last={'R': .7, 'SR': .25, 'SEC': .05})
CUP: dict[str, Any] = dict(price=150, prizes=(0, 100, 250, 500))   # Berries for no win, one, two and three; three also bring a poster
# The rarities a recruit can have at each level, and the poster for beating all three rivals there.
RARITY = {'deckhand': ('C', 'UC'), 'sailor': ('UC', 'R'), 'mate': ('R',), 'fast': ('R', 'SR'), 'full': ('SR', 'SEC')}
CLEARED = {'deckhand': 'UC', 'sailor': 'R', 'mate': 'R', 'fast': 'SR', 'full': 'SEC'}
KEYWORDS = frozenset(('On Play', 'Blocker', 'Rush', 'Counter', 'Main', 'Trigger', 'When Attacking', 'Activate: Main', 'Once Per Turn', 'Your Turn',
                      "Opponent's Turn", 'On K.O.', 'Double Attack', 'Banish', 'On Block', "On Your Opponent's Attack", 'End of Your Turn', 'Unblockable'))
CLOSED = 'This is not part of the early test.'
FULL = 'Every table is taken right now. Try again in a few minutes.'


############### What is in the test

def refused(path: str, data: dict[str, Any]) -> str | None:
    """Why the test does not answer this request, or None. The table itself checks decks, cards and prices."""
    op = data.get('op')
    if isinstance(op, (list, dict)) or op not in OPS.get(path, ()):
        return CLOSED
    if path == '/table' and op == 'new' and (data.get('mode') not in MODES or data.get('mode') == 'bot' and data.get('level') not in LEVELS):
        return CLOSED
    if path == '/room' and op == 'find' and data.get('mode') != QUEUE:
        return CLOSED
    if path == '/profile' and op == 'enable' and ('library' in data or data.get('decks') or 'login' in data):
        return CLOSED
    return None


def catalog(page: bytes) -> bytes:
    """The catalog of the test: everything, with the six decks a newcomer chooses from named first."""
    return json.dumps(dict(json.loads(page), trial=dict(decks=DECKS, looks=LOOKS, cup=CUP, copies=COPIES, crate=CRATE['price']))).encode()


############### The crossing: rivals met with cards the captain owns

def short(owned: dict[str, int], spec: Any) -> bool:
    """Whether this deck needs a card the captain does not own. Such a deck plays, but no rival counts for it."""
    if not isinstance(spec, dict):
        return False  # a starter named by its id: every captain has those cards
    need: dict[str, int] = {spec['leader']: 1} if spec.get('leader') else {}
    for number, copies in spec['cards']:
        need[number] = need.get(number, 0)+copies
    return any(owned.get(number, 0) < copies for number, copies in need.items())


def job(card: dict[str, Any]) -> int:
    """What a card is for: 0 blocks, 1 attacks, 2 is an Event; 3 for the rest."""
    if card['category'] == 'event':
        return 2
    if card['category'] != 'character':
        return 3
    text = card.get('effect') or ''
    return 0 if '[Blocker] (After' in text or 'this Character gains [Blocker]' in text else 1


def suited(library: dict[str, dict[str, Any]], lead: str, around: Iterable[str] = ()) -> list[str]:
    """The cards that work with this Leader: its colors, and no text that asks for a type or a name the crew does not have."""
    leader = library[lead]
    crew = [leader, *(library[number] for number in around if number in library)]
    types, names = {kind for card in crew for kind in card['types']}, {card['name'] for card in crew}
    fits = []
    for number, card in library.items():
        text = card.get('effect') or ''
        if (card['category'] != 'leader' and set(card['colors']) <= set(leader['colors'])
                and all(kind in types for kind in re.findall(r'\{(.*?)\}', text))
                and all(name in names or name in KEYWORDS or name == card['name'] or name.startswith('DON!!') for name in re.findall(r'\[([^\]]*)\]', text))):
            fits.append(number)
    return fits


def draw(library: dict[str, dict[str, Any]], pool: list[str], owned: dict[str, int], rarities: Iterable[str], taken: Iterable[str]) -> str | None:
    """One card of these rarities, one the captain lacks before one already owned; None when the pool has none."""
    wanted, gone = set(rarities), set(taken)
    left = [number for number in pool if library[number]['rarity'] in wanted and number not in gone]
    return random.SystemRandom().choice([number for number in left if not owned.get(number)] or left) if left else None


def three(library: dict[str, dict[str, Any]], lead: str, base: Iterable[str], owned: dict[str, int], level: str, seen: Iterable[str]) -> list[str]:
    """An offer: a Blocker, an attacker and an Event where the color has one left at this rarity, else the nearest rarity."""
    pool, seen = suited(library, lead, base), set(seen)
    picks: list[str] = []
    for kind in range(3):
        chosen = [number for number in RECRUITS.get(lead, ((), (), ()))[kind] if number not in seen] if level == LEVELS[0] else []
        of_kind = [number for number in pool if job(library[number]) == kind and number not in base]
        number = random.SystemRandom().choice(chosen) if chosen else next(
            (found for rarities in (RARITY[level], ('R', 'UC'), ('C', 'SR', 'SEC')) if (found := draw(library, of_kind, owned, rarities, seen | set(picks)))), None)
        if number:
            picks.append(number)
    return picks


def won(record: dict[str, Any], lead: str, rival: str, level: str, offer: list[str]) -> bool:
    """A crew's first win over a rival at a level keeps an offer for it. False when that was already there."""
    offers = record.setdefault('crews', {}).setdefault(lead, {})
    key = f'{rival} {level}'
    if key in offers or not offer:
        return False
    offers[key] = dict(cards=offer)
    return True


def offered(record: dict[str, Any], data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The open offer a request names, with its Leader."""
    lead, key = data.get('leader'), data.get('offer')
    offer = record.get('crews', {}).get(lead, {}).get(key) if isinstance(lead, str) and isinstance(key, str) else None
    if not offer:
        raise ValueError('That recruit is not on offer.')
    if 'card' in offer:
        raise ValueError('You already chose this recruit.')
    return str(lead), offer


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
