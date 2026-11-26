# Grandline trial: candidate WEB

Tauri 2 shell (Rust) around the macOS system web view (WKWebView). The table is drawn by PixiJS 8.23 on
**WebGPU**, from TypeScript type-checked with tsc-rs. One window, title "Grandline trial", 1440 x 900 points.

## Build and run

```sh
cd trial/web
npm install                       # pixi.js, @tauri-apps/api, @tauri-apps/cli (prebuilt), vite, tsc-rs, typescript
npm run tauri build -- --target x86_64-apple-darwin
npm run tauri build -- --target aarch64-apple-darwin
```

`npm run build` (run by `tauri build`) type-checks with `tsc-rs -p tsconfig.json`, then Vite bundles `src/`.
Vite copies `../assets` (read in place, never edited) into `dist/`, and Tauri embeds `dist/` in the binary.

Release builds (ad-hoc signed, double-click to run):

- x86_64: `src-tauri/target/x86_64-apple-darwin/release/bundle/macos/Grandline Trial Web.app` (7.2 MB)
- aarch64: `src-tauri/target/aarch64-apple-darwin/release/bundle/macos/Grandline Trial Web.app` (6.9 MB, not run: this Mac is Intel)

Process name: **grandline-trial-web**. WKWebView adds three helper processes that are launched by launchd
(ppid 1), not by the app: `com.apple.WebKit.WebContent`, `com.apple.WebKit.GPU` and `com.apple.WebKit.Networking`.
In my CPU and memory figures they are the WebKit processes that appeared after the app's launch.

Interactive: hover and click hand cards, click one of your field cards then one of theirs, click END TURN.
`S` toggles the 200-card stress layer (interactive mode only).

Bench (writes the JSON and quits; the window stays above other windows for the run, see "What was hard"):

```sh
GL_BENCH=1 GL_OUT=/abs/path/web.json \
  "src-tauri/target/x86_64-apple-darwin/release/bundle/macos/Grandline Trial Web.app/Contents/MacOS/grandline-trial-web"
```

Next to the JSON it also writes `<name>.diag.json`: the times of over-budget frames and the startup marks.
`GL_SHOT=/abs/path.png` alone renders the table at rest, saves it and quits (that is how `results/web-rest.png` was made).
`GL_PROBE=webgl|webgpu|css` with `GL_OUT` runs the renderer probe below.

## Renderer and the measurement behind it

The probe (`src/probe.ts`) draws the stress scene, the static table (29 cards on the timber ground) plus the
200 Lissajous cards, in the release app, window 1440 x 900 at scale 2 (2880 x 1800 px), and records 10 s of
requestAnimationFrame intervals after a 2 s warm-up. CPU is the sum of the app and its three WebKit processes,
% of one core, from `ps` CPU time over 8 s. Two runs each, 60 Hz display (budget 25 ms):

| renderer | run | frames | p50 / p95 / p99 / max ms | over budget | CPU % |
|---|---|---|---|---|---|
| PixiJS WebGL2 | 1 | 481 | 23 / 25 / 26 / 27 | 9 | 25.9 |
| PixiJS WebGL2 | 2 | 523 | 21 / 22 / 25 / 30 | 3 | 17.7 |
| PixiJS WebGPU | 1 | 600 | 17 / 18 / 18 / 20 | 0 | 26.6 |
| PixiJS WebGPU | 2 | 601 | 17 / 18 / 19 / 24 | 0 | 28.5 |
| CSS transforms (DOM img) | 1 | 600 | 17 / 18 / 18 / 20 | 0 | 24.9 |
| CSS transforms (DOM img) | 2 | 601 | 17 / 18 / 19 / 22 | 0 | 49.2 |

WebGL2 in WKWebView missed vsync on this Mac (48 to 52 fps). WebGPU and CSS tie on pacing. CPU is noisy here
(the Mac was shared; load average 3 to 16 during the session), so it does not separate them. I chose WebGPU:
it ties CSS on pacing, its cost does not grow with DOM layer count (the CSS run spent 14 to 22 % in WebContent
on style and layer commits), and a GPU scene leaves room for effects a card table will want. The app asks for
`["webgpu", "webgl"]`: macOS before 26 has no WebGPU in WKWebView and gets WebGL2, which paced worse here.

