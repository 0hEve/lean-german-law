#!/bin/sh
# Kernel-check everything: build DeLaw (types, checks, check_eq) and
# the generated designation tables (Gen/Tables, by lake, in parallel),
# then run every check shard Gen/Checks/*.lean with `lake env lean`.
# A shard passes when lean exits 0: every `by decide +kernel` theorem
# in it has been checked by the Lean kernel.
#
# Usage: sh tools/build-all.sh [jobs]     (default: number of CPUs)
# Writes one line per shard to stdout: PASS/FAIL, seconds, peak RSS (MB).
# Exit status 0 only if every shard passed; every shard is checked
# even when some fail.
set -e
cd "$(dirname "$0")/.."
JOBS="${1:-$(sysctl -n hw.ncpu 2>/dev/null || nproc)}"
START=$(date +%s)
echo "lean: $(lake env lean --version)"
echo "jobs: $JOBS"
echo "shards: $(ls Gen/Checks/*.lean | wc -l | tr -d ' ')"
lake build DeLaw
# lake builds the table modules in parallel on all cores
lake build GenTables -q
T1=$(date +%s)
echo "tables built in $((T1 - START)) s"
OUT=$(mktemp -d)
ls Gen/Checks/*.lean | xargs -P "$JOBS" -I{} sh tools/lean_shard.sh {} "$OUT"
cat "$OUT"/*.status | sort -k2
FAILS=$(cat "$OUT"/*.status | grep -c '^FAIL' || true)
T2=$(date +%s)
echo "shards checked in $((T2 - T1)) s; total $((T2 - START)) s"
MAXRSS=$(cat "$OUT"/*.status | awk '{gsub("MB","",$4); if ($4+0>m) m=$4+0} END {print m}')
echo "peak shard RSS: ${MAXRSS} MB"
rm -rf "$OUT"
if [ "$FAILS" -ne 0 ]; then
  echo "BUILD-ALL DONE: $FAILS SHARDS FAILED"
  exit 1
fi
echo "BUILD-ALL DONE"
