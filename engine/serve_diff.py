"""Differential check of the wire protocol: the same request lines go to engine/serve.py and to another server of
the protocol (the Rust one: engine-rs/target/release/grandline-engine serve), and every reply line must be equal,
character for character. Only an 'ai' reply's seconds, the learned level admiral (the Rust server's own) and the wording of bad_json and internal errors may differ.

    serve_diff.py --other "CMD ..." [--games N] [--shuffle-games N] [--solo-games N] [--ai-games N] [--seed S] [--decks starter|formats]

It plays seeded random games through decision, act (by choice number and by answer), try, view, events and truth for
both seats, the same with decks that show cards of a deck and then shuffle it (a card seen there may keep nothing of
what the seat knew: its id goes), then solo games (random answers against the AI) and AI games at the count-bound levels, and the catalogue
and deck-check ops with good and bad requests. The games go round the ways of sealing a seat (SEALINGS): both seats,
none, one, and both with the card ids and the shuffles drawn from different seeds of 128 bits.
"""

###############
# Imports and constants
###############

import json
import os
import random
import shlex
import subprocess
import sys
from pathlib import Path

os.environ["GRANDLINE_SKIP_CHECKS"] = "1"
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))
from engine2 import core  # noqa: E402

SERVE = ENGINE_DIR / "serve.py"
FORMATS = ENGINE_DIR.parent / "browser" / "web" / "formats.json"
LOOSE_CODES = ("bad_json", "internal")  # their messages name the implementation
STEP_CAP = 1500
BIG = 0xC0FFEE_5EA1ED_0123456789ABCDEF
# what a game's start request adds; nothing seals both seats of a game between two people
SEALINGS: tuple[dict, ...] = ({}, {"sealed": []}, {"sealed": [2]}, {"sealed": [1]}, {"sealed": [2, 1, 2], "id_seed": BIG})
SOLO_SEALINGS: tuple[dict, ...] = ({"sealed": [2]}, {}, {"sealed": [2], "id_seed": 5}, {"sealed": [1, 2]})


###############
# Two servers, one request at a time
###############


def flag(name: str, default: str) -> str:
    """The value after --name on the command line, else default."""
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def spawn(cmd: list[str]) -> subprocess.Popen:
    """A server process answering lines on its stdout."""
    env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1"}
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                            env=env)


def ask_raw(proc: subprocess.Popen, line: str) -> str:
    """One request line in, one reply line out."""
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(line + "\n")
    proc.stdin.flush()
    out = proc.stdout.readline()
    if not out:
        raise RuntimeError(f"a server closed its output on {line[:200]}")
    return out.rstrip("\n")


def loosened(text: str) -> str:
    """A reply line without what may differ: an ai reply's seconds, the level only the Rust server has, a loose
    error's message."""
    rep = json.loads(text)
    if isinstance(rep.get("result"), dict):
        rep["result"].pop("seconds", None)
        if "ai_levels" in rep["result"]:
            rep["result"]["ai_levels"] = [level for level in rep["result"]["ai_levels"] if level != "admiral"]
    if not rep.get("ok") and rep.get("error", {}).get("code") in LOOSE_CODES:
        rep["error"]["message"] = ""
    return json.dumps(rep, separators=(",", ":"))


def both(pair: tuple[subprocess.Popen, subprocess.Popen], counts: dict, line: str | None = None,
         **req: object) -> dict:
    """Send one request to both servers, require equal replies, return the parsed reply."""
    counts["id"] += 1
    text = line if line is not None else json.dumps({"id": counts["id"], **req})
    ours, theirs = ask_raw(pair[0], text), ask_raw(pair[1], text)
    if ours != theirs and loosened(ours) != loosened(theirs):
        at = next((i for i, (a, b) in enumerate(zip(ours, theirs)) if a != b), min(len(ours), len(theirs)))
        print(f"serve_diff: replies differ after {counts['id']} requests\nrequest: {text[:600]}\n"
              f"python: ...{ours[max(0, at - 200):at + 300]}\nother:  ...{theirs[max(0, at - 200):at + 300]}")
        sys.exit(1)
    counts["op:" + str(req.get("op", "raw"))] = counts.get("op:" + str(req.get("op", "raw")), 0) + 1
    return json.loads(ours)


###############
# Sessions
###############


