# Private release checklist

The target is one trusted Grandline host with local profiles. This checklist describes the 3,004-card candidate. A green private run does not authorize public distribution.

| Area | Evidence from this pass | Still required for a public release |
| --- | --- | --- |
| Rules and AI | 17 new effect scenarios, 2,724 records checked against the schema, 3,990 abilities exercised, zero held or stale records. 24 seeded games and three random-deck games completed. | Independent ruling review, including type restrictions and delayed effects. Tests cannot establish every card interaction. |
| Collection | 3,004 private card pictures, so no card needs a replacement illustration. All 3,004 numbers match the cached comparison. | Rights and provenance review. Replacement illustrations are original seascapes and do not reproduce the printed art. |
| Multiplayer | Automatic pairing, mutual friend requests, direct challenges, private codes, reconnection, concession and a rematch. Tests use separate synthetic profiles over loopback. | A browser-only server still loses live games when it stops. The app and `browser/host.py` save and replay them. No external account provider, public ladder, or cross-host friend graph. |
| Progress | Local library transfer validates decks, rejects a malformed copy and merges repeat copies without duplicates. Daily and weekly claims, XP and ranks tested across reloads. | No cloud profile or external identity recovery. In the Mac app progress is kept in one database on that Mac (`host/` in its application support folder, with daily copies); each Mac keeps its own captains, and Maintenance gives a code to put a phone back on one. Device keys stay in each browser. |
| Updates | Offline comparison covered 64 sets and 5,153 printings. A three-process rehearsal moved 2,997 → 3,004 → 2,997 using an approved local release. Date, tamper and changed-restriction tests passed. | Keep human review for changed text, new mechanics, rights and effective dates. Cached comparisons cannot certify live freshness. |
| Devices | Browser layout checks at five sizes plus landscape Safari on the iPhone 17 Pro simulator. Keyboard focus, dialog dismissal, reduced-motion navigation and touch gestures tested. | Real hardware, battery, screen reader and low-bandwidth testing. |
| Service | Local reverse-proxy contract tests cover exact origins, guest-only actions, readiness and matchmaking. Engine-child recovery and private result retention tested. | Authenticated ingress, TLS termination, capacity limits, monitoring, backup recovery and operational review in the target environment. |
| Packaging | Apple Silicon shell built offline. Portable runtime executes an entire match with an empty home and no scans. Strict ad hoc signature and resource comparison pass. | Clean-machine GUI launch, Intel runtime, dependency notices and rights, Developer ID and notarization. |

## Build and verify a private Mac artifact

Use an existing release build environment and a **relocatable CPython 3.11 for the Mac's architecture** (arm64 or x86_64) with its license, shared library and standard library. A system symlink or a virtual environment is insufficient. No interpreter is fetched by the packager. Use a new output path.

```sh
(cd engine-rs && cargo fetch --locked)   # once, online: the Rust server's two dependencies
(cd app && CARGO_NET_OFFLINE=true npm_config_offline=true npm run tauri build -- --no-bundle)
python3 -B browser/package_mac.py "$output/Grandline.app" --runtime "$python_distribution"
python3 -B browser/check_bundle.py --portable "$output/Grandline.app"
python3 -B browser/smoke_mac.py "$output/Grandline.app"
```

The build line makes the shell and, before it, the Rust server for the level Admiral in `engine-rs/dist/grandline-engine` (it prints that file's processor type). The packager copies the server beside the shell. The checker compares it with the build, reads its signature and processor type and asks it for the level from inside the bundle. The smoke run plays one match at Fast and one at Admiral.

`package_mac.py` and `check_bundle.py --portable` take `--arch arm64` or `--arch x86_64`; the default is the architecture of the Mac running them, so each Mac builds and checks its own. The smoke command starts only the packaged Python service on loopback using a disposable home. It checks the engine, catalog, SVG rendering route, legal play with the ST37 and ST38 sample decks, orderly shutdown and post-run signature. Check the native window separately. The universal checker remains the default for the original two-architecture build.

## Host boundary

The standalone `--https-origin https://grandline.example.invalid` option keeps the socket on loopback and requires the exact configured Host and Origin for actions. The browser gets the multiplayer surface and deck checks. The host's solo game and desktop controls are unavailable. Configure a single upstream instance behind an access-controlled HTTPS proxy that preserves Host and Origin, limits body size and request rates and does not log request bodies. Use `GET /ready` with the configured Host. The example domain is deliberately non-routable. This process alone does not provide authentication or TLS. Do not expose the development server directly.

`python3 -B browser/host.py run --state <state> --origin https://<name> --public` applies the rules for strangers (`browser/conduct.py`); `supervise` passes the switch on. It does not make the host reachable by itself. Online play then needs a captain, which holds one seat at a time. Captain names are checked, and an older name that fails is shown as Captain. Each address has request limits. The proxy must add the visitor's address as the last entry of `X-Forwarded-For`; without it the host answers 503. A visitor held back gets 429. The proxy still has to limit connections, slow requests and file downloads.

A captain is made with a sign-in name and a password of at least 10 characters, and opens on any device with them; no email is asked for. The host keeps only a scrypt proof salted with its own secret, which lives in the same database, so protect backups. A new captain brings its name, portrait and decks. Cards, packs, XP, ranks and history from the browser are not taken over. Sign-in tries are limited by address and by sign-in name. There is no reset by email: a forgotten password needs a device still signed in, or the recovery key. Using that key removes the old password.

Rewards between strangers: a match given up before turn 4 pays nobody and raises no rank, a player who leaves or lets the clock run out is not paid, and the same two captains are paid for three matches a day. Conceding a longer match pays as usual. There is no leaderboard; a rank is seen only by its own captain.

Players send reports with one of four reasons and no text of their own. `host.py reports --state <state>` lists the open ones by captain, those reported by most people first. `ban`, `hide-name` and `dismiss` with `--captain <id>` answer them, and `lift` takes a ban or a hidden name back. All of them work while the host runs. A ban stops new online play and lets the match in progress end. Blocks work both ways in matchmaking, private codes and friend requests; the other player is not told.

Run the host as a dedicated unprivileged user. Keep the friend file and roster directory private and backed up. Use one writer per directory. Drain games before restarting the host. A host that finds open games begun on another build says so, changes nothing and ends with exit code 78, which its supervisor does not retry. Friend invitations expire after 90 seconds and require both parties in Friends. Persistent friend links survive when using the same friend file, while pending invitations and room seats are in memory.

## Verification gates

Use a machine with the Python 3.11+ development environment from `uv.lock`, Node,
`app/node_modules` from the npm lock, both Playwright Chromium builds, Rust with Clippy, and
cached Cargo dependencies. The environment is ignored by Git. Set `GRANDLINE_VENV` to an
existing environment if it lives outside the default `.venv`. Use absolute paths.

Run `./tools/check_snapshot.sh HEAD` from the checkout. It uses existing dependencies, sets
offline mode for Cargo, npm and uv, and exercises committed files with only the bundled
images. The full gate includes the Python tests, each browser scenario and a second friend
challenge.

Record the revision, tool versions and both exit results. The workflow checks
fast (which lints and type-checks the browser client), properties, mutations, `./check client`
(the Python tests and every browser scenario, after installing Playwright's Chromium), the engine
suite and AI games, on one of GitHub's Macs when someone starts it, as one pool (`./check ci`). Run the native window by hand. Check Actions for the exact pushed SHA
before reporting a hosted result. Keep running hosts pinned until a separate rollout with
a verified roster, drained matches and backups.
