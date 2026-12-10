#!/usr/bin/env python3
"""Independent second reading of the rules pilot: sample, text, summary.

Run with `python3 -I tools/verify_rules_sample.py <command>`.

  sample     draw the seeded stratified sample of rules and write
             results/verify-rules-sample.csv
  text ID..  print the official text (GII XML) of the unit of each rule
             and of the units its edges point to, for the reader
  summary    read results/verify-rules-verdicts.json (written by hand,
             one verdict per field per sampled rule, plus one per
             combination theorem claim) and write
             results/verify-rules-summary.json

Sampling (seed 20261213):
  1. Per-law quota: GG 25, BGB 10, StGB 10 (45 rules).
  2. Rules carrying at least one edge with explicit = False (target
     identified by subject matter, not named by the text) are drawn
     first, 15 in all, split across laws by largest remainder in
     proportion to how many such rules each law has.
  3. The rest of each law's quota is filled by stratifying on kind:
     kinds are visited in a seeded random order, round robin, and one
     not-yet-drawn rule of that kind is drawn at random each visit,
     so every kind of a law appears before any kind appears twice.

The reading never uses results/rules-second-reading.json or
results/rules-summary.json.
"""
import csv
import json
import math
import os
import random
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import rules_data_bgb  # noqa: E402
import rules_data_gg  # noqa: E402
import rules_data_stgb  # noqa: E402

SEED = 20261213
QUOTA = {"gg": 25, "bgb": 10, "stgb": 10}
IMPLICIT_TOTAL = 15
LAWS = {"gg": rules_data_gg.RULES, "bgb": rules_data_bgb.RULES,
        "stgb": rules_data_stgb.RULES}
FIELDS = ["kind", "statement", "conditions", "consequence", "addressee", "edges"]
SAMPLE_CSV = os.path.join(ROOT, "results", "verify-rules-sample.csv")
VERDICTS = os.path.join(ROOT, "results", "verify-rules-verdicts.json")
SUMMARY = os.path.join(ROOT, "results", "verify-rules-summary.json")
DATA = os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def implicit(r):
    return any(not e["explicit"] for e in r["edges"])


def largest_remainder(total, weights):
    s = sum(weights.values())
    raw = {k: total * w / s for k, w in weights.items()}
    out = {k: math.floor(v) for k, v in raw.items()}
    rest = total - sum(out.values())
    for k in sorted(raw, key=lambda k: (-(raw[k] - out[k]), k))[:rest]:
        out[k] += 1
    return out


def draw():
    rng = random.Random(SEED)
    imp_counts = {law: sum(implicit(r) for r in rs) for law, rs in LAWS.items()}
    imp_quota = largest_remainder(IMPLICIT_TOTAL, imp_counts)
    chosen = []
    for law in ("gg", "bgb", "stgb"):
        rs = LAWS[law]
        imp = [r for r in rs if implicit(r)]
        picked = rng.sample(imp, min(imp_quota[law], len(imp), QUOTA[law]))
        stratum = {r["id"]: "implicit-edge" for r in picked}
        left = [r for r in rs if r["id"] not in stratum]
        kinds = sorted({r["kind"] for r in left})
        rng.shuffle(kinds)
        by_kind = {k: [r for r in left if r["kind"] == k] for k in kinds}
        while len(picked) < QUOTA[law]:
            progressed = False
            for k in kinds:
                if len(picked) >= QUOTA[law]:
                    break
                pool = [r for r in by_kind[k] if r["id"] not in stratum]
                if not pool:
                    continue
                r = rng.choice(pool)
                picked.append(r)
                stratum[r["id"]] = "kind:" + k
                progressed = True
            if not progressed:
                break
        order = {r["id"]: i for i, r in enumerate(rs)}
        for r in sorted(picked, key=lambda r: order[r["id"]]):
            chosen.append((law, stratum[r["id"]], r))
    return chosen, imp_quota


def target_str(t):
    if t[0] == "rule":
        return t[1]
    if t[0] == "prov":
        return "prov:%s %s %s %s" % (t[1], t[2], t[3], t[4])
    return "other:" + t[1]


def cmd_sample():
    chosen, imp_quota = draw()
    with open(SAMPLE_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "law", "stratum", "kind", "src", "addressee",
                    "statement", "conditions", "consequence", "edges", "quote"])
        for law, stratum, r in chosen:
            s = r["src"]
            src = "%s %s %s %s S.%s" % (s["slug"], s["kind"], s["label"], s["path"], s["satz"])
            edges = " | ".join("%s -> %s [%s] \"%s\"" % (
                e["rel"], target_str(e["target"]),
                "explicit" if e["explicit"] else "IMPLICIT", e["words"]) for e in r["edges"])
            w.writerow([r["id"], law, stratum, r["kind"], src, r["addressee"],
                        r["statement"], " ; ".join(r["conditions"]),
                        r["consequence"], edges, r["quote"]])
    per = {}
    for law, stratum, r in chosen:
        per.setdefault(law, {"n": 0, "implicit": 0, "kinds": {}})
        per[law]["n"] += 1
        per[law]["implicit"] += stratum == "implicit-edge"
        per[law]["kinds"][r["kind"]] = per[law]["kinds"].get(r["kind"], 0) + 1
    print(json.dumps({"n": len(chosen), "implicit_quota": imp_quota, "per_law": per},
                     indent=1))


