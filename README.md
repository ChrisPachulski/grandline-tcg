# Grandline for macOS, browser and terminal

Run the commands below from the directory containing this README, `PRODUCT.md` and `check`.
In the shared workspace that directory is `~/grandline-game/release`. Its `engine/` is the source of
truth. The sibling `../engine/` is an older prototype. The browser and terminal clients use the release
engine with the selected compatible roster. The Mac app opens the bundled browser client.

## macOS app

The app keeps captains, collections, decks, history, ranks and drafts in one
database on the Mac (`~/Library/Application Support/dev.grandline.client/host/`),
so a port change keeps the Mac window's captain: the key of the first captain
linked from the window is kept in `host/window.key` (mode 0600). On first use,
each browser of the app sends its existing library there once and keeps its own
copy unchanged. A damaged saved part pauses that until you choose to go on
without it in Captain sync. At startup the app makes one copy a day in
`host/backups/` when something changed and keeps the newest 14 of its own copies.
An open game that no longer replays after an update is kept in
`host/unfinished-<time>.json` and dropped; captains, friends and results stay.
Settings → Maintenance lists the captains with **Reconnect a device**, which shows
a one-use, two-minute code to type in Captain sync on the phone. The Wi-Fi
share link uses the Mac's `.local` name, with the number address as a fallback;
a phone linked through the number can choose **Use the permanent address**. If a captain from before this version appears
missing, preserve both profiles: the [offline WebKit recovery guide](docs/WEBKIT_RECOVERY.md)
explains how to compare and stage a complete historical profile on a disposable copy.

Grandline.app 0.4.0 opens the ocean menu inside the Mac window. The bundle contains the web UI, local service and rules engine. The normal build uses your existing Python 3.11+ interpreter. The private portable build, made for one Mac architecture (arm64 or x86_64), includes a relocatable runtime. Both accept your existing local art folder. No terminal or separately started web server is needed.

Choose **Multiplayer**, a deck, then **Find match**. On a trusted Wi-Fi network the desktop search opens a guest listener and displays the address for a second device. Open that link on the phone, choose a deck and press **Find match**. Only private friend invitations use codes. Sharing stops when the app quits. The app uses its own local storage, separate from external browsers. See the [Mac build and launch notes](app/README.md).

## Standalone browser

Play solo or invite a friend to a private browser table. The terminal client supports solo play. The Python engine and card data run locally using the standard library. Run from the repository root with Python 3.11 or newer.

```sh
python3 browser/gui.py --port 8787
```

