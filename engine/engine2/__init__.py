"""engine2: the One Piece Card Game engine v2 package (rules_gap 5, effects 4). Re-exports the engine interface
(load_cards, new_game, pending, legal_actions, apply, ai_choose) and the helpers its callers read (serve.py is one).
Every engine2/ext_*.py module is imported last: a later lane registers op
handlers, timings, custom hooks or replacements in a new file without editing the core.
"""

###############
# Imports and constants
###############

import importlib
import os
import pkgutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # bare run: OP/server holds engine2
from engine2 import ai, core, game, ops
from engine2.ai import ai_choose
from engine2.core import (
    CARDS,
    DECKS,
    HAND_SIZE,
    ZONES,
    deck_list,
    field,
    find,
    is_leader,
    keywords,
    lose,
    other,
    player,
)
from engine2.core import power as power_of
from engine2.game import apply, legal_actions, load_cards, new_game, pending

__all__ = [
    "CARDS", "DECKS", "EXTENSIONS", "HAND_SIZE", "ZONES",
    "ai", "ai_choose", "apply", "core", "deck_list", "field", "find", "game",
    "is_leader", "keywords", "legal_actions", "load_cards", "lose", "new_game",
    "ops", "other", "pending", "player", "power_of",
]

PACKAGE_DIR = Path(__file__).resolve().parent
EXTENSIONS = [importlib.import_module(f"engine2.{m.name}") for m in pkgutil.iter_modules([str(PACKAGE_DIR)])
              if m.name.startswith("ext_")]

###############
# Self-check: the interface answers like engine.py's and an extension slot is open
###############

if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK_SAVED = core.overlay(*core.SELF_CHECK)  # cards as the checks were written against them (D38), restored after
    (CHECK_DECK_1, CHECK_LEADER_1), (CHECK_DECK_2, CHECK_LEADER_2) = deck_list("ST-01"), deck_list("ST-02")
    CHECK_STATE = new_game(CHECK_DECK_1, CHECK_DECK_2, CHECK_LEADER_1, CHECK_LEADER_2, 21)
    assert pending(CHECK_STATE) == {"seat": 1, "kind": "mulligan"}
    assert legal_actions(CHECK_STATE, 1) == [{"kind": "keep"}, {"kind": "mulligan"}] and not legal_actions(CHECK_STATE, 2)
    CHECK_EVENTS = apply(CHECK_STATE, 1, ai_choose(CHECK_STATE, 1))
    CHECK_EVENTS += apply(CHECK_STATE, 2, ai_choose(CHECK_STATE, 2))
    assert pending(CHECK_STATE)["kind"] == "main" and {"type": "turn", "turn": 1, "active": 1} in CHECK_EVENTS
    assert power_of(CHECK_STATE, player(CHECK_STATE, 1)["leader"][0]["iid"]) == 5000
    CHECK_CARDS = load_cards()
    assert all(CHECK_CARDS[n]["effect_implemented"] for n in CHECK_DECK_1 + CHECK_DECK_2 + [CHECK_LEADER_1, CHECK_LEADER_2])
    INTERFACE = (load_cards, new_game, pending, legal_actions, apply, ai_choose)
    core.overlay(*CHECK_SAVED)
    print(f"engine2: interface ready ({', '.join(fn.__name__ for fn in INTERFACE)}); {len(CHECK_CARDS)} cards, "
          f"{sum(c['effect_implemented'] for c in CHECK_CARDS.values())} with a spec or no text; "
          f"extensions {[m.__name__ for m in EXTENSIONS]}")