def words(node: object) -> list:
    """Every value anywhere in an effect record."""
    if isinstance(node, dict):
        return [x for v in node.values() for x in words(v)]
    return [x for v in node for x in words(v)] if isinstance(node, list) else [node]


def deck_specs(kind: str, rng: random.Random) -> list:
    """Two decks for a start request: the starter ids, two format decks as card lists, or two decks of cards that
    shuffle a deck and cards that show its top."""
    if kind == "starter":
        return rng.sample(["ST-01", "ST-02"], 2)
    if kind == "shuffles":
        ops = {n: {str(x) for a in s["abilities"] for x in words(a)} for n, s in sorted(core.SPECS.items())
               if core.CARDS[n]["category"] != "leader"}
        shuffles = [n for n, found in ops.items() if "shuffle" in found]
        shows = [n for n, found in ops.items() if {"reveal", "deck_top"} <= found and "to_deck" not in found]
        return [{"leader": leader, "cards": [[n, 4] for n in rng.sample(shuffles, 5) + rng.sample(shows, 7)]}
                for leader in ("ST01-001", "ST02-001")]
    decks = json.loads(FORMATS.read_text(encoding="utf-8"))["decks"]
    return [{"leader": d["leader"], "cards": d["cards"]} for d in rng.sample(decks, 2)]


def catalogue(pair: tuple, counts: dict) -> None:
    """The ops that need no game, with good and bad requests."""
    both(pair, counts, op="hello")
    both(pair, counts, op="decks")
    both(pair, counts, op="cards", deck="ST-01")
    both(pair, counts, op="cards", numbers=["OP01-016", "ST01-011", "OP05-119", "OP08-043", "OP13-079"])
    both(pair, counts, op="cards", numbers=["nope"])
    both(pair, counts, op="card_list")
    both(pair, counts, op="check_deck", deck="ST-01")
    both(pair, counts, op="check_deck", deck="ST-99")
    both(pair, counts, op="check_deck", deck={"cards": []})
    both(pair, counts, op="check_deck", deck={"leader": "ST01-001", "cards": [["ST01-002", 5], "OP01-016", "ST02-001"]})
    both(pair, counts, op="check_deck", deck={"leader": "ST01-002", "cards": [["ST01-003", 4]]})
    for deck in json.loads(FORMATS.read_text(encoding="utf-8"))["decks"]:
        both(pair, counts, op="check_deck", deck={"leader": deck["leader"], "cards": deck["cards"]})
    both(pair, counts, op="nope")
    both(pair, counts, op="view", game="g404", seat=1)
    both(pair, counts, op="start", decks=["ST-01"], seats=["human", "ai"])
    both(pair, counts, op="start", decks=["ST-01", "ST-77"])
    both(pair, counts, op="start", seats=["human", "robot"])
    both(pair, counts, op="start", seed="x")
    both(pair, counts, op="start", decks=["ST-01", {"leader": "ST01-002", "cards": ["ST01-003"]}], seed=5)
    both(pair, counts, op="start", decks=["ST-01", "ST-02"], check_decks=True, seed=5)
    both(pair, counts, op="check_deck", deck={"leader": "ST01-001", "cards": [["ST01-002", "2"], ["ST01-003", 1.9]]})
    both(pair, counts, op="check_deck", deck={"leader": "ST01-001", "cards": [["ST01-002"]]})
    both(pair, counts, op="check_deck", deck={"leader": "ST01-001", "cards": [["ST01-002", "x"]]})
    both(pair, counts, op="check_deck", deck={"leader": None, "cards": [7, None, "ST01-002"]})
    both(pair, counts, op="start", seed=1.5)
    odd: tuple[dict, ...] = (
        {"sealed": None}, {"sealed": 2}, {"sealed": [3]}, {"sealed": ["1"]}, {"sealed": [[1]]}, {"id_seed": "x"},
        {"id_seed": None}, {"id_seed": 1.5}, {"sealed": [0, 1]}, {"sealed": [2], "decks": ["ST-01", "ST-77"]})
    for extra in odd:
        both(pair, counts, op="start", seed=5, **extra)
    both(pair, counts, op="end", game=both(pair, counts, op="start", seed=BIG ** 3)["result"]["game"])
    both(pair, counts, op="end", game=both(pair, counts, op="start", seed=-BIG, first=None)["result"]["game"])
    drawn = [json.loads(ask_raw(server, '{"op":"start"}'))["result"]["seed"] for server in pair for _ in range(3)]
    assert len(set(drawn)) == 6 and max(drawn[:3]) >= 2 ** 64 and max(drawn[3:]) >= 2 ** 64, "a drawn seed is short"
    for line in ("[1, 2]", "{nope", "[1 2]", '{"id":1,"op":"hello",}', '{"id":1.5,"op":"hello"}', ' {"id":7,"op":"hello"} ',
                 '{"id":"a\\u00e9\\ud83d\\ude00\\n","op":"hello"}', '{"op":"hello"} x', "01", '{"id":-0.0,"op":"nope"}',
                 '{"id":[1,{"a":null}],"op":"hello","id":3}', '{"id":1e3,"op":"hello"}', "tru", '"\\x"', "{'id':1}"):
        both(pair, counts, line=line)


