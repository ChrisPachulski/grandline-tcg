# Grandline handbook

How the checks are run and how two parts of the engine are wired. The rules an agent must keep are in `AGENTS.md`; this file is the detail behind them.

## Verification tiers

| Command | Time | What it checks |
| :--- | :--- | :--- |
| `./check fast` | ~60s | `ruff` and `pyright` on `engine/` (0 errors, 0 warnings), `cargo test`, `cargo clippy -D warnings`, `engine/check_contract.py`, `engine/replay.py`, `selfplay.py 0 fast fuzz`, silent `GRANDLINE_SKIP_CHECKS=1` import speed; then the browser client: `ruff` and `pyright` on `browser/*.py`, `tsc-rs` and `tsc` on `browser/web/*.js` as plain global scripts with `browser/web/types.d.ts` (`app/tsconfig.web.json`: allowJs, checkJs, non-strict), and `biome lint` with correctness and suspicious rules (`app/biome.json`) |
| `./check properties` | ~12s | Full Draft 2020-12 JSON Schema validation of all 2,724 effect specs + Hypothesis property checks (`engine/cards/effects/verify_properties.py`) |
| `./check mutations` | ~1.5m | Isolated mutation testing of core rules, legality, hidden-info masking, the stale-decision guard and the leaks the paired-game check found (`engine/check_mutations.py`): each check command must first pass on unmutated code, then 41/41 mutants killed by a failing check (an import or syntax error does not count). engine2 modules are imported (`-c "import engine2.core"`), never run as files: a file run lets `engine2/types.py` hide the standard library's `types` |
| `./check eval` | ~65s | Deterministic AI win-rate vs random baseline and full-vs-fast latency regression gate (`engine/eval_ai.py`) |
| `./check rust` | ~3m | The Rust engine (`engine-rs/`) held to the Python engine, which stays the reference: build and `cargo test`; fresh seeded games replayed action by action with equal legal lists, state digests and events, and equal AI choices (`engine/compare_engines.py`, sealed games with `--sealed`); the board of every scenario test played on the same way (`engine/corpus_boards.py`); `grandline-engine serve` against `serve.py` reply for reply, sealed games included (`engine/serve_diff.py`); a comparison without the games asked for fails (`engine/check_recorder.py`); the contract, replay, fuzz, self-play and hidden-information checks with `GRANDLINE_SERVE_CMD` set to the Rust server. Not part of `fast` or `full` |
| `./check client` | ~5m | Python client tests (`browser/test_*.py`) and every browser scenario (`browser/test_*.cjs`); `./check client-python` runs the Python part alone |
| `./check full` | ~8-12m | Everything above + `engine2/suite.py`, `engine2/check.py` (24 AI games + spec audit), random-deck `selfplay.py`, the paired-game hidden-information check (`engine/check_leaks.py 1 12 4 all`: each game twice through `serve.py`, the room host, rematches and concessions included, and the solo table, restored and conceded matches and Bot Matches with moves taken back included, and with decks that show cards and then move them unseen, the second time under another seed with every card the viewer has not seen somewhere else; any line that differs is a leak), and `./check client` |
| `./check ci` | see CI | What the workflow runs on one of GitHub's Macs when someone starts it (`gh workflow run CI`): `./check full` without the paired-game hidden-information check, as one pool |

Every tier runs its steps side by side in one pool of jobs: one per processor, or `GRANDLINE_CHECK_JOBS=<n>` (`1` runs them one after another). Each step's whole output is printed under its heading, in the order queued, with its wall and processor seconds. Every step runs even after one fails, and the failed ones are listed at the end. A step that has not ended after 1,800 seconds (`GRANDLINE_CHECK_LIMIT=<n>`) is stopped with everything it started and listed as timed out. The times in the table were measured one after another, before the pool.

- `./check client` is one step per test file (`test_large.cjs` is two, one for each view of the table), each in a home directory of its own; `./check client-browser` runs the browser scenarios alone. `./check full` plays `engine2/check.py`'s 24 games as 8 steps of 3 (`check.py K/8`) and runs `eval_ai.py` as three steps (`random`, `tiers`, `rivals`). `./check rust` builds `engine-rs` in place first, then runs its comparisons side by side.
- A new step is `step "name"` and, on the next line, `par command...`. `alone command...` runs a step in place, beside nothing: a timing gate goes that way, before anything is queued (`time_fast`, `time_eval`), and so does a build the steps after it need. `./check drill` is the runner's own check and must fail (`browser/test_check_runner.py`).
- Steps that run side by side must share nothing: take a port from the system (`--port 0`), and keep files in a temporary folder or under `$HOME`, which is the step's own.
- A browser scenario waits for the page, not for a time: `browser/settle.cjs` (`resized`, `settled`) returns once a new window size is drawn. Something the page shows only briefly is seen and measured in one step in the page.

