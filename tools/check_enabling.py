#!/usr/bin/env python3
"""Unit E: the enabling basis of every federal regulation.

Art. 80 Abs. 1 Satz 3 GG: a Rechtsverordnung must state its legal
basis. Its Eingangsformel does ("Auf Grund des § 15 Abs. 2 des Gesetzes
über ... verordnet das Bundesministerium ..."). This tool reads every
Eingangsformel and checks the cited enabling provisions against the
current consolidated text (GII, model/).

Input:  $DELAW_DATA/model/<slug>.json, model/index.json (tools/parse_gii.py)
        $DELAW_DATA/refs/laws-names.json (unit C's law-name table)
Output: results/enabling-citations.csv     every enabling citation, verdict
        results/enabling-law-gone.csv      (a) the enabling law is gone
        results/enabling-unit-gone.csv     (b) the § / Artikel is gone or repealed
        results/enabling-path-gone.csv     (c) the Absatz / Nummer is gone or repealed
        results/enabling-renumbered.csv    (d) gone at the cited number, a
                                               provision with matching wording exists
        results/enabling-former-version.csv (e) a dated former version is cited
        results/enabling-satz.csv          the cited Satz is not counted (observation)
        results/enabling-no-basis.csv      regulations whose text states no
                                           enabling provision (class 2)
        results/enabling-summary.json      generated counts
        $DELAW_DATA/enabling/rows.jsonl    the rows for tools/generate_enabling_lean.py
                                           and tools/enabling_powers.py

Usage:  python3 -I tools/check_enabling.py

Everything here is executable (heuristic). What the kernel proves is
in Gen/Enabling (tools/generate_enabling_lean.py): for every regulation,
the exact list of cited (law, designation, path) targets that are
absent from or repealed in the cited law's designation table.

Classes (one per enabling citation; a citation is a target: one law,
one designation, one path):

(a) lawGone: the cited law is not in the federal index.
    repealedListed  the name is in unit C's list of repealed laws
    earlierLaw      a law of that name is in the index, but the
                    citation dates the cited law (Ausfertigung, or the
                    Bekanntmachung of its text) before that law was made:
                    the cited law was replaced by a new law of the same
                    name (BBiG 1969 -> BBiG 2005)
    notFound        the name matches no law in the index (repealed or
                    renamed; see the precision sample)
(b) unitGone: the law exists, the cited § / Artikel does not
    (unitMissing) or is "(weggefallen)" (unitRepealed).
(c) pathGone: the § exists, the cited Absatz / Nummer / Buchstabe does
    not (pathMissing) or is "(weggefallen)" (pathRepealed).
(d) renumbered: a (b) or (c) citation for which the law has, at another
    number, a provision that grants a regulation power and whose wording
    matches the regulation's title (executable heuristic, see
    `renumber_candidate`).
(e) formerVersion: the citation names a former text of the law ("in
    der Fassung der Bekanntmachung vom 3. Oktober 1968" when the law
    has been re-promulgated since): classified, not a fault; the
    verdict against the current text is still recorded.
A regulation usually stays valid when its basis later lapses (BVerfG,
e.g. BVerfGE 9, 3; 78, 179): these are loose ends ("enabling basis no
longer present at the cited place"), not claims of invalidity.
"""
import collections
import csv
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import find_citations as fc  # noqa: E402
import enabling_extract as ee  # noqa: E402
import lawnames  # noqa: E402

RESULTS = os.path.join(ROOT, "results")

DATE_RX = ee.DATE_RX
DATE_G = re.compile(r"(\d{1,2})\.\s*(?:(" + ee.MONTHS_RE + r")|(\d{1,2})\.)\s*(\d{4})")


def iso(m):
    d = int(m.group(1))
    mo = fc.MONTH_NUM.get(m.group(2)) if m.group(2) else int(m.group(3))
    try:
        return datetime.date(int(m.group(4)), mo, d).isoformat()
    except ValueError:
        return None


TAIL_STOP = re.compile(r",\s*(?:des|der|den|dem)\s|\s(?:und|sowie)\s+(?:des|der|den|dem|auf)\s|"
                       r"in\s+Verbindung\s+mit|i\.\s?V\.\s?m\.|auf\s*Grund|aufgrund|verordne|"
                       r";|\s[–-]\s")
AUSF_RE = re.compile(r"^[\s,]*vom\s+(" + DATE_RX + ")")
BEK_RE = re.compile(r"in\s+der\s+Fassung\s+(?:der\s+(?:Neu)?[Bb]ekanntmachung\s+)?vom\s+(" + DATE_RX + ")")
FASS_ACT_RE = re.compile(r"in\s+der\s+Fassung\s+(?:des|der)\s+(?:(?:Artikels?|Art\.)\s+\S+\s+"
                         r"(?:des|der)\s+)?(?:Gesetzes|Verordnung|[\wäöüß-]+gesetzes)\s+vom\s+("
                         + DATE_RX + ")")
JEWEILS_RE = re.compile(r"in\s+der\s+jeweils\s+geltenden\s+Fassung|in\s+der\s+jeweiligen\s+Fassung")


