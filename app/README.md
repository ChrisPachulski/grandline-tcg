# Grandline: the duel against the AI (stage 1, functional skeleton)

A private One Piece Card Game client. Tauri 2 shell (Rust) around the system web view; screens in TypeScript
(type-checked with tsc-rs, strict); the table drawn by PixiJS 8 on WebGPU with MSAA off; the rules engine is
`engine/serve.py`, run as a child process and spoken to in JSON lines (`engine/PROTOCOL.md`, protocol 1). The client
knows no rule: every choice it offers is one the engine listed.

You play ST-01 (seat 1) against the engine's AI on ST-02 (seat 2).

## Run it in the app

```sh
cd app
npm install                                    # once
npm run tauri build -- --target x86_64-apple-darwin
open "src-tauri/target/x86_64-apple-darwin/release/bundle/macos/Grandline.app"
```

The app starts the engine when it opens (about 6 s of engine self-checks, shown on the start screen), and stops it
when it quits (stdin closed, killed after 2 s if it lingers; also on Cmd-Q and closing the window). The engine's
stderr goes to `~/Library/Logs/dev.grandline.client/engine.log`.

Settings (start screen, "Settings"; saved to `~/Library/Application Support/dev.grandline.client/settings.json`):

| setting | default (built from the home folder at run time) | environment override |
|---|---|---|
| Python | `~/anaconda3/bin/python3` | `GRANDLINE_PYTHON` |
| Engine | `~/grandline-game/engine/serve.py` | `GRANDLINE_ENGINE` |
| Card images folder | `~/grandline-game/assets/cards` (`<card number>.jpg`) | `GRANDLINE_CARDS` |

Saving restarts the engine with the new paths and reloads the screen (a game in progress is dropped). A face missing from
the folder is drawn as a plain card with its name and number. The folder holds every card's face and, in `thumbs/`,
a 300-wide copy for grids (`cards://localhost/thumbs/<card number>.jpg`): `~/anaconda3/bin/python3 tools/import_faces.py`
(from the project folder) makes both from the art library named in `tools/faces_source.txt` or `GRANDLINE_ART`, and
keeps files already made. Only the ST-01 and ST-02 faces and `DON.jpg` are in git.

The player's saved decks are one JSON file beside the settings (`decks.json`; `GRANDLINE_DECKS` names another). The
browser bridge keeps its own under its temporary folder (`--decks FILE` names another), so each bridge run starts
with none.

Scripted run (used for proof (c)): `GL_AUTOPLAY=2 GL_OUT=/abs/dir GL_SEED=7 .../Grandline.app/Contents/MacOS/grandline`
starts a game, clicks one of the offered controls at random (dispatching the same click events the mouse makes)
until both players have had two turns, writes `app-run.json` (log, clicks, decisions, renderer) and `app-table.png`
(the canvas) to `GL_OUT`, and quits. The web view stops animation frames while the display sleeps; the table then
finishes motions on a slow timer, so wrap a scripted run in `caffeinate -u` to watch it.

## Run it in a browser

```sh
npm run build                      # tsc-rs on both projects, then vite build into dist/
npm run bridge                     # node bridge/bridge.ts: http://127.0.0.1:1430
```

The bridge (TypeScript on Node 24, no compile step) serves `dist/`, the card folder at `/cards/` (a JSON list at
`/cards/`), the settings at `/settings`, and a WebSocket at `/engine` that starts one `serve.py` per connection and
relays its lines both ways. Flags: `--port --python --engine --cards --dist` (or the same environment variables).
For live editing: run the bridge, then `npm run dev` (Vite on 1420 proxies `/engine`, `/cards` and `/settings` to it).

Page parameters, for tests: `?speed=0.08` (animation speed factor), `?level=fast` (pre-selects the fast AI),
`?decks=<JSON [deck, deck]>` (other decks; the start screen still says ST-01 against ST-02).

## Tests

