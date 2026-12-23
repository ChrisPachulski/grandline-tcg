"""Checks that a comparison with the Rust engine cannot pass on games nobody recorded: a recorder that fails at once,
that is killed in the middle, that is cut short in the middle of a line, that records fewer games than asked for, or a
command that asks for none must each fail, and the same records whole must pass.

Run as: python3 engine/check_recorder.py (part of ./check rust; engine-rs must be built)
"""

###############
# Imports and constants
###############

import json
import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
BINARY = ENGINE_DIR.parent / "engine-rs" / "target" / "release" / "grandline-engine"
COMPARE = ENGINE_DIR / "compare_engines.py"


###############
# Runs
###############


def replayed(records: str, *flags: str) -> int:
    """The exit code of the Rust side on these records."""
    return subprocess.run([str(BINARY), "compare", "-", *flags], input=records, capture_output=True, text=True,
                          check=False).returncode


def compared(*args: str) -> int:
    """The exit code of compare_engines.py."""
    return subprocess.run([sys.executable, str(COMPARE), *args], capture_output=True, text=True, check=False).returncode


def killed_after(lines: int) -> int:
    """The exit code of the Rust side when the board recorder is killed after so many records, as a shell pipe has it."""
    recorder = subprocess.Popen([sys.executable, str(ENGINE_DIR / "corpus_boards.py")], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
    assert recorder.stdout is not None
    got = "".join(recorder.stdout.readline() for _ in range(lines))
    recorder.kill()
    recorder.wait()
    return replayed(got)


WHOLE = subprocess.run([sys.executable, str(ENGINE_DIR / "corpus_gen.py"), "--seeds", "1-3"], capture_output=True,
                       text=True, check=True).stdout
LINES = WHOLE.splitlines(keepends=True)
assert len(LINES) == 4 and json.loads(LINES[-1]) == {"end": 3}, "corpus_gen.py did not close its records"
assert replayed(WHOLE) == 0 and replayed(WHOLE, "--expect", "3") == 0, "three whole games must pass"
MUST_FAIL = {
    "a recorder that failed at once": replayed(""),
    "a recorder that recorded no game": replayed(LINES[-1].replace("3", "0")),
    "a recorder killed between two games": replayed("".join(LINES[:2])),
    "a recorder killed inside a game": replayed("".join(LINES[:2]) + LINES[2][:len(LINES[2]) // 2]),
    "a game lost on the way": replayed(LINES[0] + LINES[2] + LINES[3]),
    "fewer games than asked for": replayed(WHOLE, "--expect", "4"),
    "the board recorder killed": killed_after(5),
    "no seed asked for": compared("--seeds", "5-4"),
    "no seed in the shard": compared("--seeds", "2-2", "--shard", "1/2"),
    "boards of a card without tests": compared("--boards", "--cards", "NO-SUCH"),
}
PASSED = [name for name, code in MUST_FAIL.items() if code == 0]
assert not PASSED, f"these comparisons passed with nothing, or too little, compared: {PASSED}"
print(f"check_recorder: passed; {len(MUST_FAIL)} incomplete comparisons refused, 3 whole games accepted")