def date_tail(text, pos):
    """Dates after a law name: Ausfertigung ("vom 14. August 1969"), the
    text promulgated ("in der Fassung der Bekanntmachung vom ..."), or a
    version fixed by an amending act ("in der Fassung des Gesetzes vom
    ...")."""
    w = text[pos:pos + 260]
    m = TAIL_STOP.search(w)
    if m:
        w = w[:m.start()]
    out = {}
    ma = AUSF_RE.match(w)
    if ma:
        out["ausf"] = iso(DATE_G.search(ma.group(1)))
    mb = BEK_RE.search(w)
    if mb:
        out["bek"] = iso(DATE_G.search(mb.group(1)))
    mf = FASS_ACT_RE.search(w)
    if mf:
        out["fassAct"] = iso(DATE_G.search(mf.group(1)))
    if JEWEILS_RE.search(w):
        out["jeweils"] = True
    return out


STOP_WORDS = set("""absatz absätze nummer satzes buchstabe paragraph artikel über und der die das des den dem für zur zum zu von vom mit bei
im in an auf aus durch gegen ohne um nach sowie oder auch eine einer eines einem einen
ein bundes verordnung verordnungen gesetz gesetzes gesetzen anderer anderen andere
durchführung regelung regelungen bestimmungen vorschriften änderung erlass erlaß
über deutschen deutsche bundesrepublik deutschland vom zweite erste dritte vierte
fünfte sechste siebte achte neunte zehnte zweiten ersten dritten vierten
fünften sechsten siebten achten""".split())


def stems(text):
    """Content-word stems (crude: folded, endings cut, 5+ letters)."""
    out = set()
    for w in re.findall(r"[A-Za-zÄÖÜäöüß]{5,}", text or ""):
        w = lawnames.fold(w)
        if w in STOP_WORDS:
            continue
        w = re.sub(r"(innen|ungen|ung|en|er|es|em|e|n|s)$", "", w)
        if len(w) >= 5 and w not in STOP_WORDS:
            out.add(w[:9])
    return out


POWER_RE = re.compile(r"durch\s+Rechtsverordnung|Rechtsverordnungen?\s+(?:zu\s+)?erlassen|"
                      r"wird\s+ermächtigt|werden\s+ermächtigt|ist\s+ermächtigt|sind\s+ermächtigt|"
                      r"Ermächtigung\s+zum\s+Erlass", re.I)


def unit_text(u):
    parts = [u.get("title") or ""]
    for a in u["absaetze"]:
        parts.append(a.get("fulltext") or a["text"])
    return " ".join(parts)


def abs_text(u, label):
    for a in u["absaetze"]:
        if a["label"] == label or label in (a.get("labels") or []):
            return a.get("fulltext") or a["text"]
    return ""


class Renumber:
    """(d) candidates: provisions of the cited law that grant a power to
    issue regulations and whose wording matches the regulation's title.

    Title words are weighted by how rare they are in the cited law
    (inverse document frequency over its §§), so "Rentenversicherung" in
    the Sechstes Buch counts for nothing. A candidate needs two rare
    title words (in under 5 % of the law's §§), half the title's weight,
    and a clear lead over the next §. Executable heuristic; its
    precision is measured by a sample."""

    def __init__(self, structs):
        self.structs = structs
        self.cache = {}

    def index(self, slug):
        if slug in self.cache:
            return self.cache[slug]
        law = self.structs.law(slug)
        units = [u for u in law["units"] if u["type"] in ("para", "art") and u["label"]]
        df = collections.Counter()
        for u in units:
            df.update(stems(unit_text(u)))
        powers = []
        for u in units:
            if u["repealed"]:
                continue
            if any(a["label"] for a in u["absaetze"]):
                for a in u["absaetze"]:
                    t = a.get("fulltext") or a["text"]
                    if a["label"] and POWER_RE.search(t):
                        powers.append((u, a["label"], stems(t + " " + (u.get("title") or ""))))
            else:
                t = unit_text(u)
                if POWER_RE.search(t):
                    powers.append((u, "", stems(t)))
        self.cache[slug] = (powers, df, max(len(units), 1))
        return self.cache[slug]

    def candidate(self, slug, reg_title, cited_label, cited_path, cited_ok_units, ctx=""):
        """Best {label, abs, score, stems} or None. Only provisions in the
        cited numbering context (the body, or the same Artikel / Anlage)."""
        powers, df, n = self.index(slug)
        powers = [p for p in powers if (p[0].get("anlageCtx") or "") == (ctx or "")]
        ts = {w for w in stems(reg_title) if df.get(w)}
        if len(ts) < 2:
            return None
        weight = {w: __import__("math").log(n / df[w]) for w in ts}
        total = sum(weight.values()) or 1.0
        rare = {w for w in ts if df[w] / n < 0.05}
        best = []
        for u, ab, st in powers:
            if u["label"] == cited_label and not cited_path:
                continue
            if u["label"] in cited_ok_units:
                # the regulation also cites this § where it resolves: it is
                # another part of the basis, not the moved one
                continue
            common = ts & st
            score = sum(weight[w] for w in common) / total
            best.append((score, len(common & rare), u["label"], ab, sorted(common)))
        if not best:
            return None
        best.sort(key=lambda x: (-x[0], -x[1]))
        top = best[0]
        if top[0] < 0.5 or top[1] < 2:
            return None
        rival = next((b for b in best[1:] if b[2] != top[2]), None)
        if rival and rival[0] >= top[0] * 0.8:
            return None
        return {"label": top[2], "abs": top[3], "score": round(top[0], 2), "stems": top[4]}


