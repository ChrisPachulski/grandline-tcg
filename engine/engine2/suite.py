"""Engine v2 suite (work items R7, R11, R13, E8, corpus B7, D38): runs the scenario tests of every spec record the
engine loaded (pilot and agent batch files, effects 6.4), the regression and rules scenarios of scenarios.json, the
rule checks no scenario can state, and a smoke run of every spec ability on a full board, then writes
engine/playable.json, the hold-back list (D10, D38): per card number its tier, engine_ok and, for a card held back,
"why" (no spec yet and its residue class, a stale spec after an errata, a failing smoke, own or property test). A
template card's engine_ok also needs its pass in property_results.json (effects 6.3). It then
refreshes engine2/check_cards.json, each card as these checks passed on it (a card that moved since keeps its line;
core.SELF_CHECK runs the self-checks and other cards' scenario tests on it, D38). It refuses to run while census.json
is behind the corpus, checks everything before it writes, and refuses import (a program).
"""

###############
# Imports and constants
###############

import importlib.util
import json
import os
import sys
import traceback
from collections import Counter
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: engine/ holds engine2
from engine2 import core, game, scenario

SERVER_DIR = Path(__file__).resolve().parents[1]
PLAYABLE_FILE = SERVER_DIR / "playable.json"
CENSUS_FILE = core.DATA_DIR / "census.json"              # residue class and text_hash per card (fetched data)
PROPERTY_FILE = core.SPEC_DIR / "property_results.json"  # effects-verify: {number: {pass, tests, failed}}
SCHEMA = json.loads((core.SPEC_DIR / "schema.json").read_text(encoding="utf-8"))["$defs"]
SCENARIOS = scenario.SCENARIOS
SLICE_DECKS = ("ST-01", "ST-02")
SLICE = sorted({n for d in SLICE_DECKS for n in core.deck_list(d)[0] + [core.deck_list(d)[1]]})
FRAME_KINDS = ("activate", "auto", "trigger", "main", "counter", "replacement")
QUERY_KINDS = ("permanent", "keyword", "rule")
SMOKE_ANSWERS = 60                                                # decisions one smoke ability may raise
FILL = "OP01-010"                                                 # vanilla Character, counter 1000
BASE = {"turn": 3, "active": 1, "phase": "main", "players": {
    "1": {"leader": "ST01-001", "characters": [{"num": "ST01-013", "as": "zoro"}, {"num": "ST02-002", "as": "vito"}],
          "hand": [{"num": "ST02-005", "as": "killer"}, {"num": "ST01-014", "as": "guard"},
                   {"num": "ST01-015", "as": "jet"}],
          "life": ["ST01-003"], "don": {"active": 3}},
    "2": {"leader": "ST02-001", "life": ["ST02-002"]}}}
EVIDENCE_KEYS = ("test", "pilot", "regression", "test_ref", "python", "na")
FROZEN_NOTE = ("written by engine2/suite.py after a green run: each card's engine row, loaded record and census "
               "text_hash as the self-checks and scenario tests last passed on it. Where a card moved since (its text "
               "or a row field changed), its line is kept and the checks and other cards' tests run on it "
               "(core.SELF_CHECK, D38); delete that line once the checks naming the card are rewritten for its new "
               "text.")
TEXT_KEYS = ("name", "effect", "trigger")       # printed text: check_cards.json ships, the text is fetched
SPEC_TEXT_KEYS = ("name", "notes")              # a record's copies of it
ABILITY_TEXT_KEYS = ("text", "note", "notes")   # and its abilities' (tools/make_public.py strips the same)
SMOKE_DECK = sorted((n for n in SLICE if core.CARDS[n]["category"] != "leader"), key=lambda n: (n[-3:], n))

###############
# Scenario shape (schema $defs.scenario, frozen at v1; no jsonschema in the venv, so the closed key sets only)
###############


def keys_of(node: dict) -> set[str]:
    """Property names a schema object node allows."""
    return set(node.get("properties", {}))


def shape_errors(test: dict) -> list[str]:
    """Keys a scenario uses that schema v1 does not allow (the runner-only 'changed' note is not part of it)."""
    sc = SCHEMA["scenario"]["properties"]
    seat_keys, ref_keys = keys_of(SCHEMA["seat_setup"]), keys_of(SCHEMA["cardref"]["anyOf"][1])
    out = [f"top {k}" for k in set(test) - keys_of(SCHEMA["scenario"]) - {"changed"}]
    out += [f"setup {k}" for k in set(test["setup"]) - keys_of(sc["setup"])]
    for seat in test["setup"]["players"].values():
        out += [f"seat {k}" for k in set(seat) - seat_keys]
        refs = [seat["leader"]] + [r for z in scenario.ZONE_LISTS for r in seat.get(z, [])]
        out += [f"cardref {k}" for r in refs if isinstance(r, dict) for k in set(r) - ref_keys]
        out += [f"unknown card {r if isinstance(r, str) else r['num']}" for r in refs
                if (r if isinstance(r, str) else r["num"]) not in core.CARDS]
    out += [f"act {k}" for a in test["act"] for k in set(a) - keys_of(sc["act"]["items"])]
    out += [f"expect {k}" for e in test["expect"] for k in set(e) - keys_of(sc["expect"]["items"])]
    return out


