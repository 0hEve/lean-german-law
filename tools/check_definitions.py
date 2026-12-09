#!/usr/bin/env python3
"""Definition references and instrument-scope usages (unit D, executable).

Input:  $DELAW_DATA/model/<slug>.json, model/index.json  (tools/parse_gii.py)
        $DELAW_DATA/refs/<slug>.jsonl                     (unit C)
        $DELAW_DATA/defs/<slug>.jsonl                     (tools/find_definitions.py)
Output: $DELAW_DATA/defs/defrefs.jsonl    every definition reference, with
                                          its targets and verdict (input of
                                          tools/generate_definitions_lean.py)
        $DELAW_DATA/defs/usages.jsonl     every "im Sinne dieses Gesetzes" usage
        results/definitions-summary.json  generated counts
        results/definitions-<class>.csv   the rows of each reported class
        results/definitions-extracted.csv every extracted definition (compact)
Usage:  python3 -I tools/check_definitions.py

1. Definition references. "T im Sinne des § X [Abs. Y] [des Z]": a
   citation row of refs/ whose text is preceded by "im Sinne des/der/
   von" (or "i. S. d."), or which continues such a citation ("im Sinne
   des § 1 und des § 3"). One reference is one citation occurrence; its
   target rows are C's rows at that offset. The term T is the noun
   phrase before "im Sinne" (tools/def_text.py np_backward), compared
   through its canonical keys.

   A target row is checked when C resolved it (status resolved or
   satzMissing) to a §, Artikel or Anlage of a law in the model. The
   target *carries a definition of T* when the target law has an
   extracted definition (tools/find_definitions.py) of one of T's keys
   at a unit with the cited key, at a path compatible with the cited
   path (equal, or one inside the other). This is exactly the lookup
   that DeLaw/Definitions.lean states and the kernel checks per law.

   Classes of a reference (first that applies):
     defined          a checked target carries a definition of T
     chainDefined     no target does, but a target uses "T im Sinne des
                      § Y" itself (an onward reference) and following such
                      references ends in a definition
     chainCycle       following onward references returns to a reference
                      already on the path
     chainDeadEnd     onward references end in a target with neither a
                      definition nor a further onward reference
     nonNoun          T is not a noun ("tätig im Sinne des § 5")
     mentioned        T occurs in the target's text (cited part, its
                      list intro, or the unit title) but is not defined
                      there: the reference points at a description
     absentDefTarget  T does not occur in the target's text, and the
                      target defines other terms
     absent           T does not occur in the target's text
     targetMissing    every target is a fault in refs/ already (unit or
                      path missing, repealed): counted by unit C / L, not
                      here
     notChecked       targets out of scope (EU law, treaties, unresolved
                      law names, Anhang) or no term found
2. Instrument-scope usages. "T im Sinne dieses Gesetzes / dieser
   Verordnung / dieses Buches": T must be defined somewhere in the
   instrument (any extracted definition, any scope). Undefined usages
   are rerun at family scope: the instrument, the laws its
   Eingangsformel cites (its enabling laws), and every instrument
   whose Eingangsformel cites the same laws or the instrument itself.
   The family map comes from C's rows in Eingangsformel units.
"""
import collections
import csv
import json
import os
import random
import re
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402
import find_citations as fc  # noqa: E402
from def_text import canon_word, is_noun, np_backward, phrase_words, term_keys  # noqa: E402

KINDS = ("para", "art", "anlage")
MISSING = ("unitMissing", "pathMissing", "repealedTarget")
CHECKABLE = ("resolved", "satzMissing")

PRONOUNS = {"solche", "solcher", "solchen", "solches", "diejenigen", "derjenigen", "jene",
            "jener", "diese", "dieser", "dieses", "derartige", "derartigen"}
IMS = re.compile(r"(?:\b[Ii]m\s+Sinne(?:\s+der\s+Begriffsbestimmung)?|\bi\.\s?S\.)\s*"
                 r"(?:von|vom|des|der|d\.|v\.|nach|gemäß|in)?\s*$")
CONTINUE = re.compile(r"^[\s\wÄÖÜäöüß.\-]{0,70}?(?:,|\bund|\boder|\bsowie|\bbzw\.)\s*"
                      r"(?:(?:des|der|von|vom|in)\s+|im\s+Sinne\s+(?:des|der|von)\s+)?$")