# ---------------------------------------------------------------- regulations without a basis

PRE_1949 = "1949-05-24"


def origin_class(law):
    """Pre-1949 Reichsrecht / DDR law carried over by the Einigungsvertrag."""
    fs = law.get("fundstelle") or ""
    fn = law.get("footnotes") or ""
    date = law.get("date") or ""
    if re.match(r"^\s*GBl\b", fs) or re.search(r"Deutschen\s+Demokratischen\s+Republik|"
                                               r"ehem\.\s+DDR|\bDDR\b", fn[:600]):
        return "ddr"
    if (date and date < PRE_1949) or re.match(r"^\s*(RGBl|PrGS|Reichsgesetzbl|RMBl|"
                                              r"Preußische|BayGVBl|GS\b)", fs):
        return "pre1949"
    return ""


def no_basis_class(law, segs, text):
    """Why a regulation's consolidated text states no enabling provision."""
    fn = law.get("footnotes") or ""
    m = ee.FN_MANTEL_RE.search(fn)
    if not segs:
        if m:
            return "omnibusArticle", m.group(0)
        mh = re.search(r"nur\s+(?:mit\s+(?:der\s+|d\.\s*)?)?Überschrift\s+aufgenommen|"
                       r"nicht\s+in\s+die\s+Sammlung\s+des\s+Bundesrechts[^()]{0,60}aufgenommen|"
                       r"von\s+der\s+Bereinigung\s+ausgenommen", fn, re.I)
        if mh:
            return "headingOnly", mh.group(0)
        mt = re.search(r"Text\s+der\s+(?:Einführungsverordnung|Verordnung|VO)\s+siehe:\s*[^+]*", fn)
        if mt:
            # an Anlage published as a separate GII document; the
            # regulation it belongs to carries the Eingangsformel
            return "annexOfRegulation", mt.group(0).strip()
        mc = re.search(r"durch\s+Beschluss\s+der\s+Zentralkommission[^.]*", fn)
        if mc:
            return "treatyBody", mc.group(0)
        if ee.FN_ERLASSEN_RE.search(fn):
            return "editorialNote", ee.FN_ERLASSEN_RE.search(fn).group(0)[:200]
        neuf = next((x["text"] for x in law.get("stand") or [] if x.get("typ") == "Neuf"), None)
        if neuf:
            # the consolidated text is a re-promulgation (Neubekanntmachung),
            # which carries no Eingangsformel of its own
            return "repromulgated", neuf[:120]
        return "noEingangsformel", ""
    if re.search(r"(?:gesetz(?:es)?|verordnung|ordnung|erlass(?:es)?|vertrag(?:es)?)\b", text,
                 re.I) and (ee.AUFGRUND_RE.search(text) or re.search(r"zur\s+(?:Durchführung|"
                                                                     r"Ausführung)", text)):
        return "lawWithoutProvision", ""
    return "noCitation", ""


# ---------------------------------------------------------------- main

def resolve_by_date(text, pos, dates_by, laws_by_slug, structs):
    """'des Gesetzes vom 22. Juni 1954 über den Beitritt ...', 'des
    Einlagensicherungs- und Anlegerentschädigungsgesetzes vom 16. Juli
    1998': the law of the index with exactly that Ausfertigung date
    (a renamed law keeps it) whose title shares a word with the cited
    name, or whose GII directory name starts like it ("geschmmg" for the
    Geschmacksmustergesetz, now Designgesetz); for a bare "des Gesetzes
    vom ..." / "der Verordnung vom ...", the only law or regulation of
    that date. Returns slug or None."""
    w = text[pos:pos + 300]
    m = DATE_G.search(w)
    if not m or m.start() > 220 or re.search(r"Fassung\s+(?:der\s+Bekanntmachung\s+)?vom\s*$",
                                             w[:m.start()]):
        return None
    d = iso(m)
    cands = dates_by.get(d, [])
    if not cands:
        return None
    name = re.sub(r"\s*(?:vom|v\.)\s*$", "", w[:m.start()])
    generic = re.match(r"\s*(?:des|der)\s+(Gesetzes|Verordnung)\s*$", name)
    # title words: the name; for "des Gesetzes vom ... über X", what follows
    ws = stems(name + (" " + w[m.end():m.end() + 160] if generic else ""))
    want = None
    if re.search(r"gesetz(?:es|buch|buchs|buches)?\s*$", name.strip(), re.I):
        want = "law"
    elif re.search(r"(?:verordnung|ordnung)\s*$", name.strip(), re.I):
        want = "regulation"
    if want:
        cands = [s_ for s_ in cands
                 if (laws_by_slug[s_].get("kind") == "verordnung") == (want == "regulation")]
        if not cands:
            return None
    folded = re.sub(r"[^a-zäöüß]", "", lawnames.fold(re.sub(r"^\s*(?:des|der)\s+", "", name)))
    scored = []
    for s in cands:
        t = laws_by_slug[s]["title"] or ""
        k = len(ws & stems(t + " " + (laws_by_slug[s].get("kurztitel") or "")))
        base = re.sub(r"[^a-zäöüß]", "", re.sub(r"_\d+$", "", s))
        if len(base) >= 4 and folded.startswith(base[:min(len(base), 6)]):
            k += 2
        scored.append((k, s))
    scored.sort(reverse=True)
    if scored[0][0] >= 1 and (len(scored) == 1 or scored[1][0] < scored[0][0]):
        return scored[0][1]
    if generic:
        kind = "gesetz" if generic.group(1) == "Gesetzes" else "verordnung"
        same = [s for s in cands if laws_by_slug[s].get("kind") == kind]
        if len(same) == 1:
            return same[0]
    return None


