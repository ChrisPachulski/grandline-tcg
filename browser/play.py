"""Play Grandline against the AI over the JSON-lines protocol. See play.py --help."""

###############
# Imports and constants
###############

import argparse
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from typing import Any

if __package__:
    from . import roster_store
else:
    import roster_store

SERVE = roster_store.ACTIVE / "engine" / "serve.py"
YOU, AI_SEAT = 1, 2
QUIET_EVENTS = ("effect_ended", "battle_step", "battle_ended", "game_over")  # shown to clients that animate, not worth a line here


###############
# Protocol
###############


def open_server(log) -> subprocess.Popen:
    """Start a local engine without the development self-tests or a permanent log."""
    return subprocess.Popen([sys.executable, "-B", str(SERVE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=log, env={**os.environ, "GRANDLINE_SKIP_CHECKS": "1"},
                            text=True, encoding="utf-8", bufsize=1)


def call(proc: subprocess.Popen, ids: Iterator[int], op: str, **params: object) -> dict:
    """One request out, its result back (RuntimeError on a protocol error)."""
    rid = next(ids)
    proc.stdin.write(json.dumps({"id": rid, "op": op, **params}) + "\n")
    proc.stdin.flush()
    rep = json.loads(proc.stdout.readline() or "null")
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
    return f"Modes {c['modes']}" if do == "pick_modes" else json.dumps(c)


def event_text(e: dict, names: dict[Any, str], cards: dict[str, dict]) -> str | None:
    """One event as a line, or None for a quiet one."""
    k, who = e["kind"], f"seat {e.get('seat')}"
    card = e.get("card")
    label = name(cards, card["number"]) if isinstance(card, dict) else names.get(card, f"#{card}")
    if k in QUIET_EVENTS or (k == "card_moved" and e["reason"] in ("life_setup", "mulligan", "deal")):
        return None
    if k == "game_started":
        return None
    if k == "mulligan":
        return f"{who} " + ("redrew" if e["redraw"] else "kept") + " the opening hand"
    if k == "phase_started" and e["phase"] != "main":
        return None
    if k == "card_moved":
        return f"{who}: {label if card else 'a card'} {e['from']} -> {e['to']} ({e['reason']})"
    if k in ("card_played", "event_activated", "trigger_activated", "knocked_out", "counter_used"):
        return f"{who}: {k.replace('_', ' ')} {label}"
    if k == "attack_declared":
        return f"{who}: {names.get(e['attacker'], e['attacker'])} attacks {names.get(e['target'], e['target'])}"
    if k == "battle_result":
        won = "wins" if e["attacker_won"] else "loses"
        return f"battle: {e['attacker_power']} against {e['target_power']}, attacker {won}"
    if k == "life_lost":
        return f"{who}: loses a Life card, {e['life_count']} left"
    if k == "effect_started":
        return f"effect: {label if card else 'a card'}: {e['text']}"
    if k in ("turn_started", "phase_started"):
        return f"--- {k.replace('_', ' ')}: {e.get('phase', e.get('turn'))} (seat {e['seat']})"
    if k in ("card_rested", "card_set_active", "don_given", "don_taken_back", "power_changed"):
        return f"{label}: {k.replace('_', ' ')}" + (f" to {e['power']}" if "power" in e else "")
    if k == "block_declared":
        return f"{who}: blocks with {names.get(e['blocker'], e['blocker'])}"
    return f"{k.replace('_', ' ')}: " + ", ".join(f"{a}={b}" for a, b in e.items() if a not in ("kind", "seq"))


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
