"""Grandline rules engine as a process: JSON lines in on stdin, JSON lines out on stdout, one reply per request carrying
the request's id. Speaks One Piece Card Game terms only and never sends a card a seat may not see; PROTOCOL.md is the
contract a client codes against. Runs engine2 from this directory on the standard library; engine2's import-time
self-checks and any engine print go to stderr, so stdout holds replies and nothing else.
"""

###############
# Imports and constants
###############

import contextlib
import io
import json
import os
import random
import re
import sys
import tempfile
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NoReturn, TextIO

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))
REPLY_OUT = sys.stdout                        # protocol replies only
with contextlib.redirect_stdout(sys.stderr):  # engine2 prints its self-checks on import
    from engine2 import ai, core, game

PROTOCOL_VERSION = 1
SEAT_KINDS = ("human", "ai")
AI_LEVELS = {"deckhand": ai.DECKHAND, "sailor": ai.SAILOR, "mate": ai.MATE, "rookie": ai.ROOKIE, "full": ai.LIMITS, "fast": {**ai.FAST, **ai.NO_RUSH},   # fast: bounded by counts only, so repeatable
             "lesson": {**ai.FAST, **ai.NO_RUSH, "macros": 0}}       # the opponent the Guided First Game was recorded against
AI_LEVELS.update({f"{level}:{style}": {**(ai.VETERAN if level == "fast" else AI_LEVELS[level]), "style": style}
                  for level in ("deckhand", "sailor", "mate", "rookie", "fast", "full") for style in ai.STYLES})
AI_LEVELS["deckhand:guard"]["blocks"] = 1                           # the rival whose whole manner is blocking
ADMIRAL = "admiral"                                                 # the learned player: only the Rust server has it (engine-rs)
ID_BASE = 101                                                       # the first public card id
ID_POOL = 899                                                       # sealed games: the ids one seat's cards draw from (three digits:
                                                                    # the table prints an id beside a card's name; a seat uses under 100)
SECRET_SEED_BITS = 128                                              # a seed drawn here: the card ids cannot betray it
ZONE_OUT = {"deck": "deck", "hand": "hand", "trash": "trash", "leader": "leader_area",
            "characters": "character_area", "stage": "stage_area", "don_deck": "don_deck", "cost_area": "cost_area",
            "life": "life", "resolving": "resolving", "attached": "given_don"}
PUBLIC_ZONES = ("trash", "leader", "characters", "stage", "cost_area", "don_deck", "resolving", "attached")
PHASE_OUT = {"setup": "setup", "first_player": "setup", "start_game": "setup", "deal": "setup",
             "mulligan": "mulligan", "refresh": "refresh", "refresh_b": "refresh", "draw": "draw", "don": "don",
             "main_start": "main", "main": "main", "end": "end", "end_b": "end", "end_c": "end", "end_d": "end",
             "game_over": "game_over"}
STEP_OUT = {"counter_done": "counter"}
DECISION_OUT = {"first_player": "first_player", "mulligan": "mulligan", "main": "main", "block": "block",
                "counter": "counter", "choose": "pick_cards", "order": "order", "top_bottom": "top_or_bottom",
                "number": "pick_number", "mode": "pick_modes", "yes_no": "yes_no", "trigger": "trigger"}
OPEN_KINDS = ("first_player", "mulligan", "main", "block", "counter")        # a waiting seat may know these
SKIPPED_EVENTS = ("start_of_turn", "start_of_main", "end_phase", "battles")  # timing windows, no change of state
CARD_FIELDS = ("name", "category", "colors", "cost", "power", "counter", "life", "attributes", "types", "effect",
               "trigger", "keywords", "rarity", "set")
ERROR_CODES = ("bad_json", "bad_request", "unknown_op", "no_game", "game_over", "not_your_decision",
               "stale_decision", "bad_choice", "illegal_choice", "illegal_deck", "not_ai_seat", "truth_not_allowed",
               "rust_server_only", "internal")
DECK_SIZE = 50                                                                # CR 5-1-2
COPY_LIMIT = 4                                                                # CR 5-1-2-3
DECK_CATEGORIES = ("character", "event", "stage")                             # CR 5-1-2-1
ANY_NUMBER = "you may have any number of this card in your deck"              # a card's own deck rule (CR 5-1-2-4)
COST_RULE = re.compile(r"you cannot include (cards|Events) with a cost of (\d+) or more in your deck")
TYPE_RULE = re.compile(r"you can only include \{([^}]+)\} type cards in your deck")
DECK_RULE = re.compile(r"you (?:cannot|can only) include [^.\n]*? in your deck")  # any Leader deck rule, read or not
BANNED = frozenset(c["number"] for c in json.loads(core.CARD_FILE.read_text(encoding="utf-8"))
                   if c.get("banned_note"))                                   # the official banned list (card data)
BULLETS = ("\u2022", "- ")                                                    # how a card lists a choice's options


###############
# Public ids and what a seat may see
###############


def fail(code: str, message: str) -> NoReturn:
    """Raise a protocol error (ValueError with a code from ERROR_CODES and a message)."""
    raise ValueError(code, message)


def public_ids(seed: int, count: int) -> dict[int, int]:
    """Engine instance id -> public id: a seeded shuffle, so an id says nothing about deck-list order."""
    ids = list(range(ID_BASE, ID_BASE + count))
    random.Random(f"{seed}:public-ids").shuffle(ids)
    return {iid: ids[iid - 1] for iid in range(1, count + 1)}


def seat_ids(seed: int, seat: int) -> list[int]:
    """The secret order in which one seat of a sealed game is handed its card ids."""
    ids = list(range(ID_BASE, ID_BASE + ID_POOL))
    random.Random(f"{seed}:seat-ids:{seat}").shuffle(ids)
    return ids


def pid(g: dict, viewer: int, iid: int) -> int:
    """The id viewer knows a card by. Every seat shares one id per card for the whole game, except in a sealed game:
    there each seat has its own ids, a card gets one when the seat first sees it, and loses it when it goes out of that
    seat's sight (forget_id), so a card that comes back cannot be told from another copy of it."""
    ids = g["ids"][viewer]
    if iid not in ids:
        pool, n = g["id_pool"].get(viewer, []), len(g["iids"][viewer]) + g["dropped"][viewer]
        ids[iid] = pool[n] if n < len(pool) else ID_BASE + max(n, len(ids)) + len(pool)
        g["iids"][viewer][ids[iid]] = iid
    return ids[iid]


def forget_id(g: dict, viewer: int, iid: int) -> None:
    """Sealed games: a card out of viewer's sight has no id for it any more; it returns under a new one."""
    if g["state"].get("sealed") and iid in g["ids"][viewer]:
        del g["iids"][viewer][g["ids"][viewer].pop(iid)]
        g["dropped"][viewer] += 1


def settle_ids(g: dict) -> None:
    """Sealed games: every card a seat can see, and every card its open decision lists, has its id before anyone asks, so
    ids never depend on who asked first or on whether anyone did: a replay and a second engine ask nothing."""
    if not g["state"].get("sealed"):
        return
    for viewer in (1, 2):
        for p in g["state"]["players"]:
            for zone in core.ZONES:
                for obj in p[zone]:
                    if visible(g, viewer, p["seat"], zone, obj):
                        pid(g, viewer, obj["iid"])
                    for don in obj.get("attached_don", []):
                        pid(g, viewer, don["iid"])
    if g["state"]["choice"]:  # a search lists cards of the seat's own deck, which it sees nowhere else
        decision(g, g["state"]["choice"]["seat"])


def visible(g: dict, viewer: int, seat: int, zone: str, obj: dict) -> bool:
    """True when viewer may know which card obj is: public areas, its own hand, face-up Life, a card it looked at."""
    return (zone in PUBLIC_ZONES or (zone == "hand" and seat == viewer) or (zone == "life" and obj.get("face_up"))
            or obj["iid"] in g["known"][viewer])


def blind_handles(g: dict) -> dict[int, int]:
    """One-time ids (1, 2, ... in listed order) for the cards of the open decision that its seat may not see. A card's
    own id would let the seat follow that card: know later that a card it sees was in the other hand all along."""
    c = g["state"]["choice"]
    if not c or not g["state"].get("sealed"):
        return {}
    queued = [e["src"][0] for s in ("1", "2") for e in g["state"]["queue"][s]] if c.get("purpose") == "effects" else []
    listed = [*c.get("options", []), *([] if c.get("purpose") == "effects" else c.get("ids", [])), c.get("target"),
              c.get("source"), *queued]
    searching = c["kind"] == "choose" and not c.get("hidden")   # searched_card: its own deck is looked at
    blind = []
    for iid in listed:
        hit = core.locate(g["state"], iid) if isinstance(iid, int) and not isinstance(iid, bool) else None
        if hit and iid not in blind and not visible(g, c["seat"], *hit) and not (searching and hit[:2] == (c["seat"], "deck")):
            blind.append(iid)
    return {iid: n for n, iid in enumerate(blind, 1)}


