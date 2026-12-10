#!/usr/bin/env python3
"""Compare the two official consolidations: GII and NeuRIS.

The German analogue of the Canadian English/French divergence check:
both portals publish the consolidated federal law; this lists where
they differ, instrument by instrument and unit by unit.

Input:  $DELAW_DATA/model/<slug>.json (tools/parse_gii.py); if the GII
        model is not built yet, the raw GII XML is parsed on the fly
        with the same code. $DELAW_DATA/raw/gii/<slug>.xml (headers).
        $DELAW_DATA/model-neuris/<key>.json (tools/parse_neuris.py)
Output (results/, all generated):
  neuris-matching.csv        one row per matched pair, with method
  neuris-unmatched.csv       instruments in one source only
  neuris-stand.csv           matched pairs whose Stand differs
  neuris-law-title.csv       matched pairs whose long title differs
  neuris-unit-presence.csv   units (§, Art, Anlage, ...) in one source only
  neuris-repealed.csv        units repealed in one source, not the other
  neuris-unit-title.csv      unit headings that differ
  neuris-absatz.csv          Absatz numbering that differs
  neuris-gliederung.csv      Nummer/Buchstabe paths that differ
  neuris-text.csv            unit text that differs (whitespace ignored)
  neuris-sample-<class>.csv  rows to read by hand: every candidate row if
                             there are at most 40, else 20 drawn with a fixed
                             seed; plus 20 seeded benign rows
  neuris-summary.json        counts per class and category

Instrument matching, in this order, each step on what is left and
only where the key is unique on both sides:
  jurabk        GII <jurabk> == NeuRIS risAbbreviation
  fundstelle    same gazette, year and page/number, same date
  title+date    same long title (normalised), same Ausfertigung date
  amtabk+date   same official abbreviation, same date

Unit identity: (Anlage context, type, label). Ranges ("§§ 3 bis 6")
are expanded to their labels (parse_gii.expand_labels). Undesignated
units are not compared. The k-th occurrence of a key in one source is
compared with the k-th occurrence in the other.

Every row has a category. Benign categories explain the difference
without a content divergence; "candidate" rows are the ones left:
  gii-model-gap        the unit is in the raw GII XML, but the GII model
                       lost it (parse_gii.py skips a <norm> that has both
                       a gliederungseinheit and an enbez)
  stand-differs        the two Stand notes differ, so the consolidations
                       are of different dates
  anlage               inside or about an Anlage / Anhang
  designation          same unit, designation spelled differently
                       ("Schlußformel"/"Schlussformel", range vs. list)
  repealed-placeholder unit present in one source only, and repealed there
  inside-other-work    (unmatched) GII consolidates a law that NeuRIS keeps
                       inside the act that enacted it: same gazette page,
                       and the GII long title heads a NeuRIS container
                       with text. (NeuRIS VkENOG prints only the heading
                       "Art 1 Gesetz zur Errichtung eines Fonds ..." with
                       no text: that is not containment.)
  same-title-other-date (unmatched, not benign) the other source has an
                       instrument with the same title but another date:
                       often a sibling in a series of identically named
                       Bekanntmachungen, sometimes another edition
  punctuation          text equal after removing everything but letters
                       and digits
  order                the same words in a different order (a list placed
                       before or after the clause that closes it), or the
                       letters-and-digits diff consists only of moved text
  toc                  text of an Inhaltsübersicht (navigation, not law)
  candidate            none of the above: a content divergence candidate

Usage: python3 -I tools/compare_neuris.py [--out results] [--seed N]
"""
import argparse
import csv
import difflib
import html
import json
import os
import random
import re
import sys
import time
import unicodedata
from collections import Counter, OrderedDict, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_gii  # noqa: E402
from parse_gii import expand_labels, norm_label, unit_type  # noqa: E402

SEED = 20261209
SAMPLE_N = 20
CLASSES = ["unmatched", "stand", "law-title", "unit-presence", "repealed",
           "unit-title", "absatz", "gliederung", "text"]
BENIGN = {"gii-model-gap", "stand-differs", "anlage", "designation",
          "repealed-placeholder", "punctuation", "order", "toc", "inside-other-work"}


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


# ---------- normalisation ----------

def nfc(s):
    return unicodedata.normalize("NFC", s or "")


def ws(s):
    return re.sub(r"\s+", " ", nfc(s).replace(" ", " ")).strip()


