"""Engine v2 suite (engine-1 lane): audits that every compiled, pilot and agent spec file loads onto the runtime's
vocabulary, plays 24 seeded AI-vs-AI ST-01/ST-02 games with the rules_gap 5.2 invariants after every action, and
proves the slice behaviours engine.py's check_rules/check_effects prove today, plus v2 rules, on effect records.
Growth-proof (D38): no count of today's corpus; every engine2 logic module, each ext_*.py included, is scanned for card
numbers; the slice behaviour checks run while the ST-01/ST-02 text is the text they were written for (SLICE_TEXT), and
an errata there skips them with a WARNING instead of failing. Read-only.
"""

###############
# Imports and constants
###############

import hashlib
import importlib
import json
import pkgutil
import re
import sys
import time
from collections import Counter
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import ai, core, ext_custom, ext_vocab, game, ops

SCHEMA = json.loads((core.SPEC_DIR / "schema.json").read_text(encoding="utf-8"))
CENSUS = json.loads((core.SPEC_DIR / "census.json").read_text(encoding="utf-8"))
CENSUS_STATUS = CENSUS["status"]
SLICE_NUMS = tuple(f"ST0{deck}-{n:03d}" for deck in (1, 2) for n in range(1, 18))  # the cards the checks below name
# sha1 of the slice cards' census text_hash values joined by spaces, 2026-10-25 (no errata on them yet)
SLICE_TEXT = "0bb74d4b5998"
CARD_NUMBER = re.compile(r"\b(?:ST|OP|EB|PRB)\d{2}-\d{3}\b|\bP-\d{3}\b")
SELF_CHECK_GAMES = 24
# `check.py K/N` plays only the games whose seed leaves K when divided by N, so the gate can play the 24 games in N
# processes side by side (K = 0..N-1 together play every seed once). Each such run still does the whole audit and every
# behaviour check. With no argument all 24 games are played here.
SHARD, SHARDS = map(int, sys.argv[1].split("/")) if len(sys.argv) > 1 else (0, 1)
assert 0 <= SHARD < SHARDS <= SELF_CHECK_GAMES, f"usage: check.py [K/N] with 0 <= K < N <= {SELF_CHECK_GAMES}"
DECK_PAIRS = (("ST-01", "ST-02"), ("ST-02", "ST-01"))
SELECTOR_KEYS = ("target", "to", "over", "while_attacking", "except", "by_filter")
RULE_OPS = {"alias": "names", "don_deck_size": "rules", "deck_out": "rules", "counter_grant": "counter_at",
            "deck_rule": "deck builder (S9)", "deck_any_number": "deck builder (S9)",
            "start_of_game": "start_rules at setup (R5)", "custom": "a rule hook of ext_custom (E7)"}
EFFECT_CARDS = ("ST01-001", "ST01-002", "ST01-004", "ST01-005", "ST01-007", "ST01-011", "ST01-012", "ST01-013",
                "ST01-014", "ST01-015", "ST01-016", "ST01-017", "ST02-001", "ST02-003", "ST02-005", "ST02-007",
                "ST02-008", "ST02-009", "ST02-010", "ST02-013", "ST02-014", "ST02-015", "ST02-016", "ST02-017")


###############
# Spec audit: every op, condition, selector key, ref, zone and duration has a handler
###############


def audit_selector(sel: dict, ref_ok: set[str], out: list[str], where: str) -> None:
    """Unknown selector keys, refs or zones of one selector (and its parts and numbers)."""
    for key, value in sel.items():
        if key not in core.FILTERS and key not in core.NOT_FILTERS:
            out.append(f"{where}: selector key {key}")
        if key in ("any_of", "all_of"):
            for part in value:
                audit_selector(part, ref_ok, out, where)
        if key in ("cost", "base_cost", "power", "base_power", "counter", "don_given"):
            audit_num(value[1], ref_ok, out, where)
        if key == "of" and isinstance(value, dict):
            audit_selector(value, ref_ok, out, where)
    if "ref" in sel and sel["ref"] not in ref_ok:
        out.append(f"{where}: ref {sel['ref']}")
    zone = sel.get("zone")
    if zone and zone not in core.ZONE_MAP and zone not in ("field", "looked", "revealed"):
        out.append(f"{where}: zone {zone}")
    if zone == "deck_top":  # ZONE_MAP reads it as the whole deck; 'the top N' is a look or reveal (translate-v04 4)
        out.append(f"{where}: selector zone deck_top")
    for cat in sel.get("cat", []):
        if cat not in core.CAT_ZONES:
            out.append(f"{where}: category {cat}")


def by_known(by: str, known: dict | tuple) -> bool:
    """An event 'by' the core reads: a known cause or from_<zone>."""
    return by in known or by.startswith("from_")


def audit_num(expr: int | dict, ref_ok: set[str], out: list[str], where: str) -> None:
    """Unknown parts of a num_expr."""
    if isinstance(expr, int):
        return
    if "count" in expr and isinstance(expr["count"], dict) and "var" not in expr["count"]:
        audit_selector(expr["count"], ref_ok, out, where)
    if "power_of" in expr:
        audit_selector(expr["power_of"], ref_ok, out, where)
    for part in expr.get("sum", []):
        audit_num(part, ref_ok, out, where)


def audit_conds(conds: list[dict], ref_ok: set[str], out: list[str], where: str) -> None:
    """Unknown condition ops and their selectors."""
    for c in conds:
        if c["op"] not in core.CONDITIONS:
            out.append(f"{where}: condition {c['op']}")
        if c["op"] == "history" and c.get("by") and not by_known(c["by"], core.EVENT_BY):
            out.append(f"{where}: history by {c['by']}")
        if "filter" in c:
            audit_selector(c["filter"], ref_ok, out, where)
        audit_conds(c.get("of", []) + ([c["cond"]] if "cond" in c else []), ref_ok, out, where)
        for side in ("left", "right"):
            if side in c:
                audit_num(c[side], ref_ok, out, where)


