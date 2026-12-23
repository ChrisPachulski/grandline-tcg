"""Self-play through serve.py's JSON-lines protocol (never the engine directly): N seeded AI-against-AI games. At every
decision it tries each offered choice on a copy of the game, checks that each seat's view, waiting decision and events
hide what that seat may not see (against the test-only truth request), then lets the AI play. Usage: selfplay.py
[games=20] [ai level=full] [decks=starter|wide|random|fuzz]; random samples legal 50-card decks across the full pool,
fuzz stresses serve.py with malformed wire frames and invalid requests.
"""

###############
# Imports and constants
###############

import itertools
import json
import os
import random
import shlex
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

SERVE = Path(__file__).resolve().parent / "serve.py"
GAMES = int(sys.argv[1]) if len(sys.argv) > 1 else 20
LEVEL = sys.argv[2] if len(sys.argv) > 2 else "full"
DECK_SET = sys.argv[3] if len(sys.argv) > 3 else "starter"
WIDE_CARDS = [[n, 4] for n in ("OP12-075", "P-046", "EB01-052", "OP06-093", "OP01-098", "OP04-048", "EB02-017",
                               "EB02-024", "OP08-049", "OP01-105", "EB01-053", "OP03-104")] + [["ST01-006", 2]]
DECISION_CAP = 4000                     # decisions before a game counts as unfinished
FIRSTS = (1, 2, None, 1)                # by seed % 4; None: the rolled seat chooses
HIDDEN_KEYS = ("hand", "deck", "life")  # truth areas that can hold hidden cards
OPEN_FROM = ("trash", "leader_area", "character_area", "stage_area", "cost_area", "resolving", "given_don")


###############
# The protocol from the client side
###############


def open_server() -> tuple[subprocess.Popen, Path]:
    """serve.py as a child process; its stderr (engine self-checks) goes to a temp log."""
    log = Path(tempfile.mkstemp(prefix="selfplay-serve-", suffix=".log")[1])
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1"}
    # GRANDLINE_SERVE_CMD points the same checks at another server of the protocol (the Rust engine's)
    cmd = shlex.split(os.environ.get("GRANDLINE_SERVE_CMD", "")) or [sys.executable, str(SERVE)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=log.open("w", encoding="utf-8"), text=True, bufsize=1, env=env)
    return proc, log