def human_game(pair: tuple, counts: dict, seed: int, kind: str) -> None:
    """One seeded random game through every per-game op for both seats."""
    rng = random.Random(f"serve-diff:{seed}")
    started = both(pair, counts, op="start", decks=deck_specs(kind, rng), seats=["human", "human"],
                   seed=seed + (BIG if seed % 2 else 0), first=(None, 1, 2)[seed % 3], allow_truth=True,
                   **SEALINGS[seed % len(SEALINGS)])
    game = started["result"]["game"]
    seen = {1: 0, 2: 0}
    both(pair, counts, op="act", game=game, seat=3, choice=0)
    both(pair, counts, op="ai", game=game, level="fast")
    both(pair, counts, op="ai", game=game, level="grandmaster")
    for step in range(STEP_CAP):
        asks = {seat: both(pair, counts, op="decision", game=game, seat=seat)["result"] for seat in (1, 2)}
        if asks[1]["kind"] == "game_over":
            break
        seat = asks[1]["deciding_seat"]
        choices = asks[seat]["choices"]
        pick = rng.choice(choices)
        if step % 7 == 0:
            for viewer in (1, 2):
                both(pair, counts, op="view", game=game, seat=viewer)
        if step % 11 == 0:
            both(pair, counts, op="truth", game=game)
            both(pair, counts, op="truth", game=game, seat=2)
            both(pair, counts, op="try", game=game, seat=seat, choice=pick["n"])
            both(pair, counts, op="act", game=game, seat=3 - seat, choice=0)
            both(pair, counts, op="act", game=game, seat=seat, choice=len(choices) + 3)
            both(pair, counts, op="act", game=game, seat=seat, choice=0, decision=asks[seat]["decision"] + 9)
            both(pair, counts, op="act", game=game, seat=seat, answer={"do": "dance"})
            both(pair, counts, op="act", game=game, seat=seat, answer={"do": "play_card", "card": 7})
            both(pair, counts, op="act", game=game, seat=seat, answer={"do": "pick_cards", "cards": [1, 2, 999]})
        if len(choices) == 1 and choices[0]["do"] in ("no", "skip_trigger"):  # the answer that is not offered
            both(pair, counts, op="act", game=game, seat=seat,
                 answer={"do": "yes" if choices[0]["do"] == "no" else "use_trigger"})
        if step % 2:
            done = both(pair, counts, op="act", game=game, seat=seat, choice=pick["n"], decision=asks[seat]["decision"])
        else:
            done = both(pair, counts, op="act", game=game, seat=seat, answer={k: v for k, v in pick.items() if k != "n"})
        seen[seat] = done["result"]["seq"]
        if any(e["kind"] == "deck_shuffled" for e in done["result"]["events"]):  # which cards each seat still has an id for
            both(pair, counts, op="truth", game=game)
            both(pair, counts, op="truth", game=game, seat=2)
        other = 3 - seat
        seen[other] = both(pair, counts, op="events", game=game, seat=other, since=seen[other])["result"]["seq"]
    for viewer in (1, 2):
        both(pair, counts, op="view", game=game, seat=viewer)
        both(pair, counts, op="events", game=game, seat=viewer, since=0)
    both(pair, counts, op="act", game=game, seat=1, choice=0)
    both(pair, counts, op="end", game=game)
    both(pair, counts, op="end", game=game)
    counts["games"] += 1


