"""Hidden-information check by paired games: no seat may learn anything about a card it has not seen.

Each game is played once on serve.py's request path with random legal answers, and everything either seat can ask for is
kept: its decision, its view, its events, the reply to its own answer, and the error texts of requests it may send at
the wrong time. Then, for one seat (the viewer) and a cut step T, a second game is played with the same decks and the same
answers up to T, but: under another shuffle seed; with every card the viewer has not seen by step T in a different hidden
place (the other hand, both decks, face-down Life); each deck shuffle coming out in another order; the other seat using
its second copy of a card for its first; the other seat putting cards away in another order, or another card of its hand,
where the viewer cannot see which is which, cards it has seen before included (other_order, other_pick); and a few of the
other seat's unseen cards replaced by other cards. The rules entitle the viewer to nothing that tells these two games apart, so
every line it receives up to T must be the same byte for byte: contents, counts, sizes, ordering, ids and error texts,
and each of its own answers must have the same number in its list of choices. Any difference is a leak.

`asked` plays pairs of decks full of the cards whose questions hang on a hidden card: a cost or a pick only certain cards
in hand can meet, cards placed in an order, a blind pick (asked_pools). `orders` plays decks that show cards and then move
them where only their owner can follow: Life turned up and reordered, a hand revealed and put into the deck
(order_decks). Half of its second games differ from the first in nothing but such a private move.

`boards` plays a few set boards whose cards random decks seldom bring together (BOARDS): each is played through
several times with nothing changed but one private choice of the other seat, and every line the viewer gets must be the
same. A board also names the cards the viewer is entitled to be told, so hiding too much fails too.

`host` plays the same pairs through browser/rooms.py, the table a friend's browser talks to: private tables,
matchmaking, and matches begun by a rematch. The second game tells the host another deck list for the rival. In
matchmaking either player also concedes every few answers, and what both are then sent is compared; the room is put
back as it was afterwards. `solo` plays them through browser/gui.py's Table, a person against the computer: there the
second game also names another deck list for the computer, and the viewer is the person. Every few answers the table
also gives the answer a browser gets when a restarted game restores the match (restored_line). At decisions of the
player's and of the computer's the player also gives the match up, on a copy of the table (solo_conceded_lines): what a
refused concession, an accepted one, late requests after it and its restored save send is compared. A conceded match
is over, so it may send what any finished one does (solo_line) and nothing more.

The solo games of odd seeds are Bot Matches in which the player takes moves back (BACKS): one, later a few in a row, later
all of them, back to the first question. The table then plays its own record again in a new game of the engine (solo_back)
and every reply to it is compared like any other. What the player saw on a line it left it has seen, so those cards stay
the same in both games.

A hand picked from blind must be offered in an order that does not tell where its cards came from: the same whatever
order they came to the hand in, and another under another seed (blind_faults).

What the viewer "has seen" is decided here from the engine's own state and raw events, not from serve.py's masking.

The viewer sees what the other seat does, and some answers are allowed only with certain cards in hand. A second game in
which the other seat cannot give its answer is drawn again (counterpart); the summary counts these.

What a pair still shares, so a leak of it would not show: the cards the viewer has seen; its own deck list; what the
card ids are shuffled from (id_seed, which says nothing about a card); the players' names; and in the room and solo
layers the engine's game number. The room code, seat keys and table token are drawn from a fixed source, the same for
both games, and compared. Not compared at all: how
long anything takes, the text of an engine crash, requests other than the ones observe() sends, the HTTP layer, the
profile and store requests of a private host, and the replay of a save (test_table.py checks it; here only its answer).

GRANDLINE_SERVE_CMD="engine-rs/target/release/grandline-engine serve" points the check at another server of the
protocol: every line compared is then that server's. This check still moves the hidden cards about in serve.py's game,
which plays along, and hands the other server the game each time it has (mirrored); it also fails when the two servers
answer anything differently. A reply to an answer during which this check gave a deck another order is serve.py's own:
the other server shuffled for itself.

Usage: check_leaks.py [first seed=1] [games=40] [pairs per game=4] [engine|asked|orders|boards|host|solo|all=all]
(boards takes no seeds: it is always played whole)
Exit code 1 on any difference. The summary lists the decision kinds and event kinds the compared lines reached.
"""

###############
# Imports and constants
###############

import base64
import contextlib
import copy
import importlib
import io
import itertools
import json
import os
import pickle
import random
import secrets
import shlex
import subprocess
import sys
import tempfile
import time
import types
from collections import Counter
from collections.abc import Callable
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
ROOT = ENGINE_DIR.parent
sys.path.insert(0, str(ENGINE_DIR))
SKIP_BEFORE = os.environ.get("GRANDLINE_SKIP_CHECKS")
os.environ["GRANDLINE_SKIP_CHECKS"] = "1"   # this check drives the engine; the engine's own self-checks run elsewhere
REAL_STDIN = sys.stdin
sys.stdin = io.StringIO("")                 # serve.py serves stdin when it is loaded: give it nothing to serve
with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
    import serve
    from engine2 import core, game, scenario
sys.stdin = REAL_STDIN
if SKIP_BEFORE is None:
    del os.environ["GRANDLINE_SKIP_CHECKS"]
else:
    os.environ["GRANDLINE_SKIP_CHECKS"] = SKIP_BEFORE

ARGS = sys.argv[1:]
FIRST_SEED = int(ARGS[0]) if len(ARGS) > 0 else 1
GAMES = int(ARGS[1]) if len(ARGS) > 1 else 40
PAIRS = int(ARGS[2]) if len(ARGS) > 2 else 4
LAYER = ARGS[3] if len(ARGS) > 3 else "all"
STEP_CAP = 500                               # answers before a first game stops (most end sooner)
SEED_BASE = 7_000_000_000                    # game seeds are far from every id, count and step number on the wire
OTHER_SEED = 3_000_000_000_000_000           # added for the second game of a pair (still a number a browser holds)
ASKED_SHIFT = 700_054                        # game seeds of the asked layer, apart from the engine layer's; seed 6 of it
                                             # is a pair in which a [Trigger] asks for a card one hand holds and one does not
ORDERS_SHIFT = 800_000                       # game seeds of the orders layer
# Its first seeds, so that a short run plays them: a Life reorder with a face-down card both players know, a known card
# of the hand put into the deck, and cards of the trash placed in an order. A seed not listed is itself.
ORDERS_FIRST = {1: 79, 2: 34, 3: 8}
CONCEDE_EVERY = 6                            # a solo match is given up at each side's first decision, then at every sixth
REDRAWS = 4                                  # other arrangements tried when the other seat's answer needs its cards
# A Bot Match's take-backs: after so many more answers of the player's (from, to), so many moves in a row (the last: to the
# first question).
BACKS = ((3, 5, 1), (3, 5, 3), (4, 6, STEP_CAP))
# The areas every seat may see, written here on purpose and not read from serve.py.
OPEN_AREAS = ("trash", "leader", "characters", "stage", "cost_area", "don_deck", "resolving", "attached")
CARD_KEYS = ("iid", "target", "don")         # engine action fields holding one card
LIST_KEYS = ("targets", "ids", "top", "bottom")
TAKE_BACK = {"kind": "take_back"}            # stands among a first game's answers; the engine has no such action
FORMATS = json.loads((ROOT / "browser" / "web" / "formats.json").read_text(encoding="utf-8"))["decks"]
PROTOCOL = (ENGINE_DIR / "PROTOCOL.md").read_text(encoding="utf-8")
FIRSTS = (1, 2, None)
# Effect steps that touch hidden cards: the rarer ones, which random decks seldom bring together, and the common ones.
RARE_OPS = frozenset(("choose_hidden", "reveal_hand", "shuffle", "life_face", "reveal", "activate_trigger", "damage",
                      "redirect_attack", "play_event", "add_replacement", "replaces", "deck", "mode", "number"))
COMMON_OPS = frozenset(("look", "to_life", "life_to_hand", "life_trash", "bounce", "mill", "may", "to_deck", "discard",
                        "to_hand", "deck_top", "looked", "life", "hand"))
# The boards layer. "c" is played, then the version's card "then" when it has one, and each question is answered: an order
# as the version says (names, first to last), a yes_no with its "yes", a choice of cards with its "pick" or else as many
# as may be. Nobody but the seat that chose may tell the versions apart. known: the seat 1 cards seat 2 has seen. told: the cards seat 2 must hear named when they move.
FILL: dict = {"leader": "ST02-001", "life": ["OP01-010"] * 4, "don": {"active": 6}, "hand": ["OP01-010"] * 4,
              "deck": ["OP01-010"] * 9}


def sweep_board(middle: dict) -> dict:
    """OP05-058 against three Characters: seat 2 puts them at the bottom of its deck in an order of its own."""
    foe = [{"num": "OP01-012", "as": "A"}, {"as": "B", **middle}, {"num": "OP01-036", "as": "C"}]
    return {"1": {**FILL, "leader": "ST01-001", "don": {"active": 9}, "hand": [{"num": "OP05-058", "as": "c"}, "OP01-010"]},
            "2": {**FILL, "characters": foe}}


def orders_of(extra: dict) -> list[dict]:
    """Every order of the three cards of a sweep_board."""
    return [{"order": order, **extra} for order in itertools.permutations("ABC")]


HAND_BOARD = {"1": {**FILL, "leader": "ST01-001", "hand": [{"num": "OP01-011", "as": "c"}, {"num": "OP01-012", "as": "A"},
                                                            {"num": "OP01-012", "as": "B"}, "OP01-036"],
                    "deck": [{"num": "OP01-018", "as": "D"}] + ["OP01-010"] * 8}, "2": FILL}
BOARDS: tuple[dict, ...] = (
    {"name": "cards put into a deck, one with a given DON!!", "viewer": 1, "players": sweep_board({"num": "OP01-023", "don": 1}),
     "versions": orders_of({}), "asks": "order", "told": ("OP01-012", "OP01-023", "OP01-036")},
    *({"name": f"cards put into a deck, {number} {'saves itself' if yes else 'may save itself and does not'}", "viewer": 1,
       "players": sweep_board({"num": number}), "versions": orders_of({"yes": yes}), "asks": "yes_no",
       "told": ("OP01-012", "OP01-036") + (() if yes else (number,))}
      for number in ("OP10-037", "OP12-070") for yes in (True, False)),
    {"name": "one of two known copies put away and a known card drawn, then the other copy played", "viewer": 2,
     "players": HAND_BOARD, "known": ("A", "B", "D"),
     "versions": [{"pick": "A", "then": "B"}, {"pick": "B", "then": "A"}], "asks": "choose", "told": ("OP01-018",)})
HOST: dict = {}   # what a run keeps: the host layer's one table and engine, and the card pools of the secret decks


###############
# The wire: one request line in, one reply line out, through serve.py's own reply() (or another server's)
###############


OTHER_CMD = shlex.split(os.environ.get("GRANDLINE_SERVE_CMD", ""))
# touched: the state of the game this check changed in serve.py since the other server last had it
MIRROR: dict = {"proc": None, "touched": None, "asked": 0, "loads": 0, "own": 0, "differ": []}


def other_line(line: str) -> str:
    """One request line to the other server, its reply line back."""
    if MIRROR["proc"] is None:
        MIRROR["proc"] = subprocess.Popen(OTHER_CMD, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                          env={**os.environ, "GRANDLINE_TEST_LOAD": "1"})
    proc = MIRROR["proc"]
    proc.stdin.write(line + "\n")
    proc.stdin.flush()
    return proc.stdout.readline().rstrip("\n")