def asked_id(g: dict, viewer: int, iid: int) -> int:
    """The id a decision lists a card under: its own, or its one-time id when the deciding seat may not see it."""
    return blind_handles(g).get(iid) or pid(g, viewer, iid)


def option_card(g: dict, viewer: int, iid: int) -> dict:
    """A card a decision names: id, where it is, and its number only when viewer may see it (else a one-time id)."""
    hit = core.locate(g["state"], iid)
    if hit is None:
        return {"id": pid(g, viewer, iid), "number": None, "seat": None, "zone": None}
    seat, zone, obj = hit
    return {"id": asked_id(g, viewer, iid), "number": obj["num"] if visible(g, viewer, seat, zone, obj) else None, "seat": seat,
            "zone": ZONE_OUT.get(zone, zone)}


def searched_card(g: dict, viewer: int, iid: int) -> dict:
    """option_card of a pick: a player who searches their own deck looks at it, so they see the faces they may take."""
    out, hit = option_card(g, viewer, iid), core.locate(g["state"], iid)
    if hit is None or out["number"] is not None or hit[:2] != (viewer, "deck"):
        return out
    return {**out, "id": pid(g, viewer, iid), "number": hit[2]["num"], "searched": True}


def printed_text(ab_id: str, ab: dict) -> str:
    """The card text an ability is printed in: its card's [Trigger] or its effect."""
    return core.CARDS.get(ab_id.split("#")[0], {}).get("trigger" if ab.get("source") == "trigger" else "effect") or ""


def ability_text(ab_id: str | None) -> str:
    """The printed line an ability comes from ('' when the engine has no such ability)."""
    ab = core.ABILITY.get(ab_id) if ab_id else None
    if not ab_id or ab is None:
        return ""
    text = printed_text(ab_id, ab)
    lines = text.split("\n")
    line = ab.get("line")
    return lines[line] if isinstance(line, int) and 0 <= line < len(lines) else text


def mode_steps(node: object) -> list[dict]:
    """Every 'choose one' step an ability record holds, nested ones included."""
    if isinstance(node, dict):
        return ([node] if node.get("op") == "mode" else []) + [m for v in node.values() for m in mode_steps(v)]
    return [m for v in node for m in mode_steps(v)] if isinstance(node, list) else []


def option_steps(option: list[dict]) -> list[dict]:
    """The steps of one option; an option that only tests whether its price can be paid stands for what it does."""
    return option[0]["then"] if len(option) == 1 and option[0]["op"] == "if" else option


def step_words(step: dict) -> str | None:
    """One effect step as a sentence, for the steps cards offer inline; 'it' is the card already chosen."""
    op, to, n = step["op"], step.get("target") or {}, step.get("n")
    if "ref" in to or "in" in to:
        spot = step.get("pos")
        face = " face-up" if step.get("face_up") else ""
        return {"ko": "K.O. it.", "rest": "Rest it.", "bounce": "Return it to the owner's hand.", "play": "Play it.",
                "to_deck": f"Place it at the {spot} of the owner's deck." if spot else None,
                "to_life": f"Add it to the {spot} of your Life cards{face}."
                if spot and step.get("side", "you") == "you" else None}.get(op)
    if op == "discard" and step.get("side") == "you":
        return f"Trash {n} card{'' if n == 1 else 's'} from your hand."
    if op == "rest" and to.get("side") == "you" and to.get("cat") == ["don"] and to.get("n"):
        return f"Rest {to['n']} of your DON!! cards."
    give = step.get("to") or {}
    side = {"you": "your", "opponent": "your opponent's"}.get(give.get("side") or "")
    if op == "don_give" and side and give.get("cat") == ["leader", "character"] and give.get("n") == 1:
        source = "your opponent's" if step.get("source_side") == "opponent" else "your"
        return (f"Give {'up to ' if step.get('up_to') else ''}{n} of {source} DON!! cards to {side} Leader "
                f"or 1 of {'their' if side != 'your' else side} Characters.")
    return None


def inline_words(text: str, options: list[list[dict]]) -> list[str] | None:
    """Options a card prints inside one sentence ("K.O. or rest up to 1 ...", "gains [A] or [B] ..."), in option order."""
    if any(len(option) != 1 for option in options):
        return None
    verbs = [{"ko": "K.O.", "rest": "Rest"}.get(option[0]["op"], "") for option in options]
    hit = re.search(rf"{' or '.join(map(re.escape, verbs))} (.+)$", text, re.IGNORECASE) if all(verbs) else None
    if hit:
        return [f"{verb} {hit.group(1)}" for verb in verbs]
    gains = [f"[{option[0].get('keyword')}]" for option in options]
    hit = re.search(r"([^:,.]+ gains) ((?:\[[^\]]+\](?:, | or )?)+)( [^.]+\.|\.)", text)
    if hit and re.findall(r"\[[^\]]+\]", hit.group(2)) == gains:
        who = hit.group(1).strip()
        return [f"{who[0].upper()}{who[1:]} {gain}{hit.group(3)}" for gain in gains]
    return None


def mode_texts(ab_id: str | None, count: int) -> list[str]:
    """Words for each option of a 'choose one': the card's bullets, else its sentence, else what the option does, else
    'Option 1', 'Option 2' (also when a second or nested choice could not be told from the first)."""
    numbered = [f"Option {i + 1}" for i in range(count)]
    ab = core.ABILITY.get(ab_id) if ab_id else None
    modes = mode_steps(ab)
    if not ab_id or ab is None or len(modes) != 1 or len(modes[0]["options"]) != count:
        return numbered
    line = ab.get("line")
    if isinstance(line, int):
        rest = printed_text(ab_id, ab).split("\n")[line + 1:]
        end = next((i for i, row in enumerate(rest) if not row.startswith(BULLETS)), len(rest))
        if end == count:
            return [row.lstrip("\u2022- ").strip() for row in rest[:end]]
    options = [option_steps(option) for option in modes[0]["options"]]
    inline = inline_words(ability_text(ab_id), options)
    if inline:
        return inline
    # a step every option shares does not tell them apart: only the rest is worded
    words = [[step_words(s) for s in option if not all(s in other for other in options)] for option in options]
    told = [" ".join(w for w in row if w) for row in words]
    return told if all(row and None not in row for row in words) and len(set(told)) == count else numbered


def card_info(num: str) -> dict:
    """A card's printed record and its abilities (id, kind, text) for a client to draw and explain."""
    rec = core.CARDS[num]
    abilities = [{"id": a["id"], "kind": a["kind"], "text": ability_text(a["id"])}
                 for a in (core.SPECS.get(num) or {"abilities": []})["abilities"]]
    return {"number": num, **{k: rec.get(k) for k in CARD_FIELDS}, "abilities": abilities}


###############
# The view of the game for one seat
###############


def field_card(g: dict, viewer: int, seat: int, zone: str, obj: dict) -> dict:
    """A Leader, Character or Stage as it stands now: rested, current power and cost, given DON!!, keywords."""
    state = g["state"]
    out = {"id": pid(g, viewer, obj["iid"]), "number": obj["num"], "rested": obj["rested"]}
    if zone in ("leader", "characters"):
        out.update(power=core.power_at(state, seat, zone, obj), don=[pid(g, viewer, d["iid"]) for d in obj["attached_don"]],
                   keywords=sorted(core.keywords_at(state, seat, zone, obj)))
    if zone in ("characters", "stage"):
        out.update(cost=core.cost_at(state, seat, zone, obj), played_turn=obj["played"])
    return out


def hand_card(g: dict, seat: int, obj: dict) -> dict:
    """A card in its owner's own hand: what it costs to play now and its Counter."""
    state = g["state"]
    return {"id": pid(g, seat, obj["iid"]), "number": obj["num"], "category": core.category(obj),
            "cost": core.play_cost(state, seat, "hand", obj), "counter": core.counter_at(state, seat, obj)}


def seat_view(g: dict, viewer: int, seat: int) -> dict:
    """One seat's areas as viewer may see them: the other hand, every deck and face-down Life as counts only."""
    p = core.player(g["state"], seat)
    life = [{"face_up": True, "id": pid(g, viewer, c["iid"]), "number": c["num"]} if c.get("face_up") else {"face_up": False}
            for c in p["life"]]
    return {"seat": seat, "leader": field_card(g, viewer, seat, "leader", p["leader"][0]),
            "character_area": [field_card(g, viewer, seat, "characters", c) for c in p["characters"]],
            "stage_area": [field_card(g, viewer, seat, "stage", c) for c in p["stage"]],
            "cost_area": [{"id": pid(g, viewer, d["iid"]), "rested": d["rested"]} for d in p["cost_area"]],
            "don_active": sum(not d["rested"] for d in p["cost_area"]),
            "don_rested": sum(d["rested"] for d in p["cost_area"]), "don_deck_count": len(p["don_deck"]),
            "hand": [hand_card(g, seat, c) for c in p["hand"]] if seat == viewer else None,
            "hand_count": len(p["hand"]), "deck_count": len(p["deck"]), "life": life, "life_count": len(p["life"]),
            "trash": [{"id": pid(g, viewer, c["iid"]), "number": c["num"]} for c in p["trash"]],
            "resolving": [{"id": pid(g, viewer, c["iid"]), "number": c["num"]} for c in p["resolving"]]}


