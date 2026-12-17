"""Card faces for the client: each card's face as assets/cards/<number>.jpg and a 300-wide thumbnail as
assets/cards/thumbs/<number>.jpg, taken from the art library the way its own card build chooses a face (a print
scan, a clean scan, a reviewed cleaned face, a kept face, else a face rebuilt here, else the stamped official image). The library's folder is
named in tools/faces_source.txt (or GRANDLINE_ART). A face is remade only when its chosen source changed.
"""

###############
# Imports and constants
###############

import hashlib
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image  # pyright: ignore[reportMissingImports]  # run by hand with Pillow; not a project dependency

ROOT = Path(__file__).resolve().parent.parent
CARD_FILE = ROOT / "engine" / "data" / "corpus" / "cards.json"
OUT = ROOT / "assets" / "cards"
THUMBS = OUT / "thumbs"
REPAIRED = OUT / "repaired"                                          # kind "repaired": stamped faces rebuilt here
MADE_FROM = OUT / "sources.json"                                     # number -> the source each face was made from
SOURCE_NOTE = Path(__file__).resolve().parent / "faces_source.txt"   # one line: the art library's folder
REVIEWED = Path(__file__).resolve().parent / "faces_reviewed.json"   # cleaned faces accepted here: number -> sha256
REPORT = Path("build") / "cards_report.json"                         # the library's last card build: number -> kind
CLEAN_LIST = Path("data") / "art" / "clean_sources.json"             # kind "clean": number -> {"file"}
KEPT_LIST = Path("data") / "art" / "kept_faces.json"                 # kind "kept": number -> {"file"}
CLEANED_DIR = Path("data") / "art_clean"                             # kind "cleaned": <number>.png, stamp painted out
FACES_DIR = Path("data") / "art" / "faces"                           # kind "stamped": the official image
PDF_IMG = Path("theme") / "research" / "art-sourcing" / "pdf" / "img"
PRINT_SCANS = {                                                       # kind "print-res": faces from the rules PDFs
    "ST01-001": PDF_IMG / "rule_m_p3_2_953x1293.png", "ST01-002": PDF_IMG / "rule_m_p4_1_953x1293.png",
    "ST01-005": PDF_IMG / "rule_o_p1_39_953x1293.png", "ST01-006": PDF_IMG / "rule_o_p1_41_953x1293.png",
    "ST01-011": PDF_IMG / "rule_o_p1_40_953x1293.png", "ST01-014": PDF_IMG / "rule_m_p5_1_953x1293.png",
    "ST01-017": PDF_IMG / "rule_m_p5_2_953x1293.png", "DON": Path("theme") / "source" / "don_card_front_868x1213.png",
}
KINDS = (".jpg", ".png", ".webp")                                     # formats of a stamped face, in order
FULL_HEIGHT = 1000                                                    # pixels: taller sources are scaled down
THUMB_WIDTH = 300                                                     # pixels: about one grid card at 2x
FULL_QUALITY, THUMB_QUALITY = 90, 84                                  # JPEG quality
WORKERS = 6                                                           # threads: leaves cores for the desktop

###############
# Functions
###############


def library() -> Path | None:
    """The art library's folder, from GRANDLINE_ART or the note beside this file."""
    named = os.environ.get("GRANDLINE_ART") or (SOURCE_NOTE.read_text().strip() if SOURCE_NOTE.exists() else "")
    return Path(named).expanduser() if named and (Path(named).expanduser() / REPORT).is_file() else None


def read(lib: Path, rel: Path) -> dict:
    """One of the library's JSON records ({} when it has none)."""
    return json.loads((lib / rel).read_text(encoding="utf-8")) if (lib / rel).is_file() else {}


def chosen(lib: Path, number: str, kind: str | None, clean: dict, kept: dict, ok: dict) -> tuple[str, Path | None]:
    """(kind, file) of the face the library ships for a card, or the cleaned face reviewed here over a stamped one."""
    official = [lib / FACES_DIR / f"{number}{k}" for k in KINDS]
    stamped = next((f for f in official if f.is_file()), None)
    picks = {"print-res": PRINT_SCANS.get(number), "clean": (clean.get(number) or {}).get("file"),
             "cleaned": CLEANED_DIR / f"{number}.png", "kept": (kept.get(number) or {}).get("file")}
    source = picks.get(kind) if kind else None
    pick = lib / source if source else None
    if kind and pick and pick.is_file():
        return kind, pick
    own = lib / CLEANED_DIR / f"{number}.png"
    if ok.get(number) and own.is_file() and hashlib.sha256(own.read_bytes()).hexdigest() == ok[number]:
        return "reviewed-here", own
    mended = REPAIRED / f"{number}.png"
    if mended.is_file():
        return "repaired", mended
    return ("stamped" if stamped else "missing"), stamped


