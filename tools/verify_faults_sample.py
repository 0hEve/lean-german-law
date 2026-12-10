#!/usr/bin/env python3
"""Independent verification of the kernel-proved fault lists.

Input:  results/faults-{unit-missing,path-missing,repealed-target,
        duplicate-designation}.csv   (tools/generate_lean.py)
        $DELAW_DATA/refs/<slug>.jsonl  (to recover the citation context)
        $DELAW_DATA/raw/gii/<slug>.xml (the official text, for reading)
        results/verify-faults-verdicts.json (hand-read verdicts)
Output: results/verify-faults-sample.csv
        results/verify-faults-summary.json

Subcommands:
  sample          draw the seeded stratified sample, write the sample CSV
  show ID [ID..]  print the evidence for sample rows (citing text from the
                  raw XML, the target provision from the target law's XML)
  summary         combine sample + verdicts into the summary JSON

Sample: seed 20261212. 40 rows each from unit-missing, path-missing,
repealed-target, stratified by form (internal/external/relative):
proportional allocation, at least 8 per form (all rows if a form has
fewer than 8), the rest by largest remainder. Every duplicate-designation
row is taken.

Usage: python3 -I tools/verify_faults_sample.py sample|show|summary
"""
import csv
import json
import math
import os
import random
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RES = os.path.join(ROOT, "results")
SEED = 20261212
PER_FILE = 40
MIN_FORM = 8
FILES = ["unit-missing", "path-missing", "repealed-target"]
FORMS = ["internal", "external", "relative"]
SAMPLE_CSV = os.path.join(RES, "verify-faults-sample.csv")
VERDICTS = os.path.join(RES, "verify-faults-verdicts.json")
SUMMARY = os.path.join(RES, "verify-faults-summary.json")


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def read_csv(name):
    with open(os.path.join(RES, f"faults-{name}.csv"), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def allocate(sizes, n):
    """Proportional allocation with a floor of MIN_FORM (or the whole
    stratum if smaller), remainder by largest fraction."""
    alloc = {k: min(v, MIN_FORM) for k, v in sizes.items() if v}
    total = sum(sizes.values())
    # proportional share of each stratum, at least its floor
    share = {k: n * v / total for k, v in sizes.items() if v}
    for k in alloc:
        alloc[k] = max(alloc[k], min(sizes[k], int(share[k])))
    while sum(alloc.values()) > n:
        k = max((k for k in alloc if alloc[k] > min(sizes[k], MIN_FORM)),
                key=lambda k: alloc[k] - share[k])
        alloc[k] -= 1
    while sum(alloc.values()) < n:
        k = max((k for k in alloc if alloc[k] < sizes[k]),
                key=lambda k: share[k] - alloc[k])
        alloc[k] += 1
    return alloc


def row_key(r):
    return (r["law"], r["class"], r["site"], r["src_unit"], r["text"], r["target_slug"],
            r["target_ctx"], r["target_kind"], r["target_label"], r["target_path"])


_refs_cache = {}


def load_refs(slug):
    if slug not in _refs_cache:
        rows = []
        p = os.path.join(data_dir(), "refs", slug + ".jsonl")
        with open(p, encoding="utf-8") as fh:
            for i, line in enumerate(fh):
                line = line.strip()
                if line and not line.startswith("//"):
                    r = json.loads(line)
                    r["_line"] = i + 1
                    rows.append(r)
        _refs_cache[slug] = rows
    return _refs_cache[slug]


def match_ref(r, occurrence):
    """The occurrence-th refs row that this CSV row was made from."""
    cands = []
    for x in load_refs(r["law"]):
        if x.get("form") != r["class"] or str(x["src"].get("unit")) != r["src_unit"]:
            continue
        if x.get("text") != r["text"] or x.get("rangeInner"):
            continue
        t = x.get("target") or {}
        if (t.get("path") or "") != r["target_path"]:
            continue
        if r["class"] != "relative":
            if re.sub(r"\s+", "", t.get("label") or "") != r["target_label"]:
                continue
            if t.get("unitType") != r["target_kind"]:
                continue
        if (x["src"].get("path") or "") and not r["site"].endswith(x["src"]["path"]):
            continue
        cands.append(x)
    if not cands:
        return None
    return cands[min(occurrence, len(cands) - 1)]


FLAG_FIELDS = ["attrBy", "inherited", "pathNote", "pathUnchecked", "repealedLevel",
               "targetVia", "targetUnits", "lawAmbiguous", "attrNotShared",
               "pinnedVersion", "citedDate", "subdiv", "ff", "range"]


def cmd_sample():
    rng = random.Random(SEED)
    out = []
    for name in FILES:
        rows = read_csv(name)
        occ = Counter()
        for r in rows:
            r["_occ"] = occ[row_key(r)]
            occ[row_key(r)] += 1
        by_form = defaultdict(list)
        for i, r in enumerate(rows):
            by_form[r["class"]].append(i)
        alloc = allocate({f: len(by_form[f]) for f in FORMS}, PER_FILE)
        for f in FORMS:
            if f not in alloc:
                continue
            picks = sorted(rng.sample(by_form[f], alloc[f]))
            for i in picks:
                out.append((name, i, rows[i]))
    dup = read_csv("duplicate-designation")
    for i, r in enumerate(dup):
        out.append(("duplicate-designation", i, r))

    cols = ["sample_id", "file", "file_row", "form", "law", "site", "src_unit", "src_label",
            "target_slug", "target_ctx", "target_kind", "target_label", "target_path",
            "text", "status_executable", "refs_line", "lawText", "flags", "ctx"]
    with open(SAMPLE_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        n = Counter()
        for name, i, r in out:
            prefix = {"unit-missing": "U", "path-missing": "P", "repealed-target": "R",
                      "duplicate-designation": "D"}[name]
            n[prefix] += 1
            sid = f"{prefix}{n[prefix]:02d}"
            ref = match_ref(r, r.get("_occ", 0)) if name != "duplicate-designation" else None
            flags = {}
            if ref:
                for k in FLAG_FIELDS:
                    if ref.get(k):
                        flags[k] = ref[k]
            w.writerow([sid, name, i + 2, r["class"], r["law"], r["site"], r["src_unit"],
                        r["src_label"], r["target_slug"], r["target_ctx"], r["target_kind"],
                        r["target_label"], r["target_path"], r["text"], r["status_executable"],
                        ref["_line"] if ref else "",
                        ((ref.get("target") or {}).get("lawText") or "") if ref else "",
                        json.dumps(flags, ensure_ascii=False) if flags else "",
                        (ref.get("ctx") or "") if ref else ""])
    print(f"wrote {SAMPLE_CSV}: {dict(n)}")


# ------------------------------------------------------------ evidence

def render(el):
    """Readable text of an XML element: paragraphs on new lines, list
    labels marked, table rows as ' | '."""
    parts = []

    def walk(e, depth):
        tag = e.tag
        if tag == "SUP" and e.get("class") == "Rec":
            parts.append(f"[S{(e.text or '').strip()}]")
            if e.tail:
                parts.append(e.tail)
            return
        if tag == "P":
            parts.append("\n")
        elif tag == "DT":
            parts.append("\n" + "  " * depth + "• ")
        elif tag == "row":
            parts.append("\n | ")
        elif tag == "entry":
            parts.append(" | ")
        elif tag in ("BR",):
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c, depth + (1 if tag == "DL" else 0))
        if tag in ("DT",):
            parts.append(" ")
        if e.tail:
            parts.append(e.tail)

    walk(el, 0)
    s = "".join(parts)
    s = re.sub(r"[ \t\r]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


_xml_cache = {}


def law_norms(slug):
    """[(enbez, gliederungsbez, title, norm element)] of a raw GII file."""
    if slug not in _xml_cache:
        p = os.path.join(data_dir(), "raw", "gii", slug + ".xml")
        root = ET.parse(p).getroot()
        out = []
        for n in root.findall("norm"):
            md = n.find("metadaten")
            enb = " ".join("".join(md.find("enbez").itertext()).split()) if md.find("enbez") is not None else ""
            g = md.find("gliederungseinheit")
            gb = ""
            if g is not None:
                gb = " ".join(" ".join(g.itertext()).split())
            tit = " ".join("".join(md.find("titel").itertext()).split()) if md.find("titel") is not None else ""
            out.append((enb, gb, tit, n))
        _xml_cache[slug] = out
    return _xml_cache[slug]


def head_info(slug):
    n = law_norms(slug)[0][3]
    md = n.find("metadaten")
    jur = md.findtext("jurabk") or ""
    lang = " ".join("".join(md.find("langue").itertext()).split()) if md.find("langue") is not None else ""
    stand = "; ".join(" ".join("".join(s.find("standkommentar").itertext()).split())
                      for s in md.findall("standangabe") if s.find("standkommentar") is not None)
    date = md.findtext("ausfertigung-datum") or ""
    return f"{jur} | {lang} | ausgef. {date} | {stand[:300]}"


def norm_text(n, limit):
    t = n.find("textdaten/text")
    s = render(t) if t is not None else ""
    fn = n.find("textdaten/fussnoten")
    f = render(fn) if fn is not None else ""
    if len(s) > limit:
        s = s[:limit] + f" …[+{len(s) - limit}]"
    return s, f[:600]


def find_norm(slug, kind, label):
    """Norms whose enbez or gliederungsbez names this designation."""
    pre = {"para": r"§§?", "art": r"(Art\.?|Artikel)", "anlage": r"(Anlagen?|Anl\.?)",
           "anhang": r"(Anhang|Anhänge)"}.get(kind, "")
    pat = re.compile(r"(^|\s|\()" + pre + r"\s*" + re.escape(label) + r"(?![0-9a-z])", re.I)
    hits = []
    for i, (enb, gb, tit, n) in enumerate(law_norms(slug)):
        if pat.search(enb) or (not enb and pat.search(gb)):
            hits.append(i)
    return hits


def neighbours(slug, kind, label, k=4):
    """Designations of the target law around where label would sort."""
    pre = {"para": "§", "art": "Art", "anlage": "Anl", "anhang": "Anh"}.get(kind, "")
    enbs = [(i, e) for i, (e, gb, t, n) in enumerate(law_norms(slug)) if e and e.lstrip("(X) ").startswith(pre)]
    if not enbs:
        return "(no such designations)"

    def num(s):
        m = re.search(r"(\d+)", s)
        return int(m.group(1)) if m else -1
    want = num(label)
    idx = min(range(len(enbs)), key=lambda j: abs(num(enbs[j][1]) - want) if num(enbs[j][1]) >= 0 else 10 ** 9)
    lo, hi = max(0, idx - k), min(len(enbs), idx + k + 1)
    return " ; ".join(f"{e}{' (wegg.)' if re.search('weggefallen|aufgehoben', law_norms(slug)[i][2] + norm_text(law_norms(slug)[i][3], 200)[0]) else ''}"
                      for i, e in enbs[lo:hi]) + f"   [{len(enbs)} {pre}-norms]"


def citing_norm(slug, src_unit, text):
    """The raw norm of the citing unit (model unit id -> enbez)."""
    mp = os.path.join(data_dir(), "model", slug + ".json")
    with open(mp, encoding="utf-8") as fh:
        m = json.load(fh)
    u = m["units"][int(src_unit)]
    cands = [i for i, (e, gb, t, n) in enumerate(law_norms(slug))
             if e == " ".join((u.get("enbez") or "").split()) and e]
    if not cands:
        cands = [i for i, (e, gb, t, n) in enumerate(law_norms(slug))
                 if (u.get("title") or "#") in (t, gb)]
    for i in cands:
        if text in "".join(law_norms(slug)[i][3].itertext()).replace("\xa0", " "):
            return i, u
    return (cands[0] if cands else None), u


def cmd_show(ids, limit=1800):
    with open(SAMPLE_CSV, encoding="utf-8") as fh:
        rows = {r["sample_id"]: r for r in csv.DictReader(fh)}
    for sid in ids:
        r = rows[sid]
        print("=" * 100)
        print(f"{sid} [{r['file']} / {r['form']}] law={r['law']} site={r['site']} src={r['src_label']}"
              f" -> {r['target_slug']} ctx={r['target_ctx']!r} {r['target_kind']} {r['target_label']}"
              f" path={r['target_path']!r} exec={r['status_executable']}")
        print(f"  text: {r['text']!r}   lawText={r['lawText']!r} flags={r['flags']}")
        if r["file"] == "duplicate-designation":
            print("  LAW:", head_info(r["law"]))
            for i in find_norm(r["law"], r["target_kind"], r["target_label"]):
                enb, gb, tit, n = law_norms(r["law"])[i]
                s, f = norm_text(n, 400)
                print(f"  -- norm#{i} enbez={enb!r} glied={gb!r} title={tit!r}\n     {s}")
            continue
        print("  CITING LAW:", head_info(r["law"]))
        ctx = r["ctx"]
        pos = ctx.find(r["text"])
        if pos > 450:
            ctx = "…" + ctx[pos - 400:]
        print(f"  ctx: {ctx[:900]}")
        ci, u = citing_norm(r["law"], r["src_unit"], r["text"])
        if ci is not None:
            enb, gb, tit, n = law_norms(r["law"])[ci]
            s, f = norm_text(n, 100000)
            p = s.find(r["text"])
            lo = max(0, p - 500) if p >= 0 else 0
            print(f"  CITING NORM #{ci} {enb!r} {tit!r}:\n    {s[lo:lo + 1100]}")
            if f:
                print(f"    [fussnote] {f[:300]}")
        ts = r["target_slug"]
        if r["form"] != "internal" and ts != r["law"]:
            print("  TARGET LAW:", head_info(ts))
        hits = find_norm(ts, r["target_kind"], r["target_label"])
        print(f"  neighbours: {neighbours(ts, r['target_kind'], r['target_label'])}")
        if not hits:
            print("  TARGET: no norm with this designation in raw XML")
        allnorms = law_norms(ts)
        if len(allnorms) <= 25:
            print("  all norms:", " ; ".join(e or gb[:30] for e, gb, t, n in allnorms[1:]))
        for i in hits[:3]:
            enb, gb, tit, n = law_norms(ts)[i]
            s, f = norm_text(n, limit if r["file"] == "path-missing" else 400)
            if r["file"] != "path-missing":
                s = " ".join(s.split())
            print(f"  TARGET norm#{i} enbez={enb!r} glied={gb[:80]!r} title={tit!r}:\n    {s}")
            if f:
                print(f"    [fussnote] {f[:400]}")


# ------------------------------------------------------------ summary

def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def ids_of(rows, name):
    return [i for i, r in rows.items() if r["file"] == name]


def cmd_summary():
    with open(SAMPLE_CSV, encoding="utf-8") as fh:
        rows = {r["sample_id"]: r for r in csv.DictReader(fh)}
    with open(VERDICTS, encoding="utf-8") as fh:
        V = json.load(fh)["verdicts"]
    missing = sorted(set(rows) - set(V))
    if missing:
        sys.exit(f"no verdict for {missing}")
    pop = {name: Counter(r["class"] for r in read_csv(name)) for name in FILES}
    pop["duplicate-designation"] = Counter({"": len(read_csv("duplicate-designation"))})

    def block(ids):
        c = Counter(V[i]["verdict"] for i in ids)
        n = len(ids)
        decided = c["real"] + c["artefact"]
        return {"n": n, "real": c["real"], "artefact": c["artefact"], "unclear": c["unclear"],
                "shareReal": round(c["real"] / n, 3) if n else None,
                "wilson95": wilson(c["real"], n),
                "shareRealOfDecided": round(c["real"] / decided, 3) if decided else None,
                "wilson95OfDecided": wilson(c["real"], decided)}

    out = {"seed": SEED, "perFile": PER_FILE, "minPerForm": MIN_FORM,
           "note": ("shareReal counts unclear rows as not real; wilson95 is the 95 % Wilson "
                    "score interval of the sample share. Per-file shares are unweighted "
                    "sample shares; 'weightedShareReal' reweights the form strata to the "
                    "population sizes."),
           "files": {}}
    for name in FILES + ["duplicate-designation"]:
        ids = [i for i, r in rows.items() if r["file"] == name]
        f = {"population": dict(pop[name]), "all": block(ids), "byForm": {}}
        wsum = 0.0
        for form in FORMS + [""]:
            fi = [i for i in ids if rows[i]["form"] == form]
            if fi:
                f["byForm"][form or "-"] = block(fi)
                b = f["byForm"][form or "-"]
                wsum += pop[name][form] * b["real"] / b["n"]
        f["weightedShareReal"] = round(wsum / sum(pop[name].values()), 3)
        rc = Counter(V[i].get("class") for i in ids if V[i]["verdict"] == "real")
        f["realClasses"] = dict(rc.most_common())
        out["files"][name] = f
    # duplicate-designation rows repeat a key once per extra unit; judge
    # them also per distinct (law, key)
    keys = defaultdict(list)
    for i in ids_of(rows, "duplicate-designation"):
        r = rows[i]
        keys[(r["law"], r["target_ctx"], r["target_kind"], r["target_label"])].append(i)
    kv = [V[ids[0]]["verdict"] for ids in keys.values()]
    out["files"]["duplicate-designation"]["byDistinctKey"] = {
        "n": len(kv), "real": kv.count("real"), "artefact": kv.count("artefact"),
        "shareReal": round(kv.count("real") / len(kv), 3), "wilson95": wilson(kv.count("real"), len(kv))}
    # mechanical counts over the whole fault lists for the two largest
    # artefact causes (not verdicts: they size the causes for the builders)
    ind = {}
    for name in FILES:
        rs = read_csv(name)
        ind[name] = {
            "rows": len(rs),
            "targetEinigVtrAnlage": sum(r["target_slug"] == "einigvtr" and r["target_kind"] == "anlage"
                                        for r in rs),
            "citingEingangsformel": sum(r["site"].startswith("eingangsformel") for r in rs),
            "executableResolved": sum(r["status_executable"] == "resolved" for r in rs)}
    out["populationIndicators"] = ind
    out["faultKindWrong"] = [i for i in sorted(rows) if V[i].get("faultKindCorrect") is False]

    def ranking(idset, weight=None):
        causes = defaultdict(list)
        for i in sorted(idset):
            if V[i]["verdict"] == "artefact":
                causes[V[i]["cause"]].append(i)
        return [
            {"cause": c, "count": len(ids), "rows": ids,
             "byFile": dict(Counter(rows[i]["file"] for i in ids)),
             "example": {"id": ids[0], "law": rows[ids[0]]["law"], "site": rows[ids[0]]["site"],
                         "text": rows[ids[0]]["text"], "note": V[ids[0]]["note"]}}
            for c, ids in sorted(causes.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    cit = [i for i in rows if rows[i]["file"] in FILES]
    out["artefactCausesCitations"] = ranking(cit)
    out["artefactCausesDuplicates"] = ranking(ids_of(rows, "duplicate-designation"))
    out["unclear"] = [{"id": i, "note": V[i]["note"]} for i in sorted(rows)
                      if V[i]["verdict"] == "unclear"]
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps({k: {"all": v["all"], "byForm": v["byForm"]} for k, v in out["files"].items()},
                     ensure_ascii=False, indent=1))
    for k in ("artefactCausesCitations", "artefactCausesDuplicates"):
        print(k)
        for c in out[k]:
            print(" ", c["count"], c["cause"], c["rows"])
    print("weighted:", {k: v["weightedShareReal"] for k, v in out["files"].items()})
    print("dup keys:", out["files"]["duplicate-designation"]["byDistinctKey"])


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "sample":
        cmd_sample()
    elif cmd == "show":
        cmd_show(sys.argv[2:])
    elif cmd == "summary":
        cmd_summary()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
