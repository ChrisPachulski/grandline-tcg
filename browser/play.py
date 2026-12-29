"""Play Grandline against the AI over the JSON-lines protocol. See play.py --help."""

###############
# Imports and constants
###############

import argparse
import itertools
import json
import os
import random
import re
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

if __package__:
    from . import roster_store
else:
    import roster_store

SERVE = roster_store.ACTIVE / "engine" / "serve.py"
ADMIRAL = "admiral"                    # the level only the Rust server plays (engine-rs)
ADMIRAL_START = 8.0                    # seconds it may take to answer at start-up before the level is left out
YOU, AI_SEAT = 1, 2
SEATS = {YOU: "You", AI_SEAT: "AI"}
PILES = {"hand": "hand", "trash": "Trash", "deck": "deck", "life": "Life"}
# Moves that opening hands, or a play, K.O., Counter, Event or Trigger line, already cover.
QUIET_MOVES = ("life_setup", "mulligan", "deal", "play", "ko", "counter", "counter_event", "event", "trigger")
NOTHING: dict[int, str] = {}
# How a match between two people starts. An open game keeps these words, so a later build can tell its seats are sealed.
PEOPLE: dict[str, Any] = {"seats": ["human", "human"], "sealed": [1, 2]}
FIELD = ("leader_area", "character_area", "stage_area")
# Events that open an action: what the last one took off the table is no longer in question.
OPENERS = ("attack_declared", "card_played", "event_activated", "don_given", "turn_started")
# A card that lets Characters attack the turn they are played without a keyword. [Rush] explains itself in brackets.
EARLY_ATTACK = "can attack Characters on the turn in which"
ASIDES = re.compile(r"\([^)]*\)")
# "[On Play] ", "[DON!! x1] [When Attacking] "
ABILITY_TAGS = re.compile(r"^(?:\[[^\]]+\][ /]*)+")
# how a printed DON!! cost is paid
REMINDER = re.compile(r"\s*\(You may re(?:turn|st) the specified[^)]*\)")


###############
# Protocol
###############


class Closing(ValueError):
    """The app is quitting and has closed its engines' pipes while a request was still open."""

    def __init__(self: "Closing") -> None:
        super().__init__("Grandline is closing. Open it again to go on.")


def admiral_server() -> Path | None:
    """The Rust server that plays the level Admiral: the Mac app's own (Contents/MacOS, beside the shell), else the one a
    checkout built. GRANDLINE_ADMIRAL names another file; empty, it says there is none."""
    named = os.environ.get("GRANDLINE_ADMIRAL")
    if named is not None:
        places = [Path(named)] if named else []
    elif roster_store.ROOT.name == "Resources":
        places = [roster_store.ROOT.parent / "MacOS" / "grandline-engine"]
    else:
        places = [roster_store.ROOT / "engine-rs/target/release/grandline-engine"]
    return next((p for p in places if p.is_file()), None)


def knows_admiral(binary: Path) -> bool:
    """Whether this server starts here, answers and has the level. False for a broken file, one built for another
    processor, one that hangs, and one without its weights."""
    try:
        done = subprocess.run([str(binary), "serve"], input='{"id":1,"op":"hello"}\n', capture_output=True, text=True,
                              encoding="utf-8", timeout=ADMIRAL_START,
                              env={"GRANDLINE_ENGINE_DIR": str(SERVE.parent), **os.environ})
        return ADMIRAL in json.loads(done.stdout)["result"]["ai_levels"]
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return False


def open_server(log, binary: Path | None = None) -> subprocess.Popen:
    """Start a local engine without the development self-tests or a permanent log: serve.py, or the given Rust server."""
    # GRANDLINE_SERVE_CMD starts another server of the same protocol instead (the Rust engine's)
    # and tells it which engine folder holds the cards in play (GRANDLINE_ENGINE_DIR), as SERVE's own folder does
    if getattr(log, "closed", False):
        raise Closing
    cmd = shlex.split(os.environ.get("GRANDLINE_SERVE_CMD", "")) or [sys.executable, "-B", str(SERVE)]
    if binary:
        cmd = [str(binary), "serve"]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=log, env={"GRANDLINE_ENGINE_DIR": str(SERVE.parent), **os.environ,
                                             "GRANDLINE_SKIP_CHECKS": "1"},
                            text=True, encoding="utf-8", bufsize=1)


