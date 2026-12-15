# Grandline.app

## Default window since 0.2.0

Build from this directory with `npm run tauri build -- --bundles app` using the existing Tauri, Node and Rust toolchains. For a universal release use `--target universal-apple-darwin` with both Rust targets available. Verify with `codesign --verify --deep Grandline.app` after launch as well as before. Run the launch regression from the repository root with `python3 -B -m unittest discover -s browser -p test_desktop.py`.

The Tauri window requests the bundled browser interface on normal startup. Its local child process binds to 127.0.0.1 on port 48787, with a free port as a fallback if another instance is running. The engine uses the same Python interpreter as the child. Both run without writing bytecode into the signed bundle. The window loads its own service and closes the service on exit. The log in `~/Library/Logs/dev.grandline.client/desktop.log` records when the app loads the packaged page and when the menu renders. Check the actual window for Play solo, Multiplayer, My decks, Card collection and Match history. A check of a standalone server does not verify an installed app.

The native view has separate browser storage for each port. The installed app keeps classic decks and settings in their original location. To launch the classic interface, quit Grandline and run `open "$HOME/Applications/Grandline.app" --args --classic`. The scripted GL_TOUR and GL_AUTOPLAY modes also use the classic interface.

## Classic desktop client

A private One Piece Card Game client. Tauri 2 shell (Rust) around the system web view; screens in TypeScript
(type-checked with tsc-rs, strict); the table drawn by PixiJS 8 on WebGPU with MSAA off; the rules engine is
`engine/serve.py`, run as a child process and spoken to in JSON lines (`engine/PROTOCOL.md`, protocol 1). The client
knows no rule: every choice it offers is one the engine listed.

The app opens on the front screen: Play (choose your deck and the AI's, then the duel), Decks (saved decks and the
deck builder), Collection (the full engine catalog), Settings and Quit. Every screen outside the duel shares one shell (a
nameboard with Back at its left end, a sailcloth column at the left, the card grid at the right; ../DESIGN.md, "The
shell"); Esc first closes what is open on a screen, then goes back.

## Run it in the app

```sh
cd app
npm install                                    # once
npm run tauri build -- --target x86_64-apple-darwin
open "src-tauri/target/x86_64-apple-darwin/release/bundle/macos/Grandline.app"
```

The app starts the engine in parallel with UI setup when it opens (setting `GRANDLINE_SKIP_CHECKS=1` so boot takes under a second; running `engine/serve.py` directly still runs its full self-checks), and stops it
when it quits (stdin closed, killed after 2 s if it lingers; also on Cmd-Q and closing the window). The engine's
stderr goes to `~/Library/Logs/dev.grandline.client/engine.log`.

Settings (front screen, "Settings"; saved to `~/Library/Application Support/dev.grandline.client/settings.json`):

| setting | default (built from the home folder at run time) | environment override |
|---|---|---|
| Python | the first that exists of `~/anaconda3/bin/python3`, `/opt/homebrew/bin/python3`, `/usr/local/bin/python3` (the engine needs 3.10 or newer) | `GRANDLINE_PYTHON` |
| Engine | Bundled engine when present. For source builds, prefer `~/grandline-game/release/engine/serve.py`, falling back to `~/grandline-game/engine/serve.py` for a direct checkout. | `GRANDLINE_ENGINE` |
| Card images folder | `~/grandline-game/assets/cards` (`<card number>.jpg`) | `GRANDLINE_CARDS` |

Saving restarts the engine with the new paths and reloads the screen (a game in progress is dropped). A face missing from
the folder is drawn as a plain card with its name and number. The folder holds every card's face and, in `thumbs/`,
a 300-wide copy for grids (`cards://localhost/thumbs/<card number>.jpg`): `~/anaconda3/bin/python3 tools/import_faces.py`
(from the project folder) makes both from the art library named in `tools/faces_source.txt` or `GRANDLINE_ART`, and
keeps files already made. Only the ST-01 and ST-02 faces and `DON.jpg` are in git.

The player's saved decks are one JSON file beside the settings (`decks.json`; `GRANDLINE_DECKS` names another). The
browser bridge keeps its own under its temporary folder (`--decks FILE` names another), so each bridge run starts
with none. The file is an array of `{id, name, leader, cards: [[number, copies]], saved}` (the screens own the shape);
whether a deck is legal is never stored, it is the engine's `check_deck`, asked whenever a deck is shown (per deck
contents, never per id). Play remembers the two decks chosen last in the web view's local storage. The file is never
lost to a bad read or a failed write: if it cannot be read (an error, not JSON, not a list) the store refuses every
write and Decks says so; entries that are not decks it reads stay in the file unchanged, in their places; writes reach
the shell or bridge one at a time in order, and the screens change only after a write succeeded (a failure is
reported in the nameboard: Not saved, Not deleted, Not renamed).