def fold(s):
    """For abbreviations and titles: casefold, unify dashes and quotes,
    drop spaces."""
    s = ws(s).casefold()
    s = re.sub(r"[‐-―−]", "-", s)
    s = re.sub(r"[“”„‟\"«»]", '"', s)
    s = re.sub(r"[‘’‚‛']", "'", s)
    return re.sub(r"\s+", "", s)


def alnum(s):
    return re.sub(r"[^0-9a-zäöüß]", "", nfc(s).casefold())


def desig_norm(enbez):
    e = ws(enbez).replace("ß", "ss")
    e = re.sub(r"^\(X+\)\s*", "", e)
    return re.sub(r"[\s.]", "", e.casefold())


def anlage_norm(ctx):
    if not ctx:
        return ""
    # parse_gii gives numbering that restarts per Abschnitt (VerkFinG)
    # or per Anhang (LwAltschV) an "Abschnitt N" / "Anhang N" context
    # where numbers would collide; the NeuRIS model has no such context
    # and tells repeated designations apart by document order (the
    # occurrence counter in keyed_units), so drop it for the match.
    if ctx.startswith(("Abschnitt", "Anhang")):
        return ""
    return desig_norm(re.sub(r"^Anl\.?\s", "Anlage ", ctx))


DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")


def latest_date(texts):
    best = ""
    for t in texts:
        for d, m, y in DATE_RE.findall(t):
            best = max(best, f"{y}-{int(m):02d}-{int(d):02d}")
    return best


# ---------- loading ----------

GII_HEAD = {
    "jurabk": re.compile(r"<jurabk>(.*?)</jurabk>", re.S),
    "amtabk": re.compile(r"<amtabk>(.*?)</amtabk>", re.S),
    "date": re.compile(r"<ausfertigung-datum[^>]*>(.*?)</ausfertigung-datum>", re.S),
    "periodikum": re.compile(r"<periodikum>(.*?)</periodikum>", re.S),
    "zitstelle": re.compile(r"<zitstelle>(.*?)</zitstelle>", re.S),
    "langue": re.compile(r"<langue>(.*?)</langue>", re.S),
}


def strip_tags(s):
    return ws(re.sub(r"<[^>]+>", " ", s or ""))


def gii_headers(rawdir):
    """slug -> header fields, read from the first <norm> of each raw file."""
    out = {}
    for f in sorted(os.listdir(rawdir)):
        if not f.endswith(".xml") or f == "gii-toc.xml":
            continue
        with open(os.path.join(rawdir, f), encoding="utf-8", errors="replace") as fh:
            head = fh.read(20000)
        i = head.find("</norm>")
        head = head[:i if i > 0 else len(head)]
        h = {k: strip_tags(m.group(1)) if (m := r.search(head)) else "" for k, r in GII_HEAD.items()}
        b = re.search(r'builddate="(\d{8})', head)
        h["builddate"] = b.group(1) if b else ""
        out[f[:-4]] = h
    return out


def gii_raw_designations(path):
    """Counter of normalised (type, label) over every designation in a raw
    GII file (<enbez>, and <gliederungsbez> that is a designation)."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        s = fh.read()
    out = Counter()
    for e in re.findall(r"<enbez>(.*?)</enbez>", s, re.S):
        e = strip_tags(e)
        out.update((x[1], x[2]) for x in unit_keys_for(e, None, "", e)[0])
    return out


class GiiSource:
    def __init__(self, d):
        self.raw = os.path.join(d, "raw", "gii")
        self.model = os.path.join(d, "model")
        self.use_model = os.path.exists(os.path.join(self.model, "index.json"))

    def law(self, slug):
        p = os.path.join(self.model, slug + ".json")
        if self.use_model and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        return parse_gii.parse_file(os.path.join(self.raw, slug + ".xml"), slug)


def gii_model_info(gsrc):
    """Which GII model the numbers come from (the shared model/ is rebuilt
    by other units; rerun this script after a rebuild)."""
    p = os.path.join(gsrc.model, "index.json")
    if not gsrc.use_model:
        return {"source": "raw GII XML parsed with tools/parse_gii.py"}
    st = os.stat(p)
    return {"source": "$DELAW_DATA/model", "indexJsonMtime":
            time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(st.st_mtime)),
            "indexJsonBytes": st.st_size}


def load_neuris(d):
    """Every work of the NeuRIS listing (metadata from listing.json), with
    the parsed model's fields added where the text was downloaded."""
    md = os.path.join(d, "model-neuris")
    with open(os.path.join(md, "index.json"), encoding="utf-8") as f:
        parsed = {x["key"]: x for x in json.load(f)["laws"]}
    with open(os.path.join(d, "raw", "neuris", "listing.json"), encoding="utf-8") as f:
        listing = json.load(f)
    out = {}
    for it in listing["items"]:
        work = it["exampleOfWork"]["legislationIdentifier"]
        key = re.sub(r"^eli/bund/", "", work).replace("/", "_")
        p = parsed.get(key)
        out[key] = {
            "key": key, "eli": work, "expression": it["legislationIdentifier"],
            "title": it.get("name") or "", "abbreviation": it.get("abbreviation") or "",
            "date": it["exampleOfWork"].get("legislationDate"),
            "jurabk": p["jurabk"] if p else None,
            "amtabk": p["amtabk"] if p else None,
            "parsed": bool(p) and not p.get("missingFiles"),
            "missingFiles": p.get("missingFiles") if p else None,
        }
    return md, out, listing


