#!/usr/bin/env python3
"""Executable structural checks over every GII law (unit S).

Reads the raw GII XML ($DELAW_DATA/raw/gii/<slug>.xml) and the
structural model that tools/parse_gii.py builds from it (parsed here,
in process, so that parser fixes on this branch apply). Nothing here
parses citations. Every check is a program, not a proof: its output is
a list of candidate loose ends, and the precision of each class is
measured by a hand-read sample (results/structure-verdicts.json).

Classes (one CSV each, results/structure-<class>.csv):

  duplicates
    dup-designation      same (anlageCtx, type, label) on two units
    dup-range-overlap    a range unit ("§§ 3 bis 6") and another unit
                         share a label
    dup-restart-context  the same, in a law whose numbering starts again
                         at 1 under each heading, each copy under its own
                         heading, or each copy after its own "Anhang" unit
    dup-other            two non-numbered units ("Anhang 1", "I.")
                         with the same designation in one context
  table of contents (Inhaltsübersicht) against the body
    toc-duplicate        a second Inhaltsübersicht listing the same units
                         (the one closer to the body is compared below)
    toc-entry-no-unit    TOC lists a designation the body does not have
    toc-entry-no-unit-placeholder ... and the TOC entry says (weggefallen),
                         (unbesetzt) or (zukünftig in Kraft)
    toc-entry-not-reproduced     ... in a TOC whose entries are mostly
                         absent from the body (GII reproduces only some
                         Artikel of an amending act)
    toc-unit-unlisted    a live body unit the TOC does not list
    toc-unit-unlisted-inactive   a body unit the TOC omits that is repealed
                         or whose text is an editorial placeholder
    toc-title-mismatch   TOC title and unit title differ in wording
    toc-title-minor      they differ only in spelling (ß/ss), case,
                         punctuation or spacing
    toc-title-prefix     one title is the other plus extra words at the
                         end (a shortened or extended title)
    toc-repealed-titled  the unit is repealed, the TOC still gives a
                         title
    toc-live-marked-repealed  the TOC says (weggefallen), the unit has
                         text
  numbering inside units (§ and Artikel only)
    abs-gap, abs-dup, abs-order, abs-restart    Absatz numbers
    abs-unnumbered-first the first Absatz has no number, the next is (2)
    abs-empty            an Absatz printed as its number only ("(2)")
    item-gap, item-dup, item-order, item-restart  Nummern, Buchstaben,
                         Doppelbuchstaben
    item-unmarked        a list gap whose missing numbers are printed in
                         the text but not marked up as list items (GII
                         markup, not a gap in the law)
    item-start           a list of several items that does not start at 1
                         or a (item-gap counts gaps inside a list only)
    item-isolated        a list of one printed item that does not start at
                         1 or a (a single Nummer reproduced from an
                         amending act)
  numbering of units
    unit-order           § / Artikel number lower than the one before
    unit-restart         numbering starts again at 1
    unit-gap             a number missing entirely (no placeholder)
  empty units
    empty-unit           designated, not repealed, no text at all (not even
                         a dash), no image or PDF, title not a placeholder
    empty-placeholder    text is a dash or dots (GII's mark for text not
                         reproduced), or no text under an editorial
                         placeholder title ("(Inkrafttreten)",
                         "Änderungsvorschriften")
  consolidation state
    amendment-not-executable   the documentation states an amending
                         instruction could not be carried out
    consolidation-incomplete   the head states a change is "textlich
                         nachgewiesen, dokumentarisch noch nicht
                         abschließend bearbeitet"
    future-in-force      a note (head or footnote) says a provision
                         enters into force after the build date or at a
                         future time ("(zukünftig in Kraft)" units are
                         counted under future-unit)
    future-expiry        the head states the law (or a part) expires on
                         a date after the fetch date
    expiry-passed        the head states the law (or a part) expires on a
                         date that lies after the file's build date and
                         before the fetch date: the published file was not
                         rebuilt after the stated expiry
    future-unit          a unit printed as "(zukünftig in Kraft)": text
                         not yet in force
  editorial notes
    stated-error         a note says the official text is wrong
                         ("müsste richtig lauten")
    corrected-error      a note says GII corrected an obvious error,
                         deviating from the Gazette
  gliederung
    heading-empty        a live heading with no unit under it
    heading-empty-article  an Artikel heading of an amending act with no
                         unit under it (the Artikel is not reproduced)
    heading-dup          two headings with the same designation under
                         one parent
    heading-kennzahl     a heading printed right after a higher-level
                         heading whose Gliederungskennzahl places it under
                         a different parent (GII numbering error)

Usage:
  python3 -I tools/check_structure.py            all laws
  python3 -I tools/check_structure.py bgb,estg   some laws (no files written
                                                 unless --out is given)
  python3 -I tools/check_structure.py --sample   also draw samples
"""
import csv
import datetime
import json
import os
import random
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_gii as P  # noqa: E402
import structure_toc as T  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")
SEED = 20261209


def fetch_date():
    """The date the raw files were fetched (manifest), the reference for
    'future' and 'passed' dates; today if the manifest has none."""
    try:
        with open(os.path.join(P.data_dir(), "raw", "gii", "manifest.json"), encoding="utf-8") as fh:
            y, m, d = json.load(fh)["fetched"].split("-")
        return datetime.date(int(y), int(m), int(d))
    except (OSError, ValueError, KeyError):
        return datetime.date.today()


REF_DATE = fetch_date()
SAMPLE_N = 25