**Decks and the builder.** Decks lists the saved decks (newest first) with the engine's verdict; Open, Rename,
Duplicate and Delete act on the one chosen (Rename and Delete ask in the nameboard first; Esc answers no); New deck
opens the builder with no Leader (opened before the card list arrives, it fills when the list comes). The builder's grid shows the 149 Leaders until one is chosen, then the cards of the
Leader's colours (a starting filter only); `-` and `+` under each face change its count, `+` stops at the card's
copy limit (minus is never held, so an imported deck above the limit can be brought down). After each change the
engine is asked (`check_deck`, 150 ms after the last change) and its verdict is
stamped on the manifest: LEGAL, or DRAFT with every problem in the engine's words and the cards it names marked. Save
keeps a draft too (marked so; Play will not start it); a deck changed while its save was being written stays marked
not saved. Export shows the deck as text lines (`1xST01-001` for the
Leader, then `4xST01-004`...) and copies them; Import reads the same lines. The first Leader line written `1x` is
the Leader; any other Leader line (a second Leader, or another quantity) goes into the deck as written, so the
engine's check lists it; lines that are not a card are listed as not read.

**Play.** Both lists hold the starter decks the engine knows (`decks`: ST-01, ST-02) and the saved decks. Start the
duel sends `check_decks: true`; a deck the engine does not call legal disables Start and its problems are shown in
the engine's words; a deck whose present contents the engine has not yet checked shows "Checking" and holds Start.
While another screen covers the table, the PixiJS table draws nothing (no frame callback, no slow timer, the canvas
hidden). A duel left while the engine is still answering touches nothing afterwards (a generation counter).

Scripted run (used for proof (c)): `GL_AUTOPLAY=2 GL_OUT=/abs/dir GL_SEED=7 .../Grandline.app/Contents/MacOS/grandline`
starts a game, clicks one of the offered controls at random (dispatching the same click events the mouse makes)
until both players have had two turns, writes `app-run.json` (log, clicks, decisions, renderer) and `app-table.png`
(the canvas) to `GL_OUT`, and quits. The web view stops animation frames while the display sleeps; the table then
finishes motions on a slow timer, so wrap a scripted run in `caffeinate -u` to watch it.

Scripted tour of the screens outside the duel (`src/tour.ts`), for the real web view:
`GL_TOUR=1 GL_OUT=/abs/dir caffeinate -u -d -i .../Grandline.app/Contents/MacOS/grandline`. The window stays on top;
the tour clicks the controls a person would. (1) Collection: cells in the DOM, how many visible thumbnails loaded
(`naturalWidth > 0`) and by which URL scheme, one large face (its size), then about 5 s of scrolling with every
animation-frame interval (count, p50, p95, max, over 20 ms). (2) Decks: New deck, Leader ST01-001, `+` until the
engine stamps LEGAL, Save, then the saved decks are read back through the transport to show the deck is in the file.
(3) Play: that deck against ST-02, played by the autoplay until both players have had three turns or the game ends.
(4) The tour removes its own deck again (only that one, by id). It writes `tour-report.json` (each step ok or the
reason it failed, its numbers, console errors and failed image URLs since boot) and `tour-table.png` to `GL_OUT`, and
quits; a step that fails is recorded and the tour goes on. Add `GRANDLINE_DECKS=/abs/dir/decks.json` to keep even
that brief deck out of your own saved decks.