def call(proc: subprocess.Popen, ids: Iterator[int], op: str, **params: object) -> dict:
    """One request out, its result back (RuntimeError on a protocol error)."""
    rid = next(ids)
    line = json.dumps({"id": rid, "op": op, **params}) + "\n"
    try:
        proc.stdin.write(line)
        proc.stdin.flush()
        answer = proc.stdout.readline()
    except ValueError:
        if proc.stdin.closed or proc.stdout.closed:
            raise Closing from None  # "I/O operation on closed file"
        raise
    rep = json.loads(answer or "null")
    if not rep or rep["id"] != rid:
        raise RuntimeError(f"serve.py stopped answering (exit {proc.poll()})")
    if not rep["ok"]:
        raise RuntimeError(f"{rep['error']['code']}: {rep['error']['message']}")
    return rep["result"]


###############
# Text
###############


def name(cards: dict[str, dict], number: str | None) -> str:
    """A card's printed name, or 'a hidden card'."""
    if number is None:
        return "a hidden card"
    return "DON!!" if number == "DON" else cards.get(number, {}).get("name", number)


def visible_numbers(view: dict, ask: dict) -> dict[int, str]:
    """Build a fresh lookup only from this seat's visible cards and current prompt."""
    shown = []
    for side in ("you", "opponent"):
        seat = view[side]
        shown.append(seat["leader"])
        for area in ("hand", "character_area", "stage_area", "trash", "resolving", "life"):
            shown.extend(seat[area] or [])
    shown.extend(ask.get("options", []) + ask.get("cards", []))
    shown.extend([ask.get("source"), ask.get("target")])
    return {c["id"]: c["number"] for c in shown if isinstance(c, dict) and c.get("number")}


def numbers_in(node: object) -> set[str]:
    """Every card number anywhere in what a seat was sent (views, decisions, events)."""
    if isinstance(node, list):
        return set().union(*(numbers_in(x) for x in node)) if node else set()
    if not isinstance(node, dict):
        return set()
    own = {node['number']} if isinstance(node.get('number'), str) else set()
    return own.union(*(numbers_in(v) for v in node.values()))


def decision_text(ask: dict, cards: dict) -> str:
    lines = ["Your decision: " + ask["kind"].replace("_", " ")]
    if ask.get("purpose"):
        lines[0] += f" ({ask['purpose']})"
    for key in ("source", "target"):
        card = ask.get(key)
        if isinstance(card, dict):
            lines.append(f"{key.title()}: #{card['id']} {name(cards, card['number'])}")
    if ask.get("text"):
        lines.append(ask["text"])
    for effect in ask.get("effects", []):
        lines.append(f"Effect {effect['effect']}: {effect['text']}")
    return "\n".join(lines)


def field_line(c: dict, cards: dict[str, dict]) -> str:
    """A Leader, Character or Stage on one line."""
    bits = [f"#{c['id']} {name(cards, c['number'])}"]
    bits += [f"{c['power']} power"] if "power" in c else []
    bits += ["rested"] if c["rested"] else []
    bits += [f"DON!! x{len(c['don'])}"] if c.get("don") else []
    bits += [", ".join(c["keywords"])] if c.get("keywords") else []
    return " | ".join(bits)


def side_text(s: dict, cards: dict[str, dict], label: str) -> list[str]:
    """One seat's half of the table."""
    life_up = [name(cards, c["number"]) for c in s["life"] if c["face_up"]]
    lines = [f"{label} (seat {s['seat']}): Life {s['life_count']}" + (f" (face-up: {', '.join(life_up)})" if life_up
                                                                       else "")
             + f", hand {s['hand_count']}, deck {s['deck_count']}, DON!! {s['don_active']} active / "
               f"{s['don_rested']} rested, DON!! deck {s['don_deck_count']}, trash {len(s['trash'])}",
             f"  Leader: {field_line(s['leader'], cards)}"]
    lines += [f"  Character: {field_line(c, cards)}" for c in s["character_area"]] or ["  Characters: none"]
    lines += [f"  Stage: {field_line(c, cards)}" for c in s["stage_area"]]
    for card in s["hand"] or []:
        printed = cards[card["number"]]
        power = f", power {printed['power']}" if printed.get("power") is not None else ""
        lines.append(f"  Hand: #{card['id']} {printed['name']} ({card['category']}, cost {card['cost']}"
                     f"{power}, counter {card['counter']})")
    return lines


