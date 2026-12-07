"""Card data and pictures for Grandline, fetched by each player from the official English card list into a local
folder git never tracks (data/ in the project, or GRANDLINE_DATA): cards.json, census.json and compiled_specs.json for
the engine; cards/<number>.jpg and cards/thumbs/<number>.jpg (300 wide) for the client. Polite by design: one request
at a time, a pause between requests, and it stops at the first 403, 429 or failed request (run it again later; what
was fetched is kept and not asked for again). Usage: python3 tools/fetch_cards.py [--sets ST-01,OP-01] [--no-images]
"""

###############
# Imports and constants
###############

import argparse
import html
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

SITE = "https://en.onepiece-cardgame.com"
LIST_URL = SITE + "/cardlist/"
IMAGE_URL = SITE + "/images/cardlist/card/{}.png"
PROJECT = Path(__file__).resolve().parents[1]
COMPILER_FILE = PROJECT / "engine" / "cards" / "effects" / "compiler.py"
USER_AGENT = "grandline-card-fetch/1 (one player's local copy; one request at a time)"
MIN_DELAY = 1.0                                                     # seconds between two requests, never less
THUMB_WIDTH = 300                                                   # px, the grids' copy
KEYWORDS = ("Rush", "Blocker", "Double Attack", "Banish", "Unblockable")
CATEGORIES = {"LEADER": "Leader", "CHARACTER": "Character", "EVENT": "Event", "STAGE": "Stage"}
NUMBER = re.compile(r"^([A-Z]+)(\d*)-(\d{3})$")


###############
# Requests: one at a time, stop on refusal
###############


def fetch(url: str, delay: float) -> bytes:
    """GET url after a pause; any refusal or failure raises SystemExit with the reason (no retry)."""
    time.sleep(delay)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as err:
        hint = "the site asks us to slow down or stop" if err.code in (403, 429) else "the site answered with an error"
        wait = err.headers.get("Retry-After") if err.headers else None
        raise SystemExit(f"fetch_cards: stopped at {url}: HTTP {err.code} ({hint}){f'; Retry-After {wait}' if wait else ''}. "
                         "Everything fetched so far is kept; run it again later.") from err
    except (urllib.error.URLError, TimeoutError) as err:
        raise SystemExit(f"fetch_cards: stopped at {url}: {err}. Everything fetched so far is kept; run it again later.") from err


###############
# Parsing the card list
###############


def clean(fragment: str) -> str:
    """HTML fragment -> plain text: <br> as a newline, HTML tags dropped (an attribute such as <Slash> is text, kept),
    entities decoded, fullwidth angle brackets as ASCII, edges trimmed."""
    text = re.sub(r"<br\s*/?>", "\n", fragment)
    text = html.unescape(re.sub(r"</?[a-z][a-z0-9]*(?:\s[^>]*)?/?>", "", text))
    text = text.replace(chr(0xFF1C), "<").replace(chr(0xFF1E), ">")
    return "\n".join(line.strip() for line in text.strip().split("\n"))


def effect_lines(text: str | None) -> str | None:
    """Effect text with one ability per line: a [tag] glued to the end of the line before it starts a new line."""
    return None if text in (None, "", "-") else re.sub(r"(?<=[.)])(?=\[)", "\n", text)


def series_list(page: str) -> list[dict]:
    """The series menu of the card list: [{id, code, label}], code the bracketed set code (P or OTHER without one)."""
    out = []
    for sid, label in re.findall(r'<option value="(\d{6})"[^>]*>([^<]*)', page):
        text = re.sub(r"\s+", " ", clean(html.unescape(label)))
        found = re.findall(r"\[([^\]]+)\]", text)
        code = found[-1] if found else ("P" if "Promotion" in text else "OTHER")
        out.append({"id": sid, "code": code, "label": text})
    return list({s["id"]: s for s in out}.values())


def part(block: str, cls: str) -> str | None:
    """The text after the <h3> heading of a card's <div class=cls>, or None when the card has no such field."""
    found = re.search(rf'<div class="{cls}">(.*?)</div>', block, re.S)
    return clean(re.sub(r"<h3>.*?</h3>", "", found.group(1), flags=re.S)) if found else None


def number_or_none(value: str | None) -> int | None:
    """A printed number, or None for '-' or a missing field."""
    return int(value) if value and value.strip().lstrip("+").isdigit() else None


def split_slash(value: str | None) -> list[str]:
    """'Red/Green' -> ['Red', 'Green']; '-' or nothing -> []."""
    return [v.strip() for v in (value or "").split("/") if v.strip() and v.strip() != "-"]