def hand_over(g: dict) -> None:
    """Give the other server the game as serve.py has it."""
    put = {"id": g["id"], "state": g["state"], "seats": [g["seats"][1], g["seats"][2]], "seed": g["seed"],
           "ids": [list(g["ids"][seat].items()) for seat in (1, 2)], "pool": [g["id_pool"].get(seat, []) for seat in (1, 2)],
           "dropped": [g["dropped"][1], g["dropped"][2]], "known": [sorted(g["known"][seat]) for seat in (1, 2)],
           "events": [[e["seq"], e[1], e[2]] for e in g["events"]], "seq": g["seq"], "step": g["step"], "truth": g["truth"]}
    assert json.loads(other_line(json.dumps({"op": "_load", "put": put})))["ok"], "the other server took no game"
    MIRROR.update(touched=None, loads=MIRROR["loads"] + 1)


def answered(server: dict, line: str) -> dict:
    """The reply to one request line: serve.py's, or the other server's when one is named."""
    if not OTHER_CMD:
        return serve.reply(server, line)
    req = json.loads(line)
    g = server["games"].get(req.get("game"))
    if g and MIRROR["touched"] is g["state"]:
        hand_over(g)
    if req.get("op") == "start":
        other_line(json.dumps({"op": "_load", "next": server["next"]}))
    ours = serve.reply(server, line)
    MIRROR["asked"] += 1
    if g and MIRROR["touched"] is g["state"]:   # this check gave a deck another order inside this answer
        MIRROR["own"] += 1
        return ours
    if req.get("op") == "start" and ours["ok"]:
        req["seed"] = ours["result"]["seed"]
    theirs, want = other_line(json.dumps(req)), json.dumps(ours, separators=(",", ":"))
    if theirs != want and len(MIRROR["differ"]) < 5:
        at = next((i for i, (a, b) in enumerate(zip(want, theirs)) if a != b), min(len(want), len(theirs)))
        MIRROR["differ"].append(f"{line[:200]}\n    serve.py: ...{want[max(0, at - 100):at + 200]}\n"
                                f"    other:    ...{theirs[max(0, at - 100):at + 200]}")
    return json.loads(theirs)


def wire(server: dict, op: str, **params: object) -> str:
    """The reply line serve.py writes for one request line."""
    return json.dumps(answered(server, json.dumps({"id": 0, "op": op, **params})), separators=(",", ":"))


def result(line: str) -> dict:
    """The result of a reply line that must have succeeded."""
    rep = json.loads(line)
    assert rep["ok"], rep
    return rep["result"]


###############
# Decks
###############


def expand(deck: dict) -> dict:
    """A deck as leader and 50 single numbers, so the place of a number in the list is the place of a physical card."""
    return {"leader": deck["leader"], "cards": [n for row in deck["cards"] for n in ([row[0]] * row[1])]}


def random_deck(rng: random.Random, catalog: list[dict]) -> dict:
    """A random 50-card deck in one Leader's colours, drawn from every card the engine knows."""
    leaders = [c for c in catalog if c["category"] == "leader" and not c["banned"]]
    for _ in range(40):
        leader = rng.choice(leaders)
        pool = [c["number"] for c in catalog if c["category"] != "leader" and not c["banned"]
                and set(c["colors"]) <= set(leader["colors"])]
        if len(pool) >= 15:
            picks = rng.sample(pool, 13)
            return {"leader": leader["number"], "cards": [n for n in picks[:12] for _ in range(4)] + [picks[12]] * 2}
    return expand(FORMATS[0])


def spec_ops(node: object) -> set[str]:
    """Every effect step name in a card's effect record, with the areas it reads and whether it replaces something."""
    if isinstance(node, list):
        return set().union(*(spec_ops(x) for x in node)) if node else set()
    if not isinstance(node, dict):
        return set()
    own = {str(node[k]) for k in ("op", "zone") if isinstance(node.get(k), str)} | ({"replaces"} & set(node))
    return own.union(*(spec_ops(v) for v in node.values()))


def secret_pools(catalog: list[dict]) -> tuple[list[str], list[str], list[str]]:
    """Cards whose effects touch hidden cards in the rarer ways, those that do in the common ways, and such Leaders."""
    rare, common, leaders = [], [], []
    for card in catalog:
        ops = spec_ops(core.SPECS.get(card["number"]) or {})
        if card["category"] == "leader":
            leaders += [card["number"]] if ops & (RARE_OPS | COMMON_OPS) else []
        elif ops & RARE_OPS:
            rare.append(card["number"])
        elif ops & COMMON_OPS:
            common.append(card["number"])
    return rare, common, leaders


def secret_deck(rng: random.Random, pools: tuple[list[str], list[str], list[str]]) -> dict:
    """A deck of cards that look at, reveal, pick from, reorder and shuffle hidden cards: colours do not bind it."""
    rare, common, leaders = pools
    picks = rng.sample(rare, 7) + rng.sample(common, 6)
    rng.shuffle(picks)
    return {"leader": rng.choice(leaders), "cards": [n for n in picks[:12] for _ in range(4)] + [picks[12]] * 2}


def hidden_choice(node: object, op: str = "") -> bool:
    """True when an effect record holds a step whose question hangs on a hidden card: a blind pick, cards placed in an
    order, or a selector over a hand or a deck that reads the card itself."""
    if isinstance(node, list):
        return any(hidden_choice(x, op) for x in node)
    if not isinstance(node, dict):
        return False
    op = str(node.get("op") or op)
    if op == "choose_hidden" or node.get("order") or (op == "discard" and node.get("chooser") == "you"):
        return True
    keys = set(node) - set(core.UNCONDITIONED) - {"ref", "op"}
    if node.get("zone") in ("hand", "looked") and keys and op in ("trash", "play", "to_life", "to_deck", "reveal"):
        return True
    return any(hidden_choice(v, op) for v in node.values())


def asked_pools(catalog: list[dict]) -> tuple[list[str], list[str], list[str]]:
    """Cards with such a step (hidden_choice), those among them whose [Trigger] starts another of their own abilities
    with such a cost (few, so every deck gets one), and the Leaders."""
    cards = {c["number"]: (core.SPECS.get(c["number"]) or {}).get("abilities") or [] for c in catalog
             if c["category"] != "leader"}
    cards = {n: abilities for n, abilities in cards.items() if hidden_choice(abilities)}
    own = [n for n, abilities in cards.items() if '"activate_self"' in json.dumps(abilities)
           and any(hidden_choice(a.get("cost")) for a in abilities)]
    return list(cards), own, [c["number"] for c in catalog if c["category"] == "leader"]


def asked_decks(seed: int, catalog: list[dict]) -> list[dict]:
    """Two decks of such cards each: colours do not bind them."""
    if "asked" not in HOST:
        HOST["asked"] = asked_pools(catalog)
    rng, (cards, own, leaders) = random.Random(f"check-leaks-asked:{seed % 100_000}"), HOST["asked"]
    out = []
    for _ in range(2):
        # a few cards with a [Trigger] beside it: some hands then hold what such a cost asks for, and some do not
        with_trigger = [n for n in cards if n not in own and core.abilities(n, "trigger")]
        picks = [rng.choice(own), *rng.sample(with_trigger, 3)]
        picks += rng.sample([n for n in cards if n not in own and n not in picks], 9)
        out.append({"leader": rng.choice(leaders), "cards": [n for n in picks[:12] for _ in range(4)] + [picks[12]] * 2})
    return out


def order_decks(seed: int, catalog: list[dict]) -> list[dict]:
    """Two decks of cards that turn Life cards over, reorder Life, reveal cards of the hand, or put cards of the hand or
    of the trash into the deck: colours do not bind them. Odd seeds are about Life, even ones about the hand."""
    if "orders" not in HOST:
        kinds: dict[str, list[str]] = {"life": [], "up": [], "down": [], "show": [], "away": [], "back": []}
        for number in (c["number"] for c in catalog if c["category"] != "leader" and (c["cost"] or 0) <= 6):
            # an ability that asks for one Leader would seldom run: no Leader is chosen to fit
            steps = steps_in([a for a in (core.SPECS.get(number) or {}).get("abilities") or []
                              if not any(x["op"] == "leader" for x in a.get("conditions") or [])])
            for kind, found in {
                    "life": any(x["op"] == "to_life" and x.get("order") for x in steps),
                    "up": any(x["op"] == "life_face" and x["face_up"] for x in steps),
                    "down": any(x["op"] == "life_face" and not x["face_up"] for x in steps),
                    "show": any(x["op"] == "reveal" and x.get("zone") == "hand" for x in steps),
                    "away": any(x["op"] == "to_deck" and x.get("target", {}).get("zone") == "hand" for x in steps),
                    "back": any(x["op"] == "to_deck" and x.get("target", {}).get("zone") == "trash"
                                for x in steps)}.items():
                kinds[kind] += [number] if found else []
        HOST["orders"] = kinds
    rng, kinds = random.Random(f"check-leaks-orders:{seed}"), HOST["orders"]
    leaders = [c["number"] for c in catalog if c["category"] == "leader"]
    out = []
    for _ in range(2):
        picks: list[str] = []
        for kind, count in (("life", 4), ("up", 4), ("down", 3), ("back", 2)) if seed % 2 else (
                ("show", 4), ("away", 6), ("back", 3)):
            picks += rng.sample([n for n in kinds[kind] if n not in picks], count)
        out.append({"leader": rng.choice(leaders), "cards": [n for n in picks[:12] for _ in range(4)] + [picks[12]] * 2})
    return out


def steps_in(node: object) -> list[dict]:
    """Every effect step anywhere in an effect record."""
    if isinstance(node, dict):
        return ([node] if "op" in node else []) + [x for v in node.values() for x in steps_in(v)]
    return [x for v in node for x in steps_in(v)] if isinstance(node, list) else []


def decks_for(seed: int, catalog: list[dict]) -> list[dict]:
    """The two decks of a seed: random ones across the whole card pool, decks of the effects that touch hidden cards
    most, or built decks from the browser's format list."""
    rng = random.Random(f"check-leaks-decks:{seed}")
    if seed % 3 == 0:
        return [random_deck(rng, catalog), random_deck(rng, catalog)]
    if seed % 3 == 1:
        if "pools" not in HOST:
            HOST["pools"] = secret_pools(catalog)
        return [secret_deck(rng, HOST["pools"]), secret_deck(rng, HOST["pools"])]
    return [expand(rng.choice(FORMATS)), expand(rng.choice(FORMATS))]


###############
# What a seat has seen, from the engine's own state and raw events
###############


# the game state under watch, and what to do with its events, its deck shuffles and the order of its blind picks
# made: the orders those came out in, one after another
WATCH: dict = {"state": None, "events": [], "shuffle": None, "blind": None, "made": []}


def watch(state: dict | None, events: list[dict], shuffle: Callable[[list[dict]], list[dict]] | None,
          blind: Callable[[list[int], list[int]], list[int]] | None = None) -> None:
    """Keep the raw events of every game.apply on this game state, hand each of its deck shuffles to shuffle and each
    order a hand is offered in to blind (the cards as they lie in the hand, the order offered).
    A `try` request and the AI apply answers to copies of the state: those never happened and are left alone."""
    if not WATCH.get("wrapped"):
        inner_apply, inner_shuffled, inner_blind = game.apply, core.shuffled, core.dealt_blind

        def apply(state_: dict, seat: int, action: dict) -> list[dict]:
            """game.apply, with the events of the watched game also kept for the check."""
            happened = inner_apply(state_, seat, action)
            if state_ is WATCH["state"]:
                WATCH["events"].extend(happened)
            return happened

        def shuffled(state_: dict, cards: list[dict]) -> list[dict]:
            """core.shuffled; the watched game's result goes through the check (kept, or given another order)."""
            out = inner_shuffled(state_, cards)
            if state_ is not WATCH["state"] or not WATCH["shuffle"]:
                return out
            out = WATCH["shuffle"](out)
            WATCH["made"].append([c["iid"] for c in out])
            return out

        def dealt_blind(state_: dict, ids: list[int]) -> list[int]:
            """core.dealt_blind; the watched game's order goes through the check."""
            out = inner_blind(state_, ids)
            if state_ is not WATCH["state"] or not WATCH["blind"]:
                return out
            out = WATCH["blind"](list(ids), out)
            WATCH["made"].append(list(out))
            return out

        game.apply, core.shuffled, core.dealt_blind, WATCH["wrapped"] = apply, shuffled, dealt_blind, True
        WATCH["order"] = inner_blind
    WATCH.update(state=state, events=events, shuffle=shuffle, blind=blind, made=[])


