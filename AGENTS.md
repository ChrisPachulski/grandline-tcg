# Grandline — Agent Guide

Repo-specific contracts that automated tools cannot infer. Run `./check fast` after any edit and `./check full` before shipping.

## Architecture & Hard Boundaries

- **Rules engine (`engine/`)**: Pure Python standard library at runtime (`serve.py` speaks JSON lines over stdin/stdout, one reply line per request line). Dev tooling lives in `.venv` managed by `pyproject.toml` (`uv sync --group dev`).
  - **No hardcoded card numbers** in engine logic (`core.py`, `ops.py`, `game.py`, `ai.py`, `ext_*.py` above `# Self-check`). All card behavior is data in `engine/cards/effects/`. Enforced by `engine/engine2/check.py`.
  - **Functional Python shape**: No classes (except `TypedDict`/`BaseModel`), no `def main`, no `if __name__ == "__main__"`. Gate module-level self-checks behind `if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":`.
  - **Runtime invariants & transcripts**: Every `game.apply()` in `serve.py` runs `core.check_invariants_fast()`. Set `GRANDLINE_REPLAY_DIR=<dir>` to record deterministic replay JSONs (`engine/replay.py <file>` replays them).
- **Wire contract (`engine/PROTOCOL.md`, `engine/serve.py`, `browser/web/types.d.ts`)**:
  - The client **never** decides game rules or legality; all choices come from the engine.
  - A game between two people is sealed, and so is the computer's seat in a solo match (`PROTOCOL.md` sections 2 and 5). A change to what a seat receives must keep `engine/check_leaks.py` at zero differences.
  - Any op, error code, decision kind or event kind change must update both `serve.py` and `browser/web/types.d.ts`, and a new decision kind needs a heading in `prompts` in `browser/web/table.js`. Enforced by `engine/check_contract.py`, except a new op or event kind that only `serve.py` knows: the check can miss those.
- **The level Admiral** exists only on the Rust server (`engine-rs/`); `serve.py` refuses it with `rust_server_only`. A match at that level stays on the table's own engine and only the computer's moves are asked of the Rust server, so saves, replays and rule checks are the same as at any level. `tools/build_admiral.sh` builds it.
- **Client (`browser/`)**: one client, the browser pages in `browser/web/` served by `browser/gui.py` (multiplayer in `browser/rooms.py`).
  - The Mac app (`app/`) is a Tauri 2 shell (`app/src-tauri/src/main.rs`): a static splash (`app/shell/index.html`), then it starts `browser/desktop.py` and opens the page it serves.

## Verification

`./check [fast|properties|mutations|eval|rust|client|full]`. What each tier runs, how long it takes and how to add a step: `HANDBOOK.md`.

- `./check full` is for shipping, never per change, and no test command runs longer than two minutes.
- The Python engine stays the reference; `./check rust` holds the Rust engine (`engine-rs/`) to it and is not part of `fast` or `full`.
- engine2 modules are imported (`-c "import engine2.core"`), never run as files: a file run lets `engine2/types.py` hide the standard library's `types`.
- Steps that run side by side must share nothing: take a port from the system (`--port 0`), and keep files in a temporary folder or under `$HOME`, which is the step's own.
- A browser scenario waits for the page, not for a time: `browser/settle.cjs` (`resized`, `settled`) returns once a new window size is drawn. Something the page shows only briefly is seen and measured in one step in the page.
- A timing gate runs `alone`, before anything is queued. `./check drill` is the runner's own check and must fail.

## Do Not

- Do not copy code, message shapes, or layouts from any other card game client (`PRODUCT.md`).
- Do not stage planning/private files (`implementation-notes.md`, `trial/SPEC.md`, `assets/cards/*`, `tools/faces_source.txt`). The 35 starter pictures already in git stay while the repository is private.

## Docs

- `HANDBOOK.md`: the verification tiers, the step runner, sealed seats and how Admiral is wired.
- `PRODUCT.md`, `DESIGN.md`: product and visual contracts.
- `engine/PROTOCOL.md`: the wire protocol.
- `README.md`: the player's manual and maintenance. `docs/RELEASE.md`: the private release checklist.
