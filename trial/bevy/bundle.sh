#!/bin/sh
# Wraps the release binaries in double-clickable macOS app bundles with the assets inside.
# Usage: ./bundle.sh            (expects cargo build --release --target <arch>-apple-darwin done for each arch)
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ASSETS="$HERE/../assets"
for ARCH in x86_64 aarch64; do
  BIN="$HERE/target/$ARCH-apple-darwin/release/grandline-bevy"
  [ -x "$BIN" ] || { echo "missing $BIN"; exit 1; }
  APP="$HERE/dist/$ARCH/GrandlineBevy.app"
  rm -rf "$APP"
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/assets"
  cp "$BIN" "$APP/Contents/MacOS/grandline-bevy"
  strip -x "$APP/Contents/MacOS/grandline-bevy"
  cp -R "$ASSETS/cards" "$ASSETS/fonts" "$ASSETS/wall_timber.png" "$APP/Contents/Resources/assets/"
  cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Grandline trial</string>
  <key>CFBundleDisplayName</key><string>Grandline trial</string>
  <key>CFBundleIdentifier</key><string>local.grandline.trial.bevy</string>
  <key>CFBundleExecutable</key><string>grandline-bevy</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>0.1.0</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
</dict>
</plist>
PLIST
  codesign --force --deep -s - "$APP"
  echo "$APP  $(du -sh "$APP" | cut -f1)"
done
