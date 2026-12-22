"""Hidden-information check by paired games: no seat may learn anything about a card it has not seen.

Each game is played once on serve.py's request path with random legal answers, and everything either seat can ask for is
kept: its decision, its view, its events, the reply to its own answer, and the error texts of requests it may send at
the wrong time. Then, for one seat (the viewer) and a cut step T, a second game is played: the same decks, the same seed,
the same answers up to T, but with every card the viewer has not seen by step T moved to a different hidden place (the
other hand, both decks, face-down Life), each deck shuffle giving a different order, and a few of the other seat's unseen
cards replaced by other cards. The rules entitle the viewer to nothing that tells these two games apart, so every line it
receives up to T must be the same byte for byte: contents, counts, sizes, ordering, ids and error texts. Any difference is
a leak. With `host` the same pairs are also played through browser/rooms.py, the table a friend's browser talks to.

What the viewer "has seen" is decided here from the engine's own state and raw events, not from serve.py's masking.

Usage: check_leaks.py [first seed=1] [games=40] [pairs per game=4] [engine|host|all=all]
Exit code 1 on any difference. The summary lists the decision kinds and event kinds the compared lines reached.
"""

###############
# Imports and constants
###############

import contextlib
import copy
import io
import itertools
import json
import os
import random
import sys
import time
import types
from collections import Counter
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
ROOT = ENGINE_DIR.parent
sys.path.insert(0, str(ENGINE_DIR))
SKIP_BEFORE = os.environ.get("GRANDLINE_SKIP_CHECKS")
os.environ["GRANDLINE_SKIP_CHECKS"] = "1"   # this check drives the engine; the engine's own self-checks run elsewhere
REAL_STDIN = sys.stdin
sys.stdin = io.StringIO("")                 # serve.py serves stdin when it is loaded: give it nothing to serve
with contextlib.redirect_stderr(io.StringIO()):
    import serve
    from engine2 import core, game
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
# The areas every seat may see, written here on purpose and not read from serve.py.
OPEN_AREAS = ("trash", "leader", "characters", "stage", "cost_area", "don_deck", "resolving", "attached")
CARD_KEYS = ("iid", "target", "don")         # engine action fields holding one card
LIST_KEYS = ("targets", "ids", "top", "bottom")
FORMATS = json.loads((ROOT / "browser" / "web" / "formats.json").read_text(encoding="utf-8"))["decks"]
PROTOCOL = (ENGINE_DIR / "PROTOCOL.md").read_text(encoding="utf-8")
FIRSTS = (1, 2, None)


###############
# The wire: one request line in, one reply line out, through serve.py's own reply()
###############


def wire(server: dict, op: str, **params: object) -> str:
    """The reply line serve.py writes for one request line."""
    return json.dumps(serve.reply(server, json.dumps({"id": 0, "op": op, **params})), separators=(",", ":"))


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


def decks_for(seed: int, catalog: list[dict]) -> list[dict]:
    """The two decks of a seed: built decks from the browser's format list, or random ones across the whole card pool."""
    rng = random.Random(f"check-leaks-decks:{seed}")
    if seed % 3 == 0:
        return [random_deck(rng, catalog), random_deck(rng, catalog)]
    return [expand(rng.choice(FORMATS)), expand(rng.choice(FORMATS))]


###############
# What a seat has seen, from the engine's own state and raw events
###############


def tee_events(sink: list[dict]) -> None:
    """Keep the raw events of every game.apply serve.py makes, without changing what it returns."""
    if getattr(game.apply, "teed", None) is not None:
        game.apply.teed = sink                                         # type: ignore[attr-defined]
        return
    inner = game.apply

    def apply(state: dict, seat: int, action: dict) -> list[dict]:
        """game.apply, with its events also kept for the check."""
        events = inner(state, seat, action)
        apply.teed.extend(events)                                      # type: ignore[attr-defined]
        return events

    apply.teed = sink                                                  # type: ignore[attr-defined]
    game.apply = apply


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
    choice = state["choice"]
    if choice and choice["kind"] == "trigger":       # the owner looks at the Life card it may use
        out[choice["seat"]].add(choice["iid"])
    if choice and choice["kind"] == "choose" and not choice.get("hidden"):
        mine = {c["iid"] for c in core.player(state, choice["seat"])["deck"]}   # a search of its own deck shows faces
        out[choice["seat"]].update(i for i in [*choice["options"], choice.get("source")] if i in mine)
    return out