def table_text(view: dict, cards: dict[str, dict]) -> str:
    """The whole table as the human seat sees it."""
    battle = view["battle"]
    head = f"=== turn {view['turn']}, seat {view['active_seat']} to play, {view['phase']} phase"
    if not view["turn"]:
        head = "=== Setup | " + (f"seat {view['first_seat']} goes first" if view["first_seat"] else "Choose turn order")
    head += f", battle: #{battle['attacker']} attacks #{battle['target']} ({battle['step']})" if battle else ""
    if battle:
        field = {c["id"]: c for side in ("you", "opponent")
                 for c in [view[side]["leader"], *view[side]["character_area"]]}
        if battle["attacker"] in field and battle["target"] in field:
            attack, defense = (field[battle[k]]["power"] for k in ("attacker", "target"))
            head += f" | {attack} vs {defense} (attacker wins ties)"
    return "\n".join([head + " ==="] + side_text(view["opponent"], cards, "Opponent")
                     + side_text(view["you"], cards, "You"))


def choice_text(c: dict, names: dict[Any, str], cards: dict[str, dict], ask: dict) -> str:
    """One numbered choice in words."""
    do, of = c["do"], (lambda key: names.get(c.get(key), f"#{c.get(key)}"))
    options = {o["id"]: f"#{o['id']} {name(cards, o['number'])}" for o in ask.get("options", []) + ask.get("cards", [])}
    listed = lambda key: ", ".join(options.get(i, names.get(i, f"#{i}")) for i in c[key]) or "none"
    words = {"keep_hand": "Keep this hand", "redraw_hand": "Redraw your hand (mulligan)", "go_first": "Go first",
             "go_second": "Go second", "end_turn": "End your turn", "no_block": "Do not block",
             "no_counter": "No more counters", "yes": "Yes", "no": "No", "use_trigger": "Use the [Trigger]",
             "skip_trigger": "Do not use the [Trigger]"}
    if do in words:
        return words[do]
    if do == "play_card":
        return f"Play {of('card')} (cost {c['cost']})"
    if do == "give_don":
        return f"Give 1 DON!! to {of('card')}"
    if do == "activate_effect":
        return f"Activate {of('card')}: {c['text']}"
    if do == "attack":
        return f"Attack {of('target')} with {of('card')}"
    if do == "block":
        return f"Block with {of('card')}"
    if do == "counter":
        aim = f" to {of('target')}" if "target" in c else ""
        return f"Counter with {of('card')}" + (f" (+{c['counter']}){aim}" if c["counter"] else aim)
    if do == "pick_cards":
        return f"Pick: {listed('cards')}"
    if do == "top_or_bottom":
        return f"Top: {listed('top')}; bottom: {listed('bottom')}"
    if do == "order" and not ask.get("effects"):
        return f"Order: {listed('order')}"
    if do == "order":
        return f"Order: {c['order']}"
    if do == "pick_number":
        return f"Number {c['value']}"
    if do == "pick_modes" and ask.get("mode_texts"):
        return " / ".join(ask["mode_texts"][i] for i in c["modes"])
    return " / ".join(f"Option {i + 1}" for i in c["modes"]) if do == "pick_modes" else do.replace("_", " ").capitalize()


def event_card(ref: Any, names: dict[Any, str], cards: dict[str, dict], field: Mapping[int, str] = NOTHING) -> str:
    """The name of an event's card, with its copy tag while it and another card on the table (field: id to name) share it.
    An id this seat can no longer see is unknown: a Leader never leaves the table."""
    if ref is None or isinstance(ref, dict):
        if not ref or not ref["number"]:
            return "a card"
        i, plain = ref["id"], name(cards, ref["number"])
    else:
        i, plain = ref, names.get(ref, "a Character").removesuffix(f" #{ref}").removeprefix(f"#{ref} ")
    return f"{plain} #{i}" if i in field and any(other == plain for at, other in field.items() if at != i) else plain