def view(g: dict, viewer: int) -> dict:
    """The whole table for one seat."""
    state, battle = g["state"], g["state"]["battle"]
    over = state["phase"] == "game_over"
    return {"game": g["id"], "seat": viewer, "seq": g["seq"], "decision": g["step"], "turn": state["turn"],
            "active_seat": state["active"], "first_seat": state["first"],
            "phase": PHASE_OUT.get(state["phase"], state["phase"]),
            "battle": battle and {"attacker": table_id(g, viewer, battle["attacker"]),
                                  "target": table_id(g, viewer, battle["target"]),
                                  "step": STEP_OUT.get(battle["step"], battle["step"])},
            "result": {"winner": state["winner"], "draw": state["draw"], "reason": state["reason"]} if over else None,
            "you": seat_view(g, viewer, viewer), "opponent": seat_view(g, viewer, core.other(viewer))}


###############
# Decisions: engine actions in protocol terms and back
###############


def choice_out(g: dict, seat: int, act: dict) -> dict:
    """One engine action as a protocol choice."""
    state, kind = g["state"], act["kind"]
    card = core.find(state, act["iid"])[2] if "iid" in act else None
    if kind in ("go_first", "keep", "mulligan", "end_turn", "no_block", "no_counter"):
        return {"do": {"go_first": "go_first" if act.get("first") else "go_second", "keep": "keep_hand",
                       "mulligan": "redraw_hand", "end_turn": "end_turn", "no_block": "no_block",
                       "no_counter": "no_counter"}[kind]}
    if kind == "play":
        assert card is not None
        return {"do": "play_card", "card": pid(g, seat, card["iid"]), "number": card["num"],
                "category": core.category(card), "cost": core.play_cost(state, seat, "hand", card)}
    if kind == "give_don":
        return {"do": "give_don", "card": pid(g, seat, act["target"])}
    if kind == "activate":
        assert card is not None
        return {"do": "activate_effect", "card": pid(g, seat, card["iid"]), "number": card["num"], "effect": act["effect"],
                "text": ability_text(act["effect"])}
    if kind == "attack":
        return {"do": "attack", "card": pid(g, seat, act["iid"]), "target": pid(g, seat, act["target"])}
    if kind == "block":
        return {"do": "block", "card": pid(g, seat, act["iid"])}
    if kind == "counter":
        assert card is not None
        out = {"do": "counter", "card": pid(g, seat, card["iid"]), "number": card["num"], "category": core.category(card),
               "counter": core.counter_at(state, seat, card)}
        return {**out, "target": pid(g, seat, act["target"])} if "target" in act else out
    if kind == "choose":
        return {"do": "pick_cards", "cards": [asked_id(g, seat, i) for i in act["targets"]]}
    if kind == "order":
        effects = (state["choice"] or {}).get("purpose") == "effects"
        return {"do": "order", "order": act["ids"] if effects else [asked_id(g, seat, i) for i in act["ids"]]}
    if kind == "top_bottom":
        return {"do": "top_or_bottom", "top": [asked_id(g, seat, i) for i in act["top"]],
                "bottom": [asked_id(g, seat, i) for i in act["bottom"]]}
    if kind == "number":
        return {"do": "pick_number", "value": act["value"]}
    if kind == "mode":
        return {"do": "pick_modes", "modes": act["picks"]}
    if kind == "answer":
        return {"do": "yes" if act["yes"] else "no"}
    return {"do": "use_trigger" if act["use"] else "skip_trigger"}


def ids_in(g: dict, seat: int, ids: object) -> list[int | None]:
    """Ids of a decision's cards back to engine instance ids, one-time ids first (None for an unknown id)."""
    blind = {n: iid for iid, n in blind_handles(g).items()}
    return [blind.get(i) or g["iids"][seat].get(i) for i in ids] if isinstance(ids, list) else [None]


def engine_action(g: dict, seat: int, answer: dict) -> dict | None:
    """Seat's protocol answer as the engine action it names; None when it names nothing the engine knows."""
    back = g["iids"][seat]
    do, one = answer.get("do"), back.get(answer.get("card"))
    simple = {"go_first": {"kind": "go_first", "first": True}, "go_second": {"kind": "go_first", "first": False},
              "keep_hand": {"kind": "keep"}, "redraw_hand": {"kind": "mulligan"}, "end_turn": {"kind": "end_turn"},
              "no_block": {"kind": "no_block"}, "no_counter": {"kind": "no_counter"},
              "yes": {"kind": "answer", "yes": True}, "no": {"kind": "answer", "yes": False},
              "use_trigger": {"kind": "trigger", "use": True}, "skip_trigger": {"kind": "trigger", "use": False}}
    if do in simple:
        return simple[do]
    if do == "play_card":
        return {"kind": "play", "iid": one, "from_zone": "hand"}
    if do == "give_don":
        don = back.get(answer.get("don"))
        return {"kind": "give_don", "target": one, **({"don": don} if "don" in answer else {})}
    if do == "activate_effect":
        return {"kind": "activate", "iid": one, "effect": answer.get("effect")}
    if do == "attack":
        return {"kind": "attack", "iid": one, "target": back.get(answer.get("target"))}
    if do == "block":
        return {"kind": "block", "iid": one}
    if do == "counter":
        target = {"target": back.get(answer.get("target"))} if "target" in answer else {}
        return {"kind": "counter", "iid": one, **target}
    if do == "pick_cards":
        return {"kind": "choose", "targets": ids_in(g, seat, answer.get("cards"))}
    if do == "order":
        effects = (g["state"]["choice"] or {}).get("purpose") == "effects"
        return {"kind": "order", "ids": answer.get("order") if effects else ids_in(g, seat, answer.get("order"))}
    if do == "top_or_bottom":
        return {"kind": "top_bottom", "top": ids_in(g, seat, answer.get("top")), "bottom": ids_in(g, seat, answer.get("bottom"))}
    if do == "pick_number":
        return {"kind": "number", "value": answer.get("value")}
    if do == "pick_modes":
        return {"kind": "mode", "picks": answer.get("modes")}
    return None


def frame_details(g: dict, viewer: int, c: dict) -> dict:
    """What an effect's open decision is about: source card, ability text, the cards or numbers to pick from."""
    state, kind = g["state"], c["kind"]
    out = {"purpose": c.get("purpose"), "ability": c.get("ability"), "text": ability_text(c.get("ability")),
           "source": option_card(g, viewer, c["source"]) if c.get("source") else None}
    frame = c.get("frame", -1)
    if kind == "choose":
        paying = 0 <= frame < len(state["frames"]) and state["frames"][frame]["phase"] == "cost"
        card = option_card if c.get("hidden") else searched_card
        out.update(options=[card(g, viewer, i) for i in c["options"]], min=c["min"], max=c["max"],
                   paying_cost=paying, set_rule=bool(c.get("rule")),
                   source=card(g, viewer, c["source"]) if c.get("source") else None)
    elif kind == "order" and c.get("purpose") == "effects":
        queue = {e["qid"]: e for s in ("1", "2") for e in state["queue"][s]}
        out["effects"] = [{"effect": q, "ability": queue[q]["ab"], "text": ability_text(queue[q]["ab"]),
                           "card": option_card(g, viewer, queue[q]["src"][0])} for q in c["ids"] if q in queue]
    elif kind in ("order", "top_bottom"):
        out.update(cards=[option_card(g, viewer, i) for i in c["ids"]], one_end_for_all=bool(c.get("whole")))
    elif kind == "number":
        out.update(min=c["min"], max=c["max"])
    elif kind == "mode":
        out.update(count=c["count"], pick=c["pick"], mode_texts=mode_texts(c.get("ability"), c["count"]))
    elif kind == "yes_no" and c.get("target"):
        out.update(target=option_card(g, viewer, c["target"]), process=c.get("process"))
    elif kind == "trigger":
        # the owner sees the Life card it is checking
        card = {"id": pid(g, viewer, c["iid"]), "number": c["num"], "seat": viewer, "zone": "life"}
        out.update(card=card, source=card)
    return out


def decision(g: dict, viewer: int) -> dict:
    """The decision viewer faces now with its numbered choices, or what it waits on."""
    state = g["state"]
    pend = game.pending(state)
    base = {"game": g["id"], "decision": g["step"], "seq": g["seq"]}
    if pend["kind"] == "game_over":
        return {**base, "kind": "game_over", "deciding_seat": 0, "yours": False,
                "result": {"winner": state["winner"], "draw": state["draw"], "reason": state["reason"]}}
    kind = DECISION_OUT.get(pend["kind"], pend["kind"])
    if pend["seat"] != viewer:
        return {**base, "kind": "waiting", "deciding_seat": pend["seat"], "yours": False,
                "waiting_on": kind if pend["kind"] in OPEN_KINDS else "effect"}
    acts = game.legal_actions(state, viewer)
    out = {**base, "kind": kind, "deciding_seat": viewer, "yours": True,
           "choices": [{"n": n, **choice_out(g, viewer, a)} for n, a in enumerate(acts)]}
    if pend["kind"] in ("block", "counter"):
        out.update(attacker=table_id(g, viewer, pend["attacker"]), target=table_id(g, viewer, pend["target"]))
    if state["choice"]:
        out.update(frame_details(g, viewer, state["choice"]))
    return out


