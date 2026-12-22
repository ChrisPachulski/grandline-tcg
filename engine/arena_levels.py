"""Mirrored head-to-head between two AI levels on a given deck list and seed list.

Usage: arena_levels.py <A> <B> <decks> <seeds> [procs=1] [clock=cpu|wall] [out=path.json] [record=dir] [budget=seconds]
       [mirror=1|0]

- A, B: full, fast, rookie (engine2/ai.py as serve.py ships them) or a level of engine2/ai_public.py (LEVELS there).
- decks: `train` (formats.json decks whose index is not divisible by 5), `prior` (index % 5 in 1, 2: the decks the
  opponent-deck prior was built from), `valid` (index % 5 in 3, 4: never used for the prior), `heldout` (index
  divisible by 5: the final exam, for the checker only), or a path to a JSON list of deck ids or deck objects.
- seeds: `9000-9099`, `1,5,9` or a path to a JSON list of integers.
- clock=cpu (default): the AIs' deadlines read the process's CPU time instead of the wall clock, so a busy machine
  does not cut a search short; wall: the shipped clocks. Both sides always share the clock.

Each seed draws two decks and a first player from the seed alone, then plays twice with A and B swapped, so deck,
seat, first player and shuffle cancel. Rows are appended to <out>.rows as they finish and a rerun skips seeds that are
already there (procs=0 only prints the summary). record=dir writes one replay transcript per game
(engine/replay.py's format plus winner and level names). mirror=0 plays only the first game of each seed: for
self-play of one level, whose two mirrored games are the same game move for move under clock=cpu.
"""

###############
# Imports and constants
###############

import json
import math
import multiprocessing
import os
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["GRANDLINE_SKIP_CHECKS"] = "1"
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from engine2 import ai, ai_public, core, game

FORMATS = ENGINE_DIR.parent / "browser" / "web" / "formats.json"
TURN_CAP = 60                                 # turns; a longer game counts as a draw
Z95 = 1.96
OLD_LEVELS = {"full": dict(ai.LIMITS), "fast": {**ai.FAST, **ai.NO_RUSH}, "rookie": dict(ai.ROOKIE)}
DECK_SPLITS = {"train": (1, 2, 3, 4), "prior": (1, 2), "valid": (3, 4), "heldout": (0,)}


###############
# Arguments
###############


def option(name: str, default: str) -> str:
    """The value of a name=value argument after the four positional ones."""
    return next((a.split("=", 1)[1] for a in sys.argv[5:] if a.startswith(name + "=")), default)


def load_decks(spec: str) -> list[dict]:
    """The deck objects a decks argument names, in formats.json order."""
    decks = json.loads(FORMATS.read_text(encoding="utf-8"))["decks"]
    if spec in DECK_SPLITS:
        chosen = [d for i, d in enumerate(decks) if i % 5 in DECK_SPLITS[spec]]
    else:
        wanted = json.loads(Path(spec).read_text(encoding="utf-8"))
        by_id = {d["id"]: d for d in decks}
        chosen = [w if isinstance(w, dict) else by_id[w] for w in wanted]
    return [d for d in chosen if d["leader"] in core.CARDS and all(n in core.CARDS for n, _ in d["cards"])]


def load_seeds(spec: str) -> list[int]:
    """A seeds argument as a list: a-b inclusive, a comma list, or a JSON file."""
    if Path(spec).is_file():
        return [int(s) for s in json.loads(Path(spec).read_text(encoding="utf-8"))]
    if "-" in spec:
        low, high = spec.split("-")
        return list(range(int(low), int(high) + 1))
    return [int(s) for s in spec.split(",")]


###############
# One game and one mirrored pair
###############


def choose(level: str, state: dict, seat: int) -> dict:
    """The level's action for seat."""
    if level in OLD_LEVELS:
        return ai.ai_choose(state, seat, OLD_LEVELS[level])
    return ai_public.choose(state, seat, level)


def expand(deck: dict) -> list[str]:
    """A deck entry as its 50 card numbers."""
    return [n for n, k in deck["cards"] for _ in range(k)]