def moved_text(e: dict, label: str, does: Callable[[str], str], whose: str) -> str | None:
    """A card changing areas, unless another event of the same action already says it."""
    if e["reason"] in QUIET_MOVES or e["to"] not in PILES or (e["reason"] == "life" and not e["card"]):
        return None
    if e["from"] == "deck" and e["to"] == "hand" and e["reason"].startswith("draw"):
        return f"{does('draw')} {label}."
    return f"{label} goes to {whose} {PILES[e['to']]}."


def event_text(e: dict, names: dict[Any, str], cards: dict[str, dict], seats: dict[int, str] = SEATS,
               field: Mapping[int, str] = NOTHING) -> str | None:
    """One event as a sentence, or None for a quiet one. seats names each seat; "You" takes the verb without its s."""
    k, seat = e["kind"], e.get("seat")
    who = seats.get(seat, "") if seat else ""
    owned = lambda s: "your" if seats.get(s) == "You" else f"{seats.get(s)}'s"
    whose = owned(seat)
    does = lambda verb: f"{who} {verb}" + ("" if who == "You" else "s")
    label = event_card(e.get("card"), names, cards, field)
    line = None
    if k == "turn_started":
        line = f"Turn {e['turn']} · {'Your' if who == 'You' else whose} turn"
    elif k == "mulligan":
        line = f"{does('redraw' if e['redraw'] else 'keep')} the opening hand."
    elif k == "card_moved":
        line = moved_text(e, label, does, whose)
    elif k == "card_played":
        line = f"{does('play')} {label}."
    elif k == "event_activated":
        line = f"{does('play')} the Event {label}."
    elif k == "trigger_activated":
        line = f"{does('use')} the Trigger on {label}."
    elif k == "effect_started":
        text = REMINDER.sub("", ABILITY_TAGS.sub("", " ".join(e["text"].split())))
        line = f"{label}: {text[:1].upper()}{text[1:]}" if text else f"{label}'s effect starts."
    elif k == "attack_declared":
        a, b = (event_card(e[key], names, cards, field) for key in ("attacker", "target"))
        if a == b and e["attacker"] in names and e["target"] in names:
            a, b = f"{a} #{e['attacker']}", f"{b} #{e['target']}"
        line = f"{a} attacks {b}."
    elif k == "block_declared":
        line = f"{does('block')} with {event_card(e['blocker'], names, cards, field)}."
    elif k == "counter_used" and e["power"]:  # a [Counter] Event has its own event_activated line
        line = f"{does('counter')} with {label} (+{e['power']}) on {event_card(e['target'], names, cards, field)}."
    elif k == "battle_result":
        line = (f"{e['attacker_power']} against {e['target_power']}: the attack "
                + ("lands." if e["attacker_won"] else "fails."))
    elif k == "life_lost":
        line = f"{does('lose')} a Life card. {e['life_count']} left."
    elif k == "knocked_out":
        line = f"{label} is K.O.'d."
    elif k == "don_given":
        line = f"{does('give')} 1 DON!! to {label}."
    elif k == "don_returned":
        line = f"{does('return')} {e['count']} DON!! to the DON!! deck."
    elif k == "cards_revealed":
        line = f"{does('reveal')} {', '.join(event_card(c, names, cards, field) for c in e['cards']) or 'no cards'}."
    elif k == "cards_looked_at":
        plural = "" if e["count"] == 1 else "s"
        what = f"card{plural}" if e["owner"] == seat else f"of {owned(e['owner'])} cards"
        seen = ", ".join(event_card(c, names, cards, field) for c in e["cards"] or [])
        line = f"{does('look')} at {e['count']} {what}" + (f": {seen}." if seen else ".")
    elif k == "deck_shuffled":
        line = f"{does('shuffle')} {whose if who == 'You' else 'their'} deck."
    elif k == "life_card_turned":
        line = f"{does('turn')} a Life card " + (f"face-up: {label}." if e["face_up"] else "face-down.")
    elif k == "replacement_applied":
        line = f"An effect changes what happens to {label}."
    # A captain's name keeps its own spelling at the start of a line.
    return line if not line or (who and line.startswith(who)) else line[:1].upper() + line[1:]