Open [the main menu](http://127.0.0.1:8787/). If the port is busy, use `python3 browser/gui.py --port 0` and open the address printed by the server.

This is the same client the [Mac app](app/README.md) opens, and it uses the same rules process. The full local art library goes in `assets/cards/` with small images in `assets/cards/thumbs/`. Card faces and thumbnails can substitute for each other. If both are missing the client renders an original seascape with the card number, name and stats. Maintenance distinguishes scans from illustrations. Select the card to read its effects. Private scans stay local.

## Main menu
The app opens on the main menu. **Play solo** opens match setup. **My decks** lists starter decks, drafts and playable decks. Browse **Card collection** to inspect, favorite or start a deck from any eligible card. **Settings** controls motion, water and new match defaults. **How to play** has seven illustrated lessons.

Select the helm in a match to return to the menu. **Resume match** requests the server’s current table. In the primary desktop window a solo match is saved after each accepted decision. The rules engine replays the seed and decisions on demand after a restart. It verifies the board and legal choices before resuming. Unreadable saves are kept beside the original path. Standalone browser sessions and live multiplayer require the original server. **Match history** stores the most recent 100 completed results locally. Replay setup reuses the decks and seed, not the move sequence.

## Captain and collection

Select the portrait to choose a name and avatar. In the Mac app your captain is kept on the Mac and follows every linked device. A browser-only server (`gui.py`) keeps one local captain for its address. Every 250 XP raises your level. A completed match grants 100 XP and a pack, with 50 extra XP for a win. Returning to a completed result does not grant another reward. On first use, previous results in this browser count toward progress.

Both starter decks are included in your inventory. Open **Packs** for the welcome pack, then choose from three color pairs. Each free pack adds five different cards and prioritizes cards missing from the collection. Inspect your last pull again from Packs. Choose **Owned** or **Missing** in Card collection to track copies. Deck building remains unrestricted except for the engine's normal legality checks.

**Customize** changes the water, mat and sleeves. Select **Settings → Audio** to enable the original soundtrack and surf, adjust master, music, ambience and effects levels, or preview cues. Audio is off initially. The music note on the home screen toggles the mix.

## Multiplayer

Use separate browsers or profiles for independent collections. Everyone must connect to the same Grandline server. Two independent desktop windows hosting their own servers do not share a queue. On a second Mac open the address shown by the first Mac.

Green markers on Play and Ranked show where a human is waiting. Standard and Extra each have an unranked and a ranked queue. Friendly Battle opens the unranked Extra queue. The first two players to press **Find match** with valid decks in the same queue automatically start a best-of-one game. The server validates each deck and the game decides who gets first choice. Discovery exposes only queue availability. **Cancel** leaves a search. A disconnected search expires after 15 seconds without a heartbeat. Reload the same tab to resume. To play solo choose **Play against AI** or Bot Match. An empty queue never silently switches to a bot.

**Profile → Friends & challenges** opens your device friend card. Select **Connect this device** on each browser, share the displayed tag and accept the request on the second device. Keep Friends open on both sides. Choose a deck and challenge a connected friend, then accept with a legal deck. No room code is needed. The primary desktop host keeps mutual links in its application support folder. For a persistent standalone list, supply `--friend-file /path/to/private/friends.json`. Without that option the CLI list lasts one host session. A device key stays in browser storage and is presented to that host. On the Mac app, friendships belong to the linked captain. Only use trusted networks. Clearing site data loses this device identity.

**Profile → Transfer library** saves a local JSON copy of your captain name, portrait, style, collection and decks. A merge previews changes, retains existing decks, checks the incoming lists with the current server and keeps the higher count per card. Use it with a trusted host. It excludes friend keys, seats, rewards, ranks and history.

**Play a friend → Private code** retains the manual challenge. Choose **Get friend code** or enter an invitation on the same server. The host can choose who starts. No private table appears in discovery. Active games expire after two idle hours or when the server stops.

For two devices on a trusted private network, the host can optionally start the app with its own private IPv4 address. For example, if the host address is 192.168.1.25, run

```sh
python3 browser/gui.py --lan-address 192.168.1.25 --port 8787
```

Both players open the exact printed address. The default launch stays on loopback. The optional LAN server uses plain HTTP and exposes the shared solo table as well. Keep it off the public internet. Browser data at a LAN address is separate from data at 127.0.0.1. There is no public matchmaking or cloud profile.

## At the table

Keep or redraw the opening hand. Select any visible card to enlarge it. The action list includes every legal move. On phones, rotate sideways for a move panel beside the board or use the controls under the hand in portrait.

| Gesture | Result |
| --- | --- |
| Drag a playable hand card onto your field | Play it and pay its cost. |
| Drag the gold DON!! stack to your Leader or Character | Attach one DON!!. You can also tap the stack and then the recipient. |
| Drag an attacker onto a highlighted enemy | Attack. Alternatively select the attacker, choose **Choose attack target**, then pick the enemy. |
| Drag a blocker to the attacker or a counter to a defender | Respond to an attack. The attacker wins ties. |
| Release outside the highlighted area or press Escape | Cancel a drag. |

Use the sliders icon to change card animation speed or pause the water. The device's reduced motion setting takes priority. The chart remains visible if WebGL is unavailable.

**New match** controls both decks, turn order, AI strength and the optional seed. Each local server holds one shared solo game alongside its private multiplayer rooms. Reload to resume. Starting another match replaces the solo game. The browser-only server keeps no save after shutdown.

## Deck builder

Open **Decks** to edit a starter, load a saved list or choose an empty deck. Select a Leader and use the plus and minus buttons to build a 50-card list. Remove a copy first if the list is already full. Search by number, name, type or effect. Turn off the Leader colors filter to browse the entire catalog. Select a card image for its full details.

The engine checks the list as you edit. **Save draft** keeps incomplete lists. **Save deck** makes a legal deck available to both seats in New match. **Duplicate** creates a separate working copy. **Play deck** opens match setup with the edited list. Save before reloading. The list reads by cost, then card number; the saved order is unchanged.

Beside the list, **Breakdown** shows the cost curve (0 to 7 and 8+), the Character, Event and Stage counts and how many cards carry each printed counter. A card with no cost or counter is counted apart. **Test hand** draws five random cards from the list, or every card when there are fewer, and **Draw again** redraws. It never starts a game or saves anything.

**Copy list** puts one `4xOP01-016` line per card on the clipboard, the Leader first as 1x. If the clipboard is refused, the list opens selected in a text box instead. **Paste list** reads `4xOP01-016`, `4 OP01-016` and `OP01-016 x4` lines, skips blank lines and names after the number, and reports unreadable lines, unknown numbers and a missing or extra Leader by line. Nothing changes until **Use this list**, which asks first when there are unsaved edits. The pasted list is a new unsaved deck, and the engine checks it as usual. **Delete**, in the builder and on each saved deck in **My decks**, asks for confirmation naming the deck. Starter decks and templates cannot be deleted. On a Mac-kept captain a deck saved since on another device is not deleted: reload and try again. An open match or draft keeps its own copy of the list. In the Mac app decks are kept with your captain on the Mac. With a browser-only server they are stored in this browser for the exact local address, including the port. Preferences always stay in the browser.



## Terminal client

```sh
python3 browser/play.py
```

You play seat 1 with ST-01 against ST-02 and go first by default. To play the other side with a seeded shuffle, a roll for who chooses turn order, and quicker AI turns, run

```sh
python3 browser/play.py 7 --deck ST-02 --first roll --level fast
```

Use `--first you` or `--first ai` to set the starter directly. The default `full` AI uses a time budget. Choose `fast` for repeatable games with the same seed and moves.

## Terminal controls

Choose whether to keep or redraw your opening hand. On your main turn, select from the numbered moves to play cards, give DON!!, use effects, attack, or end your turn. The attacker wins a tie. When defending, check the current power totals and the recipient of each counter. An unblocked winning attack on a Leader with no Life left ends the game.

| Input | Action |
| --- | --- |
| A listed number | Make that choice. Card IDs marked with # identify individual copies. |
| `t #194` or `t 194` | Inspect a currently visible card by ID. Printed numbers such as `t ST01-004` also work. |
| `a 31 42 9` or `a 31 / 42 9` | Supply card IDs in order or split them between top and bottom when the numbered choices are only examples. |
| `v` | Show the table and current choices again. |
| `trash` | Inspect both public trash piles. |
| `p` | End your main phase, decline blocking, or finish countering. Acts immediately. |
| `q` | Quit without saving. |

## Verification

Use `./tools/check_snapshot.sh HEAD` to check a committed release in a temporary directory.
It runs `./check fast` and `./check full` and compares both regenerated roster files with the commit.
Uncommitted edits are excluded. See the [verification prerequisites](docs/RELEASE.md#verification-gates).

Run `./check client` for the Python integration tests and all browser scenarios, including private friend
challenges. It uses a disposable home directory and starts its own loopback tables. It looks for Playwright
in `app/node_modules` and uses an existing Chromium installation. Set `PLAYWRIGHT_BROWSERS_PATH` if your
browser cache is elsewhere. No software is installed by this command.

For the Python portion alone, run `./check client-python`. Both commands use the project virtual
environment when available and otherwise require Python 3.11 or newer on PATH. The separate `fast` and
`full` gates still require the development environment. The full gate includes the browser
scenarios. `./check fast` also lints and type-checks the browser client: Ruff and Pyright on `browser/*.py`,
`tsc-rs` and `tsc` on `browser/web/*.js` with `browser/web/types.d.ts`, and Biome on the same scripts. CI installs
Playwright's Chromium and runs `./check client` on both Macs.

```sh
python3 -m unittest discover -s browser -v
python3 engine/selfplay.py 4 fast starter
python3 engine/selfplay.py 3 fast wide
```

Self-play checks each offered action on a copy and compares seat visibility with engine state. The separate `engine/engine2/suite.py` program also regenerates two JSON files. Run it in a disposable copy to preserve the originals.

See the [engine protocol](engine/PROTOCOL.md) for custom decks and the JSON-lines interface.


### Browser checks

If Node, Playwright and Chromium are already available, run `node browser/test_gui.cjs`. For a global Playwright installation, use `NODE_PATH=$(npm root -g) node browser/test_gui.cjs`. These tools are optional and only used for automated testing. The test opens a separate temporary local table and plays seven matches, including two landscape phone sizes and a recorded winning line. The animation checks require WebGL in Chromium.

Run `node browser/test_interactions.cjs` with the same module path to exercise mouse and touch drags, invalid drops, tap targeting, settings, deck editing, saving and a complete custom-deck match.

Run `node browser/test_builder.cjs` with the same module path for the deck breakdown, list order, test hand, list text and deck deletion in browser storage and on a private host.

Run `node browser/test_menus.cjs` with the same module path for menu navigation, saved settings, favorites, deck drafts, resume, history and replay.


Run `node browser/test_crew.cjs` for profile persistence, preferences, pack acquisition, audio output and mobile layouts. Run `node browser/test_multiplayer.cjs` for discovery, cancellation, reload and a complete automatic match. Append `--friends` to test the separate invitation path. Run `node browser/test_discovery.cjs` for live format markers and automatic ranked pairing. Use the same Node module path as above.

## Play and formats

Play opens Set sail as a full-window screen. Select a format, pick either Leader to browse the corresponding deck shelf, or swap the crews. Back and Escape return to the previous page. The interface lists the owner's 36 starter and 108 preconstructed recipes alongside saved decks. Each is evaluated against the engine and a dated restriction snapshot. The first two starters are Extra-only.

- Bot Match is open practice using constructed decks. Standard uses the 2026–27 rotation and includes eligible reprints. Extra allows every block. Each uses the dated restrictions in `browser/web/formats.json`. The standalone format policy calls the engine for deck composition and Leader restrictions, replacing the older individual ban flags with the November 27 snapshot and enforcing banned pairs. The engine protocol is unchanged.
- Standard Ranked and Extra Ranked support human and AI opponents with a local Deck Rank. Friendly Battle matches humans under Extra rules. Guided First Game marks one legal move at a time through a fixed beginner match, without paying rewards.
- Events offers Romance Dawn and Kingdoms of Intrigue drafts. Six twelve-card packs pass around three bots and one player. The picks and draft results are saved locally. Choose a set Leader and 30 matching cards from your pool. The run ends at three wins or two losses. Only the bots can receive on-color filler if their pool falls short. Draft Rank and Deck Rank are separate.
- Voyage shows recent opponents, one-time achievements, rotating daily bounties, a weekly win chest and a monthly goal. One daily swap is allowed. Local calendar periods reset at midnight, with Monday beginning each week. Claim earned packs before reset. In the Mac app completed games and rank changes are kept with the captain on the Mac; with a browser-only server they are stored per browser origin. There is no online ladder or commercial economy.

## Maintenance and MCP

Settings → Maintenance shows the running engine, rooms and local roster. **Check all cards & restrictions** reads the [official English index](https://en.onepiece-cardgame.com/cardlist/), every listed series and the [active restrictions](https://en.onepiece-cardgame.com/news/restriction.html). An optional 12-hour check runs only while the desktop app is open. The check runs in the background, never installs data and never restarts an active game. The latest full report in `~/grandline-game/maintenance/full.json` takes precedence over a quick index comparison. Failed checks, missing reports, a different corpus or an age over 24 hours cannot certify freshness.

```sh
python3 -B browser/operations.py roster_status
python3 -B browser/operations.py server_status --port 48787
python3 -B browser/operations.py roster_compare --candidate /path/to/candidate/cards.json
python3 -B browser/operations.py check_index --save-report
python3 -B browser/operations.py mcp
```

For agents, the last command is a read-only stdio server. Configure a client with an absolute script path and optional fixed candidate and port arguments. The three tools are roster_status, server_status and roster_compare. Configure the candidate at process launch. No tool accepts arbitrary paths, mutates cards or manages processes. The adapter follows the [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle) and [tool interface](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

### Preparing a roster on the development Mac

Use a new output directory outside the checkout. The full scan stores its HTML there for offline reproduction. The verifier needs the existing development environment. The shipped game and ordinary checks use Python's standard library.

```sh
run="$HOME/grandline-game/maintenance/runs/$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -B browser/roster.py "$run" --verify --save-report
.venv/bin/python -B browser/roster.py "$run-replay" --offline "$run/official" --verify
```

Inspect `scan.json`, `conflicts.json`, `held.json` and `result.json`. The comparison retains existing image provenance. Existing edits, removals and changed restrictions stop preview creation for manual review. New numbers are compiled against the current engine. Property checks and the scenario suite run on the full trial, then again after excluding unsupported additions. Review tournament dates, printing conflicts, art rights, block exceptions, deck construction and gameplay before selecting a build. The checker cannot establish release dates or automatically author missing effects. Cached replays never publish freshness.

### Schedule an approved local release

An approved, additive preview can be staged for a future local date. Use the version obtained through your trusted review process and name the earliest eligible day. This schedules data only and never downloads code or starts a system service.

```sh
python3 -B browser/roster_store.py schedule --preview "$run/preview" --review "$run/result.json" --id "$reviewed_version" --on "$release_day"
python3 -B browser/roster_store.py status
```

The next desktop launch on or after that date rechecks the baseline, rules, receipt and all seven files before atomically switching the selection. Running processes stay pinned. An unattended verification run can use `browser/roster.py` with `--verify --schedule-id "$reviewed_version" --on "$release_day"`. The exact reviewed checksum must match. Use `roster_store.py apply-due` before a standalone host restart, `cancel` to withdraw the pending release, or `rollback` after activation. A blocked schedule leaves the previous selection intact. The 12-hour source comparison remains read-only.

### Selecting a reviewed preview

Transfer the verified `preview` directory and its `result.json` review file to a Mac with the matching engine. The version is a content checksum, not a signature. Only use locally trusted builds. From the matching checkout, run the following commands individually as needed.

```sh
python3 -B browser/roster_store.py status
python3 -B browser/roster_store.py activate --preview "$run/preview" --id "$reviewed_version" --review "$run/result.json"
python3 -B browser/roster_store.py rollback
python3 -B browser/roster_store.py bundled
```

Use the reviewed `version` from the verifier for `reviewed_version`. The optional review file makes held cards searchable in Card collection → Collection only. These entries never enter the engine, packs, draft or deck builder.

Selection under `~/grandline-game/maintenance/rosters` takes effect on the next launch of the browser, packaged desktop or browser/play.py terminal client. Finish games before relaunching. Already running processes keep their original data. Each process uses the bundled engine code with seven data files from its verified selection. An incompatible or damaged selection falls back to the bundled roster. No scheduled system job or global MCP configuration is required.

Run `node browser/test_formats.cjs` with the same module path as above for full-screen Play, Standard, ranked results, a complete lesson, Friendly Battle navigation and a draft including reload and deck construction.

## Private release checks

Run `python3 -B browser/check_bundle.py /path/to/Grandline.app` against each assembled copy. It checks the Mac architectures (both for a universal build; with `--portable`, the one `--arch` names, by default this Mac's own), code signature, app version and runtime files against the checkout. It does not certify notarization, data rights or visual quality. The [release checklist](docs/RELEASE.md) covers those separately.

Run `python3 -B -m unittest discover -s browser` and `node browser/test_voyage.cjs` in addition to the preceding browser checks. The desktop save lives at `~/Library/Application Support/dev.grandline.client/solo.json`. A second desktop process on a fallback port uses session-only play to protect the primary save.
