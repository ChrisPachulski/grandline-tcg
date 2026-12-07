"""The public tree of Grandline: every file git tracks here, copied to a new folder minus the card pictures and
data, the face-cleaning tools, the trials and the design scratch, with the effect records reduced to card numbers and
mechanics (no printed card text). Usage: python3 tools/make_public.py DEST (DEST must not exist yet).
"""

###############
# Imports and constants
###############

import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
EXCLUDE = ("assets/", "trial/", "app/shots/", ".impeccable/", "app/.impeccable/", "engine/data/corpus/",
           "tools/import_faces.py", "tools/faces_reviewed.json", "tools/faces_source.txt", "tools/make_public.py",
           "engine/cards/effects/census.json", "engine/cards/effects/compiled_specs.json", "implementation-notes.md",
           ".lane-brief")                                             # path prefixes left out of the public tree
RECORD_FILES = ("engine/cards/effects/pilot_specs.json",)              # plus engine/cards/effects/agent/*.json
AGENT_DIR = "engine/cards/effects/agent/"
FIXTURES = "engine/cards/effects/compiler_fixtures.json"
CHECK_CARDS = "engine/engine2/check_cards.json"
TEXT_KEYS = ("text", "note", "notes")                                  # printed card text inside a record
ROW_TEXT = ("name", "effect", "trigger")                               # printed card text in an engine row
# .gitignore lines for paths the public tree does not have
IGNORE_DROPPED = ("app/shots", "trial/", "assets/", "tools/faces_", "implementation-notes")


###############
# Reductions
###############


def without_keys(value: object, keys: tuple[str, ...]) -> object:
    """value with every dict key in keys removed, at any depth."""
    if isinstance(value, dict):
        return {k: without_keys(v, keys) for k, v in value.items() if k not in keys}
    if isinstance(value, list):
        return [without_keys(v, keys) for v in value]
    return value


def bare_record(rec: dict) -> dict:
    """An effect record as card number, hash, status, mechanics and tests: no name, notes or ability text."""
    return {k: (without_keys(v, TEXT_KEYS) if k == "abilities" else v) for k, v in rec.items()
            if k not in ("name", "notes")}


def bare_check_cards(text: str) -> str:
    """check_cards.json without printed text, one card per line as engine2/suite.py writes it."""
    data = json.loads(text)
    cards = {n: {"text_hash": f["text_hash"], "card": {k: v for k, v in f["card"].items() if k not in ROW_TEXT},
                 "spec": None if f["spec"] is None else bare_record(f["spec"])} for n, f in data["cards"].items()}
    lines = [f"  {json.dumps(n)}: {json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'))}"
             for n, v in sorted(cards.items())]
    return '{"note": ' + json.dumps(data["note"]) + ',\n "cards": {\n' + ",\n".join(lines) + "\n}}\n"


def bare_fixtures(text: str) -> str:
    """compiler_fixtures.json with only the made-up rows; real cards stay as pins (read from the fetched data)."""
    data = json.loads(text)
    return json.dumps({**data, "cards": [c for c in data["cards"] if c["number"].startswith("ZZ")]},
                      ensure_ascii=False, indent=1) + "\n"


def public_ignore(text: str) -> str:
    """.gitignore without the lines for paths the public tree does not have."""
    return "".join(line for line in text.splitlines(keepends=True) if not line.strip().startswith(IGNORE_DROPPED))


def public_text(path: str, text: str) -> str:
    """A tracked text file as it goes public."""
    if path == ".gitignore":
        return public_ignore(text)
    if path in RECORD_FILES or (path.startswith(AGENT_DIR) and path.endswith(".json")):
        return json.dumps([bare_record(r) for r in json.loads(text)], ensure_ascii=False, indent=1) + "\n"
    if path == FIXTURES:
        return bare_fixtures(text)
    if path == CHECK_CARDS:
        return bare_check_cards(text)
    return text


###############
# Copy
###############

DEST = Path(sys.argv[1]).expanduser().resolve() if len(sys.argv) == 2 else None
if DEST is None or DEST.exists():
    raise SystemExit("make_public: give one DEST folder that does not exist yet")
TRACKED = subprocess.run(["git", "ls-files", "-z"], cwd=PROJECT, check=True, capture_output=True,
                         text=True).stdout.split("\0")
KEPT = [p for p in TRACKED if p and not p.startswith(EXCLUDE)]
LEFT_OUT = [p for p in TRACKED if p and p.startswith(EXCLUDE)]
REDUCED = []
for p in KEPT:
    target = DEST / p
    target.parent.mkdir(parents=True, exist_ok=True)
    if p == ".gitignore" or (p.endswith(".json") and (p in RECORD_FILES or p.startswith(AGENT_DIR)
                                                      or p in (FIXTURES, CHECK_CARDS))):
        target.write_text(public_text(p, (PROJECT / p).read_text(encoding="utf-8")), encoding="utf-8")
        REDUCED.append(p)
    else:
        shutil.copy2(PROJECT / p, target)
print(f"make_public: {len(KEPT)} files to {DEST} ({len(REDUCED)} reduced to mechanics), {len(LEFT_OUT)} left out")
print("left out by prefix: " + ", ".join(f"{x} {sum(p.startswith(x) for p in LEFT_OUT)}" for x in EXCLUDE
                                        if any(p.startswith(x) for p in LEFT_OUT)))
