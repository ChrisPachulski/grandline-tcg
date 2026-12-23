"""Engine v2 scenario runner (effects.md 6.4, work item E8): scenario_state builds a state v2 straight from a
scenario's setup, run_scenario plays its acts as legal actions and returns every failed expectation. A step that
asks nothing because nothing can be chosen (D7) satisfies its act. The self-check runs every pilot scenario test of
cards/effects/pilot_specs.json.
"""

###############
# Imports and constants
###############

import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core, game

SCENARIO_FILE = Path(__file__).resolve().parent / "scenarios.json"
PILOT_FILE = core.spec_loader().PILOT_FILE
FILLER = "OP01-010"                                              # a vanilla Character, the pilots' own filler
DEFAULT_DECK = 10                                                # deck cards when a seat names no deck at all
ZONE_LISTS = ("hand", "deck", "trash", "life", "characters", "stage")
SETUP_PHASE = {"main": "main", "start_of_game": "start_game", "end": "end", "attack": "main", "block": "main",
               "counter": "main"}
BATTLE_STEP = {"attack": "attack", "block": "block", "counter": "counter"}
SKIP_WHEN_AUTO = {"no_counter": "counter", "no_block": "block"}  # the step had no option, so it asked nothing (D7)
EXPECT_ZONES = ("hand", "deck", "trash", "life", "characters", "stage", "leader", "don_deck", "cost_area")

###############
# Setup
###############


def as_ref(ref: str | dict) -> dict:
    """A cardref as a dict."""
    return {"num": ref} if isinstance(ref, str) else ref


def card_refs(seat: dict) -> list[tuple[str, dict]]:
    """(zone, cardref) of every card a seat setup places: listed cards first, then the deck and trash fillers."""
    out = []
    for zone in ZONE_LISTS:
        refs = [as_ref(r) for r in seat.get(zone, [])]
        if zone == "deck":
            refs += [{"num": FILLER}] * seat.get("deck_filler", 0 if "deck" in seat else DEFAULT_DECK)
        if zone == "trash":
            refs += [{"num": FILLER}] * seat.get("trash_filler", 0)
        out += [(zone, r) for r in refs]
    return out


def don_total(seat: dict, refs: list[tuple[str, dict]]) -> int:
    """DON!! cards of a seat: the setup's counts when it names its DON!! deck, else the Leader's rule size."""
    don = seat.get("don", {})
    given = sum(r.get("don", 0) for _, r in refs) + as_ref(seat["leader"]).get("don", 0)
    if "deck" in don:
        return don["deck"] + don.get("active", 0) + don.get("rested", 0) + given
    return core.leader_rules(as_ref(seat["leader"])["num"])["don_deck_size"]


def place(state: dict, seat: int, setup: dict, refs: list[tuple[str, dict]], names: dict, turn: int) -> None:
    """Put a seat's cards where the setup lists them (top first), with their state and given DON!!."""
    p = core.player(state, seat)
    cards = sorted(p["deck"], key=lambda c: c["iid"])  # undo new_state's shuffle: listed order
    p["deck"] = []
    lead_ref = as_ref(setup["leader"])
    for (zone, ref), card in [(("leader", lead_ref), p["leader"][0])] + list(zip(refs, cards)):
        card.update(rested=ref.get("rested", False), face_up=ref.get("face_up", False),
                    played=turn if ref.get("played_this_turn") else 0)
        for _ in range(ref.get("don", 0)):
            card["attached_don"].append(p["don_deck"].pop())
        if zone != "leader":
            p[zone].append(card)
        names.setdefault(ref["num"], []).append(card["iid"])
        if "as" in ref:
            names[ref["as"]] = [card["iid"]]
    don = setup.get("don", {})
    for rested, n in ((False, don.get("active", 0)), (True, don.get("rested", 0))):
        for _ in range(n):
            p["cost_area"].append({**p["don_deck"].pop(), "rested": rested})