###############
# Events: what each seat may see of what happened
###############


def known_card(g: dict, viewer: int, iid: int) -> dict | None:
    """{id, number} of a card viewer may know now, else None."""
    hit = core.locate(g["state"], iid)
    if hit is None or not visible(g, viewer, *hit):
        return None
    return {"id": pid(g, viewer, iid), "number": hit[2]["num"]}


def in_sight(g: dict, viewer: int, iid: int) -> bool:
    """True when viewer sees the card's face where it lies, whatever it remembers: a public area, its own hand, face-up Life."""
    hit = core.locate(g["state"], iid)
    return hit is not None and (hit[1] in PUBLIC_ZONES or (hit[1] == "hand" and hit[0] == viewer)
                                or (hit[1] == "life" and bool(hit[2].get("face_up"))))


def lose_track(g: dict, viewer: int, iids: Iterable[int]) -> None:
    """Sealed games: the other seat moved some of these cards about where viewer could not follow, so viewer no longer
    knows which of them a card it once saw is. One that lies open is not lost."""
    for iid in iids:
        if g["state"].get("sealed") and not in_sight(g, viewer, iid):
            g["known"][viewer].discard(iid)
            forget_id(g, viewer, iid)


def lay_then(g: dict, seat: int, zone: str) -> set[int]:
    """The cards of seat's deck or hand when the event being told happened. The state is the one after the whole action:
    a card that came later in it was not there yet, and one that left later still was. A game with no sealed seat takes
    the zone as it is now, as its saves were recorded."""
    lay = {c["iid"] for c in core.player(g["state"], seat)[zone]}
    for e in reversed(g["later"]) if g["state"].get("sealed") else ():
        if e["type"] == "zone_move" and e["seat"] == seat and zone in (e["from"], e["to"]):
            lay = lay | {e["iid"]} if e["from"] == zone else lay - {e["iid"]}
    return lay


def moved(g: dict, viewer: int, e: dict) -> dict | None:
    """The card of a move when viewer saw it leave or arrive; knowledge of it lapses once it lands out of sight."""
    known = g["known"][viewer]
    if (e["from"] == "hand" and e["seat"] != viewer and e["to"] not in PUBLIC_ZONES and e["iid"] not in g["fresh"]):
        # the other hand gave up a card face-down, not one it had just revealed: any card in it may be the one
        lose_track(g, viewer, {e["iid"]} | lay_then(g, e["seat"], "hand"))
    seen = (e["from"] in PUBLIC_ZONES or e["to"] in PUBLIC_ZONES or e["iid"] in known
            or (e["seat"] == viewer and "hand" in (e["from"], e["to"])))
    out = {"id": pid(g, viewer, e["iid"]), "number": e["num"]} if seen else None
    if e["to"] not in PUBLIC_ZONES and not (e["seat"] == viewer and e["to"] == "hand"):
        known.discard(e["iid"])
        forget_id(g, viewer, e["iid"])
    return out


def shown(g: dict, viewer: int, iids: list[int]) -> list[dict]:
    """Cards revealed or looked at by viewer: remembered until they move, returned as {id, number}."""
    g["known"][viewer].update(iids)
    return [{"id": pid(g, viewer, i), "number": core.find(g["state"], i)[2]["num"]} for i in iids]


def table_id(g: dict, viewer: int, iid: int) -> int | None:
    """The id of a card an event names by id alone; in a sealed game None once the card is out of viewer's sight."""
    if not g["state"].get("sealed") or iid in g["ids"][viewer]:
        return pid(g, viewer, iid)
    hit = core.locate(g["state"], iid)
    return pid(g, viewer, iid) if hit and visible(g, viewer, *hit) else None


def event_out(g: dict, viewer: int, e: dict) -> dict | None:
    """One engine event as viewer may see it; None for a timing window that changes nothing."""
    t, p = e["type"], (lambda key: table_id(g, viewer, e[key]) if e.get(key) else None)
    if t in SKIPPED_EVENTS:
        return None
    if t == "zone_move":
        return {"kind": "card_moved", "seat": e["seat"], "from": ZONE_OUT.get(e["from"], e["from"]),
                "to": ZONE_OUT.get(e["to"], e["to"]), "reason": e["reason"], "card": moved(g, viewer, e)}
    if t == "life_lost":
        return {"kind": "life_lost", "seat": e["seat"], "life_count": e["life"], "to": ZONE_OUT.get(e["to"], e["to"])}
    if t in ("rest", "activate"):
        return {"kind": "card_rested" if t == "rest" else "card_set_active", "seat": e["seat"], "card": p("iid")}
    if t in ("don_attach", "don_detach"):
        carrier = p("target") if t == "don_attach" else p("carrier")
        return {"kind": "don_given" if t == "don_attach" else "don_taken_back", "seat": e["seat"], "don": p("don"),
                "card": carrier}
    if t == "don_return":
        return {"kind": "don_returned", "seat": e["seat"], "dons": [pid(g, viewer, i) for i in e["dons"]], "count": e["count"]}
    if t in ("ko", "play", "event_cast", "trigger_used"):
        names = {"ko": "knocked_out", "play": "card_played", "event_cast": "event_activated",
                 "trigger_used": "trigger_activated"}
        out = {"kind": names[t], "seat": e["seat"], "card": {"id": pid(g, viewer, e["iid"]), "number": e["num"]}}
        return {**out, "from": ZONE_OUT.get(e["from"], e["from"]), "by_effect": e["by_effect"]} if t == "play" else out
    if t == "attack":
        return {"kind": "attack_declared", "seat": e["seat"], "attacker": p("attacker"), "target": p("target")}
    if t == "block":
        return {"kind": "block_declared", "seat": e["seat"], "blocker": p("blocker"), "attacker": p("attacker")}
    if t == "counter":
        return {"kind": "counter_used", "seat": e["seat"], "card": known_card(g, viewer, e["iid"]),
                "target": p("target"), "power": e["amount"]}
    if t == "battle_result":
        return {"kind": "battle_result", "attacker": p("attacker"), "target": p("target"),
                "attacker_power": e["attacker_power"], "target_power": e["target_power"], "attacker_won": e["win"]}
    if t == "battle_end":
        return {"kind": "battle_ended", "attacker": p("attacker"), "target": p("target")}
    if t == "damage":
        return {"kind": "damage_dealt", "seat": e["seat"], "attacker": p("attacker")}
    if t == "effect":
        return {"kind": "effect_started" if e["what"] == "start" else "effect_ended",
                "card": known_card(g, viewer, e["iid"]), "ability": e["ability"], "text": ability_text(e["ability"])}
    if t == "reveal":
        return {"kind": "cards_revealed", "seat": e["seat"], "cards": shown(g, viewer, e["iids"])}
    if t == "look":
        mine = e["seat"] == viewer
        if not mine and len(e["iids"]) > 1:  # taken up together: they go back, or on, in an order only the other seat knows
            lose_track(g, viewer, e["iids"])
        return {"kind": "cards_looked_at", "seat": e["seat"], "owner": e["owner"], "count": len(e["iids"]),
                "cards": shown(g, viewer, e["iids"]) if mine else None}
    if t == "shuffle":
        for iid in lay_then(g, e["seat"], "deck"):
            g["known"][viewer].discard(iid)
            forget_id(g, viewer, iid)
        return {"kind": "deck_shuffled", "seat": e["seat"]}
    if t == "face":
        card = shown(g, viewer, [e["iid"]])[0]  # turned face-down it stays known: it lay face-up until now
        card = card if e["face_up"] else {**card, "number": None}
        return {"kind": "life_card_turned", "seat": e["seat"], "face_up": e["face_up"], "card": card}
    if t == "replacement":
        return {"kind": "replacement_applied", "seat": e["seat"], "card": p("iid"), "process": e["process"]}
    if t == "turn":
        return {"kind": "turn_started", "turn": e["turn"], "seat": e["active"]}
    if t == "phase":
        return {"kind": "phase_started", "phase": PHASE_OUT.get(e["phase"], e["phase"]), "seat": e["seat"]}
    if t == "step":
        return {"kind": "battle_step", "step": STEP_OUT.get(e["step"], e["step"])}
    if t == "mulligan":
        return {"kind": "mulligan", "seat": e["seat"], "redraw": e["redraw"]}
    if t == "power_change":
        return {"kind": "power_changed", "card": p("iid"), "power": e["power"]}
    if t == "game_over":
        return {"kind": "game_over", "winner": e["winner"], "loser": e["loser"], "reason": e["reason"],
                "draw": e.get("draw", e["winner"] == 0)}
    return {"kind": "engine_note", "type": t}