def neuris_law(md, key):
    with open(os.path.join(md, key + ".json"), encoding="utf-8") as f:
        return json.load(f)


# ---------- instrument matching ----------

GAZ = [(r"^BGBl\.?\s*I$", "bgbl-1"), (r"^BGBl\.?\s*II$", "bgbl-2"),
       (r"^BAnz\.?\s*AT$", "banz-at"), (r"^BAnz\.?$", "banz"), (r"^BGBl\.?$", "bgbl")]


def gii_fundkey(h):
    per = ws(h["periodikum"])
    zit = ws(h["zitstelle"])
    gaz = None
    for rx, g in GAZ:
        if re.match(rx, per):
            gaz = g
    if not gaz:
        return None
    if gaz == "banz" and zit.startswith("AT"):
        gaz = "banz-at"
    m = re.match(r"^(\d{4})\s*,\s*(?:Nr\.?\s*(\d+)\s*,?\s*)?(\d+)?", zit)
    if gaz == "banz-at":
        m2 = re.search(r"(\d{2})\.(\d{2})\.(\d{4})\s*(V\d+|B\d+)", zit)
        if m2:
            return (gaz, m2.group(3), f"{m2.group(2)}{m2.group(1)}{m2.group(4).lower()}")
        return None
    if not m:
        return None
    year, nr, page = m.group(1), m.group(2), m.group(3)
    if nr:
        return (gaz, year, f"{nr}-{page}" if page else nr)
    return (gaz, year, f"s{page}" if page else "")


def neuris_fundkey(eli):
    p = eli.split("/")
    if len(p) < 5:
        return None
    return (p[2], p[3], p[4].lower())


def match_instruments(gh, nidx, skip_jurabk=False):
    pairs = []  # (slug, key, method)
    g_left = set(gh)
    n_left = set(nidx)

    def run(method, gkey, nkey):
        gm, nm = defaultdict(list), defaultdict(list)
        for s in g_left:
            k = gkey(s)
            if k:
                gm[k].append(s)
        for n in n_left:
            k = nkey(n)
            if k:
                nm[k].append(n)
        for k, gs in gm.items():
            ns = nm.get(k)
            if ns and len(gs) == 1 and len(ns) == 1:
                pairs.append((gs[0], ns[0], method))
                g_left.discard(gs[0])
                n_left.discard(ns[0])

    if not skip_jurabk:
        run("jurabk", lambda s: fold(gh[s]["jurabk"]),
            lambda n: fold(nidx[n]["jurabk"]) if nidx[n]["jurabk"] else None)
    run("fundstelle+date",
        lambda s: (gii_fundkey(gh[s]), gh[s]["date"]) if gii_fundkey(gh[s]) else None,
        lambda n: (neuris_fundkey(nidx[n]["eli"]), nidx[n]["date"]))
    run("title+date", lambda s: (fold(gh[s]["langue"]), gh[s]["date"]),
        lambda n: (fold(nidx[n]["title"]), nidx[n]["date"]))
    # NeuRIS "abbreviation" is the official abbreviation, else the RIS one
    run("abbreviation+date",
        lambda s: (fold(gh[s]["amtabk"]), gh[s]["date"]) if gh[s]["amtabk"] else None,
        lambda n: (fold(nidx[n]["abbreviation"]), nidx[n]["date"]) if nidx[n]["abbreviation"] else None)
    run("abbreviation=jurabk+date",
        lambda s: (fold(gh[s]["jurabk"]), gh[s]["date"]) if gh[s]["jurabk"] else None,
        lambda n: (fold(nidx[n]["abbreviation"]), nidx[n]["date"]) if nidx[n]["abbreviation"] else None)
    return pairs, g_left, n_left