###############
# What a seat can ask for at one step
###############


def observe(server: dict, gid: str, seat: int, since: int, step: int) -> tuple[list[tuple[str, str]], int]:
    """Every line seat can get before the next answer: decision, view, new events and the errors of ill-timed requests."""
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


def start_args(decks: list[dict], seed: int) -> dict:
    """The start request of a seed's game."""
    return {"decks": decks, "seats": ["human", "human"], "seed": SEED_BASE + seed, "first": FIRSTS[seed % 3]}


def pick(rng: random.Random, legal: list[dict]) -> dict:
    """A random legal answer that keeps the game moving: ending the turn or passing is not the usual choice."""
    quiet = [a for a in legal if a["kind"] in ("end_turn", "no_block", "no_counter")]
    loud = [a for a in legal if a not in quiet]
    if loud and quiet and rng.random() < (0.12 if quiet[0]["kind"] == "end_turn" else 0.5):
        return quiet[0]
    return rng.choice(loud or legal)


def first_game(seed: int, decks: list[dict]) -> dict:
    """Play a seed's game to its end (or the step cap) and keep each seat's lines, sightings and the answers given."""
    server, raw = serve.new_server(), []
    tee_events(raw)
    rng = random.Random(f"check-leaks-play:{seed}")
    started = wire(server, "start", **start_args(decks, seed))
    gid = result(started)["game"]
    g = server["games"][gid]
    state = g["state"]
    rec = {"seed": seed, "decks": decks, "started": started, "lines": {1: [], 2: []}, "sights": [], "answers": [],
           "pending": [], "acts": {1: {}, 2: {}}, "shuffles": {}, "origin": {c["iid"]: p["seat"] for p in state["players"]
                                                                              for z in core.ZONES for c in p[z]}}
    since = {1: 0, 2: 0}
    for step in itertools.count():
        rec["sights"].append(seen_now(state, raw))
        mixed = {e["seat"] for e in raw if e["type"] == "shuffle" or (e["type"] == "mulligan" and e["redraw"])}
        if mixed:
            rec["shuffles"][step] = {seat: [c["iid"] for c in core.player(state, seat)["deck"]] for seat in mixed}
        raw.clear()
        pend = game.pending(state)
        rec["pending"].append((pend["seat"], pend["kind"]))
        for seat in (1, 2):
            lines, since[seat] = observe(server, gid, seat, since[seat], step)
            rec["lines"][seat].append(lines)
        if pend["kind"] == "game_over" or step >= STEP_CAP:
            break
        legal = game.legal_actions(state, pend["seat"])
        action = pick(rng, legal)
        rec["answers"].append((pend["seat"], action, (state["choice"] or {}).get("purpose") == "effects"))
        rec["acts"][pend["seat"]][step] = wire(server, "act", game=gid, seat=pend["seat"], choice=legal.index(action),
                                               decision=g["step"])
        assert json.loads(rec["acts"][pend["seat"]][step])["ok"], rec["acts"][pend["seat"]][step]
    for seat in (1, 2):
        rec["lines"][seat][-1].append(("events:all", wire(server, "events", game=gid, seat=seat, since=0)))
    rec["ids"] = dict(g["ids"])
    return rec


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
        _, zone, obj = core.find(state, iid)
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