# class -> (group, verdict kind). "fault": reported as a loose end, needs
# >= 90 % precision in the sample. "observation": counted, not a fault.
CLASSES = {
    "dup-designation": ("duplicates", "fault"),
    "dup-range-overlap": ("duplicates", "fault"),
    "dup-restart-context": ("duplicates", "observation"),
    "dup-other": ("duplicates", "observation"),
    "toc-duplicate": ("toc", "fault"),
    "toc-entry-no-unit": ("toc", "fault"),
    "toc-entry-no-unit-placeholder": ("toc", "observation"),
    "toc-entry-not-reproduced": ("toc", "observation"),
    "toc-unit-unlisted": ("toc", "fault"),
    "toc-unit-unlisted-inactive": ("toc", "observation"),
    "toc-title-mismatch": ("toc", "fault"),
    "toc-title-minor": ("toc", "observation"),
    "toc-title-prefix": ("toc", "observation"),
    "toc-repealed-titled": ("toc", "fault"),
    "toc-live-marked-repealed": ("toc", "fault"),
    "abs-gap": ("numbering", "fault"),
    "abs-dup": ("numbering", "fault"),
    "abs-order": ("numbering", "fault"),
    "abs-restart": ("numbering", "observation"),
    "abs-unnumbered-first": ("numbering", "fault"),
    "abs-empty": ("numbering", "observation"),
    "item-gap": ("numbering", "fault"),
    "item-dup": ("numbering", "fault"),
    "item-order": ("numbering", "fault"),
    "item-restart": ("numbering", "observation"),
    "item-isolated": ("numbering", "observation"),
    "item-start": ("numbering", "observation"),
    "item-unmarked": ("numbering", "observation"),
    "unit-order": ("numbering", "fault"),
    "unit-restart": ("numbering", "observation"),
    "unit-gap": ("numbering", "observation"),
    "empty-unit": ("empty", "fault"),
    "empty-placeholder": ("empty", "observation"),

    "amendment-not-executable": ("consolidation", "fault"),
    "consolidation-incomplete": ("consolidation", "observation"),
    "future-in-force": ("consolidation", "observation"),
    "future-expiry": ("consolidation", "observation"),
    "expiry-passed": ("consolidation", "fault"),
    "future-unit": ("consolidation", "observation"),
    "stated-error": ("editorial", "fault"),
    "corrected-error": ("editorial", "observation"),
    "heading-empty": ("gliederung", "fault"),
    "heading-empty-article": ("gliederung", "observation"),
    "heading-dup": ("gliederung", "fault"),
    "heading-kennzahl": ("gliederung", "fault"),
}


def tx(el):
    return P.text_of(el) if el is not None else ""


def desig(u):
    d = u["enbez"] or "(no designation)"
    if u.get("anlageCtx"):
        d = u["anlageCtx"] + " > " + d
    return d


def label_key(lab):
    """'12a' -> (12, 'a'); None for anything else."""
    m = re.fullmatch(r"(\d+)([a-z]{0,3})", lab or "")
    if not m:
        return None
    return (int(m.group(1)), m.group(2))


# ---------------------------------------------------------------- duplicates

def check_duplicates(law, add):
    seen = defaultdict(list)
    for u in law["units"]:
        if u["type"] in ("para", "art", "anlage"):
            for lab in u["labels"]:
                seen[(u["anlageCtx"], u["type"], lab)].append(u)
    # laws whose numbering starts again under each heading
    ones = Counter((u["anlageCtx"], u["type"]) for u in law["units"]
                   if u["type"] in ("para", "art") and "1" in u["labels"])
    reported = set()
    for (ctx, typ, lab), us in seen.items():
        if len(us) < 2:
            continue
        ids = tuple(sorted(x["id"] for x in us))
        ranged = any(len(x["labels"]) > 1 for x in us)
        cls = "dup-range-overlap" if ranged else "dup-designation"
        if ones[(ctx, typ)] > 1 and len({tuple(x["ctx"]) for x in us}) == len(us):
            cls = "dup-restart-context"
        ids_sorted = sorted(x["id"] for x in us)
        if all(any(re.match(r"^Anhang\b", law["units"][k]["enbez"] or "")
                   for k in range(a, b)) for a, b in zip(ids_sorted, ids_sorted[1:])):
            cls = "dup-restart-context"  # each copy follows its own "Anhang" unit
        if (cls, ids) in reported and ranged:
            continue
        reported.add((cls, ids))
        detail = "; ".join(
            "{} [{}]{}".format(x["enbez"], (x["title"] or "")[:60],
                               " (repealed)" if x["repealed"] else "")
            for x in us)
        add(cls, us[0], "label {} {} times: {}".format(lab, len(us), detail))
    other = defaultdict(list)
    for u in law["units"]:
        if u["type"] == "other" and re.search(r"\d|\b[IVXLC]+\b", u["enbez"] or "") \
                and not re.fullmatch(r"\(?X+\)?", u["enbez"].strip()):
            key = re.sub(r"\s+", " ", u["enbez"]).strip()
            other[(u["anlageCtx"], tuple(u["ctx"][:1]), key)].append(u)
    for (ctx, top, key), us in other.items():
        if len(us) > 1:
            add("dup-other", us[0], "{} units designated '{}' in {}".format(
                len(us), key, " / ".join(top) or "body"))


# ------------------------------------------------------- table of contents

def norm_title(t):
    t = (t or "").casefold()
    t = re.sub(r"\(\s*zu\b[^)]*\)", " ", t)       # Anlage "(zu § 5)"
    t = re.sub(r"\*+|\b\d+\)", " ", t)           # footnote marks
    return re.sub(r"[^0-9a-zäöüß]+", "", t)


def loose_title(t):
    """Also ignores the spelling reform: ß/ss, Schiffahrt/Schifffahrt."""
    t = norm_title(t).replace("ß", "ss")
    return re.sub(r"([a-zäöü])\1\1", r"\1\1", t)


def spans(label):
    """Key intervals a label covers: '3 bis 6' -> [((3,''),(6,''))],
    '48a, 49' -> two points. Non-numeric parts give no interval."""
    out = []
    for part in re.split(r"\s*(?:,|\bund\b|\bu\.)\s*", label or ""):
        m = re.fullmatch(r"(\S+)\s*(?:bis|-|–)\s*(\S+)", part.strip())
        a, b = (m.group(1), m.group(2)) if m else (part.strip(), part.strip())
        ka, kb = label_key(a), label_key(b)
        if ka and kb and ka <= kb:
            out.append((ka, kb))
    return out


TOC_PLACEHOLDER = re.compile(r"^\(?\s*(unbesetzt|zukünftig|künftig|bedingt zukünftig|"
                             r"nicht abgedruckt|nicht belegt|frei)\b", re.I)


def is_rep_title(t):
    return bool(P.WEGGEFALLEN.match(t or "") or P.WEGGEFALLEN_TAIL.search(t or ""))


def not_reproduced(u):
    body = " ".join(a["fulltext"] for a in u["absaetze"]).strip()
    return not u["title"] and P.DASH_ONLY.match(body) is not None


