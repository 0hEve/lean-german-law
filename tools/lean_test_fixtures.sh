#!/bin/sh
# Test the Lean layer on the hand-made citation fixture
# (tests/fixtures/refs: real BGB/HGB/GG citations plus deliberately
# broken ones). Generates shards for bgb, gg, hgb into a temporary
# directory (Gen/ and results/ are not touched), kernel-checks them,
# compares the theorems with the CSVs, and checks that every fixture
# row whose `status` names a fault is in the proved list of that fault.
# Usage: sh tools/lean_test_fixtures.sh [--raw]
set -e
cd "$(dirname "$0")/.."
TMP=$(mktemp -d)
python3 tools/generate_lean.py --only bgb,gg,hgb --refs tests/fixtures/refs \
  --out "$TMP/Gen" --results "$TMP/results" "$@" 2>/dev/null
lake build DeLaw -q
LP=$(lake env printenv LEAN_PATH)
mkdir -p "$TMP/lib/Gen/Tables"
for f in "$TMP"/Gen/Tables/*.lean; do
  n=$(basename "$f" .lean)
  LEAN_PATH="$LP" lean -R "$TMP" -o "$TMP/lib/Gen/Tables/$n.olean" "$f"
done
for f in "$TMP"/Gen/Checks/*.lean; do
  LEAN_PATH="$TMP/lib:$LP" lean "$f"
  echo "PASS $(basename "$f")"
done
python3 tools/lean_check_faults.py "$TMP/Gen" "$TMP/results"
python3 - "$TMP/results" <<'PY'
import csv, glob, json, os, sys
res = sys.argv[1]
names = {"unitMissing": "unit-missing", "pathMissing": "path-missing",
         "repealedTarget": "repealed-target"}
proved = {c: set() for c in names}
for c, n in names.items():
    with open(os.path.join(res, f"faults-{n}.csv"), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            proved[c].add((r["law"], r["src_unit"], r["text"]))
bad = 0
total = 0
for path in sorted(glob.glob("tests/fixtures/refs/*.jsonl")):
    for line in open(path, encoding="utf-8"):
        row = json.loads(line)
        key = (row["src"]["slug"], str(row["src"]["unit"]), row["text"])
        want = row["status"] if row["status"] in names else None
        got = [c for c in names if key in proved[c]]
        total += 1
        if (want and got != [want]) or (not want and got):
            bad += 1
            print("UNEXPECTED", key, "want", want, "got", got)
print(f"fixture rows: {total}, unexpected verdicts: {bad}")
sys.exit(1 if bad else 0)
PY
rm -rf "$TMP"
echo "FIXTURE TEST PASSED"