## Run it in a browser

```sh
npm run build                      # tsc-rs on both projects, then vite build into dist/
npm run bridge                     # node bridge/bridge.ts: http://127.0.0.1:1430
```

The bridge (TypeScript on Node 24, no compile step) serves `dist/`, the card folder at `/cards/` (a JSON list at
`/cards/`), the settings at `/settings`, and a WebSocket at `/engine` that starts one `serve.py` per connection and
relays its lines both ways. Flags: `--port --python --engine --cards --dist` (or the same environment variables).
For live editing: run the bridge, then `npm run dev` (Vite on 1420 proxies `/engine`, `/cards`, `/settings` and `/decks` to it).

Page parameters, for tests: `?speed=0.08` (animation speed factor), `?level=fast` (pre-selects the fast AI),
`?decks=<JSON [deck, deck]>` (test decks played instead of the ones chosen on Play, without `check_decks`, so the
coverage decks built to reach one effect still start; Play says so).

## Tests

```sh
npm run typecheck                  # tsc-rs -p tsconfig.json (screens) and tsconfig.node.json (bridge, tests)
caffeinate -u -d -i npm run test:e2e                           # build, then decks.spec.ts and duel.spec.ts
GL_SHOTS=1 caffeinate -u -d -i npx playwright test design-shots  # pictures and geometry audits (after a build)
```

Run one Playwright run at a time, under `caffeinate` (a sleeping display stops animation frames). The tests reach Play
from the front screen through `openPlay` in `tests/harness.ts` (the one navigation helper).

`tests/decks.spec.ts` (every test fails on any console error):

1. The collection shows 2,969 cards; colour Red, category Event, cost 5, set OP-01 and the words "Straw Hat Crew" each
   show the count the test computes itself from `card_list` (asked of its own engine through the bridge), and a
   click on a face reads that card in the column.
2. Scrolling the whole collection top to bottom at 48 points a frame records every animation-frame interval
   (`test-results/scroll-report.json`): p95 under 20 ms, at most 12 grid rows and 1,500 DOM nodes, and no table
   frames while the collection is up.
