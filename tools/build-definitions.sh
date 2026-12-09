#!/bin/sh
# Kernel-check the definition-reference shards (unit D): build DeLaw
# (including DeLaw/Definitions.lean and its soundness proofs), then run
# every shard Gen/Definitions/D*.lean with `lake env lean` in parallel.
# Usage: sh tools/build-definitions.sh [jobs]
# Prints PASS/FAIL, seconds and peak RSS per shard (tools/lean_shard.sh);
# exits 0 only if every shard passed.
set -e
cd "$(dirname "$0")/.."
JOBS="${1:-$(sysctl -n hw.ncpu 2>/dev/null || nproc)}"
START=$(date +%s)
echo "lean: $(lake env lean --version)"
echo "jobs: $JOBS"
echo "shards: $(ls Gen/Definitions/D*.lean | wc -l | tr -d ' ')"
lake build DeLaw
OUT=$(mktemp -d)
ls Gen/Definitions/D*.lean | xargs -P "$JOBS" -I{} sh tools/lean_shard.sh {} "$OUT"
cat "$OUT"/*.status | sort -k2
FAILS=$(cat "$OUT"/*.status | grep -c '^FAIL' || true)
T2=$(date +%s)
echo "total $((T2 - START)) s"
MAXRSS=$(cat "$OUT"/*.status | awk '{gsub("MB","",$4); if ($4+0>m) m=$4+0} END {print m}')
echo "peak shard RSS: ${MAXRSS} MB"
rm -rf "$OUT"
if [ "$FAILS" -ne 0 ]; then
  echo "BUILD-DEFINITIONS DONE: $FAILS SHARDS FAILED"
  exit 1
fi
echo "BUILD-DEFINITIONS DONE"
