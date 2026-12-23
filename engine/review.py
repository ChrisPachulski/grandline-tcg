"""Match review: replay a finished game's transcript and mark the turns where one seat lost the most winning chance.

Usage: review.py <transcript.json> <seat 1|2> [top=3] [out=path.json]

At every decision the seat had more than one answer to, engine2/ai_public.py's `admiral` level ranks the answers from
what that seat could see (the opponent's hidden cards are guessed, never read) and the value model turns each into a
winning chance. A decision's loss is the best answer's chance minus the chance of the answer played, each taken with
the best the seat could still do afterwards that turn; a turn's loss is the sum over its decisions. The review lists every turn, marks the `top` turns with the largest loss, and for each
marked turn names the costliest decision: what was played and what the review would have played. `chance` is the
value model's reading of the true position at the end of each turn (both hands open: the game is over).
"""

###############
# Imports and constants
###############

import json
import os
import statistics
import sys
import time
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))
if Path(sys.argv[0]).name == "review.py":     # run as a tool: skip the engine's import self-checks
    os.environ.setdefault("GRANDLINE_SKIP_CHECKS", "1")

from engine2 import ai, ai_public, core, game

REVIEW = {**ai_public.ADMIRAL, **ai.NO_RUSH, "plans": 12}  # count-bound: the same review on any machine
QUICK = {**ai_public.ADMIRAL_FAST, "plans": 6}             # a coarser review in a few seconds (serve.py's quick)
NOISE_FLOOR = 0.01                            # a smaller gap between two answers is not counted as a loss
MARK_FLOOR = 0.02                             # a turn is marked only if it lost at least this much winning chance
WORDS = {"end_turn": "End the turn", "no_block": "Do not block", "no_counter": "Do not counter", "keep": "Keep the hand",
         "mulligan": "Take a mulligan"}


###############
# Words for actions
###############


def name_of(state: dict, iid: int) -> str:
    """The name of a card the action names (the seat's own card or a card on the table)."""
    hit = core.locate(state, iid)
    return core.info(hit[2]["num"])["name"] if hit else "a card"


def describe(state: dict, action: dict) -> str:
    """An action in plain words."""
    kind = action["kind"]
    if kind in WORDS:
        return WORDS[kind]
    if kind == "play":
        return f"Play {name_of(state, action['iid'])}"
    if kind == "attack":
        return f"Attack {name_of(state, action['target'])} with {name_of(state, action['iid'])}"
    if kind == "give_don":
        return f"Give a DON!! to {name_of(state, action['target'])}"
    if kind == "activate":
        return f"Use the effect of {name_of(state, action['iid'])}"
    if kind == "block":
        return f"Block with {name_of(state, action['iid'])}"
    if kind == "counter":
        return f"Counter with {name_of(state, action['iid'])}"
    return f"Answer: {kind}"


###############
# One decision and the whole game
###############


def chance(value: float) -> float:
    """An admiral value (winning chance plus a small slope) as a winning chance."""
    return max(0.0, min(1.0, value))


def value_after(state: dict, seat: int, action: dict, lim: dict) -> float:
    """The value of an answer with the best the seat can still do after it this turn: on each sample, play it, then
    beam over the rest of the turn (a Main Phase answer) or roll the decision out (any other answer)."""
    main = game.pending(state)["kind"] == "main"
    samples = [ai_public.determinize(state, seat, k) for k in range(lim["samples" if main else "sub_samples"])]
    if not main:
        return statistics.fmean(ai_public.trial(s, seat, [action], lim) for s in samples)
    if action["kind"] == "end_turn":  # the position as it stands, read as every plan's end is: the turn ends here
        return statistics.fmean(ai_public.score(s, seat, lim) for s in samples)
    values = []
    for sample in samples:
        after = ai_public.follow(sample, seat, [action], lim)
        rest = ai_public.beam(after, seat, lim, time.perf_counter() + lim["main_beam"]) if ai.my_main(after, seat) else []
        values.append(max([v for v, _, _ in rest] + [ai_public.score(after, seat, lim)]))
    return statistics.fmean(values)