def seen_now(state: dict, raw: list[dict]) -> dict[int, set[int]]:
    """The cards each seat is shown by this step: open areas, its own hand, face-up Life, reveals, its own looks."""
    out: dict[int, set[int]] = {1: set(), 2: set()}
    for p in state["players"]:
        for zone in core.ZONES:
            for card in p[zone]:
                if zone in OPEN_AREAS or (zone == "life" and card.get("face_up")):
                    out[1].add(card["iid"])
                    out[2].add(card["iid"])
                elif zone == "hand":
                    out[p["seat"]].add(card["iid"])
                out[1].update(d["iid"] for d in card.get("attached_don", []))
                out[2].update(d["iid"] for d in card.get("attached_don", []))
    for e in raw:
        kind = e["type"]
        if kind == "zone_move":
            if e["from"] in OPEN_AREAS or e["to"] in OPEN_AREAS:
                out[1].add(e["iid"])
                out[2].add(e["iid"])
            elif "hand" in (e["from"], e["to"]):
                out[e["seat"]].add(e["iid"])
        elif kind == "reveal" or (kind == "face" and e["face_up"]):
            for seat in (1, 2):
                out[seat].update(e["iids"] if kind == "reveal" else [e["iid"]])
        elif kind == "look":
            out[e["seat"]].update(e["iids"])
        elif kind in ("ko", "play", "event_cast", "trigger_used", "counter"):
            out[1].add(e["iid"])
            out[2].add(e["iid"])
    for seat, cards in asked_sights(state).items():
        out[seat].update(cards)
    return out


def out_of_sight(state: dict) -> dict[int, set[int]]:
    """The cards that lie where each seat cannot see them: decks, the other hand, face-down Life."""
    return {seat: {c["iid"] for p in state["players"] for zone in ("deck", "hand", "life") for c in p[zone]
                   if not c.get("face_up") and not (zone == "hand" and p["seat"] == seat)} for seat in (1, 2)}


def asked_sights(state: dict) -> dict[int, set[int]]:
    """The hidden cards the open decision shows its seat: the Life card it may use, the faces of its own deck it searches."""
    choice = state["choice"]
    if choice and choice["kind"] == "trigger":
        return {choice["seat"]: {choice["iid"]}}
    if choice and choice["kind"] == "choose" and not choice.get("hidden"):
        mine = {c["iid"] for c in core.player(state, choice["seat"])["deck"]}
        return {choice["seat"]: {i for i in [*choice["options"], choice.get("source")] if i in mine}}
    return {}


def blind_faults(state: dict, box: dict) -> list[str]:
    """What is wrong with the order of the open blind pick from the other seat's sealed hand: a card's place among the
    options may not tell when it came to the hand, so the order may not follow the hand's, whatever that is."""
    c, order = state["choice"], WATCH["order"]
    if not c or c["kind"] != "choose" or c.get("zone") != "hand":
        return []
    hand = [x["iid"] for x in core.player(state, core.other(c["seat"]))["hand"]]
    offered = c["options"]
    if len(offered) < 2 or not set(offered) <= set(hand) or not core.sealed(state, core.other(c["seat"])):
        return []
    lies = [i for i in hand if i in offered]
    box["blind"] = box.get("blind", 0) + 1
    if box.get("order") != offered or order(state, lies) != order(state, lies[::-1]):
        return ["a blind pick lists the other hand in an order that follows the order its cards came in"]
    if len(lies) > 4 and all(order({**state, "seed": n}, lies) == lies for n in range(3)):
        return ["a blind pick lists the other hand as it lies"]
    return []


def lapse_faults(g: dict, raw: list[dict], marks: dict) -> list[str]:
    """Cards serve.py still counts as known to a seat after they went out of its sight: into a hand, a deck or Life
    that is not its to see, or into a deck that was then shuffled. marks carries the order of sightings and losses."""
    state = g["state"]
    for e in raw:
        marks["n"] += 1
        kind, both = e["type"], (1, 2)
        if kind == "zone_move":
            for seat in both:
                if e["to"] not in OPEN_AREAS and not (e["to"] == "hand" and e["seat"] == seat):
                    marks["gone"][seat][e["iid"]] = marks["n"]
        elif kind in ("reveal", "look", "face"):   # a Life card turned face-down lay face-up until then
            for seat in (both if kind != "look" else (e["seat"],)):
                marks["shown"][seat].update(dict.fromkeys(e["iids"] if "iids" in e else [e["iid"]], marks["n"]))
        elif kind == "shuffle" or (kind == "mulligan" and e["redraw"]):
            for seat in both:
                marks["gone"][seat].update({c["iid"]: marks["n"] for c in core.player(state, e["seat"])["deck"]})
    marks["n"] += 1
    for seat, cards in asked_sights(state).items():
        marks["shown"][seat].update(dict.fromkeys(cards, marks["n"]))
    lost = {seat: {iid for iid in set(g["known"][seat]) | set(g["ids"][seat])
                   if marks["shown"][seat].get(iid, 0) <= marks["gone"][seat].get(iid, 0)} for seat in (1, 2)}
    plain = seen_now(state, [])
    return ([f"decision {g['step']}: serve.py still counts card {iid} as known to seat {seat} after it went out of sight"
             for seat in (1, 2) for iid in sorted(lost[seat] & g["known"][seat])]
            + [f"decision {g['step']}: seat {seat} holds an id for card {iid}, which it can neither see nor know"
               for seat in (1, 2) for iid in sorted(lost[seat] & set(g["ids"][seat]) - plain[seat])]
            + [f"decision {g['step']}: seat {seat} holds an id for the face-down Life card {iid}, which serve.py does not "
               "count as known to it" for seat in (1, 2) for p in state["players"] for iid in (c["iid"] for c in p["life"])
               if iid in g["ids"][seat] and iid not in g["known"][seat] | plain[seat]])


###############
# What a seat can ask for at one step
###############


def observe(ctx: dict, seat: int, since: int, step: int) -> tuple[list[tuple[str, str]], int]:
    """Every line seat can get before the next answer: decision, view, new events and the errors of ill-timed requests."""
    server, gid = ctx["server"], ctx["g"]["id"]
    asked = wire(server, "decision", game=gid, seat=seat)
    news = wire(server, "events", game=gid, seat=seat, since=since)
    out = [("decision", asked), ("view", wire(server, "view", game=gid, seat=seat)), ("events", news)]
    ask = result(asked)
    if ask["yours"]:
        count = len(ask["choices"])
        out += [("act:bad_choice", wire(server, "act", game=gid, seat=seat, choice=999999)),
                ("act:stale", wire(server, "act", game=gid, seat=seat, choice=0, decision=ask["decision"] + 1)),
                ("act:illegal", wire(server, "act", game=gid, seat=seat, answer={"do": "attack", "card": 1, "target": 2})),
                ("act:no_answer", wire(server, "act", game=gid, seat=seat, answer={"do": "nothing"}))]
        if step % 3 == 0 and count:
            out.append(("try", wire(server, "try", game=gid, seat=seat, choice=step % count, decision=ask["decision"])))
    else:
        out += [("act:not_yours", wire(server, "act", game=gid, seat=seat, choice=0)),
                ("try:not_yours", wire(server, "try", game=gid, seat=seat, choice=0))]
    return out, result(news)["seq"]


###############
# The first game: random legal answers, everything both seats can receive kept
###############


def game_seed(seed: int, second: bool) -> int:
    """The shuffle seed of a pair's first or second game: the two differ, so a seed sent in any form shows."""
    return SEED_BASE + seed + (OTHER_SEED if second else 0)


def start_args(decks: list[dict], seed: int, second: bool = False) -> dict:
    """The start request of a seed's game. The ids are shuffled from id_seed, which both games of a pair share."""
    return {"decks": decks, "seats": ["human", "human"], "seed": game_seed(seed, second), "id_seed": SEED_BASE + seed,
            "first": FIRSTS[seed % 3]}


def pick(rng: random.Random, legal: list[dict]) -> dict:
    """A random legal answer that keeps the game moving: ending the turn or passing is not the usual choice."""
    quiet = [a for a in legal if a["kind"] in ("end_turn", "no_block", "no_counter")]
    loud = [a for a in legal if a not in quiet]
    if loud and quiet and rng.random() < (0.12 if quiet[0]["kind"] == "end_turn" else 0.5):
        return quiet[0]
    return rng.choice(loud or legal)


def engine_start(decks: list[dict], seed: int, hook: Callable[[dict], None] | None = None) -> dict:
    """A game started on serve.py itself; hook (the second game's) rearranges its hidden cards before anyone is told
    anything."""
    server = serve.new_server()
    started = wire(server, "start", **start_args(decks, seed, hook is not None))
    g = server["games"][result(started)["game"]]
    if hook:
        hook(g)
    return {"server": server, "g": g, "started": started, "observe": observe, "act": engine_act}


def engine_act(ctx: dict, seat: int, pick: int | dict) -> str:
    """Seat's answer, by its number in the listed choices or as an answer the list was too short for: the reply line."""
    how = {"choice": pick} if isinstance(pick, int) else {"answer": pick}
    return wire(ctx["server"], "act", game=ctx["g"]["id"], seat=seat, decision=ctx["g"]["step"], **how)


def back_plan(seed: int) -> list[list[int]]:
    """When the player of a Bot Match takes moves back: the answers to wait for, then how many moves, for each of BACKS."""
    rng = random.Random(f"check-leaks-back:{seed}")
    return [[rng.randint(low, high), many] for low, high, many in BACKS]


def back_due(plan: list[list[int]], offered: bool | None) -> bool:
    """Whether the player takes a move back at this question of its own. plan counts down; the table says whether it may."""
    if plan and not plan[0][0] and not (offered and plan[0][1]):
        plan.pop(0)
    due = bool(plan) and not plan[0][0]
    if plan:
        plan[0][due] -= 1
    return due


