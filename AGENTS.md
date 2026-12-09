# Grandline — Agent Guide

Repo-specific contracts that automated tools cannot infer. Run `./check fast` after any edit and `./check full` before shipping.

## Architecture & Hard Boundaries

- **Rules engine (`engine/`)**: Pure Python standard library at runtime (`serve.py` speaks JSON lines over stdin/stdout + optional TCP guest socket). Dev tooling lives in `.venv` managed by `pyproject.toml` (`uv sync --group dev`).
  - **No hardcoded card numbers** in engine logic (`core.py`, `ops.py`, `game.py`, `ai.py`, `ext_*.py` above `# Self-check`). All card behavior is data in `engine/cards/effects/`. Enforced by `engine/engine2/check.py`.
  - **Functional Python shape**: No classes (except `TypedDict`/`BaseModel`), no `def main`, no `if __name__ == "__main__"`. Gate module-level self-checks behind `if os.environ.get("GRANDLINE_SKIP_CHECKS") != "1":`.
  - **Runtime invariants & transcripts**: Every `game.apply()` in `serve.py` runs `core.check_invariants_fast()`. Set `GRANDLINE_REPLAY_DIR=<dir>` to record deterministic replay JSONs (`engine/replay.py <file>` replays them).
- **Wire contract (`engine/PROTOCOL.md`, `engine/serve.py`, `app/src/protocol.ts`)**:
  - The client **never** decides game rules or legality; all choices come from the engine.
  - Any op, error code, decision kind, event kind, or push notification change must update both `serve.py` and `app/src/protocol.ts`. Enforced 1:1 by `engine/check_contract.py`.
  - Network table concurrency invariants are formally specified in `docs/formal/NetworkTable.tla` and stress-tested by `engine/check_network_table.py`.
- **Desktop client (`app/`)**: TypeScript + PixiJS 8 (WebGPU) inside Tauri 2 (`app/src-tauri/src/main.rs`).
  - Product & visual contracts live in `PRODUCT.md`, `DESIGN.md`, and `.impeccable/surfaces/`.
  - `app/src/layout.ts` is the sole owner of duel table geometry.
  - No `any`, no `@ts-ignore`, no `!` non-null assertions (enforced by `tsc-rs` + `biome`).

## Verification Tiers

| Command | Time | What it checks |
| :--- | :--- | :--- |
| `./check fast` | ~20s | `ruff`, `pyright` (0 errors, 0 warnings), `tsc-rs`, `biome`, `knip`, `cargo test`, `cargo clippy -D warnings`, TLA+ TLC (`docs/formal/NetworkTable.tla`), `engine/check_contract.py`, `engine/check_network_table.py`, `engine/replay.py`, `selfplay.py 0 fast fuzz`, silent `GRANDLINE_SKIP_CHECKS=1` import speed |
| `./check properties` | ~12s | Full Draft 2020-12 JSON Schema validation of all 2,693 effect specs + Hypothesis property checks (`engine/cards/effects/verify_properties.py`) |
| `./check mutations` | ~10s | Isolated mutation testing of core rules, legality, hidden-info masking, and network-table guards (`engine/check_mutations.py`, 9/9 killed) |
| `./check eval` | ~65s | Deterministic AI win-rate vs random baseline and full-vs-fast latency regression gate (`engine/eval_ai.py`) |
| `./check full` | ~8-12m | Everything above + `engine2/suite.py`, `engine2/check.py` (24 AI games + spec audit), random-deck `selfplay.py`, and Playwright E2E (`cd app && npm run test:e2e`) |

## Do Not

- Do not copy code, message shapes, or layouts from any other card game client (`PRODUCT.md`).
- Do not stage planning/private files (`implementation-notes.md`, `trial/SPEC.md`, `assets/cards/*`, `tools/faces_source.txt`).