USAGE = re.compile(
    r"\b(?:im\s+Sinne|für\s+die\s+Zwecke)\s+(?P<scope>dieses\s+(?:Gesetzes|Gesetzbuchs|"
    r"Gesetzbuches|Buches|Buchs)|dieser\s+(?:Verordnung|Anordnung))\b")


def data_dir():
    return parse_gii.data_dir()


def compat(p, q):
    """Two paths are compatible when one is the other or lies inside it."""
    return p == "" or q == "" or p == q or p.startswith(q + "/") or q.startswith(p + "/")


def cands_of(term):
    """Candidate keys of a referring term: the keys of the whole phrase
    and of its last noun phrase ("Rechnung an Rechnungsempfänger":
    also "Rechnungsempfänger")."""
    keys = list(term_keys(term))
    ws = phrase_words(term)
    for i in range(len(ws) - 1, 0, -1):
        if ws[i - 1].lower() in ("an", "von", "aus", "des", "der", "für", "zur", "zum", "mit",
                                 "im", "in", "am", "nach", "über", "auf", "bei", "unter",
                                 "eines", "einer", "dem", "den", "vom", "gegen"):
            for k in term_keys(" ".join(ws[i:])):
                if k not in keys:
                    keys.append(k)
            break
    return keys


# ---------------------------------------------------------------- pass 1

def snippet(text, a, b, n=160):
    return re.sub(r"\s+", " ", text[max(0, a - n):min(len(text), b + n)])


def pass1(slug):
    d = data_dir()
    with open(os.path.join(d, "model", slug + ".json"), encoding="utf-8") as fh:
        law = json.load(fh)
    segs = {}
    for s in fc.iter_segments(law):
        if s["note"] is None and s["fieldPath"] != "title" and s["unit"] is not None:
            segs[(s["unit"], s["fieldPath"])] = s
    units = law["units"]
    # ---- definition references
    groups = collections.OrderedDict()
    p = os.path.join(d, "refs", slug + ".jsonl")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                src = r["src"]
                k = (src["unit"], src["fieldPath"])
                if k not in segs:
                    continue
                groups.setdefault((src["unit"], src["fieldPath"], r["offset"]), []).append(r)
    defrefs = []
    byfield = collections.defaultdict(list)
    for (uid, fp, off), rows in groups.items():
        byfield[(uid, fp)].append((off, rows))
    for (uid, fp), chains in byfield.items():
        chains.sort(key=lambda c: c[0])
        text = segs[(uid, fp)]["text"]
        prev = None   # (end offset, term, cands, ims start) of the previous definition reference
        for off, rows in chains:
            before = text[:off]
            m = IMS.search(before[-60:])
            cont = False
            if m:
                ims_start = off - len(before[-60:]) + m.start()
                term, tstart = np_backward(text, ims_start)
                if term and term.lower() in PRONOUNS:
                    # "Beschäftigte solche im Sinne von § 2": the term is the noun before
                    term, _ = np_backward(text, tstart)
            elif prev is not None and CONTINUE.match(text[prev[0]:off]):
                term, ims_start, cont = prev[1], prev[3], True
            else:
                prev = None
                continue
            end = off + max(len(r["text"]) for r in rows)
            u = units[uid]
            cands = cands_of(term) if term else []
            head = phrase_words(term)[-1] if term else ""
            rec = {"id": f"{slug}#{uid}#{fp}#{off}", "slug": slug, "unit": uid,
                   "type": u["type"], "label": u["label"], "anlageCtx": u.get("anlageCtx"),
                   "path": rows[0]["src"]["path"], "fieldPath": fp, "offset": off,
                   "term": term, "cands": cands, "continued": cont,
                   "nonNoun": bool(term) and not is_noun(head),
                   "phrase": text[ims_start:off].strip() if not cont else "",
                   "ctx": snippet(text, ims_start - (len(term) if term else 0), end),
                   "targets": []}
            for r in rows:
                t = r.get("target") or {}
                rec["targets"].append({
                    "status": r.get("status"), "form": r.get("form"),
                    "oos": r.get("outOfScopeClass"), "text": r.get("text"),
                    "slug": slug if r.get("form") in ("relative", "internal") else t.get("slug"),
                    "unitType": t.get("unitType"), "label": t.get("label"),
                    "anlageCtx": t.get("anlageCtx"), "path": t.get("path") or "",
                    "rangeInner": bool(r.get("rangeInner"))})
            defrefs.append(rec)
            prev = (end, term, cands, ims_start)
    # ---- instrument-scope usages
    usages = []
    for (uid, fp), s in segs.items():
        u = units[uid]
        if u.get("repealed") or u["type"] in ("inhalt", "eingangsformel", "schlussformel"):
            continue
        text = s["text"]
        for m in USAGE.finditer(text):
            term, a = np_backward(text, m.start())
            if not term:
                continue
            head = phrase_words(term)[-1]
            usages.append({"slug": slug, "unit": uid, "type": u["type"], "label": u["label"],
                           "anlageCtx": u.get("anlageCtx"), "path": s["path"] and fc.path_str(
                               s["path"]) or "", "fieldPath": fp, "offset": a,
                           "term": term, "cands": cands_of(term),
                           "nonNoun": not is_noun(head), "phrase": m.group(0),
                           "ctx": snippet(text, a, m.end())})
    # ---- Eingangsformel citations (family map)
    enabling = set()
    for (uid, fp, off), rows in groups.items():
        if units[uid]["type"] != "eingangsformel":
            continue
        for r in rows:
            t = r.get("target") or {}
            if r.get("form") == "external" and t.get("slug") and t["slug"] != slug:
                enabling.add(t["slug"])
    for rec in defrefs:
        rec["path"] = rec["path"] or ""
    return slug, defrefs, usages, sorted(enabling), law.get("kind")