```sh
npm run typecheck                  # tsc-rs -p tsconfig.json (screens) and tsconfig.node.json (bridge, tests)
npm run build && npx playwright test
```

`tests/duel.spec.ts` (Playwright 1.64.1 with its Chromium 1248 build, already in the Playwright cache, in new headless mode on
Metal, so the table runs on WebGPU as in the app):

1. Ten seeded games (seeds 1 to 10) of ST-01 against ST-02 with the fast AI. Each decision is answered by clicking,
   with the mouse, one control picked at random from what the screen offers: `grandline.offers()` returns the
   highlighted table cards (a point inside each that no other card covers) and every enabled `[data-offer]` control,
   each checked with `elementFromPoint`. The test fails on any console error, any `act` the engine refused, any
   decision the screen could not present, or a game that does not end. Then one more game, Rematch from the
   game-over plate (new seed), and Leave game.
2. Coverage: eight games with decks built to reach the effect decisions ST-01 and ST-02 never ask (order, top or
   bottom, choose one, yes or no).

Reports: `test-results/duel-report.json`, `test-results/coverage-report.json` (decisions presented per kind, kinds
never met, clicks, refusals). Mid-game picture: `shots/table.png` (game 1, turn 5).

## Structure

```
src/protocol.ts   every request, reply, view, decision kind, choice and event kind of PROTOCOL.md as types
src/engine.ts     typed client: one request in flight, replies matched by id, EngineError(code)
src/transport.ts  the shell (Tauri channel + command) or the bridge (WebSocket); card URLs; settings
src/game.ts       one duel: start, decision loop, AI turns, events then view, game over
src/present.ts    a decision -> controls (highlighted cards, buttons, pick tray, card menu); answers built step by
                  step offer only steps that still lead to a listed choice; capped lists are checked with try
src/anim.ts       the event list shown in order (moves, attack line, power, life, DON!!, K.O.), skippable
src/table.ts      the PixiJS table: the two seas, the Red Line and the timber behind the column, zone outlines
                  and tags, card views keyed by card id with their plates and the three signs, tweens, hit testing
src/layout.ts     the composition, and the only place it lives: the grid (six 157-point cells and a 78-point
                  pile column), every zone, the notice's and the column's boxes, in design points; the canvas
                  fills the window (1440 x 900 scaled by fit, at most 1.7, never letterboxed)
src/look.ts       the palette (one material per colour), the faces and the six type sizes
src/ui.ts         the notice (question, hint, planks, a card's actions) and the reading column (turn board,
                  the choice's text and pick tray, log, inspector, trash, revealed cards), start, game over
public/           the project's own painted pieces used here (timber, sailcloth, pennants, rope, knots, tack,
                  poster, stamps, navy wash), each carrying its origin in its PNG metadata
src/words.ts      events and decisions in plain words
src/cards.ts      card records, faces (with a transparent margin for MSAA-off edges), placeholders, backs
src/autoplay.ts   the scripted app run
src-tauri/        the shell (src/main.rs): engine child process, cards:// scheme, settings, quit
bridge/bridge.ts  the browser bridge
tests/            the Playwright test
```

The look is specified in ../DESIGN.md (tokens in its front matter, the grid and card sizes per window in Layout).

How to play: a card in an ochre frame may act now; a card inside white corner brackets is a target you may choose
for the question asked; a red tack marks a card already picked. Click a hand card to play it; a Leader or Character to
attack (then click a bracketed target), give it DON!! or use its effect (a small menu when it has several); the
framed DON!! in your cost area to give one (then click who gets it); End turn in the notice by your Leader. Block, counter,
picks, orders, top or bottom, numbers and choose-one are answered with the notice's planks, the pick tray in the
column or on the table.
Point at any face-up card to read it large in the column, with its text and its state now; click a trash to see
every card in it there.
A click during motion skips it. Escape or Cancel backs out of a half-made choice.

## Proof results (2026-11-25)

