"""Standalone format policy, using the owner's dated Grandline card and deck records."""
import html
import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal, overload
if __package__:
    from . import roster_store
else:
    import roster_store

RULES = json.loads((roster_store.ACTIVE / roster_store.RULES).read_text())
SEASON = roster_store.current_season(RULES)
if getattr(roster_store,'PINNED_SEASON',None):
    SEASON = next((s for s in RULES['seasons'] if s['id']==roster_store.PINNED_SEASON),SEASON)
ROTATED = set(SEASON['rotated'])
BANNED = set(RULES['banned'])
MODES = ('bot','guided','standard','extra','standard_ranked','extra_ranked','draft','pool')
# The events played as a run of matches: the mode, and where a captain's record keeps its runs (pools.py is Sealed).
RUNS = {'draft':'drafts','pool':'pools'}
FIRST_EVENTS = ('OP-01','OP-04')  # the only sets a draft saved without rules can be
DRAFT_RULES = 2                   # raise it, and keep the old pod, whenever the same picks would replay differently
SEATS = 4
PACK_SIZE = 12
DRAFT_PICKS = 72
DRAFT_DECK = 30
OPEN_PICKS = 8                    # a bot stays open this many picks, then commits to a Leader
CURVE = (9,10,7,4)                # cards wanted at cost 0-2, 3-4, 5-6 and 7 or more
CAPTAINS = 2                      # two-color Leaders a set needs; with fewer than the bots, bots share
SUPPORT = 5                       # Events and Stages a crew looks for
RARITY_WORTH = {'UC':1,'R':2,'SR':4,'SEC':5}
# A draft deck has its own size and holds whatever was picked; the ban and pair lists are for constructed play.
CONSTRUCTED_ONLY = ('size','copies','banned','pair')
# Prices, pack slots and the sets open to everyone. Not roster data: a new roster never changes it.
STORE = json.loads((Path(__file__).resolve().parent/'web'/'store.json').read_text())
OPEN = frozenset(STORE['open'])
# Lists that placed at official events, written by tournaments.py. Not roster data either.
PLACED = json.loads((Path(__file__).resolve().parent/'web'/'tournaments.json').read_text())['decks']
# The course: the short texts of How to play, in their order there, and the guided games that follow the Guided First Game.
COURSE = json.loads((Path(__file__).resolve().parent/'web'/'course.json').read_text())
LESSONS = {g['id']:g for g in COURSE['games']}
# What a captain's record can hold of the course: the texts read, the guided games finished, and the pointer on the main menu put away.
COURSE_MARKS = frozenset(('hidden','game:first',*('text:'+t for t in COURSE['texts']),*('game:'+key for key in LESSONS)))


def lesson_match(key: Any) -> dict[str, Any]:
    """The match a guided game is played in: the Guided First Game without a key, else the game of the course by that name."""
    if key is None:
        return dict(deck='ST-01',opponent='ST-02',first='you',level='fast',seed=11)
    if not isinstance(key,str) or key not in LESSONS:
        raise ValueError('Unknown guided game.')
    return dict({k:LESSONS[key][k] for k in ('deck','opponent','first','seed')},level='fast',lesson=key)


def lesson_steps(key: str) -> list[int]:
    """Where a guided game of the course asks the player: the places in its line that hold a step and not the computer's number."""
    return [i for i,entry in enumerate(LESSONS[key]['line']) if isinstance(entry,dict)]


def course() -> dict[str, Any]:
    """What the page shows of the course before a game of it is played. The lines stay on the server."""
    return dict(texts=COURSE['texts'],games=[dict({k:g[k] for k in ('id','title','topic','about','deck','opponent')},
                                                  steps=len(lesson_steps(g['id']))) for g in COURSE['games']])


def verdict(table: Any, spec: Any, mode: str = 'extra') -> dict[str, Any]:
    """Use engine composition and Leader checks with the newer dated restriction list."""
    if mode not in MODES:
        raise ValueError('Choose a supported format.')
    result = table.call('check_deck', deck=spec)
    if isinstance(spec,str):
        spec = next(d for d in table.starters if d['id']==spec)
    numbers = {spec['leader'], *(n for n,_ in spec['cards'])}
    problems = [p for p in result['problems'] if p['code']!='banned']
    if numbers & BANNED:
        problems.append(dict(code='banned', message='Banned in constructed play.', cards=sorted(numbers & BANNED)))
    for pair in RULES['pairs']:
        if numbers.issuperset(pair):
            problems.append(dict(code='pair', message='These cards cannot be used together.', cards=pair))
    if mode.startswith('standard_ranked') and not SEASON['published']:
        problems.append(dict(code='season', message='Update the format rules before ranked play.', cards=[]))
    if mode.startswith('standard') and numbers & ROTATED:
        problems.append(dict(code='rotation', message='Rotated out of Standard. Try Extra.', cards=sorted(numbers & ROTATED)))
    return dict(result, legal=not problems, problems=problems)