3. A legal 50-card deck is built by clicks alone (Leader from the grid, `+` until the engine stamps LEGAL), saved,
   still there after a reload, picked on Play against ST-02 and played to game over with random clicks (the duel
   test's harness); then the table draws no frames while the collection is up.
4. An illegal deck shows the engine's problems (the same messages the test gets from its own `check_deck`) in the
   builder and on Play, and Start the duel stays disabled.
5. Delete asks in the nameboard first (Esc and Keep it leave the deck), then removes it, also after a reload.
6. to 13. The review's ten (each failed on the code before its fix): a saved decks file that is not JSON is never
   written over; unreadable entries stay in the file in their places; writes go one at a time in order and a failed
   delete or rename changes nothing; a save that ends after the deck changed stays not saved; Play shows no verdict on
   old contents and holds Start while a check is pending; imported Leader lines reach the engine as written and minus
   works above the copy limit; a builder opened before the card list fills when it comes; a duel left while the
   engine is answering sets no state afterwards. The saved-decks transport is faked with `page.route`; the engine is
   slowed at one exact reply with `tapEngine` (tests/harness.ts, Playwright `routeWebSocket`). Test 2 also asserts
   the table's slow timer is off and `tableRenders` (every table render, warm-up included) does not move.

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
src/main.ts       boot, the shell's screens, the table's frame loop (stopped while another screen is up), the test hook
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
src/shell.ts      the one shell of the screens outside the duel: which screen is up, Back and Esc, the question
                  a screen asks in its nameboard, the filter row, the engine's deck checks (cached per deck)
src/grid.ts       the one card grid (collection, builder, decks): fixed 112 x 193 cells on a 124 x 203 pitch,
                  virtual (rows near the viewport only, recycled), thumbnails loaded as rows are placed
src/catalog.ts    card_list (asked once at boot) and the filters
src/store.ts      the saved decks (one JSON text through the shell or bridge) and deck text import and export
src/parts.ts      shared pieces: tags, planks, faces with placeholders, the deck row, the card view, the stamp
src/screens/      home.ts (front), play.ts (deck pick, #start), decks.ts, builder.ts, collection.ts; ctx.ts is
                  what they share
src-tauri/        the shell (src/main.rs): engine child process, cards:// scheme, settings, quit
bridge/bridge.ts  the browser bridge
tests/            decks.spec.ts, duel.spec.ts, design-shots.spec.ts (GL_SHOTS only), harness.ts (shared)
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

## Stage 2 proof results (2026-11-26): decks and collection

- **Type check.** `npx tsc-rs -p tsconfig.json` and `npx tsc-rs -p tsconfig.node.json`: exit 0, 0 diagnostics.
- **Browser test.** `caffeinate -u -d -i npm run test:e2e`: 15 passed, 8 skipped (the GL_SHOTS specs), 4.9 min (after the
  review's ten fixes; each of their 8 new tests failed on the build before the fixes). The
  collection counts matched card_list (Red 534, Event 438, cost 5 376, OP-01 121, "Straw Hat Crew" 467 of 2,969); a
  50-card ST01-001 deck built by clicks played to game over against ST-02 in 59 clicks; the duel tests unchanged.
- **Scroll.** `test-results/scroll-report.json`: 1,380 frames over 66,980 points in 23 s (48 a frame): p50 16.7 ms,
  p95 16.7 ms, max 16.8 ms, 0 over 20 ms; at most 9 grid rows and 694 DOM nodes; 0 table frames. Headless Chromium on
  Metal at 60 Hz on the iMac; the 120 Hz laptop was not run.
- **Pictures and audit.** `GL_SHOTS=1 caffeinate -u -d -i npx playwright test design-shots`: 8 passed, and the screens tests
  fail on any audit problem (checked by moving the head row 20 points: 3 screens failed; moved back);
  `shots/design/screen-{home,collection,builder,decks,play,play-draft,home-after}-<w>x<h>.png` and
  `audit-screens-<w>x<h>.json` at 1440 x 900, 1728 x 1117 and 2560 x 1440: 0 problems on every screen (boxes against
  `shellBoxes()`, card size and pitch, the grid's right edge on the margin, no overlap, no text wider than its box,
  nothing outside the window). The duel's own shots and audits still report 0 problems.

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

## The two Macs

One build runs natively on both: `npm run tauri build -- --target universal-apple-darwin` (x86_64 and arm64 in one
app). Both Macs share one Desktop through iCloud, so a copy also sits in `~/Applications` on each, which iCloud does
not touch. A second Mac needs the project's `engine/` and `assets/cards/` under `~/grandline-game` (about 700 MB,
copied with rsync) and a Python 3.10 or newer; it needs no Node, Rust or build.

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
  concede (the protocol has none), no save or replay of games.
- **Decks and collection.** No guided first game and no options screen yet (stage 3; no entries are shown for them).
  Presets are only what the engine's `decks` lists (ST-01, ST-02). The grid is driven by the mouse and Tab (faces,
  `-` and `+` are focusable; no arrow-key movement). The builder's list scrolls without snapping to whole rows. Deck
  names are free text (no check that two saved decks differ except "New deck" numbering). Import reads only
  `<copies>x<number>` lines. The card view shows faces at the column's width; there is no zoom.
- **AI.** The full AI can think about 1.5 s per Main Phase decision; the panel only says "The opponent is thinking...".
- **Not run.** The aarch64 build, a 120 Hz display, Windows and Linux. The browser test needs a GPU (it runs Chromium on
  Metal); on a machine without one Chromium falls back to software WebGL, which worked here but kept the GPU process
  near 950 % CPU.
- **Scripted app runs** stop drawing while the display sleeps (WebKit pauses animation frames); motions then finish on a
  slow timer, so the game never waits on the screen. Use `caffeinate -u` to watch one.
- **Tests** are end to end only: no unit tests of the answer builder (`present.ts`) beyond what the 18 games reach.
