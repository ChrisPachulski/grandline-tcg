#!/usr/bin/env bash
# Build the Rust server that plays the level Admiral (engine-rs).
#   tools/build_admiral.sh            for this machine, where browser/gui.py and browser/host.py in this checkout find it
#   tools/build_admiral.sh TARGET     for the Mac app: engine-rs/dist/grandline-engine, signed ad hoc. TARGET is
#                                     aarch64-apple-darwin, x86_64-apple-darwin or universal-apple-darwin (both).
# `npm run tauri build` runs the second form with the target it builds the shell for.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../engine-rs"
target="${1:-}"
if [[ -z "$target" ]]; then
  cargo build --release --locked
  exit
fi
case "$target" in
  universal-apple-darwin) parts=(aarch64-apple-darwin x86_64-apple-darwin) ;;
  *-apple-darwin) parts=("$target") ;;
  *) echo "Unknown Mac target: $target" >&2; exit 2 ;;
esac
export MACOSX_DEPLOYMENT_TARGET=13.0  # minimumSystemVersion in app/src-tauri/tauri.conf.json
built=()
for part in "${parts[@]}"; do
  cargo build --release --locked --target "$part"
  built+=("target/$part/release/grandline-engine")
done
mkdir -p dist
lipo -create "${built[@]}" -output dist/grandline-engine
strip -S dist/grandline-engine
codesign --force --sign - --timestamp=none dist/grandline-engine
lipo -archs dist/grandline-engine