# ---------------------------------------------------------------- pass 2

class Index:
    """Unit keys of every law (model/index.json) and every law's
    extracted definitions, keyed as the Lean table is."""

    def __init__(self, d):
        with open(os.path.join(d, "model", "index.json"), encoding="utf-8") as fh:
            self.laws = {l["slug"]: l for l in json.load(fh)["laws"]}
        self.key_units = {}
        for slug, l in self.laws.items():
            ku = collections.defaultdict(list)
            for uid, (typ, label, labels, rep, actx) in enumerate(l["units"]):
                if typ in KINDS:
                    for lab in labels or []:
                        if lab:
                            ku[(actx or "", typ, lab)].append(uid)
            self.key_units[slug] = ku
        self.defs = {}           # slug -> list of def rows
        self.defkeys = {}        # slug -> {(key, term): [paths]}
        self.lawkeys = {}        # slug -> set of term keys
        self.unitdefs = collections.defaultdict(list)   # (slug, uid) -> def rows
        self.key_laws = collections.defaultdict(set)   # term key -> laws defining it
        for slug in self.laws:
            p = os.path.join(d, "defs", slug + ".jsonl")
            rows = []
            if os.path.exists(p):
                with open(p, encoding="utf-8") as fh:
                    rows = [json.loads(x) for x in fh]
            self.defs[slug] = rows
            dk = collections.defaultdict(list)
            lk = set()
            units = self.laws[slug]["units"]
            for r in rows:
                typ, label, labels, rep, actx = units[r["unit"]]
                self.unitdefs[(slug, r["unit"])].append(r)
                for k in r["keys"]:
                    lk.add(k)
                    self.key_laws[k].add(slug)
                if typ not in KINDS:
                    continue
                for lab in labels or []:
                    if not lab:
                        continue
                    for k in r["keys"]:
                        dk[((actx or "", typ, lab), k)].append(r["path"])
            self.defkeys[slug] = dk
            self.lawkeys[slug] = lk

    def target_key(self, rec, t):
        """(target slug, key) as tools/generate_lean.py classify_ref."""
        slug = rec["slug"]
        if t["form"] == "relative":
            l = self.laws[slug]["units"][rec["unit"]]
            labels = [x for x in (l[2] or []) if x]
            if l[0] not in KINDS or not labels:
                return None, None
            return slug, (l[4] or "", l[0], labels[0])
        kind = t["unitType"]
        label = re.sub(r"\s+", "", t["label"] or "")
        if kind not in KINDS or not label:
            return None, None
        tslug = t["slug"]
        if not tslug or tslug not in self.laws:
            return None, None
        if t.get("anlageCtx") is not None:
            ctx = t["anlageCtx"]
        else:
            own = rec["anlageCtx"] or ""
            if t["form"] == "internal" and own and (own, kind, label) in self.key_units[tslug]:
                ctx = own
            else:
                ctx = ""
        return tslug, (ctx, kind, label)

    def defines(self, tslug, key, path, cands):
        """The lookup DeLaw/Definitions.lean states: some definition of
        one of `cands` at a unit with `key`, at a compatible path."""
        dk = self.defkeys.get(tslug, {})
        for c in cands:
            for p in dk.get((key, c), ()):
                if compat(p, path):
                    return True
        return False