def placed_unseen(e: dict, viewer: int) -> tuple | None:
    """What cards placed together have in common, when viewer may not know the order they are placed in: they go to a
    deck (the owner orders them) or to Life (the effect's player does), and viewer is not that seat. Else None."""
    if e["type"] != "zone_move" or e["to"] not in ("deck", "life"):
        return None
    orders = e["seat"] if e["to"] == "deck" else (e.get("cause") or {}).get("controller")
    return None if orders in (viewer, None) else (e["seat"], e["to"], e["reason"])


def in_no_order(raw: list[dict], outs: list, viewer: int) -> list:
    """viewer's version of one action's events, the cards of each group placed together (placed_unseen) told in the
    order of their ids: the order they were placed in is the other seat's to know. A card's given DON!!, taken back just
    before it moves, stays with it."""
    out, at = list(outs), 0
    while at < len(raw):
        blocks, kind, start = [], None, at
        while True:
            end = start
            while end < len(raw) and raw[end]["type"] == "don_detach":
                end += 1
            group = placed_unseen(raw[end], viewer) if end < len(raw) else None
            if group is None or kind not in (None, group) or any(d["carrier"] != raw[end]["iid"] for d in raw[start:end]):
                break
            blocks.append(outs[start:end + 1])
            kind, start = group, end + 1
        if len(blocks) > 1:
            blocks.sort(key=lambda b: (b[-1]["card"] is None, (b[-1]["card"] or {}).get("id", 0), b[-1]["from"]))
            out[at:start] = [x for b in blocks for x in b]
        at = max(start, at + 1)
    return out


def record(g: dict, raw: list[dict]) -> None:
    """Number the events of one action and keep each seat's version of them."""
    g["fresh"] = set()           # the cards revealed so far in this action
    outs: dict[int, list] = {1: [], 2: []}
    for n, e in enumerate(raw):
        g["later"] = raw[n + 1:]
        for seat in (1, 2):
            outs[seat].append(event_out(g, seat, e))
        g["fresh"].update(e["iids"] if e["type"] == "reveal" else ())
    if g["state"].get("sealed"):
        outs = {seat: in_no_order(raw, outs[seat], seat) for seat in (1, 2)}
    for one, two in zip(outs[1], outs[2]):
        if one is None and two is None:
            continue
        g["seq"] += 1
        g["events"].append({"seq": g["seq"], 1: one, 2: two})


def events_since(g: dict, viewer: int, since: int) -> list[dict]:
    """viewer's events after seq since, oldest first."""
    return [{"seq": r["seq"], **r[viewer]} for r in g["events"] if r["seq"] > since and r[viewer] is not None]


###############
# Requests
###############


def deck_of(spec: object, need_leader: bool = True) -> tuple[list[str], str | None]:
    """(card numbers, leader) from a deck id or {"leader", "cards": [number or [number, copies]]}."""
    if isinstance(spec, str):
        if spec not in core.DECKS:
            fail("bad_request", f"unknown deck {spec!r}; known: {sorted(core.DECKS)}")
        return core.deck_list(spec)
    if not isinstance(spec, dict) or not isinstance(spec.get("cards"), list):
        fail("bad_request", "a deck is a deck id or {\"leader\": number, \"cards\": [...]}")
    cards = [n for c in spec["cards"] for n in ([c[0]] * int(c[1]) if isinstance(c, list) else [c])]
    leader = spec.get("leader")
    unknown = sorted({str(n) for n in cards + ([leader] if leader or need_leader else []) if n not in core.CARDS})
    if unknown:
        fail("bad_request", f"unknown card numbers {unknown[:10]}")
    return cards, leader


def deck_numbers(deck_id: str) -> list[str]:
    """The distinct card numbers of a known deck, its Leader included."""
    deck, leader = core.deck_list(deck_id)
    return sorted(set(deck + [leader]))


def leader_deck_rules(leader: str) -> list[dict]:
    """A Leader's own deck rules (CR 5-1-2-4) as {"words", "bad"}; bad is None for a rule the check cannot read."""
    text = core.CARDS[leader].get("effect") or ""

    def cost_pred(only: str, least: int) -> Callable[[dict], bool]:
        """Predicate for a minimum-cost Leader deck rule."""
        return lambda r: (only == "cards" or r["category"] == "event") and (r["cost"] or 0) >= least

    def type_pred(req_type: str) -> Callable[[dict], bool]:
        """Predicate for a required-type Leader deck rule."""
        return lambda r: req_type not in r["types"]

    cost = [{"words": m.group(0), "bad": cost_pred(m.group(1), int(m.group(2)))} for m in COST_RULE.finditer(text)]
    kind = [{"words": m.group(0), "bad": type_pred(m.group(1))} for m in TYPE_RULE.finditer(text)]
    read = {r["words"] for r in cost + kind}
    return cost + kind + [{"words": w, "bad": None} for w in DECK_RULE.findall(text) if w not in read]


def deck_problems(leader: str | None, cards: list[str]) -> list[dict]:
    """Why a deck may not be played: the deck rules of CR 5-1-2 and the banned list. Empty for a legal deck."""
    lead = core.CARDS.get(leader) if leader else None
    is_leader = lead is not None and lead["category"] == "leader"
    recs, counts = {n: core.CARDS[n] for n in set(cards)}, Counter(cards)
    rules = leader_deck_rules(leader) if is_leader and leader is not None else []
    # CR 5-1-2-2: no card but a Leader has two colours, so "of a colour on the Leader" is a shared colour
    off_colour = sorted(n for n, r in recs.items() if is_leader and not set(r["colors"]) & set(lead["colors"]))
    banned_hits = sorted((set(cards) | ({leader} if leader is not None else set())) & BANNED)
    found = [("leader", "" if is_leader else f"{leader} is not a Leader card." if leader else "Choose a Leader.",
              [leader] if leader and not is_leader else []),
             ("size", "" if len(cards) == DECK_SIZE
              else f"The deck has {len(cards)} cards. It needs exactly {DECK_SIZE}.", []),
             ("category", "Only Character, Event and Stage cards go in the deck.",
              sorted(n for n, r in recs.items() if r["category"] not in DECK_CATEGORIES)),
             ("color", f"Not a colour of the Leader ({', '.join(lead['colors'])})." if is_leader else "", off_colour),
             ("copies", f"More than {COPY_LIMIT} copies of one card number.",
              sorted(n for n, k in counts.items() if k > COPY_LIMIT and ANY_NUMBER not in (recs[n]["effect"] or ""))),
             ("banned", "Banned cards may not be played.", banned_hits),
             *[("leader_rule", f"The Leader's rule: {r['words']}.", sorted(n for n, c in recs.items() if r["bad"](c)))
               for r in rules if r["bad"]],
             *[("unknown_rule", f"The Leader has a deck rule this check cannot read: {r['words']}.", [leader])
               for r in rules if not r["bad"]]]
    return [{"code": code, "message": words, "cards": nums} for code, words, nums in found
            if words and (nums or code in ("leader", "size"))]


def check_deck(req: dict) -> dict:
    """Whether a deck may be played, and every reason it may not (a deck still being built may have no Leader)."""
    cards, leader = deck_of(req.get("deck"), need_leader=False)
    problems = deck_problems(leader, cards)
    known = leader is not None and leader in core.CARDS and core.CARDS[leader]["category"] == "leader"
    return {"legal": not problems, "leader": leader, "size": len(cards), "needs": DECK_SIZE,
            "don": core.leader_rules(leader)["don_deck_size"] if known and leader is not None else core.DON_DECK_SIZE,
            "problems": problems}


###############
# The server: the games one process holds
###############


def new_server() -> dict:
    """An engine server with no games."""
    return {"games": {}, "next": 0}


def seat_of(req: dict) -> int:
    """The request's seat, 1 or 2."""
    seat = req.get("seat")
    if seat not in (1, 2):
        fail("bad_request", "seat must be 1 or 2")
    return seat


def save_transcript(g: dict, tag: str = "game", directory: Path | None = None) -> Path | None:
    """Write a game's deterministic replay transcript when directory or GRANDLINE_REPLAY_DIR is set."""
    raw = os.environ.get("GRANDLINE_REPLAY_DIR")
    target = directory or (Path(raw) if raw else None)
    if target is None:
        return None
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{tag}-{g['id']}-seed{g['seed']}-step{g['step']}.json"
    path.write_text(json.dumps(g["transcript"], separators=(",", ":")), encoding="utf-8")
    return path


def apply_and_check(g: dict, seat: int, action: dict) -> None:
    """Apply a legal action, assert fast runtime invariants, and append it to the replay transcript."""
    raw = game.apply(g["state"], seat, action)
    core.check_invariants_fast(g["state"])
    g["transcript"]["actions"].append({"step": g["step"], "seat": seat, "action": action})
    record(g, raw)
    settle_ids(g)
    g["step"] += 1
    if g["state"]["phase"] == "game_over":
        save_transcript(g, "done")


