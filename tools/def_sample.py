#!/usr/bin/env python3
"""Seeded precision samples for unit D (definitions).

Usage: python3 -I tools/def_sample.py SEED
Writes results/definitions-sample-<class>.csv: a seeded random sample
of each class, with the context needed to read it (the citing text and
the cited target's text). Verdicts are read by hand and kept in
results/definitions-verdicts.json, keyed by the row id.

Classes and sample sizes:
  extraction           40 extracted definitions (all kinds)
  wrongPath            every row (T defined elsewhere in the cited unit)
  absentDefTarget      20
  absent               20
  chainCycle           every row
  usageElsewhere       20 "im Sinne dieses Gesetzes" usages undefined at family
                       scope, term defined in another law
  usageNowhere         20 the same, term defined nowhere
"""
import csv
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402
import find_citations as fc  # noqa: E402

SIZES = {"extraction": 40, "absentDefTarget": 20, "absent": 20, "usageElsewhere": 20,
         "usageNowhere": 20, "wrongPath": None, "chainCycle": None}


def compat(p, q):
    return p == "" or q == "" or p == q or p.startswith(q + "/") or q.startswith(p + "/")


_models = {}


def model(slug):
    if slug not in _models:
        with open(os.path.join(parse_gii.data_dir(), "model", slug + ".json"),
                  encoding="utf-8") as fh:
            _models[slug] = json.load(fh)
    return _models[slug]


def target_text(slug, key, path, n=700):
    """Title and text of the cited unit part (compatible paths)."""
    law = model(slug)
    ctx, kind, label = key
    out = []
    for u in law["units"]:
        if u["type"] == kind and label in (u.get("labels") or []) and (u.get("anlageCtx") or "") == ctx:
            out.append(f"[{u['enbez']} {u.get('title') or ''}]")
            for s in fc.iter_segments({"units": [u]}):
                if s["note"] or s["fieldPath"] == "title":
                    continue
                p = fc.path_str(s["path"])
                if compat(p, path) and (path == "" or len(p) >= len(path) or path.startswith(p)):
                    out.append(f"({p}) {s['text']}")
    return re.sub(r"\s+", " ", " ".join(out))[:n]


def pick(rows, n, rnd):
    if n is None or len(rows) <= n:
        return list(rows)
    return rnd.sample(rows, n)


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20261209
    d = parse_gii.data_dir()
    res = os.path.join(ROOT, "results")
    defs = []
    for f in sorted(os.listdir(os.path.join(d, "defs"))):
        if f.endswith(".jsonl") and f not in ("defrefs.jsonl", "usages.jsonl", "derived.jsonl"):
            with open(os.path.join(d, "defs", f), encoding="utf-8") as fh:
                defs.extend(json.loads(x) for x in fh)
    with open(os.path.join(d, "defs", "defrefs.jsonl"), encoding="utf-8") as fh:
        refs = [json.loads(x) for x in fh]
    with open(os.path.join(d, "defs", "usages.jsonl"), encoding="utf-8") as fh:
        usages = [json.loads(x) for x in fh]
    # usage classes are computed by check_definitions; re-read them from the CSVs
    ucls = {}
    for cls, name in (("usageElsewhere", "undefinedElsewhere"), ("usageNowhere", "undefinedNowhere")):
        with open(os.path.join(res, f"definitions-usage-{name}.csv"), encoding="utf-8") as fh:
            ucls[cls] = list(csv.DictReader(fh))
    refcls = {}
    for cls in ("wrongPath", "absentDefTarget", "absent", "chainCycle"):
        with open(os.path.join(res, f"definitions-{cls}.csv"), encoding="utf-8") as fh:
            ids = {r["id"] for r in csv.DictReader(fh)}
        refcls[cls] = [r for r in refs if r["id"] in ids]
    for cls, n in SIZES.items():
        rnd = random.Random(f"{seed}:{cls}")
        path = os.path.join(res, f"definitions-sample-{cls}.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if cls == "extraction":
                w.writerow(["id", "law", "site", "term", "kind", "scope", "sentence"])
                defs.sort(key=lambda r: (r["slug"], r["unit"], r["path"], r["offset"], r["term"]))
                for r in pick(defs, n, rnd):
                    site = f"{r['type']}:{r['label']}" + ("/" + r["path"] if r["path"] else "")
                    w.writerow([f"{r['slug']}#{r['unit']}#{r['path']}#{r['offset']}#{r['term']}",
                                r["slug"], site, r["term"], r["kind"], r["scope"], r["sentence"]])
            elif cls in refcls:
                w.writerow(["id", "law", "term", "cands", "targets", "context", "targetText"])
                for r in pick(refcls[cls], n, rnd):
                    tt, tg = [], []
                    for t in r["targets"]:
                        if t.get("v") == "undefined":
                            tg.append(f"{t['tslug']}:{'|'.join(t['key'])}/{t['path']}")
                            tt.append(target_text(t["tslug"], t["key"], t["path"]))
                    w.writerow([r["id"], r["slug"], r["term"], ";".join(r["cands"]), " ; ".join(tg),
                                r["ctx"], " || ".join(tt)[:1500]])
            else:
                w.writerow(["id", "law", "kind", "site", "term", "cands", "definedIn", "context"])
                for r in pick(ucls[cls], n, rnd):
                    w.writerow([f"{r['law']}#{r['site']}#{r['term']}", r["law"], r["kind"],
                                r["site"], r["term"], r["cands"], r["definedIn"], r["context"]])
        print(path)


if __name__ == "__main__":
    main()