def play(seed: int, decks: list[dict], first: int, levels: dict[int, str]) -> dict:
    """One game; levels maps seat to level name. Winner, turns, per-seat think time (wall and CPU) and the transcript."""
    cards = [expand(d) for d in decks]
    state = game.new_game(cards[0], cards[1], decks[0]["leader"], decks[1]["leader"], seed, first)
    wall, cpu, count, slowest = {1: 0.0, 2: 0.0}, {1: 0.0, 2: 0.0}, {1: 0, 2: 0}, {1: 0.0, 2: 0.0}
    actions = []
    while state["phase"] != "game_over" and state["turn"] <= TURN_CAP:
        seat = game.pending(state)["seat"]
        w0, c0 = time.perf_counter(), time.process_time()
        act = choose(levels[seat], state, seat)
        took = time.perf_counter() - w0
        wall[seat] += took
        cpu[seat] += time.process_time() - c0
        count[seat] += 1
        slowest[seat] = max(slowest[seat], took)
        actions.append({"step": len(actions) + 1, "seat": seat, "action": act})
        game.apply(state, seat, act)
        core.check_invariants_fast(state)
    winner = state["winner"] if state["phase"] == "game_over" and not state["draw"] else 0
    transcript = {"version": 1, "seed": seed, "first": first, "seats": [levels[1], levels[2]],
                  "decks": [{"leader": d["leader"], "cards": c} for d, c in zip(decks, cards)], "actions": actions,
                  "winner": winner, "deck_ids": [d["id"] for d in decks]}
    return {"winner": winner, "turns": state["turn"], "reason": state.get("reason"), "wall": wall, "cpu": cpu,
            "count": count, "slowest": slowest, "transcript": transcript}


def pair(job: tuple[int, str, str, list[dict], str, bool, bool]) -> dict:
    """Both games of one seed: A as seat 1, then as seat 2 (mirror off: the first only)."""
    seed, a, b, decks, record, cpu_clock, mirror = job
    if cpu_clock:  # deadlines on the worker's own CPU time: the same search whatever else the machine runs
        ai.time = ai_public.time = SimpleNamespace(perf_counter=time.process_time)
    rng = random.Random(f"arena-levels:{seed}")
    two, first = rng.sample(decks, 2), 1 + seed % 2
    out = {"seed": seed, "decks": [d["id"] for d in two], "first": first, "games": []}
    for a_seat in (1, 2) if mirror else (1,):
        levels = {a_seat: a, core.other(a_seat): b}
        try:
            res = play(seed, two, first, levels)
        except Exception as err:  # noqa: BLE001 - a crash is this game's reported result, not a point for either side
            out["games"].append({"a_seat": a_seat, "error": repr(err)})
            continue
        if record:
            Path(record).mkdir(parents=True, exist_ok=True)
            (Path(record) / f"{a}_vs_{b}_{seed}_{a_seat}.json").write_text(
                json.dumps(res["transcript"], separators=(",", ":")), encoding="utf-8")
        b_seat = core.other(a_seat)
        out["games"].append({"a_seat": a_seat, "winner": "A" if res["winner"] == a_seat else "B" if res["winner"] else "",
                             "turns": res["turns"], "reason": res["reason"],
                             "wall": [res["wall"][a_seat], res["wall"][b_seat]],
                             "cpu": [res["cpu"][a_seat], res["cpu"][b_seat]],
                             "count": [res["count"][a_seat], res["count"][b_seat]],
                             "slowest": [res["slowest"][a_seat], res["slowest"][b_seat]]})
    return out


###############
# Summary
###############


def wilson(wins: int, n: int) -> tuple[float, float]:
    """The 95% Wilson interval of wins out of n."""
    if not n:
        return 0.0, 1.0
    p, d = wins / n, 1 + Z95 * Z95 / n
    centre, half = p + Z95 * Z95 / (2 * n), Z95 * math.sqrt(p * (1 - p) / n + Z95 * Z95 / (4 * n * n))
    return (centre - half) / d, (centre + half) / d


