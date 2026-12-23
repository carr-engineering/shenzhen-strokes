#!/usr/bin/env bash
# Uploads site/dist and switches to it: site/deploy.sh NAME, or site/deploy.sh --back for the release before.
# Run by .github/workflows/release.yml; the key it uses can do nothing else (site/server/strokes-deploy).
set -euo pipefail
host="${SITE_HOST:-strokes-deploy@45.115.38.102}"; dist="$(cd "$(dirname "$0")" && pwd)/dist"
if [ "${1:?}" = --back ]; then exec ssh "$host" back; fi
test -f "$dist/index.html" || { echo "Build the site first (site/README.md)" >&2; exit 1; }
rsync -a --chmod=D755,F644 "$dist/" "$host:$1/"
ssh "$host" "activate $1"
