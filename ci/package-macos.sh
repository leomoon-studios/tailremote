#!/bin/bash
# Fork packages: upstream build with ad-hoc signing, no Apple notarization.
set -euo pipefail
cd macos
../tailrtc/scripts/build_mbedtls_min.sh
TAILREMOTE_UI_TEST=0 ./build.sh --release
app="$PWD/.build/TailRemote.app"
base="TailRemote-${RELEASE_VERSION}-arm64"
mkdir -p dist/.dmg-staging
cp -R "$app" dist/.dmg-staging/TailRemote.app
ln -s /Applications dist/.dmg-staging/Applications
hdiutil create -volname TailRemote -srcfolder dist/.dmg-staging -fs HFS+ -fsargs '-c c=64,a=16,e=16' -layout NONE -ov -format ULMO "dist/${base}.dmg"
rm -rf dist/.dmg-staging
python3 repack-dmg.py "dist/${base}.dmg" "$app/Contents/MacOS/TailRemote"
ditto -c -k --norsrc --noextattr --keepParent "$app" "dist/${base}.zip"
python3 repack-zip.py "dist/${base}.zip"
unzip -t "dist/${base}.zip"
COPYFILE_DISABLE=1 tar -C "$(dirname "$app")" -cf - "$(basename "$app")" | xz --arm64 --lzma2=preset=9e,lc=2,lp=2 > "dist/${base}.tar.xz"
codesign --verify --deep --strict "$app"