def mention_worker(args):
    """For one target law: does each requested (unit ids, path, cands)
    mention a candidate in its text?"""
    tslug, reqs = args
    d = data_dir()
    with open(os.path.join(d, "model", tslug + ".json"), encoding="utf-8") as fh:
        law = json.load(fh)
    by_unit = collections.defaultdict(list)
    for s in fc.iter_segments(law):
        if s["unit"] is None or s["note"] is not None:
            continue
        p = fc.path_str(s["path"]) if s["fieldPath"] != "title" else "#title"
        by_unit[s["unit"]].append((p, s["text"] or ""))
    out = {}
    for rid, uids, path, cands in reqs:
        words = set()
        for uid in uids:
            for p, text in by_unit.get(uid, ()):
                if p == "#title" or compat(p, path):
                    for w in re.findall(r"[\wÄÖÜäöüß]+(?:-[\wÄÖÜäöüß]+)*", text):
                        words.add(canon_word(w))
        heads = {c.split(" ")[-1] for c in cands}
        hit = False
        for h in heads:
            if h in words:
                hit = True
                break
            if len(h) >= 5 and any(len(w) >= 5 and (w.endswith(h) or h.endswith(w))
                                   for w in words):
                hit = True
                break
        out[rid] = hit
    return out


def main():
    d = data_dir()
    t0 = time.time()
    with open(os.path.join(d, "model", "index.json"), encoding="utf-8") as fh:
        slugs = [l["slug"] for l in json.load(fh)["laws"]]
    procs = int(os.environ.get("DELAW_PROCS", "16"))
    defrefs, usages, enabling, kinds = [], [], {}, {}
    with Pool(procs) as pool:
        for slug, dr, us, en, kind in pool.imap_unordered(pass1, slugs, chunksize=8):
            defrefs.extend(dr)
            usages.extend(us)
            enabling[slug] = en
            kinds[slug] = kind
    defrefs.sort(key=lambda r: (r["slug"], r["unit"], r["fieldPath"], r["offset"]))
    usages.sort(key=lambda r: (r["slug"], r["unit"], r["fieldPath"], r["offset"]))
    print(f"pass 1: {len(defrefs)} definition references, {len(usages)} usages, "
          f"{time.time() - t0:.0f} s", file=sys.stderr)
    ix = Index(d)
    print(f"index: {sum(len(v) for v in ix.defs.values())} definitions", file=sys.stderr)

    # ---- definitions stated for named provisions of the same law
    # ("Veräußerungsgewinn im Sinne des Absatzes 1 ist ..." at Abs. 2):
    # entered at the provisions they are stated for as well
    derived = []
    for rec in defrefs:
        for dd in ix.unitdefs.get((rec["slug"], rec["unit"]), ()):
            if dd["fieldPath"] != rec["fieldPath"] or dd["scope"] != "provisions" or \
                    not (0 <= rec["offset"] - dd["offset"] < len(dd["sentence"])) or \
                    not set(dd["keys"]) & set(rec["cands"]):
                continue
            for t in rec["targets"]:
                if t["status"] not in CHECKABLE:
                    continue
                tslug, key = ix.target_key(rec, t)
                if tslug != rec["slug"] or key is None or not ix.key_units[tslug].get(key):
                    continue
                for k in dd["keys"]:
                    ix.defkeys[tslug][(key, k)].append(t["path"])
                derived.append({"slug": tslug, "key": list(key), "path": t["path"],
                                "keys": dd["keys"], "term": dd["term"],
                                "from": site_str(dd), "kind": dd["kind"]})
    ix.derived = derived

    # ---- per target row: checked / defined
    for rec in defrefs:
        for t in rec["targets"]:
            if t["status"] in MISSING:
                t["v"] = "missing"
                continue
            if t["status"] not in CHECKABLE:
                t["v"] = "notChecked"
                continue
            tslug, key = ix.target_key(rec, t)
            if key is None or not ix.key_units.get(tslug, {}).get(key):
                t["v"] = "notChecked"
                continue
            t["tslug"], t["key"] = tslug, list(key)
            if not rec["cands"]:
                t["v"] = "noTerm"
                continue
            t["v"] = "defined" if ix.defines(tslug, key, t["path"], rec["cands"]) else "undefined"

    # ---- onward references at a target: definition references located there
    at_unit = collections.defaultdict(list)
    for rec in defrefs:
        at_unit[(rec["slug"], rec["unit"])].append(rec)
    by_id = {r["id"]: r for r in defrefs}

    def contains_site(rec, t):
        """The target contains the citing text itself ("im Sinne des
        Satzes 1" in the same Absatz): paths cannot tell the sentences
        apart."""
        return t["tslug"] == rec["slug"] and rec["unit"] in ix.key_units[t["tslug"]][
            tuple(t["key"])] and compat(t["path"], rec["path"])

    def onward(rec, t):
        """Definition references located in the target with the same
        term (same full canonical phrase): the target refers onward
        instead of defining."""
        out = []
        if contains_site(rec, t):
            return out
        for uid in ix.key_units[t["tslug"]][tuple(t["key"])]:
            for o in at_unit.get((t["tslug"], uid), ()):
                if o["id"] != rec["id"] and compat(o["path"], t["path"]) and \
                        o["cands"] and o["cands"][0] == rec["cands"][0]:
                    out.append(o)
        return out

    chain_memo = {}

    def chain(rec, stack):
        """Follow onward references from an undefined reference:
        ('chainDefined'|'chainCycle'|'chainDeadEnd'|None, path of ids)."""
        if rec["id"] in chain_memo:
            return chain_memo[rec["id"]]
        best = None
        for t in rec["targets"]:
            if t.get("v") == "defined":
                return "defined", [rec["id"]]
        for t in rec["targets"]:
            if t.get("v") != "undefined":
                continue
            for o in onward(rec, t):
                if len(stack) > 8:
                    res = ("chainDeadEnd", stack)
                elif o["id"] in stack:
                    res = ("chainCycle", stack + [o["id"]])
                else:
                    sub = chain(o, stack + [o["id"]])
                    if sub[0] == "defined":
                        res = ("chainDefined", [rec["id"]] + sub[1])
                    elif sub[0] in ("chainDefined",):
                        res = ("chainDefined", [rec["id"]] + sub[1])
                    elif sub[0] == "chainCycle":
                        res = sub
                    elif sub[0] is None:
                        # the onward reference itself has no onward step
                        res = ("chainDeadEnd", [rec["id"], o["id"]])
                    else:
                        res = ("chainDeadEnd", [rec["id"]] + sub[1])
                rank = {"chainDefined": 0, "chainCycle": 1, "chainDeadEnd": 2}
                if best is None or rank[res[0]] < rank[best[0]]:
                    best = res
        if best is None:
            best = (None, [rec["id"]])
        if len(stack) <= 1:
            chain_memo[rec["id"]] = best
        return best

    # ---- mention test for undefined targets
    reqs = collections.defaultdict(list)
    for rec in defrefs:
        for i, t in enumerate(rec["targets"]):
            if t.get("v") == "undefined":
                uids = ix.key_units[t["tslug"]][tuple(t["key"])]
                reqs[t["tslug"]].append((f"{rec['id']}|{i}", uids, t["path"], rec["cands"]))
    mentions = {}
    with Pool(procs) as pool:
        for out in pool.imap_unordered(mention_worker, list(reqs.items()), chunksize=4):
            mentions.update(out)

    def defined_elsewhere(rec):
        """Where the target law defines T instead: [("sameUnit"|"otherUnit", site)]."""
        out = []
        for t in rec["targets"]:
            if t.get("v") != "undefined":
                continue
            tslug, key = t["tslug"], tuple(t["key"])
            tunits = set(ix.key_units[tslug][key])
            for d in ix.defs[tslug]:
                if set(d["keys"]) & set(rec["cands"]):
                    where = "sameUnit" if d["unit"] in tunits else "otherUnit"
                    e = (where, f"{tslug}:{site_str(d)}")
                    if e not in out:
                        out.append(e)
        out.sort()
        return out[:6]

    # ---- classify references
    counts = collections.Counter()
    for rec in defrefs:
        vs = [t.get("v") for t in rec["targets"]]
        if "defined" in vs:
            cls = "defined"
        elif "undefined" in vs:
            ch = chain(rec, [rec["id"]])
            if ch[0] in ("chainDefined", "chainCycle", "chainDeadEnd"):
                cls = ch[0]
                rec["chain"] = ch[1]
            elif all(contains_site(rec, t) for t in rec["targets"] if t.get("v") == "undefined"):
                cls = "selfTarget"
            elif rec["nonNoun"]:
                cls = "nonNoun"
            else:
                ment = any(mentions.get(f"{rec['id']}|{i}") for i, t in
                           enumerate(rec["targets"]) if t.get("v") == "undefined")
                elsewhere = defined_elsewhere(rec)
                if elsewhere:
                    rec["definedAt"] = elsewhere
                if ment:
                    cls = "mentioned"
                elif any(e[0] == "sameUnit" for e in elsewhere):
                    cls = "wrongPath"
                else:
                    other = any(ix.unitdefs.get((t["tslug"], uid)) for t in rec["targets"]
                                if t.get("v") == "undefined"
                                for uid in ix.key_units[t["tslug"]][tuple(t["key"])]
                                if any(compat(dd["path"], t["path"]) for dd in
                                       ix.unitdefs.get((t["tslug"], uid), ())))
                    cls = "absentDefTarget" if other else "absent"
        elif "missing" in vs:
            cls = "targetMissing"
        else:
            cls = "notChecked"
        rec["class"] = cls
        counts[cls] += 1

    # ---- instrument-scope usages: local and family scope
    regs = collections.defaultdict(set)
    for s, en in enabling.items():
        for a in en:
            if a in ix.laws:
                regs[a].add(s)

    def family(s):
        fam = {s} | regs.get(s, set())
        for a in enabling.get(s, []):
            if a in ix.laws:
                fam |= {a} | regs.get(a, set())
        return fam

    ucounts = collections.Counter()
    for u in usages:
        if not u["cands"]:
            u["class"] = "noTerm"
        elif set(u["cands"]) & ix.lawkeys[u["slug"]]:
            u["class"] = "definedLocal"
        else:
            fam = family(u["slug"])
            hit = sorted(s for s in fam if s != u["slug"] and set(u["cands"]) & ix.lawkeys[s])
            if hit:
                u["class"] = "definedFamily"
                u["definedIn"] = hit[:5]
            else:
                elsewhere = sorted(set().union(*(ix.key_laws.get(c, set()) for c in u["cands"])))
                u["class"] = ("undefinedNonNoun" if u["nonNoun"] else
                              "undefinedElsewhere" if elsewhere else "undefinedNowhere")
                u["definedIn"] = elsewhere[:5]
                u["family"] = len(fam)
        ucounts[u["class"]] += 1

    # ---- write intermediate files
    with open(os.path.join(d, "defs", "defrefs.jsonl"), "w", encoding="utf-8") as fh:
        for r in defrefs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(d, "defs", "usages.jsonl"), "w", encoding="utf-8") as fh:
        for r in usages:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(d, "defs", "derived.jsonl"), "w", encoding="utf-8") as fh:
        for r in derived:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(d, "defs", "families.json"), "w", encoding="utf-8") as fh:
        json.dump({"enabling": enabling}, fh, ensure_ascii=False)

    # ---- results
    res = os.path.join(ROOT, "results")
    write_results(res, ix, defrefs, usages, counts, ucounts, enabling, kinds, regs, t0)


