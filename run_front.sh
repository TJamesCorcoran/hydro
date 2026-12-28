#!/usr/bin/env bash
set -Eeuo pipefail
trap 'echo "Front parcel run failed at line $LINENO: $BASH_COMMAND" >&2' ERR
cd "$(dirname "$0")"
py=_CODEX/venv/bin/python
out=_CODEX/front
test -x "$py"
test -s _CODEX/current.kml
test -s _CODEX/weare.geojson
"$py" front.py
g++ -std=c++17 -Wall -Wextra -Werror -O3 -shared -fPIC route.cpp -o "$out/build.so"
mv "$out/build.so" "$out/route.so"
"$py" robustness.py
"$py" -u experiment.py
"$py" export_front.py
test -s "$out/index.html"
echo "Open $PWD/$out/index.html"
