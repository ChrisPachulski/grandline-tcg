"""Grandline's official English card reader, isolated from the former installer.

The normalization and printing merge come from the owner's data/corpus/fetch_corpus.py.
Only public card records, corrections and restriction data are read. Never install application files.
"""
import html
import re
import time
import unicodedata
import urllib.request
from datetime import datetime
from urllib.parse import urljoin

if __package__:
    from . import operations
else:
    import operations

OFFICIAL = "https://en.onepiece-cardgame.com"

CATEGORIES = {"LEADER": "Leader", "CHARACTER": "Character", "EVENT": "Event", "STAGE": "Stage"}
KEYWORDS = ("Rush", "Blocker", "Double Attack", "Banish", "Unblockable")
KIND_ORDER = ("base", "reprint", "parallel", "other")
CARD_FIELDS = ("name", "category", "colors", "cost", "life", "power", "counter", "attributes", "types", "effect",
               "trigger")
CARD_META = ("rarity", "block", "blocks", "banned_note", "notes", "notes_links", "image_official")
PRINT_FIELDS = ("kind", "rarity", "block", "series", "card_sets", "image_official")

NUMBER_RE = re.compile(r"(?:[A-Z]{1,3}\d{2}|P)-\d{3}")
DATE_RE = re.compile(r"[A-Z][a-z]+ \d{1,2}, \d{4}")
CIRCLED = {chr(c) for start in (0x2460, 0x2780) for c in range(start, start + 9)}  # rest-DON!! costs, two styles

ERRATA_PAGE = "/rules/errata_card/"
# the 2022 "up to" announcements state a general reading; the errata page has the text of each card they correct
GENERAL_NOTICES = ("/rules/announcements/op01.php", "/rules/announcements/st01-04.php")

OVERRIDES = {
    "ST11-005": {"types": ["Music", "FILM"]},                # home page prints the Japanese word for Music
    # the card list still prints the text corrected on 2026-12-18 (/news/notice_op18.html)
    "OP18-005": {"effect": "[Your Turn] This Character gains +1000 power for each of your [Kung Fu Jugon]."},
    # corrected on 2026-05-29 (/news/notice-op16.html)
    "OP16-081": {"effect": (
        "[Activate: Main] You may rest this Character: If there is a Character with a cost of 8 or "
        "more, give up to 1 of your opponent's Characters −2000 power during this turn.")},
    # corrected on 2024-08-16 (/rules/errata_card/)
    "ST14-014": {"effect": (
        "[Counter] If there is a Character with a cost of 8 or more, up to 1 of your Leader or "
        "Character cards gains +3000 power during this battle.")},
    # corrected on 2025-12-19 (/topics/notice-op14-009.php)
    "OP14-009": {"types": ["Supernovas", "Heart Pirates"]},
    # corrected on 2024-12-06 (/rules/errata_card/)
    "OP06-034": {"types": ["Merfolk"]},
    # corrected on 2024-12-13 (/rules/errata_card/)
    "OP09-058": {"effect": (
        "[Main] Your opponent chooses 1 of their Character with a cost of 6 or less and return to the "
        "owner's hand.")},
    # corrected on 2023-12-08 (/rules/errata_card/)
    "OP05-032": {"effect": (
        "[End of Your Turn] ①: Set this Character as active.\n"
        "[Once Per Turn] If this Character would be K.O.'d, you may rest 1 of your Characters with a "
        "cost of 3 or more other than [Pica] instead.")},
    # corrected on 2023-02-17 (/rules/errata_card/)
    "OP01-047": {"effect": (
        "[Blocker] (After your opponent declares an attack, you may rest this card to make it the new "
        "target of the attack.)\n"
        "[On Play] You may return 1 of your Characters to the owner's hand: Play up to 1 Character "
        "card with a cost of 3 or less from your hand.")},
    # corrected on 2022-09-16 (/rules/errata_card/)
    "ST04-001": {"effect": (
        "[Activate: Main] [Once Per Turn] DON!! −7 (You may return the specified number of DON!! "
        "cards from your field to your DON!! deck.): Trash up to 1 of your opponent's cards from the "
        "top of their Life cards.")},
}