- **(a) Type check.** `tsc-rs 0.8.0 -p tsconfig.json` (the screens: `strict`, `noUnusedLocals`, `noUnusedParameters`,
  `noImplicitReturns`, `noFallthroughCasesInSwitch`, `noImplicitOverride`) and `-p tsconfig.node.json` (bridge, tests,
  configs): 0 diagnostics, exit 0, 0.4 s. tsc-rs did not fail on valid code: `tsc` 7.0.2 gives the same 0 on both, and
  the one narrowing complaint met during the work was reported identically by both checkers (a real typing gap, fixed
  with `asAnswerable`). No `any` in the code.
- **(b) Browser test.** `npx playwright test`: 2 passed in 2.3 min, renderer WebGPU. Ten seeded games (seeds 1 to 10),
  all played to the end (the AI won each on Life), 717 clicks, 354 decisions presented: main 176, counter 118,
  pick_cards 27, mulligan 10, block 10, trigger 8, first_player 4, pick_number 1. 0 console errors, 0 refused choices,
  0 decisions the screen could not present, 0 choices shown only by their verb. Kinds the ST-01/ST-02 games never met:
  order, top_or_bottom, pick_modes, yes_no. Then Rematch (new seed) and Leave game worked. The coverage games (8, same
  rules for passing) met every kind: main 199, counter 115, pick_cards 35, order 12, yes_no 13, mulligan 8, trigger 6,
  top_or_bottom 5, pick_number 5, first_player 2, block 2, pick_modes 1; 7 answers to capped lists were built on
  screen, checked with `try` and accepted. `game_over` is shown as the game-over plate every game.
- **(c) The release app.** `src-tauri/target/x86_64-apple-darwin/release/bundle/macos/Grandline.app`, 3.75 MiB, ad-hoc
  signed; first release build 1 min 49 s (crates already downloaded), rebuilds about 1.5 to 2 min (the LTO link).
  Scripted run `GL_AUTOPLAY=2 GL_SEED=3` with the full AI: WebGPU, viewport 1440 x 900 at scale 2, every face found,
  played to turn 5 in 14.5 s, 13 decisions (first_player, mulligan, main 6, pick_cards 1, counter 4), 0 refused.
  What happened, from its log: you went first and kept; turn 1 you activated the Event Diable Jambe (chose no target);
  the AI played Capone"Gang"Bege; turn 3 you drew Brook, played Nico Robin, attacked Eustass"Captain"Kid with
  Monkey.D.Luffy (5000 against 5000, the attack succeeds, the AI took a Life card, 4 left); turn 4 the AI played
  X.Drake and attacked Luffy, you countered with Nefeltari Vivi, Karoo and Brook (the screen offered each counter
  on Luffy or Robin and the random clicker put them on Robin), the attack succeeded and you took Thousand Sunny from
  Life; turn 5 you drew Nami. The app then quit by its own Quit path: exit 0, the engine log ends "stdin closed after
  90 requests", no `serve.py` left. Quitting with Cmd-Q (AppleScript `quit`) also exits 0 and closes the engine.
  Report and picture: `shots/app-run.json`, `shots/app-table.png` (the canvas only, no panel).
- **(d) Screenshot.** `shots/table.png`: game 1 (seed 1), turn 5, the AI's Leader attacking yours, the block
  decision on screen (attack line, highlighted blocker, Do not block), the log and the seed.

## Design pass (2026-11-25)

