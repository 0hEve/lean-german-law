#!/usr/bin/env python3
"""Draw the second independent verification sample of the kernel-proved
fault lists, and summarise hand-read verdicts.

  python3 -I tools/verify2_faults_sample.py sample [seed]   (default 20261214)
  python3 -I tools/verify2_faults_sample.py summary

sample: writes results/verify2-faults-sample.csv
  * unit-missing 50, path-missing 50, repealed-target 40 rows, drawn
    without replacement; within a list the rows are stratified by form
    (the `class` column: relative / internal / external), allocated in
    proportion to the population (largest remainder) with at least 8
    rows per form that occurs;
  * every duplicate-designation row.
  Each row carries its source row number in the fault list, the citing
  unit (enbez, GII doknr) and the citation context from refs/ so the
  reader can find the provision in the raw XML.

summary: reads results/verify2-faults-verdicts.json (hand-read) and
  writes results/verify2-faults-summary.json: per list and form the
  share of rows that are real loose ends in the law, with a 95 % Wilson
  interval; per list the share weighted to the population by form
  (stratified estimate; interval: Wilson at the effective sample size,
  see `weighted()`); artefact causes ranked with an example each.

Python 3 standard library only.
"""
import csv
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("DELAW_DATA",
                      os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
RES = os.path.join(ROOT, "results")
LISTS = [("unit-missing", 50), ("path-missing", 50), ("repealed-target", 40)]
MIN_PER_FORM = 8
OUT = os.path.join(RES, "verify2-faults-sample.csv")
VERDICTS = os.path.join(RES, "verify2-faults-verdicts.json")
SUMMARY = os.path.join(RES, "verify2-faults-summary.json")


def read_list(name):
    with open(os.path.join(RES, f"faults-{name}.csv"), encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def allocate(counts, n):
    """Proportional allocation (largest remainder) with a floor of
    MIN_PER_FORM rows per stratum, never more than the stratum holds.
    Strata whose proportional share is under the floor are pinned to it
    and the rest is shared again among the others."""
    pinned = {}
    while True:
        free = {f: c for f, c in counts.items() if f not in pinned}
        pool = n - sum(pinned.values())
        tot = sum(free.values())
        share = {f: pool * c / tot for f, c in free.items()}
        low = [f for f in free if share[f] < MIN_PER_FORM]
        if not low:
            break
        for f in low:
            pinned[f] = min(MIN_PER_FORM, counts[f])
    base = {f: int(math.floor(v)) for f, v in share.items()}
    left = pool - sum(base.values())
    for f in sorted(share, key=lambda f: (-(share[f] - base[f]), f))[:left]:
        base[f] += 1
    base.update(pinned)
    return base


_models = {}


def model(slug):
    if slug not in _models:
        p = os.path.join(DATA, "model", slug + ".json")
        _models[slug] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
    return _models[slug]


_refs = {}


def refs_index(slug):
    """(src unit, text, target label) -> list of refs rows in file order."""
    if slug not in _refs:
        idx = defaultdict(list)
        p = os.path.join(DATA, "refs", slug + ".jsonl")
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                line = line.strip()
                if not line or line.startswith("//"):
                    continue
                r = json.loads(line)
                t = r.get("target") or {}
                key = (str((r.get("src") or {}).get("unit")), r.get("text"),
                       "".join((t.get("label") or "").split()))
                idx[key].append(r)
        _refs[slug] = idx
    return _refs[slug]


def context_for(row):
    """The refs rows behind a fault row (same source unit, text, label,
    and path), joined."""
    idx = refs_index(row["law"])
    cands = idx.get((row["src_unit"], row["text"], row["target_label"]), [])
    cands = [r for r in cands if (r.get("target") or {}).get("path", "") == row["target_path"]
             or row["class"] == "relative"] or cands
    if not cands:
        return "", "", ""
    r = cands[0]
    return (r.get("ctx", ""), (r.get("src") or {}).get("path", ""),
            ";".join(sorted({k for c in cands for k in c if k not in (
                "src", "text", "ctx", "offset", "form", "target", "range", "rangeInner",
                "ff", "status", "outOfScopeClass")})))


def cmd_sample(seed):
    rng = random.Random(seed)
    out = []
    for name, n in LISTS:
        rows = read_list(name)
        for i, r in enumerate(rows):
            r["_row"] = i + 2          # line number in the CSV (header = 1)
        by_form = defaultdict(list)
        for r in rows:
            by_form[r["class"]].append(r)
        alloc = allocate({f: len(v) for f, v in sorted(by_form.items())}, n)
        for form in sorted(by_form):
            pick = rng.sample(by_form[form], alloc[form])
            pick.sort(key=lambda r: r["_row"])
            for r in pick:
                out.append((name, form, len(by_form[form]), r))
    for r in read_list("duplicate-designation"):
        r["_row"] = 0
        out.append(("duplicate-designation", "", 0, r))
    rows_dd = read_list("duplicate-designation")
    for i, (name, form, pop, r) in enumerate(out):
        if name == "duplicate-designation":
            r["_row"] = rows_dd.index(r) + 2 if r in rows_dd else 0
    cols = ["sample_id", "list", "form", "form_population", "source_row", "law", "site",
            "src_unit", "src_enbez", "src_doknr", "src_path", "text", "target_slug",
            "target_ctx", "target_kind", "target_label", "target_path", "status_executable",
            "context", "refs_flags", "theorem"]
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for i, (name, form, pop, r) in enumerate(out):
            m = model(r["law"])
            enbez, doknr = [], []
            for u in (r["src_unit"] or "").split(";"):
                if m and u.isdigit() and int(u) < len(m["units"]):
                    enbez.append(m["units"][int(u)].get("enbez") or m["units"][int(u)]["type"])
                    doknr.append(m["units"][int(u)].get("doknr") or "")
            ctx, spath, flags = context_for(r) if name != "duplicate-designation" else ("", "", "")
            w.writerow([f"S{i + 1:03d}", name, form, pop, r["_row"], r["law"], r["site"],
                        r["src_unit"], " | ".join(enbez), " | ".join(doknr), spath, r["text"],
                        r["target_slug"], r["target_ctx"], r["target_kind"], r["target_label"],
                        r["target_path"], r["status_executable"], " ".join(ctx.split()), flags,
                        r["theorem"]])
    print(f"{len(out)} rows -> {OUT}")


# ---------------------------------------------------------------- summary

Z = 1.959963984540054


def wilson(k, n):
    if n == 0:
        return None
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return [round(k / n, 4), round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def weighted(strata):
    """strata: [(population N_h, k_h, n_h)] -> stratified estimate with a
    95 % interval. Point: sum W_h p_h. Interval: Wilson interval at the
    effective sample size n_eff = p(1-p)/Var, Var = sum W_h^2 p_h(1-p_h)/n_h
    (with the finite population correction); when every stratum is 0 or 1
    the variance is 0 and the plain Wilson interval of the pooled counts
    is used, which is conservative."""
    N = sum(s[0] for s in strata)
    p = sum(s[0] / N * s[1] / s[2] for s in strata if s[2])
    var = 0.0
    for Nh, k, n in strata:
        if not n:
            continue
        ph = k / n
        fpc = (Nh - n) / (Nh - 1) if Nh > 1 else 0.0
        var += (Nh / N) ** 2 * ph * (1 - ph) / n * fpc
    if var <= 0 or p in (0.0, 1.0):
        k = sum(s[1] for s in strata)
        n = sum(s[2] for s in strata)
        w = wilson(k, n)
        return [round(p, 4), w[1], w[2]]
    n_eff = p * (1 - p) / var
    d = 1 + Z * Z / n_eff
    c = (p + Z * Z / (2 * n_eff)) / d
    h = Z * math.sqrt(p * (1 - p) / n_eff + Z * Z / (4 * n_eff ** 2)) / d
    return [round(p, 4), round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def cmd_summary():
    with open(OUT, encoding="utf-8", newline="") as fh:
        sample = {r["sample_id"]: r for r in csv.DictReader(fh)}
    verdicts = json.load(open(VERDICTS, encoding="utf-8"))["verdicts"]
    missing = [s for s in sample if s not in verdicts]
    if missing:
        sys.exit(f"no verdict for {missing}")
    pops = {name: Counter(r["class"] for r in read_list(name)) for name, _ in LISTS}
    pops["duplicate-designation"] = Counter({"": len(read_list("duplicate-designation"))})
    summary = {"seed": 20261214, "verdictFile": os.path.relpath(VERDICTS, ROOT),
               "method": "share = rows judged real / rows read; 95 % Wilson interval; "
                         "weighted = stratified by form with population weights",
               "lists": {}}
    for name in [n for n, _ in LISTS] + ["duplicate-designation"]:
        rows = [r for r in sample.values() if r["list"] == name]
        forms = {}
        strata = []
        for form in sorted({r["form"] for r in rows}):
            fr = [r for r in rows if r["form"] == form]
            vs = Counter(verdicts[r["sample_id"]]["verdict"] for r in fr)
            k, n = vs["real"], len(fr)
            forms[form or "all"] = {"population": pops[name][form], "read": n,
                                    "real": k, "artefact": vs["artefact"],
                                    "unclear": vs["unclear"], "shareReal": wilson(k, n)}
            strata.append((pops[name][form], k, n))
        vs = Counter(verdicts[r["sample_id"]]["verdict"] for r in rows)
        classes = Counter(verdicts[r["sample_id"]].get("class") for r in rows
                          if verdicts[r["sample_id"]]["verdict"] == "real")
        causes = defaultdict(list)
        for r in rows:
            v = verdicts[r["sample_id"]]
            if v["verdict"] == "artefact":
                causes[v["cause"]].append(r["sample_id"])
        summary["lists"][name] = {
            "population": sum(pops[name].values()),
            "read": len(rows), "real": vs["real"], "artefact": vs["artefact"],
            "unclear": vs["unclear"],
            "shareRealRaw": wilson(vs["real"], len(rows)),
            "shareRealWeighted": weighted(strata),
            "census": len(rows) == sum(pops[name].values()),
            "byForm": forms,
            "realClasses": dict(classes.most_common()),
            "artefactCauses": [{"cause": c, "rows": len(ids), "example": ids[0],
                                "exampleText": f"{sample[ids[0]]['law']} {sample[ids[0]]['src_enbez']}: "
                                               f"{sample[ids[0]]['text']}",
                                "ids": ids}
                               for c, ids in sorted(causes.items(), key=lambda x: -len(x[1]))],
        }
    allc = defaultdict(list)
    for name, s in summary["lists"].items():
        for c in s["artefactCauses"]:
            allc[c["cause"]] += c["ids"]
    summary["artefactCausesAll"] = [
        {"cause": c, "rows": len(ids), "example": ids[0],
         "exampleText": f"{sample[ids[0]]['law']} {sample[ids[0]]['src_enbez']}: {sample[ids[0]]['text']}"}
        for c, ids in sorted(allc.items(), key=lambda x: -len(x[1]))]
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps({n: {k: s[k] for k in ("read", "real", "artefact", "unclear",
                                             "shareRealRaw", "shareRealWeighted")}
                      for n, s in summary["lists"].items()}, indent=1))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "summary":
        cmd_summary()
    else:
        cmd_sample(int(sys.argv[2]) if len(sys.argv) > 2 else 20261214)
