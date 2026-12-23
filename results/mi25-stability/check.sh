#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
R=$PWD
export PYTHONPATH="$R"
D="$R/run/flash-stability"
mkdir -p "$D"
T="$R/run/wt/mi25-stability"
exec > >(tee -a "$D/check.log") 2>&1
echo "Started $(date -Is)"
python3 -c 'from forge.engine import config_errors,load_config; from pathlib import Path; c=load_config(Path("run/wt/mi25-stability")); assert not config_errors(c) and "G9_RSPLIT" not in c["env"] and c["env"]["G9_SPLIT"]=="1,0:23" and int(c["env"]["G9_QSA_QG"])*512<=12288'
timeout 60 python3 tests/test_units.py
cd "$T"
git diff --check fb5aa18
if test -f tests/mi25_stability.cpp; then
    c++ -std=c++17 -fsanitize=undefined -fno-sanitize-recover=all -Wall -Wextra -Werror -I. tests/mi25_stability.cpp -o "$D/test-stability"
    "$D/test-stability"
fi
"$R/bin/hg9" build
for bin in g9-server g9-gen g9-kld g9-vbench g9-api-test; do test -x "build/bin/$bin"; done
echo "Build and CPU checks passed $(date -Is)"
"$R/bin/hg9" cpu -- ./build/bin/g9-api-test > "$D/api.log"
grep '^PASS: .* 0 failed' "$D/api.log"
echo "All local checks finished. GPU validation pending. $(date -Is)"
