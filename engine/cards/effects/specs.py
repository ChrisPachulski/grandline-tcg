"""The one effect spec loader (D38, grandline_program 4.9) for the engine (server/engine2/core.py) and the card build.
load_specs() -> {card number: the record the engine plays}: compiled_specs.json, then pilot_specs.json, then every
agent/*.json except batches.json in name order, a later record replacing an earlier one, except that a record whose
text_hash differs from its card's text_hash in census.json is skipped (the printed text changed since it was written).
So a fresh compiled record wins over a stale pilot or agent record, and a card with only stale records has no spec and
is held back. stale_records() lists every skipped record; load() gives both from one read. Pure: no write, no import
of other project code; each call reads the files. Import it by path (importlib) or with cards/effects on sys.path.
"""

###############
# Imports and constants
###############

import json
import os
from pathlib import Path

SPEC_DIR = Path(__file__).resolve().parent  # OP/cards/effects
AGENT_DIR = SPEC_DIR / "agent"              # one file per translate batch (contract 4.9)
# the fetched card data (tools/fetch_cards.py), as core.DATA_DIR: data/ in the project, or GRANDLINE_DATA
DATA_DIR = Path(os.environ.get("GRANDLINE_DATA") or SPEC_DIR.parents[2] / "data")
CENSUS_FILE = DATA_DIR / "census.json"            # per_card text_hash: the census's current hash of every card
COMPILED_FILE = DATA_DIR / "compiled_specs.json"  # built from the fetched card text
PILOT_FILE = SPEC_DIR / "pilot_specs.json"
BATCH_LIST = "batches.json"  # agent/batches.json lists the batches; it holds no records

###############
# Loading
###############


def spec_files(agent_dir: Path = AGENT_DIR) -> tuple[Path, ...]:
    """Compiled, pilot, then every agent/*.json except batches.json in name order (the load order)."""
    return (COMPILED_FILE, PILOT_FILE) + tuple(p for p in sorted(agent_dir.glob("*.json")) if p.name != BATCH_LIST)


def census_hashes(path: Path = CENSUS_FILE) -> dict[str, str]:
    """Card number -> its text_hash in census.json."""
    return {row["number"]: row["text_hash"] for row in json.loads(path.read_text(encoding="utf-8"))["per_card"]}


def read_records(paths: tuple[Path, ...]) -> list[tuple[Path, list[dict]]]:
    """(file, its records) in load order; a missing file raises, with no fallback."""
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"effect spec file missing: {path} (run tools/fetch_cards.py for the fetched ones)")
    return [(path, json.loads(path.read_text(encoding="utf-8"))) for path in paths]


def resolve(files: list[tuple[Path, list[dict]]], hashes: dict[str, str]) -> tuple[dict[str, dict], list[dict]]:
    """(number -> the last fresh record, every stale record skipped with the record that won its card, if any)."""
    specs: dict[str, dict] = {}
    stale: list[dict] = []
    for path, records in files:
        for rec in records:
            current = hashes.get(rec["number"])
            if rec.get("text_hash") == current:
                specs[rec["number"]] = rec
            else:
                stale.append({"number": rec["number"], "file": path.name, "status": rec.get("status"),
                              "text_hash": rec.get("text_hash"), "census_hash": current})
    return specs, [s | {"won_by": specs[s["number"]]["status"] if s["number"] in specs else None} for s in stale]


def load(paths: tuple[Path, ...] | None = None, census: Path = CENSUS_FILE) -> tuple[dict[str, dict], list[dict]]:
    """(load_specs(), stale_records()) from one read of the spec files and census.json."""
    return resolve(read_records(paths or spec_files()), census_hashes(census))


def load_specs() -> dict[str, dict]:
    """Card number -> the record the engine plays (stale records skipped)."""
    return load()[0]


def stale_records() -> list[dict]:
    """Every skipped record: number, file, status, text_hash, census_hash, won_by (the winner's status, or None)."""
    return load()[1]


###############
# Self-check: load order and staleness on in-memory fixtures (no file read)
###############

FIX_HASHES = {"A": "h1", "B": "h2", "C": "h3"}
FIX_FILES = [(Path("compiled_specs.json"), [{"number": "A", "text_hash": "h1", "status": "template"}]),
             (Path("pilot_specs.json"), [{"number": "B", "text_hash": "h2", "status": "custom"}]),
             (Path("w01.json"), [{"number": "A", "text_hash": "old", "status": "agent"},
                                 {"number": "C", "text_hash": "old", "status": "agent"},
                                 {"number": "D", "text_hash": "h4", "status": "agent"}]),
             (Path("w02.json"), [{"number": "B", "text_hash": "h2", "status": "agent"}])]
FIX_SPECS, FIX_STALE = resolve(FIX_FILES, FIX_HASHES)
assert {n: s["status"] for n, s in FIX_SPECS.items()} == {"A": "template", "B": "agent"}, FIX_SPECS
assert [(s["number"], s["file"], s["won_by"]) for s in FIX_STALE] == [
    ("A", "w01.json", "template"), ("C", "w01.json", None), ("D", "w01.json", None)], FIX_STALE
assert FIX_STALE[2]["census_hash"] is None, "a record of a card the census lacks is stale too"
assert spec_files()[:2] == (COMPILED_FILE, PILOT_FILE) and BATCH_LIST not in {p.name for p in spec_files()}
print("specs: self-check ok; a stale later record never replaces a fresh one, a card with only stale records has "
      "no spec, a later fresh record wins, batches.json is no spec file")