def stamp(path: Path | None) -> str:
    """What identifies a source file's bytes cheaply: its path, size and modified time."""
    return f"{path}|{path.stat().st_size}|{int(path.stat().st_mtime)}" if path else ""


def flat(image: Image.Image) -> Image.Image:
    """The face on white (PNG faces have clear corners; the JPEG scans have white ones)."""
    rgba = image.convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")


def scaled(image: Image.Image, width: int, height: int) -> Image.Image:
    """The image at width x height (unchanged when it already is)."""
    return image if image.size == (width, height) else image.resize((width, height), Image.LANCZOS)


def make(number: str, src: Path | None, was: str | None) -> str:
    """Write a card's face and thumbnail unless both exist from this same source; "made", "kept" or "missing"."""
    full, thumb = OUT / f"{number}.jpg", THUMBS / f"{number}.jpg"
    if src is None and not full.exists():
        return "missing"
    if full.exists() and thumb.exists() and (src is None or was == stamp(src)):
        return "kept"
    face = flat(Image.open(src or full))                                # no library: the thumbnail of a face in git
    tall = min(face.height, FULL_HEIGHT)
    if src is not None:
        scaled(face, round(face.width * tall / face.height), tall).save(
            full, "JPEG", quality=FULL_QUALITY, optimize=True)
    scaled(face, THUMB_WIDTH, round(face.height * THUMB_WIDTH / face.width)).save(
        thumb, "JPEG", quality=THUMB_QUALITY, optimize=True)
    return "made"


###############
# Run
###############

LIB = library()
NUMBERS = sorted(c["number"] for c in json.loads(CARD_FILE.read_text(encoding="utf-8"))) + ["DON"]
SHIPPED = {**read(LIB, REPORT).get("faces", {}), "DON": "print-res"} if LIB else {}
CLEAN, KEPT = (read(LIB, CLEAN_LIST), read(LIB, KEPT_LIST)) if LIB else ({}, {})
OK = json.loads(REVIEWED.read_text(encoding="utf-8"))["reviewed"] if REVIEWED.exists() else {}
PICKS = {n: chosen(LIB, n, SHIPPED.get(n), CLEAN, KEPT, OK) if LIB else ("missing", None) for n in NUMBERS}
WAS = json.loads(MADE_FROM.read_text(encoding="utf-8")) if MADE_FROM.exists() else {}
THUMBS.mkdir(parents=True, exist_ok=True)
with ThreadPoolExecutor(max_workers=WORKERS) as POOL:
    DONE = dict(zip(NUMBERS, POOL.map(lambda n: make(n, PICKS[n][1], (WAS.get(n) or {}).get("stamp")), NUMBERS)))
NOW = {n: {"kind": PICKS[n][0], "stamp": stamp(PICKS[n][1])} if PICKS[n][1] else WAS.get(n) for n in NUMBERS}
MADE_FROM.write_text(json.dumps({n: v for n, v in NOW.items() if v}, indent=0), encoding="utf-8")
MISSING = [n for n, d in DONE.items() if d == "missing"]
STAMPED = sorted(n for n, v in NOW.items() if v and v["kind"] == "stamped")
SIZES = {d: sum(f.stat().st_size for f in d.glob("*.jpg")) // 2 ** 20 for d in (OUT, THUMBS)}
assert all((OUT / f"{n}.jpg").exists() == (THUMBS / f"{n}.jpg").exists() for n in NUMBERS), "face without thumbnail"
print(f"import_faces: library {LIB or 'none (set GRANDLINE_ART or tools/faces_source.txt)'}; {len(NUMBERS)} cards: "
      f"{sum(d == 'made' for d in DONE.values())} made, {sum(d == 'kept' for d in DONE.values())} kept, "
      f"{len(MISSING)} missing {MISSING[:12]}; by kind {dict(Counter(v['kind'] for v in NOW.values() if v))}; "
      f"{len(STAMPED)} still carry the SAMPLE stamp {STAMPED[:6]}; faces {SIZES[OUT]} MB, "
      f"thumbnails {SIZES[THUMBS]} MB")
