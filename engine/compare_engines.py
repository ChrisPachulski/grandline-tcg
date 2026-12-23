"""Compare the Rust engine with the Python engine on fresh games: the Python engine plays each seeded game and records
it (engine/corpus_gen.py), the Rust engine replays it action by action (engine-rs: grandline-engine compare) and must
agree at every step on the deciding seat, the number and order of the legal actions (CRC-32 of the whole list), the
action taken and the state digest after it. With --ai the Rust AI must also choose the action the Python AI chose.

    compare_engines.py --seeds 1-200|3,9,27 [--decks all|random|ID,ID,...] [--pair A:B] [--ai LEVEL] [--max-steps N]
                       [--shard I/N] [--sealed 2|1,2] [--keep FILE]

Seeds and decks are corpus_gen.py's: deck ids are those of browser/web/formats.json, each seed draws its pairing from
the given decks unless --pair fixes one, and --decks random builds two decks per seed from the whole card pool.
--keep also writes the recorded games to FILE. The exit code is 0 only when every game matched; the last line printed
is the count of games, matching steps and games with a mismatch. The Rust binary is built first when it is missing.
"""

###############
# Imports and constants
###############

import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
CRATE = ENGINE_DIR.parent / "engine-rs"
BINARY = CRATE / "target" / "release" / "grandline-engine"
PASSED_ON = ("--seeds", "--decks", "--pair", "--ai", "--max-steps", "--shard", "--sealed")

###############
# Entry
###############

if not BINARY.is_file():
    subprocess.run(["cargo", "build", "--release"], cwd=CRATE, check=True)
ARGS = [a for flag in PASSED_ON if flag in sys.argv for a in (flag, sys.argv[sys.argv.index(flag) + 1])]
GENERATOR = subprocess.Popen([sys.executable, str(ENGINE_DIR / "corpus_gen.py"), *ARGS], stdout=subprocess.PIPE)
if "--keep" in sys.argv:
    KEPT = Path(sys.argv[sys.argv.index("--keep") + 1])
    KEPT.write_bytes(GENERATOR.communicate()[0])
    COMPARED = subprocess.run([str(BINARY), "compare", str(KEPT)], check=False)
else:
    COMPARED = subprocess.run([str(BINARY), "compare", "-"], stdin=GENERATOR.stdout, check=False)
    GENERATOR.wait()
if GENERATOR.returncode:
    print(f"compare_engines: the Python recorder failed (exit {GENERATOR.returncode})", file=sys.stderr)
sys.exit(COMPARED.returncode or GENERATOR.returncode)
