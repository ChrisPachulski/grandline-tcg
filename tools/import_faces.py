"""Card faces for the client: each card's official face as assets/cards/<number>.jpg and a 300-wide thumbnail as
assets/cards/thumbs/<number>.jpg, converted from the art folder named in tools/faces_source.txt (or GRANDLINE_ART).
Files already made are kept. Prints what it wrote and which cards of the card data still have no face.
"""

###############
# Imports and constants
###############

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CARD_FILE = ROOT / "engine" / "data" / "corpus" / "cards.json"
OUT = ROOT / "assets" / "cards"
THUMBS = OUT / "thumbs"
SOURCE_NOTE = Path(__file__).resolve().parent / "faces_source.txt"   # one line: the folder of official faces
KINDS = (".jpg", ".png", ".webp")                                     # source formats, in order of preference
FULL_HEIGHT = 1000                                                    # pixels: taller sources are scaled down
THUMB_WIDTH = 300                                                     # pixels: about one grid card at 2x
FULL_QUALITY, THUMB_QUALITY = 90, 84                                  # JPEG quality
WORKERS = 6                                                           # threads: leaves cores for the desktop

###############
# Functions
###############


def source_dir() -> Path | None:
    """The folder of official faces, from GRANDLINE_ART or the note beside this file."""
    named = os.environ.get("GRANDLINE_ART") or (SOURCE_NOTE.read_text().strip() if SOURCE_NOTE.exists() else "")
    return Path(named).expanduser() if named and Path(named).expanduser().is_dir() else None


def flat(image: Image.Image) -> Image.Image:
    """The face on white (official PNG faces have clear corners; the JPEG faces have white ones)."""
    rgba = image.convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")


def scaled(image: Image.Image, width: int, height: int) -> Image.Image:
    """The image at width x height (unchanged when it already is)."""
    return image if image.size == (width, height) else image.resize((width, height), Image.LANCZOS)


def make(number: str, src: Path | None) -> str:
    """Write the face and thumbnail a card lacks; says "made", "kept" or "missing"."""
    full, thumb = OUT / f"{number}.jpg", THUMBS / f"{number}.jpg"
    if full.exists() and thumb.exists():
        return "kept"
    found = next((src / f"{number}{k}" for k in KINDS if src and (src / f"{number}{k}").exists()), None)
    if not full.exists() and found is None:
        return "missing"
    face = flat(Image.open(full if full.exists() else found))
    if not full.exists():
        tall = min(face.height, FULL_HEIGHT)
        scaled(face, round(face.width * tall / face.height), tall).save(
            full, "JPEG", quality=FULL_QUALITY, optimize=True)
    if not thumb.exists():
        scaled(face, THUMB_WIDTH, round(face.height * THUMB_WIDTH / face.width)).save(
            thumb, "JPEG", quality=THUMB_QUALITY, optimize=True)
    return "made"


###############
# Run
###############

SRC = source_dir()
NUMBERS = sorted(c["number"] for c in json.loads(CARD_FILE.read_text(encoding="utf-8"))) + ["DON"]
THUMBS.mkdir(parents=True, exist_ok=True)
with ThreadPoolExecutor(max_workers=WORKERS) as POOL:
    DONE = dict(zip(NUMBERS, POOL.map(lambda n: make(n, SRC), NUMBERS)))
MISSING = [n for n, d in DONE.items() if d == "missing"]
SIZES = {d: sum(f.stat().st_size for f in d.glob("*.jpg")) // 2 ** 20 for d in (OUT, THUMBS)}
assert all((OUT / f"{n}.jpg").exists() == (THUMBS / f"{n}.jpg").exists() for n in NUMBERS), "a face without a thumbnail"
print(f"import_faces: source {SRC or 'none (set GRANDLINE_ART or tools/faces_source.txt)'}; {len(NUMBERS)} cards: "
      f"{sum(d == 'made' for d in DONE.values())} made, {sum(d == 'kept' for d in DONE.values())} kept, "
      f"{len(MISSING)} missing {MISSING[:12]}; faces {SIZES[OUT]} MB, thumbnails {SIZES[THUMBS]} MB")