def audit_steps(steps: list[dict], ref_ok: set[str], durations: set[str], out: list[str], where: str) -> None:
    """Unknown step ops, durations and selectors, nested lists included."""
    for step in core.walk_steps(steps):
        if step["op"] not in core.OPS:
            out.append(f"{where}: op {step['op']}")
        if step.get("until") and step["until"] not in durations:
            out.append(f"{where}: duration {step['until']}")
        if step["op"] in ("restrict", "permit") and step.get("by") and step["by"] not in core.LIMIT_BY:
            out.append(f"{where}: restriction by {step['by']}")
        for key in SELECTOR_KEYS:
            if isinstance(step.get(key), dict):
                audit_selector(step[key], ref_ok, out, where)
        if step["op"] == "if":
            audit_conds(step["cond"], ref_ok, out, where)
        for key in ("n", "amount"):
            if key in step:
                audit_num(step[key], ref_ok, out, where)


def audit_spec(spec: dict, ref_ok: set[str], durations: set[str]) -> tuple[list[str], list[str]]:
    """(errors, pending engine-2 items) of one card spec."""
    errors, pending = [], []
    for ab in spec["abilities"]:
        where = ab["id"]
        if ab["kind"] == "auto" and ab["timing"] not in core.TIMINGS:
            errors.append(f"{where}: timing {ab['timing']}")
        if ab.get("timing_also") and ab["timing_also"] not in core.TIMINGS:
            errors.append(f"{where}: timing {ab['timing_also']}")
        for part in ("cost", "steps", "modifiers"):
            audit_steps(ab.get(part, []), ref_ok, durations, errors, where)
        audit_conds(ab.get("conditions", []), ref_ok, errors, where)
        event = ab.get("event", {})
        for part in [event] + event.get("any_of", []):
            for key in ("filter", "by_filter"):
                if key in part:
                    audit_selector(part[key], ref_ok, errors, where)
            if part.get("by") and not by_known(part["by"], core.EVENT_BY):
                errors.append(f"{where}: event by {part['by']}")  # core.event_by would raise at play time
        if ab["kind"] == "replacement":
            audit_selector(ab["replaces"]["target"], ref_ok, errors, where)
            if ab["replaces"]["event"] not in core.REPLACES:
                errors.append(f"{where}: replacement of {ab['replaces']['event']}")
            if ab["replaces"].get("by") and ab["replaces"]["by"] not in core.LIMIT_BY:
                errors.append(f"{where}: replacement by {ab['replaces']['by']}")
        hooked = {fn.__name__ for fns in core.HOOKS.values() for fn in fns}
        for rule in core.rule_list(ab):
            if rule["op"] not in RULE_OPS:
                errors.append(f"{where}: rule {rule['op']}")
            elif rule["op"] == "custom" and rule.get("fn") not in hooked:
                pending.append(f"{where}: rule custom {rule.get('fn', '')} (E7)".rstrip())
            if rule["op"] == "start_of_game":
                audit_steps(rule["steps"], ref_ok, durations, errors, where)
        pending += [f"{where}: custom step {s['fn']} (E7)" for part in ("cost", "steps")
                    for s in core.walk_steps(ab.get(part, [])) if s["op"] == "custom" and s["fn"] not in core.CUSTOM]
    return errors, pending


