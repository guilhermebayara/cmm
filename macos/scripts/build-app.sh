#!/bin/bash
# Assemble dist/Tidy.app from a release build of the SwiftUI executable.
set -euo pipefail

cd "$(dirname "$0")/.."

swift build -c release

APP="dist/Tidy.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"
cp ".build/release/Tidy" "$APP/Contents/MacOS/Tidy"
cp "Resources/Info.plist" "$APP/Contents/Info.plist"
chmod +x "$APP/Contents/MacOS/Tidy"

if command -v codesign >/dev/null 2>&1; then
  codesign --force --sign - "$APP"
fi

echo "Built $(pwd)/dist/Tidy.app"
