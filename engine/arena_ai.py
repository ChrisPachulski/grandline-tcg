"""Paired AI-vs-AI tournament: a candidate ai.py against a baseline ai.py (both default to engine2/ai.py), over the decks in
browser/web/formats.json. Each seed plays twice with the same decks, seats, shuffles and first player and the two AIs
swapped, so deck, seat and luck cancel. Prints wins, a 95% interval and think times. Usage: arena_ai.py [pairs=40]
[procs=8] [levels=fast|full|real|candidate:baseline] [baseline=ai.py path] [candidate=ai.py path] [weights=JSON overrides
for the candidate's AI_WEIGHTS] [first=fixed|roll].
"""

###############
# Imports and constants
###############

import importlib.util
import json
import math
import multiprocessing
import os
import random
import statistics
import sys
import time
from pathlib import Path
from types import ModuleType

os.environ["GRANDLINE_SKIP_CHECKS"] = "1"
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from engine2 import core, game

PAIRS = int(sys.argv[1]) if len(sys.argv) > 1 else 40
PROCS = int(sys.argv[2]) if len(sys.argv) > 2 else 8
LEVELS = (sys.argv[3] if len(sys.argv) > 3 else "fast").split(":")
CAND_LEVEL, BASE_LEVEL = LEVELS[0], LEVELS[-1]
BASELINE = Path(sys.argv[4]) if len(sys.argv) > 4 else ENGINE_DIR / "engine2" / "ai.py"
CANDIDATE = Path(sys.argv[5]) if len(sys.argv) > 5 else ENGINE_DIR / "engine2" / "ai.py"
WEIGHTS = json.loads(sys.argv[6]) if len(sys.argv) > 6 else {}
ROLL = len(sys.argv) > 7 and sys.argv[7] == "roll"  # a rolled seat chooses who goes first, so the AIs decide it
FORMATS = ENGINE_DIR.parent / "browser" / "web" / "formats.json"
TURN_CAP = 60                                 # turns; a longer game counts as a draw
SEED_BASE = 9000
Z95 = 1.96


###############
# Players, decks and one game
###############


def load_ai(path: Path, name: str) -> ModuleType:
    """An ai.py as its own module (it imports the same engine2 core and game)."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load an AI from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def limits_of(module: ModuleType, level: str) -> dict:
    """fast and full: count-bound (NO_RUSH clocks), so a busy machine cannot change an answer; real: the shipped clocks
    (run it on a quiet machine with spare cores)."""
    if level == "real":
        return dict(module.LIMITS)
    return {**(module.FAST if level == "fast" else module.LIMITS), **module.NO_RUSH}


def playable_decks(path: Path) -> list[dict]:
    """formats.json decks whose Leader and cards the engine knows."""
    decks = json.loads(path.read_text(encoding="utf-8"))["decks"]
    return [d for d in decks if d["leader"] in core.CARDS and all(n in core.CARDS for n, _ in d["cards"])]


def expand(deck: dict) -> list[str]:
    """A deck entry as its 50 card numbers."""
    return [n for n, k in deck["cards"] for _ in range(k)]


def play(seed: int, decks: list[dict], first: int | None, players: dict[int, tuple[ModuleType, dict]]) -> dict:
    """One game; players maps seat to (AI module, limits). Returns winner seat (0: draw), turns and think seconds."""
    state = game.new_game(expand(decks[0]), expand(decks[1]), decks[0]["leader"], decks[1]["leader"], seed, first)
    think, slowest = {1: 0.0, 2: 0.0}, {1: 0.0, 2: 0.0}
    while state["phase"] != "game_over" and state["turn"] <= TURN_CAP:
        seat = game.pending(state)["seat"]
        module, lim = players[seat]
        began = time.perf_counter()
        act = module.ai_choose(state, seat, lim)
        took = time.perf_counter() - began
        think[seat] += took
        slowest[seat] = max(slowest[seat], took)
        game.apply(state, seat, act)
    winner = state["winner"] if state["phase"] == "game_over" and not state["draw"] else 0
    return {"winner": winner, "turns": state["turn"], "think": think, "slowest": slowest, "reason": state.get("reason")}


def pair(job: tuple[int, list[dict], int | None]) -> dict:
    """Both games of one seed: the candidate as seat 1, then as seat 2. Points are the candidate's (draw 0.5)."""
    seed, decks, first = job
    cand, base = load_ai(CANDIDATE, "ai_candidate"), load_ai(BASELINE, "ai_baseline")
    cand.AI_WEIGHTS.update(WEIGHTS)
    cand_lim, base_lim = limits_of(cand, CAND_LEVEL), limits_of(base, BASE_LEVEL)
    out = {"seed": seed, "decks": [d["id"] for d in decks], "first": first, "games": []}
    for cand_seat in (1, 2):
        players = {cand_seat: (cand, cand_lim), core.other(cand_seat): (base, base_lim)}
        try:
            res = play(seed, decks, first, players)
        except Exception as err:  # noqa: BLE001 - a crash is this game's reported result, not a point for either side
            out["games"].append({"cand_seat": cand_seat, "error": repr(err)})
            continue
        points = 0.5 if res["winner"] == 0 else float(res["winner"] == cand_seat)
        out["games"].append({"cand_seat": cand_seat, "points": points, "turns": res["turns"],
                             "cand_think": res["think"][cand_seat],
                             "base_think": res["think"][core.other(cand_seat)], "reason": res["reason"],
                             "cand_slowest": res["slowest"][cand_seat],
                             "base_slowest": res["slowest"][core.other(cand_seat)]})
    return out


