"""The Sealed event: six packs of one set are all a captain has, and the deck comes out of them.
Its numbers are browser/web/events.json; README.md names Bandai's page for each. In code a run is a pool, because a sealed
seat is something else here (HANDBOOK.md): one whose hidden cards are kept from the other side."""

###############
# Imports and constants
###############

import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any

if __package__:
    from . import formats
else:
    import formats

MODE = 'pool'
EVENT = json.loads((Path(__file__).resolve().parent / 'web' / 'events.json').read_text())[MODE]
WAIVED = tuple(EVENT['waived'])
LEVELS = ('fast', 'full', 'admiral')                         # the solo levels a run can be played at
MOST_RESULTS = 60                                            # draws count for neither side, so a run can be long; a record is bounded
# What a card asks of its Leader: "your Leader has the {X} type", "is [Name] or multicolored", "'s type includes "X"".
ASKS = re.compile(r"your Leader(?:'s type includes| has| is) ((?:\{[^}]*\}|\[[^\]]*\]|\"[^\"]*\"|multicolored|the|type|is|or| )+)", re.IGNORECASE)
NAMED = re.compile(r'\{([^}]*)\}|\[([^\]]*)\]|"([^"]*)"|(multicolored)', re.IGNORECASE)
FITS, IDLE, BACKED = 1, -2.5, 1.5                            # worth of a card whose Leader clause is met, one whose is not, and one the Leader's text names


###############
# Packs and legality
###############


def playable(table: Any, leader: str, numbers: list[str]) -> list[str]:
    """The different cards this Leader may play here: every color, but not what the Leader's own rule bars."""
    return formats.playable(table, leader, numbers, WAIVED)


def poolable(table: Any, edition: str) -> bool:
    """Whether enough of a set's Leaders can each fill a deck from the set."""
    leaders, pool = formats.split(table.library, edition)
    return sum(len(playable(table, lead, pool)) >= EVENT['deck'] for lead in leaders) >= EVENT['leaders']


def editions(table: Any) -> list[str]:
    """The Store's sets that can be played Sealed, newest first."""
    return [s for s in table.shop['packs'] if poolable(table, s)]


def deal(table: Any, edition: str, seed: int, seat: int) -> list[list[str]]:
    """One seat's packs, by the Store's slots. The player is seat 0; a set's Leaders are lent, so no pack holds one."""
    rng = random.Random(f'{seed}:{seat}')
    pool = formats.split(table.library, edition)[1]
    return [formats.draft_pack(rng, table.library, pool) for _ in range(EVENT['packs'])]


def flat(packs: list[list[str]]) -> list[str]:
    """Every card of some packs."""
    return [n for pack in packs for n in pack]


def spec(leader: str | None, numbers: list[str]) -> dict[str, Any]:
    """A deck as the engine reads it."""
    return dict(leader=leader, cards=[[n, q] for n, q in Counter(numbers).items()])


def verdict(table: Any, leader: str | None, numbers: list[str]) -> dict[str, Any]:
    """The engine's deck check with this event's size, and without the rules that hold in constructed play alone."""
    found = formats.verdict(table, spec(leader, numbers), MODE)
    problems = [p for p in found['problems'] if p['code'] not in WAIVED]
    if len(numbers) != EVENT['deck']:
        problems.append(dict(code='size', message=f"The deck has {len(numbers)} cards. It needs exactly {EVENT['deck']}.", cards=[]))
    return dict(found, legal=not problems, problems=problems, needs=EVENT['deck'])


###############
# Computer captains
###############


def answers(card: dict[str, Any], leader: dict[str, Any]) -> bool | None:
    """Whether the Leader meets what a card asks of it; None for a card that asks nothing."""
    clauses = [NAMED.findall(m) for m in ASKS.findall(' '.join((card['effect'] or '', card['trigger'] or '')))]
    met = [any(kind in leader['types'] or name and name == leader['name'] or part and any(part in t for t in leader['types'])
               or many and len(leader['colors']) > 1 for kind, name, part, many in clause) for clause in clauses if clause]
    return all(met) if met else None


def value(card: dict[str, Any], leader: dict[str, Any]) -> float:
    """A card's worth in this Leader's deck: a draft's worth, and whether the Leader and the card's text work together."""
    met = answers(card, leader)
    backed = {kind for kind, *_ in NAMED.findall(leader['effect'] or '') if kind} & set(card['types'])
    return formats.worth(card) + (0 if met is None else FITS if met else IDLE) + (BACKED if backed else 0)


def build(table: Any, leader: str, pool: list[str]) -> list[str]:
    """The best deck this Leader makes of a pool, card by card: its value, and what the curve and the few Events still need."""
    cards = table.library
    legal = set(playable(table, leader, pool))
    left = sorted(n for n in pool if n in legal)
    worth = {n: value(cards[n], cards[leader]) for n in legal}
    deck: list[str] = []
    while left and len(deck) < EVENT['deck']:
        held = Counter(formats.band(cards[n]) for n in deck)
        others = sum(cards[n]['category'] != 'character' for n in deck)
        def wanted(n: str, held: Counter[int] = held, others: int = others) -> tuple[float, str]:
            """What adding this card is worth now; the number settles a tie."""
            part = formats.band(cards[n])
            support = 0 if cards[n]['category'] == 'character' else 2 if others < EVENT['support'] else -2
            return worth[n] + 2 * (1 - held[part] / EVENT['curve'][part]) + support, n
        deck.append(left.pop(left.index(max(left, key=wanted))))
    return deck