def scenario_state(setup: dict, seed: int = 1) -> tuple[dict, dict, list[dict]]:
    """(state, names, events): a state v2 from a scenario setup; names maps aliases and numbers to iids."""
    seats = setup["players"]
    refs = {s: card_refs(seats[s]) for s in ("1", "2")}
    state = core.new_state([r["num"] for _, r in refs["1"]], [r["num"] for _, r in refs["2"]],
                           as_ref(seats["1"]["leader"])["num"], as_ref(seats["2"]["leader"])["num"],
                           setup.get("seed", seed), dealt=False, don=tuple(don_total(seats[s], refs[s]) for s in "12"))
    phase = setup.get("phase", "main")
    turn, active = (setup.get("turn", 1), setup.get("active", 1)) if phase != "start_of_game" else (0, 1)
    if setup.get("sealed"):
        state["sealed"] = sorted(setup["sealed"])
    first = active if turn % 2 or not turn else core.other(active)
    names = {}
    for s in (1, 2):
        place(state, s, seats[str(s)], refs[str(s)], names, turn)
    state.update(turn=turn, active=active, first=first, chooser=first, mull_seat=first, phase=SETUP_PHASE[phase],
                 turns={str(active): (turn + 1) // 2, str(core.other(active)): turn // 2})
    if phase in BATTLE_STEP:
        att, tgt = (names_iid(state, names, setup["battle"][k]) for k in ("attacker", "target"))
        core.find(state, att)[2]["rested"] = True
        state["battle"] = {"seat": active, "attacker": att, "target": tgt,
                           "att": [att, core.find(state, att)[2]["oid"]], "tgt": [tgt, core.find(state, tgt)[2]["oid"]],
                           "step": BATTLE_STEP[phase], "blocker": None, "reached": False}
    core.check_invariants(state)
    ev = []
    game.advance(state, ev)
    return state, names, ev


###############
# Names, acts and expectations
###############


def names_iid(state: dict, names: dict, ref: str, among: list[int] | None = None) -> int:
    """iid a scenario name means: an alias, or a number's first copy (among the given ids when they are given)."""
    ids = names.get(ref, [])
    if among is not None:
        ids = [i for i in ids if i in among] or ids
    if not ids:
        raise KeyError(f"scenario name {ref!r} is not placed by the setup")
    return ids[0]


def pick_ids(state: dict, names: dict, refs: list[str], among: list[int] | None) -> list[int]:
    """iids of a list of scenario names; repeated numbers take distinct copies, "DON" any offered DON!!."""
    out = []
    for ref in refs:
        named = [i for i in among or [] if core.find(state, i)[2]["num"] == core.DON] if ref == core.DON else []
        pool = [i for i in names.get(ref, named) if i not in out and (among is None or i in among)]
        out.append(pool[0] if pool else names_iid(state, names, ref, among))
    return out


def decline(pend: dict) -> dict:
    """The 'pass' answer to a pending decision."""
    kind = pend["kind"]
    return {"block": {"kind": "no_block"}, "counter": {"kind": "no_counter"},
            "trigger": {"kind": "trigger", "use": False}, "yes_no": {"kind": "answer", "yes": False},
            "choose": {"kind": "choose", "targets": []}}.get(kind, {"kind": "end_turn"})


def act_action(state: dict, names: dict, act: dict) -> dict:
    """The engine action one scenario act names (not yet checked for legality)."""
    do, pend = act["do"], game.pending(state)
    card = names_iid(state, names, act["card"]) if "card" in act else 0
    options = pend.get("options") if state["choice"] else None
    if do == "play":
        return {"kind": "play", "iid": card, "from_zone": core.find(state, card)[1]}
    if do in ("activate", "counter"):
        legal = [a for a in game.legal_actions(state, act["seat"]) if a["kind"] == do and a.get("iid") == card]
        if "ability" in act:
            legal = [a for a in legal if a["effect"].endswith(f"#{act['ability']}")]
        if "target" in act:
            legal = [a for a in legal if a.get("target") == names_iid(state, names, act["target"])]
        battle = state["battle"]
        if len(legal) > 1:
            legal = [a for a in legal if a.get("target") in (None, battle and battle["target"])]
        return legal[0] if len(legal) == 1 else {"kind": do, "iid": card, "unmatched": len(legal)}
    if do == "attack":
        return {"kind": "attack", "iid": card, "target": names_iid(state, names, act["target"])}
    if do in ("block", "give_don"):
        return {"kind": do, "iid": card} if do == "block" else {"kind": "give_don", "target": card}
    if do == "choose":
        return {"kind": "choose", "targets": pick_ids(state, names, act.get("pick", []), options)}
    if do == "order":
        if state["choice"] and state["choice"]["frame"] == -1:  # effects in the queue: their source cards name them
            queued = [e for s in ("1", "2") for e in state["queue"][s] if e["qid"] in pend["ids"]]
            ids = pick_ids(state, names, act["ids"], [e["src"][0] for e in queued])
            return {"kind": "order", "ids": [next(e["qid"] for e in queued if e["src"][0] == i) for i in ids]}
        return {"kind": "order", "ids": pick_ids(state, names, act["ids"], pend.get("ids"))}
    if do == "top_bottom":
        return {"kind": "top_bottom", "top": pick_ids(state, names, act.get("top", []), pend.get("ids")),
                "bottom": pick_ids(state, names, act.get("bottom", []), pend.get("ids"))}
    simple = {"answer": {"kind": "answer", "yes": act.get("yes", True)},
              "trigger": {"kind": "trigger", "use": act.get("yes", True)},
              "number": {"kind": "number", "value": act.get("value", 0)},
              "mode": {"kind": "mode", "picks": [act.get("value", 0)]}, "no_block": {"kind": "no_block"},
              "no_counter": {"kind": "no_counter"}, "end_turn": {"kind": "end_turn"}, "pass": decline(pend)}
    return simple[do]


def auto_resolved(state: dict, act: dict, action: dict, picked: list[list[int]]) -> bool:
    """True when the engine already settled this act itself because nothing could be chosen (D7)."""
    pend = game.pending(state)
    if act["do"] in SKIP_WHEN_AUTO:
        return not (pend["seat"] == act["seat"] and pend["kind"] == SKIP_WHEN_AUTO[act["do"]])
    if act["do"] == "choose" and sorted(action["targets"]) in [sorted(p) for p in picked]:
        picked.remove(next(p for p in picked if sorted(p) == sorted(action["targets"])))
        return True
    return False


def offered(state: dict, seat: int) -> set[int]:
    """iids the pending decision offers: actors of its actions, choice options and picks."""
    out = {a["iid"] for a in game.legal_actions(state, seat) if "iid" in a}
    out |= {t for a in game.legal_actions(state, seat) for t in a.get("targets", [])}
    return out | set((state["choice"] or {}).get("options", []))


def field_iid(state: dict, names: dict, ref: str) -> int:
    """The copy of a name that is on the field now, else its first copy."""
    ids = names.get(ref, [])
    live = [i for i in ids if core.locate(state, i) and core.locate(state, i)[1] in core.FIELD_ZONES]
    return (live or ids or [names_iid(state, names, ref)])[0]


def don_count(state: dict, names: dict, spec: str) -> int:
    """DON!! counts of an expectation: '1.active', '1.rested', '1.deck' or '1.given:alias'."""
    seat, what = spec.split(".", 1)
    p = core.player(state, int(seat))
    if what.startswith("given:"):
        return len(core.find(state, field_iid(state, names, what[6:]))[2]["attached_don"])
    if what == "deck":
        return len(p["don_deck"])
    return sum(d["rested"] is (what == "rested") for d in p["cost_area"])


def present(ref: str, objs: list[dict], names: dict) -> bool:
    """A card number by number, an alias by its instance."""
    if ref in core.CARDS:
        return any(o["num"] == ref for o in objs)
    return bool(set(names.get(ref, [])) & {o["iid"] for o in objs})


def check_one(state: dict, names: dict, ev: list[dict], want: dict) -> str | None:
    """None when one expectation holds, else what was found."""
    if "in" in want:
        seat, zone = want["in"].split(".")
        objs = core.player(state, int(seat))[zone]
        nums = [o["num"] for o in objs]
        for ref in want.get("has", []):
            if not present(ref, objs, names):
                return f"{want['in']} lacks {ref} (has {nums})"
        for ref in want.get("lacks", []):
            if present(ref, objs, names):
                return f"{want['in']} has {ref}"
        if "count" in want and len(objs) != want["count"]:
            return f"{want['in']} count {len(objs)} != {want['count']} ({nums})"
        return None
    if "pending" in want:
        pend = game.pending(state)
        bad = {k: pend.get(k) for k, v in want["pending"].items() if pend.get(k) != v}
        return f"pending {pend}" if bad else None
    if "offered" in want or "not_offered" in want:
        seat = game.pending(state)["seat"]
        have = offered(state, seat)
        for ref in want.get("offered", []):
            if not set(names.get(ref, [])) & have:
                return f"{ref} not offered ({game.pending(state)['kind']})"
        for ref in want.get("not_offered", []):
            if set(names.get(ref, [])) & have:
                return f"{ref} offered ({game.pending(state)['kind']})"
        return None
    if "winner" in want:
        return None if state["phase"] == "game_over" and state["winner"] == want["winner"] else (
            f"phase {state['phase']}, winner {state['winner']}, reason {state['reason']}")
    if "event" in want:
        return None if any(e["type"] == want["event"] for e in ev) else f"no {want['event']} event"
    if "don" in want:
        got = don_count(state, names, want["don"])
        return None if got == want["eq"] else f"DON!! {want['don']} = {got}"
    for key in ("power", "cost", "rested", "keyword", "attribute", "face_up"):
        if key in want:
            hit = core.find(state, field_iid(state, names, want[key]))
            if key == "power":
                value: object = core.power_at(state, *hit)
            elif key == "cost":
                value = core.cost_at(state, *hit)
            elif key == "rested":
                value = hit[2]["rested"]
            elif key == "keyword":
                value = want["eq"] in core.keywords_at(state, *hit)
            elif key == "attribute":
                value = core.obj_ok(state, core.ctx_of(hit[0], hit[2]), {"attribute": [want["eq"]]}, *hit)
            else:
                value = hit[2]["face_up"]
            ok = value is True if key in ("keyword", "attribute") else value == want["eq"]
            return None if ok else f"{key} of {want[key]} = {value}"
    return f"expectation not understood: {want}"


def pass_spent_counter(state: dict) -> list[dict]:
    """The defender's pass once its Counters are spent: the engine asks it now (game.battle_step), D7 answers it."""
    pend = game.pending(state)
    if pend["kind"] != "counter" or game.legal_actions(state, pend["seat"]) != [{"kind": "no_counter"}]:
        return []
    return game.apply(state, pend["seat"], {"kind": "no_counter"})


def run_scenario(test: dict) -> list[str]:
    """Failures of one scenario test (empty = passed): its acts must be legal in order, then every expect holds."""
    try:
        state, names, ev = scenario_state(test["setup"])
        picked = list(state["picked"])
        for n, act in enumerate(test["act"]):
            ev += [] if act["do"] == "no_counter" else pass_spent_counter(state)
            action = act_action(state, names, act)
            pend = game.pending(state)
            if pend["seat"] == act["seat"] and game.is_legal(state, act["seat"], action):
                ev += game.apply(state, act["seat"], action)
                picked = list(state["picked"])
                core.check_invariants(state)
            elif not auto_resolved(state, act, action, picked):
                return [f"act {n} {act}: not legal now (pending {pend}, tried {action})"]
        ev += pass_spent_counter(state)
        return [f"{want}: {got}" for want in test["expect"] if (got := check_one(state, names, ev, want))]
    except Exception as err:  # a crash is a failure of this test, reported with its place
        return [(f"raised {err!r} at {traceback.extract_tb(err.__traceback__)[-1].lineno}: "
                 f"{traceback.format_exc().splitlines()[-3].strip()}")]


def scenery(num: str) -> tuple[dict[str, dict | None], dict[str, dict]]:
    """core.SELF_CHECK for every card but num: a test's other cards stay as it was written against them (D38)."""
    records, rows = core.SELF_CHECK
    return {n: r for n, r in records.items() if n != num}, {n: r for n, r in rows.items() if n != num}


def run_tests(specs: list[dict]) -> list[tuple[str, list[str]]]:
    """(card:test, failures) for every scenario test of a list of card specs (a pilot or an agent batch file)."""
    out = []
    for spec in specs:
        saved = core.overlay(*scenery(spec["number"]))  # the card under test plays its own record and row
        out += [(f"{spec['number']}:{t['name']}", run_scenario(t)) for t in spec.get("tests", [])]
        core.overlay(*saved)
    return out


def loaded_pilots() -> list[dict]:
    """The pilot records the engine plays: a stale one (its card's text changed) is held back with its tests (D38)."""
    return [s for s in json.loads(PILOT_FILE.read_text(encoding="utf-8")) if core.SPECS.get(s["number"]) == s]


def run_pilots() -> list[tuple[str, list[str]]]:
    """(card:test, failures) for every scenario test of every loaded pilot record."""
    return run_tests(loaded_pilots())


###############
# Self-check: every loaded pilot's tests green
###############

CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
SCENARIOS = json.loads(SCENARIO_FILE.read_text(encoding="utf-8"))
PILOT_RESULTS = run_pilots()
PILOTS_HELD = sorted({s["number"] for s in core.STALE_SPECS if s["file"] == PILOT_FILE.name})
for NAME, FAILED in PILOT_RESULTS:
    print(f"{'PASS' if not FAILED else 'FAIL'} {NAME}" + "".join(f"\n    {x}" for x in FAILED))
assert PILOT_RESULTS and len(PILOT_RESULTS) == sum(len(s.get("tests", [])) for s in loaded_pilots())
assert not [n for n, f in PILOT_RESULTS if f], f"{sum(bool(f) for _, f in PILOT_RESULTS)} pilot tests failed"
if PILOTS_HELD:
    print(f"WARNING: pilot records held back as stale (printed text changed; re-pilot them): {PILOTS_HELD}")

# card-fix (orchestrator, v04#4): after the defender's last Counter the step waits for its pass, boost in place
SPENT, SPENT_NAMES, _ = scenario_state({"turn": 4, "active": 2, "phase": "main", "players": {
    "1": {"leader": "ST01-001", "hand": [{"num": "OP01-010", "as": "h"}], "life": ["OP01-010", "OP01-010"]},
    "2": {"leader": {"num": "ST02-001", "don": 1}, "life": ["OP01-010", "OP01-010"]}}})
for ACT in ({"seat": 2, "do": "attack", "card": "ST02-001", "target": "ST01-001"},
            {"seat": 1, "do": "counter", "card": "h", "target": "ST01-001"}):
    game.apply(SPENT, ACT["seat"], act_action(SPENT, SPENT_NAMES, ACT))
SPENT_LEAD = core.find(SPENT, names_iid(SPENT, SPENT_NAMES, "ST01-001"))
assert game.legal_actions(SPENT, 1) == [{"kind": "no_counter"}] and core.power_at(SPENT, *SPENT_LEAD) == 6000
assert any(e["type"] == "battle_result" for e in pass_spent_counter(SPENT)) and core.power_at(SPENT, *SPENT_LEAD) == 5000
assert not pass_spent_counter(SPENT), "nothing left to pass once the battle is over"
core.overlay(*CHECK_SAVED)
print(f"engine2.scenario: self-check passed; {len(PILOT_RESULTS)} pilot tests green; a spent Counter Step waits "
      f"for the pass")