def first_game(seed: int, decks: list[dict], begin: Callable[..., dict] = engine_start) -> dict:
    """Play a seed's game to its end (or the step cap) and keep each seat's lines, sightings and the answers given."""
    raw: list[dict] = []
    rng = random.Random(f"check-leaks-play:{seed}")
    ctx = begin(decks, seed)
    started, g = ctx["started"], ctx["g"]
    state = g["state"]
    shuffles: list[list[int]] = []

    def keep(out: list[dict]) -> list[dict]:
        """Note the order a deck came out of a shuffle in."""
        shuffles.append([c["iid"] for c in out])
        return out

    blind = {"orders": [], "order": None}

    def note(lies: list[int], out: list[int]) -> list[int]:
        """Note the order a hand was offered in."""
        blind["orders"].append(list(out))
        blind["order"] = list(out)
        return out

    watch(state, raw, keep, note)
    rec = {"seed": seed, "decks": decks, "started": started, "lines": {1: [], 2: []}, "sights": [], "answers": [],
           "id_faults": [], "state0": json.dumps(state), "shuffle_log": shuffles, "viewers": ctx.get("viewers", (1, 2)), "told": [], "away": [],
           "hands": [], "blind_log": blind["orders"], "pending": [], "acts": {1: {}, 2: {}}, "origin": {c["iid"]: p["seat"] for p in state["players"]
                                                                              for z in core.ZONES for c in p[z]}}
    rec["ids"] = dict(g["ids"][1])   # seat 1's ids as the game opens
    since = {1: 0, 2: 0}
    marks = {"n": 0, "gone": {1: {}, 2: {}}, "shown": {1: {}, 2: {}}}
    plan, stood = back_plan(seed), {}   # stood: what this check had noted when each question was first asked
    for step in itertools.count():
        rec["sights"].append(seen_now(state, raw))
        rec["told"].append(seen_now(state, [e for e in raw if e["type"] != "zone_move"]))
        rec["away"].append(out_of_sight(state))
        rec["id_faults"] += lapse_faults(g, raw, marks) + blind_faults(state, blind) if len(rec["id_faults"]) < 3 else []
        raw.clear()
        pend = game.pending(state)
        rec["pending"].append((pend["seat"], pend["kind"]))
        rec["hands"].append({p["seat"]: [c["iid"] for c in p["hand"]] for p in state["players"]})
        if step % 9 == 0:
            rec["id_faults"] += id_faults(g)
        for seat in (1, 2):
            lines, since[seat] = ctx["observe"](ctx, seat, since[seat], step)
            rec["lines"][seat].append(lines)
        if pend["kind"] == "game_over" or step >= STEP_CAP:
            break
        if "back" in ctx:
            stood[len(ctx["log"])] = copy.deepcopy((marks, blind["order"]))
            if pend["seat"] == 1 and back_due(plan, ctx["last"].get("takeback")):
                rec["answers"].append((1, TAKE_BACK, False, 0))
                rec["acts"][1][step] = ctx["back"](ctx)
                marks, blind["order"] = copy.deepcopy(stood[len(ctx["log"])])
                continue
        legal = game.legal_actions(state, pend["seat"])
        action = pick(rng, legal)
        rec["answers"].append((pend["seat"], action, (state["choice"] or {}).get("purpose") == "effects",
                               legal.index(action)))
        rec["acts"][pend["seat"]][step] = ctx["act"](ctx, pend["seat"], legal.index(action))
        assert '"error"' not in rec["acts"][pend["seat"]][step][:40], rec["acts"][pend["seat"]][step][:300]
    for seat in (1, 2):
        rec["lines"][seat][-1] += ctx["observe"](ctx, seat, 0, -1)[0][:3]
    told = [f"seat {seat} step {k} {name}" for seat in (1, 2) for k, lines in enumerate(rec["lines"][seat])
            for name, line in lines if str(SEED_BASE + seed) in line or f"{SEED_BASE + seed:x}" in line.lower()]
    told += ["the first answer a seat got"] if str(SEED_BASE + seed) in started and "started_for" in ctx else []
    rec["seed_told"] = told
    return rec


def id_faults(g: dict) -> list[str]:
    """Card ids a seat is sent that are not the game's secret id of that card (a seat's own hand and both Leaders)."""
    out = []
    server = {"games": {g["id"]: g}, "next": 0}
    for seat in (1, 2):
        view = result(wire(server, "view", game=g["id"], seat=seat))
        mine = core.player(g["state"], seat)
        sent = [c["id"] for c in view["you"]["hand"]] + [view["you"]["leader"]["id"], view["opponent"]["leader"]["id"]]
        real = [c["iid"] for c in mine["hand"]] + [mine["leader"][0]["iid"],
                                                   core.player(g["state"], 3 - seat)["leader"][0]["iid"]]
        if sent != [g["ids"][seat].get(i) for i in real]:
            out.append(f"seat {seat} decision {g['step']}: ids {sent[:6]} are not the secret ids of those cards")
    return out


###############
# The second game: the viewer's unseen cards somewhere else
###############


def slots(state: dict) -> dict[int, tuple[int, str, int]]:
    """Where each card of a hidden area lies: iid -> (seat, zone, index)."""
    return {c["iid"]: (p["seat"], zone, i) for p in state["players"] for zone in ("deck", "hand", "life")
            for i, c in enumerate(p[zone])}


def rearrange(state: dict, free: set[int], rng: random.Random) -> dict[int, int]:
    """Deal the free cards of each seat into each other's places; returns first-game card -> the card now in its place."""
    where, held = slots(state), {}
    for p in state["players"]:
        for zone in ("deck", "hand", "life"):
            held.update({c["iid"]: c for c in p[zone]})
    swap: dict[int, int] = {}
    for seat in (1, 2):
        mine = sorted(i for i in free if i in where and where[i][0] == seat)
        dealt = list(mine)
        rng.shuffle(dealt)
        swap.update(zip(mine, dealt))
    for old, new in swap.items():
        seat, zone, index = where[old]
        core.player(state, seat)[zone][index] = held[new]
    return swap


def replace_some(state: dict, free: set[int], seat: int, rng: random.Random, pool: list[str]) -> int:
    """Turn up to three of seat's free cards into other cards: its deck list is hidden from the other seat too."""
    mine = sorted(i for i, (owner, _, _) in slots(state).items() if owner == seat and i in free)
    changed = 0
    for iid in rng.sample(mine, min(3, len(mine))):
        obj = core.find(state, iid)[2]
        new = rng.choice(pool)
        if new != obj["num"]:
            obj["num"] = new
            changed += 1
    return changed


def translate(action: dict, swap: dict[int, int], effects: bool) -> dict:
    """An answer of the first game as the answer that touches the same places in the second."""
    out = dict(action)
    for key in CARD_KEYS:
        if isinstance(out.get(key), int) and not isinstance(out[key], bool):
            out[key] = swap.get(out[key], out[key])
    for key in LIST_KEYS:
        if isinstance(out.get(key), list) and not (key == "ids" and effects):
            out[key] = [swap.get(i, i) for i in out[key]]
    return out


def unseen_until(rec: dict, viewer: int, cut: int) -> set[int]:
    """The cards viewer has not been shown at any step up to cut."""
    seen = set().union(*(rec["sights"][k][viewer] for k in range(cut + 1)))
    return set(rec["origin"]) - seen


def reorder(rec: dict, viewer: int, cut: int, swap: dict[int, int], rng: random.Random, box: dict,
            hold: frozenset[int]) -> Callable:
    """What the second game does with a deck shuffle: the first game's order card for card, except that the cards the
    viewer is not shown again by the cut come out in another order (another seed's shuffle, as far as it can see)."""
    def dealt(out: list[dict]) -> list[dict]:
        """The n-th shuffled deck of the second game, put in its order."""
        MIRROR["touched"] = WATCH["state"]
        n, box["n"] = box["n"], box["n"] + 1
        if n >= len(rec["shuffle_log"]):
            return out
        first = rec["shuffle_log"][n]
        by = {c["iid"]: c for c in out}
        target: list[int] = [swap[i] if i in swap else i for i in first]
        if sorted(target) != sorted(by):
            return out                                   # the second game is no longer card for card the first
        later = set().union(*(rec["sights"][k][viewer] for k in range(box["step"] + 1, cut + 1))) if cut > box["step"] else set()
        loose = [k for k, old in enumerate(first) if old not in later and old not in hold]
        moved = list(loose)
        rng.shuffle(moved)
        final: list[int] = list(target)
        for k, source in zip(loose, moved):
            final[k] = target[source]
        for k in loose:
            swap[first[k]] = final[k]
        box["done"] += 1
        return [by[i] for i in final]
    return dealt


def same_places(rec: dict, swap: dict[int, int]) -> Callable:
    """What the second game does with the order a hand is offered in: the first game's, card for card (another seed
    offers another order, which tells the picker nothing: blind_faults looks at the order itself)."""
    box = {"n": 0}

    def dealt(lies: list[int], out: list[int]) -> list[int]:
        """The n-th hand offered in the second game, in its order."""
        n, box["n"] = box["n"], box["n"] + 1
        order: list[int] = [swap[i] if i in swap else i for i in rec["blind_log"][n]] if n < len(rec["blind_log"]) else out
        if sorted(order) != sorted(out):
            return out                                   # the second game is no longer card for card the first
        MIRROR["touched"] = WATCH["state"]
        return order
    return dealt


def same_start(g: dict, rec: dict) -> None:
    """Give the second game, started from another seed, the first game's opening table: the same cards in the same
    places, the same roll for who chooses. Only the seed itself differs (and what the check then rearranges)."""
    state = MIRROR["touched"] = g["state"]
    seed = state["seed"]
    state.clear()
    state.update(json.loads(rec["state0"]))
    state["seed"] = seed
    if state.get("sealed"):   # the ids each seat already holds are those of the cards it sees now
        g["ids"], g["iids"], g["dropped"] = {1: {}, 2: {}}, {1: {}, 2: {}}, {1: 0, 2: 0}
        serve.settle_ids(g)


def lost_after(rec: dict, viewer: int, step: int, cut: int) -> set[int]:
    """The cards that lie out of viewer's sight once answer `step` is given and that it is not shown again by the cut.
    It may have seen them before: where such a card went in a private move is the other seat's to know all the same."""
    later = set().union(rec["told"][step + 1][viewer], *(rec["sights"][k][viewer] for k in range(step + 2, cut + 1)))
    return rec["away"][step + 1][viewer] - later


def other_order(action: dict, mine: dict, lost: set[int], swap: dict[int, int], rng: random.Random) -> int:
    """The other seat puts cards away in an order of its own (a line of them, or some on top and some at the bottom):
    in the second game it puts them away in another one. Only the cards in lost change places among themselves. Returns
    1 when some did."""
    keys = ("ids",) if action["kind"] == "order" else ("top", "bottom")
    first = [i for key in keys for i in action[key]]
    old = [i for key in keys for i in mine[key]]
    loose = [k for k, i in enumerate(first) if i in lost]
    moved = list(loose)
    rng.shuffle(moved)
    if moved == loose:
        return 0
    order = list(old)
    for k, source in zip(loose, moved):
        order[k] = old[source]
    swap.update(zip(first, order))
    for key in keys:
        mine[key], order = order[:len(mine[key])], order[len(mine[key]):]
    return 1


def other_pick(state: dict, action: dict, mine: dict, lost: set[int], swap: dict[int, int], rng: random.Random) -> int:
    """The other seat puts cards from its hand into a deck or Life unseen: in the second game one of them is another card
    of that hand, which the first game kept. Returns 1 when it is."""
    c = state["choice"]
    if c["frame"] < 0 or c.get("zone") != "hand":
        return 0
    f = state["frames"][c["frame"]]
    cursor = f["stack"][-1] if f["stack"] else None
    step = core.steps_at(f, cursor)[cursor["i"]] if cursor else {}
    if step.get("op") not in ("to_deck", "to_life") or step.get("face_up"):
        return 0
    back: dict[int, int] = {new: old for old, new in swap.items()}
    kept: list[int] = [i for i in c["options"] if i not in mine["targets"] and back.get(i, i) in lost]
    gone: list[int] = [i for i in mine["targets"] if back.get(i, i) in lost]
    if not kept or not gone:
        return 0
    out, new = rng.choice(gone), rng.choice(kept)
    one, two = back.get(out, out), back.get(new, new)
    swap[one], swap[two] = new, out
    mine["targets"] = [new if i == out else i for i in mine["targets"]]
    return 1


def other_copy(g: dict, viewer: int, swap: dict[int, int], rng: random.Random, hold: frozenset[int]) -> int:
    """The other seat holds two copies of one card and viewer knows neither as a card in that hand: the two change
    places, so from here on the second is used where the first game used the first. Returns 1 when a pair was found."""
    state = g["state"]
    if state["frames"] or state["choice"] or state["battle"] or state["queue"]["1"] or state["queue"]["2"]:
        return 0   # an effect or a battle under way may already name one of the copies
    hand = core.player(state, 3 - viewer)["hand"]
    twins = [(i, j) for i, a in enumerate(hand) for j, b in enumerate(hand) if i < j and a["num"] == b["num"]
             and not {a["iid"], b["iid"]} & (g["known"][viewer] | hold)]
    if not twins:
        return 0
    i, j = rng.choice(twins)
    one, two = int(hand[i]["iid"]), int(hand[j]["iid"])
    back: dict[int, int] = {new: old for old, new in swap.items()}
    first, second = back.get(one, one), back.get(two, two)
    swap[first], swap[second] = two, one
    hand[i], hand[j] = hand[j], hand[i]
    MIRROR["touched"] = state
    return 1