## Sealed seats

This is not the event players know as Sealed: in code a run of that is a pool (`browser/pools.py`, `browser/web/pool.js`).

A game between two people is sealed, and so is the computer's seat in a solo match (`PROTOCOL.md` sections 2 and 5): a sealed seat's hidden cards never decide who is asked, card ids belong to a seat, and nothing a seat receives carries the seed. A question only a sealed seat gets is asked when, and only when, a card the other seat cannot see decides it (`core.sealed_ask`, `core.reads_hidden`). A change to what a seat receives must keep `engine/check_leaks.py` at zero differences.

## Reviewing a finished solo game

`browser/replays.py` validates the original recording. Read-only replay and attack comparisons can use a disposable Rust
process and fall back to the reference engine on failure. The original recording proof and pre-attack position checks still
apply. `browser/study.py` issues short-lived, captain-bound tickets only after verification. Practice has its own process,
game IDs and lock. Its controller never calls the host’s result, reward or save paths. It rebuilds the prefix from the
recorded answers and asks the usual opponent to play on. An unavailable Admiral falls back to Captain in practice.

Hosts with a verified native engine can run the isolated practice desk there. It gets its own process and checks
the protocol, card count and available levels at launch. The regular engine handles startup failure and recovery.
Recovery replays the accepted moves and checks their proofs. The live game stays on its original server.

The browser uses `/replay` for practice, analysis and hints. Hints apply to the current human decision in a Bot Match,
replay practice or an explicitly assisted Harbor Cup. The ordinary guide matches Admiral's suggestion to an offered index.
Review is optional and restricted to games the rules engine finished. The sample in `browser/web/study-example.json`
holds an actual recording with its initial step. It has no captain or device data.

Run the `test_study*.py` and `test_move_guide.py` tests for isolation, suggestions, private searches in both seats and
the two engines. The browser
walks in `test_study.cjs`, `test_study_history.cjs` and `test_move_guide.cjs` cover both entry points, returning during
an in-flight action, touch, keyboard, optional analysis, card searches and different table sizes.

## Arena practice

`grandline-engine forecast` reads one local snapshot from stdin and exits. The host builds the snapshot from the
accepted actions. The helper rebuilds the decision, samples the information hidden from seat one and returns only
options already offered and aggregate projections. It adds no server operation. The quick policy plays both sides
on 40 paired deals per candidate. The initial shortlist includes up to eight candidates plus passing where available.
The player can ask about another legal choice. The close-call margin is the larger of three percentage points and
two standard errors of the paired differences. The Python host checks identity and bounds before returning an estimate.
If the model or helper is unavailable, the normal guide remains usable.

Cup entry checks ownership and list legality under the live lock. A separate practice engine deals the rounds and
keeps the deadline on the host's monotonic clock. The browser retains a tab-local ticket. An owner can request a
recording only after that round ends. All practice workspaces together hold up to twelve tickets, expiring after
two idle hours or eviction. The host keeps neither cup standings nor cup games in the captain's real match history.

The twelve exercises use six finished local recordings in `study-example.json` and `study-exercises.json`. A saved
personal challenge stores a reference to a kept match and a decision. Reopening it verifies the match again.
Training results, the event date and a deck identifier are local to the browser and captain. The planner matches
the Leader in the selected list to the captain's recent results, using the same exclusions as Records. It resolves
the selected list again for cup setup. Only the host can admit the deck. Draw odds uses combinations of the
actual card counts, with a separate full shuffle if a missed hand is redrawn.

- `./check rust` includes the forecast test, which changes the hidden cards and checks the complete projections.
- `browser/test_live_coach.py` and `browser/test_harbor_cup.py` exercise the host restrictions, sample positions,
  clocks and linked profiles. Their browser scenarios use the same names with `.cjs`.
- `browser/test_arenas.cjs` covers cameras, play, mobile controls and fallback. `browser/test_training.cjs`
  checks challenge timing, schedule and return to a saved decision. `browser/test_draw_odds.cjs` verifies the
  count against enumerated hands. The client runner discovers each file.

## The level Admiral

**The level Admiral** (`engine-rs/src/strong.rs`, weights `engine/engine2/ai_strong.bin`, training in `engine-rs/train/`) exists only on the Rust server; `serve.py` refuses it with `rust_server_only`. In the client a match at that level stays on the table's own engine and only the computer's moves are asked of the Rust server (`browser/ai_worker.py`, `gui.offer_admiral`), so saves, replays and rule checks are the same as at any level. Without a working Rust server the level is not offered. `tools/build_admiral.sh` builds it for this machine, or for the Mac app.
