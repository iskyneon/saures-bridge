#!/bin/bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 tools/dashboard-test.py "$tmp"
for mode in overview object plugs map schedule log mobile; do
    size=1300,950
    if [ "$mode" = mobile ]; then size=390,844; fi
    google-chrome --headless --disable-gpu --no-first-run --user-data-dir="$tmp/profile" --window-size="$size" --hide-scrollbars --dump-dom --screenshot="$PWD/$mode.png" "file://$tmp/dashboard.html#$mode" > "$tmp/dom"
    grep -q '<title>BRIDGE_UI_OK</title>' "$tmp/dom"
    test -s "$mode.png"
done