def run_named(tests: list[dict]) -> dict[str, list[str]]:
    """name -> failures (shape errors first) of a list of scenarios."""
    return {t["name"]: shape_errors(t) or scenario.run_scenario(t) for t in tests}


###############
# Rule checks a scenario cannot state (R11 rows marked python, R13)
###############


@core.op("_suite_loop")
def op_suite_loop(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """Test op: queue the same effect again as a new effect, with no decision anywhere (an endless loop)."""
    state["queue"][str(f["controller"])].append(
        {"qid": core.next_qid(state), "batch": state["batch"], "seat": f["controller"], "src": f["src"], "ab": None,
         "steps": [{"op": "_suite_loop"}], "event": None, "vars": {}, "last": {"it": [], "revealed": [], "paid": []}})
    return "next"


def base_state() -> tuple[dict, dict, list[dict]]:
    """The checks' board: seat 1 in its turn-3 Main Phase with Zoro, Vito and three hand cards."""
    return scenario.scenario_state(json.loads(json.dumps(BASE)))


def obj_of(state: dict, names: dict, ref: str) -> dict:
    """The instance a scenario name means."""
    return core.find(state, names[ref][0])[2]


def check_loop_is_a_draw() -> str | None:
    """R13, CR 11-1-1-1: an effect that starts itself again forever, with no choice in it, ends the game as a draw."""
    state, names, ev = base_state()
    core.push_frame(state, 1, obj_of(state, names, "zoro"), steps=[{"op": "_suite_loop"}])
    game.advance(state, ev)
    got = (state["phase"], state["winner"], state["draw"], state["reason"])
    return None if got == ("game_over", 0, True, "loop") else f"loop ended as {got}"


def check_turn_player_first() -> str | None:
    """CR 1-3-4, 8-6-1: simultaneous effects resolve the turn player's first; an older batch before a newer one."""
    state, _, _ = base_state()
    state["queue"] = {"1": [{"qid": 1, "batch": 7}], "2": [{"qid": 2, "batch": 7}]}
    first = [core.queue_seat(state)]
    state["active"] = 2
    first.append(core.queue_seat(state))
    state["queue"]["2"] = [{"qid": 2, "batch": 8}]
    first.append(core.queue_seat(state))
    return None if first == [1, 2, 1] else f"queue order {first}"


def check_moved_card_is_new() -> str | None:
    """CR 3-1-6: a buffed Character returned to hand and played again is a new card without the buff."""
    state, names, ev = base_state()
    zoro = obj_of(state, names, "zoro")
    core.push_frame(state, 1, zoro, steps=[{"op": "power", "target": {"ref": "self"}, "amount": 1000,
                                            "until": "this_turn"}])
    game.advance(state, ev)
    buffed = core.power_at(state, 1, "characters", zoro)
    back = core.move(state, ev, core.move(state, ev, zoro, "hand", "test"), "characters", "test")
    got = (buffed, core.power_at(state, 1, "characters", back), back["oid"] != zoro["oid"])
    return None if got == (6000, 5000, True) else f"power before/after, new oid: {got}"


def check_first_player_choice() -> str | None:
    """CR 5-2-1-4, 5-2-1-5: the rolled player decides; choosing second makes the other seat first and redraw first."""
    (deck_a, lead_a), (deck_b, lead_b) = (core.deck_list(d) for d in SLICE_DECKS)
    state = game.new_game(deck_a, deck_b, lead_a, lead_b, 5, first=None)
    pend = game.pending(state)
    if pend["kind"] != "first_player" or game.legal_actions(state, pend["seat"]) != [
            {"kind": "go_first", "first": True}, {"kind": "go_first", "first": False}]:
        return f"no first_player decision: {pend}"
    game.apply(state, pend["seat"], {"kind": "go_first", "first": False})
    after = game.pending(state)
    other = core.other(pend["seat"])
    return None if (state["first"], after) == (other, {"seat": other, "kind": "mulligan"}) else f"after: {after}"


def check_don_deck_from_leader_rule() -> str | None:
    """CR 3-3-1, 8-1-3-3-3: OP15-058's 'your DON!! deck consists of 6 cards' sets that seat's DON!! deck at setup."""
    (deck_a, _), (deck_b, lead_b) = (core.deck_list(d) for d in SLICE_DECKS)
    state = game.new_game(deck_a, deck_b, "OP15-058", lead_b, 5)
    got = tuple(len(core.player(state, s)["don_deck"]) for s in (1, 2))
    return None if got == (6, 10) else f"DON!! decks {got}"


def check_hand_effect_reveals() -> str | None:
    """CR 8-4-1-2: an effect of a card in hand reveals that card when it activates."""
    state, names, ev = base_state()
    killer = obj_of(state, names, "killer")
    core.push_frame(state, 1, killer, "ST02-005#1")
    game.advance(state, ev)
    shown = [e for e in ev if e["type"] == "reveal" and killer["iid"] in e["iids"]]
    return None if shown and shown[0]["seat"] == 1 else "no reveal event for the hand card"


def check_secret_area_move_triggers_nothing() -> str | None:
    """CR 8-4-5: OP08-046 ('when a card is removed by your effect') fires for Vito, not for its own move to hand."""
    state, names, ev = base_state()
    seat_p = core.player(state, 1)
    watcher = core.move(state, ev, obj_of(state, names, "zoro"), "trash", "test")
    watcher.update(num="OP08-046")  # ponytail: the board's Zoro stands in for the watcher card, test-only
    watcher = core.move(state, ev, watcher, "characters", "test")
    core.push_frame(state, 1, watcher, steps=[{"op": "bounce", "target": {"ref": "self"}}])
    core.run_frames(state, ev)
    own = [e for e in state["queue"]["1"] if e["ab"] == "OP08-046#1"]
    secret = core.auto_fires(state, core.ABILITY["OP08-046#1"], 1, "hand", seat_p["hand"][-1],
                             {"type": "zone_move", "iid": seat_p["hand"][-1]["iid"], "to": "hand"}, {"removed"})
    return None if not own and not secret else f"own move queued {len(own)}, matcher {secret}"


def check_counter_not_by_effects() -> str | None:
    """CR 10-2-4-1-2: 'activate an Event's [Main]' by effect offers Jet Pistol, never the [Counter]-only Guard Point."""
    state, names, ev = base_state()
    core.push_frame(state, 1, obj_of(state, names, "zoro"), steps=[
        {"op": "play_event", "target": {"up_to": 1, "side": "you", "zone": "hand", "cat": ["event"]}}])
    game.advance(state, ev)
    options = (state["choice"] or {}).get("options")
    return None if options == names["jet"] else f"options {options}, jet {names['jet']}"


def check_end_of_opponents_turn_matcher() -> str | None:
    """CR 10-2-7, 10-2-8: the End Phase emits the 'your' then the 'opponent' window; each matcher reads its own."""
    state, _, _ = base_state()
    ev = game.apply(state, 1, {"kind": "end_turn"})
    parts = [e["part"] for e in ev if e["type"] == "end_phase"]
    lead = core.player(state, 2)["leader"][0]
    mine, theirs = core.TIMINGS["end_of_your_turn"][1], core.TIMINGS["end_of_opponents_turn"][1]
    opp_part, my_part = {"seat": 1, "part": "opponent"}, {"seat": 1, "part": "your"}
    got = (parts, theirs(state, {}, 2, lead, opp_part), theirs(state, {}, 1, lead, opp_part),
           mine(state, {}, 1, lead, my_part))
    return None if got == (["your", "opponent"], True, False, True) else f"windows/matchers {got}"


def check_look_is_private() -> str | None:
    """CR 11-3-1: 'look at' names only the looking player and reveals nothing; the cards stay where they were."""
    state, _, ev = base_state()
    top = [c["iid"] for c in core.player(state, 1)["deck"][:3]]
    look = [{"op": "look", "zone": "deck_top", "side": "you", "n": 3}]
    core.push_frame(state, 1, core.player(state, 1)["leader"][0], steps=look)
    game.advance(state, ev)
    looks = [e for e in ev if e["type"] == "look"]
    still = [c["iid"] for c in core.player(state, 1)["deck"][:3]]
    ok = looks and looks[0]["seat"] == 1 and looks[0]["iids"] == top and still == top
    return None if ok and not [e for e in ev if e["type"] == "reveal"] else f"look events {looks}"


def check_illegal_action_refused() -> str | None:
    """R7 (v1 check_rules): an out-of-turn action is refused with ValueError."""
    state, _, _ = base_state()
    try:
        game.apply(state, 2, {"kind": "end_turn"})
    except ValueError:
        return None
    return "seat 2 ended seat 1's turn"


def check_unknown_by_raises() -> str | None:
    """Rules phase 3: an event or restriction 'by' the core does not know raises (it used to filter nothing)."""
    for probe in (lambda: core.event_by("by a K.O.", 1, {}), lambda: core.cause_ok({"by": "by a K.O."}, 1, None)):
        try:
            probe()
            return "an unknown 'by' was accepted"
        except ValueError:
            pass
    return None


def check_union_parts_inherit_side() -> str | None:
    """Rules phase 3, OP05-002 'Up to 3 of your {Revolutionary Army} type Characters or Characters with a [Trigger]'."""
    state, names, _ = scenario.scenario_state({"turn": 3, "active": 1, "phase": "main", "players": {
        "1": {"leader": "OP05-002", "characters": [{"num": "OP05-012", "as": "hack"}]},
        "2": {"leader": "ST02-001", "characters": [{"num": "ST01-002", "as": "usopp"}]}}})
    sel = {"up_to": 3, "side": "you", "any_of": [{"types": ["Revolutionary Army"], "cat": ["character"]},
                                                 {"cat": ["character"], "has_trigger": True}]}
    ctx = core.ctx_of(1, core.player(state, 1)["leader"][0])
    got = [h[2]["iid"] for h in core.matches(state, ctx, sel)]
    covered = core.covers(state, ctx, sel, *core.find(state, names["usopp"][0]))
    return None if got == names["hack"] and not covered else f"matched {got}, the opponent's covered {covered}"


PY_CHECKS = {"loop_is_a_draw": check_loop_is_a_draw, "turn_player_first": check_turn_player_first,
             "moved_card_is_new": check_moved_card_is_new, "first_player_choice": check_first_player_choice,
             "don_deck_from_leader_rule": check_don_deck_from_leader_rule,
             "hand_effect_reveals": check_hand_effect_reveals,
             "secret_area_move_triggers_nothing": check_secret_area_move_triggers_nothing,
             "counter_not_by_effects": check_counter_not_by_effects,
             "end_of_opponents_turn_matcher": check_end_of_opponents_turn_matcher,
             "look_is_private": check_look_is_private, "illegal_action_refused": check_illegal_action_refused,
             "unknown_by_raises": check_unknown_by_raises, "union_parts_inherit_side": check_union_parts_inherit_side}


def run_check(name: str) -> list[str]:
    """Failures of one Python rule check (a crash is a failure)."""
    try:
        got = PY_CHECKS[name]()
    except Exception as err:  # a crash is this check's failure, reported with its place
        return [f"raised {err!r} at {traceback.extract_tb(err.__traceback__)[-1].lineno}"]
    return [got] if got else []


###############
# R11 rows: each W/M row of rules_gap section 3 names its evidence
###############


# pilots: every loaded record's own tests (a later agent record may carry a pilot's tests, 4.9); a pilot held back
# as stale whose test nothing runs is no failure
def row_failures(row: dict, pilots: dict, regressions: dict, rule_tests: dict, checks: dict,
                 held: set[str] = frozenset()) -> list[str]:
    """Why a rules row is not covered (empty = covered and green)."""
    given = [k for k in EVIDENCE_KEYS if k in row]
    if len(given) != 1:
        return [f"needs exactly one of {EVIDENCE_KEYS}, has {given}"]
    key, ref = given[0], row[given[0]]
    table = {"test": rule_tests, "pilot": pilots, "regression": regressions, "test_ref": rule_tests, "python": checks}
    if key == "na" or (key == "pilot" and ref.split(":")[0] in held and ref not in pilots):
        return []
    name = ref["name"] if key == "test" else ref
    if name not in table[key]:
        return [f"{key} {name} does not exist"]
    return table[key][name]


###############
# Smoke run: every spec ability on a full board (engine_ok for cards with no hand test, corpus B7)
###############


def smoke_setup(num: str) -> dict:
    """A board where num sits in its own area (hand for Events), both sides with Characters, hands, Life and DON!!."""
    cat = core.CARDS[num]["category"]
    lead = num if cat == "leader" else "ST01-001"
    room = core.leader_rules(lead)["don_deck_size"] - 3
    mine = {"leader": lead, "hand": [FILL, FILL, "ST01-014"], "life": ["ST01-003", "ST01-003", "ST01-003"],
            "characters": [{"num": FILL, "don": 1}, {"num": "ST02-004", "rested": True}], "deck": SMOKE_DECK,
            "trash": ["ST02-002", FILL], "don": {"active": max(0, min(3, room - 1)), "rested": 1 if room > 0 else 0}}
    if cat == "character":
        mine["characters"].append({"num": num, "as": "card", "don": 2})
    elif cat == "stage":
        mine["stage"] = [{"num": num, "as": "card"}]
    elif cat != "leader":
        mine["hand"].append({"num": num, "as": "card"})
    theirs = {"leader": "ST02-001", "hand": [FILL, FILL, FILL], "life": ["ST02-002", "ST02-002", "ST02-002"],
              "characters": [{"num": "ST01-013"}, {"num": "ST02-002", "rested": True}, {"num": "ST02-004"}],
              "deck_filler": 20, "trash": [FILL], "don": {"active": 3, "rested": 2}}
    return {"turn": 3, "active": 1, "phase": "main", "players": {"1": mine, "2": theirs}}


def drive(state: dict, ev: list[dict], seen: set[str]) -> str | None:
    """Run the pushed effect to its end, answering every decision with the first legal answer; None when it settled."""
    game.advance(state, ev)
    for _ in range(SMOKE_ANSWERS):
        if state["phase"] == "game_over" or not (state["choice"] or state["frames"] or state["queue"]["1"]
                                                 or state["queue"]["2"]):
            return None
        pend = game.pending(state)
        legal = game.legal_actions(state, pend["seat"])
        if not legal:
            return f"no legal answer to {pend}"
        seen.add(pend["kind"])
        ev += game.apply(state, pend["seat"], legal[0])
        core.check_invariants(state)
    return f"still deciding after {SMOKE_ANSWERS} answers"


def smoke_card(num: str) -> tuple[list[str], set[str]]:
    """(failures, decision kinds raised) of every ability of num, each on a fresh copy of its smoke board."""
    fails, kinds = [], set()
    try:
        base, names, _ = scenario.scenario_state(smoke_setup(num))
        lead = core.CARDS[num]["category"] == "leader"
        card = core.player(base, 1)["leader"][0] if lead else obj_of(base, names, "card")
        for seat in (1, 2):
            game.legal_actions(base, seat)
            for c in core.zone_objects(core.player(base, seat), "characters") + core.player(base, seat)["hand"]:
                core.power_at(base, *core.find(base, c["iid"])), core.cost_at(base, *core.find(base, c["iid"]))
                core.keywords_at(base, *core.find(base, c["iid"]))
    except Exception as err:      # a crash on the board itself fails every ability of the card
        return [f"board: {err!r} at {traceback.extract_tb(err.__traceback__)[-1].lineno}"], kinds
    for ab in core.SPECS[num]["abilities"]:
        if ab["kind"] not in FRAME_KINDS:
            continue
        state = json.loads(json.dumps(base))
        ev = []
        try:
            core.push_frame(state, 1, core.find(state, card["iid"])[2], ab["id"])
            stuck = drive(state, ev, kinds)
            core.check_invariants(state)
            if stuck:
                fails.append(f"{ab['id']}: {stuck}")
        except Exception as err:  # a crash is this ability's failure, with its place
            fails.append(f"{ab['id']}: {err!r} at {traceback.extract_tb(err.__traceback__)[-1].lineno}")
    return fails, kinds


def smoke_all() -> dict[str, tuple[list[str], set[str]]]:
    """number -> (failures, decision kinds) for every card with a spec; its board's other cards as frozen (D38)."""
    out = {}
    for num in [n for n in sorted(core.SPECS) if n in core.CARDS]:
        saved = core.overlay(*scenario.scenery(num))
        out[num] = smoke_card(num)
        core.overlay(*saved)
    return out


def without_keys(value: object, keys: tuple[str, ...]) -> object:
    """value with every dict key in keys removed, at any depth."""
    if isinstance(value, dict):
        return {k: without_keys(v, keys) for k, v in value.items() if k not in keys}
    return [without_keys(v, keys) for v in value] if isinstance(value, list) else value


def without_text(entry: dict) -> dict:
    """A check_cards.json entry without printed card text (row name, effect, trigger; record name, notes, and each
    ability's text and notes)."""
    spec = entry["spec"]
    return {"text_hash": entry["text_hash"], "card": {k: v for k, v in entry["card"].items() if k not in TEXT_KEYS},
            "spec": None if spec is None else {k: without_keys(v, ABILITY_TEXT_KEYS) if k == "abilities" else v
                                               for k, v in spec.items() if k not in SPEC_TEXT_KEYS}}


def frozen_next(frozen: dict[str, dict], cards: dict[str, dict], specs: dict[str, dict],
                hashes: dict[str, str]) -> dict[str, dict]:
    """check_cards.json after a green run: a moved card keeps its frozen entry, every other card as it plays now."""
    return {n: without_text(frozen[n] if n in frozen and (hashes[n] != frozen[n]["text_hash"]
                                                          or core.row_moved(cards[n], frozen[n]["card"]))
                            else {"text_hash": hashes[n], "card": cards[n], "spec": specs.get(n)})
            for n in sorted(hashes) if n in cards}


def frozen_text(cards: dict[str, dict]) -> str:
    """check_cards.json's text: a note, then one card per line in number order (a new card is a one-line diff)."""
    lines = [f"  {json.dumps(n)}: {json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'))}"
             for n, v in sorted(cards.items())]
    return '{"note": ' + json.dumps(FROZEN_NOTE) + ',\n "cards": {\n' + ",\n".join(lines) + "\n}}\n"


def write_atomic(path: Path, text: str) -> None:
    """Write through a temp sibling and os.replace, so a reader never sees half a file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


###############
# playable.json (contract S10)
###############


def tier_of(num: str) -> str:
    """vanilla (no text), else its spec's status; text without a spec awaits an agent translation (effects.md 6.1)."""
    if not core.CARDS[num]["has_text"]:
        return "vanilla"
    return core.SPECS[num]["status"] if num in core.SPECS else "agent"


def own_tests(specs: dict[str, dict]) -> dict[str, list[str]]:
    """card:test -> failures of every scenario test of the given (loaded) spec records, agent batches included."""
    return dict(scenario.run_tests([s for s in specs.values() if s.get("tests")]))


def tested_cards(tests: dict) -> dict[str, list[str]]:
    """number -> failures of every own scenario test of that card."""
    out = {}
    for name, failed in tests.items():
        out.setdefault(name.split(":")[0], []).extend(failed)
    return out


def effects_module(name: str, file: str) -> ModuleType:
    """A cards/effects module loaded by path once per process (that directory holds a validate.py others import)."""
    if name not in sys.modules:
        found = importlib.util.spec_from_file_location(name, core.SPEC_DIR / file)
        module = importlib.util.module_from_spec(found)
        sys.modules[name] = module
        found.loader.exec_module(module)
    return sys.modules[name]


def census_behind(rows: dict[str, dict]) -> list[str]:
    """Corpus cards whose census.json row is missing or whose text_hash is not the compiler's for their current text."""
    compiler = effects_module("op_effect_compiler", "compiler.py")
    return sorted(c["number"] for c in compiler.load_cards(core.CARD_FILE)
                  if rows.get(c["number"], {}).get("text_hash") != compiler.text_hash(c))


def refuse_import() -> None:
    """Raise ImportError unless this file is the program being run, so an import writes nothing (phase 18 rule 2)."""
    if Path(sys.argv[0] or ".").resolve() != Path(__file__).resolve():
        raise ImportError(f"{Path(__file__).name} is a program: run it, do not import it")


def property_passes(census: dict[str, dict]) -> dict[str, bool] | None:
    """number -> pass of the property tests run on the card's current text (census hash); None without the file."""
    if not PROPERTY_FILE.exists():
        return None
    return {n: r["pass"] and r.get("text_hash") == census.get(n, {}).get("text_hash")
            for n, r in json.loads(PROPERTY_FILE.read_text(encoding="utf-8")).items()}


def playable(smoke: dict, tests: dict, props: dict | None) -> dict:
    """The playable record: per corpus card its tier and engine_ok (spec loads, smoke, own and property tests pass)."""
    own = tested_cards(tests)
    cards = {}
    for num in sorted(n for n in core.CARDS if n != core.DON):
        tier = tier_of(num)
        fails = smoke.get(num, ([], set()))[0]
        proven = tier != "template" or props is None or props.get(num, False)
        ok = tier == "vanilla" or (num in core.SPECS and not fails and not own.get(num) and proven)
        cards[num] = {"tier": tier, "engine_ok": ok}
    counts = {t: Counter(c["engine_ok"] for c in cards.values() if c["tier"] == t)
              for t in ("vanilla", "template", "agent", "custom")}
    return {"version": 2, "written_by": "engine2/suite.py", "cards": cards,
            "counts": {t: {"cards": sum(v.values()), "engine_ok": v[True]} for t, v in counts.items()}}


def held_reasons(num: str, card: dict, smoke: dict, own: dict, props: dict | None, stale: dict[str, list[dict]],
                 census: dict[str, dict]) -> list[str]:
    """Why a card is held back (not engine_ok): the first cause of each kind, in pipeline order."""
    out = []
    if card["tier"] != "vanilla" and num not in core.SPECS:
        row = census.get(num, {})
        if num in stale:
            out.append(f"stale spec: the printed text changed since its {stale[num][-1]['file']} record (errata)")
        elif row.get("status") == "residue":
            out.append(f"no spec yet: residue {row['residue_class']}/{row['residue_bucket']} (an agent batch, D6)")
        else:
            out.append(f"no spec (census status {row.get('status')})")
    fails = smoke.get(num, ([], set()))[0]
    out += [f"smoke: {fails[0]}"] if fails else []
    out += [f"own test failing: {own[num][0]}"] if own.get(num) else []
    if card["tier"] == "template" and props is not None and not props.get(num, False):
        out.append("property tests failing, or run on older text" if num in props
                   else "no property test result (run property_tests.py)")
    return out


###############
# Self-check: pilots, regression, rules rows, Python checks green; smoke run; every check before playable.json
###############

refuse_import()
CENSUS_ROWS = {r["number"]: r for r in json.loads(CENSUS_FILE.read_text(encoding="utf-8"))["per_card"]}
BEHIND = census_behind(CENSUS_ROWS)
if BEHIND:
    print(f"FAILED: census.json is behind the corpus for {len(BEHIND)} cards ({BEHIND[:10]}); run "
          f"tools/fetch_cards.py (it rebuilds census.json from the fetched text) first. Nothing written.")
    sys.exit(1)
TESTS = own_tests(core.SPECS)                                 # the loaded record's tests: a later agent record wins
PILOT_NUMS = {s["number"] for s in scenario.loaded_pilots()}  # a pilot an agent record overrides runs as agent
PILOTS = {n: f for n, f in TESTS.items() if n.split(":")[0] in PILOT_NUMS}
AGENT = {n: f for n, f in TESTS.items() if n not in PILOTS}
STALE = {}  # number -> its stale records (D38: held back unless a fresh record won)
for REC in core.STALE_SPECS:
    STALE.setdefault(REC["number"], []).append(REC)
HELD_PILOTS = {n for n, recs in STALE.items() if any(r["file"] == scenario.PILOT_FILE.name for r in recs)}
RULES_SAVED = core.overlay(*core.SELF_CHECK)  # rule scenarios on the cards they were written against (D38)
REGRESSION = run_named(SCENARIOS["regression"])
RULE_TESTS = run_named([r["test"] for r in SCENARIOS["rules"] if "test" in r])
CHECKS = {name: run_check(name) for name in PY_CHECKS}
core.overlay(*RULES_SAVED)
ROWS = [(r, row_failures(r, TESTS, REGRESSION, RULE_TESTS, CHECKS, HELD_PILOTS)) for r in SCENARIOS["rules"]]
assert [row_failures({"pilot": "X:t"}, tests, {}, {}, {}, {"X"}) for tests in ({}, {"X:t": ["late"]}, {"X:t": []})] == [
    [], ["late"], []], "a stale pilot's row is excused only while no loaded record (an agent override) runs its test"
HELD_ROWS = [r["cr"] for r in SCENARIOS["rules"] if r.get("pilot", "").split(":")[0] in HELD_PILOTS]
GROUPS = (("pilot", PILOTS), ("agent", AGENT), ("regression", REGRESSION), ("python", CHECKS))
for GROUP, RESULTS in GROUPS:
    for NAME, FAILED in RESULTS.items():
        if FAILED:
            print(f"FAIL {GROUP} {NAME}" + "".join(f"\n    {x}" for x in FAILED))
for ROW, FAILED in ROWS:
    if FAILED:
        print(f"FAIL rules {ROW['row']} {ROW['cr']}" + "".join(f"\n    {x}" for x in FAILED))
BAD = {g: [n for n, f in r.items() if f] for g, r in GROUPS}
BAD["rules"] = [r["cr"] for r, f in ROWS if f]
print(f"pilots {len(PILOTS)}, agent tests {len(AGENT)}, regression {len(REGRESSION)}, rules rows {len(ROWS)} "
      f"({dict(Counter(next(k for k in EVIDENCE_KEYS if k in r) for r, _ in ROWS))}), python checks {len(CHECKS)}; "
      f"failing {dict((g, len(v)) for g, v in BAD.items())}")
LOADED_PILOT_TESTS = sum(len(s.get("tests", [])) for s in scenario.loaded_pilots())
assert PILOTS and len(PILOTS) == LOADED_PILOT_TESTS, f"{len(PILOTS)} pilot tests run, {LOADED_PILOT_TESTS} loaded"
assert not any(v for g, v in BAD.items() if g != "agent"), f"suite not green: {BAD}"
SMOKE = smoke_all()
SMOKE_FAILED = {n: f for n, (f, _) in SMOKE.items() if f}
for NUM, FAILED in sorted(SMOKE_FAILED.items()):
    print(f"FAIL smoke {NUM}" + "".join(f"\n    {x}" for x in FAILED[:3]))
PROPS = property_passes(CENSUS_ROWS)
PROP_NUM = min(PROPS) if PROPS else None  # a result on older text proves nothing (errata after the last run)
assert PROPS is None or not property_passes({**CENSUS_ROWS, PROP_NUM: {"text_hash": "older"}})[PROP_NUM]
PLAYABLE = playable(SMOKE, TESTS, PROPS)
CARDS_OUT = PLAYABLE["cards"]
OWN = tested_cards(TESTS)
for NUM, CARD in CARDS_OUT.items():
    if not CARD["engine_ok"]:
        CARD["why"] = held_reasons(NUM, CARD, SMOKE, OWN, PROPS, STALE, CENSUS_ROWS)
# a loaded agent-tier record whose own tests pass, made to fail: its card loses engine_ok
GATE_NUM = next(n for n, s in sorted(core.SPECS.items()) if s["status"] == "agent" and s.get("tests")
                and n in CARDS_OUT and CARDS_OUT[n]["engine_ok"])
GATE_SPEC = json.loads(json.dumps(core.SPECS[GATE_NUM]))
GATE_SPEC["tests"][0]["expect"] = [{"in": "1.hand", "count": 999}]
GATE = playable(SMOKE, {**TESTS, **own_tests({GATE_NUM: GATE_SPEC})}, PROPS)["cards"][GATE_NUM]
SLICE_HELD = [n for n in SLICE if n != core.DON and not core.implemented(n)]  # a slice card with only a stale spec
assert not GATE["engine_ok"], "a loaded record's failing test clears engine_ok"
assert not any(CARDS_OUT[n.split(":")[0]]["engine_ok"] for n in BAD["agent"]), "failing agent tests gate their card"
assert all(CARDS_OUT[n]["engine_ok"] for n in SLICE if n != core.DON and n not in SLICE_HELD), "slice playable"
assert all(c.get("why") for c in CARDS_OUT.values() if not c["engine_ok"]), "a hold without a why"
assert all(not CARDS_OUT[n]["engine_ok"] for n in STALE if n in CARDS_OUT and not core.implemented(n)), (
    "a card with text and only stale records is held (one whose text is gone is vanilla)")
assert PROPS is None or not any(CARDS_OUT[n]["engine_ok"] for n, ok in PROPS.items()
                                if not ok and n in CARDS_OUT and CARDS_OUT[n]["tier"] == "template")
assert not BAD["agent"], f"agent tests failing (a record merges only when its tests pass, effects 6.2): {BAD['agent']}"

###############
# Write: playable.json and check_cards.json only after every check above passed, each through a temp file
###############

FIX_LIVE = {"A": {"power": 2}, "B": {"power": 1, "new_field": 0}, "C": {"power": 1}}  # frozen_next on made-up cards
assert frozen_next({"A": {"text_hash": "h", "card": {"power": 1}, "spec": None},
                    "B": {"text_hash": "old", "card": {"power": 1}, "spec": None},
                    "C": {"text_hash": "h", "card": {"power": 1}, "spec": None}},
                   FIX_LIVE, {"C": {"v": 1}}, {"A": "h", "B": "h", "C": "h", "D": "h"}) == {
    "A": {"text_hash": "h", "card": {"power": 1}, "spec": None}, "B": {"text_hash": "old", "card": {"power": 1},
                                                                       "spec": None},
    "C": {"text_hash": "h", "card": {"power": 1}, "spec": {"v": 1}}}, (
    "moved cards keep their line, the rest refresh")
assert json.loads(frozen_text({"A": {"x": "é"}}))["cards"] == {"A": {"x": "é"}}
HASHES = {n: r["text_hash"] for n, r in CENSUS_ROWS.items()}
FROZEN_NOW = frozen_next(core.frozen_cards(), core.CARDS, core.SPECS, HASHES)
write_atomic(PLAYABLE_FILE, json.dumps(PLAYABLE, indent=1, sort_keys=True) + "\n")
write_atomic(core.CHECK_FILE, frozen_text(FROZEN_NOW))
assert json.loads(PLAYABLE_FILE.read_text(encoding="utf-8"))["cards"] == CARDS_OUT
assert core.frozen_cards() == FROZEN_NOW and not list(core.CHECK_FILE.parent.glob("*.tmp")), "check_cards.json"
RAISED = sorted(set().union(*(k for _, k in SMOKE.values())))
PROVEN = "absent" if PROPS is None else f"{sum(PROPS.values())}/{len(PROPS)} pass"
print(f"smoke run: {len(SMOKE)} cards with a spec, {sum(len(core.SPECS[n]['abilities']) for n in SMOKE)} abilities, "
      f"{len(SMOKE_FAILED)} cards failing; decision kinds raised {RAISED}")
print(f"property results {PROVEN}")
print(f"playable.json: {len(CARDS_OUT)} cards; per tier {PLAYABLE['counts']}")
print(f"check_cards.json: {len(FROZEN_NOW)} cards frozen for the self-checks and scenario tests; moved since frozen: "
      f"records {sorted(core.SELF_CHECK[0])}, rows {sorted(core.SELF_CHECK[1])}")
HELD_BACK = Counter(c["why"][0].split(":")[0] for c in CARDS_OUT.values() if c.get("why"))
print(f"held back {sum(HELD_BACK.values())} (first reason {dict(HELD_BACK)}; `cards/effects/agent/batch.py pending` "
      f"lists each with its batch); stale records {len(core.STALE_SPECS)}")
if HELD_ROWS or SLICE_HELD:
    print(f"WARNING: rules rows whose pilot evidence is held back as stale {HELD_ROWS}; slice cards held back "
          f"{SLICE_HELD}")
print("engine2.suite: self-check passed")
