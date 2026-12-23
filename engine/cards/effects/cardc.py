"""Card text to playable, tested records, as a command:

    python3 engine/cards/effects/cardc.py --out DIR CARD-NUMBER [CARD-NUMBER ...]
    python3 engine/cards/effects/cardc.py --out DIR --ids FILE      (a JSON list of card numbers, or one per line)

For each card of the corpus it compiles the printed text (compiler2.py), validates the record against schema.json
when jsonschema is installed, plays it on generated boards (cardplay.py), checks it against the claims read from its
text (cardtest.py) and attaches the scenario tests that pass. It writes DIR/records.json (the records, each with
its "tests"), DIR/tests.json (number -> claim verdicts) and DIR/report.json (per card: layer, verdict, failed lines
and residue bucket for cards that need a human or new engine vocabulary), and prints one summary line. A card's
verdict: "tested" (compiled, no crash, no claim failed, at least one claim passed), "untested" (compiled and ran,
but no claim of its text was exercised), "failed" (a crash or a failed claim) or "not_compiled". Run as a script
only; importing it runs the command.
"""

###############
# Imports and constants
###############

import json
import sys
import time
from pathlib import Path

EFFECTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EFFECTS_DIR))
import cardplay
import cardtest
import compiler
import compiler2

SCHEMA_FILE = EFFECTS_DIR / "schema.json"

###############
# One card
###############


def schema_errors(record: dict) -> list[str]:
    """Schema violations of a record ([] when valid or when jsonschema is not installed)."""
    try:
        import jsonschema
    except ImportError:
        return []
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA_FILE.read_text(encoding="utf-8")))
    return [f"{'.'.join(str(p) for p in e.absolute_path) or 'root'}: {e.message}" for e in validator.iter_errors(record)]


def crashes(record: dict, num: str) -> list[str]:
    """Scenes of the generated boards on which the record raised or never settled."""
    out = []
    for w, world in enumerate(cardplay.worlds_for(num)):
        for scene in cardplay.scenes_for(num):
            trace = cardplay.run_scene(record, num, scene, "max", world, follow=False)
            if trace["error"]:
                out.append(f"{scene}|w{w}: {trace['error']}")
    return out


def build(card: dict) -> tuple[dict | None, list[dict], dict]:
    """(record with its tests or None, claim verdict rows, report row) for one corpus card."""
    num = card["number"]
    record, report = compiler2.compile_card(card)
    if record is None:
        return None, [], report | {"verdict": "vanilla" if report["layer"] == "vanilla" else "not_compiled"}
    errors = schema_errors(record)
    broken = crashes(record, num) if not errors else []
    rows = cardtest.check_card(record, num) if not errors and not broken else []
    counts = cardtest.summary(rows)
    if errors or broken or counts["fail"]:
        verdict = "failed"
    else:
        verdict = "tested" if counts["pass"] else "untested"
    tests = cardtest.export_tests(record, num, rows) if verdict == "tested" else []
    slim = [{k: v for k, v in r.items() if k != "trace"} for r in rows]
    report |= {"verdict": verdict, "claims": counts, "schema_errors": errors, "crashes": broken[:5],
               "scenario_tests": len(tests)}
    return record | ({"tests": tests} if tests else {}), slim, report


###############
# Entry
###############

ARGS = sys.argv[1:]
if "--out" not in ARGS:
    sys.exit(__doc__)
OUT = Path(ARGS[ARGS.index("--out") + 1])
IDS = [a for k, a in enumerate(ARGS) if not a.startswith("--") and (k == 0 or ARGS[k - 1] not in ("--out", "--ids"))]
if "--ids" in ARGS:
    RAW = Path(ARGS[ARGS.index("--ids") + 1]).read_text(encoding="utf-8")
    IDS += json.loads(RAW) if RAW.lstrip().startswith("[") else RAW.split()
BY_NUMBER = {c["number"]: c for c in compiler.load_cards()}
UNKNOWN = [n for n in IDS if n not in BY_NUMBER]
if UNKNOWN:
    sys.exit(f"cardc: not in the corpus: {UNKNOWN[:10]}")
STARTED = time.perf_counter()
RECORDS, CLAIMS, REPORT = [], {}, {}
for NUMBER in IDS:
    RECORD, ROWS, ROW = build(BY_NUMBER[NUMBER])
    REPORT[NUMBER] = ROW
    if RECORD is not None:
        RECORDS.append(RECORD)
        CLAIMS[NUMBER] = ROWS
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "records.json").write_text(json.dumps(RECORDS, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
(OUT / "tests.json").write_text(json.dumps(CLAIMS, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
(OUT / "report.json").write_text(json.dumps(REPORT, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
TALLY = {v: sum(r["verdict"] == v for r in REPORT.values()) for v in ("tested", "untested", "failed", "not_compiled",
                                                                       "vanilla")}
print(f"cardc: {len(IDS)} cards in {time.perf_counter() - STARTED:.1f}s -> {TALLY}; "
      f"{sum(len(r.get('tests', [])) for r in RECORDS)} scenario tests; wrote {OUT}/records.json, tests.json, report.json")
