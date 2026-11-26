"""Engine v2 vocabulary of lane engine-op18 (OP-18, grandline_program 4.2): the step activate_trigger, "Activate the
[Trigger] effect of the revealed card". Each card its target names has its [Trigger] ability run as a new effect of
the step's controller with that card as the source: a [Trigger] is activated (a trigger_used event, so "When a
[Trigger] activates" fires), the card stays in its area unless its own [Trigger] moves it (the trash after resolution
of CR 10-1-5-3 is for a [Trigger] activated on taking damage, the card then in no area), and "Play this card" plays it
from where it is. A card with no [Trigger], or whose [Trigger] cannot be paid or is negated, does nothing (CR 1-3-2,
8-3-1-3, 8-2-1-1). It fills core.OPS; schema.json carries the op additively at version 1. "All Stage cards in your
hand have a +3000 Counter" needs no op: core.counter_at reads a 'counter' effect on any card it covers and
game.counter_actions offers every non-Event card with a Counter (CR 1-3-1 over 2-10-2); the self-check proves both.
"""

###############
# Imports and constants
###############

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core, game, ops

OP = "activate_trigger"  # the step op this module registers (schema $defs.step)
USED = "trigger_used"    # the event a [Trigger] activation emits (core timing trigger_activated)
STAGE_COUNTER = 3000     # the self-check's Counter grant

###############
# Step: activate_trigger
###############


def usable_trigger(state: dict, seat: int, hit: tuple) -> dict | None:
    """The card's [Trigger] ability if seat can activate it now: it has one, unnegated, conditions met, cost payable."""
    ab = next(iter(core.abilities(hit[2]["num"], "trigger")), None)
    if ab is None or core.negated(state, *hit):  # nothing to activate (CR 1-3-2); a negated effect (CR 8-2-1-1)
        return None
    ctx = core.ctx_of(seat, hit[2])
    ok = core.conds_ok(state, ctx, ab.get("conditions", [])) and core.can_pay(state, ctx, ab.get("cost", []))
    return ab if ok else None  # conditions (CR 8-4-1-1) and a cost paid in full (CR 8-3-1-3)


