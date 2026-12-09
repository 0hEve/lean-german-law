#!/usr/bin/env python3
"""Unit E, reverse direction (observation, executable heuristic):
regulation powers in federal laws that no current regulation cites.

Input:  $DELAW_DATA/model/*.json, $DELAW_DATA/enabling/rows.jsonl and
        regs.jsonl (tools/check_enabling.py)
Output: results/enabling-unused-powers.csv
        results/enabling-powers-summary.json

A power is an Absatz (or a § without numbered Absätze) of a law, not of
a regulation, whose text grants the power to make a Rechtsverordnung:
"wird ermächtigt, durch Rechtsverordnung ...", "kann durch
Rechtsverordnung ...", "Rechtsverordnungen zu erlassen". The addressee is
read from the text: the Bundesregierung or a federal body, or the
Landesregierungen (their regulations are Land law, not in this index;
those powers are listed but not counted as unused).

A power is "cited" when an Eingangsformel of a regulation in the index
cites its § (without Absatz), its Absatz, or a part of its Absatz,
whatever the class of that citation (also a former version (e), since
the regulation exists; not an earlier law of the same name).

Limits, so the list is an observation and not a fault list:
- about 650 regulations in the index have no Eingangsformel in the
  consolidated text (enabling-no-basis.csv): their bases are not seen;
- a power may be used by an amending regulation that is not in the index
  (amending regulations are consolidated into the regulation they amend;
  their own Eingangsformel is not in GII);
- a regulation may cite a power by the § only, or name the wrong
  Absatz; recently enacted powers may not have been used yet;
- powers that are only conditional, standby or emergency powers
  (Wirtschaftssicherstellung, Verteidigungsfall) are not used on purpose.
"""
import collections
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402

POWER = re.compile(
    r"(?:wird|werden|ist|sind)\s+(?:[^.;:]{0,120}?\s)?ermächtigt\b[^.;]{0,400}?"
    r"(?:durch|mit)\s+Rechtsverordnung|"
    r"(?:kann|können|darf|dürfen)\s+(?:[^.;:]{0,200}?\s)?durch\s+Rechtsverordnung|"
    r"durch\s+Rechtsverordnung\s+(?:[^.;:]{0,200}?\s)?(?:bestimmen|regeln|festlegen|festsetzen|"
    r"vorschreiben|erlassen|anordnen|zulassen|treffen)|"
    r"Rechtsverordnungen?\s+(?:[^.;:]{0,80}?\s)?zu\s+erlassen", re.S)
LAND = re.compile(r"(?:Die\s+)?Landesregierungen?\s+(?:werden|wird|können|kann)|"
                  r"durch\s+Rechtsverordnung\s+der\s+Landesregierung|"
                  r"(?:obersten\s+)?Landesbehörden?\s+(?:werden|wird|können|kann)", re.I)
ADDRESSEE = re.compile(
    r"(Die\s+Bundesregierung|Das\s+Bundesministerium[\w\s,]{0,80}?|Der\s+Bundesminister[\w\s]{0,60}?|"
    r"Die\s+Bundesanstalt[\w\s]{0,60}?|Das\s+Bundesamt[\w\s]{0,60}?|Die\s+Bundesnetzagentur|"
    r"Die\s+Bundesbank|Die\s+Deutsche\s+Bundesbank)\s+(?:wird|kann|ist|darf|regelt|bestimmt)")


def main():
    d = parse_gii.data_dir()
    index = json.load(open(os.path.join(d, "model", "index.json"), encoding="utf-8"))["laws"]
    regs = {json.loads(l)["slug"] for l in open(os.path.join(d, "enabling", "regs.jsonl"),
                                                encoding="utf-8")}
    rows = [json.loads(l) for l in open(os.path.join(d, "enabling", "rows.jsonl"),
                                        encoding="utf-8")]
    cited = collections.defaultdict(set)     # (slug, label) -> {abs or ""}
    citers = collections.defaultdict(set)
    for r in rows:
        if not r.get("tslug") or r.get("version") == "earlierLaw":
            continue
        lab = r.get("leanLabel") or r.get("label")
        m = re.match(r"abs:([^/]+)", r.get("leanPath") or r.get("path") or "")
        a = m.group(1) if m else ""
        cited[(r["tslug"], lab)].add(a)
        citers[(r["tslug"], lab, a)].add(r["reg"])
        citers[(r["tslug"], lab, "")].add(r["reg"])
    out = []
    stat = collections.Counter()
    for l in index:
        s = l["slug"]
        if s in regs or l["kind"] == "bekanntmachung":
            continue
        law = json.load(open(os.path.join(d, "model", s + ".json"), encoding="utf-8"))
        for u in law["units"]:
            if u["type"] not in ("para", "art") or u["repealed"] or not u["label"]:
                continue
            numbered = any(a["label"] for a in u["absaetze"])
            parts = ([(a["label"], a.get("fulltext") or a["text"]) for a in u["absaetze"]
                      if a["label"]] if numbered else
                     [("", " ".join(a.get("fulltext") or a["text"] for a in u["absaetze"]))])
            for ab, txt in parts:
                if parse_gii.WEGGEFALLEN.match(txt or ""):
                    continue
                m = POWER.search(txt or "")
                if not m:
                    continue
                stat["powers"] += 1
                land = bool(LAND.search(txt[max(0, m.start() - 200):m.end()]))
                use = cited.get((s, u["label"]), set())
                used = "" in use or ab in use or (not ab and bool(use))
                who = ADDRESSEE.search(txt)
                rec = {"law": s, "jurabk": law["jurabk"], "lawDate": law["date"],
                       "label": u["label"], "abs": ab, "type": u["type"],
                       "addressee": "Land" if land else (who.group(1).strip()[:80] if who
                                                         else ""),
                       "cited": used,
                       "citedBy": ";".join(sorted(citers.get((s, u["label"], ab), set())
                                                  | citers.get((s, u["label"], ""), set()))[:5]),
                       "title": (u.get("title") or "")[:100],
                       "text": re.sub(r"\s+", " ", txt[max(0, m.start() - 120):m.end() + 200])}
                stat["land" if land else "federal"] += 1
                stat[("cited_" if used else "unused_") + ("land" if land else "federal")] += 1
                out.append(rec)
    unused = [r for r in out if not r["cited"] and r["addressee"] != "Land"]
    cols = ["law", "jurabk", "lawDate", "type", "label", "abs", "addressee", "title", "text"]
    with open(os.path.join(ROOT, "results", "enabling-unused-powers.csv"), "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in unused:
            w.writerow([r[c] for c in cols])
    summ = {
        "generatedBy": "tools/enabling_powers.py",
        "kind": "observation (executable heuristic), not a fault list",
        "powers": stat["powers"],
        "federalPowers": stat["federal"],
        "landPowers": stat["land"],
        "federalCited": stat["cited_federal"],
        "federalNotCited": stat["unused_federal"],
        "landCited": stat["cited_land"],
        "lawsWithUncitedFederalPower": len({r["law"] for r in unused}),
    }
    with open(os.path.join(ROOT, "results", "enabling-powers-summary.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