ATTRIBUTE_WORDS = ("Slash", "Strike", "Ranged", "Special", "Wisdom")
# an HTML tag, except an attribute word the site prints raw ("by <Slash> attribute cards", OP03-032)
HTML_TAG = re.compile(rf"<(?!(?:{'|'.join(ATTRIBUTE_WORDS)})>)[^>]+>")
# a header tag glued to the ability before it ("... Characters.[On Your Opponent's Attack]", EB01-002)
GLUED_TAG = re.compile(r"(?<=[.)])(?=\[)")
WIDE_BRACKETS = {0xFF1C: "<", 0xFF1E: ">"}                   # full-width brackets (OP01-024, OP11-005)
DASH_ZERO = {"Event": "cost", "Character": "power"}          # printed "-" is 0 (OP02-068 cost, OP01-006 power)

def field(block: str, cls: str) -> str | None:
    """Inner text of <div class="cls"> after its <h3> label (tags stripped before unescaping), '-'/empty -> None."""
    m = re.search(rf'<div class="{cls}">(?:<h3>.*?</h3>)?(.*?)</div>', block, re.S)
    if not m:
        return None
    value = m.group(1)
    if cls == "getInfo":
        value = value.split('<div class="getInfoBtnCol">', 1)[0]
    text = HTML_TAG.sub("", re.sub(r"<br\s*/?>", "\n", value))
    text = html.unescape(text).translate(WIDE_BRACKETS).strip()
    return None if text in ("", "-") else text


def unglue(text: str | None) -> str | None:
    """Card text with a header tag glued to the previous ability moved to its own line."""
    return GLUED_TAG.sub("\n", text) if text else text


def to_int(text: str | None) -> int | None:
    """'5000' -> 5000, None/'-' -> None."""
    return int(text) if text and text.strip().lstrip("+").isdigit() else None


def split(text: str | None) -> list[str]:
    """'Red/Green' -> ['Red', 'Green'], None -> []."""
    return [t.strip() for t in (text or "").split("/") if t.strip()]


def keywords(effect: str | None) -> list[str]:
    """Keywords the card has unconditionally: an effect line that opens with [Keyword]."""
    lines = (effect or "").split("\n")
    return [k for k in KEYWORDS if any(line.strip().startswith(f"[{k}]") for line in lines)]


def set_code(number: str) -> str:
    """'OP01-001' -> 'OP-01', 'PRB01-001' -> 'PRB-01', 'P-001' -> 'P'."""
    prefix = number.split("-")[0]
    m = re.fullmatch(r"([A-Z]+)(\d+)", prefix)
    return f"{m.group(1)}-{m.group(2)}" if m else prefix


def kind(pid: str) -> str:
    """'OP01-001' base, 'OP01-001_p1' parallel, 'ST23-004_r1' reprint."""
    return "base" if "_" not in pid else {"p": "parallel", "r": "reprint"}.get(pid.split("_")[1][:1], "other")


def printing_key(pid: str) -> tuple[int, int, str]:
    """Printing order: kind (base, reprint, parallel, other), then the suffix as a number (_p2 before _p10)."""
    digits = re.sub(r"\D", "", pid.split("_", 1)[1]) if "_" in pid else ""
    return KIND_ORDER.index(kind(pid)), int(digits) if digits else 0, pid


def parse_block(pid: str, block: str) -> dict:
    """One printing record from a <dl class="modalCol"> block; the DASH_ZERO field of its category is never None."""
    info = re.findall(r"<span>(.*?)</span>", re.search(r'<div class="infoCol">(.*?)</div>', block, re.S).group(1))
    cost = re.search(r'<div class="cost"><h3>(\w+)</h3>(.*?)</div>', block, re.S)
    attr = re.search(r'<div class="attribute">(.*?)</div>', block, re.S)
    image = re.search(r'data-src="\.\./(images/cardlist/card/[^"?]+)', block)
    notes = re.search(r'<div class="getInfo remarks"><h3>.*?</h3>(.*?)</div>', block, re.S)
    rec = {
        "id": pid,
        "kind": kind(pid),
        "number": html.unescape(info[0]).strip(),
        "rarity": html.unescape(info[1]).strip(),
        "category": CATEGORIES.get(html.unescape(info[2]).strip().upper(), html.unescape(info[2]).strip()),
        "name": html.unescape(re.search(r'<div class="cardName">(.*?)</div>', block, re.S).group(1)).strip(),
        "cost": to_int(cost.group(2)) if cost and cost.group(1) == "Cost" else None,
        "life": to_int(cost.group(2)) if cost and cost.group(1) == "Life" else None,
        "attributes": split("/".join(html.unescape(a) for a in re.findall(r"<i>(.*?)</i>", attr.group(1))))
                      if attr else [],
        "power": to_int(field(block, "power")),
        "counter": to_int(field(block, "counter")),
        "colors": split(field(block, "color")),
        "block": field(block, "block"),
        "types": split(field(block, "feature")),
        "effect": unglue(field(block, "text")),
        "trigger": unglue(field(block, "trigger")),
        "card_sets": field(block, "getInfo"),
        "notes": [html.unescape(t).strip() for t in re.findall(r"<a [^>]*>(.*?)</a>", notes.group(1))]
                 or [re.sub(r"<[^>]+>", "", html.unescape(notes.group(1))).strip()] if notes else [],
        "notes_links": re.findall(r"href='([^']+)'", notes.group(1)) if notes else [],
        "image_official": f"{OFFICIAL}/{image.group(1)}" if image else None,
    }
    zero = DASH_ZERO.get(rec["category"])
    return (rec | {zero: 0}) if zero and rec[zero] is None else rec