def start(server: dict, req: dict) -> dict:
    """A new game: two decks, who plays each seat, a seed, who goes first (null: a rolled seat chooses). The reply tells
    the caller the seed so a host can replay the game; nothing addressed to a seat ever carries it."""
    decks, seats = req.get("decks", ["ST-01", "ST-02"]), req.get("seats", ["human", "ai"])
    if not (isinstance(decks, list) and len(decks) == 2 and isinstance(seats, list) and len(seats) == 2
            and all(s in SEAT_KINDS for s in seats)):
        fail("bad_request", f"decks: two decks; seats: two of {json.dumps(list(SEAT_KINDS))}")
    # a seed the caller did not choose is too large to find from the card ids by trying every seed
    seed = req.get("seed", random.SystemRandom().getrandbits(SECRET_SEED_BITS))
    first = req.get("first", 1)
    if not isinstance(seed, int) or first not in (1, 2, None):
        fail("bad_request", "seed is an integer; first is 1, 2 or null")
    (deck_a, lead_a), (deck_b, lead_b) = deck_of(decks[0]), deck_of(decks[1])
    if lead_a is None or lead_b is None:
        fail("illegal_deck", "both decks need a Leader")
    broken = [(i + 1, p) for i, (deck, lead) in enumerate(((deck_a, lead_a), (deck_b, lead_b)))
              for p in (deck_problems(lead, deck) if req.get("check_decks") else [])]
    if broken:
        fail("illegal_deck", " ".join(
            f"Deck {i}: {p['message']}" + (f" ({', '.join(p['cards'][:6])})" if p["cards"] else "") for i, p in broken))
    # sealed seats: their hidden cards never decide who is asked (Counter Step, Life cards, picks). Both seats of a
    # game between two people; a host that plays the AI against a person seals the AI's seat with "sealed": [2].
    seal = req.get("sealed", [1, 2] if list(seats) == ["human", "human"] else [])
    id_seed = req.get("id_seed", seed)
    if not (isinstance(seal, list) and set(seal) <= {1, 2}) or not isinstance(id_seed, int):
        fail("bad_request", "sealed is a list of seats; id_seed is an integer")
    try:
        state = game.new_game(deck_a, deck_b, lead_a, lead_b, seed, first, sealed=seal)
    except ValueError as err:
        fail("bad_request", str(err))
    core.check_invariants_fast(state)
    server["next"] += 1
    gid = f"g{server['next']}"
    shared = {} if state.get("sealed") else public_ids(id_seed, state["next_iid"] - 1)
    ids = {1: {}, 2: {}} if state.get("sealed") else {1: shared, 2: shared}
    back = {v: k for k, v in shared.items()}
    transcript = {"version": 1, "seed": seed, "first": first, "seats": list(seats), "sealed": state.get("sealed", []),
                  "decks": [{"leader": lead_a, "cards": list(deck_a)}, {"leader": lead_b, "cards": list(deck_b)}],
                  "actions": []}
    g = {"id": gid, "state": state, "seats": {1: seats[0], 2: seats[1]}, "seed": seed, "ids": ids,
         "iids": {1: {}, 2: {}} if state.get("sealed") else {1: back, 2: back},
         "id_pool": {seat: seat_ids(id_seed, seat) for seat in (1, 2)} if state.get("sealed") else {},
         "dropped": {1: 0, 2: 0}, "known": {1: set(), 2: set()}, "fresh": set(), "later": [], "events": [], "seq": 0, "step": 0,
         "truth": bool(req.get("allow_truth")), "transcript": transcript}
    settle_ids(g)
    began = {"kind": "game_started", "seats": seats, "first_seat": state["first"] or None}
    g["seq"] = 1
    g["events"].append({"seq": 1, 1: began, 2: began})
    server["games"][gid] = g
    return {"game": gid, "seed": seed, "seats": seats, "first_seat": state["first"] or None, "seq": g["seq"]}


def game_of(server: dict, req: dict) -> dict:
    """The game a request names."""
    g = server["games"].get(req.get("game"))
    if g is None:
        fail("no_game", f"no game {req.get('game')!r}")
    return g


def chosen(g: dict, seat: int, req: dict) -> dict:
    """The engine action a request picks: by choice number or by a full answer."""
    if "decision" in req and req["decision"] != g["step"]:
        fail("stale_decision", f"decision {req['decision']} is gone; the current one is {g['step']}")
    if "choice" in req:
        acts = game.legal_actions(g["state"], seat)
        n = req["choice"]
        if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(acts):
            fail("bad_choice", f"choice {n!r} is not one of 0..{len(acts) - 1}")
        return acts[n]
    if isinstance(req.get("answer"), dict):
        act = engine_action(g, seat, req["answer"])
        if act is None:
            fail("illegal_choice", f"no such answer {json.dumps(req['answer'])}")
        return act
    fail("bad_request", "act needs choice (a number) or answer (an object)")


def deciding(g: dict, seat: int) -> None:
    """Refuse unless the game is on and seat is the one deciding."""
    pend = game.pending(g["state"])
    if pend["kind"] == "game_over":
        fail("game_over", "the game is over")
    if pend["seat"] != seat:
        fail("not_your_decision", f"seat {pend['seat']} is deciding")


def act(g: dict, req: dict) -> dict:
    """Apply seat's choice; reply with the events seat saw from it."""
    seat = seat_of(req)
    deciding(g, seat)
    action, before = chosen(g, seat, req), g["seq"]
    if not game.is_legal(g["state"], seat, action):
        fail("illegal_choice", f"not a legal answer now: {json.dumps(req.get('answer', req.get('choice')))}")
    apply_and_check(g, seat, action)
    return {"decision": g["step"], "seq": g["seq"], "events": events_since(g, seat, before)}


def try_choice(g: dict, req: dict) -> dict:
    """Apply a choice to a copy of the game and say whether the engine took it; the game itself is unchanged."""
    seat = seat_of(req)
    deciding(g, seat)
    action = chosen(g, seat, req)
    copy = json.loads(json.dumps(g["state"]))
    try:
        if not game.is_legal(copy, seat, action):
            return {"accepted": False, "error": "illegal"}
        game.apply(copy, seat, action)
        core.check_invariants_fast(copy)
    except Exception as err:  # a crash on a copy is this choice's answer, not the server's
        return {"accepted": False, "error": f"{err!r} at {traceback.extract_tb(err.__traceback__)[-1].lineno}"}
    return {"accepted": True, "error": None}


def ai_play(g: dict, req: dict) -> dict:
    """Let AI seats play: one decision, or every decision while an AI seat decides (repeat)."""
    level = req.get("level", "full")
    if level == ADMIRAL:
        fail("rust_server_only", "the level admiral is played by the Rust server: grandline-engine serve")
    if not isinstance(level, str) or level not in AI_LEVELS:
        fail("bad_request", f"level is one of {sorted(AI_LEVELS)}")
    trace: list[dict] = []
    played, started = 0, time.perf_counter()
    while True:
        pend = game.pending(g["state"])
        if pend["kind"] == "game_over" or g["seats"][pend["seat"]] != "ai" or (played and not req.get("repeat")):
            break
        action = ai.ai_choose(g["state"], pend["seat"], AI_LEVELS[level])
        if not game.is_legal(g["state"], pend["seat"], action):
            fail("internal", f"the AI chose an illegal action {action}")
        if req.get("capture") is True:
            trace.append({"seat": pend["seat"], "decision": g["step"], "answer": choice_out(g, pend["seat"], action)})
        apply_and_check(g, pend["seat"], action)
        played += 1
    if not played and pend["kind"] != "game_over":
        fail("not_ai_seat", f"seat {pend['seat']} is deciding and is not an AI seat")
    return {"played": played, "decision": g["step"], "seq": g["seq"], "game_over": pend["kind"] == "game_over",
            "seconds": round(time.perf_counter() - started, 3), **({"trace": trace} if req.get("capture") is True else {})}


def truth(g: dict, seat: int = 1) -> dict:
    """Every card of both seats with its number (tests only: a game must be started with allow_truth)."""
    if not g["truth"]:
        fail("truth_not_allowed", "start the game with allow_truth to read hidden cards")
    state, out, ids = g["state"], [], g["ids"][seat]
    for p in state["players"]:
        zones = {ZONE_OUT[z]: [{"id": ids.get(c["iid"]), "number": c["num"], "face_up": bool(c.get("face_up"))}
                               for c in p[z]] for z in core.ZONES}
        zones["given_don"] = [{"id": ids.get(d["iid"]), "number": d["num"], "face_up": True}
                              for c in core.field(p) for d in c["attached_don"]]
        out.append({"seat": p["seat"], **zones})
    return {"seats": out}