def check_toc(law, norm_of, add, stats):
    tocs = [u for u in law["units"] if u["type"] == "inhalt"]
    if not tocs:
        return
    by_ctx = defaultdict(list)
    for u in tocs:
        el = norm_of[u["id"]].find("textdaten/text")
        if el is None:
            continue
        ents = [e for e in T.toc_entries(el) if e["kind"] == "unit"]
        by_ctx[u["anlageCtx"]].append((u, ents))
    for ctx, lst in by_ctx.items():
        lst = [(u, [e for e in ents if e["labels"]]) for u, ents in lst]
        full = [(u, ents) for u, ents in lst if ents]
        if not full:
            stats["toc_without_unit_entries"] += 1
            continue
        stats["toc_compared"] += 1
        sets = [{(e["type"], lab) for e in ents for lab in e["labels"]} for _, ents in full]
        dup = len(full) > 1 and all(
            len(sets[0] & x) > 0.5 * min(len(sets[0]), len(x)) for x in sets[1:])
        if not dup:
            compare_toc(law, ctx, full[0][0], [e for _, ents in full for e in ents], add, stats)
            continue
        # two tables of contents for the same body (an old and a new one):
        # compare the one closer to the body, report the other
        runs = []
        for u, ents in full:
            rows, st = [], Counter()
            compare_toc(law, ctx, u, ents,
                        lambda *a, _r=rows, **k: _r.append((a, k)), st)
            runs.append((len(rows), u, rows, st))
        runs.sort(key=lambda x: x[0])
        n0, u0, rows0, st0 = runs[0]
        for a, k in rows0:
            add(*a, **k)
        stats.update({k: v for k, v in st0.items() if k != "toc_partial_laws"})
        stats.setdefault("toc_partial_laws", []).extend(st0.get("toc_partial_laws", []))
        for n, u, _, _ in runs[1:]:
            add("toc-duplicate", u, "{} Inhaltsübersicht units in one context; this one "
                "has {} differences from the body, the one compared has {}".format(
                    len(full), n, n0))


def compare_toc(law, ctx, toc_unit, entries, add, stats):
    """Compare one table of contents (entries) with the body units of its
    numbering context and report the differences."""
    body = [u for u in law["units"] if u["type"] in ("para", "art", "anlage")
            and (u["anlageCtx"] == ctx or (u["type"] == "anlage" and ctx is None))]
    index = defaultdict(list)
    ranges = defaultdict(list)   # type -> [(k1, k2, unit)]
    for u in body:
        for lab in u["labels"]:
            index[(u["type"], lab)].append(u)
        if len(u["labels"]) > 1:
            for k1, k2 in spans(u["label"]):
                ranges[u["type"]].append((k1, k2, u))

    def find(typ, lab):
        us = index.get((typ, lab))
        if us:
            return us
        k = label_key(lab)
        if k:
            return [u for k1, k2, u in ranges[typ] if k1 <= k <= k2]
        return []

    # A TOC that lists fewer than half of a type's units is a heading-
    # level overview ("Erster Abschnitt ... §§ 1 - 5"), not a list of
    # units: entries of that type are not compared at all.
    partial = set()
    for typ in ("para", "art", "anlage"):
        units = [u for u in body if u["type"] == typ and u["labels"]]
        labs = {lab for e in entries if e["type"] == typ for lab in e["labels"]}
        if not labs or not units:
            continue
        hit = sum(1 for u in units if any(lab in labs for lab in u["labels"]))
        if hit < 0.5 * len(units) and len(labs) < 0.5 * len(units):
            partial.add(typ)
            stats.setdefault("toc_partial_laws", []).append(
                "{}: TOC lists {} of {} {} units; treated as partial, not compared".format(
                    law["slug"], hit, len(units), typ))
    entries = [e for e in entries if e["type"] not in partial]
    # Mantelgesetze: GII reproduces some Artikel only; the TOC lists all.
    miss, tot = Counter(), Counter()
    for e in entries:
        tot[e["type"]] += 1
        if not any(find(e["type"], lab) for lab in e["labels"]):
            miss[e["type"]] += 1
    selective = {t for t in tot
                 if miss[t] > max(1 if t == "art" else 3, 0.25 * tot[t])}
    for t in selective:
        stats.setdefault("toc_partial_laws", []).append(
            "{}: body has {} of {} {} entries of the TOC; treated as not reproduced".format(
                law["slug"], tot[t] - miss[t], tot[t], t))
    listed = set()
    toc_spans = defaultdict(list)
    for e in entries:
        labs = e["labels"]
        for lab in labs:
            listed.add((e["type"], lab))
        if len(labs) > 1:
            toc_spans[e["type"]].extend(spans(e["label"]))
        e_rep = is_rep_title(e["title"])
        e_ph = bool(TOC_PLACEHOLDER.match(e["title"] or ""))
        absent = [lab for lab in labs if not find(e["type"], lab)]
        if absent:
            cls = ("toc-entry-not-reproduced" if e["type"] in selective else
                   "toc-entry-no-unit-placeholder" if (e_rep or e_ph) else
                   "toc-entry-no-unit")
            add(cls, toc_unit, "TOC lists {} [{}]; body has no unit {}".format(
                e["enbez"], e["title"][:80], fmt_labels(absent)), designation=e["enbez"])
        if len(labs) > 1 or absent:
            continue  # titles of ranges are not compared
        us = find(e["type"], labs[0])
        if len(us) != 1 or len(us[0]["labels"]) > 1:
            continue  # duplicates and range units are not compared
        u = us[0]
        ut = u["title"] or ""
        obsolete = re.search(r"gegenstandslos", (ut or "") + " " + " ".join(
            a["fulltext"] for a in u["absaetze"]), re.I)
        if u["repealed"] and not e_rep and e["title"] and not e_ph and not obsolete:
            cls = "toc-entry-not-reproduced" if not_reproduced(u) else "toc-repealed-titled"
            add(cls, u, "unit repealed or empty; TOC: {} [{}]".format(
                e["enbez"], e["title"][:100]))
        elif e_rep and not u["repealed"]:
            add("toc-live-marked-repealed", u,
                "TOC: {} [{}]; unit [{}] has {} chars of text".format(
                    e["enbez"], e["title"], ut[:80],
                    sum(len(a["fulltext"]) for a in u["absaetze"])))
        elif (not u["repealed"] and not e_rep and not e_ph and e["title"] and ut
              and u["type"] != "anlage"):
            a, b = norm_title(e["title"]), norm_title(ut)
            generic = re.fullmatch(r"\(.*\)|Änderungsvorschrift(en)?|Änderung anderer "
                                   r"(Vorschriften|Gesetze)|Folgeänderungen?", ut.strip())
            if a != b and not generic:
                la, lb = loose_title(e["title"]), loose_title(ut)
                if la == lb:
                    cls = "toc-title-minor"
                elif la.startswith(lb) or lb.startswith(la):
                    cls = "toc-title-prefix"
                else:
                    cls = "toc-title-mismatch"
                add(cls, u, "TOC [{}] | unit [{}]".format(e["title"][:150], ut[:150]))
    types_listed = {t for t, _ in listed}
    for typ in ("para", "art", "anlage"):
        if typ not in types_listed:
            continue
        units = [u for u in body if u["type"] == typ and u["labels"]]
        if not units:
            continue

        def is_listed(u):
            for lab in u["labels"]:
                if (typ, lab) in listed:
                    return True
                k = label_key(lab)
                if k and any(k1 <= k <= k2 for k1, k2 in toc_spans[typ]):
                    return True
            return False
        missing = [u for u in units if not is_listed(u)]
        if len(missing) > 0.5 * len(units):
            stats.setdefault("toc_partial_laws", []).append(
                "{}: TOC lists {} of {} {} units; unlisted units not reported".format(
                    law["slug"], len(units) - len(missing), len(units), typ))
            continue
        for u in missing:
            btext = " ".join(a["fulltext"] for a in u["absaetze"]).strip()
            inactive = (u["repealed"] or not_reproduced(u)
                        or re.fullmatch(r"\(.*\)", btext or "-") is not None)
            cls = "toc-unit-unlisted-inactive" if inactive else "toc-unit-unlisted"
            add(cls, u, "{} [{}] not in the TOC".format(u["enbez"], (u["title"] or "")[:80]))


