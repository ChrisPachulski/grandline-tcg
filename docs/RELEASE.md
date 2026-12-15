# Private release checklist

The target is one trusted Grandline host with local profiles. This checklist describes the 3,004-card candidate. A green private run does not authorize public distribution.

| Area | Evidence from this pass | Still required for a public release |
| --- | --- | --- |
| Rules and AI | 17 new effect scenarios, 2,724 records checked against the schema, 3,990 abilities exercised, zero held or stale records. 24 seeded games and three random-deck games completed. | Independent ruling review, including type restrictions and delayed effects. Tests cannot establish every card interaction. |
| Collection | 2,969 private scans, 35 original replacement illustrations decoded. All 3,004 numbers match the cached comparison. | Rights and provenance review. Replacement illustrations are original seascapes and do not reproduce the printed art. |
| Multiplayer | Automatic pairing, mutual friend requests, direct challenges, private codes, reconnection, concession and a rematch. Tests use separate synthetic profiles over loopback. | Host shutdown still ends live games. No external account provider, public ladder, or cross-host friend graph. |
| Progress | Local library transfer validates decks, rejects a malformed copy and merges repeat copies without duplicates. Daily and weekly claims, XP and ranks tested across reloads. | No cloud profile or external identity recovery. Device keys and competitive progress stay local. |
| Updates | Offline comparison covered 64 sets and 5,153 printings. A three-process rehearsal moved 2,997 → 3,004 → 2,997 using an approved local release. Date, tamper and changed-restriction tests passed. | Keep human review for changed text, new mechanics, rights and effective dates. Cached comparisons cannot certify live freshness. |
| Devices | Browser layout checks at five sizes plus landscape Safari on the iPhone 17 Pro simulator. Keyboard focus, dialog dismissal, reduced-motion navigation and touch gestures tested. | Real hardware, battery, screen reader and low-bandwidth testing. |
| Service | Local reverse-proxy contract tests cover exact origins, guest-only actions, readiness and matchmaking. Engine-child recovery and private result retention tested. | Authenticated ingress, TLS termination, capacity limits, monitoring, backup recovery and operational review in the target environment. |
| Packaging | Apple Silicon shell built offline. Portable runtime executes an entire match with an empty home and no scans. Strict ad hoc signature and resource comparison pass. | Clean-machine GUI launch, Intel runtime, dependency notices and rights, Developer ID and notarization. |

## Build and verify a private Mac artifact

Use an existing release build environment and a **relocatable Apple Silicon CPython 3.11** with its license, shared library and standard library. A system symlink or a virtual environment is insufficient. No interpreter is fetched by the packager. Use a new output path.

```sh
(cd app && CARGO_NET_OFFLINE=true npm_config_offline=true npm run tauri build -- --no-bundle)
python3 -B browser/package_mac.py "$output/Grandline.app" --runtime "$python_distribution"
python3 -B browser/check_bundle.py --portable "$output/Grandline.app"
python3 -B browser/smoke_mac.py "$output/Grandline.app"
```

The smoke command starts only the packaged Python service on loopback using a disposable home. It checks the engine, catalog, SVG rendering route, legal play with the ST37 and ST38 sample decks, orderly shutdown and post-run signature. Check the native window separately. The universal checker remains the default for the original two-architecture build.

## Host boundary

The standalone `--https-origin https://grandline.example.invalid` option keeps the socket on loopback and requires the exact configured Host and Origin for actions. The browser gets the multiplayer surface and deck checks. The host's solo game and desktop controls are unavailable. Configure a single upstream instance behind an access-controlled HTTPS proxy that preserves Host and Origin, limits body size and request rates and does not log request bodies. Use `GET /ready` with the configured Host. The example domain is deliberately non-routable. This process alone does not provide authentication or TLS. Do not expose the development server directly.

Run the host as a dedicated unprivileged user. Keep the friend file and roster directory private and backed up. Use one writer per directory. Drain games before restarting the host. Friend invitations expire after 90 seconds and require both parties in Friends. Persistent friend links survive when using the same friend file, while pending invitations and room seats are in memory.

## Verification gates

Run `./check fast`, `./check full`, `python3 -B -m unittest discover -s browser`, all `browser/test_*.cjs` and `node browser/test_multiplayer.cjs --friends`. Use the project development environment. This Mac lacked the repository virtual environment. The available subchecks ran individually, including separate schema and Hypothesis runs using existing local tools. The exact locked wrappers, Pyright and TLC were not verified here. The classic suite used the locally available Chromium build. Its eight optional screenshot tests were skipped.
