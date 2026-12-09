#!/bin/sh
# Kernel-check unit E's shards: build DeLaw, the table modules they
# import (unit L's Gen/Tables and Gen/Enabling/Tables), then run every
# shard Gen/Enabling/V*.lean (validity of the tables written here) and
# Gen/Enabling/E*.lean (one theorem per regulation) with `lake env lean`.
#
# Usage: sh tools/build-enabling.sh [jobs]
# Writes one line per shard: PASS/FAIL, seconds, peak RSS (MB).
# Exit status 0 only if every shard passed.
set -e
cd "$(dirname "$0")/.."
export PATH="$HOME/.elan/bin:$PATH"
JOBS="${1:-$(sysctl -n hw.ncpu 2>/dev/null || nproc)}"
START=$(date +%s)
echo "lean: $(lake env lean --version)"
echo "jobs: $JOBS"
echo "shards: $(ls Gen/Enabling/V*.lean Gen/Enabling/E*.lean | wc -l | tr -d ' ')"
lake build DeLaw
lake build GenTables GenEnabling -q
T1=$(date +%s)
echo "tables built in $((T1 - START)) s"
OUT=$(mktemp -d)
ls Gen/Enabling/V*.lean Gen/Enabling/E*.lean | xargs -P "$JOBS" -I{} sh tools/lean_shard.sh {} "$OUT"
cat "$OUT"/*.status | sort -k2
FAILS=$(cat "$OUT"/*.status | grep -c '^FAIL' || true)
T2=$(date +%s)
echo "shards checked in $((T2 - T1)) s; total $((T2 - START)) s"
MAXRSS=$(cat "$OUT"/*.status | awk '{gsub("MB","",$4); if ($4+0>m) m=$4+0} END {print m}')
echo "peak shard RSS: ${MAXRSS} MB"
rm -rf "$OUT"
if [ "$FAILS" -ne 0 ]; then
  echo "BUILD-ENABLING DONE: $FAILS SHARDS FAILED"
  exit 1
fi
echo "BUILD-ENABLING DONE"
