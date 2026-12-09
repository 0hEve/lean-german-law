#!/usr/bin/env python3
"""Check that the definition theorems in Gen/Definitions state exactly
the rows of results/definitions-lean-undefined.csv (unit D).

Usage: python3 -I tools/def_lean_check.py
Reads every `theorem ... : dcheck ... = ⟨[...], []⟩` in
Gen/Definitions/D*.lean, counts the faults in its list and compares the
count, theorem by theorem, with the CSV. The kernel checks that each
list is right; this check ties the committed CSV to the lists.
"""
import collections
import csv
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THM = re.compile(r"^theorem (\S+) : dcheck \S+ \S+ = ⟨\[(.*)\], \[\]⟩ := by", re.M)
FAULT = re.compile(r'\("(?:[^"\\]|\\.)*", "(?:[^"\\]|\\.)*", ⟨')


def main():
    lean = collections.Counter()
    shards = sorted(glob.glob(os.path.join(ROOT, "Gen", "Definitions", "D*.lean")))
    for f in shards:
        with open(f, encoding="utf-8") as fh:
            src = fh.read()
        for m in THM.finditer(src):
            lean["DeLaw.GenDefs." + m.group(1)] = len(FAULT.findall(m.group(2)))
    with open(os.path.join(ROOT, "results", "definitions-lean-undefined.csv"),
              encoding="utf-8") as fh:
        rows = collections.Counter(r["theorem"] for r in csv.DictReader(fh))
    diff = {t for t in set(lean) | set(rows) if lean.get(t, 0) != rows.get(t, 0)}
    print(f"shards {len(shards)}, theorems {len(lean)}, faults in theorems "
          f"{sum(lean.values())}, rows in CSV {sum(rows.values())}, mismatches {len(diff)}")
    if diff:
        for t in sorted(diff)[:10]:
            print(f"  {t}: lean {lean.get(t, 0)}, csv {rows.get(t, 0)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
