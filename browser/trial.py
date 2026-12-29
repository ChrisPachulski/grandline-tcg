"""The early test: Grandline as anyone can open it without signing up. This file says what is in it, refuses the rest at the
server, holds the rules of the crossing (rivals, recruits, crates and the cup), and keeps the problem reports players send.
Only a host started with --trial uses it."""

############### Imports and constants

import json
import os
import random
import re
import sqlite3
import time
from collections.abc import Iterable
from datetime import date
from typing import Any

DECKS = ('ST-01', 'ST-02', 'ST-03', 'ST-04', 'ST-06', 'ST-07')  # one for each color
LEVELS = ('deckhand', 'sailor', 'mate', 'fast', 'full')
QUEUES = ('extra', 'standard', 'extra_ranked', 'standard_ranked')
MOST_SOLO = 300          # matches against the computer open at once
IDLE = 3600              # seconds after which one that nobody plays is closed
DONE = 600               # and one that is over
MOST_PROBLEMS = 2000     # reports kept; the operator clears them
CAPTAINS = (60.0, 1/30)  # new captains by one address: a phone network can put thousands of people behind one
MODES = ('bot', 'guided', 'draft', 'pool', 'standard_ranked', 'extra_ranked', 'standard', 'extra')
OPS = {'/table': ('state', 'new', 'move', 'advance', 'concede', 'discard', 'takeback', 'check', 'draft', 'pool'),
       '/room': ('available', 'find', 'poll', 'cancel', 'move', 'leave', 'report', 'block', 'create', 'join', 'start', 'rematch', 'friends'),
       '/profile': ('enable', 'read', 'style', 'blocked', 'unblock', 'recruit', 'look', 'cup', 'expedition', 'route', 'refit', 'contract', 'engrave', 'deck', 'remove-deck', 'buy', 'claim', 'swap', 'orders',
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
# What the cup and a contract cost at each level, and the cup's prizes for no win, one, two and three. Their matches pay nothing else.
CUP: dict[str, Any] = {'deckhand': (50, (0, 25, 60, 150)), 'sailor': (100, (0, 50, 125, 300)), 'mate': (150, (0, 75, 185, 450)),
                       'fast': (250, (0, 125, 310, 750)), 'full': (400, (0, 200, 500, 1200))}
# Posters for a Leader who has beaten this many of the fifteen meetings. Beating them again with another Leader is what comes after the last one.
MASTERY = {5: 'R', 10: 'SR', 15: 'SEC'}
DRAFTED = 'R'            # the poster for a Draft or Sealed run with three wins
AGAIN = 3                # a cup level swept before in the same week pays its prize divided by this, a sweep just the entry, and no second poster
# The expedition: this many stages with two ways at each, over after so many losses. The safe way is a rival of the level and worth one mark, the hard
# way one of the next level and worth two. It pays the cup's entry of its level times the marks, over PER.
STAGES, LOSSES, PER = 4, 2, 2
PROUD = 6                # marks that also bring the poster of the level, once a week
REFIT = 10               # a card changed between two matches of a cup costs the entry divided by this
STAKES = {'deckhand': 50, 'sailor': 75, 'mate': 100, 'fast': 150, 'full': 200}
PAYS = 3                 # times the stake, for a contract kept
RULES = {'events': 'No Events in your deck', 'small': 'Nothing in your deck costs more than 5', 'pairs': 'No more than two copies of any card',
         'blockers': 'No Blockers in your deck', 'whole': 'Win with 3 or more Life left', 'swift': 'Win by turn 10'}
ENGRAVE = {'C': 150, 'UC': 200, 'R': 300, 'P': 300, 'L': 400, 'SR': 500, 'SEC': 800}
# Who waits at each step: the deck, a name for the meeting, what makes it hard, what helps, and the kind of recruit to bring (job).
MEETINGS: dict[str, tuple[str, str, str, str, int]] = {
    'pressure deckhand': ('ST-02', 'First contact', 'Rin sends everything at your Leader.', 'Early Life is there to be spent: every lost Life card goes to your hand.', 0),
    'control deckhand': ('ST-07', 'Rested targets', 'Mako attacks your Characters once they are rested.', 'Attack with the ones you can spare and keep the best one active.', 1),
    'guard deckhand': ('ST-03', 'The first wall', 'Nori keeps Blockers in front of the Leader.', 'Send a small attack first. The big one lands once the Blocker is rested.', 1),
    'pressure sailor': ('ST-01', 'Fast hands', 'Some of this crew have Rush and attack the turn they land.', 'Keep one Blocker active from your second turn on.', 0),
    'control sailor': ('ST-06', 'The culling', 'Effects K.O. cheap Characters without a battle.', 'Do not spend the whole hand on small crew. Play fewer, stronger cards.', 1),
    'guard sailor': ('ST-08', 'Stone hull', 'Eight Blockers, and heavy Characters behind them.', 'Trade with the Blockers early, while they are small.', 1),
    'pressure mate': ('ST-21', 'The long swing', 'One attack a turn carries most of the DON!!.', 'Counter that one and let the small ones through.', 2),
    'control mate': ('ST-04', 'The toll', 'Ten cards of this deck K.O. a Character.', 'Never rest your whole crew, and hold a second wave back.', 1),
    'guard mate': ('ST-29', 'Hidden answers', 'Thirty cards of this deck have a Trigger: a hit on Life can strike back.', 'Attack with your best cards first, before a Trigger can stop them.', 1),
    'pressure fast': ('deck_001', 'Twelve with Rush', 'A quick red deck: twelve of its cards attack the turn they land.', 'Cheap Blockers win the first five turns. Then the hand runs dry.', 0),
    'control fast': ('ST-34', 'Sixteen ways down', 'Sixteen cards of this deck K.O. a Character.', 'Play Characters that did their work when they landed.', 1),
    'guard fast': ('deck_002', 'Fifteen Blockers', 'Hardly an attack gets through to the Leader.', 'Count its active Blockers and attack once more than that.', 1),
    'pressure full': ('deck_010', 'The burning hand', 'Eighteen Events and ten cards with Rush.', 'Assume a counter. Attack with 2000 more than you need.', 2),
    'control full': ('deck_015', 'The collector', 'Takes Characters off the board and Life out of reach.', 'Keep pressure on every turn; a slow match is lost.', 1),
    'guard full': ('deck_004', 'The last gate', 'Sixteen Blockers, and six cards that cost eight or more behind them.', 'Win before it has ten DON!!, or keep an answer for its largest Characters.', 2)}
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
    if path == '/table' and op == 'new' and (data.get('mode') not in MODES or data.get('mode') == 'bot' and data.get('level') not in LEVELS
                                                 or data.get('level') == 'admiral'):
        return CLOSED
    if path == '/room' and op == 'find' and data.get('mode') not in QUEUES:
        return CLOSED
    if path == '/profile' and op == 'enable' and ('library' in data or data.get('decks') or 'login' in data):
        return CLOSED
    return None


def catalog(page: bytes, early: bool = True) -> bytes:
    """The catalog with the crossing in it, and the six decks a newcomer chooses from named first. early: the page is the test for
    strangers, which leaves out Ranked and asks for a name; the Mac app has the crossing and everything else."""
    return json.dumps(dict(json.loads(page), trial=dict(
        early=early, drawn=not os.environ.get('GRANDLINE_CARDS'), decks=DECKS, looks=LOOKS, cup=CUP, copies=COPIES, crate=CRATE['price'], stakes=STAKES, pays=PAYS, refit=REFIT, again=AGAIN, mastery=MASTERY, stages=STAGES, losses=LOSSES, per=PER, proud=PROUD, rules=RULES, engrave=ENGRAVE,
        first={lead: [numbers[0] for numbers in jobs] for lead, jobs in RECRUITS.items()},
        meetings={key: dict(deck=deck, title=title, problem=problem, counsel=counsel, bring=bring)
                  for key, (deck, title, problem, counsel, bring) in MEETINGS.items()}))).encode()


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
        if not seen:
            chosen = chosen[:1]  # the first offer is the one the main menu shows
        of_kind = [number for number in pool if job(library[number]) == kind and number not in base]
        number = random.SystemRandom().choice(chosen) if chosen else next(
            (found for rarities in (RARITY[level], ('R', 'UC'), ('C', 'SR', 'SEC')) if (found := draw(library, of_kind, owned, rarities, seen | set(picks)))), None)
        if number:
            picks.append(number)
    return picks


def contracts(day: date) -> tuple[str, list[dict[str, str]]]:
    """The three contracts of a week, the same for everyone, each with a rival and a rule."""
    year, week, _ = day.isocalendar()
    name = f'{year}w{week:02}'
    dice = random.Random('contracts '+name)
    return name, [dict(id=f'{name}-{rule}', rule=rule, style=style) for rule, style in zip(dice.sample(sorted(RULES), 3), dice.sample(RIVALS, 3))]


def ways(level: str, dice: random.Random) -> list[list[dict[str, str]]]:
    """The two ways at every stage of an expedition: one rival of this level, another of the next."""
    above = LEVELS[LEVELS.index(level)+1]
    stages = []
    for _ in range(STAGES):
        safe, hard = dice.sample(RIVALS, 2)
        stages.append([dict(style=style, level=step, deck=MEETINGS[f'{style} {step}'][0]) for style, step in ((safe, level), (hard, above))])
    return stages


def allowed(library: dict[str, dict[str, Any]], rule: str, spec: dict[str, Any]) -> bool:
    """Whether a deck keeps a contract's rule. A rule about the match itself is judged at its end (kept)."""
    rows = [(library[number], copies) for number, copies in spec['cards']]
    return {'events': all(card['category'] != 'event' for card, _ in rows), 'small': all((card.get('cost') or 0) <= 5 for card, _ in rows),
            'pairs': all(copies <= 2 for _, copies in rows), 'blockers': all(job(card) for card, _ in rows)}.get(rule, True)


def kept(rule: str, view: dict[str, Any]) -> bool:
    """Whether a won match keeps the rule of its contract."""
    return {'whole': view['you']['life_count'] >= 3, 'swift': view['turn'] <= 10}.get(rule, True)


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
