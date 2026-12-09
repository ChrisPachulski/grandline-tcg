"""Mutation testing gate for core engine rules and serve.py security guards: copies engine/ into isolated temp
directories, injects targeted high-severity mutants into core.py, game.py, and serve.py, runs the relevant test
harness against each mutant in parallel, and asserts 100% mutant kill rate.
"""

###############
# Imports and constants
###############

import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
DATA_DIRS = ("cards", "data")  # read-only data directories symlinked into mutant sandboxes

# (name, relative_file, target_substring, mutant_substring, check_cmd, skip_checks_env)
MUTANTS: tuple[tuple[str, str, str, str, tuple[str, ...], str], ...] = (
    ("core_don_power", "engine2/core.py",
     'total += 1000 * len(obj["attached_don"])',
     'total += 0 * len(obj["attached_don"])',
     ("engine2/core.py",), "0"),
    ("core_queue_priority", "engine2/core.py",
     'return min(oldest, key=lambda s: (oldest[s], s != state["active"]))',
     'return min(oldest, key=lambda s: (oldest[s], s == state["active"]))',
     ("engine2/core.py",), "0"),
    ("core_deck_out_disabled", "engine2/core.py",
     'lost.setdefault(seat, "deck_out")',
     "pass",
     ("engine2/core.py",), "0"),
    ("game_is_legal_bypass", "engine2/game.py",
     "return action in legal_actions(state, seat)",
     "return True",
     ("engine2/game.py",), "0"),
    ("serve_visible_leak", "serve.py",
     'return (zone in PUBLIC_ZONES or (zone == "hand" and seat == viewer)',
     'return (True or zone in PUBLIC_ZONES or (zone == "hand" and seat == viewer)',
     ("serve.py",), "0"),
    ("serve_moved_leak", "serve.py",
     'return {"id": pid(g, e["iid"]), "number": e["num"]} if seen else None',
     'return {"id": pid(g, e["iid"]), "number": e["num"]}',
     ("selfplay.py", "1", "fast", "starter"), "1"),
    ("serve_guard_unseated_bypass", "serve.py",
     'seated = t is not None and t["guest"] is not None and t["guest"]["who"] is who',
     "seated = True",
     ("check_network_table.py",), "1"),
    ("serve_tell_unseated_leak", "serve.py",
     'mine = s["role"] == "host" or "game" not in note or (t is not None and note["game"] == t["game"] and s is seated)',
     'mine = s["role"] == "host" or "game" not in note or (t is not None and note["game"] == t["game"])',
     ("check_network_table.py",), "1"),
    ("serve_stale_decision_bypass", "serve.py",
     'if "decision" in req and req["decision"] != g["step"]:',
     "if False:",
     ("selfplay.py", "0", "fast", "fuzz"), "1"),
)


###############
# Isolated mutant execution
###############


def make_sandbox(root: Path) -> Path:
    """Copy Python engine sources into root and symlink heavy read-only data directories."""
    eng = root / "engine"
    eng.mkdir(parents=True, exist_ok=True)
    for item in ENGINE_DIR.iterdir():
        if item.name == "__pycache__":
            continue
        dst = eng / item.name
        if item.name in DATA_DIRS:
            dst.symlink_to(item)
        elif item.is_dir():
            shutil.copytree(item, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(item, dst)
    return eng


def run_mutant(spec: tuple[str, str, str, str, tuple[str, ...], str]) -> tuple[str, bool, float, str]:
    """Apply one mutant in an isolated temp dir and verify the targeted test kills it (non-zero exit)."""
    name, rel_file, target, replacement, cmd_rel, skip_env = spec
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=f"grandline-mut-{name}-") as tmp:
        eng = make_sandbox(Path(tmp))
        fpath = eng / rel_file
        src = fpath.read_text(encoding="utf-8")
        assert src.count(target) == 1, f"{name}: expected 1 match for target in {rel_file}, got {src.count(target)}"
        fpath.write_text(src.replace(target, replacement, 1), encoding="utf-8")
        env = {**os.environ, "GRANDLINE_SKIP_CHECKS": skip_env}
        cmd = [sys.executable, str(eng / cmd_rel[0]), *cmd_rel[1:]]
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env, timeout=45)
        dt = time.perf_counter() - started
        killed = proc.returncode != 0
        detail = (proc.stderr or proc.stdout).strip().splitlines()[-1] if (proc.stderr or proc.stdout).strip() else ""
        return name, killed, dt, detail


###############
# Run all mutants in parallel
###############

STARTED = time.perf_counter()
with ThreadPoolExecutor(max_workers=4) as POOL:
    OUTCOMES = list(POOL.map(run_mutant, MUTANTS))

SURVIVORS = [o for o in OUTCOMES if not o[1]]
for NAME, KILLED, DT, DETAIL in OUTCOMES:
    STATUS = "KILLED" if KILLED else "SURVIVED"
    print(f"  [{STATUS}] {NAME:<28} ({DT:.2f}s) {DETAIL[:90]}")

assert not SURVIVORS, f"{len(SURVIVORS)} mutant(s) survived: {[s[0] for s in SURVIVORS]}"
print(f"check_mutations: passed; {len(OUTCOMES)}/{len(OUTCOMES)} mutants killed (100%) in "
      f"{time.perf_counter() - STARTED:.1f}s")