def first_difference(a: object, b: object, path: str = "") -> str:
    """Where two replies first differ, as a path and the two values."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if key not in a or key not in b:
                return f"{path}.{key}: {'missing' if key not in a else 'present'} against {'missing' if key not in b else 'present'}"
            if a[key] != b[key]:
                return first_difference(a[key], b[key], f"{path}.{key}")
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, f"{path}[{i}]")
        if len(a) != len(b):
            extra = (a if len(a) > len(b) else b)[min(len(a), len(b))]
            return f"{path}: {len(a)} items against {len(b)}; first extra item {json.dumps(extra)[:160]}"
    return f"{path}: {json.dumps(a)[:90]} against {json.dumps(b)[:90]}"


def plays_another_kind(state: dict, action: dict, swap: dict[int, int], nums: dict[int, str]) -> bool:
    """True when the other seat now answers "play it" about a card it picked unseen, and the first game's card can be
    played where this one cannot, or the other way round. What happens then is no secret: a Character lands on the table,
    an Event stays in the hand. So the viewer may know that much about the card, and only that."""
    c = state["choice"]
    if action["kind"] != "mode" or not c or c["frame"] < 0:
        return False
    f = state["frames"][c["frame"]]
    options = core.steps_at(f, f["stack"][-1])[f["stack"][-1]["i"]]["options"]
    bound = {str(x["target"]["in"]) for n in action["picks"] for x in steps_in(options[n])
             if x["op"] == "play" and "in" in x.get("target", {})}
    back: dict[int, int] = {new: old for old, new in swap.items()}
    kinds = ("character", "stage")
    return any((core.CARDS[nums[back[i] if i in back else i]]["category"] in kinds)
               != (core.category(core.find(state, i)[2]) in kinds) for name in bound for i in f["vars"].get(name, []))


def second_game(rec: dict, viewer: int, cut: int, variant: int, catalog_numbers: list[str],
                begin: Callable[..., dict] = engine_start, attempt: int = 0, hold: frozenset[int] = frozenset()) -> dict:
    """Replay the first game to step cut with viewer's unseen cards elsewhere; compare every line viewer gets.
    attempt draws another arrangement of those cards; the cards in hold stay where they are (see counterpart)."""
    seed = rec["seed"]
    rng = random.Random(f"check-leaks-pair:{seed}:{viewer}:{cut}:{variant}" + (f":{attempt}" if attempt else ""))
    free = set() if rec.get("order_only") and variant // 2 % 2 else unseen_until(rec, viewer, cut) - hold
    made: dict = {"swap": {}}
    box = {"n": 0, "step": 0, "done": 0}

    def hook(g: dict) -> None:
        """The first game's opening table under another seed; then move and replace the viewer's unseen cards, all
        before the first line is sent."""
        same_start(g, rec)
        watch(g["state"], [], reorder(rec, viewer, cut, made["swap"], rng, box, hold), same_places(rec, made["swap"]))
        made["swap"].update(rearrange(g["state"], free, rng))
        made["moved"] = sum(1 for old, new in made["swap"].items()
                            if core.find(g["state"], new)[2]["num"] != rec["nums"][old])
        pool = sorted(set(rec["decks"][0]["cards"] + rec["decks"][1]["cards"])) + rng.sample(catalog_numbers, 6)
        made["replaced"] = replace_some(g["state"], free, 3 - viewer, rng, pool) if variant // 2 % 2 else 0

    HOST["viewer"] = viewer
    ctx = begin(rec["decks"], seed, hook)
    started, g = ctx["started"], ctx["g"]
    state, swap, moved, replaced = g["state"], made["swap"], made["moved"], made["replaced"]
    out = {"seed": seed, "viewer": viewer, "cut": cut, "variant": variant, "moved": moved, "replaced": replaced,
           "reached": 0, "stopped": None, "differences": [], "lines": 0, "kinds": Counter(), "events": Counter(),
           "reshuffled": 0, "copies": 0, "orders": 0, "needs": None, "redrawn": 0, "held": 0,
           "codes": Counter(), "gave_up": Counter(), **({"backs": 0} if "back" in ctx else {})}
    if started != rec["started"] and ctx.get("started_for") == viewer:   # the engine's own start reply is the host's
        out["differences"].append(f"start: {first_difference(json.loads(rec['started']), json.loads(started))}")
    since, stood = 0, {}   # stood: which card lay in which one's place when each question was first asked
    twin_steps = set(rng.sample(range(cut + 1), min(cut + 1, 12)))
    for step in range(cut + 1):
        pend = game.pending(state)
        if (pend["seat"], pend["kind"]) != rec["pending"][step]:
            out["stopped"] = (f"flow: {rec['pending'][step]} became {(pend['seat'], pend['kind'])} at step {step} after "
                              f"{rec['answers'][step - 1][1] if step else None}")
            break
        lines, since = ctx["observe"](ctx, viewer, since, step)
        if step == len(rec["lines"][viewer]) - 1:
            lines += ctx["observe"](ctx, viewer, 0, -1)[0][:3]
        compare(out, rec["lines"][viewer][step], lines, step)
        out["reached"] = step
        if step == cut or step >= len(rec["answers"]):
            break
        seat, action, effects, number = rec["answers"][step]
        if "back" in ctx:
            stood[len(ctx["log"])] = dict(swap)
        if action is TAKE_BACK:
            compare(out, [("solo:taken_back", rec["acts"][viewer][step])], [("solo:taken_back", ctx["back"](ctx))], step)
            swap.clear()
            swap.update(stood[len(ctx["log"])])
            out["backs"] += 1
            continue
        if step in twin_steps:
            out["copies"] += other_copy(g, viewer, swap, rng, hold)
        mine = translate(action, swap, effects)
        if seat != viewer and not effects and action["kind"] in ("order", "top_bottom", "choose"):
            lost = lost_after(rec, viewer, step, cut) - hold
            if action["kind"] == "choose":
                out["orders"] += other_pick(state, action, mine, lost, swap, rng)
            else:
                out["orders"] += other_order(action, mine, lost, swap, rng)
        legal = game.legal_actions(state, seat)
        box["step"] = step
        if mine["kind"] == "choose":   # a set of cards: the engine lists each set once, in its own order
            mine = next((a for a in legal if sorted(a["targets"]) == sorted(mine["targets"])), mine)
        if mine not in legal and not game.is_legal(state, seat, mine):
            out["stopped"] = f"answer: step {step} {action['kind']} is not allowed with the other cards: {mine}"
            out["needs"] = (step, seat) if seat != viewer else None
            break
        if seat != viewer and plays_another_kind(state, action, swap, rec["nums"]):
            out["stopped"] = f"answer: step {step} plays a card of another kind than the first game's"
            out["needs"] = (step, seat)
            break
        sent = ctx["act"](ctx, seat, legal.index(mine) if mine in legal else serve.choice_out(g, seat, mine))
        if seat == viewer:
            compare(out, [("act", rec["acts"][viewer][step])], [("act", sent)], step)
            if mine in legal and legal.index(mine) != number:   # the viewer answers by number: the same number, the same
                out["differences"].append(f"step {step}: the viewer's choice {number} is choice {legal.index(mine)} "
                                          f"with the other cards ({action['kind']}): the order of its choices tells")
        elif '"error"' in sent[:40]:
            out["stopped"] = f"answer: step {step} refused: {sent[:120]}"
            break
    out["reshuffled"] = box["done"]
    watch(None, [], None)
    return out


def counterpart(rec: dict, viewer: int, cut: int, variant: int, catalog_numbers: list[str],
                begin: Callable[..., dict] = engine_start) -> dict:
    """A second game in which the other seat can give every answer it gave in the first.

    The viewer sees what the other seat does, and the rules let a seat do some things only with certain cards in its
    hand (an Event whose cost trashes a card of one type can be played only by a seat holding such a card). So the
    viewer may know that much about cards it has not seen, and a second game where the other seat's answer is not
    allowed is no game the viewer has to be unable to tell from the first; nor is one where "play it" plays a card and in
    the first game does nothing (plays_another_kind). Such a second game is drawn again, up to
    REDRAWS times; then with one card of that seat's hand held in its place, each in turn; then with its whole hand
    held, and when another of its answers then needs its cards, those held too. Only the other seat's own answer starts this. A changed question, a viewer's answer that is not allowed, a
    refused answer and any line that differs before the answer are leaks as before, and so is a pair for which none
    of these second games works."""
    out = second_game(rec, viewer, cut, variant, catalog_numbers, begin)
    if not out["needs"] or out["differences"]:
        return out
    step, seat = out["needs"]
    free = unseen_until(rec, viewer, cut)
    hand = [c for c in rec["hands"][step][seat] if c in free]
    plans = [frozenset()] * REDRAWS + [frozenset((c,)) for c in hand] + [frozenset(hand)]
    for attempt, hold in enumerate(plans, 1):
        out = second_game(rec, viewer, cut, variant, catalog_numbers, begin, attempt, hold)
        out.update(redrawn=attempt, held=len(hold))
        if not out["needs"] or out["differences"]:
            return out
    held = frozenset(hand)
    for attempt in range(len(plans) + 1, len(plans) + 1 + REDRAWS):
        step, seat = out["needs"]
        held |= {c for c in rec["hands"][step][seat] if c in free}
        out = second_game(rec, viewer, cut, variant, catalog_numbers, begin, attempt, held)
        out.update(redrawn=attempt, held=len(held))
        if not out["needs"] or out["differences"]:
            break
    return out


def compare(out: dict, first: list[tuple[str, str]], second: list[tuple[str, str]], step: int) -> None:
    """Count the lines of one step and note every one that is not byte for byte the first game's."""
    if [name for name, _ in first] != [name for name, _ in second]:
        out["differences"].append(f"step {step}: requests {[n for n, _ in first]} against {[n for n, _ in second]}")
        return
    for (name, a), (_, b) in zip(first, second):
        out["lines"] += 1
        rep = json.loads(a)
        if name == "decision" and rep.get("ok"):
            out["kinds"][rep["result"]["kind"]] += 1
        if name in ("events", "act") and rep.get("ok"):
            out["events"].update(e["kind"] for e in rep["result"]["events"])
        if rep.get("ok") is False:
            out["codes"][rep["error"]["code"]] += 1
        if name.startswith("room") and "state" in rep:
            out["kinds"][rep["state"]["ask"]["kind"]] += 1
            out["events"].update(e["kind"] for e in rep["state"]["events"])
        if name.startswith("solo:conceded by "):
            out["gave_up"][name.removeprefix("solo:conceded by ")] += 1
        if name.startswith("solo") and "ask" in rep:
            out["kinds"][rep["ask"]["kind"]] += 1
            out["events"].update(e["kind"] for e in rep["events"])
        if name[:4] in ("room", "solo") and "error" in rep:
            out["codes"][rep["error"].split(":")[0][:40]] += 1
        if a != b:
            what = "length" if len(a) != len(b) else "content"
            out["differences"].append(f"step {step} {name} ({what}): {first_difference(rep, json.loads(b))}")
            if os.environ.get("GRANDLINE_LEAKS_VERBOSE") and len(out["differences"]) == 1:
                print(f"    first game:  {a[:2500]}\n    second game: {b[:2500]}")


###############
# The host layer: the same pairs through browser/rooms.py, the table a friend's browser talks to
###############

