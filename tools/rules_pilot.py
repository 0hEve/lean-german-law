#!/usr/bin/env python3
"""Rules pilot (unit R): verify the hand-encoded rules and write the
kernel-checked slice files.

    python3 tools/rules_pilot.py            # verify, write Rules/*.lean and results
    python3 tools/rules_pilot.py --check    # ... and kernel-check Rules/*.lean

Input: the hand-encoded rules in tools/rules_data_{gg,bgb,stgb}.py, the
official XML ($DELAW_DATA/raw/gii/<slug>.xml) and the structural model
($DELAW_DATA/model/<slug>.json, re-read on every run).

Executable checks (Python, this file):
- quote: every rule's quote is a substring of the text at its source
  path in the official XML (whitespace-normalised, exact otherwise);
- satz: the quote lies within the sentence(s) named by `satz`
  (heuristic sentence split, rules_text.sentences);
- words: every edge's trigger words are a substring of the text at the
  rule's source path.

Kernel checks (Lean, Rules/<Law>.lean, `decide +kernel`): unique ids,
every source unit and path exists in the structural facts (generated
here from the model), every internal edge resolves, every out-of-slice
provision edge names an existing unit and path and is not in fact an
encoded rule, kinds agree with edges, plus the combination theorems
written in each data module (COMBOS).

Output: Rules/GG.lean, Rules/BGB.lean, Rules/StGB.lean;
results/rules-quotes.csv, results/rules-encoding.json,
results/rules-check.json (counts and kernel timings).
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import generate_lean  # noqa: E402  (unit_paths, lstr: how layer 1 names paths)
import rules_text  # noqa: E402
import rules_data_bgb  # noqa: E402
import rules_data_gg  # noqa: E402
import rules_data_stgb  # noqa: E402

LAWS = [("gg", "GG", rules_data_gg), ("bgb", "BGB", rules_data_bgb),
        ("stgb", "StGB", rules_data_stgb)]

lstr = generate_lean.lstr


def load_model(slug):
    with open(os.path.join(rules_text.data_dir(), "model", slug + ".json"), encoding="utf-8") as f:
        return json.load(f)


def body_unit(model, kind, label):
    for u in model["units"]:
        if u["type"] == kind and not u.get("anlageCtx") and label in (u.get("labels") or [u["label"]]):
            return u
    return None


# ---------------------------------------------------------------- verification

def verify(slug, rules):
    rows = []
    for r in rules:
        s = r["src"]
        assert s["slug"] == slug, r["id"]
        text = rules_text.path_text(slug, s["kind"], s["label"], s["path"])
        q = rules_text.norm_ws(r["quote"])
        quote_ok = text is not None and q in text
        st = rules_text.satz_text(text, s["satz"]) if text is not None else None
        satz_ok = st is not None and q in st
        rows.append({"id": r["id"], "kind": "quote", "slug": slug,
                     "unit": rules_text.enbez_of(s["kind"], s["label"]),
                     "path": s["path"], "satz": s["satz"], "text": r["quote"],
                     "verified": quote_ok, "satz_verified": satz_ok})
        for i, e in enumerate(r["edges"]):
            w = rules_text.norm_ws(e["words"])
            ok = text is not None and w in text
            rows.append({"id": r["id"], "kind": f"edge{i + 1}:{e['rel']}", "slug": slug,
                         "unit": rules_text.enbez_of(s["kind"], s["label"]),
                         "path": s["path"], "satz": s["satz"], "text": e["words"],
                         "verified": ok, "satz_verified": st is not None and w in st})
    return rows


# ---------------------------------------------------------------- facts

def needed_units(slug, rules, extra):
    keys = []

    def add(k):
        if k not in keys:
            keys.append(k)
    for r in rules:
        add((r["src"]["kind"], r["src"]["label"]))
        for e in r["edges"]:
            t = e["target"]
            if t[0] == "prov" and t[1] == slug:
                add((t[2], t[3]))
    for k in extra:
        add(k)
    return keys


def facts_for(slug, keys):
    model = load_model(slug)
    out = []
    for kind, label in keys:
        u = body_unit(model, kind, label)
        if u is None:
            continue    # the kernel check will then fail, as it should
        out.append({"slug": slug, "kind": kind, "label": label,
                    "heading": (u.get("ctx") or [""])[-1],
                    "repealed": bool(u.get("repealed")),
                    "paths": generate_lean.unit_paths(u)})
    return out, model


# ---------------------------------------------------------------- Lean text

def lst(items):
    return "[" + ", ".join(items) + "]"


def ltarget(t):
    if t[0] == "rule":
        return f".rule {lstr(t[1])}"
    if t[0] == "prov":
        return f".prov {lstr(t[1])} .{t[2]} {lstr(t[3])} {lstr(t[4])}"
    return f".other {lstr(t[1])}"


def ledge(e):
    return (f"⟨.{e['rel']}, {ltarget(e['target'])}, {'true' if e['explicit'] else 'false'}, "
            f"{lstr(e['words'])}, {lstr(e['note'])}⟩")


def ident(rid):
    return "r_" + rid.replace("-", "_")


def lrule(r):
    s = r["src"]
    edges = ("[\n      " + ",\n      ".join(ledge(e) for e in r["edges"]) + "]") if r["edges"] else "[]"
    return "\n".join([
        f"def {ident(r['id'])} : Rule :=",
        f"  {{ id := {lstr(r['id'])},",
        f"    src := ⟨{lstr(s['slug'])}, .{s['kind']}, {lstr(s['label'])}, {lstr(s['path'])}, {lstr(s['satz'])}⟩,",
        f"    kind := .{r['kind']},",
        f"    addressee := {lstr(r['addressee'])},",
        f"    statement := {lstr(r['statement'])},",
        f"    conditions := {lst([lstr(c) for c in r['conditions']])},",
        f"    consequence := {lstr(r['consequence'])},",
        f"    edges := {edges},",
        f"    goods := {lst(['.' + g for g in r['goods']])},",
        f"    culpa := .{r['culpa']},",
        f"    quote := {lstr(r['quote'])} }}",
    ])


def lfact(f):
    return (f"  ⟨{lstr(f['slug'])}, .{f['kind']}, {lstr(f['label'])}, {lstr(f['heading'])}, "
            f"{'true' if f['repealed'] else 'false'}, {lst([lstr(p) for p in f['paths']])}⟩")


def render(slug, name, mod, facts, model):
    L = [
        "-- Generated by tools/rules_pilot.py from tools/rules_data_%s.py and" % slug,
        "-- $DELAW_DATA/model/%s.json. Do not edit by hand." % slug,
        f"-- {model.get('jurabk')}: {model.get('title')}",
        f"-- Stand: {'; '.join(s.get('text', '') for s in model.get('stand') or [])}",
        "import DeLaw.Rules",
        "",
        "set_option maxRecDepth 100000",
        "set_option maxHeartbeats 0",
        "",
        f"namespace DeLaw.Rules.{name}",
        "open DeLaw DeLaw.Rules",
        "",
        "/-- Layer-1 facts for the units the rules come from or point at,",
        "    generated from the structural model. -/",
        "def facts : List UnitFact := [",
        ",\n".join(lfact(f) for f in facts),
        "]",
        "",
    ]
    for r in mod.RULES:
        L.append(lrule(r))
        L.append("")
    L.append("def rules : List Rule := " + lst([ident(r["id"]) for r in mod.RULES]))
    L += [
        "",
        "/-! ## Mechanical checks -/",
        "",
        "theorem ids_unique : idsUnique rules = true := by decide +kernel",
        "theorem sources_exist : sourcesExist facts rules = true := by decide +kernel",
        "theorem text_present : textPresent rules = true := by decide +kernel",
        "theorem internal_edges_resolve : internalEdgesResolve rules = true := by decide +kernel",
        "theorem prov_edges_exist : provEdgesExist facts rules = true := by decide +kernel",
        "theorem prov_edges_outside : provEdgesOutside rules = true := by decide +kernel",
        "theorem kinds_consistent : kindsConsistent rules = true := by decide +kernel",
        f"theorem rule_count : rules.length = {len(mod.RULES)} := by decide +kernel",
        mod.COMBOS,
        f"end DeLaw.Rules.{name}",
        "",
    ]
    return "\n".join(L)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="kernel-check Rules/*.lean")
    args = ap.parse_args()

    os.makedirs(os.path.join(ROOT, "Rules"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    all_rows, encoding, problems = [], [], []
    stats = {}
    for slug, name, mod in LAWS:
        ids = [r["id"] for r in mod.RULES]
        if len(ids) != len(set(ids)):
            problems.append(f"{slug}: duplicate ids")
        rows = verify(slug, mod.RULES)
        all_rows += rows
        for row in rows:
            if not row["verified"]:
                problems.append(f"{row['id']} {row['kind']}: not found in XML text: {row['text'][:70]}")
        keys = needed_units(slug, mod.RULES, getattr(mod, "EXTRA_UNITS", []))
        facts, model = facts_for(slug, keys)
        with open(os.path.join(ROOT, "Rules", name + ".lean"), "w", encoding="utf-8") as f:
            f.write(render(slug, name, mod, facts, model))
        encoding += mod.RULES
        edges = [e for r in mod.RULES for e in r["edges"]]
        stats[slug] = {
            "rules": len(mod.RULES),
            "units_covered": len({(r["src"]["kind"], r["src"]["label"]) for r in mod.RULES}),
            "units_in_law": sum(1 for u in model["units"] if u["type"] in ("para", "art")
                                and not u.get("anlageCtx")),
            "by_kind": dict(sorted(_count(r["kind"] for r in mod.RULES).items())),
            "edges": len(edges),
            "edges_internal": sum(1 for e in edges if e["target"][0] == "rule"),
            "edges_out_of_slice_provision": sum(1 for e in edges if e["target"][0] == "prov"),
            "edges_other_target": sum(1 for e in edges if e["target"][0] == "other"),
            "edges_explicit": sum(1 for e in edges if e["explicit"]),
            "edges_by_rel": dict(sorted(_count(e["rel"] for e in edges).items())),
            "quotes_verified": sum(1 for x in rows if x["kind"] == "quote" and x["verified"]),
            "edge_words_verified": sum(1 for x in rows if x["kind"] != "quote" and x["verified"]),
            "satz_verified": sum(1 for x in rows if x["kind"] == "quote" and x["satz_verified"]),
            "fact_units": len(facts),
        }

    with open(os.path.join(ROOT, "results", "rules-quotes.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "kind", "slug", "unit", "path", "satz", "text",
                                          "verified", "satz_verified"])
        w.writeheader()
        for row in all_rows:
            w.writerow(row)
    with open(os.path.join(ROOT, "results", "rules-encoding.json"), "w", encoding="utf-8") as f:
        json.dump(encoding, f, ensure_ascii=False, indent=1)

    check = {"per_law": stats, "problems": problems}
    if args.check:
        timings = {}
        for slug, name, _ in LAWS:
            t0 = time.time()
            p = subprocess.run(["lake", "env", "lean", f"Rules/{name}.lean"], cwd=ROOT,
                               capture_output=True, text=True)
            timings[name] = {"seconds": round(time.time() - t0, 1), "ok": p.returncode == 0}
            if p.returncode != 0:
                problems.append(f"Rules/{name}.lean: " + (p.stdout + p.stderr)[-3000:])
        check["kernel"] = timings
    with open(os.path.join(ROOT, "results", "rules-check.json"), "w", encoding="utf-8") as f:
        json.dump(check, f, ensure_ascii=False, indent=1)
    for p in problems:
        print("PROBLEM:", p)
    print(json.dumps({k: {"rules": v["rules"], "quotes_verified": v["quotes_verified"],
                          "edge_words_verified": v["edge_words_verified"], "edges": v["edges"],
                          "satz_verified": v["satz_verified"]} for k, v in stats.items()}))
    if args.check:
        print(json.dumps(check["kernel"]))
    return 1 if problems else 0


def _count(it):
    d = {}
    for x in it:
        d[x] = d.get(x, 0) + 1
    return d


if __name__ == "__main__":
    sys.exit(main())