def reshuffle(state: dict, rec: dict, viewer: int, step: int, cut: int, swap: dict[int, int], rng: random.Random) -> None:
    """A deck shuffled at this step comes out in another order, apart from the cards viewer is shown again by cut."""
    later = set().union(*(rec["sights"][k][viewer] for k in range(step + 1, cut + 1))) if cut > step else set()
    back = {new: old for old, new in swap.items()}
    for seat, order in rec["shuffles"].get(step, {}).items():
        deck = core.player(state, seat)["deck"]
        if [back.get(c["iid"], c["iid"]) for c in deck] != order:
            continue                                     # the second game is no longer card for card the first
        loose = [i for i, old in enumerate(order) if old not in later]
        dealt = list(loose)
        rng.shuffle(dealt)
        cards = [deck[i] for i in dealt]
        for i, card in zip(loose, cards):
            deck[i] = card
        for i in loose:
            swap[order[i]] = deck[i]["iid"]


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


def second_game(rec: dict, viewer: int, cut: int, variant: int, catalog_numbers: list[str]) -> dict:
    """Replay the first game to step cut with viewer's unseen cards elsewhere; compare every line viewer gets."""
    seed = rec["seed"]
    rng = random.Random(f"check-leaks-pair:{seed}:{viewer}:{cut}:{variant}")
    server = serve.new_server()
    tee_events([])
    started = wire(server, "start", **start_args(rec["decks"], seed))
    gid = result(started)["game"]
    g = server["games"][gid]
    state = g["state"]
    free = unseen_until(rec, viewer, cut)
    swap = rearrange(state, free, rng)
    moved = sum(1 for old, new in swap.items() if core.find(state, new)[2]["num"] != rec["nums"][old])
    pool = sorted(set(rec["decks"][0]["cards"] + rec["decks"][1]["cards"])) + rng.sample(catalog_numbers, 6)
    replaced = replace_some(state, free, 3 - viewer, rng, pool) if variant % 2 else 0
    out = {"seed": seed, "viewer": viewer, "cut": cut, "variant": variant, "moved": moved, "replaced": replaced,
           "reached": 0, "stopped": None, "differences": [], "lines": 0, "kinds": Counter(), "events": Counter(),
           "codes": Counter()}
    if started != rec["started"]:
        out["differences"].append(f"start: {first_difference(json.loads(rec['started']), json.loads(started))}")
    since = 0
    for step in range(cut + 1):
        pend = game.pending(state)
        if (pend["seat"], pend["kind"]) != rec["pending"][step]:
            out["stopped"] = (f"flow: {rec['pending'][step]} became {(pend['seat'], pend['kind'])} at step {step} after "
                              f"{rec['answers'][step - 1][1] if step else None}")
            break
        lines, since = observe(server, gid, viewer, since, step)
        if step == len(rec["lines"][viewer]) - 1:
            lines.append(("events:all", wire(server, "events", game=gid, seat=viewer, since=0)))
        compare(out, rec["lines"][viewer][step], lines, step)
        out["reached"] = step
        if step == cut or step >= len(rec["answers"]):
            break
        seat, action, effects = rec["answers"][step]
        mine = translate(action, swap, effects)
        legal = game.legal_actions(state, seat)
        if mine in legal:
            sent = wire(server, "act", game=gid, seat=seat, choice=legal.index(mine), decision=g["step"])
        elif game.is_legal(state, seat, mine):
            sent = wire(server, "act", game=gid, seat=seat, answer=serve.choice_out(g, seat, mine), decision=g["step"])
        else:
            out["stopped"] = f"answer: step {step} {action['kind']} is not allowed with the other cards"
            break
        if seat == viewer:
            compare(out, [("act", rec["acts"][viewer][step])], [("act", sent)], step)
        elif not json.loads(sent)["ok"]:
            out["stopped"] = f"answer: step {step} refused: {json.loads(sent)['error']['message'][:80]}"
            break
        reshuffle(state, rec, viewer, step + 1, cut, swap, rng)
    return out


