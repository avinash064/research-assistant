#!/bin/bash
# Build a local, ad-hoc signed app. Mutable data and the shared interpreter stay outside the bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
out="${1:-$root/var/desktop}"
mkdir -p "$out"
tmp=$(mktemp -d "$out/.ris-build.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
app="$tmp/RIS Studio.app"
resources="$app/Contents/Resources"
mkdir -p "$resources/backend" "$app/Contents/MacOS"
swiftc -swift-version 5 -O desktop/main.swift -o "$app/Contents/MacOS/RISStudio"
swift desktop/icon.swift "$tmp/icon.png"
mkdir "$tmp/RIS.iconset"
for n in 16 32 128 256 512; do
    sips -z "$n" "$n" "$tmp/icon.png" --out "$tmp/RIS.iconset/icon_${n}x${n}.png" >/dev/null
    sips -z "$((2*n))" "$((2*n))" "$tmp/icon.png" --out "$tmp/RIS.iconset/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$tmp/RIS.iconset" -o "$resources/RIS.icns"
printf '%s' "$root" > "$resources/ProjectPath"
git ls-files -z src/ris | (cd src && while IFS= read -r -d '' file; do
    file="${file#src/}"
    case "$file" in
        *.py|*.js|*.html|*.css|*.sql|*.json|*.toml|*.yaml|*.yml|*.txt|*.md|*.svg)
          mkdir -p "$resources/backend/$(dirname "$file")"
          cp "$file" "$resources/backend/$file" ;;
    esac
done)
cp desktop/Info.plist "$app/Contents/"
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - --identifier local.ris.studio "$app"
codesign --verify --deep --strict "$app"
if [[ -e "$out/RIS Studio.app" ]]; then
    [[ "$(defaults read "$out/RIS Studio.app/Contents/Info.plist" CFBundleIdentifier)" == "local.ris.studio" ]]
    mv "$out/RIS Studio.app" "$tmp/previous.app"
fi
mv "$app" "$out/"
echo "$out/RIS Studio.app"
