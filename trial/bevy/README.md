# Grandline trial: candidate BEVY

One duel slice (SPEC.md) on Bevy 0.20.1, all Rust, one process.

## Build and run

Toolchain: Rust 1.100 (rustup targets `x86_64-apple-darwin` and `aarch64-apple-darwin`). Installed for this build:
the crates `bevy 0.20.1` (features `2d`, `jpeg`, `mouse`, `keyboard`; no audio, no 3D) and `libc 0.2`, both
through Cargo. Nothing global was installed.

```sh
cargo run                                                     # development: reads ../assets directly
cargo build --release --target x86_64-apple-darwin            # shipping build (thin LTO, codegen-units 1)
cargo build --release --target aarch64-apple-darwin
./bundle.sh                                                   # dist/<arch>/GrandlineBevy.app, assets inside, stripped, ad-hoc signed
```

Release builds (double-clickable):

- x86_64: `dist/x86_64/GrandlineBevy.app` (51 MB, binary 47 MB stripped)
- aarch64: `dist/aarch64/GrandlineBevy.app` (49 MB, binary 45 MB stripped)

Process name: `grandline-bevy` (a single process, no helpers).

Bench: `GL_BENCH=1 GL_OUT=/abs/path.json`. Through LaunchServices, as a double click would start it:

```sh
open -W -n --env GL_BENCH=1 --env GL_OUT=/abs/path/bevy.json dist/x86_64/GrandlineBevy.app
```

Screenshot of the table at rest: `GL_SHOT=/abs/path.png` (writes it about 1.5 s after launch and quits).

## Renderer and loop, and the measurement behind them

Bevy has one production renderer: its 2D sprite pipeline on wgpu, which is Metal on macOS. So the choices were the loop
and the swapchain:

- Loop: `WinitSettings::desktop_app()` (reactive). The app redraws only while something moves: every animation writes
  `RequestRedraw` for the next frame. Idle presents nothing, so an idle window does not burn a core.
- Swapchain: Fifo (vsync on), Bevy's default frame latency (2), pipelined rendering on, MSAA 4x (cards tilt and rotate).
- Card faces are decoded on all cores at startup and given a full mip chain, box-filtered in linear light, so the
  60-wide DON cards and the moving stress cards do not shimmer. The first frame shows the whole table, with no pop-in.
- Text is Bevy `Text2d`, rasterised at the window's scale factor (2x here), placed at 1 world unit = 1 point. It is crisp
  at native scale (checked in a 1:1 crop of `results/bevy-rest.png`).

A/B on this Mac (dev build, full 30 s bench each, over-budget frames out of all animating frames, interact | stress):

| variant                                  | interact | stress  |
|------------------------------------------|----------|---------|
| shipped settings                         | 45/358   | 126/772 |
| pipelined rendering off                  | 54/332   | 120/777 |
| frame latency 1                          | 119/271  | 272/603 |
| continuous loop (`WinitSettings::continuous`) | 43/294 | 90/805 |
| MSAA off                                 | 51/357   | 125/773 |
| redraw every frame, static table at idle | idle 38/260 | 147/754 |
| frame latency 2, then 3, then 2, then 3  | 77, 58, 62, 67 | 156, 136, 138, 142 |

None of these changes the rate of double-length frames (about 15 to 19%, each exactly two refreshes, recurring every
3 to 4 or 7 to 8 frames). A static table re-rendered every frame misses at the same rate. So the misses come from this
Mac's state while I measured, not from the slice's workload: WindowServer was at 41 to 73% CPU, a browser was animating,
another candidate's build or bench was running, and the load average was 7 to 20. I kept Bevy's defaults.

## Self-run bench on this Mac (x86_64 bundle, via `open`)

`results/bevy-deathstar-self.json`: display 59 Hz (as the OS reports it), window 2880 x 1800 px, scale 2.

- idle: 0 frames (the loop presents nothing while nothing moves)
- interact (p50 / p95 / p99 / max): 16.927 / 33.316 / 49.422 / 50.148 ms, 62 of 338 over budget
- stress (p50 / p95 / p99 / max): 16.893 / 33.902 / 50.733 / 64.857 ms, 143 of 735 over budget
- first frame: 803.2 ms from process start (kernel start time) to the first present. Warm launches measured
  607, 754 and 803 ms. The very first launch of a freshly built binary measured 3373 ms (macOS first-launch checks).
- The run reports `vsync_effective: true` and `window_occluded_seen: false` (see below).

How the frames are measured: a render-world system runs right after Bevy's `render_system` has called
`present()` on the surface and timestamps each presented frame on the render thread. An interval counts only when the
frame before it asked for a next frame. The reactive loop sleeping on purpose between scripted steps is not a slow
frame. Over budget means slower than 1.5 x 1000 / display_hz.

## Build time from clean