def looked_at(ask: dict, events: list[dict], seat: int) -> list[dict]:
    """The visible group a pick came from, in order, including the cards that cannot be taken.

    The log already tells this seat these faces. Never infer them from the deck or match an earlier
    look after a card moved. A search of the entire deck, a blind pick or another seat's look has no group.
    """
    options = ask.get("options") or []
    if ask["kind"] != "pick_cards" or not options or any(
        not c.get("number") or c.get("searched") or c.get("zone") != "deck" for c in options
    ):
        return []
    for e in reversed(events):
        if e["kind"] == "cards_looked_at":
            cards = e.get("cards") or []
            if e["seat"] != seat or e["owner"] != seat or len(cards) != e["count"] or len(cards) <= len(options):
                return []
            shown = {c["id"]: c.get("number") for c in cards if c and c.get("number")}
            if len(shown) == len(cards) and all(shown.get(c["id"]) == c["number"] for c in options):
                return cards
            return []
        if e["kind"] in ("card_moved", "deck_shuffled", "effect_started", "effect_ended", "turn_started"):
            break
    return []


def board_of(view: dict) -> dict:
    """What a log needs of the table before new events: the cards in play, their power, the DON!! they hold, whose turn."""
    held = {c["id"]: (side["seat"], c) for side in (view["you"], view["opponent"])
            for c in (side["leader"], *side["character_area"], *side["stage_area"])}
    return {"active": view["active_seat"], "seat": {i: seat for i, (seat, _) in held.items()},
            "number": {i: c["number"] for i, (_, c) in held.items()}, "power": {i: c.get("power") for i, (_, c) in held.items()},
            "don": {d: i for i, (_, c) in held.items() for d in c.get("don") or []}}


def seen_hand(events: list[dict], seat: int) -> list[str]:
    """Card numbers seat has seen go into the other hand and that are certainly still there, oldest first. events reach
    back to the start of the match. A copy that is played or discarded may be the one that was seen, so it takes the
    name off. Once a card leaves that hand face-down it may be any of them, and nothing is certain any more."""
    held: list[str] = []
    for e in events:
        if e["kind"] != "card_moved" or e["seat"] == seat or "hand" not in (e["from"], e["to"]) or e["from"] == e["to"]:
            continue
        number = (e["card"] or {}).get("number")
        if e["to"] == "hand":
            held += [number] if number else []
        elif number is None:
            held = []
        elif number in held:
            held.remove(number)
    return held


def untouched(ask: dict, events: list[dict]) -> bool:
    """Whether this seat's main phase offers more than ending the turn and nothing has happened in it yet. events reach
    back to the start of the turn or further. A power that settles as the phase begins is nobody's move."""
    if ask["kind"] != "main" or all(c["do"] == "end_turn" for c in ask["choices"]):
        return False
    begun = [at for at, e in enumerate(events) if e["kind"] == "phase_started"]
    return bool(begun) and events[begun[-1]]["phase"] == "main" and all(
        e["kind"] == "power_changed" for e in events[begun[-1] + 1:])


