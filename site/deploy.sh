#!/usr/bin/env bash
# Uploads site/dist as a new release and switches to it: site/deploy.sh USER@HOST. The last three releases stay for going back.
set -euo pipefail
host="$1"; here="$(cd "$(dirname "$0")" && pwd)"; base=/var/www/shenzhen-strokes; release="$(date -u +%Y%m%d%H%M%S)"
test -f "$here/dist/index.html" || { echo "Build the site first (site/README.md)" >&2; exit 1; }
ssh "$host" "mkdir -p $base/releases/$release"
rsync -a --chmod=D755,F644 "$here/dist/" "$host:$base/releases/$release/"
ssh "$host" "ln -sfn releases/$release $base/next && mv -T $base/next $base/current && cd $base/releases && ls -1 | sort | head -n -3 | xargs -r rm -rf --"
