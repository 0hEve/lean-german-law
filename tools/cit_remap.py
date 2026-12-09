#!/usr/bin/env python3
"""Find each row of results/citations-sample.csv in the current refs/ and
report what changed (status, class, target). Used to re-check a judged
sample against the final parser output. Writes
results/citations-sample-final.csv (the sample rows with their final
verdict fields)."""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402

KEEP = ["id", "stratum", "srcSlug", "srcUnit", "srcLabel", "srcType", "fieldPath", "text"]


def main():
    refs = os.path.join(parse_gii.data_dir(), "refs")
    res = os.path.join(os.path.dirname(HERE), "results")
    rows = list(csv.DictReader(open(os.path.join(res, "citations-sample.csv"), encoding="utf-8")))
    cache = {}
    out = []
    for r in rows:
        if r["srcSlug"] not in cache:
            cache[r["srcSlug"]] = [json.loads(x) for x in open(
                os.path.join(refs, r["srcSlug"] + ".jsonl"), encoding="utf-8")]
        cands = [x for x in cache[r["srcSlug"]]
                 if ("" if x["src"]["unit"] is None else str(x["src"]["unit"])) == r["srcUnit"] and x["src"]["fieldPath"] == r["fieldPath"]
                 and (x["text"] == r["text"] or x["text"].startswith(r["text"][:25]))]

        def score(x):
            t = x["target"]
            return ((t["satz"] or "") == r["targetSatz"]) + 2 * (t["path"] == r["targetPath"]) \
                + 2 * ((t["label"] or "") == r["targetLabel"]) + (x["text"] == r["text"])
        best = max(cands, key=score) if cands else None
        o = {k: r[k] for k in KEEP}
        o["sampledStatus"] = r["status"]
        o["sampledClass"] = r["outOfScopeClass"]
        o["sampledTarget"] = f"{r['targetSlug']} {r['targetType']} {r['targetLabel']} {r['targetPath']} s{r['targetSatz']}".strip()
        if best is None:
            o.update(finalStatus="(no longer emitted)", finalClass="", finalTarget="")
        else:
            t = best["target"]
            o.update(finalStatus=best["status"], finalClass=best["outOfScopeClass"] or "",
                     finalTarget=f"{t['slug'] or ''} {t['unitType'] or ''} {t['label'] or ''} {t['path']} s{t['satz'] or ''}".strip())
        o["changed"] = (o["finalStatus"], o["finalClass"], o["finalTarget"]) != \
            (o["sampledStatus"], o["sampledClass"], o["sampledTarget"])
        o["ctx"] = r["ctx"]
        out.append(o)
    with open(os.path.join(res, "citations-sample-final.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    for i, o in enumerate(out):
        if o["changed"]:
            print(i, o["stratum"], (o["sampledStatus"], o["sampledClass"], o["sampledTarget"]), "->",
                  (o["finalStatus"], o["finalClass"], o["finalTarget"]))
    print("changed", sum(o["changed"] for o in out), "of", len(out))


if __name__ == "__main__":
    main()
