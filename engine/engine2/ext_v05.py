"""Engine v2 vocabulary of translate batch v05 (grandline_program phase 18, 4.2): the selector key not_keyword, a card
that does not have a keyword now ("one of your Characters ... without [Blocker]"), its printed keywords read unless
negated, plus any granted by an effect. It fills core.FILTERS; schema.json carries the key additively at version 1.
"""

###############
# Imports and constants
###############

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import core

CHECK_KEYWORD = "Blocker"  # the keyword the self-check reads (schema $defs.keyword)

###############
# Selector filter: not_keyword
###############


@core.filt("not_keyword")
def f_not_keyword(state: dict, ctx: dict, want: str, seat: int, zone: str, obj: dict, depth: int) -> bool:
    """Lacks the keyword now (CR 8-2: a negated card loses its printed ones; a granted one counts as had)."""
    return want not in core.keywords_at(state, seat, zone, obj, depth + 1)


###############
# Self-check: the filter on a scratch slice state, alone and as a K.O. event filter
###############

CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
(CHECK_DECK_1, CHECK_LEAD_1), (CHECK_DECK_2, CHECK_LEAD_2) = core.deck_list("ST-01"), core.deck_list("ST-02")
VS = core.new_state(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEAD_1, CHECK_LEAD_2, 5)
VS.update(phase="main", turn=3, active=1, first=1, turns={"1": 2, "2": 1})
CHARACTERS = sorted({n for n in CHECK_DECK_1 if core.info(n)["category"] == "character"})
WITH = core.grab(VS, 1, next(n for n in CHARACTERS if CHECK_KEYWORD in core.printed_keywords(n)))
WITHOUT = core.grab(VS, 1, next(n for n in CHARACTERS if CHECK_KEYWORD not in core.printed_keywords(n)))
LEAD = core.player(VS, 1)["leader"][0]
CTX = core.ctx_of(1, LEAD)
SEL = {"cat": ["character"], "not_keyword": CHECK_KEYWORD}
KO_AB = {"id": "check#1", "kind": "auto", "timing": "ko", "event": {"side": "you", "filter": SEL}}
KO_WITH, KO_WITHOUT = ({"type": "ko", "seat": 1, "iid": c["iid"], "oid": c["oid"], "num": c["num"], "by": 0,
                        "cause": {"kind": "battle"}} for c in (WITH, WITHOUT))
FIELD = [(1, "characters", c) for c in core.player(VS, 1)["characters"]]
assert FIELD and all(core.obj_ok(VS, CTX, {"not_keyword": CHECK_KEYWORD}, *h)
                     != core.obj_ok(VS, CTX, {"keyword": CHECK_KEYWORD}, *h) for h in FIELD), "keyword's complement"
assert not core.obj_ok(VS, CTX, SEL, 1, "characters", WITH) and core.obj_ok(VS, CTX, SEL, 1, "characters", WITHOUT)
assert not core.event_ok(VS, KO_AB, 1, LEAD, KO_WITH) and core.event_ok(VS, KO_AB, 1, LEAD, KO_WITHOUT)
for KIND, CARD in (("keyword", WITHOUT), ("negate", WITH)):
    core.add_row(VS, {"kind": KIND, **({"keyword": CHECK_KEYWORD} if KIND == "keyword" else {}),
                      "targets": [[CARD["iid"], CARD["oid"]]], "source": [LEAD["iid"], LEAD["oid"]], "controller": 1,
                      "ctx": CTX, "until": core.until_of(VS, "this_turn", 1)})
assert core.obj_ok(VS, CTX, SEL, 1, "characters", WITH), "a negated card has lost its printed keyword (CR 8-2)"
assert not core.obj_ok(VS, CTX, SEL, 1, "characters", WITHOUT), "a granted keyword counts as had"
assert core.event_ok(VS, KO_AB, 1, LEAD, KO_WITH) and not core.event_ok(VS, KO_AB, 1, LEAD, KO_WITHOUT)
core.check_invariants(VS)
core.overlay(*CHECK_SAVED)
print(f"engine2.ext_v05: self-check passed; filter not_keyword ({CHECK_KEYWORD!r} printed, granted and negated; "
      f"in a K.O. event filter)")