def call(proc: subprocess.Popen, ids: Iterator[int], op: str, **params: object) -> dict:
    """One request line out, one reply line back; the reply must carry the request's id."""
    rid = next(ids)
    proc.stdin.write(json.dumps({"id": rid, "op": op, **params}) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError(f"serve.py closed its output (exit {proc.poll()})")
    rep = json.loads(line)
    assert rep["id"] == rid, f"reply id {rep['id']} for request {rid}"
    return rep


def result(rep: dict) -> dict:
    """The result of a reply that must have succeeded."""
    if not rep["ok"]:
        raise RuntimeError(f"{rep['error']['code']}: {rep['error']['message']}")
    return rep["result"]


###############
# What a seat may see
###############


def cards_in(node: object) -> list[dict]:
    """Every object with an int 'id' anywhere in a reply (cards, DON!!, options)."""
    if isinstance(node, list):
        return [c for x in node for c in cards_in(x)]
    if not isinstance(node, dict):
        return []
    own = [node] if isinstance(node.get("id"), int) else []
    return own + [c for v in node.values() for c in cards_in(v)]


def hidden_from(truth: list[dict], viewer: int) -> set[int]:
    """Ids viewer may not know: the other hand, every deck, face-down Life on both sides."""
    other = truth[2 - viewer]
    out = {c["id"] for c in other["hand"]}
    for seat in truth:
        out |= {c["id"] for c in seat["deck"]} | {c["id"] for c in seat["life"] if not c["face_up"]}
    return out


def view_problems(view: dict, truth: list[dict], numbers: dict[int, str], viewer: int) -> list[str]:
    """Ways a seat's view shows too much or differs from the truth."""
    mine, theirs = truth[viewer - 1], truth[2 - viewer]
    out = []
    if view["opponent"]["hand"] is not None or view["opponent"]["hand_count"] != len(theirs["hand"]):
        out.append("the other hand is not a bare count")
    if [c["id"] for c in view["you"]["hand"]] != [c["id"] for c in mine["hand"]]:
        out.append("own hand differs from the truth")
    for side, seat in (("you", mine), ("opponent", theirs)):
        if [x["face_up"] for x in view[side]["life"]] != [c["face_up"] for c in seat["life"]]:
            out.append(f"{side} Life faces differ")
        if view[side]["deck_count"] != len(seat["deck"]):
            out.append(f"{side} deck count differs")
    leaked = {c["id"] for c in cards_in(view)} & hidden_from(truth, viewer)
    out += [f"hidden card id {i} in the view" for i in sorted(leaked)]
    out += [f"id {c['id']} shown as {c['number']}, is {numbers.get(c['id'])}" for c in cards_in(view)
            if c.get("number") and c["number"] != numbers.get(c["id"])]
    return out


def option_problems(ask: dict, truth: list[dict], numbers: dict[int, str], viewer: int, learned: set[int]) -> list[str]:
    """Faces a decision shows its seat: right, and hidden ones only of cards it looked at or searches its own deck for."""
    shown = [c for c in [*ask.get("options", []), ask.get("source") or {}] if c.get("number")]
    hidden, own = hidden_from(truth, viewer), {c["id"] for c in truth[viewer - 1]["deck"]}
    out = [f"option {c['id']} shown as {c['number']}, is {numbers.get(c['id'])}" for c in shown if c["number"] != numbers.get(c["id"])]
    return out + [f"hidden card {c['id']} offered as {c['number']}" for c in shown if ask["kind"] == "pick_cards" and c["id"] in hidden
                  and c["id"] not in learned and not (c.get("searched") and c["id"] in own)]


def event_problems(events: list[dict], truth: list[dict], numbers: dict[int, str], viewer: int,
                   learned: set[int]) -> list[str]:
    """Card numbers in a seat's new events that it could not know, or that differ from the truth."""
    hidden, out = hidden_from(truth, viewer), []
    for e in events:
        if e["kind"] in ("cards_revealed", "cards_looked_at"):
            learned.update(c["id"] for c in e["cards"] or [])
        if e["kind"] == "card_moved" and e["card"] and (e["from"] in OPEN_FROM
                                                        or (e["from"] == "hand" and e["seat"] == viewer)):
            learned.add(e["card"]["id"])
    for e in events:
        for c in cards_in(e):
            if c.get("number") and c["number"] != numbers.get(c["id"]):
                out.append(f"seq {e['seq']}: id {c['id']} shown as {c['number']}, is {numbers.get(c['id'])}")
            if c.get("number") and c["id"] in hidden and c["id"] not in learned:
                out.append(f"seq {e['seq']} {e['kind']}: hidden card {c['id']} shown as {c['number']}")
    seqs = [e["seq"] for e in events]
    return out + (["event seqs out of order"] if seqs != sorted(set(seqs)) else [])


###############
# One game
###############


def random_legal_deck(proc: subprocess.Popen, ids: Iterator[int], cards: list[dict], rng: random.Random) -> dict:
    """Sample a legal 50-card deck across the full card pool and verify it with check_deck."""
    leaders = [c for c in cards if c["category"] == "leader" and not c["banned"]]
    for _ in range(40):
        leader = rng.choice(leaders)
        lcolors = set(leader["colors"])
        pool = [c["number"] for c in cards if c["category"] != "leader" and not c["banned"]
                and set(c["colors"]) <= lcolors]
        if len(pool) < 15:
            continue
        rng.shuffle(pool)
        picked: list[list] = []
        total = 0
        for num in pool:
            take = min(4, 50 - total)
            if take <= 0:
                break
            picked.append([num, take])
            total += take
        if total != 50:
            continue
        spec = {"leader": leader["number"], "cards": picked}
        if result(call(proc, ids, "check_deck", deck=spec))["legal"]:
            return spec
    return {"leader": "ST01-001", "cards": WIDE_CARDS}


def fuzz_protocol(proc: subprocess.Popen, ids: Iterator[int]) -> int:
    """Send malformed JSON, wrong types, unknown ops, stale decisions, and refused requests; assert clean errors."""
    assert proc.stdin is not None and proc.stdout is not None
    raw_bad = ["{broken json", "[]", "42", '"hello"', "null"]
    for bad in raw_bad:
        proc.stdin.write(bad + "\n")
        proc.stdin.flush()
        rep = json.loads(proc.stdout.readline())
        assert not rep["ok"] and rep["error"]["code"] in ("bad_json", "bad_request"), (bad, rep)
    cases = [
        ({"op": "does_not_exist"}, "unknown_op"),
        ({"op": "start", "decks": ["NO-SUCH", "ST-02"]}, "bad_request"),
        ({"op": "start", "seed": "not-an-int"}, "bad_request"),
        ({"op": "view", "game": "missing", "seat": 1}, "no_game"),
        ({"op": "cards", "numbers": ["NO-SUCH"]}, "bad_request"),
        ({"op": "open_table", "port": 0}, "unknown_op"),
    ]
    for req, want in cases:
        rep = call(proc, ids, str(req["op"]), **{k: v for k, v in req.items() if k != "op"})
        assert not rep["ok"] and rep["error"]["code"] == want, (req, rep)
    g = result(call(proc, ids, "start", decks=["ST-01", "ST-02"], seats=["human", "ai"], seed=3, first=1))["game"]
    assert call(proc, ids, "truth", game=g)["error"]["code"] == "truth_not_allowed"
    assert call(proc, ids, "act", game=g, seat=1, choice=999)["error"]["code"] == "bad_choice"
    assert call(proc, ids, "act", game=g, seat=1, choice=True)["error"]["code"] == "bad_choice"
    assert call(proc, ids, "act", game=g, seat=1, choice=0, decision=99)["error"]["code"] == "stale_decision"
    assert call(proc, ids, "act", game=g, seat=2, choice=0)["error"]["code"] == "not_your_decision"
    assert call(proc, ids, "view", game=g, seat=3)["error"]["code"] == "bad_request"
    result(call(proc, ids, "end", game=g))
    return len(raw_bad) + len(cases) + 6


def play_game(proc: subprocess.Popen, ids: Iterator[int], seed: int, catalog: list[dict] | None = None) -> dict:
    """One AI-against-AI game: every choice tried, every view and event checked, the AI's choice played."""
    decks: list = ["ST-01", "ST-02"] if seed % 2 else ["ST-02", "ST-01"]
    if DECK_SET == "wide":
        decks = [{"leader": "ST01-001", "cards": WIDE_CARDS}, {"leader": "ST02-001", "cards": WIDE_CARDS}]
    elif DECK_SET == "random" and catalog is not None:
        rng = random.Random(f"selfplay-random:{seed}")
        decks = [random_legal_deck(proc, ids, catalog, rng), random_legal_deck(proc, ids, catalog, rng)]
    labels = [d if isinstance(d, str) else f"{DECK_SET}-{d['leader']}" for d in decks]
    began = time.perf_counter()
    game = result(call(proc, ids, "start", decks=decks, seats=["ai", "ai"], seed=seed, first=FIRSTS[seed % 4],
                       allow_truth=True))["game"]
    seen, learned = {1: 0, 2: 0}, {1: set(), 2: set()}
    tally, problems, kinds = Counter(), [], Counter()
    for _ in range(DECISION_CAP):
        truth = result(call(proc, ids, "truth", game=game))["seats"]
        numbers = {c["id"]: c["number"] for seat in truth for zone in seat.values() if isinstance(zone, list)
                   for c in zone}
        for viewer in (1, 2):
            view = result(call(proc, ids, "view", game=game, seat=viewer))
            news = result(call(proc, ids, "events", game=game, seat=viewer, since=seen[viewer]))
            seen[viewer] = news["seq"]
            problems += [f"seat {viewer}: {p}" for p in view_problems(view, truth, numbers, viewer)]
            problems += [f"seat {viewer}: {p}" for p in event_problems(news["events"], truth, numbers, viewer,
                                                                       learned[viewer])]
        asks = {s: result(call(proc, ids, "decision", game=game, seat=s)) for s in (1, 2)}
        if asks[1]["kind"] == "game_over":
            view = result(call(proc, ids, "view", game=game, seat=1))
            result(call(proc, ids, "end", game=game))
            return {"seed": seed, "decks": labels, "finished": True, "winner": asks[1]["result"]["winner"],
                    "reason": asks[1]["result"]["reason"], "turns": view["turn"], "tally": tally,
                    "problems": problems, "kinds": kinds, "seconds": time.perf_counter() - began}
        mover = next(s for s in (1, 2) if asks[s]["yours"])
        waiter = asks[3 - mover]
        if waiter["kind"] != "waiting" or "choices" in waiter or cards_in(waiter):
            problems.append(f"seat {3 - mover}: its waiting decision shows more than who decides")
        problems += [f"seat {mover}: {p}" for p in option_problems(asks[mover], truth, numbers, mover, learned[mover])]
        kinds[asks[mover]["kind"]] += 1
        for choice in asks[mover]["choices"]:
            tried = result(call(proc, ids, "try", game=game, seat=mover, choice=choice["n"],
                                decision=asks[mover]["decision"]))
            tally["offered"] += 1
            if not tried["accepted"]:
                tally["refused"] += 1
                problems.append(f"seat {mover} {asks[mover]['kind']}: choice {choice} refused: {tried['error']}")
        result(call(proc, ids, "ai", game=game, level=LEVEL))
        tally["decisions"] += 1
    result(call(proc, ids, "end", game=game))
    return {"seed": seed, "decks": labels, "finished": False, "winner": None, "reason": "decision cap", "turns": None,
            "tally": tally, "problems": problems, "kinds": kinds, "seconds": time.perf_counter() - began}


def safe_game(proc: subprocess.Popen, ids: Iterator[int], seed: int, catalog: list[dict] | None = None) -> dict:
    """play_game, with a crash reported as that game's result."""
    try:
        return play_game(proc, ids, seed, catalog)
    except Exception as err:  # a crash is this game's finding; the next game still runs if the server lives
        return {"seed": seed, "decks": None, "finished": False, "winner": None, "reason": f"crash: {err!r}",
                "turns": None, "tally": Counter(), "problems": [f"crash: {err!r}"], "kinds": Counter(),
                "seconds": 0.0}


###############
# Run: N games through one server, then the report
###############

PROC, LOG = open_server()
IDS = itertools.count(1)
HELLO = result(call(PROC, IDS, "hello"))
FUZZED = fuzz_protocol(PROC, IDS) if DECK_SET == "fuzz" else 0
CATALOG = result(call(PROC, IDS, "card_list"))["cards"] if DECK_SET == "random" else None
RESULTS = []
for SEED in range(1, (0 if DECK_SET == "fuzz" else GAMES) + 1):
    RESULTS.append(safe_game(PROC, IDS, SEED, CATALOG))
    R = RESULTS[-1]
    print(f"seed {SEED:>2} {'-'.join(R['decks'] or ['?'])}: {'finished' if R['finished'] else 'UNFINISHED'}, "
          f"winner seat {R['winner']} ({R['reason']}), turns {R['turns']}, decisions {R['tally']['decisions']}, "
          f"choices tried {R['tally']['offered']}, refused {R['tally']['refused']}, problems {len(R['problems'])}, "
          f"{R['seconds']:.1f} s")
    for PROBLEM in R["problems"][:5]:
        print(f"    {PROBLEM}")
    if PROC.poll() is not None:
        break
PROC.stdin.close()
EXIT = PROC.wait(timeout=60)
TALLY = sum((r["tally"] for r in RESULTS), Counter())
DONE = [r for r in RESULTS if r["finished"]]
WINS = Counter(r["decks"][r["winner"] - 1] if r["winner"] else "draw" for r in DONE)
print(f"selfplay: {len(DONE)}/{GAMES} {DECK_SET} games finished at AI level {LEVEL}; turns avg "
      f"{sum(r['turns'] for r in DONE) / max(1, len(DONE)):.1f} (min {min((r['turns'] for r in DONE), default=0)}, "
      f"max {max((r['turns'] for r in DONE), default=0)}); wins {dict(WINS)}; end reasons "
      f"{dict(Counter(r['reason'] for r in RESULTS))}")
print(f"decisions {TALLY['decisions']} ({dict(sum((r['kinds'] for r in RESULTS), Counter()).most_common())}); "
      f"choices offered and tried {TALLY['offered']}, refused {TALLY['refused']}; hiding or consistency problems "
      f"{sum(len(r['problems']) for r in RESULTS)}; crashes {sum(r['reason'].startswith('crash') for r in RESULTS)}; "
      f"server exit {EXIT}; {sum(r['seconds'] for r in RESULTS):.0f} s in games")
assert EXIT == 0, f"serve.py exited {EXIT}; its log: {LOG}"
if DECK_SET == "fuzz":
    assert FUZZED > 0, "no malformed request was tried"
    print(f"selfplay: protocol fuzz passed ({FUZZED} malformed/invalid cases cleanly rejected)")
else:
    assert len(DONE) == GAMES > 0 and not TALLY["refused"] and not any(r["problems"] for r in RESULTS), "selfplay found faults"
    print("selfplay: self-check passed")