def fmt_labels(labs):
    return labs[0] if len(labs) == 1 else "{} ({} labels)".format(
        ", ".join(labs[:3]) + (" .. " + labs[-1] if len(labs) > 3 else ""), len(labs))


# ---------------------------------------------------------------- numbering

def item_kind(labels):
    """Kind of a list from its labels: num (1., 2a.), alpha (a), b)),
    dalpha (aa), bb)), talpha (aaa)), roman (i), ii)); None if mixed."""
    labs = [x for x in labels if x]
    if not labs:
        return None
    if all(re.fullmatch(r"\d+[a-z]{0,2}", x) for x in labs):
        return "num"
    if labs[0] == "i" and (len(labs) == 1 or labs[1] == "ii") and all(
            re.fullmatch(r"[ivxl]+", x) for x in labs):
        return "roman"
    if all(re.fullmatch(r"([a-z])\1\1[a-z]?", x) for x in labs):
        return "talpha"
    if all(re.fullmatch(r"([a-z])\1[a-z]?", x) for x in labs):
        return "dalpha"
    if all(re.fullmatch(r"[a-z]{1,2}", x) for x in labs):
        return "alpha"
    return None


def item_keys(labels, kind):
    """(label, key) for each label that belongs to a list of this kind.
    alpha: 'a'..'z', then 'aa', 'ab' .. continue the alphabet after 'z';
    without a preceding 'z' a two-letter label is an insertion ('ba'
    after 'b'), and a doubled letter ('aa') belongs to a nested list
    and is skipped."""
    out = []
    after_z = False
    for lab in labels:
        if not lab:
            continue
        if kind == "num":
            k = label_key(lab)
        elif kind == "alpha":
            if len(lab) == 1:
                k = (ord(lab) - 96, "")
                after_z = after_z or lab == "z"
            elif after_z and lab[0] == "a":
                k = (26 + ord(lab[1]) - 96, "")
            elif lab[0] == lab[1]:
                continue
            else:
                k = (ord(lab[0]) - 96, lab[1:])
        elif kind == "dalpha":
            k = (ord(lab[0]) - 96, lab[2:])
        elif kind == "talpha":
            k = (ord(lab[0]) - 96, lab[3:])
        elif kind == "roman":
            k = (P.roman_value(lab.upper()), "")
        else:
            k = None
        if k is not None and k[0] is not None:
            out.append((lab, k))
    return out


def seq_anomalies(labels, kind, items_mode=False):
    """Anomalies of one sequence of sibling labels in document order.
    Returns [(anomaly, detail)], anomaly in gap/dup/order/restart."""
    out = []
    keys = item_keys(labels, kind)
    if not keys:
        return out
    seen = set()
    first = keys[0][1]
    if first[0] > 1:
        missing = list(range(1, first[0]))
        out.append(("gap", "starts at {}; missing {}".format(
            keys[0][0], fmt_missing(missing, kind))))
    prev_lab, prev = keys[0]
    seen.add(prev)
    for lab, k in keys[1:]:
        if k == (1, "") and prev > (1, ""):
            out.append(("restart", "{} after {}".format(lab, prev_lab)))
            seen = {k}
        elif k in seen:
            out.append(("dup", "{} twice".format(lab)))
        elif k < prev:
            out.append(("order", "{} after {}".format(lab, prev_lab)))
        else:
            missing = list(range(prev[0] + 1, k[0]))
            if k[0] > prev[0] and k[1] and not items_mode:
                missing.append(k[0])  # "(3a)" without "(3)"
            if kind == "alpha":
                missing = [m for m in missing if m != 10]  # old usage skips j
            if missing:
                out.append(("gap", "{} after {}; missing {}".format(
                    lab, prev_lab, fmt_missing(missing, kind))))
        seen.add(k)
        if k > prev or k == (1, ""):
            prev_lab, prev = lab, k
    return out


def fmt_missing(nums, kind):
    if kind == "alpha":
        return ",".join(chr(96 + n) if n <= 26 else "a" + chr(70 + n) for n in nums)
    if kind == "dalpha":
        return ",".join(chr(96 + n) * 2 for n in nums)
    if kind == "talpha":
        return ",".join(chr(96 + n) * 3 for n in nums)
    if kind == "roman":
        return ",".join(P.to_roman(n).lower() for n in nums)
    if len(nums) > 6:
        return "{}..{}".format(nums[0], nums[-1])
    return ",".join(str(n) for n in nums)


def flat_items(items):
    """Siblings of one list. An item with no label that only carries a
    nested list (GII markup for text between list entries) does not
    start a new level: its children are siblings."""
    out = []
    for it in items:
        if not it["label"] and it["items"]:
            out.extend(flat_items(it["items"]))
        else:
            out.append(it)
    return out


LIST_LABEL = re.compile(r"^\s*\S+[.)]\s*$")
AMENDING = re.compile(r"(eingefügt|angefügt|gefasst|gefaßt|ersetzt|wie folgt|"
                      r"folgender\s+Fassung|in\s+der\s+folgenden\s+Fassung|lautet)", re.I)


