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
MODES = ('bot','guided','standard','extra','standard_ranked','extra_ranked','draft')
EVENTS = ('OP-01','OP-04')
# Prices, pack slots and the sets open to everyone. Not roster data: a new roster never changes it.
STORE = json.loads((Path(__file__).resolve().parent/'web'/'store.json').read_text())
OPEN = frozenset(STORE['open'])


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
    for d in RULES['decks']:
        spec=table.deck_spec(d['id'] if d['id'] in ('ST-01','ST-02') else d)
        result=verdict(table,spec)
        numbers={d['leader'], *(n for n,_ in d['cards'])}
        decks.append(dict(d,standard=not bool(numbers & ROTATED),problems=result['problems']))
    return dict(decks=decks,season=SEASON['id'],asOf=RULES['asOf'],pairs=RULES['pairs'])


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
    edition, seed, picks = (data.get(k) for k in ('edition','seed','picks'))
    if (edition not in EVENTS or type(seed) is not int or not isinstance(picks,list)
            or len(picks)>72 or any(type(i) is not int for i in picks)):
        raise ValueError('Invalid draft record.')
    rng=random.Random(seed)
    cards=table.library
    leaders=[n for n,c in cards.items() if c['set']==edition and c['category']=='leader']
    pool=[n for n,c in cards.items() if c['set']==edition and c['category']!='leader']
    crews=[[],[],[],[]]
    captains=rng.sample([n for n in leaders if len(cards[n]['colors'])==2],3)
    def fits(n,lead):
        return bool(set(cards[n]['colors']).intersection(cards[lead]['colors']))
    def value(n):
        c=cards[n]
        return (c['category']=='character',bool(c['counter']),-abs((c['cost'] or 0)-3))
    for turn in range(72):
        if turn%12==0:
            packs=[rng.sample(pool,12) for _ in range(4)]
        if turn==len(picks):
            if launch:
                raise ValueError('Finish the draft first.')
            return dict(pack=packs[0],pool=crews[0],leaders=leaders)
        if not 0<=picks[turn]<len(packs[0]):
            raise ValueError('Invalid draft pick.')
        crews[0].append(packs[0].pop(picks[turn]))
        for i,lead in enumerate(captains,1):
            best=max(packs[i],key=lambda n:(fits(n,lead),value(n)))
            crews[i].append(best)
            packs[i].remove(best)
        direction=1 if (turn//12)%2==0 else -1
        packs=packs[direction:]+packs[:direction]
    if not launch:
        return dict(pack=[],pool=crews[0],leaders=leaders)
    lead, chosen, opponent=data.get('leader'),data.get('chosen'),data.get('opponent')
    if (lead not in leaders or type(opponent) is not int or not 0<=opponent<3 or
        not isinstance(chosen,list) or len(chosen)!=30 or not all(isinstance(n,str) for n in chosen)
        or Counter(chosen)-Counter(crews[0]) or not all(fits(n,lead) for n in chosen)):
        raise ValueError('Choose a set Leader and 30 matching cards from your own pool.')
    def deck(leader,numbers):
        return dict(leader=leader,cards=[[n,q] for n,q in Counter(numbers).items()])
    bot=crews[opponent+1]
    captain=max([captains[opponent],*leaders],key=lambda lead:sum(fits(n,lead) for n in bot))
    candidates=[n for n in bot if fits(n,captain)]
    while len(candidates)<30:
        candidates.append(rng.choice([n for n in pool if fits(n,captain)]))
    return deck(lead,chosen),deck(captain,sorted(candidates,key=value,reverse=True)[:30])
