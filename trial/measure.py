"""Run one trial app's bench and measure it from outside: CPU, memory, size on disk (trial/SPEC.md, "Bench mode").

`measure.py run <app bundle> <candidate> <label>` opens the app as a double click does (`open -n`, so its window comes
to the front) with GL_BENCH=1 and GL_OUT set, samples
every process the launch brought up (the app's tree and any WebKit helper that was not running before) twice a
second until the app quits, and writes trial/results/<candidate>-<label>.json: the app's own JSON under "app", the
average CPU (percent of one core) and the peak memory (MB) of each bench phase under "outside", and the bundle's size.
A bare run is the self-check (the ps parser, the phase arithmetic).
"""

############### imports and constants

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent                    # trial/
RESULTS = HERE / "results"
STEP_S = 0.5                                              # seconds between samples
LIMIT_S = 90.0                                            # a bench that has not quit by then is stopped
PHASES = (("idle", 0.0, 5.0), ("interact", 5.0, 15.0), ("stress", 15.0, 30.0))
HELPERS = ("com.apple.WebKit",)                           # helper processes the system starts for a web view

############### sampling


def cpu_seconds(text: str) -> float:
    """ps's cumulative CPU time ('M:SS.ss' or 'H:MM:SS') as seconds."""
    parts = [float(p) for p in text.split(":")]
    return sum(p * 60 ** n for n, p in enumerate(reversed(parts)))


def table() -> dict[int, tuple[int, int, float, str]]:
    """Every process now: pid -> (parent pid, resident kB, CPU seconds, command)."""
    out = subprocess.run(["ps", "-axo", "pid=,ppid=,rss=,time=,comm="], capture_output=True, text=True, check=True)
    rows = (line.split(None, 4) for line in out.stdout.splitlines())
    return {int(r[0]): (int(r[1]), int(r[2]), cpu_seconds(r[3]), r[4]) for r in rows if len(r) == 5}


def ours(now: dict[int, tuple[int, int, float, str]], root: int, before: set[int]) -> set[int]:
    """The pids to count: the root's tree, and helper processes that were not running before the launch."""
    tree = {root}
    while True:
        more = {p for p, row in now.items() if row[0] in tree} - tree
        if not more:
            break
        tree |= more
    return tree | {p for p, row in now.items() if p not in before and any(h in row[3] for h in HELPERS)}


def phase_figures(samples: list[tuple[float, float, float]], first_frame_s: float) -> dict[str, dict[str, float]]:
    """Per phase: average CPU as a percent of one core and peak memory in MB, from (time, CPU seconds, kB) samples."""
    figures = {}
    for name, start, end in PHASES:
        inside = [s for s in samples if first_frame_s + start <= s[0] <= first_frame_s + end]
        if len(inside) < 2:
            figures[name] = {"cpu_percent": -1.0, "peak_mb": -1.0}
            continue
        spent = inside[-1][1] - inside[0][1]
        figures[name] = {"cpu_percent": round(100 * spent / (inside[-1][0] - inside[0][0]), 1),
                         "peak_mb": round(max(s[2] for s in inside) / 1024, 1)}
    return figures


def bundle_mb(app: Path) -> float:
    """The bundle's size on disk in MB."""
    out = subprocess.run(["du", "-sk", str(app)], capture_output=True, text=True, check=True)
    return round(int(out.stdout.split()[0]) / 1024, 1)


############### run

ARGS = sys.argv[1:]
assert not ARGS or ARGS[0] == "run" and len(ARGS) == 4, "usage: measure.py run <app bundle> <candidate> <label>"
if ARGS[:1] == ["run"]:
    APP, CANDIDATE, LABEL = Path(ARGS[1]).resolve(), ARGS[2], ARGS[3]
    BINARIES = [p for p in (APP / "Contents" / "MacOS").iterdir() if p.is_file() and os.access(p, os.X_OK)]
    assert len(BINARIES) == 1, f"expected one binary in {APP}, found {BINARIES}"
    APP_JSON = RESULTS / f"{CANDIDATE}-{LABEL}.app.json"
    APP_JSON.unlink(missing_ok=True)
    BEFORE = set(table())
    STARTED = time.monotonic()
    subprocess.run(["open", "-n", "--env", "GL_BENCH=1", "--env", f"GL_OUT={APP_JSON}", str(APP)], check=True)
    SAMPLES, ROOT = [], None
    while time.monotonic() - STARTED < LIMIT_S:
        NOW = table()
        ROOT = ROOT or next((p for p, row in NOW.items() if p not in BEFORE and row[3] == str(BINARIES[0])), None)
        if ROOT is not None and ROOT not in NOW:
            break                                             # the app has quit
        if ROOT is not None:
            MINE = ours(NOW, ROOT, BEFORE)
            SAMPLES.append((time.monotonic() - STARTED, sum(NOW[p][2] for p in MINE), sum(NOW[p][1] for p in MINE)))
        time.sleep(STEP_S)
    else:
        subprocess.run(["kill", str(ROOT)], check=False) if ROOT else None
    assert APP_JSON.is_file(), f"the app wrote no JSON at {APP_JSON} (its process: {ROOT})"
    APP_OUT = json.loads(APP_JSON.read_text())
    RESULT = {"candidate": CANDIDATE, "label": LABEL, "app": APP_OUT, "bundle_mb": bundle_mb(APP),
              "outside": phase_figures(SAMPLES, APP_OUT["first_frame_ms"] / 1000), "samples": len(SAMPLES),
              "ran_s": round(SAMPLES[-1][0], 1) if SAMPLES else 0.0}
    (RESULTS / f"{CANDIDATE}-{LABEL}.json").write_text(json.dumps(RESULT, indent=1) + "\n")
    print(json.dumps({k: RESULT[k] for k in ("candidate", "label", "bundle_mb", "outside", "ran_s")}))

############### self-check

assert cpu_seconds("0:01.50") == 1.5 and cpu_seconds("2:03.25") == 123.25 and cpu_seconds("1:00:00") == 3600.0
CHECK_NOW = {1: (0, 10, 0.0, "launchd"), 50: (1, 2048, 1.0, "/x/app"), 51: (50, 1024, 0.5, "/x/helper"),
             60: (1, 4096, 2.0, "com.apple.WebKit.WebContent"), 61: (1, 512, 9.0, "com.apple.WebKit.GPU")}
assert ours(CHECK_NOW, 50, {1, 61}) == {50, 51, 60}, "tree plus new helpers, not helpers that ran before"
CHECK_SAMPLES = [(t / 2, t / 4, 1024.0 * (1 + t)) for t in range(0, 70)]                 # half a core throughout
CHECK_FIG = phase_figures(CHECK_SAMPLES, 1.0)
assert CHECK_FIG["idle"]["cpu_percent"] == 50.0 and CHECK_FIG["stress"]["cpu_percent"] == 50.0, CHECK_FIG
assert CHECK_FIG["idle"]["peak_mb"] == 13.0, CHECK_FIG                                    # the sample at t = 6.0 s
assert phase_figures([], 0.0)["idle"]["cpu_percent"] == -1.0
assert table()[os.getpid()][3], "ps did not list this process"
print("measure: self-check ok (ps times, the process set, phase figures)")