def unable(view: dict, ask: dict, cards: dict[str, dict]) -> dict[str, str]:
    """Why a card of this seat has no move of its own in its main phase, by card id. ask holds every legal choice, and
    only a reason this seat's own view settles is given: another card's effect may be the cause, and then nothing is said."""
    if ask["kind"] != "main":
        return {}
    you = view["you"]
    able = {c["card"] for c in ask["choices"] if c["do"] not in ("give_don", "end_turn")}
    printed = lambda c: ASIDES.sub("", cards.get(c["number"], {}).get("effect") or "")
    fighters = [you["leader"], *you["character_area"]]
    early = any(EARLY_ATTACK in printed(c) for c in [*fighters, *you["stage_area"], *you["hand"], *you["trash"]])
    fresh = lambda c: c.get("played_turn") == view["turn"] and not early and not any(
        word.startswith("Rush") for word in c["keywords"])
    dear = lambda c: c["cost"] > you["don_active"] and (c["category"] != "event" or "[Main]" in printed(c))
    reasons = {c["id"]: "Rested, so it cannot attack." if c["rested"] else "Played this turn, so it cannot attack yet."
               for c in fighters if c["rested"] or fresh(c)}
    reasons |= {c["id"]: f"Costs {c['cost']} DON!!. You have {you['don_active']} active." for c in you["hand"] if dear(c)}
    return {str(i): why for i, why in reasons.items() if i not in able}


def opening_board(view: dict, cards: dict[str, dict]) -> dict:
    """The board every match starts from: two Leaders at their printed power."""
    bare = lambda side: {"seat": side["seat"], "leader": {**side["leader"], "don": [], "power": cards.get(
        side["leader"]["number"], {}).get("power")}, "character_area": [], "stage_area": []}
    return board_of({"active_seat": 0, "you": bare(view["you"]), "opponent": bare(view["opponent"])})


def power_lines(events: list[dict], board: dict, cards: dict[str, dict]) -> dict[int, tuple[int, int]]:
    """Each power_changed event an effect made, by its place in the list: (the change, the power now).
    What given DON!!, a Counter and the turn change do to power is left out, and so is an effect that runs out."""
    active, seat, power, don = board["active"], dict(board["seat"]), dict(board["power"]), dict(board["don"])
    number, out = dict(board["number"]), {}
    bonus = lambda i: 1000 * sum(at == i for at in don.values()) if seat.get(i) == active else 0
    base = {i: p - bonus(i) for i, p in power.items() if p is not None}
    countered, new, over, turning, closed = Counter(), set(), False, False, False
    for at, e in enumerate(events):
        k = e["kind"]
        if k == "power_changed":
            i, closed = e["card"], True
            now = e["power"] - bonus(i)
            printed = cards.get(number.get(i, ""), {}).get("power") or 0
            was = base.get(i, printed) + countered[i]
            change, raised = now - was, was - printed
            runs_out = over and change * raised < 0 and abs(change) <= abs(raised)
            if change and i in seat and i not in new and not turning and not runs_out:
                out[at] = (change, e["power"])
            base[i] = now
            continue
        if closed:
            countered, new, over, turning, closed = Counter(), set(), False, False, False
        if k in ("attack_declared", "card_played", "don_given", "event_activated"):
            over = turning = False
        if k == "turn_started":
            active = e["seat"]
        if k == "turn_started" or (k == "phase_started" and e["phase"] == "end"):
            turning = True
        elif k == "battle_ended":
            over = True
        elif k == "counter_used":
            countered[e["target"]] += e["power"]
        elif k == "don_given":
            don[e["don"]] = e["card"]
        elif k in ("don_taken_back", "don_returned"):
            for d in [e["don"]] if k == "don_taken_back" else e["dons"]:
                don.pop(d, None)
        elif k == "card_moved" and e["card"]:
            i = e["card"]["id"]
            if e["to"] in FIELD:
                seat[i], number[i] = e["seat"], e["card"]["number"]
                new.add(i)
                base.pop(i, None)
            elif e["from"] in FIELD:
                seat.pop(i, None)
    return out