def host_pipe(server: dict) -> types.SimpleNamespace:
    """serve.py's reply() behind the pipe shape browser/play.py writes to: a line in, a line out, in this process."""
    replies: list[str] = []

    def write(line: str) -> None:
        """Answer one request line; a start gets the pair's seed, and its game the pair's hidden cards."""
        req = json.loads(line)
        if req.get("op") == "start" and "id_seed" in HOST:
            req.update(id_seed=HOST.pop("id_seed"), **({"seed": HOST.pop("seed")} if "seed" in HOST else {}))
        if req.get("op") == "act" and "again" in HOST:
            lay_again(HOST["again"])
        rep = answered(server, json.dumps(req))
        if req.get("op") == "start" and rep["ok"]:
            HOST["g"] = server["games"][rep["result"]["game"]]
            if "again" in HOST:
                HOST["again"]["g"] = HOST["g"]
                put_back(HOST["g"], HOST["again"]["opening"])
            if callable(HOST.get("hook")):
                HOST.pop("hook")(HOST["g"])
        replies.append(json.dumps(rep, separators=(",", ":")) + "\n")

    return types.SimpleNamespace(stdin=types.SimpleNamespace(write=write, flush=lambda: None),
                                 stdout=types.SimpleNamespace(readline=lambda: replies.pop(0)), poll=lambda: None)


def host_table() -> object:
    """The browser host's own Table and Rooms (browser/gui.py, browser/rooms.py) on an engine in this process."""
    if "table" not in HOST:
        sys.path.insert(0, str(ROOT / "browser"))
        HOST["server"] = serve.new_server()   # the host's module is loaded only when the host layer is asked for
        HOST["table"] = importlib.import_module("gui").Table(host_pipe(HOST["server"]))
    return HOST["table"]


def bot_table() -> object:
    """A second table on the same engine. It keeps the record of its match, as every table does that can start its engine again; a
    take-back is that record played again."""
    if "bot" not in HOST:
        host_table()
        pipe = host_pipe(HOST["server"])
        HOST["bot"] = importlib.import_module("gui").Table(pipe, restart=lambda: pipe)
    return HOST["bot"]


def room_call(rooms: object, **data: object) -> dict:
    """One POST /room body through Rooms.update, as the HTTP handler answers it: the result, or its error text."""
    try:
        return rooms.update(dict(data))                                # type: ignore[attr-defined]
    except (ValueError, RuntimeError) as error:
        return {"error": str(error)}


def fixed_names(seed: int) -> None:
    """The host draws its room code, seat keys and table token from `secrets`. Here both games of a pair draw the same
    ones, so they are compared like everything else: a hidden card or the seed worked into one of them shows."""
    rng = random.Random(f"check-leaks-names:{seed}")
    names = {"token_hex": lambda n=32: rng.randbytes(n).hex(), "choice": rng.choice,
             "token_urlsafe": lambda n=32: base64.urlsafe_b64encode(rng.randbytes(n)).rstrip(b"=").decode()}
    for name, draw in names.items():
        setattr(secrets, name, draw)


def room_line(out: dict) -> str:
    """A room answer as the bytes a browser gets: nothing is left out (fixed_names)."""
    return json.dumps(out)


def host_start(decks: list[dict], seed: int, hook: Callable[[dict], None] | None = None) -> dict:
    """A table for two through Rooms.update; the engine game is the pair's. Odd seeds: matchmaking, where each seat asks
    for an opponent and the second request starts the game (its answer is seat 2's first line). Even seeds: a private
    table, created, joined and started; every other one plays the match that a rematch starts there. In the second
    game the rival of the viewer brought another deck list: the cards on the table are the first game's all the same,
    only what the host was told differs."""
    table = host_table()
    rooms = table.rooms                                                # type: ignore[attr-defined]
    told = [expand(other_list(table, d, random.Random(f"check-leaks-host-list:{seed}"))) if hook and s != HOST["viewer"] else d
            for s, d in enumerate(decks, 1)]
    specs = [{"leader": d["leader"], "cards": [[n, 1] for n in d["cards"]]} for d in told]
    first = {1: "host", 2: "guest", None: "roll"}[FIRSTS[seed % 3]]
    for code in list(rooms.rooms):
        rooms.drop(code)             # the pair before this one; its engine game ends with it
    HOST["server"]["next"] = 0       # the engine numbers its games; both games of a pair are its first
    fixed_names(seed)
    if seed % 2:
        made = rooms.update({"op": "find", "mode": "extra", "deck": specs[0], "name": "Ann"})
        HOST.update(seed=game_seed(seed, hook is not None), id_seed=SEED_BASE + seed, hook=hook)
        began = joined = rooms.update({"op": "find", "mode": "extra", "deck": specs[1], "name": "Ben"})
    else:
        made = rooms.update({"op": "create", "deck": specs[0], "name": "Ann", "first": first})
        joined = rooms.update({"op": "join", "code": made["code"], "deck": specs[1], "name": "Ben"})
        begin = {"op": "start", "code": made["code"], "key": made["key"]}
        if seed % 4 == 2:
            HOST.update(seed=1, id_seed=1, hook=None)
            rooms.update(begin)
            finish_now(HOST["g"])
            begin = {"op": "rematch", "code": made["code"], "key": made["key"]}
            rooms.update({"op": "poll", "code": made["code"], "key": made["key"]})
            rooms.update({"op": "rematch", "code": made["code"], "key": joined["key"]})
        HOST.update(seed=game_seed(seed, hook is not None), id_seed=SEED_BASE + seed, hook=hook)
        began = rooms.update(begin)
    return {"server": HOST["server"], "g": HOST["g"], "started": room_line(began), "rooms": rooms, "code": made["code"],
            "keys": {1: made["key"], 2: joined["key"]}, "observe": host_observe, "act": host_act,
            "started_for": 1 + seed % 2}


def finish_now(g: dict) -> None:
    """End a game on the spot, seat 1 the winner: only the match its rematch starts is played."""
    g["state"].update(phase="game_over", winner=1, reason="life", choice=None, battle=None, frames=[])
    MIRROR["touched"] = g["state"]


def conceded_lines(ctx: dict, seat: int, loser: int) -> list[tuple[str, str]]:
    """What seat's browser is sent when loser gives a matchmade battle up now. The room is then put back."""
    rooms, code, keys = ctx["rooms"], ctx["code"], ctx["keys"]
    before = copy.deepcopy(rooms.rooms[code])
    left = room_call(rooms, op="leave", code=code, key=keys[loser])
    seen = room_call(rooms, op="poll", code=code, key=keys[seat])
    rooms.rooms[code] = before
    assert "error" not in left and "error" not in seen, (left, seen)
    return ([("room:gave_up", room_line(left))] if seat == loser else []) + [("room:conceded", room_line(seen))]