def walk_items(items, path, out, context="", parent=(), before=None):
    """Check one list level, then its children. context: text before the
    list; parent: labels of the enclosing level; before: last label key of
    the previous sibling's list of the same kind (numbering that runs on
    across sub-lists)."""
    items = flat_items(items)
    labels = []
    punct = sum(1 for it in items if it["label"] and LIST_LABEL.match(it["rawLabel"] or ""))
    for it in items:
        if not it["label"]:
            continue
        if not LIST_LABEL.match(it["rawLabel"] or "") and punct * 2 <= len(items):
            continue  # "50 Zigaretten", "h Abstand ...": not list numbers
        if (it["rawLabel"] or "").lstrip()[:1] in "„\"‚":
            continue  # quoted text of an amendment
        labels.extend(it.get("labels") or [it["label"]])
    kind = item_kind(labels)
    quoted = bool(AMENDING.search(context or ""))
    if kind and not quoted:
        for a, d in seq_anomalies(labels, kind, items_mode=True):
            if a == "gap" and gap_explained(d, items, kind, context, parent, before):
                continue
            if a == "gap" and d.startswith("starts at"):
                # a single printed item ("13." of an amendment) or a list
                # that does not start at 1 / a
                a = "isolated" if len(labels) == 1 else "start"
            out.append((a, path, kind, d))
    last = None
    for it in items:
        if it["items"]:
            sub = []
            walk_items(it["items"], (path + "/" if path else "") + it["label"], sub,
                       it["text"], labels, last)
            out.extend(sub)
            ck = [x for x in flat_items(it["items"]) if x["label"]]
            k = item_keys([ck[-1]["label"]], item_kind([x["label"] for x in ck])) if ck else []
            if k and (last is None or k[0][1] > last):
                last = k[0][1]


def gap_explained(detail, items, kind, context, parent=(), before=None):
    """A list gap is not a gap when the missing labels are printed as
    text ("1. 2. 3. …" not reproduced) or sit one level too deep (a
    mis-nested <DL> in the XML)."""
    m = re.search(r"missing ([a-z0-9,.]+)$", detail)
    if not m:
        return False
    if re.search(r"nicht\s+(abgedruckt|wiedergegeben|aufgenommen|umfasst)", context or "") or any(
            re.search(r"nicht\s+(abgedruckt|wiedergegeben|umfasst)", it["text"]) for it in items):
        return True  # an editorial note says the numbers are omitted
    if detail.startswith("starts at") and before is not None:
        k = item_keys([detail.split()[2].rstrip(";")], kind)
        if k and before[0] + 1 == k[0][1][0]:
            return True  # numbering runs on from the previous sub-list
    if ".." in m.group(1):
        return False
    missing = m.group(1).split(",")
    deeper = set()
    for it in items:
        for c in flat_items(it["items"]):
            deeper.update(c.get("labels") or [c["label"]])
    text = context + " " + " ".join(it["text"] for it in items)
    for lab in missing:
        if lab in deeper or lab in parent:
            continue
        if re.search(r"(^|[\s,;:*]){}[.)](?![0-9])".format(re.escape(lab)), text):
            continue
        return False
    return True


QUOTE_OPEN = "„‚»"
QUOTE_CLOSE = "“‘«"


def abs_labels(u):
    """Absatz labels in order, skipping Absätze that sit inside quoted
    text (a provision quoting another one's "(1)", "(2)")."""
    out = []
    depth = 0
    for a in u["absaetze"]:
        if a["label"] and depth <= 0:
            out.extend(a.get("labels") or [a["label"]])
        t = a["fulltext"]
        depth += sum(t.count(c) for c in QUOTE_OPEN) - sum(t.count(c) for c in QUOTE_CLOSE)
        depth = max(depth, 0)
    return out


def inline_marker(u, detail):
    """True if every missing Absatz number of a gap is printed as "(n)"
    inside another Absatz's text (two Absätze in one paragraph element,
    typically after a list)."""
    m = re.search(r"missing ([0-9,.]+)$", detail)
    if not m or ".." in m.group(1):
        return False
    text = " ".join(a["text"] + " " + a["fulltext"] for a in u["absaetze"])
    return all(re.search(r"(^|[\s).;:])\({}\)(?![0-9a-z])".format(n), text)
               for n in m.group(1).split(","))


def printed_in_text(detail, text):
    """Every missing label of a list gap occurs as "n." / "x)" somewhere
    in the unit's text: the number is printed but not marked up as a list
    item in the XML."""
    m = re.search(r"missing ([a-z0-9,]+)$", detail)
    if not m:
        return False
    return all(re.search(r"(?<![\w§.]){}[.)](?![0-9])".format(re.escape(lab)), text)
               for lab in m.group(1).split(","))


def check_numbering(law, add):
    for u in law["units"]:
        if u["type"] not in ("para", "art") or u["repealed"]:
            continue
        labs = abs_labels(u)
        first = next((a for a in u["absaetze"] if a["fulltext"] or a["label"]), None)
        for a, d in seq_anomalies(labs, "num"):
            if a == "gap" and inline_marker(u, d):
                continue  # "(2)" printed inside the text of the Absatz before
            if a == "gap" and d.startswith("starts at 2") and first is not None \
                    and not first["label"]:
                a = "unnumbered-first"
            add("abs-" + a, u, "Absätze " + ",".join(labs) + ": " + d)
        for ab in u["absaetze"]:
            if ab["label"] and not ab["text"] and not ab["items"]:
                add("abs-empty", u, "Absatz ({}) is printed with no text".format(
                    ") bis (".join([ab["labels"][0], ab["labels"][-1]])
                    if len(ab.get("labels") or []) > 1 else ab["label"]))
        # an unnumbered paragraph after Absatz (n) continues it: its list
        # items continue the same list
        groups = []
        for ab in u["absaetze"]:
            if ab["label"] or not groups:
                groups.append((ab["label"], [], []))
            groups[-1][1].extend(ab["items"])
            groups[-1][2].append(ab["text"])
        for lab, items, texts in groups:
            out = []
            walk_items(items, "", out, " ".join(texts))
            where = "Abs. " + lab if lab else "text"
            full = " ".join(a["fulltext"] for a in u["absaetze"])
            for a, path, kind, d in out:
                if a == "gap" and printed_in_text(d, full):
                    a = "unmarked"
                add("item-" + a, u, "{}{}: {} list {}".format(
                    where, " > " + path if path else "", kind, d))
    # unit order within each context and type
    groups = defaultdict(list)
    for u in law["units"]:
        if u["type"] in ("para", "art") and u["labels"]:
            groups[(u["anlageCtx"], u["type"])].append(u)
    for (ctx, typ), us in groups.items():
        prev = None
        for u in us:
            k1 = label_key(u["labels"][0])
            k2 = label_key(u["labels"][-1])
            if k1 is None or k2 is None:
                prev = None
                continue
            if prev is not None:
                pu, pk = prev
                if k1 == (1, "") and pk > (1, ""):
                    add("unit-restart", u, "{} after {}".format(u["enbez"], pu["enbez"]))
                elif k1 < pk:
                    add("unit-order", u, "{} after {}".format(u["enbez"], pu["enbez"]))
                elif k1[0] > pk[0] + 1:
                    add("unit-gap", u, "{} after {}; no unit {}".format(
                        u["enbez"], pu["enbez"], fmt_missing(list(range(pk[0] + 1, k1[0])), "num")))
            # a list "§§ 12 u. 16" placed before § 13 is a grouping of
            # repealed units, not a jump; only a range moves the position
            ks = sorted(k for k in (label_key(x) for x in u["labels"]) if k)
            contiguous = all(b[0] - a[0] <= 1 for a, b in zip(ks, ks[1:]))
            kk = ks[-1] if (" bis " in u["label"] or "-" in u["label"] or contiguous) else k1
            if prev is None or kk >= prev[1] or k1 == (1, ""):
                prev = (u, kk)