def compare(out: dict, first: list[tuple[str, str]], second: list[tuple[str, str]], step: int) -> None:
    """Count the lines of one step and note every one that is not byte for byte the first game's."""
    if [name for name, _ in first] != [name for name, _ in second]:
        out["differences"].append(f"step {step}: requests {[n for n, _ in first]} against {[n for n, _ in second]}")
        return
    for (name, a), (_, b) in zip(first, second):
        out["lines"] += 1
        rep = json.loads(a)
        if name == "decision" and rep["ok"]:
            out["kinds"][rep["result"]["kind"]] += 1
        if name in ("events", "act") and rep["ok"]:
            out["events"].update(e["kind"] for e in rep["result"]["events"])
        if not rep["ok"]:
            out["codes"][rep["error"]["code"]] += 1
        if a != b:
            what = "length" if len(a) != len(b) else "content"
            out["differences"].append(f"step {step} {name} ({what}): {first_difference(rep, json.loads(b))}")


###############
# Run
###############


def protocol_kinds() -> tuple[set[str], set[str]]:
    """The decision kinds and event kinds PROTOCOL.md names in its section 5 and 6 tables."""
    decisions = PROTOCOL.split("| kind | what to draw |")[1].split("\n\n")[0]
    events = PROTOCOL.split("| kind | fields | hidden information |")[1].split("\n\n")[0]
    names = lambda block: {n for row in block.splitlines()[1:] if row.startswith("| `")
                           for n in row.split("|")[1].replace("`", "").replace(" ", "").split(",")}
    return names(decisions), names(events)


def engine_pairs(seed: int, catalog: list[dict], numbers: list[str], pairs: int) -> list[dict]:
    """A seed's first game, then its second games: both viewers, cuts spread over the game."""
    rec = first_game(seed, decks_for(seed, catalog))
    rec["nums"] = {}
    probe = serve.new_server()
    for p in probe["games"][result(wire(probe, "start", **start_args(rec["decks"], seed)))["game"]]["state"]["players"]:
        rec["nums"].update({c["iid"]: c["num"] for z in core.ZONES for c in p[z]})
    last = len(rec["answers"])
    rng = random.Random(f"check-leaks-cuts:{seed}")
    out = []
    for n in range(pairs):
        cut = last if n < 2 else rng.randint(1, max(1, last))
        out.append(second_game(rec, 1 + n % 2, cut, n, numbers))
    return out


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
    differences = [(o, d) for o in outs for d in o["differences"]]
    want_kinds, want_events = protocol_kinds()
    print(f"check_leaks {label}: {len(outs)} paired games in {time.perf_counter() - began:.1f} s; {lines} lines compared; "
          f"{sum(o['moved'] for o in outs)} unseen cards moved to a place that held another card, "
          f"{sum(o['replaced'] for o in outs)} replaced by another card")
    print(f"  pairs compared to their cut: {whole}/{len(outs)}; cut short because the other cards changed what the rules "
          f"allow: {len(stopped)} ({100 * len(stopped) / max(1, len(outs)):.1f}%); steps compared {steps}/{asked} "
          f"({100 * steps / max(1, asked):.1f}%)")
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
    for o, d in differences[:40]:
        print(f"  LEAK seed {o['seed']} viewer {o['viewer']} cut {o['cut']} variant {o['variant']}: {d[:300]}")
    print(f"  differences: {len(differences)} in {len({(o['seed'], o['viewer'], o['cut'], o['variant']) for o, _ in differences})} pairs")
    return len(differences)


BEGAN = time.perf_counter()
CATALOG = result(wire(serve.new_server(), "card_list"))["cards"]
NUMBERS = sorted(c["number"] for c in CATALOG if c["category"] != "leader")
FOUND = 0
if LAYER in ("engine", "all"):
    ENGINE_OUTS = [o for s in range(FIRST_SEED, FIRST_SEED + GAMES) for o in engine_pairs(s, CATALOG, NUMBERS, PAIRS)]
    FOUND += report(ENGINE_OUTS, "engine (serve.py)", BEGAN)
print(f"check_leaks: {'FAILED' if FOUND else 'passed'}; seeds {FIRST_SEED}..{FIRST_SEED + GAMES - 1}, "
      f"{PAIRS} second games each; {FOUND} differences")
sys.exit(1 if FOUND else 0)