def host_observe(ctx: dict, seat: int, since: int, step: int) -> tuple[list[tuple[str, str]], int]:
    """Every answer a seat's browser can get from the room now: the full poll, the short poll, and ill-timed moves."""
    rooms, code, key = ctx["rooms"], ctx["code"], ctx["keys"][seat]
    token = rooms.rooms[code]["token"]
    full = room_call(rooms, op="poll", code=code, key=key, since=since)
    ask = full["state"]["ask"]
    lines = [("room:poll", room_line(full)),
             ("room:short", room_line(room_call(rooms, op="poll", code=code, key=key, token=token,
                                                decision=ask["decision"], since=since))),
             ("room:stale", room_line(room_call(rooms, op="move", code=code, key=key, token=token,
                                                decision=ask["decision"] + 1, choice=0))),
             ("room:wild", room_line(room_call(rooms, op="move", code=code, key=key, token=token,
                                               decision=ask["decision"], choice=999999)))]
    if not ask["yours"]:
        lines.append(("room:not_yours", room_line(room_call(rooms, op="move", code=code, key=key, token=token,
                                                            decision=ask["decision"], choice=0))))
    if step % 6 == 1 and rooms.rooms[code].get("queue") and not full["finished"]:
        lines += conceded_lines(ctx, seat, 1 + step // 6 % 2)
    return lines, max([since] + [e["seq"] for e in full["state"]["events"]])


def host_act(ctx: dict, seat: int, pick: int | dict) -> str:
    """Seat's move through the room, by its number in the listed choices or as an answer: what its browser gets back."""
    rooms, code = ctx["rooms"], ctx["code"]
    how = {"choice": pick} if isinstance(pick, int) else {"answer": pick}
    return room_line(room_call(rooms, op="move", code=code, key=ctx["keys"][seat], token=rooms.rooms[code]["token"],
                               decision=ctx["g"]["step"], since=ctx["g"]["seq"], **how))


def host_decks(seed: int) -> list[dict]:
    """Two built decks the host's own deck check accepts for a private table."""
    rng = random.Random(f"check-leaks-host-decks:{seed}")
    if "legal" not in HOST:
        table = host_table()
        HOST["legal"] = [d for d in FORMATS if table.owned_verdict(                    # type: ignore[attr-defined]
            table.deck_spec({"leader": d["leader"], "cards": d["cards"]}), "extra", None)["legal"]]  # type: ignore[attr-defined]
    return [expand(rng.choice(HOST["legal"])), expand(rng.choice(HOST["legal"]))]


###############
# The solo layer: a person against the computer through browser/gui.py's Table, as the solo page plays
###############


def table_call(table: object, **data: object) -> dict:
    """One POST /table body through Table.update, as the HTTP handler answers it: the result, or its error text."""
    try:
        return table.update(dict(data))                                # type: ignore[attr-defined]
    except (ValueError, RuntimeError) as error:
        return {"error": str(error)}


def solo_line(out: dict) -> str:
    """A solo answer as the bytes the browser gets, without the engine's game number (the table starts a match before
    it ends the last one, so the number counts the pairs played). Once the match is over the page is sent the seed
    and the computer's deck list on purpose (its history shows the seed and replays the match); those two fields
    are left out of the final answer, and of no other."""
    over = bool((out.get("view") or {}).get("result"))
    plain = dict(out)
    for part in ("view", "ask"):
        if part in plain:
            plain[part] = {k: v for k, v in plain[part].items() if k != "game"}
    if over:
        plain["settings"] = {k: v for k, v in plain["settings"].items() if k not in ("seed", "opponent")}
    return json.dumps(plain)


def other_list(table: object, deck: dict, rng: random.Random) -> dict:
    """The same deck with one card swapped for another the host accepts: the list the second game says the computer
    plays. The cards on the table are the first game's; only what the host was told differs."""
    rows = sorted(Counter(deck["cards"]).items())
    for _ in range(40):
        gone, new = rng.choice(rows)[0], rng.choice(NUMBERS)
        spec = {"leader": deck["leader"], "cards": [[new if n == gone else n, k] for n, k in rows]}
        if new not in deck["cards"] and table.owned_verdict(spec, "extra", None)["legal"]:   # type: ignore[attr-defined]
            return spec
    return {"leader": deck["leader"], "cards": [[n, k] for n, k in rows]}


def taken(g: dict) -> bytes:
    """Everything the engine has of a game but the name it goes by."""
    return pickle.dumps({k: v for k, v in g.items() if k != "id"})


def put_back(g: dict, saved: bytes) -> None:
    """Make a game the saved one. Its state stays the same object, which is what this check watches."""
    fresh, state = pickle.loads(saved), g["state"]
    state.clear()
    state.update(fresh.pop("state"))
    g.update(fresh)
    MIRROR["touched"] = state


def lay_again(again: dict) -> None:
    """Before an answer is played again: the game as it stood when that answer was given, and the orders its shuffles and
    its blind picks came out in then."""
    entry = again["log"][again["n"]]
    again["n"] += 1
    put_back(again["g"], entry["before"])
    made = [list(order) for order in entry["made"]]

    def dealt(out: list[dict]) -> list[dict]:
        """The next shuffled deck, in the order it had."""
        by = {c["iid"]: c for c in out}
        MIRROR["touched"] = WATCH["state"]
        return [by[i] for i in made.pop(0)]

    def offered(_lies: list[int], _out: list[int]) -> list[int]:
        """The next hand offered blind, in the order it had."""
        MIRROR["touched"] = WATCH["state"]
        return made.pop(0)

    watch(again["g"]["state"], [], dealt, offered)


def at_question(out: dict) -> list[dict]:
    """What a reply shows of the table and asks, without the engine's number of the game."""
    return [{k: v for k, v in out[part].items() if k != "game"} for part in ("view", "ask")]


def solo_back(ctx: dict) -> str:
    """The player takes its last move back: what its browser gets. The table plays its record again in a new game of the
    engine, dealt from the seed. In the second game of a pair the cards lie elsewhere than its seed puts them (hook,
    reorder), so the new game is given the old one's opening table and every replayed answer the game it was given to
    (lay_again). The game under watch then goes on as the replayed one, under its name."""
    table, g, log = ctx["table"], ctx["g"], ctx["log"]
    watched, again = dict(WATCH), {"g": None, "n": 0, "log": log, "opening": ctx["opening"]}
    HOST["again"] = again
    try:
        out = table_call(table, op="takeback", token=table.token, decision=g["step"])
    finally:
        del HOST["again"]
        WATCH.update(watched)
    assert "error" not in out, out
    del log[again["n"]:]
    put_back(g, taken(again["g"]))
    g["id"] = again["g"]["id"]
    HOST["server"]["games"][g["id"]] = g
    assert at_question(out) == ctx["asked"][len(log)], "a take-back is another position than its question had"
    ctx["last"] = out
    return solo_line(out)


def solo_start(decks: list[dict], seed: int, hook: Callable[[dict], None] | None = None) -> dict:
    """A solo match begun through Table.update: a Bot Match with take-backs for an odd seed, Extra for an even one. The
    second game has another seed and names another deck list for the computer; its table is the first game's (hook)."""
    bot = seed % 2 == 1
    table = bot_table() if bot else host_table()
    rng = random.Random(f"check-leaks-solo-list:{seed}")
    rows = [{"leader": d["leader"], "cards": [[n, k] for n, k in sorted(Counter(d["cards"]).items())]} for d in decks]
    theirs = other_list(table, decks[1], rng) if hook else rows[1]
    held = table_call(table, op="state")
    fixed_names(seed)
    HOST.update(id_seed=SEED_BASE + seed, hook=hook)
    first = {1: "you", 2: "ai", None: "roll"}[FIRSTS[seed % 3]]
    began = table_call(table, op="new", token=held["token"], decision=held["ask"]["decision"], deck=rows[0],
                       opponent=theirs, first=first, level="fast", mode="bot" if bot else "extra",
                       seed=game_seed(seed, hook is not None))
    assert "error" not in began, began
    return {"server": HOST["server"], "g": HOST["g"], "started": solo_line(began), "table": table, "last": began,
            "observe": solo_observe, "act": solo_act, "started_for": 1, "viewers": (1,),
            **({"back": solo_back, "log": [], "opening": taken(HOST["g"]), "asked": {0: at_question(began)}} if bot else {})}


def twin_of(table: object) -> object:
    """A table on the same engine game whose own record of the match can change without the first one's changing."""
    twin = copy.copy(table)
    for name in ("history", "names", "cards", "moves", "ai_turns", "board", "settings"):
        setattr(twin, name, copy.deepcopy(getattr(table, name)))
    return twin


def restored_line(table: object, last: dict, saved: dict | None = None) -> str:
    """The answer a restarted game gives its browser: Table.restore() on a table that has no match yet, reading a save.
    The match itself is the running one; replaying a save would need its real seed and shuffles. saved: more of the
    save's fields."""
    twin = twin_of(table)
    running = table.game                                               # type: ignore[attr-defined]

    def resume(settings: dict, replay: bool = False) -> None:
        """Table.start as the restore calls it: the match is there."""
        assert replay and settings["seed"] == table.settings["seed"]   # type: ignore[attr-defined]
        twin.game = running                                            # type: ignore[attr-defined]

    with tempfile.TemporaryDirectory(prefix="check-leaks-save-") as folder:
        save = Path(folder) / "match.json"
        save.write_text(json.dumps({"schema": 2, "token": table.token, "settings": table.settings,       # type: ignore[attr-defined]
                                    "moves": [], "ai_turns": {}, "fingerprint": table.fingerprint(last),     # type: ignore[attr-defined]
                                    **(saved or {})}),
                        encoding="utf-8")
        twin.game, twin.checkpoint, twin.start = None, save, resume    # type: ignore[attr-defined]
        out = table_call(twin, op="state")
        assert twin.recovery == "restored", twin.recovery              # type: ignore[attr-defined]
    return solo_line(out)


def solo_conceded_lines(table: object, last: dict, at: int, asked: str) -> list[tuple[str, str]]:
    """What the player's browser is sent when it gives the match up now: refused under another match's token, then
    accepted, then for requests that come too late, and from the save after a restart. The match itself goes on: the
    engine is never told of a concession, and the table that takes it is a copy. asked: who was to decide."""
    twin = twin_of(table)
    token = table.token                                                # type: ignore[attr-defined]
    lines = [("solo:concede_refused", solo_line(table_call(twin, op="concede", token="another match", decision=at)))]
    over = table_call(twin, op="concede", token=token, decision=at)
    assert over.get("view", {}).get("result") == {"winner": 2, "reason": "concession", "draw": False}, over
    lines.append((f"solo:conceded by {asked}", solo_line(over)))
    for name, request in (("late_move", {"op": "move", "decision": at, "choice": 0}),
                          ("late_step", {"op": "advance", "decision": at + 1}), ("over", {"op": "state"})):
        lines.append((f"solo:conceded_{name}", solo_line(table_call(twin, token=token, **request))))
    # The save holds the match as it stood and that it was given up; its fingerprint is of the answer above.
    back = restored_line(table, over, {"conceded": True})
    assert json.loads(back)["view"]["result"] == over["view"]["result"], back[:300]
    return [*lines, ("solo:conceded_restored", back)]


def solo_observe(ctx: dict, seat: int, since: int, step: int) -> tuple[list[tuple[str, str]], int]:
    """What the player's browser holds and can still get now: the last answer, and the errors of ill-timed requests."""
    if seat != 1:
        return [], since
    table, last, at = ctx["table"], ctx["last"], ctx["g"]["step"]
    token = table.token
    lines = [("solo:state", solo_line(last)),
             ("solo:stale", solo_line(table_call(table, op="move", token=token, decision=at + 1, choice=0))),
             ("solo:wild", solo_line(table_call(table, op="move", token=token, decision=at, choice=999999)))]
    if last["ask"]["kind"] == "waiting":
        lines.append(("solo:not_yours", solo_line(table_call(table, op="move", token=token, decision=at, choice=0))))
    elif last["ask"]["kind"] != "game_over":
        lines.append(("solo:advance", solo_line(table_call(table, op="advance", token=token, decision=at))))
    if step % 6 == 1:
        lines.append(("solo:restored", restored_line(table, last)))
    asked = "computer" if last["ask"]["kind"] == "waiting" else "player"
    if step >= 0 and not last["view"]["result"]:
        turns = ctx.setdefault("turns", Counter())
        if turns[asked] % CONCEDE_EVERY == 0:   # the first decision of each, then every few
            lines += solo_conceded_lines(table, last, at, asked)
        turns[asked] += 1
    return lines, since


def solo_act(ctx: dict, seat: int, pick: int | dict) -> str:
    """The player's move, or the computer's as an `advance` with the answer this check chose for it (the same route a
    move chosen by the host's AI worker takes). Either way the answer goes to the player's browser."""
    table, g = ctx["table"], ctx["g"]
    how: dict = {"choice": pick} if isinstance(pick, int) else {"answer": pick}
    if "log" in ctx:
        WATCH["made"] = []
        ctx["log"].append({"before": taken(g), "made": WATCH["made"]})
    if seat == 1:
        out = table_call(table, op="move", token=table.token, decision=g["step"], **how)
    else:
        answer = serve.choice_out(g, 2, game.legal_actions(g["state"], 2)[pick]) if isinstance(pick, int) else pick
        out = table_call(table, op="advance", token=table.token, decision=g["step"],
                         _ai={"seat": 2, "decision": g["step"], "answer": answer})
    ctx["last"] = out if "error" not in out else ctx["last"]
    if "log" in ctx:
        ctx["asked"][len(ctx["log"])] = at_question(ctx["last"])
    return solo_line(out)


###############
# Run
###############


def id_secrecy(maps: list[dict[int, int]]) -> list[str]:
    """Faults in the card ids of a run's games: ids that follow deck-list order, or that do not change with the seed."""
    out, drifts = [], []
    for ids in maps:
        cards = sorted(ids)
        mean = (len(cards) - 1) / 2
        rank = {v: k for k, v in enumerate(sorted(ids.values()))}
        spread = sum((k - mean) ** 2 for k in range(len(cards)))
        drifts.append(sum((k - mean) * (rank[ids[c]] - mean) for k, c in enumerate(cards)) / spread)
    # shuffled ids: each game's correlation with deck-list order is near 0 (about 0.2 either way for 27 opening cards)
    if drifts and (abs(sum(drifts)) / len(drifts) > 0.5 if len(drifts) >= 4 else max(map(abs, drifts)) > 0.9):
        out.append(f"card ids follow the order of the deck lists (correlation {sum(drifts) / len(drifts):.2f})")
    firsts = {ids[min(ids)] for ids in maps}
    if len(maps) >= 8 and len(firsts) < len(maps) // 2:
        out.append(f"card ids do not change with the seed: seat 1's Leader had {len(firsts)} ids in {len(maps)} games")
    return out


def protocol_kinds() -> tuple[set[str], set[str]]:
    """The decision kinds and event kinds PROTOCOL.md names in its section 5 and 6 tables."""
    decisions = PROTOCOL.split("| kind | what to draw |")[1].split("\n\n")[0]
    events = PROTOCOL.split("| kind | fields | hidden information |")[1].split("\n\n")[0]
    return table_kinds(decisions), table_kinds(events)


def table_kinds(block: str) -> set[str]:
    """The names in the first column of a PROTOCOL.md table."""
    return {n for row in block.splitlines()[1:] if row.startswith("| `")
            for n in row.split("|")[1].replace("`", "").replace(" ", "").split(",")}


def paired_games(seed: int, decks: list[dict], numbers: list[str], pairs: int, begin: Callable[..., dict] = engine_start,
                 order_only: bool = False) -> list[dict]:
    """A seed's first game, then its second games: both viewers, the whole game twice, then cuts spread over it."""
    rec = {**first_game(seed, decks, begin), "order_only": order_only}
    rec["nums"] = {}
    probe = serve.new_server()
    for p in probe["games"][result(wire(probe, "start", **start_args(rec["decks"], seed)))["game"]]["state"]["players"]:
        rec["nums"].update({c["iid"]: c["num"] for z in core.ZONES for c in p[z]})
    viewers = rec["viewers"]
    last = len(rec["answers"])
    rng = random.Random(f"check-leaks-cuts:{seed}")
    out = []
    for n in range(pairs):
        cut = last if n < 2 else rng.randint(1, max(1, last))
        out.append(counterpart(rec, viewers[n % len(viewers)], cut, n, numbers, begin))
    out[0]["differences"] += [f"the seed was sent: {where}" for where in rec["seed_told"][:3]] + rec["id_faults"][:3]
    out[0]["ids"] = rec["ids"]
    return out


def play_board(board: dict, version: dict) -> dict:
    """One version of a board: every line the viewer gets, the kinds of question asked and the state at the end."""
    server = serve.new_server()
    begun = wire(server, "start", decks=["ST-01", "ST-02"], seats=["human", "human"], seed=SEED_BASE, id_seed=SEED_BASE)
    g = server["games"][result(begun)["game"]]
    state, names, _ = scenario.scenario_state({"turn": 7, "active": 1, "phase": "main", "sealed": [1, 2],
                                               "players": board["players"]}, 1)
    g.update(state=state, ids={1: {}, 2: {}}, iids={1: {}, 2: {}},
             known={1: set(), 2: {names[n][0] for n in board.get("known", ())}})
    serve.settle_ids(g)
    MIRROR["touched"] = state   # the other server is handed the board before it answers
    viewer, ctx = board["viewer"], {"server": server, "g": g}
    lines, asked = observe(ctx, viewer, 0, 0)[0], []
    for card in ("c", *version.get("then", ())):
        seat, legal = 1, game.legal_actions(state, 1)
        action = next(a for a in legal if a["kind"] == "play" and a["iid"] == names[card][0])
        while True:
            result(engine_act(ctx, seat, legal.index(action)))
            lines += observe(ctx, viewer, 0, 0)[0]
            if not state["choice"]:
                break
            seat, kind = state["choice"]["seat"], state["choice"]["kind"]
            legal = game.legal_actions(state, seat)
            asked.append(kind)
            action = max(legal, key=lambda a: len(a.get("targets", ())))
            if kind == "order":
                action = next(a for a in legal if a["ids"] == [names[c][0] for c in version["order"]])
            elif kind == "yes_no":
                action = next(a for a in legal if a["yes"] == version.get("yes", True))
            elif kind == "choose" and "pick" in version:
                action = next(a for a in legal if a["targets"] == names[version["pick"]])
    return {"lines": lines, "asked": asked, "state": state}


def board_faults(board: dict) -> tuple[int, list[str]]:
    """How many lines a board's versions were compared on, and what is wrong with them."""
    runs = [play_board(board, version) for version in board["versions"]]
    first, out = runs[0], []
    for run, version in zip(runs[1:], board["versions"][1:]):
        out += [f"{version}: {a[0]} differs at {a[1][max(0, at - 60):at + 60]!r} / {b[1][max(0, at - 60):at + 60]!r}"
                for a, b in zip(first["lines"], run["lines"]) if a != b
                for at in [next((i for i, (x, y) in enumerate(zip(a[1], b[1])) if x != y), 0)]][:3]
        out += [f"{version}: another number of lines"] if len(run["lines"]) != len(first["lines"]) else []
    if len({json.dumps([p["deck"] for p in run["state"]["players"]]) for run in runs}) < 2:
        out.append("the private choice changes no deck, so the board checks nothing")
    events = result(next(text for what, text in reversed(first["lines"]) if what == "events"))["events"]
    told = sorted(e["card"]["number"] for e in events if e["kind"] == "card_moved" and e["card"]
                  and e["reason"] in ("deck_bottom", "draw_effect"))
    out += [f"the viewer was told {told}, not {sorted(board['told'])}"] if told != sorted(board["told"]) else []
    out += [f"nobody was asked {board['asks']}, only {first['asked']}"] if board["asks"] not in first["asked"] else []
    return sum(len(run["lines"]) for run in runs[1:]), out


def board_report() -> int:
    """Play every board, print the totals and the differences; returns how many differences there were."""
    began, found = time.perf_counter(), [(board, *board_faults(board)) for board in BOARDS]
    faults = [(board["name"], fault) for board, _, out in found for fault in out]
    print(f"check_leaks boards: {len(BOARDS)} boards, {sum(len(b['versions']) for b in BOARDS)} versions in "
          f"{time.perf_counter() - began:.1f} s; {sum(lines for _, lines, _ in found)} lines compared")
    for name, fault in faults[:20]:
        print(f"  LEAK {name}: {fault[:300]}")
    print(f"  differences: {len(faults)}")
    return len(faults)


def report(outs: list[dict], label: str, began: float) -> int:
    """Print one layer's totals and its differences; returns how many differences there were."""
    lines = sum(o["lines"] for o in outs)
    kinds = sum((o["kinds"] for o in outs), Counter())
    events = sum((o["events"] for o in outs), Counter())
    codes = sum((o["codes"] for o in outs), Counter())
    stopped = [o for o in outs if o["stopped"]]
    whole = sum(1 for o in outs if not o["stopped"])
    steps = sum(o["reached"] + 1 for o in outs)
    asked = sum(o["cut"] + 1 for o in outs)
    for o in stopped:   # sealed games ask the same questions whatever the hidden cards are: a pair cut short is a leak
        o["differences"].append(f"the other cards changed who is asked or what is allowed: {o['stopped']}")
    differences = [(o, d) for o in outs for d in o["differences"]]
    differences += [(outs[0], d) for d in id_secrecy([o["ids"] for o in outs if "ids" in o])]
    want_kinds, want_events = protocol_kinds()
    print(f"check_leaks {label}: {len(outs)} paired games in {time.perf_counter() - began:.1f} s; {lines} lines compared; "
          f"{sum(o['moved'] for o in outs)} unseen cards moved to a place that held another card, "
          f"{sum(o['replaced'] for o in outs)} replaced by another card")
    print(f"  pairs compared to their cut: {whole}/{len(outs)}; cut short because the other cards changed who is asked or "
          f"what is allowed (each one a leak): {len(stopped)} ({100 * len(stopped) / max(1, len(outs)):.1f}%); steps "
          f"compared {steps}/{asked} ({100 * steps / max(1, asked):.1f}%); deck shuffles given another order: "
          f"{sum(o['reshuffled'] for o in outs)}; times the other seat used its second copy of a card for its first: "
          f"{sum(o['copies'] for o in outs)}; private orderings it made differently: {sum(o['orders'] for o in outs)}")
    again = [o for o in outs if o["redrawn"]]
    print(f"  second games drawn again because the other seat's own answer needs cards in its hand: {len(again)} pairs "
          f"({sum(o['redrawn'] for o in again)} more games); of those compared with one card of that hand held in its "
          f"place: {sum(1 for o in again if o['held'] == 1)}, with more held: {sum(1 for o in again if o['held'] > 1)}")
    if os.environ.get("GRANDLINE_LEAKS_VERBOSE"):
        for o in again:
            print(f"    seed {o['seed']} viewer {o['viewer']} cut {o['cut']} variant {o['variant']}: drawn again "
                  f"{o['redrawn']} times, {o['held']} held")
    for why, count in Counter(o["stopped"].split(" at step ")[0] if o["stopped"].startswith("flow") else
                              "answer not allowed" for o in stopped).most_common(8):
        print(f"    {count} x {why}")
    if os.environ.get("GRANDLINE_LEAKS_VERBOSE"):
        for o in stopped:
            print(f"    seed {o['seed']} viewer {o['viewer']} cut {o['cut']} variant {o['variant']}: {o['stopped']}")
    print(f"  decision kinds {len(set(kinds) & want_kinds)}/{len(want_kinds)}: {dict(kinds.most_common())}")
    print(f"    not reached: {sorted(want_kinds - set(kinds))}")
    print(f"  event kinds {len(set(events) & want_events)}/{len(want_events)}: {dict(events.most_common())}")
    print(f"    not reached: {sorted(want_events - set(events))}")
    print(f"  error codes: {dict(codes.most_common())}")
    if gave_up := sum((o["gave_up"] for o in outs), Counter()):
        print(f"  solo matches given up, by whose decision it was: {dict(gave_up.most_common())}")
    if bots := [o["backs"] for o in outs if "backs" in o]:
        print(f"  moves taken back in Bot Matches, each reply compared: {sum(bots)} in {len(bots)} pairs")
    for o, d in differences[:40]:
        print(f"  LEAK seed {o['seed']} viewer {o['viewer']} cut {o['cut']} variant {o['variant']}: {d[:300]}")
    print(f"  differences: {len(differences)} in {len({(o['seed'], o['viewer'], o['cut'], o['variant']) for o, _ in differences})} pairs")
    return len(differences)


if GAMES <= 0 or PAIRS <= 0 or LAYER not in ("engine", "asked", "orders", "boards", "host", "solo", "all"):
    sys.exit("check_leaks: no pair of games was asked for, so nothing was compared")
BEGAN = time.perf_counter()
CATALOG = result(wire(serve.new_server(), "card_list"))["cards"]
NUMBERS = sorted(c["number"] for c in CATALOG if c["category"] != "leader")
FOUND = 0
if LAYER in ("engine", "all"):
    ENGINE_OUTS = [o for s in range(FIRST_SEED, FIRST_SEED + GAMES)
                   for o in paired_games(s, decks_for(s, CATALOG), NUMBERS, PAIRS)]
    FOUND += report(ENGINE_OUTS, "engine (serve.py)", BEGAN)
if LAYER in ("asked", "all"):
    ASKED_BEGAN = time.perf_counter()
    ASKED_GAMES = GAMES if LAYER == "asked" else max(1, GAMES // 2)
    ASKED_OUTS = [o for s in range(FIRST_SEED, FIRST_SEED + ASKED_GAMES)
                  for o in paired_games(s + ASKED_SHIFT, asked_decks(s + ASKED_SHIFT, CATALOG), NUMBERS, PAIRS)]
    FOUND += report(ASKED_OUTS, "asked (decks whose questions hang on hidden cards)", ASKED_BEGAN)
if LAYER in ("orders", "all"):
    ORDERS_BEGAN = time.perf_counter()
    ORDERS_GAMES = GAMES if LAYER == "orders" else max(1, GAMES // 2)
    ORDERS_OUTS = [o for n in range(FIRST_SEED, FIRST_SEED + ORDERS_GAMES) for s in [ORDERS_SHIFT + ORDERS_FIRST.get(n, n)]
                   for o in paired_games(s, order_decks(s, CATALOG), NUMBERS, PAIRS, order_only=True)]
    FOUND += report(ORDERS_OUTS, "orders (decks that show cards, then move them unseen)", ORDERS_BEGAN)
if LAYER in ("boards", "all"):
    FOUND += board_report()
if LAYER in ("host", "all"):
    HOST_BEGAN = time.perf_counter()
    HOST_GAMES = GAMES if LAYER == "host" else max(4, GAMES // 4)      # one of each way into a room
    HOST_OUTS = [o for s in range(FIRST_SEED, FIRST_SEED + HOST_GAMES)
                 for o in paired_games(s, host_decks(s), NUMBERS, PAIRS, host_start)]
    FOUND += report(HOST_OUTS, "host (browser/rooms.py)", HOST_BEGAN)
if LAYER in ("solo", "all"):
    SOLO_BEGAN = time.perf_counter()
    SOLO_GAMES = GAMES if LAYER == "solo" else max(1, GAMES // 4)
    SOLO_OUTS = [o for s in range(FIRST_SEED, FIRST_SEED + SOLO_GAMES)
                 for o in paired_games(s, host_decks(s + 500_000), NUMBERS, PAIRS, solo_start)]
    FOUND += report(SOLO_OUTS, "solo (browser/gui.py, a person against the computer)", SOLO_BEGAN)
if OTHER_CMD:
    print(f"check_leaks: every line above is from {OTHER_CMD[0]}: {MIRROR['asked'] - MIRROR['own']} replies, "
          f"{MIRROR['own']} more are serve.py's own (a deck given another order inside the answer), {MIRROR['loads']} "
          f"times the game was handed over; replies that differ from serve.py's: {len(MIRROR['differ'])}")
    print("".join(f"  DIFFERS {d}\n" for d in MIRROR["differ"]), end="")
    FOUND += len(MIRROR["differ"])
print(f"check_leaks: {'FAILED' if FOUND else 'passed'}; seeds {FIRST_SEED}..{FIRST_SEED + GAMES - 1}, "
      f"{PAIRS} second games each; {FOUND} differences")
sys.exit(1 if FOUND else 0)