The duel screen on one grid (../DESIGN.md, Layout), in the composition the team lead chose for the owner
("Notice board"): the table fills the window left of a reading column (turn board at its head, then the log); each
seat is three rows mirrored about the Red Line; the question is a notice in one fixed place left of your Leader;
cards that act or are read are 112 x 157 points at 1440 x 900, piles and DON!! 72 x 101; your hand shows whole; the
opponent's hand is a tight fan of small backs at the top-left, across from yours; card size stops growing at fit 1.7 (190 wide). A card's actions, the
pick tray, the card view, a trash and revealed cards read in the notice or the column, never over a card; only the
thin attack and aim lines cross the table, between their two ends. Three signs replace the one highlight: may act
(ochre frame), legal target (sea-foam brackets), picked (red tack). Test hooks are unchanged (`data-offer`,
`#turn`, `#seed-input`, `#first`, `#level`, `#start-game`, `#rematch`, `#back`, `#leave`, `#over`, `#start`);
`#leave` sits at the column's foot and shows only during a game, `#over-title` is the stamp on the game-over poster,
and the card menu's buttons are now in the notice. `tests/duel.spec.ts` is unchanged.

Proof screenshots and the geometry audit: `GL_SHOTS=1 npx playwright test design-shots` (after `npm run build`)
plays seed 7 at 1440 x 900, 1728 x 1117 and 2560 x 1440 and writes `shots/design/{start,mulligan,table,attack,inspect,over}-<w>x<h>.png`
(`attack` is the combined shot: a target choice asked while the card view is open; `inspect` is a hand card under
the pointer) and `audit-<w>x<h>.json` (every card's box against the notice, the column and every other zone's cards; card
width; how much of the hand shows; the notice's worst overflow over the game), and plays three coverage-deck games
at 1440 x 900 to check that the notice holds every kind of question (`notice-fit-1440x900.json`). Without
`GL_SHOTS` the spec is skipped, so `npm run test:e2e` runs only the duel tests.

## Installed

npm (in `app/` only): pixi.js 8.23.0, @tauri-apps/api 2.12.5, @tauri-apps/cli 2.12.6, tsc-rs 0.8.0, typescript 7.0.2
(fallback checker), vite 8, @playwright/test 1.64.1 (matches the Chromium already cached, so nothing was
downloaded), ws 8, @types/ws, @types/node 24. Cargo (in `src-tauri` only): tauri 2.12, tauri-build 2,
tauri-plugin-macos-fps 0.1, serde, serde_json, base64. Nothing global.

## What is missing or known

- **Look.** Design pass done (2026-11-25, see "Design pass" below and ../DESIGN.md). Still weak: planks, tags and
  plates are drawn in code in the world's flat hand rather than painted; the top-left of the table (over the
  opponent's empty Trash at game start) and the outlines of ten empty Character slots make the opening board sparse.
- **Motion.** One simple motion per event. A card that moves twice in one batch first flies to the area, not its exact
  slot. Revealed and looked-at cards show in a strip over the table for about a second; no card flips; no sound. WebGPU
  warm-up covers the ST-01 and ST-02 faces only (drawn once under the start screen); first-use hitches were not measured.
- **Choose one.** `pick_modes` shows each option in the card's own words when the card prints them as a list (26 of
  the 39 abilities with a choice). Where the card words the choice inline ("K.O. or rest") or holds a second choice,
  the tray falls back to "Option 1, Option 2" beside the ability's text (PROTOCOL.md section 8).
- **Inspecting.** By pointing (hover) only: no pinning, no keyboard navigation, no screen-reader work. Trash opens on
  click; face-down Life and decks stay hidden, as the rules say.
- **Settings.** Edited as text paths (no file picker). The browser bridge takes its paths from its command line. No
  deck choice, no concede (the protocol has none), no save or replay.
- **AI.** The full AI can think about 1.5 s per Main Phase decision; the panel only says "The opponent is thinking...".
- **Not run.** The aarch64 build, a 120 Hz display, Windows and Linux. The browser test needs a GPU (it runs Chromium on
  Metal); on a machine without one Chromium falls back to software WebGL, which worked here but kept the GPU process
  near 950 % CPU.
- **Scripted app runs** stop drawing while the display sleeps (WebKit pauses animation frames); motions then finish on a
  slow timer, so the game never waits on the screen. Use `caffeinate -u` to watch one.
- **Tests** are end to end only: no unit tests of the answer builder (`present.ts`) beyond what the 18 games reach.
