#!/usr/bin/env python3
"""Print N seeded random Absätze (whole text, nested items included) with
the citations refs/ has for them, for a recall check read by hand.

Usage: python3 -I tools/cit_recall.py [N] [seed]"""
import collections
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261211
    d = parse_gii.data_dir()
    idx = json.load(open(os.path.join(d, "model", "index.json"), encoding="utf-8"))
    rng = random.Random(seed)
    slugs = [x["slug"] for x in idx["laws"]]
    picked = 0
    while picked < n:
        slug = rng.choice(slugs)
        law = json.load(open(os.path.join(d, "model", slug + ".json"), encoding="utf-8"))
        units = [u for u in law["units"] if u["type"] in ("para", "art") and u["absaetze"]
                 and not u["repealed"]]
        if not units:
            continue
        u = rng.choice(units)
        i = rng.randrange(len(u["absaetze"]))
        a = u["absaetze"][i]
        fp = f"abs:{a['label']}" if a["label"] else f"p:{i}"
        found = collections.Counter()
        for line in open(os.path.join(d, "refs", slug + ".jsonl"), encoding="utf-8"):
            r = json.loads(line)
            if r["src"]["unit"] == u["id"] and (r["src"]["fieldPath"] == fp
                                               or r["src"]["fieldPath"].startswith(fp + "/")):
                found[r["text"]] += 1
        picked += 1
        print(f"=== {picked} {slug} {u['enbez']} {fp}")
        print(a["fulltext"][:2500])
        for t, c in found.items():
            print(f"   FOUND x{c}: {t}")


if __name__ == "__main__":
    main()