def jobs(decks: list[dict], n: int) -> list[tuple[int, list[dict], int | None]]:
    """n seeded deck pairings, first player alternating."""
    rng = random.Random("arena-ai")
    return [(SEED_BASE + i, rng.sample(decks, 2), None if ROLL else 1 + i % 2) for i in range(n)]


def interval(points: list[float]) -> tuple[float, float, float]:
    """Mean score and its normal 95% interval."""
    mean = statistics.fmean(points)
    half = Z95 * statistics.stdev(points) / math.sqrt(len(points)) if len(points) > 1 else 1.0
    return mean, max(0.0, mean - half), min(1.0, mean + half)


def elo(score: float) -> float:
    """Elo difference for an expected score."""
    clipped = min(max(score, 0.001), 0.999)
    return -400 * math.log10(1 / clipped - 1)


###############
# Run the tournament and report
###############

STARTED = time.perf_counter()
DECKS = playable_decks(FORMATS)
with multiprocessing.get_context("fork").Pool(PROCS) as POOL:
    RESULTS = POOL.map(pair, jobs(DECKS, PAIRS), chunksize=1)
GAMES = [g for r in RESULTS for g in r["games"]]
SCORED = [g for g in GAMES if "points" in g]
ERRORS = [(r["seed"], g["error"]) for r in RESULTS for g in r["games"] if "error" in g]
PAIR_POINTS: list[float] = [sum(g["points"] for g in r["games"]) for r in RESULTS if all("points" in g for g in r["games"])]
MEAN, LOW, HIGH = interval([p / 2 for p in PAIR_POINTS])
print(f"arena_ai: {CAND_LEVEL} vs {BASE_LEVEL}, {len(DECKS)} decks, {len(SCORED)} games in {len(PAIR_POINTS)} full pairs, "
      f"weights {WEIGHTS or 'as shipped'}, candidate {CANDIDATE.name}, baseline {BASELINE.name}")
print(f"candidate score {MEAN:.3f} (95% {LOW:.3f}-{HIGH:.3f}), Elo {elo(MEAN):+.0f} "
      f"({elo(LOW):+.0f} to {elo(HIGH):+.0f}); pairs won both {PAIR_POINTS.count(2.0)}, split "
      f"{sum(0.5 <= p <= 1.5 for p in PAIR_POINTS)}, lost both {PAIR_POINTS.count(0.0)}; "
      f"draws {sum(g['points'] == 0.5 for g in SCORED)}")
print(f"think per game: candidate {statistics.fmean(g['cand_think'] for g in SCORED):.1f} s, baseline "
      f"{statistics.fmean(g['base_think'] for g in SCORED):.1f} s; slowest decision: candidate "
      f"{max(g['cand_slowest'] for g in SCORED):.2f} s, baseline {max(g['base_slowest'] for g in SCORED):.2f} s; turns avg "
      f"{statistics.fmean(g['turns'] for g in SCORED):.1f}; errors {len(ERRORS)} {ERRORS[:3]}; "
      f"{time.perf_counter() - STARTED:.0f} s")