def validate_fallbacks(gh, nidx, pairs):
    """Re-match the works matched by jurabk, without jurabk, and count how
    often each fallback method picks the same GII law."""
    ref = {k: s for s, k, m in pairs if m == "jurabk"}
    sub = {k: nidx[k] for k in ref}
    alt, _, _ = match_instruments(gh, sub, skip_jurabk=True)
    out = defaultdict(Counter)
    for s, k, m in alt:
        out[m]["same" if ref[k] == s else "different"] += 1
    for k in ref:
        if k not in {x[1] for x in alt}:
            out["none"]["unmatched"] += 1
    return {m: dict(c) for m, c in out.items()}


# ---------- unit keys and comparison ----------

TOC_NAMES = {"inhaltsübersicht", "inhaltsverzeichnis", "übersicht", "gliederung",
             "inhalt"}


def unit_keys_for(enbez, anlage_ctx, label, raw_enbez):
    """-> (keys, is_range). Key = (anlage, type, label)."""
    e = ws(enbez).replace("ß", "ss")
    t = unit_type(e)
    a = anlage_norm(anlage_ctx)
    if t in ("para", "art", "anlage"):
        labs = expand_labels(e)
        labs = [ws(x) for x in labs]
        return [(a, t, x) for x in labs if x], len(labs) > 1
    dn = desig_norm(e)
    if not dn or re.fullmatch(r"x+", dn):
        # "XXXX" alone is GII's placeholder for an undesignated text
        return [], False
    if dn in TOC_NAMES:
        return [(a, "inhalt", "toc")], False
    return [(a, t, dn)], False


def keyed_units(law):
    out = OrderedDict()
    seen = Counter()
    for u in law["units"]:
        ks, rng = unit_keys_for(u["enbez"], u["anlageCtx"], u["label"], u["enbez"])
        for k in ks:
            seen[k] += 1
            out[k + (seen[k],)] = (u, rng)
    return out


def item_paths(absaetze):
    paths = []

    def level(lab):
        if re.fullmatch(r"[IVXLC]+", lab):
            return "rom"
        lab = lab.casefold()
        if re.fullmatch(r"\d+[a-z]?", lab):
            return "nr"
        if re.fullmatch(r"[a-zäöü]", lab):
            return "bst"
        if re.fullmatch(r"([a-zäöü])\1", lab):
            return "dbst"
        if re.fullmatch(r"([a-zäöü])\1\1", lab):
            return "tbst"
        return None

    def walk(items, base):
        for it in items:
            lv = level(it["label"])
            if lv is None:
                walk(it["items"], base)
                continue
            p = f"{base}/{lv}:{it['label']}" if base else f"{lv}:{it['label']}"
            paths.append(p)
            walk(it["items"], p)
    cur = ""
    for a in absaetze:
        # an unnumbered paragraph after a numbered one continues that
        # Absatz (the GII model merges such paragraphs; NeuRIS often puts
        # the list of "(2) ... :" in a paragraph of its own)
        if a["label"]:
            cur = f"abs:{a['label']}"
        walk(a["items"], cur)
    return paths


def abs_seq(absaetze):
    """Absatz numbers in order; "(2) bis (4)" counts as 2, 3, 4."""
    out = []
    for a in absaetze:
        out.extend(a.get("labels") or ([a["label"]] if a["label"] else []))
    return out


def canon_text(absaetze):
    parts = []

    def walk(items):
        for it in items:
            parts.append(it["label"] + "|" + it["text"])
            walk(it["items"])
    for a in absaetze:
        parts.append(("(" + a["label"] + ") " if a["label"] else "") + a["text"])
        walk(a["items"])
    # " … " marks where a nested list was cut out of a text; where the
    # list sits (inside the sentence or after it) is markup, not content
    return ws(" ".join(parts).replace(" … ", " ").replace("…", " "))


def tokens(s):
    return Counter(re.findall(r"\w+", nfc(s).casefold()))


def alnum_ops(a, b):
    """Non-equal opcodes between the letters-and-digits-only forms of two
    texts (immune to spacing and to GII's glued table cells)."""
    x, y = alnum(a), alnum(b)
    sm = difflib.SequenceMatcher(None, x, y, autojunk=len(x) > 20000)
    return x, y, [o for o in sm.get_opcodes() if o[0] != "equal"]


def text_kind(x, y, ops):
    """What an alnum-level difference consists of."""
    if not ops:
        return "none"
    dels = "".join(x[o[1]:o[2]] for o in ops if o[0] in ("delete", "replace"))
    ins = "".join(y[o[3]:o[4]] for o in ops if o[0] in ("insert", "replace"))
    if all(o[0] in ("delete", "insert") for o in ops) and Counter(dels) == Counter(ins):
        return "moved"
    if not ins and dels.isdigit():
        return "digits-missing-in-neuris"
    if not dels and ins.isdigit():
        return "digits-missing-in-gii"
    if not ins:
        return "text-missing-in-neuris"
    if not dels:
        return "text-missing-in-gii"
    return "changed"