class TitleIndex:
    """Folded titles and short titles of every law in the index, for
    names that unit C's table does not have: a law renamed by extending
    its title ("Gesetz zur Durchführung der Gemeinsamen
    Marktorganisationen" -> "... und der Direktzahlungen"), a short title
    with a year ("Zuteilungsgesetz 2007")."""

    def __init__(self, laws):
        self.items = []
        for l in laws:
            for t in (l.get("title"), l.get("kurztitel")):
                if t:
                    self.items.append((lawnames.fold(t), l["slug"]))

    @staticmethod
    def nominative(name):
        n = lawnames.fold(name)
        n = re.sub(r"^(des|der|dem|den)\s+", "", n)
        n = re.sub(r"\s+vom\s+\d.*$", "", n)
        words = n.split(" ")
        if not words or not words[0]:
            return ""
        w = words[0]
        # genitive of the head noun: gesetzes -> gesetz, gesetzbuchs -> gesetzbuch
        for a, b in (("gesetzes", "gesetz"), ("gesetzbuches", "gesetzbuch"),
                     ("gesetzbuchs", "gesetzbuch"), ("abkommens", "abkommen"),
                     ("übereinkommens", "übereinkommen"), ("vertrages", "vertrag")):
            if w.endswith(a):
                w = w[:-len(a)] + b
                break
        words[0] = w
        # adjectives: "des Zweiten ..." -> "zweite"? keep as is (rare)
        return " ".join(words)

    def prefix(self, name):
        n = self.nominative(name)
        if not n or (n.count(" ") < 2 and n in lawnames.GENERIC_HEADS):
            return None
        if n.count(" ") < 3 and not re.search(r"\w{6,}(gesetz|ordnung|verordnung)\b", n):
            return None
        hits = {s for t, s in self.items if t == n or t.startswith(n + " ")
                or (len(n) >= 40 and t.startswith(n))}
        if len(hits) == 1:
            return hits.pop()
        return None


class Ctx:
    def __init__(self, structs, dates, dates_by, by_slug, titles):
        self.structs, self.dates, self.dates_by = structs, dates, dates_by
        self.by_slug, self.titles = by_slug, titles


LIST_HEAD = re.compile(r"(?:folgender|der\s+folgenden|nachstehender|nachfolgender)\s+"
                       r"(?:Bestimmungen|Vorschriften|Ermächtigungen|Paragraphen)\s+(?=des|der)")
ATTR_STOP = re.compile(r"verordne|;|(?:folgender|der\s+folgenden|nachstehender)\s+"
                       r"(?:Bestimmungen|Vorschriften|Ermächtigungen)")
YEAR_AFTER = re.compile(r"^\s+(\d{4})(?![\d.])")


def resolve_name(text, pos, law_text, c):
    """A law name unit C's table does not resolve: by Ausfertigung date
    plus title words, or as the prefix of exactly one title in the
    index. Returns (slug, how) or (None, None)."""
    s = resolve_by_date(text, pos, c.dates_by, c.by_slug, c.structs)
    if s:
        return s, "date"
    name = law_text or ""
    m = YEAR_AFTER.match(text[pos + len(name):pos + len(name) + 8]) if name else None
    if m:
        s = c.titles.prefix(name + " " + m.group(1))
        if s:
            return s, "titleYear"
    s = c.titles.prefix(name)
    if s:
        return s, "titlePrefix"
    return None, None


