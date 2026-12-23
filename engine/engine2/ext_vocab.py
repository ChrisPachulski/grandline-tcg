"""Engine v2 vocabulary extensions: the for_each, reveal_hand and activate_trigger steps; the history and
once_per_turn_used conditions; the same_name_as, different_color_from and not_keyword selector filters; and forced
attack targets (restrict attack_other_than). Each registers in a core registry with zero hardcoded card numbers.
"""

###############
# Imports and constants
###############

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core, game, ops

ACTIVATE_TRIGGER_OP = "activate_trigger"  # step op (schema $defs.step)
TRIGGER_USED = "trigger_used"             # event emitted when a [Trigger] activates
OPT_COND = "once_per_turn_used"           # condition op (schema $defs.condition)
CHECK_KEYWORD = "Blocker"                 # keyword used in self-check
STAGE_COUNTER = 3000                      # counter grant used in self-check

###############
# Steps: for_each, reveal_hand, activate_trigger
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
    ids = ops.shown_hand(state, p)
    f["last"] = {**f["last"], "revealed": ids}
    core.emit(state, ev, {"type": "reveal", "seat": p["seat"], "iids": ids})
    return "next"


def usable_trigger(state: dict, seat: int, hit: tuple[int, str, dict]) -> dict | None:
    """The card's [Trigger] ability if seat can activate it now: it has one, unnegated, conditions met, cost payable."""
    ab = next(iter(core.abilities(hit[2]["num"], "trigger")), None)
    if ab is None or core.negated(state, hit[0], hit[1], hit[2]):
        return None
    ctx = core.ctx_of(seat, hit[2])
    ok = core.conds_ok(state, ctx, ab.get("conditions", [])) and core.can_pay(state, ctx, ab.get("cost", []))
    return ab if ok else None


@core.op(ACTIVATE_TRIGGER_OP)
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
        core.emit(state, ev, {"type": TRIGGER_USED, "seat": seat, "iid": obj["iid"], "num": obj["num"]})
    for obj, ab in reversed(found):
        ask = bool(ab.get("optional") or ab.get("cost"))
        core.push_frame(state, seat, obj, ab["id"], event=f["event"], ask=ask)
    return "child"


###############
# Conditions: history, once_per_turn_used
###############


def history_conds(node: object) -> list[dict]:
    """Every history condition in a spec node (abilities, steps, nested conditions)."""
    if isinstance(node, dict):
        return ([node] if node.get("op") == "history" else []) + [c for v in node.values() for c in history_conds(v)]
    return [c for v in node for c in history_conds(v)] if isinstance(node, list) else []


HISTORY_TYPES = frozenset(t for spec in [*core.SPECS.values(), *filter(None, core.SELF_CHECK[0].values())]
                          for c in history_conds(spec["abilities"])
                          for t in core.TIMINGS[c["event"]][0])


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
    stub = {"event": {k: c[k] for k in ("side", "filter", "by") if k in c}}
    count = sum(1 for e in state.get("history", []) if e["type"] in types and matcher(state, stub, me, obj, e)
                and core.event_ok(state, stub, me, obj, e)
                and (not c.get("by_this_card") or (e.get("cause") or {}).get("source") == src))
    return core.compare(count, c.get("cmp", ">="), c.get("n", 1))


def ability_id(num: str, k: int) -> str:
    """The id of a card's k-th ability record (effects.md 3.1: <number>#k)."""
    return f"{num}#{k}"