@core.op(OP)
def op_activate_trigger(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Activate the target cards' [Trigger] effects, each a new effect of this controller from its card where it is."""
    ids = core.pick(state, f, step["target"], "t", default="hand")
    if ids is None:
        return "wait"
    seat = f["controller"]
    found = [(h[2], ab) for h in ops.hits(state, ids) if (ab := usable_trigger(state, seat, h))]
    if not found:
        return "next"
    f["stack"][-1]["i"] += 1
    for obj, _ in found:
        core.emit(state, ev, {"type": USED, "seat": seat, "iid": obj["iid"], "num": obj["num"]})
    for obj, ab in reversed(found):                       # the first card's [Trigger] resolves first
        ask = bool(ab.get("optional") or ab.get("cost"))  # a "You may ...:" cost asks first, as a queued [Trigger]
        core.push_frame(state, seat, obj, ab["id"], event=f["event"], ask=ask)
    return "child"


###############
# Check helpers: fixture records, a Counter Step, a reveal from the hand
###############


def fixture(num: str, ability: dict) -> dict:
    """A one-ability fixture record of a slice card (its id <number>#1)."""
    return {"number": num, "name": core.info(num)["name"], "text_hash": "check", "status": "agent",
            "abilities": [{"id": f"{num}#1", "source": "effect", "line": 0, **ability}]}


def counter_step(deck_1: list[str], deck_2: list[str], lead_1: str, lead_2: str) -> dict:
    """A scratch state with empty hands: seat 2's Leader attacks seat 1's Leader, in the Counter Step."""
    state = core.new_state(deck_1, deck_2, lead_1, lead_2, 5, dealt=False)
    state.update(phase="main", turn=4, active=2, first=1, turns={"1": 2, "2": 2})
    att, tgt = core.player(state, 2)["leader"][0], core.player(state, 1)["leader"][0]
    att["rested"] = True
    state["battle"] = {"seat": 2, "attacker": att["iid"], "target": tgt["iid"], "att": [att["iid"], att["oid"]],
                       "tgt": [tgt["iid"], tgt["oid"]], "step": "counter", "blocker": None, "reached": False}
    return state


def offered_counters(state: dict) -> set[int]:
    """iids of the Counter Step's value counters (the actions with a target)."""
    return {a["iid"] for a in game.counter_actions(state) if "target" in a}


def reveal_and_activate(state: dict, lead: dict, card: dict) -> list[dict]:
    """Seat 1 reveals card from its hand and activates its [Trigger] (decisions answered first-listed); the events."""
    events = []
    core.push_frame(state, 1, lead, steps=[{"op": "reveal", "zone": "hand", "side": "you",
                                            "target": {"up_to": 1, "side": "you", "zone": "hand"}},
                                           {"op": OP, "target": {"ref": "revealed"}}])
    ops.settle(state, events, [{"kind": "choose", "targets": [card["iid"]]}])
    return events


###############
# Self-check: a Counter on a Stage in hand, then activate_trigger, on scratch slice states
###############

CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
(CHECK_DECK_1, CHECK_LEAD_1), (CHECK_DECK_2, CHECK_LEAD_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
STAGE = next(n for n in sorted(set(CHECK_DECK_1)) if core.info(n)["category"] == "stage")
CHARACTERS = sorted({n for n in CHECK_DECK_1 if core.info(n)["category"] == "character"
                     and not core.abilities(n, "trigger")})
PRINTED = next(n for n in CHARACTERS if core.info(n)["counter"])
# Counter on a Stage in hand: its controller's hand only, while the Leader's effect is valid
LEAD_SAVED = core.overlay({CHECK_LEAD_1: fixture(CHECK_LEAD_1, {"kind": "permanent", "modifiers": [
    {"op": "counter", "target": {"side": "you", "zone": "hand", "cat": ["stage"]}, "amount": STAGE_COUNTER}]})})
VS = counter_step(CHECK_DECK_1 + [STAGE], CHECK_DECK_2 + [STAGE], CHECK_LEAD_1, CHECK_LEAD_2)
LEAD_1, LEAD_2 = core.player(VS, 1)["leader"][0], core.player(VS, 2)["leader"][0]
OWN, OPP = core.grab(VS, 1, STAGE, "hand"), core.grab(VS, 2, STAGE, "hand")
PLACED, CHAR = core.grab(VS, 1, STAGE, "stage"), core.grab(VS, 1, PRINTED, "hand")
assert core.counter_at(VS, 1, OWN) == STAGE_COUNTER, "a Stage in the Leader's controller's hand has the Counter"
assert core.counter_at(VS, 2, OPP) == 0, "'your hand': the opponent's Stage has none"
assert core.counter_at(VS, 1, PLACED) == 0, "'in your hand': a Stage on the field has none"
assert core.counter_at(VS, 1, CHAR) == core.info(PRINTED)["counter"], "a Character keeps its printed Counter"
assert core.obj_ok(VS, core.ctx_of(1, LEAD_1), {"has_counter": True}, 1, "hand", OWN), "has_counter reads it too"
assert offered_counters(VS) == {OWN["iid"], CHAR["iid"]}, "the Counter Step offers the Stage like a Character"
BEFORE = core.power(VS, LEAD_1["iid"])
STAGE_EV = game.apply(VS, 1, {"kind": "counter", "iid": OWN["iid"], "target": LEAD_1["iid"]})
assert core.find(VS, OWN["iid"])[1] == "trash" and core.power(VS, LEAD_1["iid"]) == BEFORE + STAGE_COUNTER
assert {"type": "counter", "seat": 1, "iid": OWN["iid"], "target": LEAD_1["iid"], "amount": STAGE_COUNTER} in STAGE_EV
SECOND = core.grab(VS, 1, STAGE, "hand")
core.add_row(VS, {"kind": "negate", "targets": [[LEAD_1["iid"], LEAD_1["oid"]]], "source": [LEAD_2["iid"], LEAD_2[
    "oid"]], "controller": 2, "ctx": core.ctx_of(2, LEAD_2), "until": core.until_of(VS, "this_turn", 2)})
assert core.counter_at(VS, 1, SECOND) == 0 and SECOND["iid"] not in offered_counters(VS), (
    "the Leader's effect negated: no Counter (CR 8-2-1-1)")
VS["effects"] = [r for r in VS["effects"] if r["kind"] != "negate"]
assert core.counter_at(VS, 1, SECOND) == STAGE_COUNTER, "the negation gone: the Counter is back"
core.overlay(*LEAD_SAVED)
assert core.counter_at(VS, 1, SECOND) == 0 and SECOND["iid"] not in offered_counters(VS), (
    "a Leader without the effect: only Characters have a Counter (CR 2-10-2)")
core.check_invariants(VS)
# activate_trigger: a [Trigger] runs from the hand and the card stays; none or unpayable: nothing; "Play this card"
DRAWER, PLAIN, COSTLY, WATCHER = CHARACTERS[:4]
PLAYER = next(n for n in sorted(set(CHECK_DECK_2)) if [s for a in core.abilities(n, "trigger") for s in a["steps"]]
              == [{"op": "play", "target": {"ref": "self"}}])
FIX_SAVED = core.overlay({
    DRAWER: fixture(DRAWER, {"source": "trigger", "kind": "trigger", "steps": [{"op": "draw", "n": 1}]}),
    COSTLY: fixture(COSTLY, {"source": "trigger", "kind": "trigger", "steps": [{"op": "draw", "n": 1}],
                             "cost": [{"op": "discard", "side": "you", "n": 9}]}),
    WATCHER: fixture(WATCHER, {"kind": "auto", "timing": "trigger_activated", "steps": [{"op": "draw", "n": 1}]})})
TS = core.new_state(CHECK_DECK_1 + [PLAYER], CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 7, dealt=False)
TS.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
TS_LEAD, HAND_1 = core.player(TS, 1)["leader"][0], core.player(TS, 1)["hand"]
SHOWN = [core.grab(TS, 1, n, "hand") for n in (DRAWER, PLAIN, COSTLY, PLAYER)]
core.grab(TS, 1, WATCHER)
SIZE = len(HAND_1)
DRAW_EV = reveal_and_activate(TS, TS_LEAD, SHOWN[0])
assert len(HAND_1) == SIZE + 1 and core.find(TS, SHOWN[0]["iid"])[1] == "hand", "drew 1; the card stays in the hand"
assert {"type": USED, "seat": 1, "iid": SHOWN[0]["iid"], "num": DRAWER} in DRAW_EV
assert [e["ab"] for e in TS["queue"]["1"]] == [f"{WATCHER}#1"], "'When a [Trigger] activates' fired"
TS["queue"]["1"] = []
for CARD in SHOWN[1:3]:
    SIZE = len(HAND_1)
    assert not any(e["type"] == USED for e in reveal_and_activate(TS, TS_LEAD, CARD)) and len(HAND_1) == SIZE, (
        "no [Trigger], or one whose cost cannot be paid: nothing (CR 1-3-2, 8-3-1-3)")
assert not TS["queue"]["1"] and not TS["frames"]
PLAY_EV = reveal_and_activate(TS, TS_LEAD, SHOWN[3])
assert core.find(TS, SHOWN[3]["iid"])[1] == "characters", "'Play this card' played it from the hand"
assert any(e["type"] == USED for e in PLAY_EV) and not TS["frames"]
core.check_invariants(TS)
core.overlay(*FIX_SAVED)
core.overlay(*CHECK_SAVED)
print(f"engine2.ext_op18: self-check passed; op {OP} (a [Trigger] run from the hand, the card kept, '{USED}' "
      f"emitted, none or unpayable does nothing, 'Play this card' plays it); a {STAGE_COUNTER} Counter on a Stage in "
      f"hand (own hand only, offered and spent in the Counter Step, gone while the Leader is negated)")
