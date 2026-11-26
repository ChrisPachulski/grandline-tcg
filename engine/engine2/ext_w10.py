"""Engine v2 vocabulary of translate batch w10 (grandline_program phase 18, 4.2): the condition once_per_turn_used, true
when the source card's ability <its number>#k has already spent its [Once Per Turn] this turn (CR 10-2-13). One
printed [Once Per Turn] ability that the records must split (a replacement has one 'by', so "removed by your opponent"
is one record for a battle and one for an opponent's effect) keeps one use per turn: each record carries
{"op": "not", "cond": {"op": "once_per_turn_used", "ability": <the other record's k>}}. It reads the per-object opt
map core keeps (spent at activation, CR 10-2-13-5; a card that moved is a new object with none, CR 10-2-13-4). It
fills core.CONDITIONS; schema.json carries the condition additively at version 1.
"""

###############
# Imports and constants
###############

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core

COND = "once_per_turn_used"  # the condition op this module registers (schema $defs.condition)

###############
# Condition: once_per_turn_used
###############


def ability_id(num: str, k: int) -> str:
    """The id of a card's k-th ability record (effects.md 3.1: <number>#k)."""
    return f"{num}#{k}"


@core.cond(COND)
def c_once_per_turn_used(state: dict, ctx: dict, c: dict, depth: int) -> bool:
    """The source object's ability #k spent its [Once Per Turn] this turn; False once that object is gone (CR 3-1-6)."""
    hit = core.alive(state, ctx["src"]) if core.src_iid(ctx) else None  # same iid and oid: never a later object
    return hit is not None and hit[2].get("opt", {}).get(ability_id(hit[2]["num"], c["ability"])) == state["turn"]


###############
# Check helpers: a split [Once Per Turn] replacement as fixture records
###############


def fixture_record(num: str, k: int, by: str, other: int) -> dict:
    """A replacement record of a [Once Per Turn] ability split by cause, blocked once the other record was used."""
    return {"id": ability_id(num, k), "source": "effect", "line": 0, "kind": "replacement", "once_per_turn": True,
            "optional": True, "conditions": [{"op": "not", "cond": {"op": COND, "ability": other}}],
            "replaces": {"event": "remove", "target": {"side": "you", "cat": ["character"]}, "by": by},
            "steps": [{"op": "draw", "n": 1}]}


def offered_ids(state: dict, process: str, hit: tuple, cause: dict) -> list[str]:
    """Ability ids of the replacements core would offer for a process on hit."""
    return [c["ab"] for c in core.replacements(state, process, hit, cause)]


###############
# Self-check: two records of one [Once Per Turn] replacement on a scratch slice state
###############

CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
(CHECK_DECK_1, CHECK_LEAD_1), (CHECK_DECK_2, CHECK_LEAD_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
CHARACTERS = sorted({n for n in CHECK_DECK_1 if core.info(n)["category"] == "character"})
FIX = CHARACTERS[0]
VICTIM = next(n for n in CHARACTERS if n != FIX and not core.abilities(n, "replacement"))
FIX_SPEC = {"number": FIX, "name": core.info(FIX)["name"], "text_hash": "check", "status": "agent",
            "abilities": [fixture_record(FIX, 1, "battle", 2), fixture_record(FIX, 2, "opponent_effect", 1)]}
FIX_SAVED = core.overlay({FIX: FIX_SPEC})
VS = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
VS.update(phase="main", turn=4, active=2, first=1, turns={"1": 2, "2": 2})
SRC, PREY = core.grab(VS, 1, FIX), core.grab(VS, 1, VICTIM)
OPP_LEAD = core.player(VS, 2)["leader"][0]
HIT = (1, "characters", PREY)
BATTLE = {"kind": "battle", "source": OPP_LEAD["iid"], "controller": 2}
OPP_EFFECT = {"kind": "effect", "source": OPP_LEAD["iid"], "controller": 2, "num": OPP_LEAD["num"]}
OWN_EFFECT = {**OPP_EFFECT, "source": SRC["iid"], "controller": 1, "num": SRC["num"]}
CTX = core.ctx_of(1, SRC)
USED_1 = [{"op": COND, "ability": 1}]
assert not core.conds_ok(VS, CTX, USED_1), "nothing spent yet"
assert offered_ids(VS, "ko", HIT, BATTLE) == [ability_id(FIX, 1)], "a battle K.O.: the battle record"
assert offered_ids(VS, "remove", HIT, OPP_EFFECT) == [ability_id(FIX, 2)], "an opponent's effect: the other record"
assert offered_ids(VS, "remove", HIT, OWN_EFFECT) == [], "your own effect: neither"
SRC["opt"][ability_id(FIX, 1)] = VS["turn"]
assert core.conds_ok(VS, CTX, USED_1) and not core.conds_ok(VS, CTX, [{"op": COND, "ability": 2}])
assert offered_ids(VS, "remove", HIT, OPP_EFFECT) == [] and offered_ids(VS, "ko", HIT, BATTLE) == [], (
    "the battle record used this turn: neither record again this turn")
VS["turn"] += 1
assert not core.conds_ok(VS, CTX, USED_1), "a new turn: nothing spent"
assert offered_ids(VS, "remove", HIT, OPP_EFFECT) == [ability_id(FIX, 2)], "a new turn: usable again"
SRC["opt"][ability_id(FIX, 1)] = VS["turn"]
MOVED = core.move(VS, [], SRC, "hand", "test")
MOVED_CTX = core.ctx_of(1, MOVED)
assert not core.conds_ok(VS, CTX, USED_1) and not core.conds_ok(VS, MOVED_CTX, USED_1), (
    "the source moved: the old context names no live object, the new object spent nothing (CR 10-2-13-4)")
MOVED["opt"][ability_id(FIX, 1)] = VS["turn"]
assert core.conds_ok(VS, MOVED_CTX, USED_1) and not core.conds_ok(VS, CTX, USED_1), (
    "a context of the old object never reads the new object's [Once Per Turn] (CR 3-1-6)")
core.check_invariants(VS)
core.overlay(*FIX_SAVED)
assert core.SPECS.get(FIX) == FIX_SAVED[0][FIX], "the fixture card plays its own record again"
core.overlay(*CHECK_SAVED)
print(f"engine2.ext_w10: self-check passed; condition {COND} (a split [Once Per Turn] replacement: one record per "
      f"cause, one use a turn across both, again next turn, nothing spent after the source moved)")