def ref_names() -> set[str]:
    """Selector refs core.ref_ids answers (every enum value of the schema tried on a real state)."""
    (deck_1, leader_1), (deck_2, leader_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    state = game.new_game(deck_1, deck_2, leader_1, leader_2, 1)
    ctx = core.ctx_of(1, core.player(state, 1)["leader"][0])
    names = SCHEMA["$defs"]["selector"]["properties"]["ref"]["enum"]
    ok = set()
    for name in names:
        try:
            core.ref_ids(state, ctx, name)
            ok.add(name)
        except KeyError:
            pass
    return ok


def handled_durations() -> set[str]:
    """Schema durations until_of reads (an unknown name would fall back to this turn)."""
    (deck_1, leader_1), (deck_2, leader_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    state = game.new_game(deck_1, deck_2, leader_1, leader_2, 1)
    fallback = core.until_of(state, "no_such_duration", 1)
    return {d for d in SCHEMA["$defs"]["duration"]["enum"]
            if d == "this_turn" or core.until_of(state, d, 1) != fallback}


def audit_all() -> dict:
    """Audit both spec files separately; schema ops, timings and durations the runtime does not cover."""
    ref_ok, durations = ref_names(), handled_durations()
    report = {}
    for path in core.SPEC_FILES:
        specs = json.loads(path.read_text(encoding="utf-8"))
        errors, pending = [], []
        for spec in specs:
            e, p = audit_spec(spec, ref_ok, durations)
            errors += e
            pending += p
        report[path.name] = {"specs": len(specs), "errors": errors, "pending": pending}
    schema_ops = {v for alt in SCHEMA["$defs"]["step"]["oneOf"] for v in
                  ([alt["properties"]["op"]["const"]] if "const" in alt["properties"]["op"]
                   else alt["properties"]["op"]["enum"])}
    report["schema_ops_unhandled"] = sorted(schema_ops - set(core.OPS))
    report["schema_timings_unhandled"] = sorted(set(SCHEMA["$defs"]["timing"]["enum"]) - set(core.TIMINGS))
    report["schema_conditions_unhandled"] = sorted(
        {alt["properties"]["op"].get("const") for alt in SCHEMA["$defs"]["condition"]["oneOf"]}
        - set(core.CONDITIONS) - {None})
    report["durations"] = sorted(durations)
    return report


###############
# AI games under invariants
###############


def play_game(seed: int) -> dict:
    """One AI-vs-AI game; the decks swap seats by seed parity and the first player by seed % 4."""
    deck_ids = DECK_PAIRS[seed % 2]
    (deck_1, leader_1), (deck_2, leader_2) = (core.deck_list(d) for d in deck_ids)
    state = game.new_game(deck_1, deck_2, leader_1, leader_2, seed, 1 if seed % 4 < 2 else 2)
    core.check_invariants(state)
    fired, kinds, started = Counter(), Counter(), time.perf_counter()
    while state["phase"] != "game_over":
        pend = game.pending(state)
        kinds[pend["kind"]] += 1
        act = ai.ai_choose(state, pend["seat"])
        assert game.is_legal(state, pend["seat"], act), f"seed {seed}: AI chose an illegal action {act}"
        events = game.apply(state, pend["seat"], act)
        core.check_invariants(state)
        assert state["turn"] <= game.SELF_CHECK_TURNS, f"seed {seed} passed the turn cap"
        fired.update(e["num"] for e in events if e["type"] == "effect" and e["what"] == "start")
    assert state["turns"]["1"] + state["turns"]["2"] == state["turn"], "per-seat turn counts add up"
    return {"seed": seed, "decks": deck_ids, "first": state["first"], "turns": state["turn"],
            "winner": deck_ids[state["winner"] - 1] if state["winner"] else "draw", "reason": state["reason"],
            "first_won": state["winner"] == state["first"], "fired": fired, "kinds": kinds,
            "seconds": time.perf_counter() - started}


###############
# Slice behaviours (engine.py check_rules / check_effects) and v2 rules on effect records
###############


def forward(seed: int, turn: int) -> dict:
    """ST-01 (seat 1, first) vs ST-02 played by the AI to the start of the given turn's main phase."""
    (deck_1, leader_1), (deck_2, leader_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
    state = game.new_game(deck_1, deck_2, leader_1, leader_2, seed, 1)
    while state["phase"] != "game_over" and not (state["turn"] == turn and game.pending(state)["kind"] == "main"
                                                 and not state["battle"]):
        seat = game.pending(state)["seat"]
        game.apply(state, seat, ai.ai_choose(state, seat))
    return state


def settle(state: dict, rules: dict | None = None) -> None:
    """Answer decisions until the main phase: a rule (action or function) per pending purpose or kind, else the AI."""
    rules = rules or {}
    while state["phase"] != "game_over" and (state["battle"] or state["choice"] or state["frames"]):
        pend = game.pending(state)
        rule = rules.get(pend.get("purpose")) or rules.get(pend["kind"])
        act = rule(pend) if callable(rule) else rule
        chosen = act if isinstance(act, dict) else ai.ai_choose(state, pend["seat"])
        game.apply(state, pend["seat"], chosen)


def pick_if(want: int) -> object:
    """A settle rule: choose want when it is offered, else nothing (the AI decides)."""
    return lambda pend: {"kind": "choose", "targets": [want]} if want in pend.get("options", []) else None


def buff(state: dict, seat: int, card: dict, amount: int) -> None:
    """Test helper: +amount power to a card this turn."""
    core.add_row(state, {"kind": "power", "amount": amount, "targets": [[card["iid"], card["oid"]]],
                         "source": [card["iid"], 0], "controller": seat, "ctx": core.ctx_of(seat, card),
                         "until": core.until_of(state, None, seat)})


def to_life_top(state: dict, seat: int, num: str) -> dict:
    """Test helper: a copy of num on top of the seat's Life."""
    card = core.grab(state, seat, num, "life")
    life = core.player(state, seat)["life"]
    life.insert(0, life.pop())
    return card


def clear_field(state: dict) -> None:
    """Test helper: every Character of both seats to the trash."""
    for p in state["players"]:
        for card in list(p["characters"]):
            core.move(state, [], card, "trash", "test")


def scratch(state: dict) -> dict:
    """A JSON copy to test on."""
    return json.loads(json.dumps(state))


def can_attack(state: dict, seat: int, iid: int) -> bool:
    """True when iid has an attack action now."""
    return any(a["iid"] == iid for a in game.attack_actions(state, seat))


def check_rules() -> list[str]:
    """Illegal actions refused, Double Attack + Banish, deck-out at 0 at once, draw-phase deck-out, a draw game."""
    state = forward(7, 3)
    try:
        game.apply(state, 2, {"kind": "end_turn"})
        refused = False
    except ValueError:
        refused = True
    assert refused, "out-of-turn action was accepted"
    p1, p2 = core.player(state, 1), core.player(state, 2)
    for card in list(p2["hand"]):
        core.move(state, [], card, "trash", "test")
    for card in p2["characters"]:
        card["rested"] = True
    lead = p1["leader"][0]
    for kind, extra in (("keyword", {"keyword": "Double Attack"}), ("keyword", {"keyword": "Banish"}),
                        ("power", {"amount": 20000})):
        core.add_row(state, {"kind": kind, "targets": [[lead["iid"], lead["oid"]]], "source": [lead["iid"], 0],
                             "controller": 1, "ctx": core.ctx_of(1, lead), "until": core.until_of(state, None, 1),
                             **extra})
    life, trash = len(p2["life"]), len(p2["trash"])
    lead["rested"] = False
    game.apply(state, 1, {"kind": "attack", "iid": lead["iid"], "target": p2["leader"][0]["iid"]})
    settle(state)
    assert (len(p2["life"]), len(p2["trash"]), len(p2["hand"])) == (life - 2, trash + 2, 0), "double attack/banish"
    assert game.pending(state)["kind"] == "main"
    core.check_invariants(state)
    milled = scratch(state)
    events = []
    for card in list(core.player(milled, 2)["deck"]):
        core.move(milled, events, card, "trash", "test")
    assert milled["winner"] == 1 and milled["reason"] == "deck_out" and events[-1]["type"] == "game_over"
    last = scratch(state)
    for card in core.player(last, 2)["deck"][1:]:
        core.move(last, [], card, "trash", "test")
    assert last["phase"] != "game_over" and len(core.player(last, 2)["deck"]) == 1
    settle(last)
    events = game.apply(last, 1, {"kind": "end_turn"})
    assert last["winner"] == 1 and last["reason"] == "deck_out" and any(e["type"] == "game_over" for e in events), \
        "drawing the last card loses at once (CR 9-2-1-2)"
    assert len(core.player(last, 2)["hand"]) >= 1 and not core.player(last, 2)["deck"]
    both = {**scratch(state), "phase": "setup"}  # both conditions at one rule check
    for card in list(core.player(both, 1)["deck"]):
        core.move(both, [], card, "trash", "test")
    both.update(phase="main", lost={"2": "life"})
    core.rule_check(both, [])
    assert both["draw"] and both["winner"] == 0 and game.pending(both) == {
        "seat": 0, "kind": "game_over", "winner": 0, "reason": "draw", "draw": True}, "both defeated: a draw (9-2-1)"
    core.check_invariants(both)
    return ["illegal action refused", "double attack + banish: 2 Life to trash", "deck at 0 loses at once",
            "drawing the last card loses at once", "both defeated: a draw"]


def check_effects() -> list[str]:
    """Zoro, Sanji, Luffy, Usopp, Urouge/Drake, Apoo, Hawkins, as engine.py's check_effects, on effect records."""
    state = scratch(forward(7, 3))
    p1, p2 = core.player(state, 1), core.player(state, 2)
    clear_field(state)
    zoro = core.grab(state, 1, "ST01-013")
    core.attach(state, 1, zoro, 1)
    mine = core.power(state, zoro["iid"])
    state["active"] = 2
    theirs = core.power(state, zoro["iid"])
    state["active"] = 1
    assert (mine, theirs) == (7000, 6000), f"Zoro {mine}/{theirs}"
    sanji = core.grab(state, 1, "ST01-004")
    sanji["played"] = state["turn"]
    rush_before = can_attack(state, 1, sanji["iid"])
    core.attach(state, 1, sanji, 2)
    assert (rush_before, can_attack(state, 1, sanji["iid"])) == (False, True), "Sanji DON!! x2 Rush"
    bege = core.grab(state, 2, "ST02-004")
    game.apply(state, 1, {"kind": "attack", "iid": sanji["iid"], "target": p2["leader"][0]["iid"]})
    assert game.pending(state)["kind"] == "block", "Bege should be able to block Sanji"
    game.apply(state, 2, {"kind": "no_block"})
    settle(state)
    luffy = core.grab(state, 1, "ST01-012")
    core.attach(state, 1, luffy, 2)
    game.apply(state, 1, {"kind": "attack", "iid": luffy["iid"], "target": p2["leader"][0]["iid"]})
    assert game.pending(state)["kind"] != "block" and not bege["rested"], "Luffy DON!! x2 should stop blockers"
    settle(state)
    usopp = core.grab(state, 1, "ST01-002")
    core.attach(state, 1, usopp, 2)
    kid = core.grab(state, 2, "ST02-013")
    game.apply(state, 1, {"kind": "attack", "iid": usopp["iid"], "target": p2["leader"][0]["iid"]})
    offered = {a["iid"] for a in game.legal_actions(state, 2) if a["kind"] == "block"}
    assert offered == {bege["iid"]}, f"Usopp x2: only Blockers under 5000 may block {offered}"
    settle(state, {"block": {"kind": "no_block"}})
    game.apply(state, 1, {"kind": "end_turn"})
    settle(state)
    assert state["active"] == 2 and game.pending(state)["kind"] == "main"
    core.move(state, [], core.find(state, kid["iid"])[2], "trash", "test")
    urouge, heat, drake = (core.grab(state, 2, n) for n in ("ST02-003", "ST02-011", "ST02-014"))
    core.attach(state, 2, urouge, 1)
    core.attach(state, 2, drake, 1)
    drake["rested"] = True
    got = tuple(core.power(state, c["iid"]) for c in (urouge, drake, heat))
    assert got == (7000, 7000, 4000), f"Urouge/Drake/Heat {got}"
    core.move(state, [], heat, "trash", "test")
    apoo = core.grab(state, 2, "ST02-008")
    core.attach(state, 2, apoo, 1)
    active = [d for d in p1["cost_area"] if not d["rested"]]
    game.apply(state, 2, {"kind": "attack", "iid": apoo["iid"], "target": p1["leader"][0]["iid"]})
    if state["choice"] and state["choice"]["purpose"] == "target":
        game.apply(state, 2, {"kind": "choose", "targets": [active[0]["iid"]]})
    assert active and sum(not d["rested"] for d in p1["cost_area"]) == len(active) - 1, "Apoo rests 1 DON!!"
    settle(state)
    core.move(state, [], core.find(state, apoo["iid"])[2], "trash", "test")
    hawkins = core.grab(state, 2, "ST02-010")
    core.attach(state, 2, hawkins, 1)
    prey = next(c for c in p1["characters"] if c["rested"])
    game.apply(state, 2, {"kind": "attack", "iid": hawkins["iid"], "target": prey["iid"]})
    settle(state)
    hawkins = core.find(state, hawkins["iid"])[2]
    assert not hawkins["rested"] and hawkins["opt"]["ST02-010#1"] == state["turn"], "Hawkins should set itself active"
    core.check_invariants(state)
    return ["Zoro +1000 both turns", "Sanji Rush at DON!! x2", "Luffy stops blockers", "Usopp stops 5000+ Blockers",
            "Urouge/Drake auras", "Apoo rests DON!!", "Hawkins re-activates"]


def check_triggers() -> list[str]:
    """[Trigger] Play / Activate [Main] (in no area while resolving, CR 10-1-5-3); Kid's [End of Your Turn]."""
    state = scratch(forward(9, 3))
    p1, p2 = core.player(state, 1), core.player(state, 2)
    clear_field(state)
    for card in list(p2["hand"]):
        core.move(state, [], card, "trash", "test")
    killer = to_life_top(state, 2, "ST02-005")
    victim = core.grab(state, 1, "ST01-003")
    victim["rested"] = True
    lead = p1["leader"][0]
    buff(state, 1, lead, 10000)
    lead["rested"] = False
    game.apply(state, 1, {"kind": "attack", "iid": lead["iid"], "target": p2["leader"][0]["iid"]})
    assert game.pending(state)["kind"] == "trigger" and game.pending(state)["iid"] == killer["iid"]
    settle(state, {"trigger": {"kind": "trigger", "use": True}, "ko": pick_if(victim["iid"])})
    assert core.find(state, killer["iid"])[1] == "characters", "Killer [Trigger]: play this card"
    assert core.find(state, victim["iid"])[1] == "trash", "the played Killer's [On Play] K.O.'d a rested cost 1"
    jet = scratch(forward(9, 3))
    q1, q2 = core.player(jet, 1), core.player(jet, 2)
    clear_field(jet)
    pistol = to_life_top(jet, 1, "ST01-015")
    game.apply(jet, 1, {"kind": "end_turn"})
    settle(jet)
    mine = core.grab(jet, 1, "ST01-010")
    enemy = core.grab(jet, 2, "ST02-002")
    kid = core.grab(jet, 2, "ST02-013")
    q2_lead = q2["leader"][0]
    buff(jet, 2, q2_lead, 10000)
    game.apply(jet, 2, {"kind": "attack", "iid": q2_lead["iid"], "target": q1["leader"][0]["iid"]})
    settle(jet, {"counter": {"kind": "no_counter"}, "block": {"kind": "no_block"},
                 "trigger": {"kind": "trigger", "use": True}, "ko": pick_if(enemy["iid"])})
    assert core.find(jet, enemy["iid"])[1] == "trash" and core.find(jet, mine["iid"])[1] == "characters", \
        "Gum-Gum Jet Pistol [Trigger] activates its [Main]: K.O. 6000 or less"
    assert core.find(jet, pistol["iid"])[1] == "trash", "a used [Trigger] Event ends in the trash"
    core.attach(jet, 2, kid, 1)
    kid["rested"] = True
    game.apply(jet, 2, {"kind": "end_turn"})
    settle(jet)
    assert not core.find(jet, kid["iid"])[2]["rested"], "Kid [DON!! x1] [End of Your Turn]: set active"
    core.check_invariants(jet)
    return ["[Trigger] Play this card, then its [On Play]", "[Trigger] Activate this card's [Main], card to trash",
            "Kid [DON!! x1] [End of Your Turn]"]


def check_counters() -> list[str]:
    """Counter targets (CR 7-1-3-1-1), Scalpel's record, this-battle counters, an attacker leaving (CR 7-1-3-1-3)."""
    match = scratch(forward(11, 3))
    d2 = core.player(match, 2)
    clear_field(match)
    shield = core.grab(match, 2, "ST02-002")
    shield["rested"] = True
    fodder = core.grab(match, 2, "ST02-008", "hand")
    scalpel = core.grab(match, 2, "ST02-015", "hand")
    for don in d2["cost_area"]:
        don["rested"] = True
    if not d2["cost_area"]:
        core.add_don(match, [], 2, 1, True)
    d2["cost_area"][0]["rested"] = False
    striker = core.grab(match, 1, "ST01-010")
    game.apply(match, 1, {"kind": "attack", "iid": striker["iid"], "target": shield["iid"]})
    acts = game.legal_actions(match, 2)
    targets = {a.get("target") for a in acts if a.get("iid") == fodder["iid"]}
    assert targets == {d2["leader"][0]["iid"], shield["iid"]}, f"Counter to the Leader or a Character {targets}"
    assert {"kind": "counter", "iid": scalpel["iid"]} in acts, "Scalpel is an affordable [Counter] Event"
    game.apply(match, 2, {"kind": "counter", "iid": scalpel["iid"]})
    settle(match, {"target": lambda pend: {"kind": "choose", "targets": [shield["iid"]] if shield["iid"] in pend[
        "options"] else pend["options"][:pend["max"]]}, "counter": {"kind": "no_counter"}})
    assert core.find(match, shield["iid"])[1] == "characters", "Vito survived: 5000 + 2000 > 6000"
    assert core.power(match, shield["iid"]) == 5000, "the +2000 lasted this battle only (CR 7-1-5-3)"
    assert core.find(match, scalpel["iid"])[1] == "trash" and sum(not d["rested"] for d in d2["cost_area"]) == 1, \
        "Scalpel's cost rested the active DON!!, its 'Then' set one active again"
    runner = core.grab(match, 1, "ST01-008")
    life = len(d2["life"])
    game.apply(match, 1, {"kind": "attack", "iid": runner["iid"], "target": d2["leader"][0]["iid"]})
    settle(match, {"block": {"kind": "no_block"}, "counter": lambda pend: core.move(
        match, [], core.find(match, runner["iid"])[2], "hand", "test") and {"kind": "no_counter"}})
    assert len(d2["life"]) == life and match["battle"] is None, "an attacker that left deals no damage (7-1-3-1-3)"
    core.check_invariants(match)
    return ["Counter target: Leader or any Character", "Scalpel [Counter] +2000 this battle, DON!! set active",
            "an attacker that leaves during the Counter Step deals no damage"]


def check_turn_rules() -> list[str]:
    """[Once Per Turn] per card version (CR 10-2-13-4), Thousand Sunny, Diable Jambe, one give-DON!! per carrier."""
    match = scratch(forward(13, 3))
    d1, d2 = core.player(match, 1), core.player(match, 2)
    clear_field(match)
    nami = core.grab(match, 1, "ST01-007")
    for don in d1["cost_area"]:
        don["rested"] = True
    gives = [a for a in game.legal_actions(match, 1) if a["kind"] == "give_don"]
    assert not gives, "no active DON!!: nothing to give"
    acts = [a for a in game.legal_actions(match, 1) if a["kind"] == "activate" and a["iid"] == nami["iid"]]
    assert acts == [{"kind": "activate", "iid": nami["iid"], "effect": "ST01-007#1"}], acts
    game.apply(match, 1, acts[0])
    settle(match, {"don_give": pick_if(nami["iid"])})
    assert len(nami["attached_don"]) == 1, "Nami gave a rested DON!! to herself"
    assert not [a for a in game.legal_actions(match, 1) if a.get("iid") == nami["iid"] and a["kind"] == "activate"]
    back = core.move(match, [], core.move(match, [], nami, "hand", "test"), "characters", "test")
    assert [a for a in game.legal_actions(match, 1) if a.get("iid") == back["iid"] and a["kind"] == "activate"], \
        "a card that returns is a new card: its [Once Per Turn] is available again"
    sunny = d1["stage"][0] if d1["stage"] else core.grab(match, 1, "ST01-017", "stage")
    sunny["rested"] = False
    before = core.power(match, back["iid"])
    game.apply(match, 1, {"kind": "activate", "iid": sunny["iid"], "effect": "ST01-017#1"})
    settle(match, {"target": pick_if(back["iid"])})
    assert core.find(match, sunny["iid"])[2]["rested"], "Thousand Sunny rests itself as its cost"
    assert core.power(match, back["iid"]) == before + 1000, "Thousand Sunny: +1000 to a Straw Hat Crew card"
    assert not [a for a in game.legal_actions(match, 1) if a.get("iid") == sunny["iid"]], "rested: no second use"
    jambe = core.grab(match, 1, "ST01-016", "hand")
    blocker = core.grab(match, 2, "ST02-004")
    for don in d1["cost_area"]:
        don["rested"] = False
    luffy = d1["leader"][0]
    luffy["rested"] = False
    assert len([a for a in game.legal_actions(match, 1) if a["kind"] == "give_don"]) == len(core.field(d1))
    game.apply(match, 1, {"kind": "play", "iid": jambe["iid"], "from_zone": "hand"})
    settle(match, {"target": pick_if(luffy["iid"])})
    game.apply(match, 1, {"kind": "attack", "iid": luffy["iid"], "target": d2["leader"][0]["iid"]})
    assert game.pending(match)["kind"] != "block" and not blocker["rested"], "Diable Jambe: no [Blocker] vs Luffy"
    settle(match)
    core.check_invariants(match)
    return ["[Once Per Turn] per effect, reset by a zone change", "Thousand Sunny rests for +1000 this turn",
            "Diable Jambe stops [Blocker] for its attacker", "give DON!!: one action per carrier"]


def check_queue() -> list[str]:
    """Two differing simultaneous effects of one player wait for that player's order (CR 6-6-1-1-3, RG 5.4)."""
    state = scratch(forward(13, 3))
    clear_field(state)
    brook, jinbe = core.grab(state, 1, "ST01-011"), core.grab(state, 1, "ST01-005")
    state["queue"]["1"] = [{"qid": q, "batch": state["batch"], "seat": 1, "src": [c["iid"], c["oid"]], "ab": ab,
                            "event": None} for q, c, ab in ((901, brook, "ST01-011#1"), (902, jinbe, "ST01-005#1"))]
    game.advance(state, [])
    pend = game.pending(state)
    assert pend["kind"] == "order" and pend["seat"] == 1, f"an order decision {pend}"
    game.apply(state, 1, {"kind": "order", "ids": list(reversed(pend["ids"]))})
    assert game.pending(state).get("ability") == "ST01-005#1", "Jinbe's effect resolves first, as ordered"
    settle(state)
    assert not state["queue"]["1"] and game.pending(state)["kind"] == "main"
    core.check_invariants(state)
    return ["differing simultaneous effects: their controller orders them"]


def run_steps(state: dict, seat: int, src: dict, steps: list[dict], answers: list[dict] | None = None) -> list[dict]:
    """Run an inline step list as seat's effect from src, answering in order (else the first listed answer)."""
    ev = []
    core.push_frame(state, seat, src, steps=steps)
    ops.settle(state, ev, list(answers or []))
    return ev


def custom_draw(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """A custom hook for check_handlers: the controller draws one card."""
    core.draw(state, ev, f["controller"], 1, "draw_effect")
    return "next"


def attacks_on(state: dict, iid: int, target: int) -> bool:
    """True when iid has an attack action on target now."""
    return any(a["iid"] == iid and a["target"] == target for a in game.attack_actions(state, 1))


def check_handlers() -> list[str]:
    """Each op handler no other check runs, once, on a step shaped like a compiled one; its effect is asserted."""
    state = scratch(forward(13, 3))
    clear_field(state)
    p1, p2 = core.player(state, 1), core.player(state, 2)
    lead, chopper, franky = p1["leader"][0], core.grab(state, 1, "ST01-006"), core.grab(state, 1, "ST01-010")
    bege = core.grab(state, 2, "ST02-004")
    run_steps(state, 1, lead, [{"op": "bounce", "target": {"n": 1, "side": "opponent", "cat": ["character"]}}])
    assert core.find(state, bege["iid"])[1] == "hand", "bounce: the one opposing Character to its owner's hand"
    bege = core.move(state, [], core.find(state, bege["iid"])[2], "characters", "test")
    sunny = core.grab(state, 1, "ST01-017", "hand")
    run_steps(state, 1, lead, [{"op": "trash", "target": {"n": 1, "cat": ["event", "stage"], "zone": "hand"}}],
              [{"kind": "choose", "targets": [sunny["iid"]]}])
    assert core.find(state, sunny["iid"])[1] == "trash", "trash: the chosen Stage from the hand"
    life = len(p2["life"])
    run_steps(state, 1, lead, [{"op": "damage", "side": "opponent", "n": 1}])
    assert len(p2["life"]) == life - 1, "damage: 1 effect damage takes one Life card"
    top = p1["deck"][0]["iid"]
    run_steps(state, 1, lead, [{"op": "to_life", "source": "deck_top", "pos": "top", "n": 1}])
    assert p1["life"][0]["iid"] == top, "to_life: the deck's top card on top of the Life"
    run_steps(state, 1, lead, [{"op": "life_face", "target": {"side": "you", "zone": "life", "n": 1}, "face_up": True}])
    assert p1["life"][0]["face_up"] and not p1["life"][1]["face_up"], "life_face: only the top Life card turned"
    bottom = p1["life"][-1]["iid"]
    run_steps(state, 1, lead, [{"op": "life_to_hand", "pos": "choose", "n": 1, "side": "you"}],
              [{"kind": "choose", "targets": [bottom]}])
    assert core.find(state, bottom)[1] == "hand", "life_to_hand: the chosen bottom Life card"
    run_steps(state, 1, lead, [{"op": "life_trash", "side": "you", "until_count": 1, "pos": "top"}])
    assert len(p1["life"]) == 1, "life_trash: until 1 Life is left"
    top = p1["deck"][0]["iid"]
    ev = run_steps(state, 1, lead, [{"op": "reveal", "zone": "deck_top", "n": 1, "side": "you"}])
    assert any(e["type"] == "reveal" and e["iids"] == [top] for e in ev), "reveal: the deck's top card"
    ev = run_steps(state, 1, lead, [{"op": "choose_hidden", "side": "opponent", "zone": "hand", "n": 1,
                                     "reveal": True}])
    assert any(e["type"] == "reveal" and e["seat"] == 2 and len(e["iids"]) == 1 for e in ev), "choose_hidden"
    deck = sorted(c["iid"] for c in p1["deck"])
    ev = run_steps(state, 1, lead, [{"op": "shuffle", "side": "you"}])
    assert any(e["type"] == "shuffle" for e in ev) and sorted(c["iid"] for c in p1["deck"]) == deck, "shuffle"
    active = sum(not d["rested"] for d in p1["cost_area"])
    run_steps(state, 1, lead, [{"op": "don_add", "n": 1, "up_to": True, "rested": False}],
              [{"kind": "number", "value": 1}])
    assert sum(not d["rested"] for d in p1["cost_area"]) == active + 1, "don_add: up to 1, chose 1, active"
    back = len(p1["don_deck"])
    run_steps(state, 1, lead, [{"op": "don_return", "side": "you", "n": 2}])
    assert len(p1["don_deck"]) == back + 2, "don_return: 2 DON!! back to the DON!! deck"
    run_steps(state, 1, chopper, [{"op": "base_cost", "target": {"ref": "self"}, "n": 5}])
    run_steps(state, 1, chopper, [{"op": "set_cost", "target": {"ref": "self"}, "n": 7}])
    assert core.cost_at(state, *core.find(state, chopper["iid"])) == 7, "base_cost 5, set_cost 7: the highest wins"
    run_steps(state, 1, lead, [{"op": "cost", "target": {"up_to": 1, "side": "you", "cat": ["character"]},
                                "amount": -2, "until": "this_turn"}], [{"kind": "choose", "targets": [chopper["iid"]]}])
    assert core.cost_at(state, *core.find(state, chopper["iid"])) == 5, "cost -2 on top of the set cost"
    run_steps(state, 1, lead, [{"op": "base_power", "target": {"ref": "your_leader"}, "n": 7000,
                                "until": "end_of_opponents_next_end_phase"}])
    assert core.base_power(state, *core.find(state, lead["iid"])) == 7000, "base_power: the Leader's becomes 7000"
    run_steps(state, 1, lead, [{"op": "set_power_zero", "target": {"up_to": 1, "side": "opponent",
                                                                   "cat": ["character"]}, "until": "this_turn"}],
              [{"kind": "choose", "targets": [bege["iid"]]}])
    assert core.power(state, bege["iid"]) == 0, "set_power_zero: Bege at 0"
    pair = [core.base_power(state, *core.find(state, c["iid"])) for c in (chopper, franky)]
    assert pair[0] != pair[1], f"swap needs two base powers {pair}"
    run_steps(state, 1, lead, [{"op": "swap_base_power", "target": {"n": 2, "side": "you", "cat": ["character"]},
                                "until": "this_turn"}])
    assert [core.base_power(state, *core.find(state, c["iid"])) for c in (chopper, franky)] == pair[::-1], "swap"
    run_steps(state, 1, chopper, [{"op": "keyword", "target": {"ref": "self"}, "keyword": "Rush",
                                   "until": "this_turn"}])
    assert {"Rush", "Blocker"} <= core.keywords(state, chopper["iid"]), "keyword: Rush granted beside Blocker"
    run_steps(state, 1, chopper, [{"op": "negate", "target": {"ref": "self"}, "until": "this_turn"}])
    assert "Blocker" not in core.keywords(state, chopper["iid"]), "negate: the printed Blocker is gone"
    assert not attacks_on(state, chopper["iid"], bege["iid"]), "an active Character is no attack target"
    run_steps(state, 1, lead, [{"op": "permit", "what": "attack_active", "target": {
        "up_to": 1, "side": "you", "cat": ["leader", "character"]}, "until": "this_turn"}],
              [{"kind": "choose", "targets": [chopper["iid"]]}])
    assert attacks_on(state, chopper["iid"], bege["iid"]), "permit attack_active: Chopper may attack active Bege"
    for don in p1["cost_area"]:
        don["rested"] = True
    run_steps(state, 1, lead, [{"op": "delayed", "at": "end_of_this_turn", "steps": [
        {"op": "set_active", "target": {"up_to": 1, "side": "you", "cat": ["don"]}}]}])
    assert all(d["rested"] for d in p1["cost_area"]) and not state["queue"]["1"] and not state["queue"]["2"]
    core.fire_delayed(state, "end_of_turn", 1)
    game.advance(state, [])
    settle(state, {"choose": pick_if(p1["cost_area"][0]["iid"])})
    assert sum(not d["rested"] for d in p1["cost_area"]) == 1, "delayed: at the end of the turn, 1 DON!! active"
    run_steps(state, 1, lead, [{"op": "restrict_player", "what": "set_don_active_by_character_effect",
                                "until": "this_turn"}])
    assert core.player_restricted(state, 1, "set_don_active_by_character_effect"), "restrict_player"
    run_steps(state, 1, lead, [{"op": "add_replacement", "replaces": {"event": "ko", "target": {
        "side": "you", "cat": ["character"]}, "by": "battle"}, "optional": True, "until": "this_turn",
                                "steps": [{"op": "discard", "side": "you", "n": 1}]}])
    assert any(r["kind"] == "replacement" for r in state["effects"]), "add_replacement: a row for R3 to read"
    hand = len(p1["hand"])
    run_steps(state, 1, lead, [{"op": "number", "as": "chosen", "what": "cost", "min": 0, "max": 10},
                               {"op": "draw", "n": {"var": "chosen"}}], [{"kind": "number", "value": 2}])
    assert len(p1["hand"]) == hand + 2, "number: chose 2, then drew {chosen}"
    core.CUSTOM["check_draw"] = custom_draw
    run_steps(state, 1, lead, [{"op": "custom", "fn": "check_draw"}])
    del core.CUSTOM["check_draw"]
    assert len(p1["hand"]) == hand + 3, "custom: a registered hook runs"
    raised = False
    try:
        run_steps(scratch(state), 1, lead, [{"op": "custom", "fn": "not_registered"}])
    except NotImplementedError:
        raised = True
    assert raised, "an unregistered custom hook raises"
    jambe = core.grab(state, 1, "ST01-016", "hand")
    ev = run_steps(state, 1, lead, [{"op": "play_event", "from": "hand", "target": {
        "up_to": 1, "types": ["Straw Hat Crew"], "cat": ["event"], "base_cost": ["<=", 3]}}],
                   [{"kind": "choose", "targets": [jambe["iid"]]}])
    assert core.find(state, jambe["iid"])[1] == "trash" and any(
        e["type"] == "event_cast" and e["iid"] == jambe["iid"] for e in ev), "play_event: Diable Jambe resolved"
    for name, winner in (("win", 1), ("lose", 2)):
        end = scratch(state)
        run_steps(end, 1, lead, [{"op": name, "side": "you"}])
        assert end["phase"] == "game_over" and end["winner"] == winner, f"{name}: seat {winner} wins"
    core.check_invariants(state)
    match = scratch(state)
    leader = core.player(match, 1)["leader"][0]
    leader["rested"] = False
    game.apply(match, 1, {"kind": "attack", "iid": leader["iid"], "target": core.player(match, 2)["leader"][0]["iid"]})
    run_steps(match, 2, core.find(match, bege["iid"])[2], [{"op": "redirect_attack", "target": {"ref": "self"}}])
    assert match["battle"]["target"] == bege["iid"], "redirect_attack: the attack now targets Bege"
    settle(match)
    core.check_invariants(match)
    return [("30 more op handlers ran once each with their effect asserted (bounce, trash, damage, to_life, life_face, "
             "life_to_hand, life_trash, reveal, choose_hidden, shuffle, don_add, don_return, base_cost, set_cost, cost, "
             "base_power, set_power_zero, swap_base_power, keyword, negate, permit, delayed, restrict_player, "
             "add_replacement, number, custom, play_event, win, lose, redirect_attack)")]


def logic_modules() -> list[ModuleType]:
    """core, ops, game, ai and every engine2/ext_*.py (a later lane's extension module included, grandline_program 4.2)."""
    package = Path(core.__file__).resolve().parent
    return [core, ops, game, ai] + [importlib.import_module(f"engine2.{m.name}") for m in
                                    sorted(pkgutil.iter_modules([str(package)]), key=lambda m: m.name)
                                    if m.name.startswith("ext_")]


def check_no_card_numbers() -> list[str]:
    """No card number in engine logic: only the self-check sections of the engine2 modules name cards."""
    modules = logic_modules()
    for module in modules:
        assert module.__file__ is not None
        body = Path(module.__file__).read_text(encoding="utf-8").split("# Self-check")[0]
        assert not CARD_NUMBER.search(body), f"{module.__name__}: {CARD_NUMBER.search(body).group()}"
    return [f"no card number in engine2 logic ({', '.join(m.__name__.split('.')[-1] for m in modules)})"]


def slice_text_digest(census: dict) -> str:
    """sha1 (12 hex) of the slice cards' census text_hash values joined by spaces: it moves with any slice errata."""
    rows = {r["number"]: r["text_hash"] for r in census["per_card"]}
    return hashlib.sha1(" ".join(rows.get(n, "") for n in SLICE_NUMS).encode()).hexdigest()[:12]


###############
# Run: audit, behaviours, 24 games
###############

STARTED = time.perf_counter()
AUDIT = audit_all()
for NAME in (p.name for p in core.SPEC_FILES):
    assert not AUDIT[NAME]["errors"], f"{NAME}: {AUDIT[NAME]['errors'][:10]}"
assert AUDIT["compiled_specs.json"]["specs"] == CENSUS_STATUS["template"] and AUDIT["pilot_specs.json"]["specs"] >= 51
UNHANDLED = AUDIT["schema_ops_unhandled"] + AUDIT["schema_timings_unhandled"] + AUDIT["schema_conditions_unhandled"]
assert not UNHANDLED, f"schema v1 items with no handler (agent batch files rely on none): {UNHANDLED}"
SLICE_SAME = slice_text_digest(CENSUS) == SLICE_TEXT
assert ext_custom in logic_modules() and ext_vocab in logic_modules(), "the ext_*.py scan finds the extensions"
CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
RULE_CHECKS = check_no_card_numbers() + (check_rules() + check_effects() + check_triggers() + check_counters()
                                         + check_turn_rules() + check_queue() + check_handlers() if SLICE_SAME else [])
if not SLICE_SAME:
    print("WARNING: the ST-01/ST-02 slice text changed (errata): the slice behaviour checks were skipped; refresh them "
          "and SLICE_TEXT once the slice's records are current")
RESULTS = [play_game(seed) for seed in range(SELF_CHECK_GAMES) if seed % SHARDS == SHARD]
core.overlay(*CHECK_SAVED)
FIRED = sum((r["fired"] for r in RESULTS), Counter())
KINDS = sum((r["kinds"] for r in RESULTS), Counter())
WINS = Counter(r["winner"] for r in RESULTS)
print(f"spec audit: {AUDIT['compiled_specs.json']['specs']} compiled + {AUDIT['pilot_specs.json']['specs']} pilot "
      f"specs load with no unknown op, condition, selector key, ref, zone, timing or duration")
print(f"pending for engine-2: compiled {len(AUDIT['compiled_specs.json']['pending'])} "
      f"({Counter(p.split(': ')[1].split(' ')[0] for p in AUDIT['compiled_specs.json']['pending'])}), "
      f"pilot {AUDIT['pilot_specs.json']['pending']}")
print(f"schema items with no handler: ops {AUDIT['schema_ops_unhandled']}, "
      f"timings {AUDIT['schema_timings_unhandled']}, conditions {AUDIT['schema_conditions_unhandled']}")
print("rule checks passed:", "; ".join(RULE_CHECKS))
print(f"games: {len(RESULTS)} (seeds {[r['seed'] for r in RESULTS]}), turns avg {sum(r['turns'] for r in RESULTS) / len(RESULTS):.1f} "
      f"(min {min(r['turns'] for r in RESULTS)}, max {max(r['turns'] for r in RESULTS)}), "
      f"seconds per game avg {sum(r['seconds'] for r in RESULTS) / len(RESULTS):.2f}")
print(f"wins: {dict(WINS)}; first player won {sum(r['first_won'] for r in RESULTS)}/{len(RESULTS)}; "
      f"end reasons {dict(Counter(r['reason'] for r in RESULTS))}")
print(f"decisions seen: {dict(KINDS.most_common())}")
print(f"effects fired (frame starts per card): {dict(sorted(FIRED.items()))}")
print(f"effect cards that never fired in AI games: {[n for n in EFFECT_CARDS if not FIRED[n]]}")
print(f"engine2.check: self-check passed in {time.perf_counter() - STARTED:.1f} s")