# ---------------------------------------------------------------- empty units

PLACEHOLDER = re.compile(
    r"^\(.*\)$|^(Änderung|Aufhebung|Inkrafttreten|Außerkrafttreten|Berlin|"
    r"Übergang|Überleitung|Folgeänderung|Anpassung|Neufassung|Bekanntmachung)|"
    r"(vorschrift(en)?|änderungen?)$", re.I)
LAWNAME = re.compile(r"(gesetz|verordnung|ordnung|gesetzbuch|abkommen|vertrag|"
                     r"übereinkommen|protokoll)\b", re.I)


def check_empty(law, norm_of, add):
    for u in law["units"]:
        if u["type"] not in ("para", "art", "anlage") or u["repealed"]:
            continue
        body = " ".join(a["fulltext"] for a in u["absaetze"]).strip()
        title = u["title"] or ""
        if re.search(r"zukünftig in Kraft", title + " " + body, re.I):
            add("future-unit", u, "[{}] {}".format(title[:80], body[:80]))
            continue
        if body and not re.fullmatch(r"[\s\-–—.…]*", body):
            continue
        n = norm_of[u["id"]]
        text = n.find("textdaten/text")
        if text is not None and (text.find(".//IMG") is not None
                                 or text.find(".//FILE") is not None):
            continue  # image or PDF only (a form, a map)
        if body:
            # a dash or dots: GII's mark for text not reproduced
            add("empty-placeholder", u, "[{}] text: '{}' (not reproduced)".format(
                title[:100], body[:20]))
        elif PLACEHOLDER.search(title.strip()) or (u["type"] == "art" and LAWNAME.search(title)):
            add("empty-placeholder", u, "[{}] no text".format(title[:100]))
        else:
            add("empty-unit", u, "[{}] no text at all".format(title[:100]))


# ----------------------------------------------------- consolidation state

NOT_EXEC = re.compile(r"nicht\s+(mehr\s+)?ausführbar|nicht\s+ausgeführt\s+werden\s+(kann|konnte)",
                      re.I)
DOC_PENDING = re.compile(r"dokumentarisch\s+noch\s+nicht\s+(abschließend\s+)?bearbeitet", re.I)
NOT_CONSID = re.compile(r"(Änderung|geändert)[^.;]{0,200}noch\s+nicht\s+berücksichtigt", re.I)
FUT_INF = re.compile(r"(bedingt\s+)?zukünftig\s+in\s+Kraft|künftig\s+in\s+Kraft", re.I)
DATE = re.compile(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})")
STATED_ERR = re.compile(r"müsste\s+(richtig(erweise)?\s+)?(lauten|heißen)|richtig\s+(müsste|wäre)|"
                        r"Kursivdruck\s+müsste|richtigerweise\s+lauten", re.I)
CORR_ERR = re.compile(r"(offensichtliche[rn]?|offenbare[rn]?)\s+Unrichtigkeit|Fehlschreibung|"
                      r"abweichend\s+vom\s+(Bundesgesetzblatt|BGBl|Verkündungstext)|"
                      r"redaktionell\w*\s+(korrigiert|berichtigt|angepasst)", re.I)


def sentences_with(rx, text, width=260):
    for m in rx.finditer(text):
        a = max(0, m.start() - width)
        b = min(len(text), m.end() + 120)
        yield text[a:b].strip()


def check_consolidation(law, root, norm_of, add, build, ref):
    head = root.find("norm/metadaten")
    head_unit = {"enbez": "(head)", "anlageCtx": None, "id": -1}
    for s in head.findall("standangabe"):
        typ = s.findtext("standtyp") or ""
        k = tx(s.find("standkommentar"))
        if NOT_EXEC.search(k):
            add("amendment-not-executable", head_unit, "{}: {}".format(typ, k[:400]))
        if DOC_PENDING.search(k) or NOT_CONSID.search(k):
            add("consolidation-incomplete", head_unit, "{}: {}".format(typ, k[:400]))
        if (typ == "Aufh" or re.search(r"außer\s+Kraft|aufgeh", k)) and \
                re.search(r"(außer\s+Kraft|aufgeh)", k):
            # the last date governs ("... bis zum 31.12.2031 verlängert")
            ds = [d for d in (date_of(m) for m in DATE.finditer(k)) if d]
            if ds:
                d = ds[-1]
                if d > ref:
                    add("future-expiry", head_unit, "{}: {}".format(typ, k[:300]))
                elif d > build:
                    add("expiry-passed", head_unit, "{}: {} (file built {}, fetched {})".format(
                        typ, k[:300], build.isoformat(), ref.isoformat()))
    # footnotes of the head and every unit; text of every unit
    notes = [(head_unit, tx(root.find("norm/textdaten/fussnoten")))]
    notes += [(u, u["footnotes"]) for u in law["units"]]
    for u, t in notes:
        if not t:
            continue
        for ctx in sentences_with(NOT_EXEC, t):
            add("amendment-not-executable", u, ctx[-400:])
        for ctx in sentences_with(NOT_CONSID, t):
            add("consolidation-incomplete", u, ctx[-400:])
        for ctx in sentences_with(STATED_ERR, t, 200):
            add("stated-error", u, ctx[-350:])
        for ctx in sentences_with(CORR_ERR, t, 200):
            add("corrected-error", u, ctx[-350:])
        for m in re.finditer(r"\btritt\b(?:(?!\+\+\+|\btritt\b).){0,220}?in\s+Kraft", t, re.I):
            seg = t[m.start():m.end()]
            dms = list(DATE.finditer(seg))
            dm = dms[-1] if dms else None   # the date next to "in Kraft"
            d = date_of(dm) if dm else None
            if (d and d > ref) or (FUT_INF.search(seg) and not dm):
                add("future-in-force", u, t[max(0, m.start() - 120):m.end() + 20])


