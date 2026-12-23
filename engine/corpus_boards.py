"""Recorded boards of the Python engine for the Rust engine to replay (grandline-engine compare): every scenario test
the repository has (engine2/scenarios.json and each card record's own "tests") is set up and played through its written
acts, then played on with random legal answers. A record is corpus_gen.py's, with the whole starting state added, so
cards that decks seldom bring together are compared directly. Every test is played three times: as written, and with
seat 2 and with both seats sealed (a question with one kind of answer, which only a sealed seat gets, is answered with
its first choice, so the written acts still meet the questions they were written for). The last line is corpus_gen.py's too:
{"end": N}, the number of records before it.

    corpus_boards.py [--extra N] [--cards ID,ID,...] [--out FILE]

--extra is how many random answers follow the acts (default 25); --cards keeps the tests of those cards alone.
The tests' own expectations are not checked here (engine2/suite.py does that), and every card plays its current record.
"""

###############
# Imports and constants
###############

import contextlib
import hashlib
import io
import json
import os
import random
import sys
import zlib
from collections.abc import Callable
from pathlib import Path

os.environ.setdefault("GRANDLINE_SKIP_CHECKS", "1")
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))
with contextlib.redirect_stdout(io.StringIO()):  # scenario.py lists its own pilot tests as it loads
    from engine2 import core, game, scenario

SEALINGS = ((), (2,), (1, 2))
REAL_APPLY, REAL_SETUP = game.apply, scenario.scenario_state


###############
# One board
###############


def canonical(value: object) -> bytes:
    """The canonical JSON both engines hash."""
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(state: dict) -> str:
    """engine/replay.py state_digest, word for word (replay.py runs a game when imported, so it is not imported)."""
    return hashlib.sha256(canonical(state)).hexdigest()[:16]


def recorder(steps: list) -> Callable[[dict, int, dict], list[dict]]:
    """game.apply that also writes the step down."""
    def record(state: dict, seat: int, action: dict) -> list[dict]:
        legal = game.legal_actions(state, seat)
        events = REAL_APPLY(state, seat, action)
        steps.append([seat, action, len(legal), legal.index(action) if action in legal else -1,
                      zlib.crc32(canonical(legal)), digest(state), zlib.crc32(canonical(events))])
        return events
    return record


def sealed_question(state: dict) -> bool:
    """True when the pending question is one only a sealed seat gets."""
    choice = state["choice"]
    if choice:
        return bool(choice.get("unusable") or choice.get("forced"))
    pend = game.pending(state)
    return pend["kind"] == "counter" and len(game.legal_actions(state, pend["seat"])) == 1


def played(name: str, test: dict, sealed: tuple[int, ...], extra: int) -> dict:
    """The record of one test on one way of sealing."""
    steps: list = []
    kept: dict = {}
    record = recorder(steps)

    def setup(board: dict) -> tuple[dict, dict, list[dict]]:
        """scenario_state, its state sealed and kept."""
        state, names, ev = REAL_SETUP(board)
        if sealed:
            state["sealed"] = list(sealed)
        kept.update(state=state, start=json.loads(json.dumps(state)))
        return state, names, ev

    def apply(state: dict, seat: int, action: dict) -> list[dict]:
        """The recorded apply, then the questions the test's author never saw."""
        events = record(state, seat, action)
        while sealed and state["phase"] != "game_over" and sealed_question(state):
            asked = game.pending(state)["seat"]
            events += record(state, asked, game.legal_actions(state, asked)[0])
        return events

    scenario.scenario_state, game.apply = setup, apply
    try:
        scenario.run_scenario(test)  # its verdict does not matter: what it applied is what is compared
    finally:
        scenario.scenario_state, game.apply = REAL_SETUP, REAL_APPLY
    state, rng = kept["state"], random.Random(f"board:{name}:{sealed}")
    acts = len(steps)
    while state["phase"] != "game_over" and len(steps) < acts + extra:
        seat = game.pending(state)["seat"]
        record(state, seat, rng.choice(game.legal_actions(state, seat)))
    return {"seed": 1, "first": None, "ids": [name, str(list(sealed))], "ai": "", "sealed": list(sealed), "acts": acts,
            "decks": [], "state": kept["start"], "start": digest(kept["start"]), "steps": steps, "phase": state["phase"],
            "final": digest(state)}


###############
# Entry
###############


def flag(name: str, default: str) -> str:
    """The value after --name on the command line, else default."""
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


ONLY = [n for n in flag("--cards", "").split(",") if n]
GROUPS = json.loads((ENGINE_DIR / "engine2" / "scenarios.json").read_text(encoding="utf-8"))
TESTS = {} if ONLY else {f"regression:{t['name']}": t for t in GROUPS["regression"]}
TESTS.update({} if ONLY else {f"rule {r['cr']}:{r['test']['name']}": r["test"] for r in GROUPS["rules"] if "test" in r})
TESTS.update({f"{spec['number']}:{t['name']}": t for spec in [*scenario.loaded_pilots(), *core.SPECS.values()]
              if not ONLY or spec["number"] in ONLY for t in spec.get("tests", [])})
assert TESTS, "no scenario test to play"
assert all(any(name.startswith(f"{n}:") for name in TESTS) for n in ONLY), "a card asked for has no test"
OUT_PATH = flag("--out", "-")
OUT = sys.stdout if OUT_PATH == "-" else open(OUT_PATH, "w", encoding="utf-8")  # noqa: SIM115
BOARDS = ACTS = STEPS = 0
for NAME, TEST in TESTS.items():
    for SEALED in SEALINGS:
        RECORD = played(NAME, TEST, SEALED, int(flag("--extra", "25")))
        BOARDS, ACTS, STEPS = BOARDS + 1, ACTS + RECORD["acts"], STEPS + len(RECORD["steps"])
        OUT.write(json.dumps(RECORD, separators=(",", ":")) + "\n")
OUT.write(json.dumps({"end": BOARDS}) + "\n")
OUT.flush()
print(f"corpus_boards: {len(TESTS)} tests, {BOARDS} boards, {ACTS} written acts, {STEPS} steps", file=sys.stderr)