def page_blocks(page: str) -> list[tuple[str, str]]:
    """(printing id, block html) for every printing on one series page; asserts the page's 'N results' count."""
    blocks = re.findall(r'<dl class="modalCol" id="([^"]+)">(.*?)</dl>', page, re.S)
    if [n for n,_ in blocks]!=operations.printing_ids(page):
        raise ValueError('Not every listed card could be parsed.')
    return blocks


def parse_page(page: str) -> list[dict]:
    """Every printing on one series page."""
    return [parse_block(pid, block) for pid, block in page_blocks(page)]


def norm(code: str) -> str:
    """'OP-01' / 'OP01' -> 'OP01', 'OP14-EB04' -> 'OP14EB04'."""
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def is_home(number: str, series_code: str) -> bool:
    """True when a series page is the card number's own set ('EB04-...' lives in 'OP14-EB04' / 'OP15-EB04')."""
    prefix = number.split("-")[0]
    return series_code == "Promotion card" if prefix == "P" else prefix in norm(series_code)


def merge_cards(series: list[dict], pages: dict[str, str]) -> tuple[list[dict], list[str]]:
    """One record per card number with every printing; text from the home base printing; returns (cards, conflicts)."""
    prints: dict[str, dict] = {}
    for s in series:
        for p in parse_page(pages[s["id"]]):
            if p["id"].split("_")[0] != p["number"]:
                raise ValueError("Inconsistent printing number "+p["id"])
            prints.setdefault(p["id"], {**p, "series": []})["series"].append(s["code"])
    by_number: dict[str, list[dict]] = {}
    for p in prints.values():
        by_number.setdefault(p["number"], []).append(p)
    cards, conflicts = [], []
    for number, ps in sorted(by_number.items()):
        ps.sort(key=lambda p: printing_key(p["id"]))
        home = next((p for p in ps if p["kind"] == "base" and any(is_home(number, s) for s in p["series"])), ps[0])
        conflicts += [f"{p['id']} ({'/'.join(p['series'])}) {k}: home {home[k]!r} vs {p[k]!r}"
                      for p in ps if p is not home for k in CARD_FIELDS if p[k] != home[k]]
        card = {"number": number, **{k: home[k] for k in CARD_FIELDS}, **OVERRIDES.get(number, {}),
                "keywords": keywords(home["effect"]), "rarity": home["rarity"], "set": set_code(number),
                "block": home["block"], "blocks": sorted({p["block"] for p in ps if p["block"]}),
                "banned_note": any("Banned" in n for p in ps for n in p["notes"]),
                "notes": sorted({n for p in ps for n in p["notes"]}),
                "notes_links": sorted({u for p in ps for u in p["notes_links"]}),
                "image_official": home["image_official"],
                "printings": [{k: p[k] for k in ("id", "kind", "rarity", "block", "series", "card_sets",
                                                 "image_official")} for p in ps]}
        cards.append(card)
    return cards, conflicts


def iso_date(text: str) -> str:
    """'October 12, 2026' -> '2026-10-12'."""
    return datetime.strptime(re.sub(r"\s+", " ", text.strip()), "%B %d, %Y").date().isoformat()