Settings, the same in the app and the bench: no MSAA (card faces carry a 6 px transparent margin so tilted
edges are filtered smooth; shapes use PixiJS SmoothGraphics), resolution = devicePixelRatio, mipmapped card
textures, one rAF loop that runs every frame and re-renders the canvas only on frames where something changed.

**Why no MSAA (laptop stress collapse, measured on the M4 Pro, 120 Hz, 2880 x 1800, battery 10 %).** With MSAA
the stress phase fell to 828 frames in 15 s (p50 18 ms, 783 over budget) while the JS frame callback took 0 to
1 ms: the GPU was the limit. `onSubmittedWorkDone` after each submit came back after 350 ms (p50) in stress
against 5 ms in interact, so about 16 frames of GPU work were queued. The same build with MSAA off held 120 in
stress: 1802 frames, p50 8 ms, p95 10 ms, 0 over budget, GPU latency 2 ms. Runs: `GL_DIAG=gpu` and
`GL_DIAG=noaa` (`GL_DIAG` is a diagnosis switch: res1, msaa, webgl, nomip, one, nofps). The shipped fix
(margin + SmoothGraphics) was not run on the laptop: its battery fell under 8 % first. On the desktop it holds
60 in all phases with 0 over budget (`results/web-deathstar-fix-2.json`).

## Self-run bench on this Mac (iMac20,2, i9-10910, Radeon Pro 5700, 5K at 60 Hz, macOS 26.6.2)

`results/web-deathstar-self.json`, the delivered x86_64 build, second launch of that binary:

| phase | frames | p50 | p95 | p99 | max | over budget | CPU % (sampled from outside) |
|---|---|---|---|---|---|---|---|
| idle | 299 | 17 | 18 | 18 | 23 | 0 | 7.4 |
| interact | 600 | 17 | 18 | 18 | 20 | 0 | 12.0 |
| stress | 901 | 17 | 18 | 18 | 19 | 0 | 16.0 |

first_frame_ms 2210. Memory (RSS) in the stress phase: app 69 MB, WebKit GPU 131 MB, WebContent 111 MB,
Networking 13 MB (324 MB). Six other runs of builds after the last frame-time fix (not kept): idle 0 to 1
over-budget frames (max 18 to 47 ms), interact 0 to 3 (max 18 to 59 ms), stress 0 to 1 (max 18 to 36 ms),
first frame 2150 to 3380 ms.

Read with these limits:

- **1 ms timer resolution.** WebKit rounds page timers to 1 ms (measured step 1.0 ms; COOP/COEP headers did not
  make the page cross-origin isolated). A 16.7 ms frame reads 16, 17 or 18, so percentiles are whole ms.