def library(table: Any) -> dict[str, Any]:
    decks=[]
    # A tournament list stays off the shelf while the selected roster lacks one of its cards.
    placed=[d for d in PLACED if all(n in table.library for n in (d['leader'],*(n for n,_ in d['cards'])))]
    for d in (*RULES['decks'],*placed):
        spec=table.deck_spec(d['id'] if d['id'] in ('ST-01','ST-02') else d)
        result=verdict(table,spec)
        numbers={d['leader'], *(n for n,_ in d['cards'])}
        decks.append(dict(d,standard=not bool(numbers & ROTATED),problems=result['problems']))
    return dict(decks=decks,season=SEASON['id'],asOf=RULES['asOf'],pairs=RULES['pairs'],events=events(table),draftRules=DRAFT_RULES)


def set_name(printed: str) -> str:
    """A set's name as the card list prints it, without its code, frame words or shouting: '-ROMANCE DAWN- [OP01]' is 'Romance Dawn'."""
    name=re.sub(r'\s*\[[^\]]*\]\s*$','',html.unescape(printed))
    name=re.sub(r'^(BOOSTER PACK|STARTER DECK|EXTRA BOOSTER)\s*','',name).strip(' -')
    if name!=name.upper():
        return name
    small={'of','the','in','and','a','to','on','for'}
    words=name.split()
    def word(i: int, w: str) -> str:
        """One word in title case; a word with digits, such as 3D2Y, as printed."""
        if any(ch.isdigit() for ch in w) and not w.isdigit():
            return w
        return w.capitalize() if i==0 or w.lower() not in small else w.lower()
    return ' '.join(word(i,w) for i,w in enumerate(words))


def named_by(card_set: str, series: Any) -> bool:
    """A printing's series names this set: the set itself, or a joint booster whose first code is this set's ('OP14-EB04')."""
    if not isinstance(series,list) or len(series)!=1 or not isinstance(series[0],str):
        return False
    return series[0]==card_set or (series[0].count('-')==1 and series[0].split('-')[0]==card_set.replace('-',''))


def set_names(corpus: Path) -> dict[str, str]:
    """Each set's name from the base printings in the card data. A set with none printed is left out, never guessed."""
    seen: dict[str, Counter] = {}
    for card in json.loads(corpus.read_text()):
        for p in card.get('printings') or []:
            if p.get('kind')=='base' and named_by(card['set'],p.get('series')) and p.get('card_sets'):
                seen.setdefault(card['set'],Counter())[p['card_sets']]+=1
    return {code:set_name(counts.most_common(1)[0][0]) for code,counts in seen.items()}


def shop(cards: dict[str, dict[str, Any]], rules: dict[str, Any]) -> dict[str, Any]:
    """What the store sells, from the catalog alone: pack sets newest first, starter decks, the promo pool, and set names."""
    rarities: dict[str, Counter] = {}
    for c in cards.values():
        rarities.setdefault(c['set'],Counter())[c['rarity']]+=1
    need=STORE['pack']['sells']
    selling={s for s,have in rarities.items() if all(have[r]>=k for r,k in need.items())}
    order={s:i for i,s in enumerate(STORE['open'])}
    # A set this build has never listed is newer than every listed one.
    packs=sorted(selling-order.keys(),reverse=True)+sorted(selling&order.keys(),key=order.__getitem__)
    starters=[d for d in rules['decks'] if d['id'].startswith('ST-')]
    boxed={n for d in starters for n in (d['leader'],*(row[0] for row in d['cards']))}
    promo=sorted(n for n,c in cards.items() if c['set'] not in selling and n not in boxed)
    # A name written in store.json fills a set the card data leaves unnamed; a later roster's own name wins.
    names={**STORE.get('names',{}),**set_names(roster_store.ACTIVE/roster_store.CORPUS)}
    return dict(packs=packs,starters=[d['id'] for d in starters],promo=promo,names={s:n for s,n in names.items() if s in rarities})