@core.cond(OPT_COND)
def c_once_per_turn_used(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """The source object's ability #k spent its [Once Per Turn] this turn; False once that object is gone (CR 3-1-6)."""
    hit = core.alive(state, ctx["src"]) if core.src_iid(ctx) else None
    return hit is not None and hit[2].get("opt", {}).get(ability_id(hit[2]["num"], c["ability"])) == state["turn"]


###############
# Selector filters: same_name_as, different_color_from, not_keyword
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


@core.filt("not_keyword")
def f_not_keyword(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Lacks the keyword now (CR 8-2: a negated card loses its printed ones; a granted one counts as had)."""
    return want not in core.keywords_at(state, seat, zone, obj, depth + 1)


###############
# Forced attack targets (restrict attack_other_than)
###############


def forced_targets(state: dict, ev: list[dict], seat: int, info: dict) -> None:
    """'Cannot attack any card other than X': an attacker under such a restriction keeps only X as a target."""
    hit: tuple[int, str, dict] = info["hit"]
    found = [(r["except"], r["ctx"]) for r in core.rows(state, "restrict")
             if r["what"] == "attack_other_than" and core.row_covers(state, r, hit[0], hit[1], hit[2], 0)]
    found += [(m["except"], ctx) for m, ctx in core.mods(state, frozenset({"restrict"}), hit[0], hit[1], hit[2], 0)
              if m["what"] == "attack_other_than"]
    for sel, ctx in found:
        allowed = {h[2]["iid"] for h in core.matches(state, ctx, sel)}
        info["targets"] = [t for t in info["targets"] if t in allowed]


core.add_hook("attack_targets", forced_targets)
if HISTORY_TYPES:
    core.add_hook("event", log_event)


###############
# Self-check: every vocabulary extension on scratch slice states
###############


def fixture_record(num: str, k: int, by: str, other: int) -> dict:
    """A replacement record of a [Once Per Turn] ability split by cause, blocked once the other record was used."""
    return {"id": ability_id(num, k), "source": "effect", "line": 0, "kind": "replacement", "once_per_turn": True,
            "optional": True, "conditions": [{"op": "not", "cond": {"op": OPT_COND, "ability": other}}],
            "replaces": {"event": "remove", "target": {"side": "you", "cat": ["character"]}, "by": by},
            "steps": [{"op": "draw", "n": 1}]}


def offered_ids(state: dict, process: str, hit: tuple[int, str, dict], cause: dict) -> list[str]:
    """Ability ids of the replacements core would offer for a process on hit."""
    return [c["ab"] for c in core.replacements(state, process, hit, cause) if not c.get("unusable")]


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
    """Seat 1 reveals card from its hand and activates its [Trigger]; returns the events."""
    events: list[dict] = []
    core.push_frame(state, 1, lead, steps=[{"op": "reveal", "zone": "hand", "side": "you",
                                            "target": {"up_to": 1, "side": "you", "zone": "hand"}},
                                           {"op": ACTIVATE_TRIGGER_OP, "target": {"ref": "revealed"}}])
    ops.settle(state, events, [{"kind": "choose", "targets": [card["iid"]]}])
    return events


if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    # op_activate_trigger passes over a [Trigger] whose cost cannot be paid without a question: were that ever up to the
    # face of a hidden card, the other seat would learn it (core.sealed_ask), so no such cost may exist unnoticed
    UNSEEN_COSTS = [i for i, a in core.ABILITY.items() if a["kind"] == "trigger" for s in a.get("cost", [])
                    if set(s.get("target", {})) - set(core.UNCONDITIONED) - {"ref"}
                    and s["target"].get("zone", "field") in core.SECRET_ZONES]
    assert not UNSEEN_COSTS, f"[Trigger] costs that read a hidden card: {UNSEEN_COSTS}"
    CHECK_SAVED = core.overlay(*core.SELF_CHECK)
    (CHECK_DECK_1, CHECK_LEAD_1), (CHECK_DECK_2, CHECK_LEAD_2) = core.deck_list("ST-01"), core.deck_list("ST-02")

    # a sealed hand is revealed in an order that does not say which card came last, whoever asked for it
    for SEALED_SEATS in ([1, 2], []):
        ORDERS = []
        for TURNED in (1, -1):
            RS = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
            RS["sealed"] = SEALED_SEATS
            RP = core.player(RS, 2)
            RP["hand"], RP["deck"] = RP["deck"][:6][::TURNED], RP["deck"][6:]
            RF, RE = core.push_frame(RS, 1, core.player(RS, 1)["leader"][0], steps=[]), []
            op_reveal_hand(RS, RE, RF, {"op": "reveal_hand", "side": "opponent"})
            ORDERS.append((RE[0]["iids"], [c["iid"] for c in RP["hand"]]))
        assert (ORDERS[0][0] == ORDERS[1][0] != ORDERS[0][1]) if SEALED_SEATS else all(a == b for a, b in ORDERS), ORDERS

    # 1. for_each, reveal_hand, same_name_as, different_color_from, history, forced_targets
    VS = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
    VS.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    LEAD, ZORO, NAMI = core.player(VS, 1)["leader"][0], core.grab(VS, 1, "ST01-013"), core.grab(VS, 1, "ST01-007")
    EACH = [{"op": "for_each", "over": {"side": "you", "cat": ["character"]}, "as": "c",
             "steps": [{"op": "power", "target": {"in": "c"}, "amount": 1000, "until": "this_turn"}]}]
    BEFORE = [core.power(VS, c["iid"]) for c in (LEAD, ZORO, NAMI)]
    core.push_frame(VS, 1, LEAD, steps=EACH)
    ops.settle(VS, [], [])
    assert [core.power(VS, c["iid"]) for c in (LEAD, ZORO, NAMI)] == [BEFORE[0], BEFORE[1] + 1000, BEFORE[2] + 1000]
    SHOWN: list[dict] = []
    core.push_frame(VS, 1, LEAD, steps=[{"op": "reveal_hand", "side": "opponent"}])
    ops.settle(VS, SHOWN, [])
    assert SHOWN[-1]["type"] == "reveal" and SHOWN[-1]["iids"] == [c["iid"] for c in core.player(VS, 2)["hand"]]
    CTX = {**core.ctx_of(1, LEAD), "last": {"it": [ZORO["iid"]]}}
    TWIN = core.grab(VS, 1, "ST01-013", "hand")
    assert core.obj_ok(VS, CTX, {"same_name_as": "it"}, 1, "hand", TWIN)
    assert not core.obj_ok(VS, CTX, {"same_name_as": "it"}, 1, "characters", NAMI)
    GREEN = core.grab(VS, 2, "ST02-002")
    assert core.obj_ok(VS, CTX, {"different_color_from": "it"}, 2, "characters", GREEN)
    assert not core.obj_ok(VS, CTX, {"different_color_from": "it"}, 1, "characters", NAMI)
    VS["history"] = [{"type": "ko", "seat": 2, "iid": GREEN["iid"], "num": GREEN["num"], "cause": {
        "kind": "effect", "source": LEAD["iid"], "controller": 1}}]
    KO_LOG = {"op": "history", "event": "ko", "side": "opponent", "filter": {"cat": ["character"]}}
    LEAD_CTX, ZORO_CTX = core.ctx_of(1, LEAD), core.ctx_of(1, ZORO)
    assert c_history(VS, LEAD_CTX, KO_LOG, 0) and not c_history(VS, LEAD_CTX, {**KO_LOG, "side": "you"}, 0)
    assert c_history(VS, LEAD_CTX, {**KO_LOG, "by_this_card": True}, 0)
    assert c_history(VS, LEAD_CTX, {**KO_LOG, "by": "effect"}, 0)
    assert not c_history(VS, LEAD_CTX, {**KO_LOG, "by": "opponent_effect"}, 0)
    assert not c_history(VS, ZORO_CTX, {**KO_LOG, "by_this_card": True}, 0)
    log_event(VS, [], 0, {"type": "start_of_turn", "seat": 2})
    assert VS["history"] == [] and not c_history(VS, LEAD_CTX, KO_LOG, 0)
    VS.update(active=2, turns={"1": 2, "2": 2})
    for CARD in core.player(VS, 1)["characters"]:
        CARD["rested"] = True
    core.add_row(VS, {"kind": "restrict", "what": "attack_other_than", "filter": {"side": "opponent", "cat": [
        "leader", "character"]}, "except": {"ref": "self"}, "source": [ZORO["iid"], ZORO["oid"]], "controller": 1,
                      "ctx": ZORO_CTX, "until": core.until_of(VS, "this_turn", 1)})
    assert {a["target"] for a in game.attack_actions(VS, 2)} == {ZORO["iid"]}
    core.check_invariants(VS)

    # 2. not_keyword
    NK = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
    NK.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    CHARS = sorted({n for n in CHECK_DECK_1 if core.info(n)["category"] == "character"})
    WITH = core.grab(NK, 1, next(n for n in CHARS if CHECK_KEYWORD in core.printed_keywords(n)))
    WITHOUT = core.grab(NK, 1, next(n for n in CHARS if CHECK_KEYWORD not in core.printed_keywords(n)))
    NK_LEAD = core.player(NK, 1)["leader"][0]
    NK_CTX = core.ctx_of(1, NK_LEAD)
    NK_SEL = {"cat": ["character"], "not_keyword": CHECK_KEYWORD}
    assert not core.obj_ok(NK, NK_CTX, NK_SEL, 1, "characters", WITH)
    assert core.obj_ok(NK, NK_CTX, NK_SEL, 1, "characters", WITHOUT)
    for KIND, CARD in (("keyword", WITHOUT), ("negate", WITH)):
        core.add_row(NK, {"kind": KIND, **({"keyword": CHECK_KEYWORD} if KIND == "keyword" else {}),
                          "targets": [[CARD["iid"], CARD["oid"]]], "source": [NK_LEAD["iid"], NK_LEAD["oid"]],
                          "controller": 1, "ctx": NK_CTX, "until": core.until_of(NK, "this_turn", 1)})
    assert core.obj_ok(NK, NK_CTX, NK_SEL, 1, "characters", WITH)
    assert not core.obj_ok(NK, NK_CTX, NK_SEL, 1, "characters", WITHOUT)
    core.check_invariants(NK)

    # 3. once_per_turn_used
    FIX = CHARS[0]
    VICTIM = next(n for n in CHARS if n != FIX and not core.abilities(n, "replacement"))
    FIX_SPEC = {"number": FIX, "name": core.info(FIX)["name"], "text_hash": "check", "status": "agent",
                "abilities": [fixture_record(FIX, 1, "battle", 2), fixture_record(FIX, 2, "opponent_effect", 1)]}
    FIX_SAVED = core.overlay({FIX: FIX_SPEC})
    OPT_S = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
    OPT_S.update(phase="main", turn=4, active=2, first=1, turns={"1": 2, "2": 2})
    SRC, PREY = core.grab(OPT_S, 1, FIX), core.grab(OPT_S, 1, VICTIM)
    OPP_LEAD = core.player(OPT_S, 2)["leader"][0]
    HIT = (1, "characters", PREY)
    BATTLE = {"kind": "battle", "source": OPP_LEAD["iid"], "controller": 2}
    OPP_EFF = {"kind": "effect", "source": OPP_LEAD["iid"], "controller": 2, "num": OPP_LEAD["num"]}
    OPT_CTX = core.ctx_of(1, SRC)
    assert offered_ids(OPT_S, "ko", HIT, BATTLE) == [ability_id(FIX, 1)]
    assert offered_ids(OPT_S, "remove", HIT, OPP_EFF) == [ability_id(FIX, 2)]
    SRC["opt"][ability_id(FIX, 1)] = OPT_S["turn"]
    assert offered_ids(OPT_S, "remove", HIT, OPP_EFF) == [] and offered_ids(OPT_S, "ko", HIT, BATTLE) == []
    OPT_S["turn"] += 1
    assert offered_ids(OPT_S, "remove", HIT, OPP_EFF) == [ability_id(FIX, 2)]
    core.check_invariants(OPT_S)
    core.overlay(*FIX_SAVED)

    # 4. activate_trigger and Stage counter in hand
    STAGE = next(n for n in sorted(set(CHECK_DECK_1)) if core.info(n)["category"] == "stage")
    NO_TRIG = sorted({n for n in CHECK_DECK_1 if core.info(n)["category"] == "character"
                      and not core.abilities(n, "trigger")})
    PRINTED = next(n for n in NO_TRIG if core.info(n)["counter"])
    LEAD_SAVED = core.overlay({CHECK_LEAD_1: fixture(CHECK_LEAD_1, {"kind": "permanent", "modifiers": [
        {"op": "counter", "target": {"side": "you", "zone": "hand", "cat": ["stage"]}, "amount": STAGE_COUNTER}]})})
    CS = counter_step(CHECK_DECK_1 + [STAGE], CHECK_DECK_2 + [STAGE], CHECK_LEAD_1, CHECK_LEAD_2)
    LEAD_1 = core.player(CS, 1)["leader"][0]
    OWN, CHAR = core.grab(CS, 1, STAGE, "hand"), core.grab(CS, 1, PRINTED, "hand")
    assert core.counter_at(CS, 1, OWN) == STAGE_COUNTER and offered_counters(CS) == {OWN["iid"], CHAR["iid"]}
    core.overlay(*LEAD_SAVED)
    core.check_invariants(CS)
    DRAWER, PLAIN, COSTLY, WATCHER = NO_TRIG[:4]
    PLAYER = next(n for n in sorted(set(CHECK_DECK_2)) if [s for a in core.abilities(n, "trigger") for s in a["steps"]]
                  == [{"op": "play", "target": {"ref": "self"}}])
    TRIG_SAVED = core.overlay({
        DRAWER: fixture(DRAWER, {"source": "trigger", "kind": "trigger", "steps": [{"op": "draw", "n": 1}]}),
        COSTLY: fixture(COSTLY, {"source": "trigger", "kind": "trigger", "steps": [{"op": "draw", "n": 1}],
                                 "cost": [{"op": "discard", "side": "you", "n": 9}]}),
        WATCHER: fixture(WATCHER, {"kind": "auto", "timing": "trigger_activated", "steps": [{"op": "draw", "n": 1}]})})
    TS = core.new_state(CHECK_DECK_1 + [PLAYER], CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 7, dealt=False)
    TS.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    TS_LEAD, HAND_1 = core.player(TS, 1)["leader"][0], core.player(TS, 1)["hand"]
    SHOWN_T = [core.grab(TS, 1, n, "hand") for n in (DRAWER, PLAIN, COSTLY, PLAYER)]
    core.grab(TS, 1, WATCHER)
    SIZE = len(HAND_1)
    DRAW_EV = reveal_and_activate(TS, TS_LEAD, SHOWN_T[0])
    assert len(HAND_1) == SIZE + 1 and core.find(TS, SHOWN_T[0]["iid"])[1] == "hand"
    assert {"type": TRIGGER_USED, "seat": 1, "iid": SHOWN_T[0]["iid"], "num": DRAWER} in DRAW_EV
    TS["queue"]["1"] = []
    PLAY_EV = reveal_and_activate(TS, TS_LEAD, SHOWN_T[3])
    assert core.find(TS, SHOWN_T[3]["iid"])[1] == "characters" and any(e["type"] == TRIGGER_USED for e in PLAY_EV)
    core.check_invariants(TS)
    core.overlay(*TRIG_SAVED)

    core.overlay(*CHECK_SAVED)
    print(f"engine2.ext_vocab: self-check passed; ops for_each, reveal_hand, {ACTIVATE_TRIGGER_OP}; "
          f"conditions history, {OPT_COND}; filters same_name_as, different_color_from, not_keyword; forced targets")