def dispatch(server: dict, req: dict) -> dict:
    """The result of one request (ValueError(code, message) for a protocol error)."""
    op = req.get("op")
    if op == "hello":
        return {"protocol": PROTOCOL_VERSION, "engine": "engine2", "cards": len(core.CARDS) - 1,
                "decks": sorted(core.DECKS), "ai_levels": sorted(AI_LEVELS), "seat_kinds": list(SEAT_KINDS)}
    if op == "decks":
        return {"decks": [{"id": d, "leader": core.deck_list(d)[1], "cards": core.DECKS[d]["cards"],
                           "don": core.DECKS[d].get("don", core.DON_DECK_SIZE)} for d in sorted(core.DECKS)]}
    if op == "cards":
        nums = deck_numbers(req["deck"]) if req.get("deck") in core.DECKS else req.get("numbers")
        if not isinstance(nums, list) or not all(n in core.CARDS for n in nums):
            fail("bad_request", "cards needs numbers (known card numbers) or deck (a deck id)")
        return {"cards": [card_info(n) for n in nums]}
    if op == "card_list":
        return {"cards": [{"number": n, **{k: rec.get(k) for k in CARD_FIELDS}, "banned": n in BANNED,
                           "copy_limit": None if ANY_NUMBER in (rec.get("effect") or "") else COPY_LIMIT}
                          for n, rec in sorted(core.CARDS.items()) if n != core.DON]}
    if op == "check_deck":
        return check_deck(req)
    if op == "start":
        return start(server, req)
    if op == "end":
        ended = server["games"].pop(game_of(server, req)["id"])
        save_transcript(ended, "ended")
        return {"ended": req["game"]}
    if op not in ("view", "decision", "act", "try", "ai", "events", "truth", "review"):
        fail("unknown_op", f"unknown op {op!r}")
    g = game_of(server, req)
    if op == "view":
        return view(g, seat_of(req))
    if op == "decision":
        return decision(g, seat_of(req))
    if op == "act":
        return act(g, req)
    if op == "try":
        return try_choice(g, req)
    if op == "ai":
        return ai_play(g, req)
    if op == "review":
        fail("rust_server_only", "a match review is made by the Rust server: grandline-engine serve")
    if op == "events":
        since = req.get("since", 0)
        return {"seq": g["seq"], "events": events_since(g, seat_of(req), since if isinstance(since, int) else 0)}
    return truth(g, req["seat"] if req.get("seat") in (1, 2) else 1)