def log_text(events: list[dict], names: dict[int, str], cards: dict[str, dict],
             seats: dict[int, str] = SEATS, board: dict | None = None) -> tuple[list[str], dict[int, str]]:
    """A browser log's lines for these events, and names plus those the events teach: a card keeps its name once shown.
    With the board before them, namesakes on the table carry their copy tags and an effect's change of power has a line."""
    known, lines = dict(names), []
    field = {i: name(cards, n) for i, n in board["number"].items()} if board else {}
    changes, gone = power_lines(events, board, cards) if board else {}, set()
    for at, e in enumerate(events):
        shown = [c for c in [e.get("card"), *(e.get("cards") or [])] if isinstance(c, dict) and c.get("number")]
        known.update({c["id"]: f"{name(cards, c['number'])} #{c['id']}" for c in shown})
        if board and e["kind"] in OPENERS:
            field, gone = {i: n for i, n in field.items() if i not in gone}, set()
        if board and e["kind"] == "card_moved" and e["card"] and e["from"] != e["to"]:
            i = e["card"]["id"]
            if e["to"] in FIELD:
                field = {**field, i: name(cards, e["card"]["number"])}
                gone = gone - {i}
            elif e["from"] in FIELD:
                gone = gone | {i}
        if at in changes:
            change, power = changes[at]
            label = event_card(e["card"], known, cards, field)
            lines.append(f"{label} {'gains' if change > 0 else 'loses'} {abs(change)} power ({power} now).")
            continue
        # The draw every turn opens with, and a card put back in the pile it was looked at in, say nothing new.
        if e["kind"] == "card_moved" and (e["reason"] == "draw" or e["from"] == e["to"]):
            continue
        line = event_text(e, known, cards, seats, field)
        lines += [line] if line else []
    return lines, known


def inspect_card(query: str, cards: dict[str, dict[str, Any]], visible: dict) -> str:
    key = query.strip().removeprefix("#").casefold()
    number = next((n for i, n in visible.items() if str(i) == key), None)
    if not number:
        number = next((n for n, c in cards.items() if key in (n.casefold(), c["name"].casefold())), None)
    if number not in cards:
        return "no such card in view or starter lists"
    card = cards[number]
    stats = [f"{k} {card[k]}" for k in ("cost", "power", "counter", "life") if card.get(k) is not None]
    title = " | ".join([number, card["name"], card["category"], *stats])
    return "\n".join(filter(None, [title, card.get("effect"), card.get("trigger")]))


ANSWER_FIELDS = {"order": ("order",), "pick_cards": ("cards",), "top_or_bottom": ("top", "bottom")}
CAPS = {"order": 24, "pick_cards": 256, "top_or_bottom": 256}


def move_args(data: dict) -> dict:
    """Only forward an index or a bounded card/effect answer. The engine decides legality."""
    if type(data.get("choice")) is int and "answer" not in data:
        return {"choice": data["choice"]}
    spec = data.get("answer")
    if isinstance(spec, dict) and "choice" not in data and isinstance(spec.get("do"), str):
        fields = ANSWER_FIELDS.get(spec["do"])
        if (fields and set(spec) == {"do", *fields}
                and all(isinstance(spec[k], list) and len(spec[k]) <= 128
                        and all(type(i) is int and i > 0 for i in spec[k]) for k in fields)):
            return {"answer": spec}
    raise ValueError("Choose a listed move or supply a card selection.")


def custom_answer(ask: dict, text: str) -> dict:
    fields = ANSWER_FIELDS[ask["kind"]]
    groups = text.split("/")
    if len(fields) != len(groups):
        raise ValueError("Separate the top and bottom lists with /.")
    answer = {"do": ask["kind"]}
    for key, group in zip(fields, groups):
        answer[key] = [int(word.removeprefix("#")) for word in group.split()]
    return move_args({"answer": answer})["answer"]


def read_choice(ask: dict, cards: dict, visible: dict, screen: str, view: dict) -> int | dict | None:
    choices = {str(c["n"]): c["n"] for c in ask["choices"]}
    while True:
        try:
            raw = input("choose> ").strip()
        except EOFError:
            return None
        if raw in choices:
            return choices[raw]
        if (raw == "a" or raw.startswith("a ")) and ask["kind"] in ANSWER_FIELDS:
            try:
                return custom_answer(ask, raw[1:])
            except ValueError as exc:
                print(exc)
                continue
        if raw == "q":
            return None
        if raw == "v":
            print(screen)
        elif raw == "p":
            skip = {"main": "end_turn", "block": "no_block", "counter": "no_counter"}.get(ask["kind"])
            for choice in ask["choices"]:
                if choice["do"] == skip:
                    return choice["n"]
            print("Cannot pass this decision. Choose a listed number.")
        elif raw == "trash":
            for side, label in (("you", "Your trash"), ("opponent", "Opponent trash")):
                pile = [f"#{c['id']} {name(cards, c['number'])}" for c in view[side]["trash"]]
                print(label + ": " + (", ".join(pile) or "empty"))
        elif raw.startswith("t "):
            print(inspect_card(raw[2:], cards, visible))
        else:
            print(f"Choose 0..{len(choices) - 1}, v for the table, t ID for card text or q to quit.")


