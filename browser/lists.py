"""A deck list as people write it, read into cards: numbers or names, counts before or after, headings and comments.
A name that fits several cards is never guessed: the reply lists them, and the page sends the player's pick back."""

###############
# Imports and constants
###############

import functools
import re
import unicodedata
from typing import Any

MOST_TEXT = 20_000                                                                    # characters; a list of 51 single lines with long names has about 3,000
MOST_COPIES = 999
COMMENT = re.compile(r'#|//|;|--|/\*')
BULLET = re.compile(r'[-*•·]\s+')
HEADING = re.compile(r'(leader|character|event|stage|main ?deck|deck|card|total)s?(?: list)?\s*[:-]?\s*[(\[]?(?:\d+(?:\s*/\s*\d+)?)?(?:\s*cards?)?[)\]]?', re.I)
KINDS = ('leader', 'character', 'event', 'stage')
CROWN = re.compile(r'leader\s*[:-]\s*(.+)', re.I)
NUMBER = re.compile(r'(?:(?<![a-z0-9-])|(?<=\d)|(?<=\d[x×*]))(?!x[a-z]{2,4}\d)((?:p|[a-z]{2,4}\d{2})-\d{3})(?:[_-][a-z]+\d*)?(?:(?![a-z0-9])|(?=[x×*]\s*\d))', re.I)  # _p1 marks another printing
COUNTS = (re.compile(r'^[(\[]?x?\s*(\d+)\s*[)\]]?\s*(?:[x×*(\[]|\s|$)', re.I), re.compile(r'(?:^|\s)[(\[]?x?\s*(\d+)\s*[)\]]?\s*[x×*]?\s*[(\[]?$', re.I))
BACK = (re.compile(r'(?:^|[\s)\]])\s*[x×*]\s*(\d+)(?!\S)', re.I), re.compile(r'^[\s,;:)\]]+(\d+)$'))
LOOSE = re.compile(r'(?<![\w.])\d+(?![\w.])')
NAMED = (re.compile(r'[(\[]?x?\s*(?P<n>\d+)\s*[)\]]?\s+(?P<name>.+)', re.I), re.compile(r'(?P<n>\d+)\s*[x×*]\s*(?P<name>.+)', re.I),
         re.compile(r'(?P<name>.+?)(?:\s*[x×*,;]\s*|\s+)(?P<n>\d+)', re.I))
ASIDE = re.compile(r'\s*[(\[][^()\[\]]*[)\]]\s*$')


###############
# One line
###############


def plain(line: str) -> str:
    """A line with one kind of dash and space, and without a bullet."""
    text = ' '.join(re.sub('[‐-―−]', '-', unicodedata.normalize('NFKC', line)).split())
    return BULLET.sub('', text, count=1) if BULLET.match(text) else text


def count(digits: str) -> int:
    """A count as written; one far too long for a deck stays too long."""
    return int(digits[:6])


@functools.lru_cache(maxsize=8192)
def key(name: str) -> str:
    """A name by its letters and digits alone: Monkey.D.Luffy, monkey d luffy and MONKEY D. LUFFY are one."""
    return ''.join(c for c in unicodedata.normalize('NFKD', name).casefold() if c.isalnum())