def main_column(page: str) -> str:
    """The page's <main> column (the part a ban-list change edits); raises when absent."""
    m = re.search(r'<main class="mainCol">(.*?)</main>', page, re.S)
    if not m:
        raise ValueError("no <main class=\"mainCol\"> column")
    return m.group(1)


def listed_cards(fragment: str) -> list[list[str]]:
    """[[number, name]] of the card links in an HTML fragment, in order; a card number outside a link raises."""
    found = [[n, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", name))).strip()]
             for n, name in re.findall(r"<a [^>]*>\s*((?:[A-Z]{1,3}\d{2}|P)-\d{3})\s+(.*?)</a>", fragment, re.S)]
    text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r'href="[^"]*"', "", fragment)))
    if sorted(NUMBER_RE.findall(text)) != sorted(n for n, _ in found):
        raise ValueError(f"card numbers outside links: {sorted(set(NUMBER_RE.findall(text)) - {n for n, _ in found})}")
    return found


def parse_bans(page: str) -> dict:
    """The list in force on news/restriction.html: dates, banned, restricted, banned_pairs, in page order."""
    body = main_column(page)
    effective = re.search(r"<h3>Banned/Restricted Cards effective from\s*(\w+ \d{1,2}, \d{4})\s*</h3>", body)
    announced = re.search(r"<h4>Announced (?:at|on)\s*(\w+ \d{1,2}, \d{4})\s*</h4>", body)
    active = body.split("<h3>Cards with Active Restrictions</h3>", 1)
    if not effective or not announced or len(active) != 2:
        raise ValueError("no effective date, announcement date or 'Cards with Active Restrictions' section")
    active_part = active[1].split('data-type="component-opcg-buttons"', 1)[0]
    parts = re.split(r"<h4>(.*?)</h4>", active_part)
    sections = {re.sub(r"<[^>]+>", "", t).strip(): c for t, c in zip(parts[1::2], parts[2::2])}
    if set(sections) != {"Banned Cards", "Restricted Cards", "Banned Pair Cards"}:
        raise ValueError(f"sections {sorted(sections)}")
    pairs = [listed_cards(ul) for ul in re.findall(r"<ul>(.*?)</ul>", sections["Banned Pair Cards"], re.S)]
    if any(len(p) != 2 for p in pairs) or sum(map(len, pairs)) != len(listed_cards(sections["Banned Pair Cards"])):
        raise ValueError("a banned pair list without exactly two cards")
    banned = listed_cards(sections["Banned Cards"])
    if not banned and "There are currently no cards in this category" not in sections["Banned Cards"]:
        raise ValueError("banned section neither lists cards nor says it is empty")
    restricted = listed_cards(sections["Restricted Cards"])
    if not restricted and "There are currently no cards in this category" not in sections["Restricted Cards"]:
        raise ValueError("restricted section neither lists cards nor says it is empty")
    return {"effective": iso_date(effective.group(1)), "announced": iso_date(announced.group(1)),
            "banned": banned, "restricted": restricted,
            "banned_pairs": [[a[0], b[0]] for a, b in pairs]}



def correction_links(page: str) -> list[str]:
    """Paths of the errata page and every correction notice the rules page links, in page order."""
    links = re.findall(r'<a [^>]*?href="([^"]+)"[^>]*>(.*?)</a>', page, re.S)
    found = [urljoin(f"{OFFICIAL}/rules/", href) for href, label in links if "errata" in label.lower()]
    paths = list(dict.fromkeys(url.removeprefix(OFFICIAL) for url in found))
    if ERRATA_PAGE not in paths or any(not p.startswith("/") for p in paths):
        raise ValueError("The rules page does not link the errata page as expected.")
    return [p for p in paths if p not in GENERAL_NOTICES]


def text_blocks(page: str) -> list[str]:
    """The text of each block (paragraph, heading, list item, cell) of the main column; <br> is a line break."""
    body = re.sub(r"<!--.*?-->", "", main_column(page), flags=re.S).split('<div class="pageFooterCol">', 1)[0]
    body = re.sub(r"<br[^>]*>", "\n", re.sub(r"\s+", " ", body))
    body = HTML_TAG.sub("", re.sub(r"</?(?:p|div|d[ltd]|h\d|li|ul|section)\b[^>]*>", "\f", body))
    blocks = [html.unescape(b).translate(WIDE_BRACKETS) for b in body.split("\f")]
    return ["\n".join(line.strip() for line in b.split("\n") if line.strip()) for b in blocks if b.strip()]


