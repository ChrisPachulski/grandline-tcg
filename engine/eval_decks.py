"""Each tournament deck of browser/web/tournaments.json, played by the computer at Full against a starter deck at the same level.
Prints wins, losses and draws, every refused move, and the cards it had in hand but never played. Report only, no gate.
Usage: eval_decks.py [part=1/1] [games=4] [procs=6] [starter=ST-21]; parts split the decks so that a run stays short.
"""

###############
# Imports and constants
###############

import json
import multiprocessing
import os
import sys
import time
from collections import Counter
from pathlib import Path

os.environ["GRANDLINE_SKIP_CHECKS"] = "1"
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from engine2 import ai, core, game

PART, PARTS = (int(n) for n in (sys.argv[1] if len(sys.argv) > 1 else "1/1").split("/"))
GAMES = int(sys.argv[2]) if len(sys.argv) > 2 else 4
PROCS = int(sys.argv[3]) if len(sys.argv) > 3 else 6
STARTER = sys.argv[4] if len(sys.argv) > 4 else "ST-21"
WEB = ENGINE_DIR.parent / "browser" / "web"
FULL = {**ai.LIMITS, **ai.NO_RUSH}   # bounded by counts, so a busy machine gives the same games
SEED_BASE = 700
TURN_CAP = 60                        # turns; a longer game counts as a draw


###############
# One match
###############


def expand(deck: dict) -> list[str]:
    """A deck entry as its 50 card numbers."""
    return [n for n, k in deck["cards"] for _ in range(k)]


def used(state: dict, action: dict, events: list[dict], held: dict[int, str]) -> list[tuple[str, str]]:
    """The computer's cards this step put to use: (card number, how)."""
    played = [(e["num"], "played") for e in events if e["type"] in ("play", "event_cast", "trigger_used") and e["seat"] == 1]
    counters = [(held[action["iid"]], "counter")] if action["kind"] == "counter" and action["iid"] in held else []
    return played + counters


def match(job: tuple[dict, dict, int]) -> dict:
    """One seeded match, the tournament deck in seat 1; first player alternates."""
    deck, other, seed = job
    state = game.new_game(expand(deck), expand(other), deck["leader"], other["leader"], seed, 1 + seed % 2)
    seen: set[str] = set()
    uses: Counter = Counter()
    refused = ""
    while state["phase"] != "game_over" and state["turn"] <= TURN_CAP and not refused:
        seat = game.pending(state)["seat"]
        held = {c["iid"]: c["num"] for c in core.player(state, 1)["hand"]}
        seen |= set(held.values())
        action = ai.ai_choose(state, seat, FULL)
        try:
            events = game.apply(state, seat, action)
            core.check_invariants_fast(state)
        except (ValueError, AssertionError) as err:
            refused = f"seat {seat} turn {state['turn']}: {err}"
            break
        uses.update(used(state, action, events, held if seat == 1 else {}))
    winner = state["winner"] if state["phase"] == "game_over" and not state["draw"] else 0
    return {"id": deck["id"], "winner": winner, "turns": state["turn"], "seen": seen, "uses": uses, "refused": refused,
            "reason": state.get("reason")}


def summary(deck: dict, games: list[dict]) -> str:
    """A deck's line: its record, its turns, and what it drew without playing."""
    wins = Counter(g["winner"] for g in games if not g["refused"])
    seen = set().union(*(g["seen"] for g in games))
    uses = sum((g["uses"] for g in games), Counter())
    idle = [n for n, _ in deck["cards"] if n in seen and (n, "played") not in uses]
    notes = [n + (" (counter only)" if (n, "counter") in uses else "") for n in idle]
    undrawn = [n for n, _ in deck["cards"] if n not in seen and (n, "played") not in uses]
    return (f"{deck['id']} {core.CARDS[deck['leader']]['name']}: {wins[1]} won, {wins[2]} lost, {wins[0]} drawn; "
            f"turns {[g['turns'] for g in games]}; never played {notes or 'none'}; never drawn {undrawn or 'none'}; "
            f"refused {[g['refused'] for g in games if g['refused']] or 'none'}")


###############
# Play and report
###############

STARTED = time.perf_counter()
DECKS = json.loads((WEB / "tournaments.json").read_text(encoding="utf-8"))["decks"][PART - 1::PARTS]
RIVAL = next(d for d in json.loads((WEB / "formats.json").read_text(encoding="utf-8"))["decks"] if d["id"] == STARTER)
with multiprocessing.get_context("fork").Pool(PROCS) as POOL:
    PLAYED = POOL.map(match, [(d, RIVAL, SEED_BASE + i) for d in DECKS for i in range(GAMES)], chunksize=1)
for DECK in DECKS:
    print(summary(DECK, [g for g in PLAYED if g["id"] == DECK["id"]]))
print(f"eval_decks: part {PART}/{PARTS}, {len(PLAYED)} matches against {STARTER}, {time.perf_counter() - STARTED:.0f} s")