- **first_frame_ms** = kernel process start time (`proc_pidinfo`) to the rAF after the first rendered frame.
  Breakdown from `.diag.json`: 0.60 s until the page starts loading (WebKit process launch), 0.43 s to load
  scripts, fonts and 35 images and start WebGPU, **1.13 s warm-up** (the first draw of every texture, text and
  pipeline; WebKit's GPU process compiles the WebGPU pipelines here, every launch), then the first frame.
  Turning mipmaps off did not change the warm-up (tested, 1.10 to 1.15 s). In the slow first-frame runs the
  extra time was before the page started (1.24 to 1.55 s instead of 0.57 to 0.71 s); those were
  first launches of a new binary, but not every first launch was slow, so the cause is not established.
- The warm-up exists because without it the first use of each texture and pipeline hitched during the run
  (idle max 782 ms, stress max 653 ms in the first bench). Rasterising "Turn N" anew on each END TURN also
  hitched 35 to 69 ms; the label is now a bitmap font, and stress went to 0 over-budget frames.

## Build time from clean

- 139 s: `rm -rf src-tauri/target dist` then the x86_64 `tauri build` of the final code (crates already
  downloaded; load average 9 to 16 from other work on the Mac). The first clean build of the day took 103 s at
  load average 3 to 4.
- aarch64 after that: 112 s (host build scripts and proc macros are reused, so not a full clean build).
- A frontend-only change: 76 to 127 s, almost all of it the final link with `lto = true`, `codegen-units = 1`.

## Installed

npm (project only): pixi.js 8.23.0, @tauri-apps/api 2.12.5, @tauri-apps/cli 2.12.6 (prebuilt binary, so no
`cargo install tauri-cli`), vite 8.3.8, tsc-rs 0.8.0, typescript 7.0.2 (fallback, not needed). npm 11 held
back tsc-rs's postinstall until `npm install-scripts approve tsc-rs`; tsc-rs ran either way. It did not fail on
valid code: tsc-rs and tsc 7.0.2 both report 0 diagnostics on the final code (tsc-rs 0.46 s, tsc 0.58 s wall).
Cargo (project only): tauri 2.12.7, tauri-build 2.7.6, tauri-plugin-macos-fps 0.1.0, serde, serde_json, libc,
base64, objc2 0.6, objc2-app-kit 0.3. Nothing global.

## 120 Hz and tauri-plugin-macos-fps

Used, in both builds. It turns off WebKit's `PreferPageRenderingUpdatesNear60FPSEnabled` through the private
`_features` API (not App Store safe). Its README says macOS 26 removed WKWebView's 60 fps cap, so on 26 it is a
no-op, and on macOS 13 to 15 it is what lifts the cap. I kept it because the laptop's macOS version is not
known to me. Not measured: this Mac's display is 60 Hz. `display_hz` comes from
`NSScreen.maximumFramesPerSecond`, so on the M4 Pro the budget becomes 12.5 ms. Animations are time based.
Note: the plugin panics at startup unless `plugins.macos-fps` exists in `tauri.conf.json`.

## What was hard

- **rAF stops when the window is covered.** The other candidate's window sat on top of mine during runs, and
  WebKit stopped calling rAF (runs hung, or stopped after 8 s). Scripted runs (bench, probe, shot) now set the
  window always-on-top. Rendering settings are unchanged.
- **Assets on the tauri:// scheme.** Pixi's resolver turned `/cards/x.jpg` into `tauri://cards/x.jpg`, and
  Pixi's worker fetch cannot reach the custom scheme. Fix: absolute URLs, page fetch, then createImageBitmap.
- **Viewport 32 points short.** On macOS 26 the configured 1440 x 900 window gave a 1440 x 868 page; the page
  asks the shell to grow the window until its viewport is 1440 x 900 (window_px 2880 x 1800).
- `rust-version = "1.85"` in Cargo.toml made the MSRV-aware resolver pick tauri 2.11, and the CLI refuses
  mismatched npm and crate versions; removed it.
- WebGL pacing in WKWebView on this GPU, and first-use hitches (above).

## What a full game would cost on this stack that the slice does not show

- **Text-heavy screens, lists, a deck builder:** this is where the stack is strongest. They would be DOM and CSS
  (layout, scrolling, virtualised lists, search fields, IME, accessibility, selectable rules text) over or
  beside the Pixi canvas. The cost is two UI models, DOM for screens and Pixi for the table, and the seam
  between them: hit-testing, focus, and keeping DOM overlays aligned with canvas transforms.
- **Startup and memory floor:** about 0.6 s of WebKit launch plus about 1.1 s of WebGPU pipeline compilation per
  launch on this Mac, and about 320 MB across four processes for this slice.
- **The web view is the OS's:** WKWebView changes with macOS. WebGPU needs macOS 26, older macOS falls back to
  WebGL2 (which paced worse here), the 60 fps cap depends on the macOS version, and Windows (WebView2) and
  Linux (WebKitGTK) are different engines, so each platform needs its own test pass.
- **Profiling:** page timers are 1 ms, so frame analysis needs Instruments or Safari's Web Inspector, which a
  release build does not open.
- **Rust and TypeScript share no types:** every command crossing the IPC boundary needs a contract kept by hand
  or generated.

## Where this does not meet the spec, or reads it my way

- **Not run:** the aarch64 build (Intel Mac) and anything at 120 Hz.
- **Screenshot:** `results/web-rest.png` (2880 x 1800) is the app's own render of the table, not a window
  screenshot, so it has no title bar. `screencapture` failed in this session ("could not create image from
  window"; the session has no screen-recording permission).
- **Rested cards:** an attacker turns sideways (rested) over 150 ms when it attacks. The spec implies rested
  cards ("every rested card turns upright") but does not say when they rest.
- **Seven cards, five slots:** playing a card onto a full field trashes the leftmost character to free the
  first slot. In the bench, an empty hand gets all seven cards back (field cleared) at the next hover step. In
  the app, END TURN with an empty hand does the same.
- "-1000" floats but the target's power stays as it was (the spec asks only for the number).
- Moving the window to a display with another scale does not re-render text at the new scale.
- The bench writes a second file, `<name>.diag.json`, next to `GL_OUT`.
