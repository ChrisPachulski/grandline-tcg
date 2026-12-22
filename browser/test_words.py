"""The words of a duel: a sentence or silence for every event kind, and readable labels for every "choose one"."""

###############
# Imports and constants
###############

import importlib
import io
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

if __package__:
    from . import play
else:
    import play

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
# serve.py answers stdin until it closes, so an import needs an empty one.
with mock.patch.object(sys, "stdin", io.StringIO("")), mock.patch.dict(os.environ, {"GRANDLINE_SKIP_CHECKS": "1"}):
    serve = importlib.import_module("serve")

TYPES = (ROOT / "browser" / "web" / "types.d.ts").read_text(encoding="utf-8")
KINDS = set(re.findall(r'"([a-z_]+)"', TYPES.split("type EventKind =")[1].split(";")[0]))
CARDS = {"A": {"name": "Nami"}, "B": {"name": "Koby"}, "C": {"name": 'Eustass"Captain"Kid'}}
NAMES = {1: "Nami #1", 2: "Koby #2", 3: 'Eustass"Captain"Kid #3', 4: "Nami #4"}
ROOM = {2: "You", 1: "Opponent"}
NAMI, KOBY, HIDDEN = {"id": 1, "number": "A"}, {"id": 2, "number": "B"}, {"id": 9, "number": None}
TEXT = "[DON!! x1] [On Play]/[When Attacking] DON!! −1 (You may return the specified number of DON!! cards from your " \
       "field to your DON!! deck.): draw 1 card."
# kind: (fields, the line when seat 1 is You, the line when seat 1 is the opponent in a room)
LINES = {
    "game_started": ({"seats": ["human", "ai"], "first_seat": 1}, None, None),
    "mulligan": ({"redraw": False}, "You keep the opening hand.", "Opponent keeps the opening hand."),
    "turn_started": ({"turn": 3}, "Turn 3 · Your turn", "Turn 3 · Opponent's turn"),
    "phase_started": ({"phase": "main"}, None, None),
    "card_moved": ({"from": "character_area", "to": "hand", "reason": "bounce", "card": NAMI},
                   "Nami goes to your hand.", "Nami goes to Opponent's hand."),
    "card_played": ({"card": KOBY, "from": "hand", "by_effect": False}, "You play Koby.", "Opponent plays Koby."),
    "event_activated": ({"card": KOBY}, "You play the Event Koby.", "Opponent plays the Event Koby."),
    "trigger_activated": ({"card": KOBY}, "You use the Trigger on Koby.", "Opponent uses the Trigger on Koby."),
    "effect_started": ({"card": NAMI, "ability": "A#1", "text": TEXT}, *["Nami: DON!! −1: draw 1 card."] * 2),
    "effect_ended": ({"card": NAMI, "ability": "A#1", "text": TEXT}, None, None),
    "card_rested": ({"card": 1}, None, None),
    "card_set_active": ({"card": 1}, None, None),
    "don_given": ({"don": 7, "card": 1}, "You give 1 DON!! to Nami.", "Opponent gives 1 DON!! to Nami."),
    "don_taken_back": ({"don": 7, "card": 1}, None, None),
    "don_returned": ({"dons": [7, 8], "count": 2}, "You return 2 DON!! to the DON!! deck.",
                     "Opponent returns 2 DON!! to the DON!! deck."),
    "attack_declared": ({"attacker": 1, "target": 3}, *['Nami attacks Eustass"Captain"Kid.'] * 2),
    "block_declared": ({"blocker": 2, "attacker": 3}, "You block with Koby.", "Opponent blocks with Koby."),
    "counter_used": ({"card": KOBY, "target": 1, "power": 1000}, "You counter with Koby (+1000).",
                     "Opponent counters with Koby (+1000)."),
    "battle_step": ({"step": "block"}, None, None),
    "battle_result": ({"attacker": 1, "target": 3, "attacker_power": 6000, "target_power": 5000, "attacker_won": True},
                      *["6000 against 5000: the attack lands."] * 2),
    "damage_dealt": ({"attacker": 3}, None, None),
    "life_lost": ({"life_count": 4, "to": "hand"}, "You lose a Life card. 4 left.", "Opponent loses a Life card. 4 left."),
    "knocked_out": ({"card": NAMI}, *["Nami is K.O.'d."] * 2),
    "battle_ended": ({"attacker": 1, "target": 3}, None, None),
    "power_changed": ({"card": 1, "power": 7000}, None, None),
    "cards_revealed": ({"cards": [NAMI, KOBY]}, "You reveal Nami, Koby.", "Opponent reveals Nami, Koby."),
    "cards_looked_at": ({"owner": 2, "count": 1, "cards": None}, "You look at 1 of AI's cards.",
                        "Opponent looks at 1 of your cards."),
    "deck_shuffled": ({}, "You shuffle your deck.", "Opponent shuffles their deck."),
    "life_card_turned": ({"face_up": True, "card": NAMI}, "You turn a Life card face-up: Nami.",
                         "Opponent turns a Life card face-up: Nami."),
    "replacement_applied": ({"card": 1, "process": "ko"}, *["An effect changes what happens to Nami."] * 2),
    "game_over": ({"winner": 1, "loser": 2, "reason": "life", "draw": False}, None, None),
    "engine_note": ({"type": "new_thing"}, None, None),
}


