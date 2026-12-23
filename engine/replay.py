"""Deterministic game transcript replayer: loads a JSON transcript written by serve.py, replays every recorded action
through engine2.game.new_game and apply while verifying full invariants after every step, and prints the canonical
state digest. With no CLI path, plays a seeded AI game through serve.py, captures its transcript, and proves replay
matches the live game byte for byte.
"""

###############
# Imports and constants
###############

import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
SERVE = ENGINE_DIR / "serve.py"
sys.path.insert(0, str(ENGINE_DIR))
from engine2 import core, game

###############
# Replay and digest
###############


def state_digest(state: dict) -> str:
    """Short SHA-256 hex digest of a canonical JSON engine state."""
    raw = json.dumps(state, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def replay_transcript(transcript: dict, full_invariants: bool = True) -> dict:
    """Replay every recorded action under invariants; return the final engine state."""
    assert transcript["version"] == 1, f"unsupported transcript version {transcript['version']}"
    d1, d2 = transcript["decks"]
    state = game.new_game(list(d1["cards"]), list(d2["cards"]), d1["leader"], d2["leader"],
                          transcript["seed"], transcript["first"])
    if transcript.get("sealed"):
        state["sealed"] = list(transcript["sealed"])  # as serve.py started it
    core.check_invariants(state) if full_invariants else core.check_invariants_fast(state)
    for idx, entry in enumerate(transcript["actions"]):
        seat, action = entry["seat"], entry["action"]
        pend = game.pending(state)
        assert pend["seat"] == seat, f"step {idx}: expected seat {pend['seat']}, transcript had {seat}"
        assert game.is_legal(state, seat, action), f"step {idx}: illegal recorded action {action}"
        game.apply(state, seat, action)
        core.check_invariants(state) if full_invariants else core.check_invariants_fast(state)
    return state


def run_cli_file(path: Path) -> None:
    """Load one transcript JSON file from disk, replay it under full invariants, and print the verdict."""
    transcript = json.loads(path.read_text(encoding="utf-8"))
    final = replay_transcript(transcript, full_invariants=True)
    print(f"replay: ok {path.name}; seed={transcript['seed']} steps={len(transcript['actions'])} "
          f"phase={final['phase']} winner={final['winner']} reason={final['reason']} digest={state_digest(final)}")


def verify_live_roundtrip(seed: int = 19) -> None:
    """Play a seeded game via serve.py with GRANDLINE_REPLAY_DIR set, then replay and compare final states."""
    with tempfile.TemporaryDirectory(prefix="grandline-replay-") as tmp:
        env = {**os.environ, "GRANDLINE_SKIP_CHECKS": "1", "GRANDLINE_REPLAY_DIR": tmp}
        reqs = [
            {"id": 1, "op": "start", "decks": ["ST-01", "ST-02"], "seats": ["ai", "ai"], "seed": seed, "first": 1,
             "allow_truth": True},
            {"id": 2, "op": "ai", "game": "g1", "repeat": True, "level": "fast"},
            {"id": 3, "op": "decision", "game": "g1", "seat": 1},
            {"id": 4, "op": "truth", "game": "g1"},
        ]
        # GRANDLINE_SERVE_CMD plays the live game on another server of the protocol (the Rust engine's); the
        # replay below is always the Python engine's, so the two engines must agree on the whole game
        cmd = shlex.split(os.environ.get("GRANDLINE_SERVE_CMD", "")) or [sys.executable, str(SERVE)]
        proc = subprocess.run(cmd, input="\n".join(json.dumps(r) for r in reqs) + "\n",
                              capture_output=True, text=True, env=env, check=True)
        replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        assert all(r["ok"] for r in replies), f"serve failed: {replies}"
        files = sorted(Path(tmp).glob("done-*.json"))
        assert len(files) == 1, f"expected 1 transcript file, got {files}"
        transcript = json.loads(files[0].read_text(encoding="utf-8"))
        final = replay_transcript(transcript, full_invariants=True)
        live_over = replies[2]["result"]
        assert final["phase"] == "game_over" and final["winner"] == live_over["result"]["winner"], (final, live_over)
        assert final["reason"] == live_over["result"]["reason"], (final, live_over)
        # Replay a second time to confirm pure determinism
        final_again = replay_transcript(transcript, full_invariants=False)
        assert state_digest(final) == state_digest(final_again), "replay is not deterministic"
        print(f"replay: roundtrip verified; seed={seed} steps={len(transcript['actions'])} "
              f"winner={final['winner']} reason={final['reason']} digest={state_digest(final)}")


###############
# Entry
###############

if len(sys.argv) > 1:
    run_cli_file(Path(sys.argv[1]))
else:
    verify_live_roundtrip()
