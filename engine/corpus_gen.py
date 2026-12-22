"""Recorded random-legal games of the Python reference engine, one JSON line per game, for comparing another engine
action by action: every step keeps the deciding seat, the action taken, how many legal actions were listed, the index
taken, a CRC-32 of the whole legal list and the state digest after the action (engine/replay.py state_digest).

    corpus_gen.py --seeds 1-200 [--decks all|ID,ID,...] [--pair A:B] [--out FILE] [--max-steps N] [--shard I/N]
                  [--no-digests] [--time]

--no-digests plays the same games without hashing the state (for timing the engine alone); --time prints games per
second by wall clock and by CPU time on stderr.

Seeds are a range (1-200) or a list (3,9,27). Decks come from browser/web/formats.json ('all' is every deck there);
each seed draws its own pairing from the given decks unless --pair fixes one. The action taken at each step is
legal[Random(f"rl:{seed}").randrange(len(legal))], so a port with the same generator can also play the game alone.
"""

###############
# Imports and constants
###############

import hashlib
import json
import os
import random
import sys
import time
import zlib
from pathlib import Path

os.environ.setdefault("GRANDLINE_SKIP_CHECKS", "1")
ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))
from engine2 import core, game  # noqa: E402

FORMATS = ENGINE_DIR.parent / "browser" / "web" / "formats.json"
MAX_STEPS = 3000


###############
# Arguments
###############


def flag(name: str, default: str) -> str:
    """The value after --name on the command line, else default."""
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def seed_list(text: str) -> list[int]:
    """'1-200' or '3,9,27' (ranges and single seeds may mix) as a list of seeds."""
    out: list[int] = []
    for part in text.split(","):
        low, _, high = part.partition("-")
        out += list(range(int(low), int(high or low) + 1))
    return out


def deck_table() -> dict[str, dict]:
    """formats.json decks by id whose Leader and cards the engine knows."""
    decks = json.loads(FORMATS.read_text(encoding="utf-8"))["decks"]
    return {d["id"]: d for d in decks if d["leader"] in core.CARDS and all(n in core.CARDS for n, _ in d["cards"])}


def pairing(seed: int, ids: list[str], fixed: str) -> tuple[str, str]:
    """The two decks of a seed: the fixed pair, else a seeded draw of two of the given decks (one deck mirrors)."""
    if fixed:
        a, _, b = fixed.partition(":")
        return a, b
    if len(ids) == 1:
        return ids[0], ids[0]
    a, b = random.Random(f"pair:{seed}").sample(ids, 2)
    return a, b


###############
# One recorded game
###############


def state_digest(state: dict) -> str:
    """engine/replay.py state_digest, word for word (replay.py runs a game when imported, so it is not imported)."""
    raw = json.dumps(state, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def cards_of(deck: dict) -> list[str]:
    """A deck's card numbers, one per copy."""
    return [n for n, k in deck["cards"] for _ in range(k)]


def crc_of(legal: list[dict]) -> int:
    """CRC-32 of the canonical JSON of a legal-action list."""
    return zlib.crc32(json.dumps(legal, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def record_game(seed: int, deck_a: dict, deck_b: dict, max_steps: int, digests: bool = True) -> dict:
    """Play one seeded random-legal game and return its record."""
    first = (None, 1, 2)[seed % 3]
    state = game.new_game(cards_of(deck_a), cards_of(deck_b), deck_a["leader"], deck_b["leader"], seed, first)
    rng = random.Random(f"rl:{seed}")
    steps = []
    start = state_digest(state) if digests else ""
    while state["phase"] != "game_over" and len(steps) < max_steps:
        seat = game.pending(state)["seat"]
        legal = game.legal_actions(state, seat)
        idx = rng.randrange(len(legal))
        game.apply(state, seat, legal[idx])
        steps.append([seat, legal[idx], len(legal), idx, crc_of(legal) if digests else 0,
                      state_digest(state) if digests else ""])
    return {"seed": seed, "first": first, "ids": [deck_a["id"], deck_b["id"]],
            "decks": [{"leader": d["leader"], "cards": cards_of(d)} for d in (deck_a, deck_b)],
            "start": start, "steps": steps, "phase": state["phase"], "winner": state["winner"],
            "reason": state["reason"], "turn": state["turn"], "final": state_digest(state)}


###############
# Entry
###############

TABLE = deck_table()
WANTED = flag("--decks", "all")
IDS = sorted(TABLE) if WANTED == "all" else WANTED.split(",")
SHARD, _, SHARDS = flag("--shard", "0/1").partition("/")
OUT_PATH = flag("--out", "-")
OUT = sys.stdout if OUT_PATH == "-" else open(OUT_PATH, "w", encoding="utf-8")  # noqa: SIM115
STARTED, CPU_STARTED, PLAYED, DECISIONS = time.perf_counter(), time.process_time(), 0, 0
for SEED in seed_list(flag("--seeds", "1-10")):
    if SEED % int(SHARDS) != int(SHARD):
        continue
    A, B = pairing(SEED, IDS, flag("--pair", ""))
    RECORD = record_game(SEED, TABLE[A], TABLE[B], int(flag("--max-steps", str(MAX_STEPS))),
                         "--no-digests" not in sys.argv)
    PLAYED, DECISIONS = PLAYED + 1, DECISIONS + len(RECORD["steps"])
    OUT.write(json.dumps(RECORD, separators=(",", ":")) + "\n")
    OUT.flush()
if "--time" in sys.argv:
    WALL, CPU = time.perf_counter() - STARTED, time.process_time() - CPU_STARTED
    print(f"python: {PLAYED} games, {DECISIONS} decisions, wall {WALL:.3f}s = {PLAYED / WALL:.1f} games/s, "
          f"cpu {CPU:.3f}s = {PLAYED / CPU:.1f} games/s per core", file=sys.stderr)
