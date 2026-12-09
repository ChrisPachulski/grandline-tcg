"""Plain terminal client over serve.py's JSON-lines protocol: you play ST-01 as seat 1 against the AI playing ST-02.
Prints your view of the table, what happened since your last decision, and your numbered choices; type a number to
choose, v to show the table again, t ID for a card's text, q to quit. Usage: play.py [seed].
"""

###############
# Imports and constants
###############

import itertools
import json
import random
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

SERVE = Path(__file__).resolve().parent / "serve.py"
SEED = int(sys.argv[1]) if len(sys.argv) > 1 else random.SystemRandom().randrange(1, 100000)
YOU, AI_SEAT = 1, 2
QUIET_EVENTS = ("effect_ended", "battle_step")  # shown to clients that animate, not worth a line here


###############
# Protocol
###############


def open_server() -> subprocess.Popen:
    """serve.py as a child process; its stderr goes to a temp log."""
    log = Path(tempfile.mkstemp(prefix="play-serve-", suffix=".log")[1])
    return subprocess.Popen([sys.executable, str(SERVE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=log.open("w", encoding="utf-8"), text=True, bufsize=1)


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


def id_names(view: dict, cards: dict[str, dict]) -> dict[int, str]:
    """Public id -> name for every card the view shows."""
    out = {}
    for side in ("you", "opponent"):
        s = view[side]
        shown = [s["leader"]] + s["character_area"] + s["stage_area"] + s["trash"] + s["resolving"]
        out.update({c["id"]: name(cards, c["number"]) for c in shown + (s["hand"] or [])})
        out.update({c["id"]: name(cards, c["number"]) for c in s["life"] if c["face_up"]})
    return out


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
    lines += [f"  Hand: #{c['id']} {name(cards, c['number'])} (cost {c['cost']}, counter {c['counter']})"
              for c in s["hand"] or []]
    return lines


def table_text(view: dict, cards: dict[str, dict]) -> str:
    """The whole table as the human seat sees it."""
    battle = view["battle"]
    head = f"=== turn {view['turn']}, seat {view['active_seat']} to play, {view['phase']} phase"
    head += f", battle: #{battle['attacker']} attacks #{battle['target']} ({battle['step']})" if battle else ""
    return "\n".join([head + " ==="] + side_text(view["opponent"], cards, "Opponent")
                     + side_text(view["you"], cards, "You"))


def choice_text(c: dict, names: dict[int, str], cards: dict[str, dict], ask: dict) -> str:
    """One numbered choice in words."""
    do = c["do"]

    def of(key: str) -> str:
        """Name of the card id under key in this choice."""
        cid = c.get(key)
        return names.get(cid, f"#{cid}") if isinstance(cid, int) else f"#{cid}"

    options = {o["id"]: name(cards, o["number"]) for o in ask.get("options", []) + ask.get("cards", [])}

    def listed(key: str) -> str:
        """Comma-separated names for an id list in this choice."""
        return ", ".join(options.get(i, names.get(i, f"#{i}")) for i in c[key]) or "none"
    words = {"keep_hand": "Keep this hand", "redraw_hand": "Redraw your hand (mulligan)", "go_first": "Go first",
             "go_second": "Go second", "end_turn": "End your turn", "no_block": "Do not block",
             "no_counter": "No more counters", "yes": "Yes", "no": "No", "use_trigger": "Use the [Trigger]",
             "skip_trigger": "Do not use the [Trigger]"}
    if do in words:
        return words[do]
    if do == "play_card":
        return f"Play {name(cards, c['number'])} (cost {c['cost']})"
    if do == "give_don":
        return f"Give 1 DON!! to {of('card')}"
    if do == "activate_effect":
        return f"Activate {name(cards, c['number'])}: {c['text']}"
    if do == "attack":
        return f"Attack {of('target')} with {of('card')}"
    if do == "block":
        return f"Block with {of('card')}"
    if do == "counter":
        aim = f" to {of('target')}" if "target" in c else ""
        return f"Counter with {name(cards, c['number'])}" + (f" (+{c['counter']}){aim}" if c["counter"] else aim)
    if do == "pick_cards":
        return f"Pick: {listed('cards')}"
    if do == "top_or_bottom":
        return f"Top: {listed('top')}; bottom: {listed('bottom')}"
    if do == "order":
        return f"Order: {c['order']}"
    if do == "pick_number":
        return f"Number {c['value']}"
    return f"Modes {c['modes']}" if do == "pick_modes" else json.dumps(c)


def event_text(e: dict, names: dict[int, str], cards: dict[str, dict]) -> str | None:
    """One event as a line, or None for a quiet one."""
    k, who = e["kind"], f"seat {e.get('seat')}"
    card = e.get("card")
    label = name(cards, card["number"]) if isinstance(card, dict) else (names.get(card, f"#{card}") if isinstance(card, int) else f"#{card}")
    if k in QUIET_EVENTS:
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
    if k == "game_over":
        return f"GAME OVER: winner seat {e['winner']} ({e['reason']})"
    return f"{k.replace('_', ' ')}: " + ", ".join(f"{a}={b}" for a, b in e.items() if a not in ("kind", "seq"))


def read_choice(ask: dict, cards: dict[str, dict], show: Callable[[], None]) -> int | None:
    """The number the human types (None on q or end of input); v reprints the table, t ID shows a card's text."""
    while True:
        try:
            raw = input("choose> ").strip()
        except EOFError:
            return None
        if raw == "q":
            return None
        if raw == "v":
            show()
        elif raw.startswith("t "):
            num = next((n for n, c in cards.items() if raw[2:].strip() in (n, c["name"])), None)
            print(json.dumps(cards.get(num, {}).get("effect"), ensure_ascii=False) if num else "no such card")
        elif raw.isdigit() and int(raw) < len(ask["choices"]):
            return int(raw)
        else:
            print(f"type 0..{len(ask['choices']) - 1}, v, t NUMBER or q")


###############
# Start a game, check the first screen hides the AI's hand, then play until the game ends or input does
###############

PROC = open_server()
IDS = itertools.count(1)
call(PROC, IDS, "hello")
CARDS = {c["number"]: c for d in ("ST-01", "ST-02") for c in call(PROC, IDS, "cards", deck=d)["cards"]}
GAME = call(PROC, IDS, "start", decks=["ST-01", "ST-02"], seats=["human", "ai"], seed=SEED)["game"]
print(f"Grandline: you play ST-01 (seat {YOU}) against the AI playing ST-02; seed {SEED}")
FIRST_VIEW = call(PROC, IDS, "view", game=GAME, seat=YOU)
FIRST_TEXT = table_text(FIRST_VIEW, CARDS)
assert FIRST_VIEW["opponent"]["hand"] is None and "Hand: #" in FIRST_TEXT and FIRST_TEXT.count("Hand: #") == len(
    FIRST_VIEW["you"]["hand"]), "the AI's hand stays a count"
SEEN = 0
while True:
    ASK = call(PROC, IDS, "decision", game=GAME, seat=YOU)
    if ASK["kind"] == "waiting":
        call(PROC, IDS, "ai", game=GAME, repeat=True)
        continue
    VIEW = call(PROC, IDS, "view", game=GAME, seat=YOU)
    NAMES = id_names(VIEW, CARDS)
    NEWS = call(PROC, IDS, "events", game=GAME, seat=YOU, since=SEEN)
    SEEN = NEWS["seq"]
    for LINE in filter(None, (event_text(e, NAMES, CARDS) for e in NEWS["events"])):
        print(LINE)
    if ASK["kind"] == "game_over":
        print(f"Game over: winner seat {ASK['result']['winner']} ({ASK['result']['reason']})")
        break
    print(table_text(VIEW, CARDS))
    print(f"Your decision: {ASK['kind']}" + (f" ({ASK['purpose']}): {ASK['text']}" if ASK.get("purpose") else ""))
    for C in ASK["choices"]:
        print(f"  {C['n']:>2}. {choice_text(C, NAMES, CARDS, ASK)}")
    PICK = read_choice(ASK, CARDS, lambda: print(table_text(call(PROC, IDS, "view", game=GAME, seat=YOU), CARDS)))
    if PICK is None:
        print("no more input: the game is left unfinished")
        break
    call(PROC, IDS, "act", game=GAME, seat=YOU, choice=PICK, decision=ASK["decision"])
PROC.stdin.close()
print(f"play: serve.py exited {PROC.wait(timeout=60)}")