def play(proc, args):
    ids = itertools.count(1)

    def request(op, **params):
        return call(proc, ids, op, **params)

    opponent = "ST-02" if args.deck == "ST-01" else "ST-01"
    decks = [args.deck, opponent]
    cards = {c["number"]: c for d in decks for c in request("cards", deck=d)["cards"]}
    start = request("start", decks=decks, seats=["human", "ai"], seed=args.seed,
                    first={"you": YOU, "ai": AI_SEAT, "roll": None}[args.first])
    game = start["game"]
    print(f"Grandline: you play {args.deck} (seat 1) against the AI playing {opponent}; seed {args.seed}")
    print("Choose by number | t ID card details | v redisplay | trash shows both piles | q quit")
    print("p ends your main phase, declines a block or stops countering.")
    seen = 0
    while True:
        ask = request("decision", game=game, seat=YOU)
        if ask["kind"] == "waiting":
            print("Opponent is thinking...", flush=True)
            request("ai", game=game, repeat=True, level=args.level)
            continue
        view = request("view", game=game, seat=YOU)
        visible = visible_numbers(view, ask)
        names = {i: f"#{i} {name(cards, n)}" for i, n in visible.items()}
        news = request("events", game=game, seat=YOU, since=seen)
        seen = news["seq"]
        for event in news["events"]:
            line = event_text(event, names, cards)
            if line:
                print(line)
        if ask["kind"] == "game_over":
            result = ask["result"]
            outcome = "Draw" if result["draw"] else "You win" if result["winner"] == YOU else "Opponent wins"
            print(f"Game over: {outcome} ({result['reason']}, turn {view['turn']})")
            return
        lines = [table_text(view, cards), decision_text(ask, cards)]
        lines += [f"  {c['n']:>2}. {choice_text(c, names, cards, ask)}" for c in ask["choices"]]
        if ask["kind"] in CAPS and len(ask["choices"]) >= CAPS[ask["kind"]]:
            for item in ask.get("options", ask.get("cards", [])):
                lines.append(f"  #{item['id']} {name(cards, item.get('number'))}")
            hint = "top IDs / bottom IDs" if ask["kind"] == "top_or_bottom" else "IDs in order"
            lines.append(f"Other legal answers: a {hint} (space-separated)")
        screen = "\n".join(lines)
        print(screen)
        while True:
            pick = read_choice(ask, cards, visible, screen, view)
            if pick is None:
                print("Match ended early.")
                return
            args_for_move = {"answer": pick} if isinstance(pick, dict) else {"choice": pick}
            if isinstance(pick, dict) and not request("try", game=game, seat=YOU, decision=ask["decision"],
                                                      **args_for_move)["accepted"]:
                print("That selection is not legal. Try again.")
                continue
            request("act", game=game, seat=YOU, decision=ask["decision"], **args_for_move)
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", nargs="?", type=int, default=random.SystemRandom().randrange(1, 100000))
    parser.add_argument("--deck", choices=("ST-01", "ST-02"), default="ST-01")
    parser.add_argument("--first", choices=("you", "ai", "roll"), default="you")
    parser.add_argument("--level", choices=("full", "fast"), default="full")
    args = parser.parse_args()
    print("Loading Grandline...", flush=True)
    try:
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as log:
            try:
                with open_server(log) as proc:
                    play(proc, args)
                if proc.returncode:
                    raise RuntimeError(f"engine exited with status {proc.returncode}")
            except (OSError, RuntimeError):
                log.seek(0)
                print(log.read(), file=sys.stderr)
                raise
    except KeyboardInterrupt:
        print("\nMatch interrupted.")
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"Engine error: {error}\n")


if __name__ == "__main__":
    main()
