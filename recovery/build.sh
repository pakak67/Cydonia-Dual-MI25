#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
R=$PWD
for name in "$@"; do
    [[ $name =~ ^[a-z0-9-]+$ ]]
    cd "$R/run/wt/recover-$name"
    test -z "$(git status --porcelain)"
    out="$R/results/recovery/build-$name-$(git rev-parse --short HEAD)"
    mkdir "$out"
    git rev-parse HEAD >"$out/commit"
    git -c core.whitespace=cr-at-eol diff --check 122e279
    c++ -std=c++17 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all -I. tests/mi25_stability.cpp -o "$R/run/recovery/test-$name"
    "$R/run/recovery/test-$name" |tee "$out/exchange.log"
    "$R/bin/hg9" build | tee "$out/build.log"
    "$R/bin/hg9" cpu -- ./build/bin/g9-api-test > "$out/api.log"
    grep '^PASS: .* 0 failed' "$out/api.log"
    sha256sum hg9/config.json build/bin/g9-{gen,server,kld,vbench,api-test} > "$out/sha256"
done