def diff_snippet(a, b, width=60):
    """First differing region of a and b (common prefix and suffix
    removed), with context. Linear time, unlike difflib on long tables."""
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    j = 0
    while j < len(a) - i and j < len(b) - i and a[-1 - j] == b[-1 - j]:
        j += 1
    ea, eb = len(a) - j, len(b) - j
    sa = a[max(0, i - width):min(ea, i + 160) + width]
    sb = b[max(0, i - width):min(eb, i + 160) + width]
    return f"GII: …{sa}… | NeuRIS: …{sb}…", (ea - i, eb - i)


def unit_name(k):
    a, t, lab, occ = k
    pre = {"para": "§ ", "art": "Art. ", "anlage": "Anlage "}.get(t, "")
    s = pre + lab if pre else lab
    if a:
        s = f"[{a}] " + s
    if occ > 1:
        s += f" (#{occ})"
    return s


def norm_title(t):
    return ws(t or "")


def stand_sets(gstand, nstand):
    def t(x):
        return ws(html.unescape(x["text"]))
    g = sorted(t(x) for x in gstand if x["typ"] != "Hinweis")
    n = sorted(t(x) for x in nstand if x["typ"] == "Stand")
    gh = sorted(t(x) for x in gstand if x["typ"] == "Hinweis")
    nh = sorted(t(x) for x in nstand if x["typ"] == "Dok")
    return g, n, gh, nh


ANLAGE_PREFIX = r"^(anhang|anlage|anl|muster|tabelle)"


_HEADS = {}


def host_headings(md, key):
    """Letters and digits of every container heading of a NeuRIS law that
    holds at least one unit with text."""
    if key not in _HEADS:
        law = neuris_law(md, key)
        _HEADS[key] = [alnum(c) for u in law["units"] if canon_text(u["absaetze"])
                       for c in u["ctx"]]
    return _HEADS[key]


