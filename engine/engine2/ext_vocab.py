"""Engine v2 vocabulary additions (effects.md 2.6, work item E6) that need more than a field read by the core: the
for_each and reveal_hand steps, the history condition over this turn's event log, the same_name_as and
different_color_from selector filters, and forced attack targets (restrict attack_other_than). Each registers in a
core registry; the set rules (distinct_names, total), the counter op and the event filters live in core and ops.
"""

###############
# Imports and constants
###############

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core, game, ops

###############
# Steps: for_each, reveal_hand
###############


@core.op("for_each")
def op_for_each(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Run the steps once per card of 'over' (picked if it has a quantity), that card bound to 'as' and 'it'."""
    ids = core.pick(state, f, step["over"], "t", chooser=ops.chooser_of(f, step))
    if ids is None:
        return "wait"
    base, cur = core.here(f), f["stack"][-1]
    cur["i"] += 1
    for iid in reversed(ids):  # the first card's pass runs first
        f["stack"].append({"ab": cur.get("ab"), "at": base + ["steps"], "i": 0,
                           "bind": {"vars": {step["as"]: [iid]} if step.get("as") else {}, "it": [iid]}})
    return "child"


@core.op("reveal_hand")
def op_reveal_hand(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """A player reveals their whole hand (CR 11-2-2); the cards become 'revealed' for later steps."""
    p = core.player(state, ops.side_seat(f, step["side"]))
    ids = [c["iid"] for c in p["hand"]]
    f["last"] = {**f["last"], "revealed": ids}
    core.emit(state, ev, {"type": "reveal", "seat": p["seat"], "iids": ids})
    return "next"


###############
# This turn's event log and the history condition
###############


def history_conds(node: object) -> list[dict]:
    """Every history condition in a spec node (abilities, steps, nested conditions)."""
    if isinstance(node, dict):
        return ([node] if node.get("op") == "history" else []) + [c for v in node.values() for c in history_conds(v)]
    return [c for v in node for c in history_conds(v)] if isinstance(node, list) else []


HISTORY_TYPES = frozenset(t for spec in [*core.SPECS.values(), *filter(None, core.SELF_CHECK[0].values())]
                          for c in history_conds(spec["abilities"])
                          for t in core.TIMINGS[c["event"]][0])  # ponytail: what loaded specs read; all if needed


def log_event(state: dict, ev: list[dict], seat: int, e: dict) -> None:
    """Keep this turn's events of the types a history condition reads; a new turn starts an empty log."""
    if e["type"] == "start_of_turn":
        state["history"] = []
    elif e["type"] in HISTORY_TYPES:
        state.setdefault("history", []).append(json.loads(json.dumps(e)))


@core.cond("history")
def c_history(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """This turn's events of a timing (effects.md 3.5): side, card filter, caused by this card, counted and compared."""
    types, matcher = core.TIMINGS[c["event"]]
    me, src = ctx["controller"], core.src_iid(ctx)
    obj = core.src_obj(state, ctx) or {"iid": src}
    stub = {"event": {k: c[k] for k in ("side", "filter", "by") if k in c}}  # by: "trashed by an effect"
    count = sum(1 for e in state.get("history", []) if e["type"] in types and matcher(state, stub, me, obj, e)
                and core.event_ok(state, stub, me, obj, e)
                and (not c.get("by_this_card") or (e.get("cause") or {}).get("source") == src))
    return core.compare(count, c.get("cmp", ">="), c.get("n", 1))


###############
# Selector filters: same_name_as, different_color_from
###############


def bound_cards(state: dict, ctx: dict, ref: str) -> list[dict]:
    """The cards a ref names now (it, paid, revealed)."""
    return [h[2] for h in (core.locate(state, i) for i in core.ref_ids(state, ctx, ref)) if h]


@core.filt("same_name_as")
def f_same_name_as(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Shares a card name with the bound card ("the same card name as the trashed card")."""
    names = {n for card in bound_cards(state, ctx, want) for n in core.names_of(card["num"])}
    return bool(names & set(core.names_of(obj["num"])))


@core.filt("different_color_from")
def f_different_color_from(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Shares no color with the bound card ("a different color than the returned Character", CR 2-3-5)."""
    colors = {c for card in bound_cards(state, ctx, want) for c in core.info(card["num"])["colors"]}
    return bool(colors) and not colors & set(core.info(obj["num"])["colors"])


###############
# Forced attack targets (restrict attack_other_than)
###############


def forced_targets(state: dict, ev: list[dict], seat: int, info: dict) -> None:
    """'Cannot attack any card other than X': an attacker under such a restriction keeps only X as a target."""
    hit = info["hit"]
    found = [(r["except"], r["ctx"]) for r in core.rows(state, "restrict")
             if r["what"] == "attack_other_than" and core.row_covers(state, r, *hit, 0)]
    found += [(m["except"], ctx) for m, ctx in core.mods(state, frozenset({"restrict"}), *hit, 0)
              if m["what"] == "attack_other_than"]
    for sel, ctx in found:
        allowed = {h[2]["iid"] for h in core.matches(state, ctx, sel)}
        info["targets"] = [t for t in info["targets"] if t in allowed]


core.add_hook("attack_targets", forced_targets)
if HISTORY_TYPES:
    core.add_hook("event", log_event)

###############
# Self-check: each addition on a scratch slice state
###############

CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
(CHECK_DECK_1, CHECK_LEAD_1), (CHECK_DECK_2, CHECK_LEAD_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
VS = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
VS.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
LEAD, ZORO, NAMI = core.player(VS, 1)["leader"][0], core.grab(VS, 1, "ST01-013"), core.grab(VS, 1, "ST01-007")
EACH = [{"op": "for_each", "over": {"side": "you", "cat": ["character"]}, "as": "c",
         "steps": [{"op": "power", "target": {"in": "c"}, "amount": 1000, "until": "this_turn"}]}]
BEFORE = [core.power(VS, c["iid"]) for c in (LEAD, ZORO, NAMI)]
core.push_frame(VS, 1, LEAD, steps=EACH)
ops.settle(VS, [], [])
assert [core.power(VS, c["iid"]) for c in (LEAD, ZORO, NAMI)] == [BEFORE[0], BEFORE[1] + 1000, BEFORE[2] + 1000]
SHOWN = []
core.push_frame(VS, 1, LEAD, steps=[{"op": "reveal_hand", "side": "opponent"}])
ops.settle(VS, SHOWN, [])
assert SHOWN[-1]["type"] == "reveal" and SHOWN[-1]["iids"] == [c["iid"] for c in core.player(VS, 2)["hand"]]
CTX = {**core.ctx_of(1, LEAD), "last": {"it": [ZORO["iid"]]}}
TWIN = core.grab(VS, 1, "ST01-013", "hand")
assert core.obj_ok(VS, CTX, {"same_name_as": "it"}, 1, "hand", TWIN)
assert not core.obj_ok(VS, CTX, {"same_name_as": "it"}, 1, "characters", NAMI)
GREEN = core.grab(VS, 2, "ST02-002")  # an ST-02 card is green, red Zoro's other color
assert core.obj_ok(VS, CTX, {"different_color_from": "it"}, 2, "characters", GREEN)
assert not core.obj_ok(VS, CTX, {"different_color_from": "it"}, 1, "characters", NAMI)
VS["history"] = [{"type": "ko", "seat": 2, "iid": GREEN["iid"], "num": GREEN["num"], "cause": {
    "kind": "effect", "source": LEAD["iid"], "controller": 1}}]
KO_LOG = {"op": "history", "event": "ko", "side": "opponent", "filter": {"cat": ["character"]}}
LEAD_CTX, ZORO_CTX = core.ctx_of(1, LEAD), core.ctx_of(1, ZORO)
assert c_history(VS, LEAD_CTX, KO_LOG, 0) and not c_history(VS, LEAD_CTX, {**KO_LOG, "side": "you"}, 0)
assert c_history(VS, LEAD_CTX, {**KO_LOG, "by_this_card": True}, 0)
assert c_history(VS, LEAD_CTX, {**KO_LOG, "by": "effect"}, 0), "the logged K.O. was caused by an effect"
assert not c_history(VS, LEAD_CTX, {**KO_LOG, "by": "opponent_effect"}, 0), "by the reader's own effect"
assert not c_history(VS, ZORO_CTX, {**KO_LOG, "by_this_card": True}, 0), "another card's K.O. is not this card's"
log_event(VS, [], 0, {"type": "start_of_turn", "seat": 2})
assert VS["history"] == [] and not c_history(VS, LEAD_CTX, KO_LOG, 0), "a new turn empties the log"
VS.update(active=2, turns={"1": 2, "2": 2})
for CARD in core.player(VS, 1)["characters"]:
    CARD["rested"] = True
core.add_row(VS, {"kind": "restrict", "what": "attack_other_than", "filter": {"side": "opponent", "cat": [
    "leader", "character"]}, "except": {"ref": "self"}, "source": [ZORO["iid"], ZORO["oid"]], "controller": 1,
                  "ctx": ZORO_CTX, "until": core.until_of(VS, "this_turn", 1)})
TARGETS = {a["target"] for a in game.attack_actions(VS, 2)}
assert TARGETS == {ZORO["iid"]}, f"forced to attack Zoro only: {TARGETS}"
core.check_invariants(VS)
core.overlay(*CHECK_SAVED)
print(f"engine2.ext_vocab: self-check passed; ops for_each, reveal_hand; condition history (logs "
      f"{sorted(HISTORY_TYPES)}); filters same_name_as, different_color_from; forced attack targets")