def attribute(r, t, f, own_slug, c):
    """The law a basis citation belongs to. Returns (slug, gone, how,
    lawText, tailPos) or None when the citation is not federal law (EU,
    treaty, Landesrecht).

    Order: the name right after the chain (unit C's attribution); else
    the head of a list ("auf Grund folgender Bestimmungen des X: - § 9
    ..."); else the first law named after the chain (the Eingangsformel
    convention: "des § 4 Abs. 1 in Verbindung mit § 5 des
    Berufsbildungsgesetzes"); else unit C's context attribution."""
    tgt = r["target"]
    attr = r.get("attrRaw")
    chain_end = r["offset"] + len(r["text"])
    law_text = tgt.get("lawText")
    if attr and attr.get("kind") == "law":
        # in an Eingangsformel the name after "§ 1 Abs. 1 und des § 2 des X"
        # belongs to every § before it (unit C's attrNotShared does not apply)
        slugs = [x for x in attr["slugs"] if x != own_slug] or attr["slugs"]
        if len(slugs) > 1 and re.search(r"gesetz(?:es|buch|buchs|buches)?$", attr.get("text") or ""):
            # "des Waffengesetzes": the law, not a regulation named after it
            laws_only = [x for x in slugs if c.by_slug[x].get("kind") != "verordnung"]
            slugs = laws_only or slugs
        slug = tgt["slug"] if tgt.get("slug") in slugs else fc.pick_law(slugs, c.dates)[0]
        # the dates follow this frame's name, which may stand before the end of
        # a chain that names several laws ("§ 22 des ALG, des § 2 des FELEG ...")
        p = t.find(attr.get("text") or "\0", r["offset"])
        tail = p + len(attr["text"]) if p >= 0 else chain_end
        return slug, None, "explicit", law_text, tail
    if attr and attr.get("kind") == "oos" and attr.get("cls") == "repealedLaw":
        return None, "repealedListed", "explicit", law_text, chain_end
    if attr and attr.get("kind") == "internal":
        return own_slug, None, "internal", law_text, chain_end
    if attr and (attr.get("kind") == "unknownLaw" or (
            attr.get("kind") == "oos" and attr.get("cls") in ("datedAct", "generic"))):
        pos = chain_end - len(attr.get("text") or "")
        lt = attr.get("text") or law_text
        s, how = resolve_name(t, max(0, t.rfind(lt, 0, chain_end + 1)) if lt else pos, lt, c)
        if s:
            return s, None, how, lt, chain_end
        return None, "notFound", "explicitUnresolved", lt, chain_end
    if attr and attr.get("kind") == "oos":
        return None
    # list head before the chain
    heads = list(LIST_HEAD.finditer(t, 0, r["offset"]))
    if heads:
        h = heads[-1]
        between = t[h.end():r["offset"]]
        if ":" in between and not ee.AUFGRUND_RE.search(between.split(":", 1)[1]):
            a, aend = f.read_attribution(t, h.end())
            if a and a["kind"] == "law":
                return fc.pick_law(a["slugs"], c.dates)[0], None, "listHead", a["text"], aend
            if a and a.get("cls") == "repealedLaw":
                return None, "repealedListed", "listHead", a["text"], aend
    ms = ATTR_STOP.search(t, chain_end)
    limit = ms.start() if ms else len(t)
    for mm in fc.MENTION_RE.finditer(t, chain_end, limit):
        a, aend = f.read_attribution(t, mm.start())
        adjacent = not t[chain_end:mm.start()].strip(" ,")
        if not a and adjacent and re.match(r"(?:des|der)\s+[A-ZÄÖÜ][\wäöüß-]+(?:es|s|ung)\b",
                                           t[mm.start():mm.start() + 80]):
            # a name right after the chain that is in no table ("des
            # Bundesgrenzschutzes vom 18. August 1972"): it is the attribution
            mname = re.match(r"(?:des|der)\s+[^,;()]*?(?=\s+vom\s|\s+in\s+der\s|\s+in\s+Verbindung|"
                             r"\s{3,}|,|;|$)", t[mm.start():mm.start() + 200])
            lt = mname.group(0) if mname else t[mm.start():mm.start() + 40]
            s, how = resolve_name(t, mm.start(), lt, c)
            if s:
                return s, None, "after:" + how, lt, mm.start() + len(lt)
            return None, "notFound", "afterUnresolved", lt, mm.start() + len(lt)
        if not a:
            continue
        if a["kind"] == "law":
            return fc.pick_law(a["slugs"], c.dates)[0], None, "after", a["text"], aend
        if a["kind"] == "oos" and a.get("cls") == "repealedLaw":
            return None, "repealedListed", "after", a["text"], aend
        if a["kind"] == "oos" and a.get("cls") in ("eu", "international", "landesrecht", "ddr"):
            return None
        if a["kind"] == "unknownLaw" or (a["kind"] == "oos" and a.get("cls") == "datedAct"):
            s, how = resolve_name(t, mm.start(), a["text"], c)
            if s:
                return s, None, "after:" + how, a["text"], aend
            return None, "notFound", "afterUnresolved", a["text"], aend
    if tgt.get("slug") and tgt["slug"] != own_slug and str(r.get("attrBy", "")).startswith("context"):
        return tgt["slug"], None, "cContext", law_text, chain_end
    return None, "noLawNamed", "noLaw", law_text, chain_end


SCOPE_BEFORE = re.compile(r"(?:hinsichtlich|bezüglich|betreffend|soweit\s+es|für\s+(?:den|die))"
                          r"\s+(?:des|der|den|die|dem)?\s*$")