def judge(state: dict, seat: int, action: dict, lim: dict) -> dict:
    """Best answer, played answer and the winning chance between them at one decision. The two are valued the same
    way (value_after), so an answer that only starts a longer line is not charged for the line's later steps."""
    options, saved = ai_public.ranked(state, seat, lim), dict(ai.AI_WEIGHTS)
    best = options[0][1][0] if options[0][1] else {"kind": "end_turn"}
    row = {"kind": game.pending(state)["kind"], "played": describe(state, action), "better": describe(state, best)}
    if best == action:
        return {**row, "chance_best": chance(options[0][0]), "chance_played": chance(options[0][0]), "lost": 0.0}
    ai.AI_WEIGHTS.update(lim.get("weights", {}))
    try:
        top, played = value_after(state, seat, best, lim), value_after(state, seat, action, lim)
    finally:
        ai.AI_WEIGHTS.update(saved)
    lost = chance(top) - chance(played)
    return {**row, "chance_best": chance(top), "chance_played": chance(played), "lost": lost if lost >= NOISE_FLOOR else 0.0}


def review(transcript: dict, seat: int, top: int = 3, lim: dict | None = None) -> dict:
    """Every turn's lost winning chance for seat, the marked turns and the true-position chance after each turn
    (lim: the reviewing search's limits, REVIEW by default)."""
    lim = lim or REVIEW
    d1, d2 = transcript["decks"]
    state = game.new_game(list(d1["cards"]), list(d2["cards"]), d1["leader"], d2["leader"], transcript["seed"],
                          transcript["first"])
    if transcript.get("sealed"):
        state["sealed"] = list(transcript["sealed"])  # as serve.py started it
    turns: dict[int, dict] = {}
    curve = []
    for entry in transcript["actions"]:
        who, action = entry["seat"], entry["action"]
        pend = game.pending(state)
        if who == seat and pend["kind"] not in ("mulligan", "first_player") and len(game.legal_actions(state, seat)) > 1:
            row = {"step": entry["step"], **judge(state, seat, action, lim)}
            turn = turns.setdefault(state["turn"], {"turn": state["turn"], "own_turn": state["active"] == seat,
                                                    "lost": 0.0, "decisions": 0, "worst": None})
            turn["lost"] += row["lost"]
            turn["decisions"] += 1
            if row["lost"] > 0 and (turn["worst"] is None or row["lost"] > turn["worst"]["lost"]):
                turn["worst"] = row
        if action["kind"] == "end_turn":
            curve.append({"turn": state["turn"], "chance": ai_public.win_chance(state, seat)})
        game.apply(state, who, action)
    rows = [turns[t] for t in sorted(turns)]
    marked = sorted((r for r in rows if r["lost"] >= MARK_FLOOR), key=lambda r: -r["lost"])[:top]
    winner = state["winner"] if state["phase"] == "game_over" and not state["draw"] else 0
    return {"seat": seat, "winner": winner, "won": winner == seat, "turns": rows,
            "marked": [r["turn"] for r in marked], "total_lost": sum(r["lost"] for r in rows), "chance": curve}


def report(result: dict) -> str:
    """The review as lines of text."""
    head = (f"review: seat {result['seat']} {'won' if result['won'] else 'did not win'}; "
            f"{result['total_lost']:.2f} winning chance lost over {len(result['turns'])} turns; "
            f"marked turns {result['marked']}")
    lines = [head]
    for row in result["turns"]:
        if row["turn"] in result["marked"] and row["worst"]:
            w = row["worst"]
            lines.append(f"  turn {row['turn']} ({'own' if row['own_turn'] else 'their'} turn): lost {row['lost']:.2f}; "
                         f"worst at step {w['step']}: played \"{w['played']}\" ({w['chance_played']:.2f}), "
                         f"better \"{w['better']}\" ({w['chance_best']:.2f})")
    return "\n".join(lines)


###############
# Command line
###############

if len(sys.argv) > 2 and Path(sys.argv[0]).name == "review.py":
    OPTIONS = dict(a.split("=", 1) for a in sys.argv[3:])
    RESULT = review(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), int(sys.argv[2]),
                    int(OPTIONS.get("top", "3")))
    if "out" in OPTIONS:
        Path(OPTIONS["out"]).write_text(json.dumps(RESULT, indent=1), encoding="utf-8")
    print(report(RESULT))
elif Path(sys.argv[0]).name == "review.py":
    sys.exit(__doc__)