# ------------------------------------------------------------------ text

_laws = {}


def _text(el):
    parts = []

    def walk(e):
        if e.tag in ("BR", "DT", "DD", "LA", "P"):
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                parts.append(c.tail)
    walk(el)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def unit_text(slug, kind, label):
    if slug not in _laws:
        _laws[slug] = ET.parse(os.path.join(DATA, "raw", "gii", slug + ".xml")).getroot()
    want = ("§ " if kind == "para" else "Art ") + label
    for norm in _laws[slug].iter("norm"):
        en = norm.find("metadaten/enbez")
        if en is not None and (en.text or "").strip() == want:
            c = norm.find("textdaten/text/Content")
            if c is not None:
                return "\n".join(_text(p) for p in c.findall("P"))
    return "(not found)"


def cmd_text(ids):
    allr = {r["id"]: r for rs in LAWS.values() for r in rs}
    for i in ids:
        r = allr[i]
        s = r["src"]
        print("=" * 70)
        print(i, s)
        print(unit_text(s["slug"], s["kind"], s["label"]))
        for e in r["edges"]:
            t = e["target"]
            if t[0] == "prov":
                print("-- edge target", target_str(t))
                print(unit_text(t[1], t[2], t[3]))


# --------------------------------------------------------------- summary

def wilson(k, n, z=1.959964):
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def rate(k, n):
    return {"right": k, "n": n, "share": round(k / n, 4) if n else None,
            "wilson95": wilson(k, n)}


def cmd_summary():
    v = json.load(open(VERDICTS, encoding="utf-8"))
    rules = v["rules"]
    sample_ids = [r[2]["id"] for r in draw()[0]]
    assert sorted(x["id"] for x in rules) == sorted(sample_ids), "verdicts do not match sample"
    out = {"method": "Independent reading of a seeded stratified sample (seed %d); "
                     "each field judged right / wrong / debatable against the GII text. "
                     "'Strict' counts only 'right' as right; 'lenient' counts "
                     "'debatable' as right. Intervals: Wilson score, 95 %%." % SEED,
           "n_rules": len(rules)}

    def block(sel):
        res = {}
        for mode, ok in (("strict", {"right"}), ("lenient", {"right", "debatable"})):
            allf = sum(all(x["fields"][f]["verdict"] in ok for f in FIELDS) for x in sel)
            res[mode] = {"all_fields": rate(allf, len(sel)),
                         "per_field": {f: rate(sum(x["fields"][f]["verdict"] in ok for x in sel),
                                               len(sel)) for f in FIELDS}}
        res["counts"] = {f: {k: sum(x["fields"][f]["verdict"] == k for x in sel)
                             for k in ("right", "debatable", "wrong")} for f in FIELDS}
        return res

    out["overall"] = block(rules)
    out["per_law"] = {law: block([x for x in rules if x["law"] == law]) for law in QUOTA}
    out["implicit_edge_rules"] = block([x for x in rules if x["has_implicit_edge"]])
    out["wrong_fields"] = [{"id": x["id"], "field": f, "note": x["fields"][f]["note"]}
                           for x in rules for f in FIELDS
                           if x["fields"][f]["verdict"] == "wrong"]
    out["debatable_fields"] = [{"id": x["id"], "field": f, "note": x["fields"][f]["note"]}
                               for x in rules for f in FIELDS
                               if x["fields"][f]["verdict"] == "debatable"]
    th = v["theorems"]
    out["theorems"] = {
        "n": len(th),
        "counts": {k: sum(t["verdict"] == k for t in th) for k in ("right", "debatable", "wrong")},
        "wrong_or_debatable": [t for t in th if t["verdict"] != "right"],
    }
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    o = out["overall"]
    print("rules", len(rules), "all-fields strict", o["strict"]["all_fields"],
          "lenient", o["lenient"]["all_fields"])
    for law in QUOTA:
        p = out["per_law"][law]
        print(law, p["strict"]["all_fields"], p["lenient"]["all_fields"])
    for f in FIELDS:
        print(f, o["strict"]["per_field"][f], o["counts"][f])
    print("theorems", out["theorems"]["counts"])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "sample"
    if cmd == "sample":
        cmd_sample()
    elif cmd == "text":
        cmd_text(sys.argv[2:])
    elif cmd == "summary":
        cmd_summary()
    else:
        sys.exit("unknown command " + cmd)
