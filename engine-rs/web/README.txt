A solo game against the computer in a browser page with no server: the rules engine and its AI built to
WebAssembly, the page speaking engine/PROTOCOL.md to it (engine-rs/src/web.rs: gl_load, gl_request, gl_digest).
Once the four files have loaded, nothing more is fetched.

  rustup target add wasm32-unknown-unknown
  engine-rs/web/build.sh                      writes engine-rs/web/dist/ (not kept in git):
      index.html, solo.js                     the page
      grandline_engine.wasm.gz                the engine, about 0.5 MB (1.45 MB unpacked)
      engine.json.gz                          the card data the engine reads, about 0.4 MB (3.3 MB unpacked):
                                              `grandline-engine bundle`. Card rows keep the 18 fields the
                                              engine reads (prices, printings and pictures are left out), the
                                              census keeps each card's text hash, every effect spec is whole.
  python3 -m http.server -d engine-rs/web/dist 8000        then open http://localhost:8000/

  NODE_PATH=app/node_modules node engine-rs/web/test_solo.cjs [--games N] [--seed S] [--level fast|full]
      Chromium at a phone's size. The page plays N seeded games alone with the network off; the native binary
      then answers the same request lines (grandline-engine rerun) and every state digest and every reply
      must be equal. Then two games by tapping, CPU slowed 4 times. Prints download size, load time, the
      computer's time per move and memory.

  GRANDLINE_BUNDLE=FILE grandline-engine compare ...       any native check on exactly the page's card data
                                                           (FILE: engine.json.gz unpacked)

The page is a plain list of the table and the choices, enough to play a whole game by touch; it is not the
game's client (browser/web), which still talks to a server.

Limits of the WebAssembly build: a panic stops the module (there is no 'internal' reply; the page says so and
a reload starts again), and games are not saved.
