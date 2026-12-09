"""Engine v2 custom hooks of effects.md 2.7 (work item E7). Of the 8 irregular cards, the deck-out rules and the
start-of-game rule are generic rule records that core and game read; this module fills the other four: the
extra_turn and attack_tax steps (core.CUSTOM) and the don_phase_give_leader and play_characters_rested rules
(core.HOOKS). Every hook is keyed by its function name, never by a card number.
"""

###############
# Imports and constants
###############

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core

###############
# Custom steps (core.CUSTOM)
###############


def extra_turn(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """'Take an extra turn after this one': the turn loop keeps the same turn player once more (CR 6-6-1-4)."""
    state["extra_turns"][str(f["controller"])] += 1
    return "next"


def attack_tax(state: dict, ev: list[dict], f: dict, step: dict) -> str:
    """The selected cards may attack only if their controller trashes N hand cards each time (an attack cost row)."""
    args = step["args"]
    found = [h for h in (core.locate(state, i) for i in f["vars"].get(args["targets"], [])) if h]
    if found:
        core.add_row(state, {"kind": "attack_cost", "targets": [[h[2]["iid"], h[2]["oid"]] for h in found],
                             "steps": [{"op": "discard", "side": "you", "n": args["discard"]}],
                             "source": list(f["src"]), "controller": f["controller"],
                             "until": core.until_of(state, args.get("until"), f["controller"])})
    return "next"


###############
# Rule hooks (core.HOOKS)
###############


def has_rule(state: dict, seat: int, fn: str) -> bool:
    """True when seat's rules carry the custom rule fn and that rule's conditions hold now."""
    lead = core.player(state, seat)["leader"][0]
    ab = core.rule_ability(lead["num"], fn)
    return (fn in state["rules"][str(seat)]["custom"] and ab is not None
            and core.conds_ok(state, core.ctx_of(seat, lead), ab.get("conditions", [])))


def don_phase_give_leader(state: dict, ev: list[dict], seat: int, info: dict) -> None:
    """One DON!! placed during the DON!! Phase is given to the Leader."""
    if info["placed"] and has_rule(state, seat, "don_phase_give_leader"):
        core.give_don(state, ev, core.find(state, info["placed"][0])[2], core.player(state, seat)["leader"][0])


def play_characters_rested(state: dict, ev: list[dict], seat: int, info: dict) -> None:
    """The seat's Character cards are played rested (CR 3-7-5)."""
    if core.category(info["obj"]) == "character" and has_rule(state, seat, "play_characters_rested"):
        info["rested"] = True


core.CUSTOM.update(extra_turn=extra_turn, attack_tax=attack_tax)
core.add_hook("don_phase", don_phase_give_leader)
core.add_hook("play", play_characters_rested)

###############
# Self-check: the four hooks on scratch states (the pilot scenario tests run them in game, scenario.py)
###############

if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
    (CHECK_DECK, _), (CHECK_OTHER, CHECK_OTHER_LEADER) = core.deck_list("ST-01"), core.deck_list("ST-02")
    LIM = core.new_state(CHECK_DECK, CHECK_OTHER, "OP09-022", CHECK_OTHER_LEADER, 3)
    LIM.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    LIM_INFO = {"obj": core.player(LIM, 1)["deck"][0], "rested": False, "by_effect": False}
    play_characters_rested(LIM, [], 1, LIM_INFO)
    assert LIM_INFO["rested"] is (core.category(LIM_INFO["obj"]) == "character"), "Lim: Characters are played rested"
    OTHER_INFO = {"obj": core.player(LIM, 2)["deck"][0], "rested": False, "by_effect": False}
    play_characters_rested(LIM, [], 2, OTHER_INFO)
    assert not OTHER_INFO["rested"], "the opponent's plays are unaffected"
    ROGER = core.new_state(CHECK_DECK, CHECK_OTHER, "OP13-003", CHECK_OTHER_LEADER, 4)
    ROGER.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
    PLACED = core.add_don(ROGER, [], 1, 2, False)
    ROGER_AREA = core.player(ROGER, 1)["cost_area"]
    don_phase_give_leader(ROGER, [], 1, {"placed": [d["iid"] for d in ROGER_AREA[len(ROGER_AREA) - PLACED:]]})
    assert len(core.player(ROGER, 1)["leader"][0]["attached_don"]) == 1 and len(ROGER_AREA) == 1, "Roger: 1 DON!! given"
    FRAME = core.push_frame(LIM, 1, core.player(LIM, 1)["leader"][0], steps=[])
    assert extra_turn(LIM, [], FRAME, {}) == "next" and LIM["extra_turns"] == {"1": 1, "2": 0}
    TAXED = core.grab(LIM, 2, "ST02-004")
    FRAME["vars"]["sel"] = [TAXED["iid"]]
    attack_tax(LIM, [], FRAME, {"args": {"targets": "sel", "discard": 2, "until": "end_of_opponents_next_turn"}})
    TAX_ROW = core.rows(LIM, "attack_cost")[0]
    assert TAX_ROW["targets"] == [[TAXED["iid"], TAXED["oid"]]] and TAX_ROW["until"]["seat"] == 2
    assert [h.__name__ for h in core.HOOKS["play"]].count("play_characters_rested") == 1, "a hook registers once"
    core.overlay(*CHECK_SAVED)
    print(f"engine2.ext_custom: self-check passed; custom steps {sorted(core.CUSTOM)}, "
          f"hooks {{{', '.join(f'{p}: {[h.__name__ for h in fns]}' for p, fns in sorted(core.HOOKS.items()))}}}")
