#!/bin/bash
set -Eeuo pipefail
cd "$(dirname "$0")"
src=$PWD
trap 'echo "Install failed at line $LINENO: $BASH_COMMAND" >&2' ERR
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'ATS image requires x86-64 Linux' >&2; exit 1; }
python3 -c 'import sys;assert sys.version_info >= (3,11), "Python 3.11+ required"'
mkdir -p _CODEX/runtime
python3 -m venv _CODEX/venv
export PATH="$src/_CODEX/venv/bin:$PATH"
python -m pip install -q -r requirements.txt
python -m pip check
cd _CODEX/runtime
if ! command -v proot >/dev/null; then
  if [[ ! -s proot.deb ]]; then
    curl -fLsS --retry 3 https://archive.ubuntu.com/ubuntu/pool/universe/p/proot/proot_5.1.0-1.3_amd64.deb -o proot.deb.part
    mv proot.deb.part proot.deb
  fi
  echo '01a5d27c4ac16e184bdb356c9e69fa7d494325ac653c4cd64fae4c3fc63cdbbb  proot.deb' | sha256sum -c
  dpkg-deb -x proot.deb tools
  tools/usr/bin/proot --version >/dev/null
fi
rev=978d90338416978bb1cd6147de031a6fa944ce3f
if [[ ! -d demos/.git ]]; then
  git init -q demos
  git -C demos fetch --depth=1 https://github.com/amanzi/ats-demos.git "$rev"
  git -C demos checkout -q --detach FETCH_HEAD
fi
[[ $(git -C demos rev-parse HEAD) == "$rev" ]]
if [[ ! -f root/.installed-7837da0f ]]; then
  python "$src/fetch.py"
  mkdir -p root
  for i in {1..33}; do
    tar xzf "layer$i" -C root --no-same-owner --exclude='dev/*' --exclude='.wh.*'
  done
  "$src/shell" ats --version 2>&1 | grep '7837da0f'
  touch root/.installed-7837da0f
fi
for pair in '04_integrated_hydro infiltration_limited1' '06_arctic_hydrology permafrost_column'; do
  read -r suite demo <<<"$pair"
  mkdir -p "demos/$suite/$demo"
  cp "demos/$suite/$demo.xml" "demos/$suite/$demo/"
done
testdir=root/home/amanzi_user/amanzi/src/physics/ats/testing/ats-regression-tests/12_engineered_water
mkdir -p tile/test
cp -r "$testdir/data" tile/
cp "$testdir/1d_dist_tiles.xml" tile/test/
"$src/rebuild"
echo "Installed. Run ./rerun.sh from $src"
