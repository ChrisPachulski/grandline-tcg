The rules engine in a browser page, no server: index.html and solo.js play a solo game against the AI with
the engine built to WebAssembly. The page speaks engine/PROTOCOL.md to the module's gl_request (src/web.rs).

Not built or opened in a browser yet: this machine had no wasm32 target for rustc and could not fetch one.
What is checked: tests/web_solo.rs plays a whole game through the same gl_load and gl_request natively.

  rustup target add wasm32-unknown-unknown
  cd engine-rs
  cargo build --release --lib --target wasm32-unknown-unknown
  cp target/wasm32-unknown-unknown/release/grandline_engine.wasm web/
  cargo run --release -- bundle > web/engine.json        (every data file the engine reads, about 12 MB)
  python3 -m http.server -d web 8000                      then open http://localhost:8000/

Known limits of that build: a panic aborts the module (no 'internal' reply), there is no clock (the AI is bound
by its counts, and an 'ai' reply's seconds is 0), and a start request must carry a seed.