def parse_corrections(page: str, path: str) -> list[dict]:
    """Every corrected card on the errata page or a notice: number, date, path and the "After" wording."""
    blocks = text_blocks(page)
    number = date = None
    found = []
    for block, following in zip(blocks, [*blocks[1:], ""]):
        day = DATE_RE.match(block)
        head = NUMBER_RE.match(block[day.end():].strip() if day else block)
        date = iso_date(day.group()) if day else date
        if head:
            number = head.group()
        elif day:
            number = None
        if re.fullmatch(r"After:?", block):
            if not number or not date or not following:
                raise ValueError(f"A correction without its card, date or wording on {path}")
            found.append({"number": number, "date": date, "path": path, "after": following})
    if not found:
        raise ValueError(f"No corrected card could be read on {path}")
    return found


def plain(text: str | None) -> str:
    """Letters, digits and signs of a card text, without reminders in brackets: what two wordings are compared on."""
    text = re.sub(r"\([^()]*\)", "", text or "")
    text = "".join(f"You may rest {unicodedata.digit(c)} of your DON!! cards" if c in CIRCLED else c for c in text)
    return re.sub(r"[^a-z0-9+-]", "", re.sub("[−–－]", "-", text).lower())


def agrees(card: dict, after: str) -> bool:
    """True when a card record already has a corrected name, type line or text (whole, or the sentences quoted)."""
    if not re.search(r"[\[.]", after.replace(card["name"], "")):
        return after == card["name"] or split(after) == card["types"]
    stored = [plain(card["effect"]), plain(card["trigger"])]
    return all(any(plain(line) in text for text in stored) for line in after.split("\n"))


def outstanding(corrections: list[dict], cards: dict[str, dict]) -> dict[str, list[dict]]:
    """Corrections the card records do not have, by number; a later correction of a card replaces its earlier ones."""
    latest = {n: max(c["date"] for c in corrections if c["number"] == n) for n in {c["number"] for c in corrections}}
    missing: dict[str, list[dict]] = {}
    for c in sorted(corrections, key=lambda c: c["number"]):
        if c["date"] == latest[c["number"]] and c["number"] in cards and not agrees(cards[c["number"]], c["after"]):
            missing.setdefault(c["number"], []).append({k: c[k] for k in ("date", "path", "after")})
    return missing


def page_name(path: str) -> str:
    """The file a correction page is kept in: '/news/notice_op18.html' -> 'correction-news-notice-op18-html'."""
    return "correction-" + re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")


def collect(folder, offline=False):
    """Read every series, the ban page and the corrections in order. Stop at a refusal or incomplete data."""
    def fetch(name, path):
        target=folder/(name+'.html')
        if offline:
            return target.read_text(encoding='utf-8')
        if target.exists():
            raise ValueError('Fetch needs a new staging directory.')
        if name!='index':
            time.sleep(1.05)
        req=urllib.request.Request(OFFICIAL+path,headers={'User-Agent':'Grandline/0.3 private card library (one reader)'})
        with urllib.request.urlopen(req,timeout=30) as reply:
            raw=reply.read(33554433)
            if len(raw)>33554432:
                raise ValueError('Unexpected response size')
        target.write_bytes(raw)
        return raw.decode('utf-8')
    page=fetch('index','/cardlist/')
    index=operations.series_index(page)
    if len(index)<2 or len(set(index.values()))!=len(index):
        raise ValueError('Incomplete index')
    series=[dict(id=sid,code=label) for label,sid in index.items()]
    pages={}
    for row in series:
        sid=row['id']
        contents=fetch(sid,'/cardlist/?series='+sid)
        operations.printing_ids(contents)
        pages[sid]=contents
    ban_page=fetch('restrictions','/news/restriction.html')
    corrections=[c for path in correction_links(fetch('rules','/rules/'))
                 for c in parse_corrections(fetch(page_name(path),path),path)]
    cards,conflicts=merge_cards(series,pages)
    if any(not NUMBER_RE.fullmatch(c['number']) or not c['colors'] or c['category'] not in CATEGORIES.values()
           or not c['name'] for c in cards):
        raise ValueError('Unexpected card fields. Review source before continuing.')
    return cards,conflicts,parse_bans(ban_page),corrections
