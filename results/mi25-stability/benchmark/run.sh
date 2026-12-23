#!/bin/bash
set -eu
cd /home/user/helios900/helios-g9
D=$PWD/results/mi25-stability/benchmark
cd run/wt/mi25-stability
export HG9_WT=$PWD
tail -6 "$D/../verification.log"|sha256sum -c -
test ! -e /var/lib/study/HALT
test -z "$(ls -A /sys/class/kfd/kfd/proc)"
../../../bin/hg9 gpu --max 1200 -- python3 -u "$D/bench_run.py"