def events(table: Any) -> list[str]:
    """Pack sets a pod can draft, newest first."""
    return [s for s in table.shop['packs'] if draftable(table,s)]


def draftable(table: Any, edition: Any) -> bool:
    """A set the Store sells with enough two-color Leaders that can each play a deck of different cards."""
    if edition not in table.shop['packs']:
        return False
    leaders, pool = split(table.library,edition)
    pairs=two_color(table.library,leaders)
    return len(pairs)>=CAPTAINS and sum(len(able)>=DRAFT_DECK for able in decks_open(table,pairs,pool).values())>=CAPTAINS


def split(cards: dict[str, dict[str, Any]], edition: str) -> tuple[list[str], list[str]]:
    """A set's Leaders, which every seat may use, and the cards its packs hold."""
    numbers=[n for n,c in cards.items() if c['set']==edition]
    return ([n for n in numbers if cards[n]['category']=='leader'],[n for n in numbers if cards[n]['category']!='leader'])


def two_color(cards: dict[str, dict[str, Any]], leaders: list[str]) -> list[str]:
    """The Leaders a crew can be drafted for: one color alone seldom comes round often enough."""
    return [n for n in leaders if len(cards[n]['colors'])==2]


def shares(cards: dict[str, dict[str, Any]], number: str, leader: str) -> bool:
    """Whether a card has a color of the Leader."""
    return bool(set(cards[number]['colors']).intersection(cards[leader]['colors']))


def playable(table: Any, leader: str, numbers: list[str], waived: tuple[str, ...] = CONSTRUCTED_ONLY) -> list[str]:
    """The different cards of a pool this Leader may play, by the engine's deck check without the rules an event waives."""
    different=sorted(set(numbers))
    result=verdict(table,dict(leader=leader,cards=[[n,1] for n in different]),'draft')
    refused=[p for p in result['problems'] if p['code'] not in waived]
    if any(leader in p['cards'] for p in refused):
        return []
    out={n for p in refused for n in p['cards']}
    return [n for n in different if n not in out]


def decks_open(table: Any, leaders: list[str], pool: list[str]) -> dict[str, set[str]]:
    """What each Leader may play of a pool. A Leader with nothing to play is left out, so nobody can choose it."""
    able={lead:set(playable(table,lead,pool)) for lead in leaders}
    return {lead:legal for lead,legal in able.items() if legal}


def draft_pack(rng: random.Random, cards: dict[str, dict[str, Any]], pool: list[str]) -> list[str]:
    """Different cards by the Store's slots. A rarity the packs lack, Leaders among them, falls to the next lower one."""
    rule=STORE['pack']
    picks: list[str] = []
    for slot in rule['slots']:
        for _ in range(slot['count']):
            rarity=rng.choices(list(slot['odds']),list(slot['odds'].values()))[0]
            left=[n for n in pool if cards[n]['rarity']==rarity and n not in picks]
            while not left and rarity in rule['lower']:
                rarity=rule['lower'][rarity]
                left=[n for n in pool if cards[n]['rarity']==rarity and n not in picks]
            if not left:
                raise ValueError('This set cannot fill a pack.')
            picks.append(rng.choice(left))
    return picks


def band(card: dict[str, Any]) -> int:
    """The part of the curve a card fills: an index into CURVE."""
    cost=card['cost'] or 0
    return 0 if cost<=2 else 1 if cost<=4 else 2 if cost<=6 else 3


def worth(card: dict[str, Any]) -> float:
    """A card's draft value alone: rarity, a body with power for its cost, and its Counter."""
    body=2+((card['power'] or 0)/1000-(card['cost'] or 0))/2 if card['category']=='character' else 0
    return RARITY_WORTH.get(card['rarity'],0)+body+(card['counter'] or 0)/1000


def wanted(cards: dict[str, dict[str, Any]], number: str, crew: list[str]) -> float:
    """A card's value to this crew: its own, plus what its part of the curve and its few Events and Stages still need."""
    part=band(cards[number])
    have=sum(band(cards[n])==part for n in crew)
    others=sum(cards[n]['category']!='character' for n in crew)
    support=2 if cards[number]['category']!='character' and others<SUPPORT else 0
    return worth(cards[number])+2*(1-have/CURVE[part])+support


