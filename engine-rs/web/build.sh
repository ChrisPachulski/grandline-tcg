#!/usr/bin/env bash
# Build the page that plays a solo game with no server: engine-rs/web/dist/ (not kept in git).
#   index.html, solo.js             the page
#   grandline_engine.wasm.gz        the engine, gzip (needs: rustup target add wasm32-unknown-unknown)
#   engine.json.gz                  the card data the engine reads, gzip
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_STRIP=true \
  cargo build --release --lib --target wasm32-unknown-unknown --target-dir target/wasm
cargo build --release
rm -rf web/dist
mkdir -p web/dist
cp web/index.html web/solo.js web/dist/
gzip -9 -c target/wasm/wasm32-unknown-unknown/release/grandline_engine.wasm > web/dist/grandline_engine.wasm.gz
target/release/grandline-engine bundle | gzip -9 > web/dist/engine.json.gz
ls -l web/dist
