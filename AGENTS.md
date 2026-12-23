# Grandline — Agent Guide

Repo-specific contracts that automated tools cannot infer. Run `./check fast` after any edit and `./check full` before shipping.

## Architecture & Hard Boundaries

- **Rules engine (`engine/`)**: Pure Python standard library at runtime (`serve.py` speaks JSON lines over stdin/stdout, one reply line per request line). Dev tooling lives in `.venv` managed by `pyproject.toml` (`uv sync --group dev`).
  - **No hardcoded card numbers** in engine logic (`core.py`, `ops.py`, `game.py`, `ai.py`, `ext_*.py` above `# Self-check`). All card behavior is data in `engine/cards/effects/`. Enforced by `engine/engine2/check.py`.
  - **Functional Python shape**: No classes (except `TypedDict`/`BaseModel`), no `def main`, no `if __name__ == "__main__"`. Gate module-level self-checks behind `if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":`.
  - **Runtime invariants & transcripts**: Every `game.apply()` in `serve.py` runs `core.check_invariants_fast()`. Set `GRANDLINE_REPLAY_DIR=<dir>` to record deterministic replay JSONs (`engine/replay.py <file>` replays them).
- **Wire contract (`engine/PROTOCOL.md`, `engine/serve.py`, `browser/web/types.d.ts`)**:
  - The client **never** decides game rules or legality; all choices come from the engine.
  - A game between two people is sealed, and so is the computer's seat in a solo match (`PROTOCOL.md` sections 2 and 5): a sealed seat's hidden cards never decide who is asked, card ids belong to a seat, and nothing a seat receives carries the seed. A question only a sealed seat gets is asked when, and only when, a card the other seat cannot see decides it (`core.sealed_ask`, `core.reads_hidden`). A change to what a seat receives must keep `engine/check_leaks.py` at zero differences.
  - Any op, error code, decision kind or event kind change must update both `serve.py` and `browser/web/types.d.ts`, and a new decision kind needs a heading in `prompts` in `browser/web/table.js`. Enforced by `engine/check_contract.py`, except a new op or event kind that only `serve.py` knows: the check can miss those.
- **The level Admiral** (`engine-rs/src/strong.rs`, weights `engine/engine2/ai_strong.bin`, training in `engine-rs/train/`) exists only on the Rust server; `serve.py` refuses it with `rust_server_only`. In the client a match at that level stays on the table's own engine and only the computer's moves are asked of the Rust server (`browser/ai_worker.py`, `gui.offer_admiral`), so saves, replays and rule checks are the same as at any level. Without a working Rust server the level is not offered. `tools/build_admiral.sh` builds it for this machine, or for the Mac app.
- **Client (`browser/`)**: one client, the browser pages in `browser/web/` served by `browser/gui.py` (multiplayer in `browser/rooms.py`).
  - The Mac app (`app/`) is a Tauri 2 shell (`app/src-tauri/src/main.rs`): a static splash (`app/shell/index.html`), then it starts `browser/desktop.py` and opens the page it serves.
  - Product & visual contracts live in `PRODUCT.md` and `DESIGN.md`.

## Verification Tiers