def reply(server: dict, line: str) -> dict:
    """The reply object for one request line."""
    try:
        req = json.loads(line)
    except json.JSONDecodeError as err:
        return {"id": None, "ok": False, "error": {"code": "bad_json", "message": str(err)}}
    if not isinstance(req, dict):
        return {"id": None, "ok": False, "error": {"code": "bad_request", "message": "a request is a JSON object"}}
    try:
        return {"id": req.get("id"), "ok": True, "result": dispatch(server, req)}
    except ValueError as err:
        if len(err.args) == 2 and err.args[0] in ERROR_CODES:
            return {"id": req.get("id"), "ok": False, "error": {"code": err.args[0], "message": err.args[1]}}
        return {"id": req.get("id"), "ok": False, "error": {"code": "internal", "message": repr(err)}}
    except Exception as err:  # any other crash is reported on its request; the server keeps serving
        where = traceback.extract_tb(err.__traceback__)[-1]
        g = server["games"].get(req.get("game"))
        replay_dir = Path(os.environ.get("GRANDLINE_REPLAY_DIR") or tempfile.gettempdir()) / "grandline-crashes"
        saved = save_transcript(g, "crash", replay_dir) if g else None
        print(f"serve: internal error on op={req.get('op')!r} game={req.get('game')!r}"
              + (f" replay={saved}" if saved else ""), file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return {"id": req.get("id"), "ok": False,
                "error": {"code": "internal", "message": f"{err!r} at {Path(where.filename).name}:{where.lineno}"}}


def write_line(out: TextIO, text: str) -> None:
    """One line onto a stream, flushed; a stream that went away is found by the reader closing."""
    with contextlib.suppress(OSError, ValueError):
        out.write(text)
        out.flush()


def serve(server: dict, lines: Iterable[str], out: TextIO) -> int:
    """Answer every non-blank line with one reply line; returns how many were answered."""
    count = 0
    for line in lines:
        if line.strip():
            write_line(out, json.dumps(reply(server, line), separators=(",", ":")) + "\n")
            count += 1
    return count


def ask(server: dict, req: dict) -> dict:
    """One request through the line protocol, for the self-check: the parsed reply."""
    sink = io.StringIO()
    serve(server, [json.dumps(req)], sink)
    return json.loads(sink.getvalue())


def ids_anywhere(node: object) -> set[int]:
    """Every value under an 'id' key, and every given-DON!! id list, anywhere in a reply."""
    if isinstance(node, list):
        return set().union(*(ids_anywhere(x) for x in node)) if node else set()
    if not isinstance(node, dict):
        return set()
    own = {node["id"]} if isinstance(node.get("id"), int) else set()
    return own.union(*(ids_anywhere(v) for v in node.values()))


###############
# Self-check: a scripted session through the line protocol, then serve stdin until it closes
###############

if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":
    CHECK = new_server()
    HELLO = ask(CHECK, {"id": "h", "op": "hello"})
    assert HELLO["id"] == "h" and HELLO["ok"] and "ST-01" in HELLO["result"]["decks"], HELLO
    assert ask(CHECK, {"id": 2, "op": "nope"})["error"]["code"] == "unknown_op"
    assert reply(CHECK, "{oops")["error"]["code"] == "bad_json"
    GAME = ask(CHECK, {"id": 3, "op": "start", "decks": ["ST-01", "ST-02"], "seats": ["human", "human"], "seed": 7,
                       "allow_truth": True})["result"]["game"]
    MULL = ask(CHECK, {"id": 4, "op": "decision", "game": GAME, "seat": 1})["result"]
    assert MULL["kind"] == "mulligan" and [c["do"] for c in MULL["choices"]] == ["keep_hand", "redraw_hand"], MULL
    assert ask(CHECK, {"id": 5, "op": "act", "game": GAME, "seat": 2, "choice": 0})["error"]["code"] == "not_your_decision"
    assert ask(CHECK, {"id": 6, "op": "ai", "game": GAME})["error"]["code"] == "not_ai_seat"
    for CHECK_SEAT in (1, 2):
        assert ask(CHECK, {"id": 7, "op": "act", "game": GAME, "seat": CHECK_SEAT, "answer": {"do": "keep_hand"}})["ok"]
    MAIN = ask(CHECK, {"id": 8, "op": "decision", "game": GAME, "seat": 1})["result"]
    TRIED = [ask(CHECK, {"id": 9, "op": "try", "game": GAME, "seat": 1, "choice": c["n"]})["result"]["accepted"]
             for c in MAIN["choices"]]
    assert MAIN["kind"] == "main" and all(TRIED) and MAIN["choices"][-1]["do"] == "end_turn", MAIN
    assert ask(CHECK, {"id": 10, "op": "act", "game": GAME, "seat": 1, "choice": 0, "decision": 0})["error"]["code"] == (
        "stale_decision")
    TRUTH = ask(CHECK, {"id": 11, "op": "truth", "game": GAME})["result"]["seats"]
    VIEW_1 = ask(CHECK, {"id": 12, "op": "view", "game": GAME, "seat": 1})["result"]
    HIDDEN_FROM_1 = {c["id"] for c in TRUTH[1]["hand"] + TRUTH[0]["deck"] + TRUTH[1]["deck"]
                     + TRUTH[0]["life"] + TRUTH[1]["life"]}
    EVENTS_1 = ask(CHECK, {"id": 13, "op": "events", "game": GAME, "seat": 1, "since": 0})["result"]["events"]
    assert VIEW_1["opponent"]["hand"] is None and VIEW_1["opponent"]["hand_count"] == len(TRUTH[1]["hand"]) == 5
    assert not HIDDEN_FROM_1 & (ids_anywhere(VIEW_1) | ids_anywhere(EVENTS_1)), "seat 1 saw a hidden card's id"
    OPP_HIDDEN = core.player(CHECK["games"][GAME]["state"], 2)["hand"][0]
    assert not visible(CHECK["games"][GAME], 1, 2, "hand", OPP_HIDDEN), "seat 1 may not see seat 2's hand card"
    assert option_card(CHECK["games"][GAME], 1, OPP_HIDDEN["iid"])["number"] is None
    assert known_card(CHECK["games"][GAME], 1, OPP_HIDDEN["iid"]) is None
    assert {c["id"] for c in VIEW_1["you"]["hand"]} == {c["id"] for c in TRUTH[0]["hand"]}
    assert EVENTS_1[0]["kind"] == "game_started" and any(e["kind"] == "turn_started" for e in EVENTS_1)
    END = ask(CHECK, {"id": 14, "op": "act", "game": GAME, "seat": 1, "answer": {"do": "end_turn"}})["result"]
    assert any(e["kind"] == "card_moved" and e["to"] == "hand" and e["card"] is None and e["seat"] == 2
               for e in END["events"]), "seat 2's draw shows seat 1 no card"
    # a Leader's start-of-game search is asked about in a sealed game even when the deck holds no card that fits
    SEARCH_DECK = {"leader": "OP13-079", "cards": core.DECKS["ST-01"]["cards"]}
    SEARCH = ask(CHECK, {"id": 14, "op": "start", "decks": [SEARCH_DECK, "ST-01"], "seats": ["human", "human"], "seed": 3})
    SEARCH_ASK = ask(CHECK, {"id": 14, "op": "decision", "game": SEARCH["result"]["game"], "seat": 1})["result"]
    assert SEARCH_ASK["kind"] == "pick_cards" and SEARCH_ASK["max"] == 0, SEARCH_ASK
    # two Life cards of seat 2 that seat 1 once saw: a look at one keeps it known, a reorder of both ends that
    LINKS = CHECK["games"][ask(CHECK, {"id": 14, "op": "start", "seats": ["human", "human"], "seed": 7})["result"]["game"]]
    for LINK_SEAT in (1, 2):
        ask(CHECK, {"id": 14, "op": "act", "game": LINKS["id"], "seat": LINK_SEAT, "choice": 0})
    PAIR = core.player(LINKS["state"], 2)["life"][:2]
    record(LINKS, [{"type": "reveal", "seat": 2, "iids": [c["iid"] for c in PAIR]}])
    record(LINKS, [{"type": "look", "seat": 2, "owner": 2, "iids": [PAIR[0]["iid"]]}])
    assert {c["iid"] for c in PAIR} <= LINKS["known"][1] and {c["iid"] for c in PAIR} <= set(LINKS["ids"][1])
    LINKED = LINKS["seq"]
    record(LINKS, [{"type": "look", "seat": 2, "owner": 2, "iids": [c["iid"] for c in PAIR]}] + [
        {"type": "zone_move", "seat": 2, "iid": c["iid"], "num": c["num"], "from": "life", "to": "life", "reason": "to_life",
         "cause": {"kind": "effect", "controller": 2}} for c in PAIR[::-1]])
    assert [e.get("card") for e in events_since(LINKS, 1, LINKED)[1:]] == [None, None], "a private reorder names a card"
    assert not {c["iid"] for c in PAIR} & (LINKS["known"][1] | set(LINKS["ids"][1])), "a card is known after a private reorder"
    assert [e["card"]["number"] for e in events_since(LINKS, 2, LINKED)[1:]] == [c["num"] for c in PAIR[::-1]]
    record(LINKS, [{"type": "reveal", "seat": 2, "iids": [c["iid"] for c in PAIR]}])
    LINKED = LINKS["seq"]
    record(LINKS, [{"type": "zone_move", "seat": 2, "iid": c["iid"], "num": c["num"], "from": "trash", "to": "life",
                    "reason": "to_life", "cause": {"kind": "effect", "controller": 2}}
                   for c in sorted(PAIR, key=lambda c: -pid(LINKS, 1, c["iid"]))])
    LINK_IDS = [e["card"]["id"] for e in events_since(LINKS, 1, LINKED)]
    assert len(LINK_IDS) == 2 and LINK_IDS == sorted(LINK_IDS), "the order of open cards put into Life is told"
    DRAWN = core.player(LINKS["state"], 2)["hand"][0]
    LINKS["known"][1].add(DRAWN["iid"])   # seat 1 knew it in the deck, which was shuffled before it was drawn
    LINKED = LINKS["seq"]
    record(LINKS, [{"type": "shuffle", "seat": 2}, {"type": "zone_move", "seat": 2, "iid": DRAWN["iid"], "num": DRAWN["num"],
                                                    "from": "deck", "to": "hand", "reason": "draw", "cause": None}])
    assert events_since(LINKS, 1, LINKED)[-1]["card"] is None, "a card is known after a shuffle, for it was then drawn"
    AI_GAME = ask(CHECK, {"id": 15, "op": "start", "seats": ["ai", "ai"], "seed": 11})["result"]["game"]
    AI_RUN = ask(CHECK, {"id": 16, "op": "ai", "game": AI_GAME, "repeat": True, "level": "fast"})["result"]
    AI_OVER = ask(CHECK, {"id": 17, "op": "decision", "game": AI_GAME, "seat": 2})["result"]
    assert AI_RUN["game_over"] and AI_OVER["kind"] == "game_over" and AI_OVER["result"]["winner"] in (0, 1, 2), AI_OVER
    assert ask(CHECK, {"id": 18, "op": "truth", "game": AI_GAME})["error"]["code"] == "truth_not_allowed"
    CARDS_ST01 = ask(CHECK, {"id": 19, "op": "cards", "deck": "ST-01"})["result"]["cards"]
    assert len(CARDS_ST01) == 17 and all(c["name"] for c in CARDS_ST01)
    ALL_CARDS = ask(CHECK, {"id": 20, "op": "card_list"})["result"]["cards"]
    assert len(ALL_CARDS) == HELLO["result"]["cards"] and sum(c["banned"] for c in ALL_CARDS) == len(BANNED) > 0
    assert [c["number"] for c in ALL_CARDS if c["copy_limit"] is None][:1] == ["OP01-075"], "any-number cards"
    ST01 = core.DECKS["ST-01"]
    DECK_CHECKS = {
        "legal": {"deck": "ST-01"},
        "size": {"deck": {"leader": ST01["leader"], "cards": ST01["cards"][:-1]}},
        "leader": {"deck": {"leader": None, "cards": ST01["cards"]}},
        "color": {"deck": {"leader": "ST02-001", "cards": ST01["cards"]}},
        "copies": {"deck": {"leader": ST01["leader"], "cards": [["ST01-002", 6], *ST01["cards"][2:], ["ST01-003", 2]]}},
        "any": {"deck": {"leader": "OP01-060", "cards": [["OP01-075", 50]]}},
        "banned": {"deck": {"leader": ST01["leader"], "cards": [["OP02-024", 2], *ST01["cards"][:-1]]}},
        "leader_rule": {"deck": {"leader": "OP12-001", "cards": ST01["cards"]}},
        "category": {"deck": {"leader": ST01["leader"], "cards": [["ST01-001", 2], *ST01["cards"][:-1]]}},
    }
    CHECKED = {k: ask(CHECK, {"id": 21, "op": "check_deck", **v})["result"] for k, v in DECK_CHECKS.items()}
    CODES = {k: sorted(p["code"] for p in v["problems"]) for k, v in CHECKED.items()}
    assert CHECKED["legal"]["legal"] and CHECKED["legal"]["size"] == 50 and CHECKED["legal"]["don"] == 10, CHECKED["legal"]
    assert CODES == {"legal": [], "size": ["size"], "leader": ["leader"], "color": ["color"], "copies": ["copies"],
                     "any": [], "banned": ["banned"], "leader_rule": ["leader_rule"], "category": ["category"]}, CODES
    assert CHECKED["leader_rule"]["problems"][0]["cards"] == ["ST01-012"], CHECKED["leader_rule"]
    assert not [n for n in (c["number"] for c in ALL_CARDS if c["category"] == "leader")
                if any(r["bad"] is None for r in leader_deck_rules(n))], "a Leader deck rule the check cannot read"
    assert ask(CHECK, {"id": 22, "op": "start", "decks": [DECK_CHECKS["size"]["deck"], "ST-02"], "check_decks": True}
               )["error"]["code"] == "illegal_deck"
    MODES = {i: mode_texts(i, len(m["options"])) for i, a in core.ABILITY.items() for m in mode_steps(a)}
    assert MODES["OP06-093#1"][0] == "Your opponent trashes 1 card from their hand." and len(MODES["OP06-093#1"]) == 2
    assert MODES["ST07-010#1"][0].startswith("Trash 1 card"), MODES["ST07-010#1"]
    assert MODES["OP05-096#2"] == ["K.O. it.", "Return it to the owner's hand."], MODES["OP05-096#2"]
    assert not [i for i, words in MODES.items() if "Option 1" in words], "a choice whose options have no words"
    assert mode_texts(None, 2) == ["Option 1", "Option 2"]
    GIVE = {"op": "don_give", "n": 1, "to": {"cat": ["leader", "character"], "n": 1, "side": "you"}}
    assert step_words(GIVE) == "Give 1 of your DON!! cards to your Leader or 1 of your Characters."
    assert step_words({"op": "don_give", "n": 1}) is step_words({**GIVE, "to": {**GIVE["to"], "side": None}}) is None
    print(f"serve: self-check passed; protocol {PROTOCOL_VERSION}, {HELLO['result']['cards']} cards; seat 1 main "
          f"decision {len(MAIN['choices'])} choices all accepted; {len(EVENTS_1)} events to seat 1 after the mulligans; "
          f"fast AI game over in {AI_RUN['played']} decisions ({AI_RUN['seconds']} s), result {AI_OVER['result']}",
          file=sys.stderr)
with contextlib.redirect_stdout(sys.stderr):
    SERVED = serve(new_server(), sys.stdin, REPLY_OUT)
print(f"serve: stdin closed after {SERVED} requests", file=sys.stderr)