def solo_game(pair: tuple, counts: dict, seed: int, level: str, kind: str) -> None:
    """One game of random answers in seat 1 against the AI in seat 2, as a solo host plays it."""
    rng = random.Random(f"serve-diff-solo:{seed}")
    game = both(pair, counts, op="start", decks=deck_specs(kind, rng), seats=["human", "ai"], seed=seed,
                allow_truth=True, **SOLO_SEALINGS[seed % len(SOLO_SEALINGS)])["result"]["game"]
    seen = 0
    for step in range(STEP_CAP):
        ask = both(pair, counts, op="decision", game=game, seat=1)["result"]
        if ask["kind"] == "game_over":
            break
        if ask["yours"]:
            pick = rng.choice(ask["choices"])
            answer: dict = {"choice": pick["n"]} if step % 2 else {"answer": {k: v for k, v in pick.items() if k != "n"}}
            both(pair, counts, op="act", game=game, seat=1, decision=ask["decision"], **answer)
        else:
            both(pair, counts, op="ai", game=game, level=level, capture=step % 2 == 0)
        seen = both(pair, counts, op="events", game=game, seat=1, since=seen)["result"]["seq"]
        both(pair, counts, op="view", game=game, seat=1)
    both(pair, counts, op="truth", game=game)
    both(pair, counts, op="end", game=game)
    counts["solo_games"] += 1


def ai_game(pair: tuple, counts: dict, seed: int, level: str, kind: str) -> None:
    """One game the AI plays for both seats at a count-bound level, then what both seats see of it."""
    rng = random.Random(f"serve-diff-ai:{seed}")
    game = both(pair, counts, op="start", decks=deck_specs(kind, rng), seats=["ai", "ai"], seed=seed,
                allow_truth=True, **SEALINGS[seed % len(SEALINGS)])["result"]["game"]
    both(pair, counts, op="ai", game=game, level=level, capture=True)
    both(pair, counts, op="ai", game=game, level=level, repeat=True)
    for viewer in (1, 2):
        both(pair, counts, op="decision", game=game, seat=viewer)
        both(pair, counts, op="view", game=game, seat=viewer)
        both(pair, counts, op="events", game=game, seat=viewer, since=0)
    both(pair, counts, op="truth", game=game)
    both(pair, counts, op="end", game=game)
    counts["ai_games"] += 1


###############
# Entry
###############

OTHER = shlex.split(flag("--other", str(ENGINE_DIR.parent / "engine-rs" / "target" / "release" / "grandline-engine")
                         + " serve"))
ASKED = {name: int(flag(f"--{name}-games", count)) for name, count in (("shuffle", "0"), ("solo", "2"), ("ai", "2"))}
ASKED["random"] = int(flag("--games", "10"))
if sum(ASKED.values()) <= 0:
    sys.exit("serve_diff: no game was asked for, so nothing was compared")
PAIR = (spawn([sys.executable, str(SERVE)]), spawn(OTHER))
COUNTS: dict = {"id": 0, "games": 0, "solo_games": 0, "ai_games": 0}
BASE = int(flag("--seed", "1"))
KIND = flag("--decks", "formats")
catalogue(PAIR, COUNTS)
for SEED in range(BASE, BASE + ASKED["random"]):
    human_game(PAIR, COUNTS, SEED, KIND)
for SEED in range(BASE, BASE + ASKED["shuffle"]):
    human_game(PAIR, COUNTS, SEED, "shuffles")
for K, SEED in enumerate(range(BASE, BASE + ASKED["solo"])):
    solo_game(PAIR, COUNTS, SEED, ("lesson", "fast", "rookie", "fast:guard", "deckhand:guard", "sailor:pressure", "mate")[K % 7], KIND)
for K, SEED in enumerate(range(BASE, BASE + ASKED["ai"])):
    ai_game(PAIR, COUNTS, SEED, ("fast", "rookie", "lesson", "fast:guard", "deckhand", "sailor", "mate:control")[K % 7], KIND)
for PROC in PAIR:
    assert PROC.stdin is not None
    PROC.stdin.close()
    PROC.wait(timeout=30)
PLAYED = COUNTS["games"] + COUNTS["solo_games"] + COUNTS["ai_games"]
if PLAYED != sum(ASKED.values()):
    sys.exit(f"serve_diff: {PLAYED} games played of the {sum(ASKED.values())} asked for")
print(f"serve_diff: {COUNTS['id']} requests answered alike; {COUNTS['games']} random, {COUNTS['solo_games']} solo and "
      f"{COUNTS['ai_games']} AI games; ops " + ", ".join(f"{k[3:]}={v}" for k, v in sorted(COUNTS.items()) if k.startswith("op:")))