def summary(a: str, b: str, rows: list[dict]) -> dict:
    """Wins, rate, interval, pair splits and think times of the finished rows."""
    games = [g for r in rows for g in r["games"]]
    done = [g for g in games if "error" not in g]
    wins_a, wins_b = sum(g["winner"] == "A" for g in done), sum(g["winner"] == "B" for g in done)
    low, high = wilson(wins_a, wins_a + wins_b)
    both = sum(all(g.get("winner") == "A" for g in r["games"]) for r in rows)
    none = sum(all(g.get("winner") == "B" for g in r["games"]) for r in rows)
    think = {}
    for i, name in ((0, "A"), (1, "B")):
        n = max(1, sum(g["count"][i] for g in done))
        wall, cpu = sum(g["wall"][i] for g in done), sum(g["cpu"][i] for g in done)
        think[name] = {"decisions": n, "wall_ms_per_decision": 1000 * wall / n, "cpu_ms_per_decision": 1000 * cpu / n,
                       "decisions_per_wall_second": n / max(wall, 1e-9),
                       "slowest_s": max((g["slowest"][i] for g in done), default=0.0)}
    return {"A": a, "B": b, "pairs": len(rows), "games": len(done), "errors": [g["error"] for g in games if "error" in g][:5],
            "n_errors": len(games) - len(done), "wins_A": wins_a, "wins_B": wins_b, "draws": len(done) - wins_a - wins_b,
            "A_rate": wins_a / max(1, wins_a + wins_b), "wilson95": [low, high],
            "pairs_A_won_both": both, "pairs_split": len(rows) - both - none, "pairs_B_won_both": none,
            "A_wins_seat1": sum(g["winner"] == "A" and g["a_seat"] == 1 for g in done),
            "A_wins_going_first": sum(g["winner"] == "A" and g["a_seat"] == r["first"]
                                      for r in rows for g in r["games"] if "error" not in g),
            "first_player_wins": sum((g["winner"] == "A") == (g["a_seat"] == r["first"])
                                     for r in rows for g in r["games"] if g.get("winner")),
            "distinct_decks": len({d for r in rows for d in r["decks"]}),
            "turns_avg": sum(g["turns"] for g in done) / max(1, len(done)), "think": think}


###############
# Run and report
###############

if len(sys.argv) < 5:
    sys.exit(__doc__)
A, B = sys.argv[1], sys.argv[2]
DECKS, SEEDS = load_decks(sys.argv[3]), load_seeds(sys.argv[4])
PROCS, CLOCK = int(option("procs", "1")), option("clock", "cpu")
OUT, RECORD, BUDGET = Path(option("out", f"arena_{A}_{B}.json")), option("record", ""), float(option("budget", "1e9"))
ROWS_PATH = OUT.with_suffix(".rows")
ROWS = [json.loads(line) for line in ROWS_PATH.read_text().splitlines()] if ROWS_PATH.exists() else []
HAVE = {r["seed"] for r in ROWS}
JOBS = [(s, A, B, DECKS, RECORD, CLOCK == "cpu", option("mirror", "1") == "1") for s in SEEDS if s not in HAVE]
STARTED = time.time()
if PROCS and JOBS:
    with multiprocessing.get_context("fork").Pool(PROCS) as POOL, ROWS_PATH.open("a") as SINK:
        for ROW in POOL.imap_unordered(pair, JOBS, chunksize=1):
            ROWS.append(ROW)
            SINK.write(json.dumps(ROW) + "\n")
            SINK.flush()
            if time.time() - STARTED > BUDGET:
                POOL.terminate()
                break
ROWS = [r for r in ROWS if r["seed"] in set(SEEDS)]
SUMMARY = {**summary(A, B, ROWS), "decks": sys.argv[3], "n_decks": len(DECKS), "seeds": sys.argv[4], "clock": CLOCK,
           "procs": PROCS, "wall_s": time.time() - STARTED}
OUT.write_text(json.dumps(SUMMARY, indent=1), encoding="utf-8")
print(json.dumps(SUMMARY, indent=1))
T = SUMMARY["think"]
print(f"arena_levels: {A} vs {B} on {len(DECKS)} {sys.argv[3]} decks, seeds {sys.argv[4]}, clock {CLOCK}: "
      f"{SUMMARY['games']} games, {A} won {SUMMARY['wins_A']}, {B} won {SUMMARY['wins_B']}, draws {SUMMARY['draws']}, "
      f"errors {SUMMARY['n_errors']}; {A} rate {SUMMARY['A_rate']:.3f} "
      f"(95% Wilson {SUMMARY['wilson95'][0]:.3f}-{SUMMARY['wilson95'][1]:.3f}); "
      f"{A} {T['A']['wall_ms_per_decision']:.0f} ms/decision ({T['A']['decisions_per_wall_second']:.1f}/s), "
      f"{B} {T['B']['wall_ms_per_decision']:.0f} ms/decision ({T['B']['decisions_per_wall_second']:.1f}/s)")
