#!/usr/bin/env python3
"""Merge the hand-read verdicts into the samples and count them (unit D).

Usage: python3 -I tools/def_verdicts.py
Reads  results/definitions-verdicts.json (hand-made) and
       results/definitions-sample-<class>.csv (tools/def_sample.py).
Writes the verdict and note of every row into its sample CSV (columns
`verdict`, `note`), and a `summary` per class into the verdicts file:
rows read, rows supporting the class's claim, precision, the verdict
counts, and whether the class meets the 90 % bar for being called a
fault. Fails if a sample row has no verdict or a verdict no row, so the
verdicts always cover the committed sample exactly.
"""
import collections
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
BAR = 0.9


def main():
    vp = os.path.join(RES, "definitions-verdicts.json")
    with open(vp, encoding="utf-8") as fh:
        ver = json.load(fh)
    bad = []
    for cls, v in ver.items():
        if not isinstance(v, dict) or "rows" not in v:
            continue
        path = os.path.join(RES, f"definitions-sample-{cls}.csv")
        with open(path, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        ids = [r["id"] for r in rows]
        missing = [i for i in ids if i not in v["rows"]]
        extra = [i for i in v["rows"] if i not in ids]
        if missing or extra:
            bad.append((cls, missing, extra))
            continue
        cols = [c for c in rows[0].keys() if c not in ("verdict", "note")] + ["verdict", "note"]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            for r in rows:
                r = dict(r)
                r.update(v["rows"][r["id"]])
                w.writerow(r)
        c = collections.Counter(x["verdict"] for x in v["rows"].values())
        n, k = len(ids), c.get(v["claim"], 0)
        v["summary"] = {"read": n, "claim": v["claim"], "supporting": k,
                        "precision": round(k / n, 3) if n else None,
                        "verdicts": dict(sorted(c.items())),
                        "meetsFaultBar": bool(n >= 20 and k / n >= BAR)}
    if bad:
        for cls, m, e in bad:
            print(f"{cls}: {len(m)} sample rows without verdict {m[:3]}, "
                  f"{len(e)} verdicts without row {e[:3]}", file=sys.stderr)
        sys.exit(1)
    with open(vp, "w", encoding="utf-8") as fh:
        json.dump(ver, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    for cls, v in ver.items():
        if isinstance(v, dict) and "summary" in v:
            print(cls, json.dumps(v["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