def date_of(m):
    try:
        return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


# ---------------------------------------------------------------- gliederung

def check_gliederung(law, root, add):
    norms = root.findall("norm")[1:]
    heads = []      # (index, kz, bez, title, parent kz)
    by_kz = {}
    stack = []
    count = Counter()  # heading index -> units directly or indirectly under it
    events = []        # ("H", heading index) / ("U", None) in document order
    for n in norms:
        g = n.find("metadaten/gliederungseinheit")
        if g is not None:
            kz = g.findtext("gliederungskennzahl") or ""
            bez = tx(g.find("gliederungsbez"))
            tit = tx(g.find("gliederungstitel"))
            is_unit = bool(n.findtext("metadaten/enbez") or tx(n.find("textdaten/text")))
            if n.findtext("metadaten/enbez") and any(
                    heads[h][1] == kz or heads[h][2] == bez for h in stack):
                # an enclosing heading repeated on a unit norm (see parse_gii)
                for h in stack:
                    count[h] += 1
                continue
            stack = [h for h in stack if kz.startswith(heads[h][1]) and len(heads[h][1]) < len(kz)]
            if (kz, bez) in by_kz:
                # the same heading repeated on the next norm under it
                stack.append(by_kz[(kz, bez)])
            else:
                parent = heads[stack[-1]][1] if stack else ""
                heads.append((len(heads), kz, bez, tit, parent))
                by_kz[(kz, bez)] = len(heads) - 1
                stack.append(len(heads) - 1)
                events.append(("H", len(heads) - 1))
            # a heading norm that carries text or a designation is a unit too
            if not is_unit:
                continue
        events.append(("U", None))
        for h in stack:
            count[h] += 1
    # what follows each heading in document order
    follows = {}
    for p_, (kind, h) in enumerate(events):
        if kind == "H":
            follows[h] = events[p_ + 1] if p_ + 1 < len(events) else ("END", None)
    prev = None
    for kind, h in events:
        if kind != "H":
            continue
        if prev is not None:
            pkz, kz = heads[prev][1], heads[h][1]
            if len(kz) > len(pkz) and not kz.startswith(pkz):
                u = {"enbez": (heads[h][2] + " " + heads[h][3]).strip()[:120],
                     "anlageCtx": None, "id": -1}
                add("heading-kennzahl", u, "heading {} (kennzahl {}) follows {} [{}] "
                    "(kennzahl {}) but is not numbered under it".format(
                        heads[h][2], kz, heads[prev][2], heads[prev][3][:60], pkz))
        prev = h
    sib = defaultdict(list)
    for i, kz, bez, tit, parent in heads:
        name = (bez + " " + tit).strip()
        rep = bool(re.search(r"weggefallen|aufgehoben|gegenstandslos|^\s*-\s*$",
                             tit or "", re.I)) or bool(P.WEGGEFALLEN.match(tit or "x"))
        u = {"enbez": name[:120], "anlageCtx": None, "id": -1}
        nxt = follows.get(i, ("END", None))
        deeper = nxt[0] == "H" and len(heads[nxt[1]][1]) > len(kz)
        if count[i] == 0 and not rep and nxt[0] != "U" and not deeper:
            cls = "heading-empty-article" if re.match(
                r"^(Art\.?|Artikel|Unterartikel)\s", bez) else "heading-empty"
            add(cls, u, "heading {} [{}] has no unit under it (kennzahl {})".format(
                bez, tit[:80], kz))
        b = re.sub(r"\s+", " ", bez).strip()
        if b and b not in ("-", "–"):
            sib[(parent, b)].append((kz, tit, rep))
    for (parent, b), hs in sib.items():
        if len(hs) > 1:
            u = {"enbez": b, "anlageCtx": None, "id": -1}
            add("heading-dup", u, "{} headings '{}' under one parent: {}".format(
                len(hs), b, "; ".join("[{}]{}".format(t[:50], " (repealed)" if r else "")
                                      for _, t, r in hs)))


# ---------------------------------------------------------------- driver