def captain(table: Any, edition: str, pool: list[str], taken: list[str]) -> tuple[str, list[str]]:
    """A Leader and a deck for a pool: the Leader its best cards serve most, one nobody has taken while there is one."""
    cards = table.library
    able = {lead: set(playable(table, lead, pool)) for lead in formats.split(cards, edition)[0]}
    full = {lead: legal for lead, legal in able.items() if sum(n in legal for n in pool) >= EVENT['deck']}
    free = {lead: legal for lead, legal in full.items() if lead not in taken} or full
    if not free:
        raise ValueError('No Leader can play this pool.')
    def best(lead: str) -> tuple[float, str]:
        """What a full deck of this Leader's best cards is worth."""
        return sum(sorted((value(cards[n], cards[lead]) for n in pool if n in free[lead]), reverse=True)[:EVENT['deck']]), lead
    chosen = max(free, key=best)
    return chosen, build(table, chosen, pool)


def captains(table: Any, edition: str, seed: int, count: int) -> list[tuple[str, list[str]]]:
    """The Leaders and decks of the first captains of a run, each out of packs of their own."""
    crews: list[tuple[str, list[str]]] = []
    for seat in range(1, count + 1):
        crews.append(captain(table, edition, flat(deal(table, edition, seed, seat)), [lead for lead, _ in crews]))
    return crews


###############
# Runs
###############


def outcomes(run: dict[str, Any]) -> Counter[Any]:
    """A run's matches: how many were won (True), lost (False) and drawn (None)."""
    return Counter(run['results'].values())


def finished(run: dict[str, Any]) -> bool:
    """Three wins or two losses end a run."""
    return outcomes(run)[True] >= EVENT['wins'] or outcomes(run)[False] >= EVENT['losses']


def kept(table: Any, run: Any) -> dict[str, Any]:
    """The parts of a run its player decides, checked: nothing in it can name a card the seed did not deal."""
    if not isinstance(run, dict):
        raise ValueError('Missing Sealed run.')
    edition, seed, opened, leader = (run.get(k) for k in ('edition', 'seed', 'opened', 'leader'))
    chosen, level = run.get('chosen', []), run.get('level', LEVELS[0])
    if (type(run.get('rules')) is not int or run['rules'] != EVENT['rules'] or type(seed) is not int or not 0 <= seed < 2**53
            or type(opened) is not int or not 0 <= opened <= EVENT['packs'] or level not in LEVELS
            or not isinstance(edition, str) or edition not in table.shop['packs'] or not poolable(table, edition)):
        raise ValueError('Invalid Sealed run.')
    if (not isinstance(chosen, list) or len(chosen) > EVENT['deck'] or not all(isinstance(n, str) for n in chosen)
            or Counter(chosen) - Counter(flat(deal(table, edition, seed, 0)))):
        raise ValueError('Those cards are not in the packs you opened.')
    if leader is not None and leader not in formats.split(table.library, edition)[0]:
        raise ValueError('Choose a Leader of this set.')
    if (chosen or leader) and opened < EVENT['packs']:
        raise ValueError('Open all your packs first.')
    return dict(edition=edition, rules=run['rules'], seed=seed, opened=opened, leader=leader, chosen=chosen, level=level)


def recorded(results: Any) -> dict[str, bool | None]:
    """A run's results as a browser kept them, by match."""
    if (not isinstance(results, dict) or len(results) > MOST_RESULTS
            or any(not isinstance(k, str) or not 0 < len(k) <= 64 or v not in (True, False, None) or type(v) is int for k, v in results.items())):
        raise ValueError('unreadable Sealed results')
    return results


def state(table: Any, run: Any, wants_deck: bool = False) -> dict[str, Any]:
    """What the page draws: the packs, the Leaders lent, the deck check, the Leaders of the captains met and, when asked for, a deck."""
    own = kept(table, run)
    packs = deal(table, own['edition'], own['seed'], 0)
    met = min(len(recorded(run.get('results', {}))), EVENT['captains'])
    reply = dict(packs=packs, leaders=formats.split(table.library, own['edition'])[0], check=verdict(table, own['leader'], own['chosen']),
                 met=[lead for lead, _ in captains(table, own['edition'], own['seed'], met)])
    if wants_deck and own['opened'] == EVENT['packs']:
        leader, chosen = captain(table, own['edition'], flat(packs), [])
        reply['suggest'] = dict(leader=leader, chosen=chosen)
    return reply


def launch(table: Any, run: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Both decks of a run's next match."""
    own = kept(table, run)
    check = verdict(table, own['leader'], own['chosen'])
    opponent = run.get('opponent')
    if not check['legal']:
        raise ValueError(' '.join(p['message'] for p in check['problems']))
    if type(opponent) is not int or not 0 <= opponent < EVENT['captains']:
        raise ValueError('Choose a captain of this event.')
    return spec(own['leader'], own['chosen']), spec(*captains(table, own['edition'], own['seed'], opponent + 1)[-1])