def compare_pair(slug, key, g, n, gii_raw_path, stand_same, rows):
    gk, nk = keyed_units(g), keyed_units(n)
    base = {"gii": slug, "neuris": key, "standSame": stand_same}
    raw_desig = model_desig = None

    def add(cls, cat, unit, gv, nv, detail=""):
        rows[cls].append(dict(base, cls=cls, category=cat, unit=unit,
                              giiValue=gv, neurisValue=nv, detail=detail))

    def common_cat(k):
        if not stand_same:
            return "stand-differs"
        if k[1] == "inhalt":
            return "toc"
        if (re.match(ANLAGE_PREFIX, k[0]) or k[1] == "anlage"
                or re.match(ANLAGE_PREFIX, k[2])):
            return "anlage"
        return None

    # presence
    g_desig = {(k[0], k[1], k[2]) for k in gk}
    n_desig = {(k[0], k[1], k[2]) for k in nk}
    for side, mine, other, other_desig in (("gii", gk, nk, n_desig), ("neuris", nk, gk, g_desig)):
        for k, (u, rng) in mine.items():
            if k in other:
                continue
            cat = None
            if side == "neuris":
                if raw_desig is None:
                    raw_desig = gii_raw_designations(gii_raw_path)
                    model_desig = Counter((x[1], x[2]) for x in gk)
                # the raw GII file has more units with this designation
                # than the GII model: the model lost one
                if raw_desig[(k[1], k[2])] > model_desig[(k[1], k[2])]:
                    cat = "gii-model-gap"
            cat = cat or common_cat(k)
            if not cat:
                same_unit_other_spelling = any(
                    alnum(x[2]) == alnum(k[2]) and x[0] == k[0] for x in other_desig) or (
                    k[1] in ("other", "schlussformel", "eingangsformel", "praeambel", "inhalt")
                    and any(alnum(x[2]) == alnum(k[2]) for x in other_desig))
                if (k[0], k[1], k[2]) in other_desig and k[3] > 1:
                    cat = "designation"  # duplicate count differs
                elif same_unit_other_spelling or rng:
                    cat = "designation"
                elif u["repealed"]:
                    cat = "repealed-placeholder"
                else:
                    cat = "candidate"
            add("unit-presence", cat, unit_name(k),
                u["enbez"] if side == "gii" else "", u["enbez"] if side == "neuris" else "",
                f"only in {side}; title={u['title']!r}; repealed={u['repealed']}")
    # attributes of units in both
    for k, (gu, _) in gk.items():
        if k not in nk:
            continue
        nu = nk[k][0]
        cc = common_cat(k)
        empty = (not gu["title"] and not nu["title"] and not canon_text(gu["absaetze"])
                 and not canon_text(nu["absaetze"]))
        if gu["repealed"] != nu["repealed"] and not empty:
            add("repealed", cc or "candidate", unit_name(k),
                f"repealed={gu['repealed']} title={gu['title']!r}",
                f"repealed={nu['repealed']} title={nu['title']!r}",
                f"GII text: {canon_text(gu['absaetze'])[:120]} | NeuRIS text: {canon_text(nu['absaetze'])[:120]}")
        if gu["repealed"] and nu["repealed"]:
            continue
        gt, nt = norm_title(gu["title"]), norm_title(nu["title"])
        if gt != nt:
            cat = cc or ("punctuation" if alnum(gt) == alnum(nt) else "candidate")
            add("unit-title", cat, unit_name(k), gt, nt)
        ga, na = abs_seq(gu["absaetze"]), abs_seq(nu["absaetze"])
        if ga != na:
            add("absatz", cc or "candidate", unit_name(k), " ".join(ga), " ".join(na))
        gp, np_ = item_paths(gu["absaetze"]), item_paths(nu["absaetze"])
        if gp != np_ and ga == na:
            only_g = [p for p in gp if p not in set(np_)]
            only_n = [p for p in np_ if p not in set(gp)]
            add("gliederung", cc or "candidate", unit_name(k),
                " ".join(only_g[:12]), " ".join(only_n[:12]),
                f"paths GII={len(gp)} NeuRIS={len(np_)}" + ("" if only_g or only_n else "; same set, different order or duplicates"))
        gtx, ntx = canon_text(gu["absaetze"]), canon_text(nu["absaetze"])
        if re.sub(r"\s", "", gtx) != re.sub(r"\s", "", ntx):
            cat = cc or ("punctuation" if alnum(gtx) == alnum(ntx) else
                         "order" if tokens(gtx) == tokens(ntx) else None)
            kind = ""
            if cat in (None, "stand-differs"):
                x, y, ops = alnum_ops(gtx, ntx)
                kind = text_kind(x, y, ops)
                if cat is None:
                    cat = "order" if kind == "moved" else "candidate"
                kind = "kind=" + kind + "; alnum diff: " + "; ".join(
                    f"GII {x[o[1]:o[2]][:40]!r} NeuRIS {y[o[3]:o[4]][:40]!r} after {x[max(0, o[1] - 20):o[1]]!r}"
                    for o in ops[:4]) + " | "
            snip, nops = diff_snippet(gtx, ntx)
            add("text", cat, unit_name(k), f"{len(gtx)} chars", f"{len(ntx)} chars",
                (kind + f"differing region GII {nops[0]} / NeuRIS {nops[1]} chars; {snip}")[:900])
    return len(gk), len(nk)


# ---------- sampling ----------

def sample_rows(rows, seed, n=SAMPLE_N, census=40):
    """Candidate rows: all of them if there are at most `census`, else a
    seeded sample of n. Benign rows: a seeded sample of n (or all)."""
    rng = random.Random(seed)
    cand = [r for r in rows if r["category"] == "candidate"]
    ben = [r for r in rows if r["category"] != "candidate"]
    pick = cand if len(cand) <= census else rng.sample(cand, n)
    return pick + rng.sample(ben, min(n, len(ben)))


