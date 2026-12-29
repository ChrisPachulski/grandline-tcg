"""The words of a duel: a sentence or silence for every event kind, and readable labels for every "choose one"."""

###############
# Imports and constants
###############

import importlib
import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

if __package__:
    from . import formats, gui, play
else:
    import formats
    import gui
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
    "counter_used": ({"card": KOBY, "target": 1, "power": 1000}, "You counter with Koby (+1000) on Nami.",
                     "Opponent counters with Koby (+1000) on Nami."),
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


def deck(name: str) -> dict:
    """A starter as a deck spec."""
    return next(dict(leader=d["leader"], cards=d["cards"]) for d in formats.RULES["decks"] if d["id"] == name)


def lists_in(node: Any) -> list[dict]:
    """Every deck list inside the tournament shelf, as deck specs."""
    if isinstance(node, dict):
        if isinstance(node.get("cards"), (list, dict)) and node.get("leader"):
            pairs = node["cards"].items() if isinstance(node["cards"], dict) else node["cards"]
            return [dict(leader=node["leader"], cards=[list(p) for p in pairs])]
        return [spec for value in node.values() for spec in lists_in(value)]
    return [spec for value in node for spec in lists_in(value)] if isinstance(node, list) else []


def busy(ask: dict) -> int:
    """The choice of a player who attacks, plays or activates whenever that is offered."""
    wanted = [c for do in ("attack", "play_card", "activate_effect") for c in ask["choices"] if c["do"] == do]
    return (wanted or ask["choices"])[0]["n"]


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

    def test_a_leader_and_its_namesake_carry_copy_tags(self):
        cards = {"L": {"name": "Luffy", "power": 5000}, "C": {"name": "Luffy", "power": 6000}, "K": {"name": "Kid", "power": 5000}}
        side = lambda seat, i, number, *more: {"seat": seat, "leader": {"id": i, "number": number, "power": 5000, "don": []},
                                               "character_area": list(more), "stage_area": []}
        copy = {"id": 170, "number": "C", "power": 6000, "don": []}
        board = play.board_of({"active_seat": 2, "you": side(1, 194, "L", copy), "opponent": side(2, 175, "K")})
        names = {194: "Luffy #194", 170: "Luffy #170", 175: "Kid #175"}
        card = {"id": 170, "number": "C"}
        gone = {"kind": "card_moved", "seat": 1, "from": "character_area", "to": "trash", "reason": "ko", "card": card}
        events = [{"kind": "attack_declared", "seat": 2, "attacker": 175, "target": 170}, gone,
                  {"kind": "knocked_out", "seat": 1, "card": card}, {"kind": "attack_declared", "seat": 2, "attacker": 175, "target": 194}]
        self.assertEqual(play.log_text(events, names, cards, board=board)[0],
                         ["Kid attacks Luffy #170.", "Luffy #170 is K.O.'d.", "Kid attacks Luffy."])
        drawn = {**gone, "from": "life", "to": "hand", "reason": "life", "card": {"id": 7, "number": "K"}}
        self.assertEqual(play.log_text([drawn], names, cards, board=board)[0], ["Kid goes to your hand."])

    def test_an_effect_that_changes_power_is_logged(self):
        cards = {"L": {"name": "Luffy", "power": 5000}, "K": {"name": "Kid", "power": 5000}}
        side = lambda seat, i, number: {"seat": seat, "leader": {"id": i, "number": number, "power": 5000, "don": []},
                                        "character_area": [], "stage_area": []}
        board = play.board_of({"active_seat": 1, "you": side(1, 194, "L"), "opponent": side(2, 175, "K")})
        now = lambda i, power: {"kind": "power_changed", "card": i, "power": power}
        read = lambda *events: play.log_text(list(events), {194: "Luffy #194", 175: "Kid #175"}, cards, board=board)[0]
        gift = {"kind": "don_given", "seat": 1, "don": 9, "card": 194}
        self.assertEqual(read(now(194, 6000), now(175, 3000)),
                         ["Luffy gains 1000 power (6000 now).", "Kid loses 2000 power (3000 now)."])
        self.assertEqual(read(gift, now(194, 6000)), ["You give 1 DON!! to Luffy."], "a DON!! has its own line")
        self.assertEqual(read(gift, now(194, 7000))[1], "Luffy gains 1000 power (7000 now).", "what the DON!! did not give")
        counter = {"kind": "counter_used", "seat": 2, "card": {"id": 3, "number": "K"}, "target": 175, "power": 2000}
        over = {"kind": "battle_ended", "attacker": 194, "target": 175}
        turn = {"kind": "turn_started", "turn": 2, "seat": 2}
        self.assertEqual(len(read(counter, now(175, 7000), over, now(175, 5000))), 1, "a Counter comes and goes with its battle")
        self.assertEqual(read(now(194, 8000), over, now(194, 5000)), ["Luffy gains 3000 power (8000 now)."], "it runs out unsaid")
        self.assertEqual(read(gift, now(194, 6000), turn, now(194, 5000))[1:], ["Turn 2 · AI's turn"])

    def test_cards_out_of_sight_and_quiet_moves(self):
        self.assertEqual(said("attack_declared", attacker=88, target=3), 'A Character attacks Eustass"Captain"Kid.')
        self.assertEqual(said("cards_revealed", cards=[HIDDEN]), "You reveal a card.")
        self.assertEqual(said("cards_looked_at", owner=1, count=2, cards=[NAMI, KOBY]), "You look at 2 cards: Nami, Koby.")
        self.assertEqual(said("card_moved", **{"from": "deck", "to": "hand", "reason": "draw", "card": None}),
                         "You draw a card.")
        self.assertIsNone(said("card_moved", **{"from": "character_area", "to": "trash", "reason": "ko", "card": NAMI}))
        self.assertIsNone(said("counter_used", card=KOBY, target=1, power=0), "its Event line already said it")
        self.assertEqual(said("counter_used", card=KOBY, target=88, power=1000), "You counter with Koby (+1000) on a Character.")

    def test_a_counter_names_the_copy_it_helps(self):
        cards = {"L": {"name": "Kid", "power": 5000}, "J": {"name": "Jinbe", "power": 5000}, "K": {"name": "Karoo"}}
        copy = lambda i: {"id": i, "number": "J", "power": 5000, "don": []}
        side = lambda seat, i, *more: {"seat": seat, "leader": {"id": i, "number": "L", "power": 5000, "don": []},
                                       "character_area": list(more), "stage_area": []}
        board = play.board_of({"active_seat": 2, "you": side(1, 113, copy(524), copy(773)), "opponent": side(2, 907)})
        names = {113: "Kid #113", 907: "Kid #907", 524: "Jinbe #524", 773: "Jinbe #773"}
        used = {"kind": "counter_used", "seat": 1, "card": {"id": 760, "number": "K"}, "target": 524, "power": 1000}
        read = lambda seats: play.log_text([used], names, cards, seats, board)[0]
        self.assertEqual(read({1: "You", 2: "Rin"}), ["You counter with Karoo (+1000) on Jinbe #524."])
        self.assertEqual(read({1: "Rin", 2: "You"}), ["Rin counters with Karoo (+1000) on Jinbe #524."])

    def test_a_turn_is_untouched_until_something_happens_in_its_main_phase(self):
        end, gift = {"do": "end_turn"}, {"do": "give_don", "card": 1}
        ask = {"kind": "main", "choices": [gift, end]}
        phase = lambda name: {"kind": "phase_started", "phase": name, "seat": 1}
        begun = [{"kind": "don_given", "seat": 1}, phase("end"), phase("draw"), {"kind": "card_moved"}, phase("main")]
        self.assertTrue(play.untouched(ask, begun))
        self.assertTrue(play.untouched(ask, [*begun, {"kind": "power_changed", "card": 1, "power": 6000}]))
        self.assertFalse(play.untouched(ask, [*begun, {"kind": "don_given", "seat": 1}]))
        self.assertFalse(play.untouched({**ask, "choices": [end]}, begun), "there is nothing else to do")
        self.assertFalse(play.untouched({"kind": "waiting"}, begun))
        self.assertFalse(play.untouched(ask, []))

    def test_a_card_seen_on_its_way_to_the_other_hand_stays_known_only_while_certain(self):
        move = lambda number, start, end, seat=2: {"kind": "card_moved", "seat": seat, "from": start, "to": end,
                                                   "card": number and {"id": 1, "number": number}}
        found = [move(None, "deck", "hand"), move("A", "deck", "hand"), move("B", "character_area", "hand")]
        self.assertEqual(play.seen_hand(found, 1), ["A", "B"])
        self.assertEqual(play.seen_hand([*found, move("A", "hand", "resolving")], 1), ["B"])
        self.assertEqual(play.seen_hand([*found, move("C", "hand", "trash")], 1), ["A", "B"])
        self.assertEqual(play.seen_hand([*found, move(None, "hand", "deck")], 1), [], "it may be either of them")
        self.assertEqual(play.seen_hand([move("A", "deck", "hand", 1)], 1), [], "your own hand is not news")
        self.assertEqual(play.seen_hand(found, 2), [], "its owner is told nothing")

    def test_the_cards_said_to_be_in_the_other_hand_are_there(self):
        """Whole sealed games between tournament decks: after every action, both seats' lists against the real hands."""
        events = json.loads((ROOT / "browser" / "web" / "tournaments.json").read_text(encoding="utf-8"))
        found = [spec for spec in lists_in(events) if all(n in serve.core.CARDS for n in [spec["leader"], *dict(spec["cards"])])]
        self.assertGreater(len(found), 5)
        server, named, dropped = serve.new_server(), 0, 0
        for seed in range(6):
            chance = random.Random(seed)
            game = serve.dispatch(server, {"op": "start", "seats": ["human", "human"], "seed": seed,
                                           "decks": [found[seed % len(found)], found[(seed + 5) % len(found)]]})["game"]
            before = {1: 0, 2: 0}
            for _ in range(260):
                asks = {seat: serve.dispatch(server, {"op": "decision", "game": game, "seat": seat}) for seat in (1, 2)}
                for seat in (1, 2):
                    seen = play.seen_hand(serve.events_since(server["games"][game], seat, 0), seat)
                    hand = [c["num"] for c in serve.core.player(server["games"][game]["state"], 3 - seat)["hand"]]
                    self.assertFalse([n for n in set(seen) if seen.count(n) > hand.count(n)], (seed, seat, seen, hand))
                    named, dropped = named + len(seen), dropped + (len(seen) < before[seat])
                    before[seat] = len(seen)
                seat = next((s for s in (1, 2) if asks[s].get("yours") and asks[s].get("choices")), None)
                if seat is None:
                    break
                moves = [c for c in asks[seat]["choices"] if c["do"] != "end_turn"] or asks[seat]["choices"]
                serve.dispatch(server, {"op": "act", "game": game, "seat": seat, "decision": asks[seat]["decision"],
                                        "choice": chance.choice(moves)["n"]})
        self.assertGreater(named, 100, "cards were seen on their way to a hand")
        self.assertGreater(dropped, 5, "and were taken off again")

    def test_a_card_without_a_move_says_why_only_when_that_is_certain(self):
        cards = {"L": {}, "C": {"effect": "[Blocker]"}, "M": {"effect": "[Main] Draw 1 card."}, "N": {"effect": "[Counter] +1000."},
                 "R": {"effect": "[Rush: Character] (This card can attack Characters on the turn in which it is played.)"},
                 "E": {"effect": "This Character can attack Characters on the turn in which it is played."}}
        fighter = lambda i, played, rested=False, words=(), number="C": {
            "id": i, "number": number, "rested": rested, "played_turn": played, "keywords": list(words)}
        held = lambda i, category, cost, number="C": {"id": i, "number": number, "category": category, "cost": cost}
        view = lambda *area, hand=(), trash=(): {"turn": 5, "you": {
            "leader": {"id": 1, "number": "L", "rested": True, "keywords": []}, "character_area": list(area), "stage_area": [],
            "hand": list(hand), "trash": list(trash), "don_active": 3}}
        ask = lambda *choices: {"kind": "main", "choices": [*choices, {"do": "end_turn"}]}
        rested, fresh = "Rested, so it cannot attack.", "Played this turn, so it cannot attack yet."
        table = view(fighter(2, 5), fighter(3, 3), fighter(4, 5, True), fighter(5, 5, False, ["Rush"]))
        self.assertEqual(play.unable(table, ask(), cards), {"1": rested, "2": fresh, "4": rested}, "3 and 5: the reason is not known")
        self.assertEqual(play.unable(table, ask({"do": "give_don", "card": 2}, {"do": "activate_effect", "card": 1}), cards),
                         {"2": fresh, "4": rested}, "a DON!! is no move of the card's own, an ability is")
        hand = [held(11, "character", 5), held(12, "character", 3), held(13, "event", 4, "M"), held(14, "event", 4, "N")]
        self.assertEqual(play.unable(view(hand=hand), ask(), cards),
                         {"1": rested, "11": "Costs 5 DON!!. You have 3 active.", "13": "Costs 4 DON!!. You have 3 active."})
        self.assertEqual(play.unable(view(fighter(2, 5), trash=[{"id": 9, "number": "E"}]), ask(), cards), {"1": rested})
        rush = [held(15, "character", 3, "R")]
        self.assertEqual(play.unable(view(fighter(2, 5), hand=rush), ask(), cards), {"1": rested, "2": fresh}, "its own keyword only")
        self.assertEqual(play.unable(table, {"kind": "counter", "choices": []}, cards), {})
        self.assertEqual(play.unable(table, {"kind": "waiting"}, cards), {})

    def test_a_whole_battle_reads_right_from_both_sides(self):
        battle = [("attack_declared", 1, {"attacker": 1, "target": 3}), ("block_declared", 2, {"blocker": 2, "attacker": 1}),
                  ("counter_used", 2, {"card": KOBY, "target": 2, "power": 2000}),
                  ("battle_result", None, {"attacker_power": 5000, "target_power": 5000, "attacker_won": True}),
                  ("knocked_out", 2, {"card": KOBY}), ("life_lost", 2, {"life_count": 0, "to": "hand"}),
                  ("trigger_activated", 2, {"card": NAMI})]
        read = lambda seats: [play.event_text({"kind": k, **({"seat": s} if s else {}), **f}, NAMES, CARDS, seats)
                              for k, s, f in battle]
        shared = ['Nami attacks Eustass"Captain"Kid.', "5000 against 5000: the attack lands.", "Koby is K.O.'d."]
        self.assertEqual(read(ROOM), [shared[0], "You block with Koby.", "You counter with Koby (+2000) on Koby.", *shared[1:],
                                      "You lose a Life card. 0 left.", "You use the Trigger on Nami."])
        self.assertEqual(read(play.SEATS), [shared[0], "AI blocks with Koby.", "AI counters with Koby (+2000) on Koby.",
                                            *shared[1:], "AI loses a Life card. 0 left.", "AI uses the Trigger on Nami."])

    def test_a_log_keeps_names_and_leaves_out_routine_moves(self):
        attack = {"kind": "attack_declared", "seat": 1, "attacker": 9, "target": 3}
        moves = [("deck", "hand", "draw", NAMI), ("deck", "deck", "deck_bottom", NAMI), ("deck", "hand", "draw_effect", None),
                 ("hand", "trash", "discard", KOBY), ("character_area", "hand", "bounce", {"id": 9, "number": "B"})]
        events = [attack, {"kind": "card_played", "seat": 1, "card": {"id": 9, "number": "B"}}, attack,
                  *[{"kind": "card_moved", "seat": 1, "from": a, "to": b, "reason": r, "card": c} for a, b, r, c in moves], attack]
        lines, known = play.log_text(events, NAMES, CARDS)
        kid = 'attacks Eustass"Captain"Kid.'
        self.assertEqual(lines, [f"A Character {kid}", "You play Koby.", f"Koby {kid}", "You draw a card.",
                                 "Koby goes to your Trash.", "Koby goes to your hand.", f"Koby {kid}"])
        self.assertEqual(known, {**NAMES, 9: "Koby #9"})
        self.assertNotIn(9, NAMES)

    def table(self) -> Any:
        """A table with a rules process of its own."""
        return gui.Table(self.enterContext(play.open_server(self.enterContext(tempfile.TemporaryFile()))))

    def test_a_solo_log_is_sentences_with_looks_and_moves(self):
        table = self.table()
        state = table.update({"op": "state"})
        send = lambda op, **args: table.update(dict(op=op, token=state["token"], decision=state["ask"]["decision"], **args))
        state = send("new", deck=deck("ST-17"), opponent=deck("ST-03"), first="you", level="rookie", seed=1)
        for _ in range(120):
            if state["view"]["result"] or len(state["history"]) > 90:
                break
            state = send("advance") if state["ask"]["kind"] == "waiting" else send("move", choice=busy(state["ask"]))
        lines = state["history"]
        self.assertGreater(len(lines), 60)
        self.assertEqual([line for line in lines if not line.endswith(".") and not re.match(r"Turn \d+ · ", line)], [])
        for wanted in (r"^You look at 2 cards: .+\.$", r"^You reveal .+\.$", r" goes to (your|Computer's) (hand|Trash)\.$"):
            self.assertTrue([line for line in lines if re.search(wanted, line)], wanted)
        self.assertEqual([line for line in lines if re.search(r"A Character|^You draw|\bseat\b", line)], [])

    def test_a_solo_log_names_the_opponent_as_the_board_does(self):
        script = (ROOT / "browser" / "web" / "play.js").read_text(encoding="utf-8")
        # Only the rivals' own table: the events further down are written the same way.
        profiles = script.split("const profiles={", 1)[1].split("\n  };", 1)[0]
        shown = dict(re.findall(r"^    (\w+):\{name:'(\w+)'", profiles, re.MULTILINE))
        self.assertEqual(gui.RIVALS, shown, "the names of the rivals in web/play.js")
        table = self.table()
        state = table.update({"op": "state"})
        send = lambda op, **args: table.update(dict(op=op, token=state["token"], decision=state["ask"]["decision"], **args))
        for style, name in [*gui.RIVALS.items(), (None, "Computer")]:
            state = send("new", first="ai", level="fast", seed=21, **({"style": style} if style else {}))
            while state["view"]["turn"] < 4:
                last = state["ask"].get("choices", [{}])[-1]
                state = send("advance") if state["ask"]["kind"] == "waiting" else send("move", choice=last["n"])
            with self.subTest(name):
                self.assertIn(f"Turn 1 · {name}’s turn", state["history"])
                self.assertTrue([line for line in state["history"] if line.startswith(f"{name} plays ")], state["history"])
                self.assertEqual([line for line in state["history"] if re.search(r"\bAI\b|\bOpponent\b", line)], [])

    def test_a_room_log_names_each_captain(self):
        table = self.table()
        for guest, host, seen_by_host, seen_by_guest in (("driftwood", "Reef", "driftwood", "Reef"), ("Reef", "Reef", "Opponent", "Opponent"),
                                                         ("You", "Reef", "Opponent", "Reef")):
            with self.subTest(guest):
                logs = self.opening_logs(table, host, guest)
                self.assertEqual(logs[0], ["You keep the opening hand.", f"{seen_by_host} keeps the opening hand.", "Turn 1 · Your turn"])
                self.assertEqual(logs[1], [f"{seen_by_guest} keeps the opening hand.", "You keep the opening hand.",
                                           f"Turn 1 · {seen_by_guest}'s turn"])

    def opening_logs(self, table: Any, host: str, guest: str) -> list[list[str]]:
        """The first three lines each seat reads once both captains kept their hands."""
        room = table.rooms.update
        made = room(dict(op="create", first="host", deck=deck("ST-03"), name=host))
        keys = [made["key"], room(dict(op="join", code=made["code"], deck=deck("ST-03"), name=guest))["key"]]
        ask = lambda i, op, **args: room(dict(op=op, code=made["code"], key=keys[i], **args)).get("state")
        ask(0, "start")
        for i in (0, 1):
            state = ask(i, "poll")
            ask(i, "move", token=state["token"], decision=state["ask"]["decision"], choice=0)
        return [ask(i, "poll")["history"][:3] for i in (0, 1)]

    def test_a_room_keeps_the_name_of_an_attacker_that_left(self):
        table = self.table()
        call, room = table.call, table.rooms.update
        table.call = lambda op, **args: call(op, **({"seed": 1, **args} if op == "start" else args))
        host = room(dict(op="create", first="host", deck=deck("ST-03")))
        keys = [host["key"], room(dict(op="join", code=host["code"], deck=deck("ST-03")))["key"]]
        ask = lambda i, op, **args: room(dict(op=op, code=host["code"], key=keys[i], **args)).get("state")
        ask(0, "start")
        game = table.rooms.rooms[host["code"]]["game"]
        gone, seat, state = set(), 1, {}
        for _ in range(60):
            for seat in (1, 2):
                state = ask(seat - 1, "poll", since=0)
                events = call("events", game=game, seat=seat, since=0)["events"]
                named = {c["number"] for e in events for c in [e.get("card"), *(e.get("cards") or [])] if isinstance(c, dict)}
                self.assertLessEqual(named & set(table.library), set(state["cards"]), "every face a cue names is sent")
                gone = {e["attacker"] for e in events if e["kind"] == "attack_declared"} - set(
                    play.visible_numbers(state["view"], state["ask"]))
                if gone:
                    break
            if gone:
                break
            mover = next(i for i in (0, 1) if ask(i, "poll")["ask"].get("choices"))
            state = ask(mover, "poll")
            ask(mover, "move", token=state["token"], decision=state["ask"]["decision"], choice=busy(state["ask"]))
        self.assertTrue(gone, "an attacker went back to a hand this seat cannot see")
        self.assertEqual([line for line in state["history"] if "A Character" in line], [])
        returned = next(line for line in state["history"] if line.endswith(" goes to Opponent's hand."))
        self.assertTrue([line for line in state["history"] if line.startswith(returned.split(" goes to")[0] + " attacks ")])

    def test_a_step_without_a_target_has_no_words(self):
        give = {"op": "don_give", "n": 1, "to": {"cat": ["leader", "character"], "n": 1, "side": "opponent"}}
        self.assertEqual(serve.step_words(give),
                         "Give 1 of your DON!! cards to your opponent's Leader or 1 of their Characters.")
        self.assertIsNone(serve.step_words({"op": "don_give", "n": 1}))
        self.assertIsNone(serve.step_words({**give, "to": {"cat": ["leader", "character"], "n": 1}}))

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