REF_CLASSES = ("selfTarget", "wrongPath", "absentDefTarget", "absent", "mentioned", "chainCycle", "chainDeadEnd",
               "chainDefined", "nonNoun")
USAGE_CLASSES = ("undefinedElsewhere", "undefinedNowhere", "undefinedNonNoun", "definedFamily")


def tgt_str(t):
    if t.get("key"):
        ctx, kind, label = t["key"]
        s = f"{t['tslug']}:{(ctx + '|') if ctx else ''}{kind}:{label}"
        return s + (("/" + t["path"]) if t["path"] else "")
    return f"{t.get('slug') or '?'}:{t.get('unitType')}:{t.get('label')}"


def site_str(r):
    ctx = r.get("anlageCtx") or ""
    s = (ctx + "|" if ctx else "") + f"{r['type']}:{r['label']}"
    return s + ("/" + r["path"] if r["path"] else "")


def write_results(res, ix, defrefs, usages, counts, ucounts, enabling, kinds, regs, t0):
    os.makedirs(res, exist_ok=True)
    cols = ["id", "law", "site", "term", "cands", "targets", "verdicts", "chain", "definedAt",
            "context"]
    for cls in REF_CLASSES:
        with open(os.path.join(res, f"definitions-{cls}.csv"), "w", newline="",
                  encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            for r in defrefs:
                if r["class"] != cls:
                    continue
                w.writerow([r["id"], r["slug"], site_str(r), r["term"], ";".join(r["cands"]),
                            " ; ".join(tgt_str(t) for t in r["targets"]),
                            ";".join(t.get("v", "") for t in r["targets"]),
                            " > ".join(r.get("chain", [])),
                            " ; ".join(f"{a}:{b}" for a, b in r.get("definedAt", [])), r["ctx"]])
    ucols = ["law", "kind", "site", "term", "cands", "phrase", "familySize", "definedIn",
             "context"]
    for cls in USAGE_CLASSES:
        with open(os.path.join(res, f"definitions-usage-{cls}.csv"), "w", newline="",
                  encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(ucols)
            for u in usages:
                if u["class"] != cls:
                    continue
                w.writerow([u["slug"], kinds.get(u["slug"]), site_str(u), u["term"],
                            ";".join(u["cands"]), u["phrase"], u.get("family", ""),
                            ";".join(u.get("definedIn", [])), u["ctx"]])
    with open(os.path.join(res, "definitions-extracted.csv"), "w", newline="",
              encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["law", "site", "term", "keys", "kind", "scope", "scopeText"])
        for slug in sorted(ix.defs):
            for r in ix.defs[slug]:
                w.writerow([slug, site_str(r), r["term"], ";".join(r["keys"]), r["kind"],
                            r["scope"], r["scopeText"]])
    # target rows (the Lean list's rows)
    trow = collections.Counter()
    for r in defrefs:
        for t in r["targets"]:
            trow[t.get("v")] += 1
    ndefs = sum(len(v) for v in ix.defs.values())
    kind_c = collections.Counter(r["kind"] for v in ix.defs.values() for r in v)
    scope_c = collections.Counter(r["scope"] for v in ix.defs.values() for r in v)
    fam_mapped = sum(1 for s, en in enabling.items() if any(a in ix.laws for a in en))
    summ = {
        "generatedBy": "tools/check_definitions.py (executable; the Lean lookup is "
                       "tools/generate_definitions_lean.py)",
        "laws": len(ix.laws),
        "definitions": {"total": ndefs,
                        "enteredAtProvisionsStatedFor": len(ix.derived),
                        "laws": sum(1 for v in ix.defs.values() if v),
                        "byKind": dict(sorted(kind_c.items())),
                        "byScope": dict(sorted(scope_c.items()))},
        "definitionReferences": {
            "total": len(defrefs),
            "continued": sum(1 for r in defrefs if r["continued"]),
            "byClass": dict(sorted(counts.items())),
            "targetRows": dict(sorted(trow.items())),
            "chainLengths": dict(sorted(collections.Counter(
                len(r.get("chain", [])) for r in defrefs if r.get("chain")).items())),
        },
        "instrumentScopeUsages": {
            "total": len(usages),
            "byClass": dict(sorted(ucounts.items())),
            "undefinedLocal": sum(v for k, v in ucounts.items()
                                  if k.startswith("undefined") or k == "definedFamily"),
            "undefinedFamily": sum(v for k, v in ucounts.items() if k.startswith("undefined")),
        },
        "familyMap": {
            "instruments": len(enabling),
            "withEnablingLaw": fam_mapped,
            "byKindWithEnablingLaw": dict(collections.Counter(
                kinds.get(s) for s, en in enabling.items() if any(a in ix.laws for a in en))),
            "lawsWithRegulations": sum(1 for a in regs if regs[a]),
        },
        "seconds": round(time.time() - t0, 1),
    }
    vp = os.path.join(res, "definitions-verdicts.json")
    if os.path.exists(vp):
        with open(vp, encoding="utf-8") as fh:
            ver = json.load(fh)
        summ["precision"] = {k: v.get("summary") for k, v in ver.items()
                             if isinstance(v, dict) and v.get("summary")}
    with open(os.path.join(res, "definitions-summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