def main():
    t0 = __import__("time").time()
    d = fc.data_dir()
    laws = json.load(open(os.path.join(d, "model", "index.json"), encoding="utf-8"))["laws"]
    by_slug = {l["slug"]: l for l in laws}
    dates = {l["slug"]: l.get("date") for l in laws}
    dates_by = collections.defaultdict(list)
    for l in laws:
        dates_by[l.get("date")].append(l["slug"])
    names = fc.NameTable(json.load(open(os.path.join(d, "refs", "laws-names.json"),
                                        encoding="utf-8")))
    structs = ee.LazyStructs(os.path.join(d, "model"), list(by_slug))
    renum = Renumber(structs)
    titles = TitleIndex(laws)

    regs = []           # one record per regulation
    rows = []           # one record per enabling citation (target)
    stat = collections.Counter()
    for l in laws:
        slug = l["slug"]
        law = structs.law(slug)
        segs, src = ee.ef_segments(law)
        isreg, why = ee.regulation_signal(law, segs)
        stat["signal_" + why] += 1
        if not isreg:
            structs.laws.pop(slug, None)
            continue
        text = ee.ef_text(segs)
        reg = {"slug": slug, "jurabk": law["jurabk"], "title": law["title"],
               "date": law["date"], "fundstelle": law["fundstelle"], "signal": why,
               "efSource": src, "origin": origin_class(law), "efText": text}
        regs.append(reg)
        if not segs:
            continue
        found, texts, _, bounds = ee.find_rows(law, segs, names, structs, dates)
        f = fc.Finder(names, dict(law, kind="verordnung", hasArt=False))
        ctxs = Ctx(structs, dates, dates_by, by_slug, titles)
        seen = set()
        reg_rows = []
        for r in found:
            t = texts[r["_seg"]]
            role = ee.role_of(t, r["offset"], bounds)
            if SCOPE_BEFORE.search(t[max(0, r["offset"] - 30):r["offset"]]):
                role = "scope"
            if role not in ("basis", "ivm"):
                stat["role_" + role] += 1
                continue
            if r["rangeInner"]:
                stat["rangeInnerSkipped"] += 1
                continue
            tgt = dict(r["target"])
            st = r["status"]
            cls = r["outOfScopeClass"]
            attr = r.get("attrRaw")
            chain_end = r["offset"] + len(r["text"])
            res = attribute(r, t, f, slug, ctxs)
            if res is None:
                stat["oos_" + (attr or {}).get("cls", "")] += 1
                continue
            tslug, gone, how, law_text, tail_pos = res
            if how == "internal":
                # "nach § 1 Absatz 1 dieser Verordnung": not a basis
                stat["role_self"] += 1
                continue
            if law_text and not date_tail(t, tail_pos) and how != "explicit":
                # the name stands after a later chain ("§ 25 Abs. 1 in
                # Verbindung mit Abs. 2 des BBiG vom 14. August 1969")
                p2 = t.find(law_text, chain_end)
                if p2 >= 0:
                    tail_pos = p2 + len(law_text)
            tail = date_tail(t, tail_pos)
            row = {
                "reg": slug, "regJurabk": law["jurabk"], "regDate": law["date"],
                "regTitle": law["title"], "role": role, "how": how,
                "chain": r["text"], "offset": r["offset"], "seg": r["_seg"],
                "fieldPath": r["src"]["fieldPath"],
                "lawText": law_text or "", "tslug": tslug or "",
                "type": tgt.get("unitType") or "", "label": tgt.get("label") or "",
                "path": tgt.get("path") or "", "satz": tgt.get("satz") or "",
                "ausf": tail.get("ausf") or "", "bek": tail.get("bek") or "",
                "fassAct": tail.get("fassAct") or "",
                "ctx": t[max(0, r["offset"] - 60):chain_end + 120],
            }
            if gone == "notFound" and (re.match(r"\s*(?:des|der)\s+(?:Gesetzes|Verordnung|"
                                                r"Bekanntmachung)\s+vom\s+\d", law_text or "")
                                       or tgt.get("unitType") == "art"):
                # "Artikel 28 des Gesetzes vom 16. Juli 1998", "Artikel 14 des
                # Zweiten Vermögensrechtsänderungsgesetzes": an article of an
                # amending or omnibus act; such acts are not consolidated as
                # such, so their absence from the index says nothing
                row_unchecked = "actNotInIndex"
            else:
                row_unchecked = None
            if row_unchecked:
                row["cls"], row["sub"] = "unchecked", row_unchecked
            elif gone == "noLawNamed":
                # no law named after the chain and none before it: not read
                row["cls"], row["sub"] = "unattributed", gone
            elif gone:
                row["cls"] = "a"
                row["sub"] = gone
            else:
                # verdict against the current text (unit C's check_target)
                stt = structs[tslug]
                ex_src = r["src"]
                ma = re.match(r"Artikels?\s+([IVX]+|\d+[a-z]?)\s+§\s*(\d+[a-z]?)\b", r["text"])
                if ma and row["type"] == "para" and row["label"] == ma.group(2):
                    # "Artikel VIII § 1 Absatz 6": § 1 numbered inside Artikel VIII
                    row["type"], row["label"] = "art", f"{ma.group(1)} § {ma.group(2)}"
                status, ex = fc.check_target(stt, row["type"], row["label"], row["path"],
                                             row["satz"] or None, ex_src, tslug == slug, False)
                t2 = {"anlageCtx": None, "label": row["label"], "unitType": row["type"],
                      "path": row["path"]}
                fc.apply_ex(t2, {}, ex)
                row["ctxKey"] = t2.get("anlageCtx") or ""
                row["leanType"] = t2["unitType"]
                row["leanLabel"] = re.sub(r"\s+", "", t2["label"] or "")
                row["leanPath"] = t2["path"]
                uids = stt["keys"].get((t2.get("anlageCtx") or "", t2["unitType"],
                                        fc.norm_unit_label(t2["label"] or ""))) or []
                infos = [stt["units"][u] for u in uids if not stt["units"][u]["rep"]]
                if status == "pathMissing" and row["leanPath"].startswith("abs:1") and infos and \
                        not any(i["numbered"] for i in infos):
                    # "§ 12 Abs. 1 Nr. 1" of a § that now has one Absatz, printed
                    # without "(1)": its text is § 12 Satz 1 Nr. 1
                    rest = row["leanPath"][len("abs:1"):].lstrip("/")
                    if rest == "" or any(rest in i["paths"] for i in infos):
                        status = "resolved"
                        ex["pathNote"] = "singleAbsatz"
                        row["leanPath"] = rest
                if status == "pathMissing" and ex.get("pathNote") == "absOmitted":
                    # "§ 23 Nummer 1" of a § that now has numbered Absätze: the
                    # Nummer stands under one of them
                    hits = sorted({x.split("/")[0][4:] for i in infos for x in i["paths"]
                                   if x.endswith("/" + row["leanPath"])})
                    if len(hits) == 1:
                        row["absOmitted"] = hits[0]
                row["verdict"] = status
                row["repealedLevel"] = ex.get("repealedLevel", "")
                row["pathNote"] = ex.get("pathNote", "")
                row["targetVia"] = ex.get("targetVia", "")
                if row["type"] not in ("para", "art", "anlage", "anhang"):
                    status = "notDesignation"
                    row["verdict"] = status
                elif status == "unitMissing" and row["type"] in ("art", "para") and \
                        row["type"] not in stt["hasKinds"] and not (
                            row["type"] == "art" and stt["artCtx"]):
                    # "Artikel 12 des Gesetzes zur Erleichterung des Übergangs
                    # ...": an Artikel of an omnibus act whose consolidated text
                    # (here: the Vorruhestandsgesetz) has §§ only; the Artikel
                    # cannot be looked up in it; "§ 3 der besonderen Bestimmungen
                    # (Anlage I ...) im Einigungsvertrag": the Vertrag has no §§
                    status = "unitTypeAbsent"
                    row["verdict"] = status
                law_date = dates.get(tslug) or ""
                neuf = stt.get("neuf") or ""
                ausf, bek, fact = row["ausf"], row["bek"], row["fassAct"]
                version = "current"
                # is the index date the Ausfertigung of a new law? GII gives
                # some laws the date of a re-promulgation (GWB: 26.8.1998);
                # a new law of an old name is marked "Ersetzt G ..." or has a
                # year in its GII name (bbig_2005)
                new_law = bool(re.search(r"_\d{4}$", tslug)) or any(
                    "Ersetzt" in (x.get("text") or "") for x in structs.law(tslug).get("stand") or [])
                if ausf and law_date and ausf < law_date:
                    version = "earlierLaw" if new_law else "formerVersion"
                elif bek and law_date and bek < law_date:
                    version = "earlierLaw" if new_law else "formerVersion"
                elif bek and neuf and bek < neuf:
                    version = "formerVersion"
                elif fact and neuf and fact < neuf:
                    version = "formerVersion"
                elif ausf and law_date and ausf > law_date and not bek:
                    # "des Bundesgrenzschutzgesetzes vom 19. Oktober 1994" read as
                    # the BGSG of 1972: a later law of that name, not in the
                    # index under it
                    version = "dateMismatch"
                elif law_date and law["date"] and law["date"] < law_date and new_law:
                    # the regulation is older than the law of that name in the
                    # index: it cannot have cited it ("Bundeslaufbahnverordnung"
                    # in a regulation of 2023, BLV of 2026)
                    version = "earlierLaw"
                    row["earlierBy"] = "regulationOlder"
                row["version"] = version
                row["lawDate"] = law_date
                row["neuf"] = neuf
                if version == "earlierLaw":
                    row["cls"], row["sub"] = "a", "earlierLaw"
                elif version == "dateMismatch":
                    row["cls"], row["sub"] = "unchecked", "dateMismatch"
                elif status == "unitTypeAbsent":
                    row["cls"], row["sub"] = "unchecked", status
                elif version == "formerVersion":
                    row["cls"], row["sub"] = "e", status
                elif status in ("unitMissing",):
                    row["cls"], row["sub"] = "b", "unitMissing"
                elif status == "repealedTarget" and row["repealedLevel"] != "path":
                    row["cls"], row["sub"] = "b", "unitRepealed"
                elif status == "repealedTarget":
                    row["cls"], row["sub"] = "c", "pathRepealed"
                elif status == "pathMissing":
                    row["cls"], row["sub"] = "c", "pathMissing"
                elif status == "satzMissing":
                    row["cls"], row["sub"] = "satz", "satzMissing"
                elif status == "resolved":
                    row["cls"], row["sub"] = "ok", ""
                else:
                    row["cls"], row["sub"] = "unchecked", status
            key = (row["tslug"] or row["lawText"], row.get("ctxKey", ""), row["type"],
                   row["label"], row["path"], row["satz"])
            if key in seen:
                stat["duplicateTarget"] += 1
                continue
            seen.add(key)
            reg_rows.append(row)
        # (d): renumbering candidates for (b) and (c)
        ok_units = collections.defaultdict(set)
        for row in reg_rows:
            if row["cls"] in ("ok", "satz"):
                ok_units[row["tslug"]].add(row["label"])
        for row in reg_rows:
            if row["cls"] == "c" and row.get("absOmitted"):
                row["renumber"] = {"label": row["label"], "abs": row["absOmitted"], "score": 1.0,
                                   "stems": ["absOmitted: the § now numbers its Absätze"]}
                row["clsBefore"] = row["cls"]
                row["cls"] = "d"
                continue
            if row["cls"] in ("b", "c") and row["type"] in ("para", "art"):
                c = renum.candidate(row["tslug"], law["title"] + " " + (law.get("kurztitel") or ""),
                                    row.get("leanLabel") or row["label"], row["path"],
                                    ok_units[row["tslug"]], row.get("ctxKey", ""))
                if c:
                    row["renumber"] = c
        # a candidate speaks for one cited provision: when missing parts of
        # several §§ of the regulation's basis point to the same candidate,
        # only those in the candidate's own § keep it
        by_cand = collections.defaultdict(list)
        for row in reg_rows:
            if row.get("renumber") and row["cls"] in ("b", "c"):
                by_cand[(row["tslug"], row["renumber"]["label"])].append(row)
        for (ts, lab), rs in by_cand.items():
            keep = rs
            if len({x.get("leanLabel") or x["label"] for x in rs}) > 1:
                # several cited §§ point to it: keep the one in its own §
                keep = [x for x in rs if (x.get("leanLabel") or x["label"]) == lab]
            for x in rs:
                if x in keep:
                    x["clsBefore"] = x["cls"]
                    x["cls"] = "d"
                else:
                    x["renumberDropped"] = x.pop("renumber")
        reg["citations"] = len(reg_rows)
        reg["basisRows"] = sum(1 for x in reg_rows if x["role"] == "basis")
        rows.extend(reg_rows)
        if not reg_rows:
            pass
        # free memory of laws not needed as targets
        if len(structs.laws) > 400:
            keep = {x["tslug"] for x in rows[-200:]}
            for s in list(structs.laws):
                if s not in keep:
                    structs.laws.pop(s, None)
    write_results(regs, rows, stat, structs, by_slug, t0)


