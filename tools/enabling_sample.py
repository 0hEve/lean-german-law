#!/usr/bin/env python3
"""Seeded precision samples for unit E.

Usage:  python3 -I tools/enabling_sample.py SEED [--show CLASS]

Writes results/enabling-sample-<class>.csv: for every class with more
than 10 rows a seeded random sample of 20 rows (all rows if 20 or
fewer), drawn from $DELAW_DATA/enabling/rows.jsonl (citation classes),
results/enabling-no-basis.csv (class 2) and
results/enabling-unused-powers.csv (class 3, kind noVisibleUser).
`--show CLASS` prints each sampled row with the Eingangsformel and the
cited provision of the current text, for reading.

The verdicts are hand-written into results/enabling-verdicts.json
(sample id -> verdict, note); `--score` prints precision per class from
that file.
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

N = 20
CITATION_CLASSES = {
    "law-gone-listed": lambda r: r["cls"] == "a" and r["sub"] == "repealedListed",
    "law-gone-earlier": lambda r: r["cls"] == "a" and r["sub"] == "earlierLaw",
    "law-gone-notfound": lambda r: r["cls"] == "a" and r["sub"] == "notFound",
    "unit-gone": lambda r: r["cls"] == "b",
    "path-gone": lambda r: r["cls"] == "c",
    "renumbered": lambda r: r["cls"] == "d",
    "former-version": lambda r: r["cls"] == "e",
}
COLS = ["id", "reg", "role", "how", "chain", "lawText", "tslug", "type", "label", "path",
        "ausf", "bek", "lawDate", "neuf", "version", "cls", "sub", "renumber", "ctx"]


def load_rows():
    d = parse_gii.data_dir()
    return [json.loads(l) for l in open(os.path.join(d, "enabling", "rows.jsonl"),
                                         encoding="utf-8")]


def draw(seed):
    rows = load_rows()
    out = {}
    for name, pred in CITATION_CLASSES.items():
        xs = [r for r in rows if pred(r)]
        rnd = random.Random(f"{seed}:{name}")
        pick = xs if len(xs) <= N else rnd.sample(xs, N)
        for i, r in enumerate(pick):
            r["id"] = f"{name}:{i + 1:02d}"
        out[name] = pick
    nob = list(csv.DictReader(open(os.path.join(ROOT, "results", "enabling-no-basis.csv"),
                                   encoding="utf-8")))
    rnd = random.Random(f"{seed}:no-basis")
    pick = rnd.sample(nob, N)
    for i, r in enumerate(pick):
        r["id"] = f"no-basis:{i + 1:02d}"
    out["no-basis"] = pick
    pw = [r for r in csv.DictReader(open(os.path.join(ROOT, "results",
                                                      "enabling-unused-powers.csv"),
                                         encoding="utf-8")) if r["kind"] == "noVisibleUser"]
    rnd = random.Random(f"{seed}:unused-powers")
    pick = rnd.sample(pw, N)
    for i, r in enumerate(pick):
        r["id"] = f"unused-powers:{i + 1:02d}"
    out["unused-powers"] = pick
    return out


def write(samples):
    for name, rs in samples.items():
        path = os.path.join(ROOT, "results", f"enabling-sample-{name}.csv")
        cols = COLS if name in CITATION_CLASSES else ["id"] + [c for c in rs[0] if c != "id"]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            for r in rs:
                w.writerow([json.dumps(r.get(c), ensure_ascii=False) if isinstance(r.get(c), dict)
                            else r.get(c, "") for c in cols])


def unit_view(law, label, typ, path):
    for u in law["units"]:
        if u["type"] == typ and label in (u.get("labels") or [u["label"]]):
            t = []
            t.append(f"  [{u['enbez']}] {u.get('title') or ''} rep={u['repealed']}")
            want = re.match(r"abs:([^/]+)", path or "")
            for a in u["absaetze"]:
                if want and a["label"] and a["label"] != want.group(1):
                    t.append(f"    ({a['label']}) {a['text'][:90]}")
                    continue
                t.append(f"    ({a['label']}) {(a.get('fulltext') or a['text'])[:700]}")
            return "\n".join(t)
    labs = [(u["label"], u["repealed"]) for u in law["units"] if u["type"] == typ]
    num = re.match(r"\d+", label or "")
    if num:
        n = int(num.group(0))
        near = [f"{l}{'(w)' if rep else ''}" for l, rep in labs
                if re.match(r"\d+", l) and abs(int(re.match(r"\d+", l).group(0)) - n) <= 3]
    else:
        near = [l for l, _ in labs[:30]]
    return f"  [{typ} {label}] not in the law; nearby labels: {' '.join(near)} (of {len(labs)})"


def show(name, samples):
    d = parse_gii.data_dir()
    for r in samples[name]:
        print("=" * 100)
        print(r["id"], r["reg"], r.get("regDate"), "|", r.get("regTitle", "")[:100])
        reg = json.load(open(os.path.join(d, "model", r["reg"] + ".json"), encoding="utf-8"))
        ef = " ".join(a.get("fulltext") or a["text"] for u in reg["units"]
                      if u["type"] == "eingangsformel" for a in u["absaetze"])
        for it in (it for u in reg["units"] if u["type"] == "eingangsformel"
                   for a in u["absaetze"] for it in a["items"]):
            ef += " | " + it["text"]
        print("EF:", ef[:1100])
        print(f"ROW: role={r['role']} how={r['how']} chain=«{r['chain']}» law=«{r['lawText']}» "
              f"-> {r['tslug']} {r['type']} {r['label']} {r['path']} | ausf={r['ausf']} "
              f"bek={r['bek']} lawDate={r.get('lawDate')} neuf={r.get('neuf')} -> {r['cls']}/"
              f"{r['sub']} {r.get('renumber') or ''}")
        if r["tslug"]:
            law = json.load(open(os.path.join(d, "model", r["tslug"] + ".json"),
                                 encoding="utf-8"))
            print(f"LAW: {law['jurabk']} {law['title'][:80]} date={law['date']} "
                  f"stand={[s['text'][:60] for s in law['stand']]}")
            print(unit_view(law, r["label"], r["type"], r["path"]))
            if r.get("renumber"):
                c = r["renumber"]
                print("CANDIDATE:")
                print(unit_view(law, c["label"], r["type"], f"abs:{c['abs']}" if c["abs"] else ""))


REPORT = {"law-gone-listed": "a/repealedListed", "law-gone-earlier": "a/earlierLaw",
          "law-gone-notfound": "a/notFound", "unit-gone": "b", "path-gone": "c",
          "renumbered": "d", "former-version": "e (classification)",
          "no-basis": "class 2 (classification)", "unused-powers": "class 3 (observation)"}
FAULT_SAMPLES = ("law-gone-listed", "law-gone-earlier", "law-gone-notfound", "unit-gone",
                 "path-gone", "renumbered")


def score():
    """Precision per sample from results/enabling-verdicts.json; written
    into results/enabling-summary.json with the reporting decision (a
    class is reported as a fault only at 90 % or more)."""
    v = json.load(open(os.path.join(ROOT, "results", "enabling-verdicts.json"), encoding="utf-8"))
    by = {}
    for k, x in v["verdicts"].items():
        by.setdefault(k.split(":")[0], []).append(x["verdict"])
    out = {}
    for cls, vs in sorted(by.items()):
        ok = sum(1 for x in vs if x == "correct")
        p = round(ok / len(vs), 3)
        out[cls] = {"class": REPORT.get(cls, cls), "n": len(vs), "correct": ok, "precision": p,
                    "reportedAs": ("fault" if p >= 0.9 else "observation")
                    if cls in FAULT_SAMPLES else "observation/classification"}
    path = os.path.join(ROOT, "results", "enabling-summary.json")
    summ = json.load(open(path, encoding="utf-8"))
    summ["precision"] = {"seed": v.get("seed"), "samples": out}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps(out, indent=1))
    return out


def main(argv):
    if "--score" in argv:
        score()
        return
    seed = argv[1]
    samples = draw(seed)
    write(samples)
    if "--show" in argv:
        show(argv[argv.index("--show") + 1], samples)


if __name__ == "__main__":
    main(sys.argv)