def keywords_of(effect: str | None) -> list[str]:
    """Printed keywords: a keyword tag in the run of [tags] that opens a line of the effect text."""
    out: list[str] = []
    for line in (effect or "").split("\n"):
        for tag in re.finditer(r"\[([^\]]+)\]", line):
            if not re.fullmatch(r"(\[[^\]]+\]\s*)*", line[:tag.start()]):
                break
            if tag.group(1) in KEYWORDS and tag.group(1) not in out:
                out.append(tag.group(1))
    return out


def set_of(number: str) -> str:
    """Card number -> its set code as the engine writes it: OP01-001 -> OP-01, P-001 -> P."""
    letters, digits, _ = NUMBER.match(number).groups()
    return f"{letters}-{digits}" if digits else letters


def chosen(series: list[dict], wanted: set[str]) -> list[dict]:
    """The series to fetch: all when wanted is empty, else those whose code (or one part of OP15-EB04) is wanted."""
    def codes(code: str) -> set[str]:
        """'OP15-EB04' -> {'OP15EB04', 'OP15', 'EB04'}; 'ST-01' -> {'ST01', 'ST', '01'}."""
        return {code.upper().replace("-", "")} | set(code.upper().split("-"))
    return [s for s in series if not wanted or (wanted & codes(s["code"]))]


def notes_of(block: str) -> list[str]:
    """The card's Remarks (the official list marks a banned card there), one entry per line."""
    found = re.search(r'<div class="getInfo remarks">(.*?)</div>', block, re.S)
    return [n for n in clean(re.sub(r"<h3>.*?</h3>", "", found.group(1), flags=re.S)).split("\n") if n] if found else []


def card_row(number: str, block: str) -> dict:
    """One base printing of the card list -> the engine's card row."""
    info = re.search(r'<div class="infoCol">\s*<span>([^<]*)</span>\s*\|\s*<span>([^<]*)</span>\s*\|\s*<span>([^<]*)</span>',
                     block)
    category = CATEGORIES[info.group(3).strip().upper()]
    life_or_cost = re.search(r'<div class="cost"><h3>([^<]*)</h3>([^<]*)</div>', block)
    is_life = bool(life_or_cost) and life_or_cost.group(1).strip().lower() == "life"
    attribute = re.search(r'<div class="attribute">(.*?)<div class="power">', block, re.S)
    effect, trigger = effect_lines(part(block, "text")), part(block, "trigger")
    return {"number": number, "name": clean(re.search(r'<div class="cardName">(.*?)</div>', block, re.S).group(1)),
            "category": category, "colors": split_slash(part(block, "color")),
            "cost": None if is_life or not life_or_cost else number_or_none(life_or_cost.group(2)) or 0,
            "life": number_or_none(life_or_cost.group(2)) if is_life else None,
            "power": number_or_none(part(block, "power")) or (0 if category == "Character" else None), "counter": number_or_none(part(block, "counter")),
            "attributes": [a for t in re.findall(r"<i>(.*?)</i>", attribute.group(1) if attribute else "", re.S)
                           for a in split_slash(clean(t))],
            "types": split_slash(part(block, "feature")), "effect": effect,
            "trigger": None if trigger in (None, "", "-") else trigger, "keywords": keywords_of(effect),
            "notes": notes_of(block), "banned_note": any("banned" in n.lower() for n in notes_of(block)),
            "rarity": info.group(2).strip(), "set": set_of(number),
            "block": part(block, "block") if part(block, "block") not in (None, "", "-") else None}


def card_rows(page: str) -> dict[str, dict]:
    """Every base printing on a series page (parallel art, ids with _p, is skipped): number -> row."""
    return {cid: card_row(cid, block)
            for cid, block in re.findall(r'<dl class="modalCol" id="([^"]+)">(.*?)</dl>', page, re.S)
            if "_" not in cid and NUMBER.match(cid)}


###############
# Files
###############


def write_json(path: Path, value: object) -> None:
    """Write JSON through a temp sibling, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, empty: object) -> object:
    """A JSON file's value, or empty when there is no file yet."""
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else empty


def save_picture(png: bytes, face: Path, thumb: Path) -> None:
    """The site's PNG as a JPEG face and a THUMB_WIDTH-wide JPEG thumbnail (Pillow if present, else macOS sips)."""
    face.parent.mkdir(parents=True, exist_ok=True)
    thumb.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "face.png"
        source.write_bytes(png)
        if importlib.util.find_spec("PIL"):
            from PIL import Image
            with Image.open(source) as img:
                rgb = img.convert("RGB")
                rgb.save(face, "JPEG", quality=90)
                rgb.resize((THUMB_WIDTH, round(rgb.height * THUMB_WIDTH / rgb.width)), Image.LANCZOS).save(
                    thumb, "JPEG", quality=85)
        elif shutil.which("sips"):
            subprocess.run(["sips", "-s", "format", "jpeg", str(source), "--out", str(face)], check=True,
                           capture_output=True)
            subprocess.run(["sips", "-s", "format", "jpeg", "--resampleWidth", str(THUMB_WIDTH), str(source), "--out",
                            str(thumb)], check=True, capture_output=True)
        else:
            raise SystemExit("fetch_cards: needs Pillow (pip install pillow) or macOS sips to store pictures as JPEG; "
                             "or run with --no-images")