def names_of(library: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """Every card name's key, with and without what it has in brackets, and the numbers of its cards."""
    found: dict[str, list[str]] = {}
    for number, card in library.items():
        for one in {key(card['name']), key(ASIDE.sub('', card['name']))}:
            found.setdefault(one, []).append(number)
    return found


def by_number(text: str) -> dict[str, Any] | None:
    """The card number and count of a line, or None when it holds no number."""
    found = list(NUMBER.finditer(text))
    if not found:
        return None
    numbers = {m[1].upper() for m in found}
    if len(numbers) > 1:
        return dict(why='This line has more than one card number.')
    before, after = text[:found[0].start()], text[found[-1].end():]
    counts = {count(m[1]) for m in (*(one.search(before) for one in COUNTS), *(one.search(after) for one in BACK)) if m}
    if len(counts) > 1 or (not counts and LOOSE.search(before+' '+after)):
        return dict(why='It is not clear how many copies this line means.')
    return dict(number=numbers.pop(), copies=min(counts, default=1))


def by_name(text: str, names: dict[str, list[str]]) -> dict[str, Any] | None:
    """The cards a line's name may mean and its count, or None when it names none. A name that holds a digit or an x is tried whole first."""
    readings = [(1, text), *((count(m['n']), m['name']) for m in (shape.fullmatch(text) for shape in NAMED) if m)]
    return next((dict(options=names[one], copies=copies) for copies, name in readings
                 for one in (key(name), key(ASIDE.sub('', name))) if one in names), None)


###############
# The list
###############


def lines_of(source: str, names: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Every line that should name a card, with the heading it stands under; blank lines, comments and headings are left out."""
    entries, under = [], None
    for at, raw in enumerate(source.splitlines(), 1):
        text = plain(raw)
        heading = HEADING.fullmatch(text.strip('#/;=*- '))
        if heading:
            under = heading[1].lower() if heading[1].lower() in KINDS else None
        if not text or heading or COMMENT.match(text):
            continue
        crown = CROWN.fullmatch(text)
        read = by_number(text) or by_name(crown[1] if crown else text, names) or dict(why='This is not a card number or the whole name of a card.')
        entries.append(dict(read, line=at, text=raw.strip()[:80], under='leader' if crown else under))
        under = None if under == 'leader' else under                              # a Leader heading speaks for one card
    return entries


def fitting(entry: dict[str, Any], leader: str | None, library: dict[str, dict[str, Any]]) -> list[str]:
    """The cards a name may mean beside this Leader: of the heading's kind where there is one, and of the Leader's colors."""
    kind = lambda n: library[n]['category']
    options = [n for n in entry['options'] if kind(n) == entry['under']] or entry['options']
    if leader is None:
        return [n for n in options if entry['copies'] == 1 or kind(n) != 'leader']
    return [n for n in options if kind(n) != 'leader' and {*library[n]['colors']} & {*library[leader]['colors']}]


def settled(entry: dict[str, Any], options: list[str], picks: dict[str, Any]) -> str | None:
    """The one card a name means: the only one that fits, or the player's pick among those that do."""
    pick = picks.get(entry['text'])
    return options[0] if len(options) == 1 else pick if pick in options else None


def crowned(entries: list[dict[str, Any]], picks: dict[str, Any], library: dict[str, dict[str, Any]]) -> tuple[int, str] | None:
    """The line and number of the list's Leader: the first given by number, else the first a name settles."""
    single = [e for e in entries if e.get('copies') == 1]
    given = [(e['line'], e['number']) for e in single if 'number' in e]
    named = [(e['line'], settled(e, fitting(e, None, library), picks)) for e in single if 'options' in e]
    return next(((at, n) for at, n in [*given, *named] if n in library and library[n]['category'] == 'leader'), None)


def judged(entry: dict[str, Any], crown: tuple[int, str] | None, picks: dict[str, Any], library: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """What became of a line: the card it gives (number), the cards to pick from (options) or why it gives none (why)."""
    if 'why' in entry:
        return entry
    leader = crown[1] if crown else None
    mine = crown is not None and crown[0] == entry['line']
    options = [entry['number']] if 'number' in entry else fitting(entry, None if mine else leader, library)
    number = settled(entry, options, picks) if options else None
    kinds = {library[n]['category'] for n in options or entry['options'] if n in library}
    if not 0 < entry['copies'] <= MOST_COPIES:
        return dict(entry, why='No deck holds that many copies.' if entry['copies'] else 'The count is 0.')
    if number and number not in library:
        return dict(entry, why=number+' is not a known card number.')
    if kinds == {'leader'} and entry['copies'] != 1:
        return dict(entry, why='A deck has 1 Leader, not '+str(entry['copies'])+'.')
    if not mine and leader and (kinds == {'leader'} or ('options' in entry and entry['under'] == 'leader')):
        return dict(entry, why='This is a second Leader. Keep one.')
    if not options:
        return dict(entry, why='No card of this name has a color of your Leader.')
    return dict(entry, number=number, options=options)


def read(library: dict[str, dict[str, Any]], data: dict[str, Any]) -> dict[str, Any]:
    """A pasted list and the player's picks (a line's text -> card number) as a deck, with every line that is left out of it."""
    source, picks = data.get('list'), data.get('picks') or {}
    if not isinstance(source, str) or not isinstance(picks, dict):
        raise ValueError('Paste a deck list as text.')
    if len(source) > MOST_TEXT:
        raise ValueError('This is too long for a deck list.')
    entries = lines_of(source, names_of(library))
    crown = crowned(entries, picks, library)
    done = [judged(e, crown, picks, library) for e in entries]
    taken = [e for e in done if 'why' not in e and e['number'] and (not crown or e['line'] != crown[0])]
    cards = {n: sum(e['copies'] for e in taken if e['number'] == n) for n in dict.fromkeys(e['number'] for e in taken)}
    return dict(leader=crown[1] if crown else None, cards=[[n, q] for n, q in cards.items()], size=sum(cards.values()),
                missed=[{k: e[k] for k in ('line', 'text', 'why')} for e in done if 'why' in e],
                choices=[{k: e[k] for k in ('line', 'text', 'copies', 'options', 'number')} for e in done if 'why' not in e and len(e['options']) > 1])
