#!/usr/bin/env python3
"""Compare refs/ verdicts with the verdict tools/generate_lean.py computes
(the one the Lean kernel re-proves), row by row.

Rows the Lean layer skips (outOfScope, lawUnresolved, range-inner,
non-§/Art/Anlage targets) are counted as skipped. For the rest, the
executable status here must agree with the Lean verdict, except where
the difference is by design: satzMissing (Lean does not see sentences)
and repealedTarget at path level (the model has no repeal flags below
the unit). Writes results/citations-lean-agreement.json.
"""
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import generate_lean as GL  # noqa: E402
import parse_gii  # noqa: E402


def main():
    d = parse_gii.data_dir()
    model = os.path.join(d, "model")
    refs = os.path.join(d, "refs")
    idx = json.load(open(os.path.join(model, "index.json"), encoding="utf-8"))
    stats = collections.Counter()
    tables = {}
    for law in idx["laws"]:
        with open(os.path.join(model, law["slug"] + ".json"), encoding="utf-8") as fh:
            tables[law["slug"]] = GL.Table(json.load(fh), collections.Counter())
    # designations covered by repealed ranges, as generate_lean.main adds them
    for slug in sorted(tables):
        p = os.path.join(refs, slug + ".jsonl")
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8"):
            c = GL.classify_ref(json.loads(line), slug, tables, collections.Counter())
            if c is not None:
                tables[c[1]].cover(c[2])
    for t in tables.values():
        if t.covered:
            t.finalize()
    agree = collections.Counter()
    examples = collections.defaultdict(list)
    for slug in sorted(tables):
        p = os.path.join(refs, slug + ".jsonl")
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8"):
            r = json.loads(line)
            c = GL.classify_ref(r, slug, tables, stats)
            if c is None:
                agree["skippedByLean"] += 1
                continue
            form, tslug, key, path, site = c
            v, _, _ = GL.verdict(tables[tslug], key, path)
            mine = r["status"]
            mine_n = "ok" if mine in ("resolved", "satzMissing") else mine
            tbl = tables[tslug]
            dup = len(tbl.key_units.get(tuple(key), [])) > 1
            if mine_n == v:
                k = "agree"
            elif mine == "repealedTarget" and r.get("repealedLevel") == "path" and \
                    v in ("ok", "pathMissing"):
                k = "byDesign:pathRepealed"       # no repeal flags below units
            elif r.get("targetVia") == "heading":
                k = "byDesign:headingOnly"        # Anlage/Artikel is a heading
            elif dup:
                k = "byDesign:duplicateDesignation"   # Lean takes the first
            else:
                k = f"differ:{mine}->{v}"
            agree[k] += 1
            if k != "agree" and len(examples[k]) < 5:
                examples[k].append({"slug": slug, "text": r["text"], "key": key, "path": path,
                                    "target": r["target"]})
    out = {"rows": dict(agree), "examples": examples}
    res = os.path.join(os.path.dirname(HERE), "results", "citations-lean-agreement.json")
    with open(res, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps(dict(agree), indent=1))


if __name__ == "__main__":
    main()