| Command | Time | What it checks |
| :--- | :--- | :--- |
| `./check fast` | ~60s | `ruff` and `pyright` on `engine/` (0 errors, 0 warnings), `cargo test`, `cargo clippy -D warnings`, `engine/check_contract.py`, `engine/replay.py`, `selfplay.py 0 fast fuzz`, silent `GRANDLINE_SKIP_CHECKS=1` import speed; then the browser client: `ruff` and `pyright` on `browser/*.py`, `tsc-rs` and `tsc` on `browser/web/*.js` as plain global scripts with `browser/web/types.d.ts` (`app/tsconfig.web.json`: allowJs, checkJs, non-strict), and `biome lint` with correctness and suspicious rules (`app/biome.json`) |
| `./check properties` | ~12s | Full Draft 2020-12 JSON Schema validation of all 2,724 effect specs + Hypothesis property checks (`engine/cards/effects/verify_properties.py`) |
| `./check mutations` | ~1.5m | Isolated mutation testing of core rules, legality, hidden-info masking, the stale-decision guard and the leaks the paired-game check found (`engine/check_mutations.py`): each check command must first pass on unmutated code, then 33/33 mutants killed by a failing check (an import or syntax error does not count). engine2 modules are imported (`-c "import engine2.core"`), never run as files: a file run lets `engine2/types.py` hide the standard library's `types` |
| `./check eval` | ~65s | Deterministic AI win-rate vs random baseline and full-vs-fast latency regression gate (`engine/eval_ai.py`) |
| `./check rust` | ~3m | The Rust engine (`engine-rs/`) held to the Python engine, which stays the reference: build and `cargo test`; fresh seeded games replayed action by action with equal legal lists, state digests and events, and equal AI choices (`engine/compare_engines.py`, sealed games with `--sealed`); the board of every scenario test played on the same way (`engine/corpus_boards.py`); `grandline-engine serve` against `serve.py` reply for reply, sealed games included (`engine/serve_diff.py`); a comparison without the games asked for fails (`engine/check_recorder.py`); the contract, replay, fuzz, self-play and hidden-information checks with `GRANDLINE_SERVE_CMD` set to the Rust server. Not part of `fast` or `full` |
| `./check client` | ~5m | Python client tests (`browser/test_*.py`) and every browser scenario (`browser/test_*.cjs`); `./check client-python` runs the Python part alone. CI runs it on both Macs |
| `./check full` | ~8-12m | Everything above + `engine2/suite.py`, `engine2/check.py` (24 AI games + spec audit), random-deck `selfplay.py`, the paired-game hidden-information check (`engine/check_leaks.py 1 12 4 all`: each game twice through `serve.py`, the room host, rematches and concessions included, and the solo table, restored matches included, and with decks that show cards and then move them unseen, the second time under another seed with every card the viewer has not seen somewhere else; any line that differs is a leak), and `./check client` |

Every tier runs its steps side by side in one pool of jobs: one per processor, or `GRANDLINE_CHECK_JOBS=<n>` (`1` runs them one after another). Each step's whole output is printed under its heading, in the order queued, with its wall and processor seconds. Every step runs even after one fails, and the failed ones are listed at the end. A step that has not ended after 1,800 seconds (`GRANDLINE_CHECK_LIMIT=<n>`) is stopped with everything it started and listed as timed out. The times in the table were measured one after another, before the pool.

- `./check client` is one step per test file, each in a home directory of its own; `./check client-browser` runs the browser scenarios alone. `./check full` plays `engine2/check.py`'s 24 games as 8 steps of 3 (`check.py K/8`) and runs `eval_ai.py` as three steps (`random`, `tiers`, `rivals`). `./check rust` builds `engine-rs` in place first, then runs its comparisons side by side.
- A new step is `step "name"` and, on the next line, `par command...`. `alone command...` runs a step in place, beside nothing: a timing gate goes that way, before anything is queued (`time_fast`, `time_eval`), and so does a build the steps after it need. `./check drill` is the runner's own check and must fail (`browser/test_check_runner.py`).
- Steps that run side by side must share nothing: take a port from the system (`--port 0`), and keep files in a temporary folder or under `$HOME`, which is the step's own.
- A browser scenario waits for the page, not for a time: `browser/settle.cjs` (`resized`, `settled`) returns once a new window size is drawn. Something the page shows only briefly is seen and measured in one step in the page.

## Do Not

- Do not copy code, message shapes, or layouts from any other card game client (`PRODUCT.md`).
- Do not stage planning/private files (`implementation-notes.md`, `trial/SPEC.md`, `assets/cards/*`, `tools/faces_source.txt`). The 35 starter pictures already in git stay while the repository is private.