###############
# Tests
###############


def said(kind: str, table: dict[int, str] = play.SEATS, **fields: object) -> str | None:
    """The line of one event of seat 1, with the names both callers build."""
    return play.event_text({"seq": 1, "kind": kind, "seat": 1, **fields}, NAMES, CARDS, table)


class WordsTests(unittest.TestCase):
    def test_every_event_kind_is_a_sentence_or_silence(self):
        self.assertEqual(set(LINES), KINDS)
        for kind, (fields, you, other) in LINES.items():
            with self.subTest(kind):
                self.assertEqual(said(kind, **fields), you)
                self.assertEqual(said(kind, ROOM, **fields), other)
        self.assertIsNone(said("a_kind_of_tomorrow", value=3))

    def test_a_copy_tag_shows_only_between_namesakes(self):
        self.assertEqual(said("attack_declared", attacker=1, target=4), "Nami #1 attacks Nami #4.")
        terminal = {1: "#1 Nami", 4: "#4 Nami", 2: "#2 Koby"}
        for target, line in ((4, "Nami #1 attacks Nami #4."), (2, "Nami attacks Koby.")):
            event = {"kind": "attack_declared", "seat": 1, "attacker": 1, "target": target}
            self.assertEqual(play.event_text(event, terminal, CARDS), line)

    def test_cards_out_of_sight_and_quiet_moves(self):
        self.assertEqual(said("attack_declared", attacker=88, target=3), 'A Character attacks Eustass"Captain"Kid.')
        self.assertEqual(said("cards_revealed", cards=[HIDDEN]), "You reveal a card.")
        self.assertEqual(said("cards_looked_at", owner=1, count=2, cards=[NAMI, KOBY]), "You look at 2 cards: Nami, Koby.")
        self.assertEqual(said("card_moved", **{"from": "deck", "to": "hand", "reason": "draw", "card": None}),
                         "You draw a card.")
        self.assertIsNone(said("card_moved", **{"from": "character_area", "to": "trash", "reason": "ko", "card": NAMI}))
        self.assertIsNone(said("counter_used", card=KOBY, target=1, power=0), "its Event line already said it")

    def test_a_whole_battle_reads_right_from_both_sides(self):
        battle = [("attack_declared", 1, {"attacker": 1, "target": 3}), ("block_declared", 2, {"blocker": 2, "attacker": 1}),
                  ("counter_used", 2, {"card": KOBY, "target": 2, "power": 2000}),
                  ("battle_result", None, {"attacker_power": 5000, "target_power": 5000, "attacker_won": True}),
                  ("knocked_out", 2, {"card": KOBY}), ("life_lost", 2, {"life_count": 0, "to": "hand"}),
                  ("trigger_activated", 2, {"card": NAMI})]
        read = lambda seats: [play.event_text({"kind": k, **({"seat": s} if s else {}), **f}, NAMES, CARDS, seats)
                              for k, s, f in battle]
        shared = ['Nami attacks Eustass"Captain"Kid.', "5000 against 5000: the attack lands.", "Koby is K.O.'d."]
        self.assertEqual(read(ROOM), [shared[0], "You block with Koby.", "You counter with Koby (+2000).", *shared[1:],
                                      "You lose a Life card. 0 left.", "You use the Trigger on Nami."])
        self.assertEqual(read(play.SEATS), [shared[0], "AI blocks with Koby.", "AI counters with Koby (+2000).",
                                            *shared[1:], "AI loses a Life card. 0 left.", "AI uses the Trigger on Nami."])

    def test_whole_games_never_leak_engine_words(self):
        server, lines = serve.new_server(), 0
        cards = {n: {"name": c["name"]} for n, c in serve.core.CARDS.items()}
        for seed in range(3):
            game = serve.dispatch(server, {"op": "start", "seats": ["ai", "ai"], "seed": seed})["game"]
            serve.dispatch(server, {"op": "ai", "game": game, "repeat": True, "level": "rookie"})
            for seat in (1, 2):
                for event in serve.events_since(server["games"][game], seat, 0):
                    line = play.event_text(event, {}, cards, {seat: "You", 3 - seat: "Opponent"})
                    if line:
                        lines += 1
                        self.assertNotRegex(line, r"=|\bseat\b|_|\bNone\b|#\d|You \w+s |^[a-z]", event)
        self.assertGreater(lines, 250)

    def test_every_choose_one_has_readable_options(self):
        modes = [(i, m) for i, a in serve.core.ABILITY.items() for m in serve.mode_steps(a)]
        self.assertGreaterEqual(len(modes), 41)
        for ability, mode in modes:
            count = len(mode["options"])
            words = serve.mode_texts(ability, count)
            with self.subTest(ability):
                self.assertEqual(len(set(words)), count)
                for n in range(count):
                    label = play.choice_text({"do": "pick_modes", "modes": [n]}, {}, {}, {"mode_texts": words})
                    self.assertRegex(label, r"^[A-Z].+\.$")
                    self.assertNotRegex(label, r"Modes|Option \d|None|_")
        self.assertEqual(serve.mode_texts(None, 2), ["Option 1", "Option 2"])
        self.assertEqual(play.choice_text({"do": "pick_modes", "modes": [1]}, {}, {}, {}), "Option 2")


if __name__ == "__main__":
    unittest.main()