- x86_64 release from an empty target directory (all dependencies compiled, crates already downloaded): **5 min 48 s**
  wall (348 s; 3145 s CPU), on the near-final code. Re-linking after a code change: about 1 min 55 s (thin LTO,
  codegen-units 1).
- aarch64 release from empty: 5 min 30 s. Dev rebuild of the app crate: about 8 s.
- All of these ran while the Mac was also building and benching the other candidate.

## What was hard

- Bevy moved a lot by 0.20: text runs on parley (`FontSource`, `FontSize`), events are now Messages, and extraction
  is generic over the app label. I worked every API out from the 0.20.1 crate sources, not from memory.
- The reactive loop needs something to wake it at scripted moments. The bench uses a thread that sends winit
  `WakeUp` events through Bevy's `EventLoopProxyWrapper`, standing in for the user's hand.
- Bevy exposes no presentation timestamps (no Metal `presentedTime`). The closest honest hook is right after
  `present()` on the render thread.
- macOS does not pace a hidden window to vsync: one run showed 1.2 ms frames. The report now records `WindowOccluded`
  events and whether vsync was in effect, so a bad run labels itself. Launching through `open` keeps the window in
  front.

## What a full game would cost on this stack that this slice does not show

- Text-heavy screens and lists: `bevy_ui` is a flexbox ECS UI. No text selection, and the IME and accessibility
  support (AccessKit) are basic. Scrolling lists of hundreds of rows need virtualisation written by hand. Every screen
  is code; there are no CSS or devtools.
- Deck builder: a searchable grid of the whole card pool means managing texture memory yourself. 35 faces with mips
  are already about 130 MB of RGBA8; a full pool needs compressed textures (KTX2/BCn/ASTC), streaming or atlases. Drag
  and drop, filtering UI and text input are all hand-built.
- Iteration cost: a 5 to 6 min clean release build, about 2 min to re-link a release build, and dev rebuilds in
  seconds. The release binary is about 47 MB stripped.
- In exchange: a single native process and full control of the frame loop. The idle cost is a sleeping process.

## Desktop frame pacing (Intel iMac): what the follow-up found

On this Intel iMac (Radeon Pro 5700, 60 Hz 5K panel) the orchestrator's runs showed about 16% of frames at two refreshes.
That only happens while another process is loading the GPU. On a quiet desktop the same build gives 0 frames over
budget: `results/bevy-deathstar-fix-0.json` and `results/bevy-deathstar-fix-4ship.json`, 900 stress frames, p95 17.5 ms.
To reproduce the pattern I ran a second window drawing 90 full-window translucent layers. With it, presents showed
p50 16.88 ms and 205 intervals over 25 ms, while a CVDisplayLink in the same process ticked a clean 60 Hz (0 of 778
over 25 ms). The extra time is spent in swapchain acquire: the compositor hands drawables back a vsync late. So the
frames are dropped on the compositor's side, and a timer clocked by display-link ticks does not see the drops.
These changed nothing measurable, so none is shipped:
- frame latency 1, 2, 3;
- pipelined rendering off;
- a continuous loop;
- MSAA off (189 against 205 under the same load);
- user-interactive QoS on every Bevy thread;
- CPU saturation (16 busy loops: scattered 20 to 27 ms frames, no two-refresh pattern);
- compositor CPU load alone (a second animating window: 0 over budget).

## Where this does not meet the spec, and interpretations

1. Known defect: after a card is played and then attacks, its power plate is drawn under the rested card. A large part of
   the plate is hidden. The main-world data is right (card z 10, plate z 15 and visible), and a card placed and rested
   directly renders correctly. Moving the plates to z 25 or removing the `Flying` marker did not fix it, and I did not
   find the cause in the time box.
2. The pointer path (hover and click hit-testing on real mouse events) was not exercised by hand; I had no way to drive
   the mouse here. The bench drives the same intent handlers (hover, click, end turn) that the pointer system emits.
3. The aarch64 build is built and signed but has not been run (there is no Apple Silicon machine here), so its
   120 Hz behaviour is not measured. The over-budget threshold follows the display rate the OS reports at run time.
4. The field has 5 slots and the hand 7, so the hand never empties. The bench returns the cards to the hand instantly
   when the field is full or the hand is empty, which happens every 5 plays.
5. Idle shows 0 frames: the desktop loop presents nothing while nothing moves, by design.
6. The "-1000" lowers the target's shown power until END TURN, which restores it. Attacking rests the attacker (a
   200 ms clockwise turn).
7. The window resizes freely. The table stays at 1:1 points, centred, and the timber tiles to fill the window. Text
   stays crisp because nothing is scaled.
8. Fondamento and Alegreya Sans are bundled but unused: this slice shows no card names or body text.
9. The frame timestamp is taken on the CPU after `present()`, not at the display's actual presentation time.
