#!/usr/bin/env bash
# Build the Rust server for this machine and open the table with the level Admiral. Needs Python 3.11 or newer and Rust.
# Anything after the name goes to browser/gui.py: tools/play_admiral.sh --port 9000
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
tools/build_admiral.sh
exec python3 -B browser/gui.py --port 8787 --open "$@"
