#!/usr/bin/env bash
# Checks that the site at $1 is the one in site/dist: the page, the strokes and all four demos.
set -euo pipefail
base="$1"; dist="$(cd "$(dirname "$0")" && pwd)/dist"
sha() { openssl dgst -sha256 -r | cut -d' ' -f1; }
for file in index.html robots.txt sitemap.xml main.js strokes/strokes.hzp run/react-native/index.html run/react-native/app.js run/flutter/index.html run/flutter/main.dart.js run/kotlin/index.html; do
  want="$(sha < "$dist/$file")"
  for try in 1 2 3 4 5; do
    got="$(curl -fsS --max-time 30 "$base/${file%index.html}" | sha)" && [ "$got" = "$want" ] && break
    [ "$try" = 5 ] && { echo "$file is not the new one" >&2; exit 1; }
    sleep 3
  done
done
echo "$base is the new site"
