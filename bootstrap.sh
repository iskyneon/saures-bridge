#!/bin/bash
set -euo pipefail
test "$(id -u)" = 0 || { echo "Запустите от root"; exit 1; }
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
curl -fsSL --retry 3 https://codeload.github.com/iskyneon/saures-bridge/tar.gz/refs/heads/main -o "$d/src.tgz"
tar --no-same-owner -xzf "$d/src.tgz" -C "$d" --strip-components=1
bash "$d/install.sh"