def check_law(path, slug):
    root = ET.parse(path).getroot()
    if root.find("norm") is None:
        return None
    law = P.parse_file(path, slug, root=root)
    by_doknr = {}
    for n in root.findall("norm")[1:]:
        by_doknr.setdefault(n.get("doknr"), n)
    norm_of = {u["id"]: by_doknr[u["doknr"]] for u in law["units"]}
    bd = root.get("builddate") or ""
    try:
        build = datetime.date(int(bd[:4]), int(bd[4:6]), int(bd[6:8]))
    except ValueError:
        build = datetime.date(2026, 12, 9)
    rows = []
    stats = Counter()

    def add(cls, u, detail, designation=None):
        rows.append({"class": cls, "slug": slug, "jurabk": law["jurabk"],
                     "designation": designation or desig(u),
                     "unit": u.get("id", -1), "detail": re.sub(r"\s+", " ", detail).strip()})

    check_duplicates(law, add)
    check_toc(law, norm_of, add, stats)
    check_numbering(law, add)
    check_empty(law, norm_of, add)
    check_consolidation(law, root, norm_of, add, build, REF_DATE)
    check_gliederung(law, root, add)
    stats["units"] = len(law["units"])
    stats["has_toc"] = int(any(u["type"] == "inhalt" for u in law["units"]))
    # de-duplicate identical rows (a note repeated in head and unit)
    seen, uniq = set(), []
    for r in rows:
        k = (r["class"], r["designation"], r["detail"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq, dict(stats)


def _worker(args):
    path, slug = args
    try:
        return slug, check_law(path, slug), None
    except Exception as e:  # noqa: BLE001
        return slug, None, repr(e)


def main():
    argv = sys.argv[1:]
    sample = "--sample" in argv
    argv = [a for a in argv if a != "--sample"]
    only = set(argv[0].split(",")) if argv else None
    rawdir = os.path.join(P.data_dir(), "raw", "gii")
    files = sorted(f for f in os.listdir(rawdir)
                   if f.endswith(".xml") and f != "gii-toc.xml")
    jobs = [(os.path.join(rawdir, f), f[:-4]) for f in files
            if not only or f[:-4] in only]
    rows, errors, laws = [], {}, 0
    stats = Counter()
    partial = []
    if len(jobs) > 50:
        import multiprocessing as mp
        with mp.Pool(max(1, (os.cpu_count() or 2) - 1)) as pool:
            results = pool.imap_unordered(_worker, jobs, chunksize=8)
            results = list(results)
    else:
        results = [_worker(j) for j in jobs]
    for slug, res, err in results:
        if err:
            errors[slug] = err
            continue
        if res is None:
            continue
        laws += 1
        r, st = res
        rows.extend(r)
        partial.extend(st.pop("toc_partial_laws", []))
        stats.update(st)
    rows.sort(key=lambda r: (r["class"], r["slug"], r["unit"], r["designation"], r["detail"]))
    by = defaultdict(list)
    for r in rows:
        by[r["class"]].append(r)
    if only:
        for r in rows:
            print("\t".join([r["class"], r["slug"], r["designation"], r["detail"][:200]]))
        print(json.dumps({c: len(v) for c, v in sorted(by.items())}, indent=1))
        return
    os.makedirs(RESULTS, exist_ok=True)
    for old in os.listdir(RESULTS):
        if old.startswith("structure-") and old.endswith(".csv") and not old.startswith(
                "structure-sample-"):
            os.remove(os.path.join(RESULTS, old))
    for cls in CLASSES:
        write_csv(os.path.join(RESULTS, "structure-{}.csv".format(cls)), by.get(cls, []),
                  ["slug", "jurabk", "designation", "detail"])
    if sample:
        draw_samples(by)
    write_summary(by, laws, stats, errors, partial)
    print("checked {} laws, {} rows, {} errors".format(laws, len(rows), len(errors)),
          file=sys.stderr)


def write_csv(path, rows, cols):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def sample_ids(cls, n):
    return ["{}-{:03d}".format(cls, i + 1) for i in range(n)]


def draw_samples(by):
    for old in os.listdir(RESULTS):
        if old.startswith("structure-sample-"):
            os.remove(os.path.join(RESULTS, old))
    for cls, rows in by.items():
        if len(rows) <= 10 and CLASSES[cls][1] != "fault":
            continue  # small observation classes are listed in full, not sampled
        if len(rows) <= 10:
            pick = list(rows)
        else:
            rnd = random.Random("{}:{}".format(SEED, cls))
            pick = rnd.sample(rows, min(SAMPLE_N, len(rows)))
        out = []
        for sid, r in zip(sample_ids(cls, len(pick)), pick):
            out.append(dict(r, sample_id=sid))
        write_csv(os.path.join(RESULTS, "structure-sample-{}.csv".format(cls)), out,
                  ["sample_id", "slug", "jurabk", "designation", "detail"])


NOT_EXEC_REASONS = [
    ("already in force when the amending act took effect",
     r"bereits .{0,40}in Kraft getreten|zum Zeitpunkt d(es|\.) Inkrafttretens"),
    ("textual mismatch with the amended text", r"textliche[rn]? Unstimmigkeit|Unbestimmtheit"),
    ("Eingangsformel of a Verordnung cannot be amended later", r"Eingangsformel"),
    ("the law has no official table of contents", r"keine amtliche Inhaltsübersicht"),
    ("the amended provision no longer exists or was renumbered",
     r"nicht (mehr )?vorhanden|aufgeh\.|weggefallen|Umnummerierung|bereits"),
]


def consolidation_breakdown(by):
    """Laws whose documentation says the consolidation is incomplete, by
    stated reason."""
    out = {"laws_change_not_finally_processed": len(
        {r["slug"] for r in by.get("consolidation-incomplete", [])})}
    reasons = Counter()
    laws = defaultdict(set)
    for r in by.get("amendment-not-executable", []):
        for name, rx in NOT_EXEC_REASONS:
            if re.search(rx, r["detail"]):
                break
        else:
            name = "other reason"
        reasons[name] += 1
        laws[name].add(r["slug"])
    out["amendment_not_executable_laws"] = len(
        {r["slug"] for r in by.get("amendment-not-executable", [])})
    out["amendment_not_executable_by_reason"] = {
        k: {"notes": v, "laws": len(laws[k])} for k, v in reasons.most_common()}
    out["laws_with_future_expiry"] = len({r["slug"] for r in by.get("future-expiry", [])})
    out["laws_with_units_not_yet_in_force"] = len(
        {r["slug"] for r in by.get("future-unit", []) + by.get("future-in-force", [])})
    return out


def write_summary(by, laws, stats, errors, partial):
    vpath = os.path.join(RESULTS, "structure-verdicts.json")
    verdicts = {}
    if os.path.exists(vpath):
        with open(vpath, encoding="utf-8") as fh:
            verdicts = json.load(fh)
    classes = {}
    for cls, (group, kind) in CLASSES.items():
        rows = by.get(cls, [])
        ent = {"group": group, "kind": kind, "rows": len(rows),
               "laws": len({r["slug"] for r in rows})}
        sp = os.path.join(RESULTS, "structure-sample-{}.csv".format(cls))
        if os.path.exists(sp):
            with open(sp, encoding="utf-8") as fh:
                srows = list(csv.DictReader(fh))
            ids = [r["sample_id"] for r in srows]
            # a verdict counts only for the row it was given to
            v = []
            for r in srows:
                vd = verdicts.get(r["sample_id"], {})
                same = (vd.get("slug"), vd.get("designation")) == (r["slug"], r["designation"])
                v.append(vd.get("verdict") if same else None)
            judged = [x for x in v if x in ("TP", "FP")]
            ent["sample"] = {"size": len(ids), "judged": len(judged),
                             "TP": v.count("TP"), "FP": v.count("FP")}
            if judged:
                ent["sample"]["precision"] = round(v.count("TP") / len(judged), 3)
        classes[cls] = ent
    summary = {
        "unit": "S, structure (executable checks, not proofs)",
        "reference_date": REF_DATE.isoformat(),
        "generator": "tools/check_structure.py",
        "sample_seed": SEED,
        "verdict_rule": ("TP: the condition the class states holds in the published GII XML, "
                         "checked by reading the source in context. It does not establish that "
                         "the promulgated text (BGBl) has the same defect. Faults need >= 90 % "
                         "precision; observations are counted, not called faults."),
        "laws_checked": laws,
        "parse_errors": errors,
        "units": stats.get("units", 0),
        "laws_with_toc": stats.get("has_toc", 0),
        "tocs_compared": stats.get("toc_compared", 0),
        "tocs_without_unit_entries": stats.get("toc_without_unit_entries", 0),
        "toc_partial": sorted(partial),
        "classes": classes,
        "consolidation": consolidation_breakdown(by),
    }
    with open(os.path.join(RESULTS, "structure-summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


if __name__ == "__main__":
    main()