# ---------------------------------------------------------------- output

ROW_COLS = ["reg", "regJurabk", "regDate", "role", "how", "chain", "lawText", "tslug", "type",
            "label", "path", "satz", "ausf", "bek", "fassAct", "lawDate", "neuf", "version",
            "verdict", "repealedLevel", "pathNote", "targetVia", "cls", "sub", "renumber",
            "ctx"]


def fmt(v):
    if isinstance(v, dict):
        return "§ {label}{abs} (score {score}: {stems})".format(
            label=v["label"], abs=(" Abs. " + v["abs"]) if v["abs"] else "", score=v["score"],
            stems=" ".join(v["stems"]))
    return v


def write_csv(path, rows, cols):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([fmt(r.get(c, "")) for c in cols])


def write_results(regs, rows, stat, structs, by_slug, t0):
    os.makedirs(RESULTS, exist_ok=True)
    d = fc.data_dir()
    outd = os.path.join(d, "enabling")
    os.makedirs(outd, exist_ok=True)
    with open(os.path.join(outd, "rows.jsonl"), "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(outd, "regs.jsonl"), "w", encoding="utf-8") as fh:
        for r in regs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    write_csv(os.path.join(RESULTS, "enabling-citations.csv"), rows, ROW_COLS)
    files = {"a": "law-gone", "b": "unit-gone", "c": "path-gone", "d": "renumbered",
             "e": "former-version", "satz": "satz"}
    for c, name in files.items():
        write_csv(os.path.join(RESULTS, f"enabling-{name}.csv"),
                  [r for r in rows if r["cls"] == c], ROW_COLS)
    # class 2: no stated provision
    has_basis = collections.Counter(r["reg"] for r in rows)
    nob = []
    for g in regs:
        if has_basis[g["slug"]]:
            continue
        law = structs.law(g["slug"])
        segs, _ = ee.ef_segments(law)
        why, note = no_basis_class(law, segs, g["efText"])
        nob.append(dict(g, why=why, note=note, footnote=(law.get("footnotes") or "")[:300],
                        efText=g["efText"][:400]))
    write_csv(os.path.join(RESULTS, "enabling-no-basis.csv"), nob,
              ["slug", "jurabk", "date", "fundstelle", "signal", "efSource", "origin", "why",
               "note", "efText", "footnote", "title"])
    cnt = collections.Counter((r["cls"], r["sub"]) for r in rows)
    by_cls = collections.Counter(r["cls"] for r in rows)
    summ = {
        "generatedBy": "tools/check_enabling.py",
        "dataDir": fc.data_dir(),
        "note": "executable counts (heuristic); the kernel-proved lists are in Gen/Enabling, "
                "see results/enabling-lean.json",
        "laws": len(by_slug),
        "regulations": len(regs),
        "regulationsBySignal": dict(collections.Counter(g["signal"] for g in regs)),
        "regulationsByEfSource": dict(collections.Counter(str(g["efSource"]) for g in regs)),
        "regulationsWithCitations": len(has_basis),
        "citations": len(rows),
        "citationsByRole": dict(collections.Counter(r["role"] for r in rows)),
        "citationsByClass": dict(sorted(by_cls.items())),
        "citationsByClassSub": {f"{a}/{b}": n for (a, b), n in sorted(cnt.items())},
        "citationsByClassRole": {f"{a}/{b}": n for (a, b), n in sorted(
            collections.Counter((r["cls"], r["role"]) for r in rows).items())},
        "regulationsByClass": {c: len({r["reg"] for r in rows if r["cls"] == c})
                               for c in sorted(by_cls)},
        "citationsByHow": dict(collections.Counter(r["how"] for r in rows)),
        "citationsByVersion": dict(collections.Counter(r.get("version", "") for r in rows)),
        "noBasis": dict(collections.Counter(x["why"] for x in nob)),
        "noBasisByOrigin": {f"{x}/{y}": n for (x, y), n in sorted(collections.Counter(
            (g["why"], g["origin"] or "federal") for g in nob).items())},
        "stats": dict(sorted(stat.items())),
        "seconds": round(__import__("time").time() - t0, 1),
    }
    with open(os.path.join(RESULTS, "enabling-summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
