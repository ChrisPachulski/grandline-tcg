"""Deterministic AI quality and latency regression eval: measures win rate of engine2.ai against a uniform random-legal
baseline across mirrored ST-01/ST-02 seeds and profiles full vs fast AI decision latency, asserting zero illegal moves,
zero invariant failures, decisive win rate over random play, and bounded mean decision time.
"""

###############
# Imports and constants
###############

import os
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("GRANDLINE_SKIP_CHECKS", "1")
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from engine2 import ai, core, game

RANDOM_MATCHES = 8     # 4 seeds x 2 seat sides (fast AI vs uniform random legal policy)
TIER_MATCHES = 4       # 2 seeds x 2 seat sides (full AI vs fast AI)
TURN_CAP = 80
MIN_WIN_RATE_VS_RANDOM = 0.75
MAX_MEAN_FULL_SECONDS = 0.50
# `eval_ai.py random`, `tiers` or `rivals` runs that part alone, so the gate can run the three side by side.
# With no argument all three run here.
PARTS = sys.argv[1:] or ["random", "tiers", "rivals"]
assert set(PARTS) <= {"random", "tiers", "rivals"}, "usage: eval_ai.py [random] [tiers] [rivals]"


###############
# Match runner
###############


def choose_policy(state: dict, seat: int, policy: str, rng: random.Random) -> tuple[dict, float]:
    """Return (legal action, wall seconds) for seat under policy ('random', 'fast', or 'full')."""
    t0 = time.perf_counter()
    if policy == "random":
        act = rng.choice(game.legal_actions(state, seat))
    elif policy == "fast":
        act = ai.ai_choose(state, seat, {**ai.FAST, **ai.NO_RUSH})
    else:
        act = ai.ai_choose(state, seat, ai.LIMITS)
    return act, time.perf_counter() - t0


def play_match(seed: int, deck_1: str, deck_2: str, policy_1: str, policy_2: str) -> dict:
    """Play one complete match under runtime invariants; return winner, turns, and per-policy timings."""
    (cards_1, lead_1), (cards_2, lead_2) = core.deck_list(deck_1), core.deck_list(deck_2)
    state = game.new_game(cards_1, cards_2, lead_1, lead_2, seed, 1)
    rng = random.Random(f"eval-ai:{seed}")
    policies = {1: policy_1, 2: policy_2}
    times: dict[str, list[float]] = {policy_1: [], policy_2: []}
    decisions = 0
    while state["phase"] != "game_over":
        pend = game.pending(state)
        seat = pend["seat"]
        pol = policies[seat]
        act, dt = choose_policy(state, seat, pol, rng)
        assert game.is_legal(state, seat, act), f"seed {seed} {pol} chose illegal action {act}"
        game.apply(state, seat, act)
        core.check_invariants_fast(state)
        times[pol].append(dt)
        decisions += 1
        assert state["turn"] <= TURN_CAP, f"seed {seed} exceeded turn cap {TURN_CAP}"
    winner_policy = policies[state["winner"]] if state["winner"] in (1, 2) else "draw"
    return {"seed": seed, "winner": winner_policy, "reason": state["reason"], "turns": state["turn"],
            "decisions": decisions, "times": times}


###############
# Run baseline and tier evals
###############

STARTED = time.perf_counter()

# 1. Fast AI vs uniform random legal baseline (mirrored across seats and decks)
if "random" in PARTS:
    BASE_RESULTS = [
        play_match(100 + i, "ST-01", "ST-02", "fast" if i % 2 == 0 else "random", "random" if i % 2 == 0 else "fast")
        for i in range(RANDOM_MATCHES)
    ]
    BASE_WINS = Counter(r["winner"] for r in BASE_RESULTS)
    FAST_RATE = BASE_WINS["fast"] / RANDOM_MATCHES
    assert FAST_RATE >= MIN_WIN_RATE_VS_RANDOM, f"fast AI win rate vs random too low: {BASE_WINS}"
    print(f"eval_ai: fast vs random = {BASE_WINS['fast']}/{RANDOM_MATCHES} ({FAST_RATE * 100:.0f}%, "
          f"wins={dict(BASE_WINS)})")

# 2. Full AI vs fast AI latency & strength eval
if "tiers" in PARTS:
    TIER_RESULTS = [
        play_match(200 + i, "ST-01", "ST-02", "full" if i % 2 == 0 else "fast", "fast" if i % 2 == 0 else "full")
        for i in range(TIER_MATCHES)
    ]
    TIER_WINS = Counter(r["winner"] for r in TIER_RESULTS)
    FULL_TIMES = [t for r in TIER_RESULTS for t in r["times"].get("full", [])]
    FAST_TIMES = [t for r in TIER_RESULTS for t in r["times"].get("fast", [])]
    MEAN_FULL = statistics.mean(FULL_TIMES)
    P95_FULL = sorted(FULL_TIMES)[int(0.95 * (len(FULL_TIMES) - 1))]
    MEAN_FAST = statistics.mean(FAST_TIMES)
    assert MEAN_FULL <= MAX_MEAN_FULL_SECONDS, f"full AI mean latency regressed: {MEAN_FULL:.3f}s > {MAX_MEAN_FULL_SECONDS}s"
    print(f"eval_ai: full vs fast = {dict(TIER_WINS)}; full latency mean={MEAN_FULL * 1000:.1f}ms "
          f"p95={P95_FULL * 1000:.1f}ms, fast mean={MEAN_FAST * 1000:.1f}ms")

print(f"eval_ai: {' and '.join(p for p in PARTS if p != 'rivals') or 'no'} matches; elapsed {time.perf_counter() - STARTED:.1f}s")

def check_rivals() -> None:
    """Compare captains on identical public positions. No policy may inspect the other hand or mutate the position."""
    cards, leader = core.deck_list("ST-01")
    other, rival = core.deck_list("ST-02")
    state = game.new_game(cards, other, leader, rival, 11, 1)
    seen: set[int] = set()
    differences = dict.fromkeys((("pressure", "control"), ("pressure", "guard"), ("control", "guard")), 0)
    for _ in range(400):
        if state["phase"] == "game_over":
            break
        pending = game.pending(state)
        seat = pending["seat"]
        level = ai.VETERAN if seat == 1 else ai.ROOKIE
        if pending["kind"] == "main" and state["turn"] >= 3 and state["turn"] not in seen:
            seen.add(state["turn"])
            snapshot = ai.copy_state(state)
            shuffled = ai.copy_state(state)
            hidden = [c for z in ("hand", "deck", "life") for c in core.player(shuffled, core.other(seat))[z]
                      if not c["face_up"]]
            for c, number in zip(hidden, reversed([c["num"] for c in hidden]), strict=True):
                c["num"] = number
            chosen = {}
            for style in ai.STYLES:
                limits = {**ai.VETERAN, "style": style}
                chosen[style] = ai.ai_choose(state, seat, limits)
                assert game.is_legal(state, seat, chosen[style])
                assert chosen[style] == ai.ai_choose(shuffled, seat, limits), f"{style} read a hidden card"
            assert snapshot == state
            for pair in differences:
                differences[pair] += int(chosen[pair[0]] != chosen[pair[1]])
        action = ai.ai_choose(state, seat, {**level, "style": "pressure"})
        assert game.is_legal(state, seat, action)
        game.apply(state, seat, action)
    assert state["phase"] == "game_over" and all(differences.values()), differences
    print(f"Rivals: {len(seen)} shared positions, distinct choices {differences}, hidden-card shuffle invariant")


if "rivals" in PARTS:
    check_rivals()
