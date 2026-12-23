#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
R=$PWD
mode=$1
shift
[[ $# -gt 0 && $mode =~ ^(screen|prefill|full|boundary|extended|widths|latency|kld|gsm)$ ]]
limit=600
case "$mode" in extended|gsm|kld) limit=2400;; esac
base=$R/run/wt/mi25-stability
(cd "$base" && tail -6 "$R/results/mi25-stability/verification.log" |sha256sum -c -)
unset HG9_HALT HG9_SIM G9_RSPLIT G9_TSPLIT G9_SPLIT
for pair in "$@"; do
  name=${pair%:*}
  tag=${pair#*:}
  [[ $tag =~ ^[a-z0-9-]+$ && $name =~ ^(base|layer-[a-z0-9-]+)$ ]]
  if [[ $name == base ]]; then cd "$base"; else cd "$R/run/wt/recover-$name"; fi
  test -z "$(git status --porcelain)"
  git diff --quiet 122e279 -- . ':!hg9/config.json'
  test ! -e "$R/results/recovery/$tag"
  export HG9_WT=$PWD
  PYTHONPATH="$R/recovery" python3 -c 'import guard,json,re
env=json.load(open("hg9/config.json"))["env"]
guard.require(re.fullmatch("1,0:2[234]",env.get("G9_SPLIT","")) and env.keys()<={"G9_SPLIT","G9_KV_HOST","G9_QSA_QG","G9_PCHUNK","G9_SPEC_ADAPT"}, "expected layer-only settings")
guard.health()'
  echo "$name $tag $(date -Is)"
  "$R/bin/hg9" gpu --max "$limit" -- python3 -u "$R/recovery/guard.py" "$tag" python3 -u "$R/recovery/trial.py" "$mode" "$base/build/bin/g9-server"
  git rev-parse HEAD > "$R/results/recovery/$tag/commit"
done
