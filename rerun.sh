#!/bin/bash
set -Eeuo pipefail
cd "$(dirname "$0")"
trap 'echo "Hydrology failure at line $LINENO: $BASH_COMMAND" >&2' ERR
src=$PWD
export PATH="$src/_CODEX/venv/bin:$PATH" MPLBACKEND=Agg
[[ -x _CODEX/venv/bin/python ]] || { echo "Run ./install.sh first" >&2; exit 1; }
cd _CODEX/runtime
args=()
if [[ -f farm.kml ]]; then
 python "$src/terrain.py" >terrain.log
 args=(--terrain)
 test -s terrain6ft.tif
fi
python "$src/plot.py"
for spec in 'demos/04_integrated_hydro/infiltration_limited1 infiltration_limited1' 'demos/06_arctic_hydrology/permafrost_column permafrost_column' 'tile/test 1d_dist_tiles';do
 read -r d model <<< "$spec"
 "$src/solve" "$d" "$model" >"$model.log"
done
for state in dry wet frozen thaw;do
 for suffix in '' _control;do
  d=storm/$state$suffix
  echo "Solving $d"
  "$src/solve" "$d" run >"$d/result"
 done
done
python "$src/tiles.py" > checks.log
python "$src/check.py" >> checks.log
python "$src/charts.py" "${args[@]}"
for f in results.pdf hourly.csv summary.csv ; do test -s "$f"; done