def build_rules_data(data: Path) -> str:
    """census.json and compiled_specs.json from data/cards.json through the engine's compiler; a one-line summary."""
    found = importlib.util.spec_from_file_location("grandline_compiler", COMPILER_FILE)
    compiler = importlib.util.module_from_spec(found)
    found.loader.exec_module(compiler)
    census, specs = compiler.build_census(compiler.load_cards(data / "cards.json"))
    write_json(data / "census.json", census)
    write_json(data / "compiled_specs.json", specs)
    return f"census of {census['cards']} cards, {len(specs)} compiled records"


###############
# Run
###############

PARSER = argparse.ArgumentParser(description="Fetch card data and pictures from the official card list.")
PARSER.add_argument("--sets", default="", help="comma-separated set codes (ST-01,OP-05,P); default every series")
PARSER.add_argument("--no-images", action="store_true", help="card data only, no pictures")
PARSER.add_argument("--delay", type=float, default=2.0, help=f"seconds between requests (at least {MIN_DELAY})")
PARSER.add_argument("--data", default=os.environ.get("GRANDLINE_DATA") or str(PROJECT / "data"), help="data folder")
PARSER.add_argument("--list", action="store_true", help="print the series of the card list and stop")
ARGS = PARSER.parse_args()
DELAY = max(MIN_DELAY, ARGS.delay)
DATA = Path(ARGS.data).expanduser().resolve()
CARDS_FILE, STATE_FILE = DATA / "cards.json", DATA / "fetch.json"
WANTED = {s.strip().upper().replace("-", "") for s in ARGS.sets.split(",") if s.strip()}

SERIES = series_list(fetch(LIST_URL, 0).decode("utf-8"))
if not SERIES:
    raise SystemExit("fetch_cards: the card list page has no series menu (the site changed?); nothing written")
if ARGS.list:
    print("\n".join(f"{s['code']:<12} {s['label']}" for s in SERIES))
    raise SystemExit(0)
CHOSEN = chosen(SERIES, WANTED)
if WANTED and not CHOSEN:
    raise SystemExit(f"fetch_cards: no series matches {ARGS.sets}; --list shows the codes")
print(f"fetch_cards: {len(CHOSEN)} of {len(SERIES)} series into {DATA} ({DELAY:g} s between requests)", flush=True)

ROWS = {r["number"]: r for r in read_json(CARDS_FILE, [])}
STATE = read_json(STATE_FILE, {"series": {}})
FETCHED: list[str] = []
for s in CHOSEN:
    page = fetch(f"{LIST_URL}?series={s['id']}", DELAY).decode("utf-8")
    rows = card_rows(page)
    if not rows:
        raise SystemExit(f"fetch_cards: series {s['code']} lists no cards (the page layout changed?); stopped")
    own = {n: r for n, r in rows.items() if n not in ROWS or set_of(n).replace("-", "") in s["code"].replace("-", "")}
    ROWS.update(own)
    FETCHED += sorted(rows)
    STATE["series"][s["code"]] = time.strftime("%Y-%m-%d")
    STATE["complete"] = {x["code"] for x in SERIES} <= set(STATE["series"])
    write_json(CARDS_FILE, sorted(ROWS.values(), key=lambda r: r["number"]))
    write_json(STATE_FILE, STATE)
    print(f"  {s['code']:<12} {len(rows)} cards", flush=True)

print(f"fetch_cards: {len(ROWS)} cards in {CARDS_FILE.name}; every series fetched: {STATE['complete']}", flush=True)
print(f"fetch_cards: {build_rules_data(DATA)}", flush=True)

PICTURES = [] if ARGS.no_images else [n for n in sorted(set(FETCHED)) if not (DATA / "cards" / f"{n}.jpg").is_file()]
print(f"fetch_cards: {len(PICTURES)} pictures to fetch", flush=True)
for i, n in enumerate(PICTURES, 1):
    save_picture(fetch(IMAGE_URL.format(n), DELAY), DATA / "cards" / f"{n}.jpg", DATA / "cards" / "thumbs" / f"{n}.jpg")
    if i % 25 == 0 or i == len(PICTURES):
        print(f"  pictures {i}/{len(PICTURES)}", flush=True)
print("fetch_cards: done" + ("" if STATE["complete"] else "; the engine starts once every series is fetched "
                             "(run without --sets)"))
