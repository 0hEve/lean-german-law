#!/usr/bin/env python3
"""Draw the seeded, stratified precision sample of citation rows.

Input:  $DELAW_DATA/refs/*.jsonl (tools/find_citations.py)
Output: results/citations-sample.csv

Strata are (form, status) for the executable verdicts and the
outOfScope class for classified rows. Every fault status gets its
own stratum so that fault rows can be judged separately. The seed
and the quotas are fixed here, so the sample is reproducible from
the same refs/.

Usage: python3 -I tools/cit_sample.py [seed]
"""
import csv
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402

QUOTAS = [
    # (stratum name, predicate, n)
    ("relative/resolved", lambda r: r["form"] == "relative" and r["status"] == "resolved", 30),
    ("internal/resolved", lambda r: r["form"] == "internal" and r["status"] == "resolved", 30),
    ("external/resolved", lambda r: r["form"] == "external" and r["status"] == "resolved", 30),
    ("lawUnresolved", lambda r: r["status"] == "lawUnresolved", 12),
    ("outOfScope/eu+international", lambda r: r["outOfScopeClass"] in ("eu", "international"), 12),
    ("outOfScope/context", lambda r: r["outOfScopeClass"] in ("ambiguousContext", "anlageText",
                                                              "unanchored", "anaphoric"), 12),
    ("outOfScope/other", lambda r: r["status"] == "outOfScope" and r["outOfScopeClass"] not in (
        "eu", "international", "ambiguousContext", "anlageText", "unanchored", "anaphoric",
        "note"), 12),
    ("outOfScope/note", lambda r: r["outOfScopeClass"] == "note", 10),
    ("unitMissing", lambda r: r["status"] == "unitMissing", 25),
    ("pathMissing", lambda r: r["status"] == "pathMissing", 25),
    ("repealedTarget", lambda r: r["status"] == "repealedTarget", 20),
    ("satzMissing", lambda r: r["status"] == "satzMissing", 20),
]

FIELDS = ["id", "stratum", "srcSlug", "srcUnit", "srcLabel", "srcType", "fieldPath",
          "text", "form", "status", "outOfScopeClass", "targetSlug", "targetType",
          "targetLabel", "targetPath", "targetSatz", "lawText", "extra", "ctx"]


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20261209
    d = parse_gii.data_dir()
    refdir = os.path.join(d, "refs")
    pools = {name: [] for name, _, _ in QUOTAS}
    for f in sorted(os.listdir(refdir)):
        if not f.endswith(".jsonl"):
            continue
        with open(os.path.join(refdir, f), encoding="utf-8") as fh:
            for i, line in enumerate(fh):
                r = json.loads(line)
                r["_key"] = f"{f[:-6]}#{i}"
                for name, pred, _ in QUOTAS:
                    if pred(r):
                        pools[name].append(r)
                        break
    rng = random.Random(seed)
    out = []
    for name, _, n in QUOTAS:
        pool = pools[name]
        for r in rng.sample(pool, min(n, len(pool))):
            t = r["target"]
            extra = {k: r[k] for k in ("pathNote", "satzCount", "noteStatus", "attrBy",
                                       "contextNames", "pinnedVersion", "noteKind",
                                       "inherited", "range", "rangeInner", "lawAmbiguous")
                     if r.get(k)}
            out.append({
                "id": r["_key"], "stratum": name, "srcSlug": r["src"]["slug"],
                "srcUnit": r["src"]["unit"], "srcLabel": r["src"]["label"],
                "srcType": r["src"]["type"], "fieldPath": r["src"]["fieldPath"],
                "text": r["text"], "form": r["form"], "status": r["status"],
                "outOfScopeClass": r["outOfScopeClass"] or "", "targetSlug": t["slug"] or "",
                "targetType": t["unitType"] or "", "targetLabel": t["label"] or "",
                "targetPath": t["path"], "targetSatz": t["satz"] or "",
                "lawText": t["lawText"] or "", "extra": json.dumps(extra, ensure_ascii=False),
                "ctx": r["ctx"]})
    res = os.path.join(os.path.dirname(HERE), "results")
    os.makedirs(res, exist_ok=True)
    with open(os.path.join(res, "citations-sample.csv"), "w", encoding="utf-8",
              newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out)
    print(f"seed {seed}: {len(out)} rows; pool sizes:",
          {k: len(v) for k, v in pools.items()}, file=sys.stderr)


if __name__ == "__main__":
    main()
