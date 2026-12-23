# Grandline.app

## Build and launch

Build from this directory with `npm run tauri build -- --bundles app` using the existing Tauri, Node and Rust toolchains. For a universal release use `--target universal-apple-darwin` with both Rust targets available. Verify with `codesign --verify --deep Grandline.app` after launch as well as before. Run the launch regression from the repository root with `python3 -B -m unittest discover -s browser -p test_desktop.py`.

The build also compiles the Rust server that plays the level Admiral (`tools/build_admiral.sh`, called by `beforeBuildCommand` for the target the shell is built for), signs it ad hoc and puts it beside the shell as `Contents/MacOS/grandline-engine`. The service asks it once at start whether it works. If it does not, the level is left out and everything else plays as before.

The Tauri window shows a static splash (`shell/index.html`), starts the bundled service (`browser/desktop.py`) on a background thread and then opens the browser interface it serves. If the service gives no port within 25 seconds or cannot be started, the splash shows the reason and the path of its log. There is no other client. Its local child process binds to 127.0.0.1 on port 48787, with a free port as a fallback if another instance is running. The engine uses the same Python interpreter as the child. Both run without writing bytecode into the signed bundle. The window loads its own service and closes the service on exit. The log in `~/Library/Logs/dev.grandline.client/desktop.log` records when the app loads the packaged page and when the menu renders. Check the actual window for Set sail, Multiplayer, My decks, Card collection and Match history. A check of a standalone server does not verify an installed app.

The native view has separate browser storage for each port. When the app quits it closes the service's input, waits up to 3 seconds and then stops it.

## Settings

`~/Library/Application Support/dev.grandline.client/settings.json` may hold two keys; a missing key keeps its default and any other key (such as `engine` from older versions) is ignored. The environment overrides the file.

| key | default | environment override |
|---|---|---|
| `python` | the bundled runtime when the app has one (it wins over the file), else the first that exists of `~/anaconda3/bin/python3`, `/opt/homebrew/bin/python3`, `/usr/local/bin/python3` (3.11 or newer) | `GRANDLINE_PYTHON` |
| `cards` | `~/grandline-game/assets/cards` (`<card number>.jpg`, small copies in `thumbs/`), passed to the service as `GRANDLINE_CARDS` | `GRANDLINE_CARDS` |

## Structure

```
shell/index.html  the splash shown while the service starts, and the reason when it cannot
src-tauri/        the shell (src/main.rs): settings, starting and stopping browser/desktop.py, the window
```