def precision(out):
    """Precision from the hand-read verdicts (results/neuris-verdicts.json,
    keyed by sampleId). A verdict counts only if its law and unit match the
    current sample row, so a stale verdict file is reported, not used."""
    vp = os.path.join(out, "neuris-verdicts.json")
    if not os.path.exists(vp):
        return None
    with open(vp, encoding="utf-8") as f:
        verdicts = json.load(f)["verdicts"]
    res = {}
    for cls in CLASSES:
        sp = os.path.join(out, f"neuris-sample-{cls}.csv")
        if not os.path.exists(sp):
            continue
        with open(sp, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        st = {"candidate": Counter(), "benign": Counter()}
        for r in rows:
            part = st["candidate" if r["category"] == "candidate" else "benign"]
            v = verdicts.get(r["sampleId"])
            if not v or v.get("law") != (r["gii"] or r["neuris"]) or v.get("unit", "") != r["unit"]:
                part["unjudged"] += 1
                continue
            part["n"] += 1
            part["tp"] += v["verdict"] == "TP"
            part["categoryCorrect"] += bool(v["categoryCorrect"])
        res[cls] = {k: dict(c) for k, c in st.items() if c}
    return res


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results"))
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args()
    d = data_dir()
    os.makedirs(a.out, exist_ok=True)
    gsrc = GiiSource(d)
    gh = gii_headers(gsrc.raw)
    md, nidx, listing = load_neuris(d)
    print(f"GII {len(gh)} laws (model {'yes' if gsrc.use_model else 'no, parsing raw'}), "
          f"NeuRIS {len(nidx)} laws", file=sys.stderr)
    pairs, g_left, n_left = match_instruments(gh, nidx)
    rows = defaultdict(list)
    matching = []
    tot = Counter()
    not_compared = []
    for i, (slug, key, method) in enumerate(sorted(pairs)):
        if not nidx[key]["parsed"]:
            not_compared.append((slug, key, method))
            continue
        g = gsrc.law(slug)
        n = neuris_law(md, key)
        gs, ns, ghn, nhn = stand_sets(g["stand"], n["stand"])
        stand_same = gs == ns
        if not stand_same:
            gl, nl = latest_date(gs), latest_date(ns)
            cat = ("gii-newer" if gl > nl else "neuris-newer" if nl > gl else "unclear")
            rows["stand"].append({"cls": "stand", "category": cat, "gii": slug, "neuris": key,
                                  "unit": "", "standSame": False,
                                  "giiValue": " || ".join(gs), "neurisValue": " || ".join(ns),
                                  "detail": f"GII build {gh[slug]['builddate']}; NeuRIS file {n.get('manifestation')}"})
        if fold(g["title"]) != fold(n["title"]):
            cat = "punctuation" if alnum(g["title"]) == alnum(n["title"]) else (
                "stand-differs" if not stand_same else "candidate")
            rows["law-title"].append({"cls": "law-title", "category": cat, "gii": slug,
                                      "neuris": key, "unit": "", "standSame": stand_same,
                                      "giiValue": g["title"], "neurisValue": n["title"]})
        ng, nn = compare_pair(slug, key, g, n, os.path.join(gsrc.raw, slug + ".xml"),
                              stand_same, rows)
        tot["unitsGii"] += ng
        tot["unitsNeuris"] += nn
        matching.append({"gii": slug, "neuris": key, "method": method,
                         "giiJurabk": g["jurabk"], "neurisJurabk": n["jurabk"],
                         "neurisAbbreviation": n.get("abbreviation"),
                         "title": g["title"][:200], "giiDate": g.get("date"),
                         "neurisDate": n.get("date"), "standSame": stand_same,
                         "giiBuild": gh[slug]["builddate"], "neurisFile": n.get("manifestation"),
                         "unitsGii": ng, "unitsNeuris": nn,
                         "neurisExpression": n["expression"]})
        if (i + 1) % 500 == 0:
            print(f"  compared {i + 1}/{len(pairs)}", file=sys.stderr)
    for slug, key, method in not_compared:
        matching.append({"gii": slug, "neuris": key, "method": method,
                         "giiJurabk": gh[slug]["jurabk"], "neurisJurabk": "",
                         "neurisAbbreviation": nidx[key]["abbreviation"],
                         "title": gh[slug]["langue"][:200], "giiDate": gh[slug]["date"],
                         "neurisDate": nidx[key]["date"], "standSame": "",
                         "giiBuild": gh[slug]["builddate"], "neurisFile": "",
                         "unitsGii": "", "unitsNeuris": "",
                         "neurisExpression": nidx[key]["expression"],
                         "compared": False})
    for m in matching:
        m.setdefault("compared", True)
    matching.sort(key=lambda m: (m["gii"], m["neuris"]))
    # unmatched, with a hint where the other source has the same title
    # under another date or abbreviation (another edition of the law)
    n_by_title = defaultdict(list)
    for k in nidx:
        n_by_title[fold(nidx[k]["title"])].append(k)
    g_by_title = defaultdict(list)
    for s in gh:
        g_by_title[fold(gh[s]["langue"])].append(s)
    n_by_fund = defaultdict(list)
    for k in nidx:
        n_by_fund[neuris_fundkey(nidx[k]["eli"])].append(k)
    for s in sorted(g_left):
        h = gh[s]
        near = n_by_title.get(fold(h["langue"]), [])
        host = n_by_fund.get(gii_fundkey(h)) if gii_fundkey(h) else None
        # same gazette page is not enough (several Verordnungen start on one
        # page; an omnibus act may print only the heading "Art 1 Gesetz ..."
        # of a law consolidated separately): the GII long title must head a
        # NeuRIS container that holds units with text
        if host:
            t = alnum(h["langue"])[:80]
            host = [k for k in host if nidx[k]["parsed"]
                    and any(t in c for c in host_headings(md, k))]
        cat = ("inside-other-work" if host else
               "same-title-other-date" if near else "candidate")
        near = host or near
        rows["unmatched"].append({"cls": "unmatched", "category": cat,
                                  "gii": s, "neuris": " ".join(near[:3]), "unit": "",
                                  "standSame": "", "giiValue": f"{h['jurabk']} | {h['langue'][:150]} | {h['date']}",
                                  "neurisValue": "", "detail": "only in GII"})
    for k in sorted(n_left):
        x = nidx[k]
        near = g_by_title.get(fold(x["title"]), [])
        rows["unmatched"].append({"cls": "unmatched",
                                  "category": "same-title-other-date" if near else "candidate",
                                  "gii": " ".join(near[:3]), "neuris": k, "unit": "",
                                  "standSame": "", "giiValue": "",
                                  "neurisValue": f"{x['abbreviation']} | {x['title'][:150]} | {x['date']}",
                                  "detail": "only in NeuRIS" + ("" if x["parsed"] else " (text not downloaded)")})
    fields = ["cls", "category", "gii", "neuris", "unit", "standSame", "giiValue",
              "neurisValue", "detail"]
    write_csv(os.path.join(a.out, "neuris-matching.csv"), matching,
              list(matching[0].keys()) if matching else ["gii"])
    summary = {
        "generatedBy": "tools/compare_neuris.py",
        "neurisListing": None,
        "instruments": {"gii": len(gh), "neuris": len(nidx), "matched": len(pairs),
                        "matchedBy": dict(Counter(p[2] for p in pairs)),
                        "onlyGii": len(g_left), "onlyNeuris": len(n_left),
                        "neurisTextDownloaded": sum(1 for x in nidx.values() if x["parsed"]),
                        "neurisTextMissing": sum(1 for x in nidx.values() if not x["parsed"]),
                        "pairsCompared": sum(1 for m in matching if m["compared"]),
                        "pairsNotCompared": len(not_compared),
                        "standSame": sum(1 for m in matching if m["standSame"] is True),
                        "fallbackValidation": validate_fallbacks(gh, nidx, pairs)},
        "units": dict(tot),
        "classes": {},
        "samples": {},
        "benignCategories": sorted(BENIGN),
        "giiModel": gii_model_info(gsrc),
        "textCandidateKinds": dict(Counter(
            re.match(r"kind=([\w-]+)", r["detail"]).group(1)
            for r in rows["text"] if r["category"] == "candidate"
            and re.match(r"kind=([\w-]+)", r["detail"]))),
    }
    summary["neurisListing"] = {"mostRelevantOn": listing.get("mostRelevantOn"),
                                "fetched": listing.get("fetched"),
                                "totalItems": listing.get("totalItems")}
    for cls in CLASSES:
        rs = sorted(rows[cls], key=lambda r: (r["gii"], r["neuris"], r["unit"], r["category"]))
        write_csv(os.path.join(a.out, f"neuris-{cls}.csv"), rs, fields)
        cats = Counter(r["category"] for r in rs)
        summary["classes"][cls] = {
            "rows": len(rs),
            "benign": sum(v for c, v in cats.items() if c in BENIGN or cls == "stand"),
            "candidate": cats.get("candidate", 0) if cls != "stand" else 0,
            "byCategory": dict(sorted(cats.items())),
            "candidateStandSame": sum(1 for r in rs if r["category"] == "candidate"
                                      and r["standSame"] is True),
        }
        sp = os.path.join(a.out, f"neuris-sample-{cls}.csv")
        if len(rs) > 10:
            pick = sample_rows(rs, a.seed + CLASSES.index(cls))
            for j, r in enumerate(pick, 1):
                r["sampleId"] = f"N-{cls}-{j:02d}"
            write_csv(sp, pick, ["sampleId"] + fields)
            summary["samples"][cls] = len(pick)
        elif os.path.exists(sp):
            os.remove(sp)
    summary["precision"] = precision(a.out)
    with open(os.path.join(a.out, "neuris-summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary["instruments"], ensure_ascii=False), file=sys.stderr)
    for cls in CLASSES:
        print(f"  {cls}: {summary['classes'][cls]}", file=sys.stderr)


if __name__ == "__main__":
    main()