def captain_for(cards: dict[str, dict[str, Any]], able: dict[str, set[str]], crew: list[str]) -> str:
    """The Leader who may play the most value among these picks; able holds each one's cards."""
    return max(able,key=lambda lead:(sum(1+worth(cards[n]) for n in crew if n in able[lead]),lead))


def choose(cards: dict[str, dict[str, Any]], pack: list[str], crew: list[str], legal: set[str] | None) -> int:
    """The best card of a pack. Before a Leader is chosen (legal is None) the colors already picked only tip the balance."""
    def score(i: int) -> tuple[bool, float, int]:
        """Playable first, then value; the earlier card wins a tie."""
        n=pack[i]
        value=wanted(cards,n,[k for k in crew if legal is None or k in legal])
        if legal is None and crew:
            value+=3*sum(bool(set(cards[n]['colors'])&set(cards[k]['colors'])) for k in crew)/len(crew)
        return (legal is not None and n in legal,value,-i)
    return max(range(len(pack)),key=score)


def pod(table: Any, edition: str, seed: int, picks: list[int]) -> tuple[list[str], list[list[str]], list[str]]:
    """The current pod up to the player's next pick: the pack in hand, every crew, and the bots' Leaders once chosen."""
    rng=random.Random(seed)
    cards=table.library
    leaders, pool = split(cards,edition)
    crews: list[list[str]] = [[] for _ in range(SEATS)]
    packs: list[list[str]] = []
    captains: list[str] = []
    legal: list[set[str] | None] = [None]*SEATS
    for turn in range(DRAFT_PICKS):
        if turn%PACK_SIZE==0:
            packs=[draft_pack(rng,cards,pool) for _ in range(SEATS)]
        if turn==len(picks):
            return packs[0],crews,captains
        if not 0<=picks[turn]<len(packs[0]):
            raise ValueError('Invalid draft pick.')
        crews[0].append(packs[0].pop(picks[turn]))
        for i in range(1,SEATS):
            crews[i].append(packs[i].pop(choose(cards,packs[i],crews[i],legal[i])))
        if turn+1==OPEN_PICKS:
            able=decks_open(table,two_color(cards,leaders),pool)
            for i in range(1,SEATS):
                free={n:k for n,k in able.items() if n not in captains}
                captains.append(captain_for(cards,free or able,crews[i]))
                legal[i]=able[captains[-1]]
        direction=1 if (turn//PACK_SIZE)%2==0 else -1
        packs=packs[direction:]+packs[:direction]
    return [],crews,captains


def buildable(state: dict[str, Any]) -> bool:
    """Whether a finished draft holds a full deck for any Leader. One that does not may be replaced."""
    return any(sum(n in able for n in state['pool'])>=DRAFT_DECK for able in state['playable'].values())


def crew_deck(table: Any, edition: str, seed: int, crew: list[str], captain: str) -> list[str]:
    """A bot's deck: its best playable picks along the curve, filled from the set if it drafted too few."""
    cards=table.library
    legal=playable(table,captain,split(cards,edition)[1])
    left=[n for n in crew if n in legal]
    rng=random.Random(seed)
    while len(left)<DRAFT_DECK:
        left.append(rng.choice(legal))
    deck: list[str] = []
    while len(deck)<DRAFT_DECK:
        deck.append(left.pop(choose(cards,left,deck,set(legal))))
    return deck


def first_pod(table: Any, edition: str, seed: int, picks: list[int]) -> tuple[list[str], list[list[str]], list[str], random.Random]:
    """The pod as it was before drafts carried rules: even packs and fixed bot Leaders. Saved drafts replay through it, so it never changes."""
    rng=random.Random(seed)
    cards=table.library
    leaders, pool = split(cards,edition)
    crews: list[list[str]] = [[],[],[],[]]
    packs: list[list[str]] = []
    captains=rng.sample([n for n in leaders if len(cards[n]['colors'])==2],3)
    for turn in range(72):
        if turn%12==0:
            packs=[rng.sample(pool,12) for _ in range(4)]
        if turn==len(picks):
            return packs[0],crews,captains,rng
        if not 0<=picks[turn]<len(packs[0]):
            raise ValueError('Invalid draft pick.')
        crews[0].append(packs[0].pop(picks[turn]))
        for i,lead in enumerate(captains,1):
            best=max(packs[i],key=lambda n:(shares(cards,n,lead),first_value(cards[n])))
            crews[i].append(best)
            packs[i].remove(best)
        direction=1 if (turn//12)%2==0 else -1
        packs=packs[direction:]+packs[:direction]
    return [],crews,captains,rng


def first_value(c: dict[str, Any]) -> tuple[bool, bool, int]:
    """How a bot of the first pods ranks a card."""
    return (c['category']=='character',bool(c['counter']),-abs((c['cost'] or 0)-3))


def first_crew_deck(table: Any, edition: str, rng: random.Random, crew: list[str], captain: str) -> tuple[str, list[str]]:
    """A first-pod bot's Leader and deck, drawn on from the pod's own random numbers."""
    cards=table.library
    leaders, pool = split(cards,edition)
    captain=max([captain,*leaders],key=lambda lead:sum(shares(cards,n,lead) for n in crew))
    candidates=[n for n in crew if shares(cards,n,captain)]
    while len(candidates)<30:
        candidates.append(rng.choice([n for n in pool if shares(cards,n,captain)]))
    return captain,sorted(candidates,key=lambda n:first_value(cards[n]),reverse=True)[:30]


@overload
def draft(table: Any, data: Any, launch: Literal[False] = False) -> dict[str, Any]: ...
@overload
def draft(table: Any, data: Any, launch: Literal[True]) -> tuple[dict[str, Any], dict[str, Any]]: ...
@overload
def draft(table: Any, data: Any, launch: bool) -> Any: ...
def draft(table: Any, data: Any, launch: bool = False) -> dict[str, Any] | tuple[dict[str, Any], dict[str, Any]]:
    """Replay picks from the seed so the server can verify every drafted copy."""
    if not isinstance(data,dict):
        raise ValueError('Missing draft.')
    edition: Any = data.get('edition')
    seed, picks, rules = (data.get(k) for k in ('seed','picks','rules'))
    # A draft without rules began before they existed.
    known=edition in FIRST_EVENTS if rules is None else type(rules) is int and rules==DRAFT_RULES and draftable(table,edition)
    if (not known or type(seed) is not int or not isinstance(picks,list)
            or len(picks)>DRAFT_PICKS or any(type(i) is not int for i in picks)):
        raise ValueError('Invalid draft record.')
    cards=table.library
    leaders, pool = split(cards,edition)
    rng=None
    if rules is None:
        pack, crews, captains, rng = first_pod(table,edition,seed,picks)
    else:
        pack, crews, captains = pod(table,edition,seed,picks)
    own=crews[0]
    def fitting(lead: str) -> list[str]:
        """The player's different cards this Leader may play, under the draft's own rules."""
        return [n for n in sorted(set(own)) if shares(cards,n,lead)] if rules is None else playable(table,lead,own)
    if not launch:
        state: dict[str, Any] = dict(pack=pack,pool=own,leaders=leaders)
        if pack:
            legal=None
            if len(own)>=OPEN_PICKS:
                pairs, seen = two_color(cards,leaders), {*pack,*own}
                able={n:{k for k in seen if shares(cards,k,n)} for n in pairs} if rules is None else decks_open(table,pairs,pool)
                legal=able[captain_for(cards,able,own)]
            state['suggest']=choose(cards,pack,own,legal)
        else:
            state['playable']={n:fitting(n) for n in leaders}
        return state
    if len(picks)<DRAFT_PICKS:
        raise ValueError('Finish the draft first.')
    lead, chosen, opponent=data.get('leader'),data.get('chosen'),data.get('opponent')
    if (lead not in leaders or type(opponent) is not int or not 0<=opponent<3 or
        not isinstance(chosen,list) or len(chosen)!=DRAFT_DECK or not all(isinstance(n,str) for n in chosen)
        or Counter(chosen)-Counter(own) or not set(chosen).issubset(fitting(lead))):
        raise ValueError('Choose a set Leader and 30 matching cards from your own pool.')
    def deck(leader: str, numbers: list[str]) -> dict[str, Any]:
        """A deck as the engine reads it."""
        return dict(leader=leader,cards=[[n,q] for n,q in Counter(numbers).items()])
    captain, bot = captains[opponent], crews[opponent+1]
    if rng is not None:
        return deck(lead,chosen),deck(*first_crew_deck(table,edition,rng,bot,captain))
    return deck(lead,chosen),deck(captain,crew_deck(table,edition,seed,bot,captain))
