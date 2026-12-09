#!/usr/bin/env python3
"""Eingangsformel extraction for unit E (enabling authority).

Everything in this module is executable (heuristic), nothing is proved.

For every law in model/index.json:

1. Decide whether it is a regulation (Rechtsverordnung):
   `regulation_signal()`.
2. Collect its Eingangsformel text: the units of type "eingangsformel",
   or the head text (`preambleText`) or a Präambel when they read like
   an Eingangsformel ("verordnet", "auf Grund"): `ef_segments()`.
3. Mask the amendment notes in it (`history_spans()`): "der zuletzt
   durch Artikel 3 des Gesetzes vom ... geändert worden ist", "(BGBl. I
   S. 1112)", "(Artikel 1 des Gesetzes vom ...)". They cite amending
   acts, not the legal basis, and they stand between a citation and
   the law name it belongs to ("des § 4 Abs. 1, der durch ... geändert
   worden ist, in Verbindung mit § 5 des Berufsbildungsgesetzes").
   Masking replaces them by spaces, so offsets stay valid.
4. Find the citations in the masked text with unit C's finder
   (tools/find_citations.py: the same `Finder.scan`, `make_row` and
   `resolve_row` that wrote refs/).
5. Give every citation a role (`role_of()`): "basis" (cited as the
   legal basis: after "auf Grund", "aufgrund", "gemäß", "nach"), "ivm"
   (read with the basis: after "in Verbindung mit"), or "procedure"
   (after "nach Anhörung", "im Einvernehmen", ...).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import find_citations as fc  # noqa: E402

# ---------------------------------------------------------------- regulations

VERORDNET_RE = re.compile(r"(?<![\wäöüß])(verordnet|verordnen|verordne|"
                          r"wird\s+(?:[^.:;]{0,300}?\s)?verordnet|Verordnung\s+erlassen)"
                          r"(?![\wäöüß])", re.I)
GESETZ_EF_RE = re.compile(r"(Bundestag|Reichstag|Volkskammer|Parlamentarische\s+Rat)\s+hat\b|"
                          r"Gesetz\s+(?:beschlossen|erlassen)|das\s+folgende\s+Gesetz|"
                          r"Zustimmung\s+des\s+Bundesrat\w*\s+und\s+des\s+Reichstag|"
                          r"mit\s+Gesetzeskraft", re.I)
AUFGRUND_RE = re.compile(r"(?<![\wäöüß])(auf\s*Grund|aufgrund)(?![\wäöüß])", re.I)
# "Die V wurde als Artikel 1 der V v. ... vom Bundesministerium ... erlassen",
# "Die Wahlordnung wurde ... von der Bundesregierung erlassen"
FN_REG_RE = re.compile(r"(?:Die|Diese)\s+(?:V|VO|Verordnung|Rechtsverordnung|"
                       r"(?!Anordnung)[A-ZÄÖÜ][a-zäöüß]*ordnung)\s+(?:wurde|ist)\b")
FN_LAW_RE = re.compile(r"(?:Das|Dieses)\s+(?:G|Gesetz)\s+(?:wurde|ist)\b")
TITLE_VO_RE = re.compile(r"verordnung(?!\s*\((?:EG|EU|EWG|Euratom)\))", re.I)
FN_MANTEL_RE = re.compile(r"(?:wurde|ist)\s+als\s+(?:Artikel|Art)\.?\s*\d+[a-z]?\b[^+]{0,80}")
FN_ERLASSEN_RE = re.compile(r"(?:Die|Diese)\s+(?:V|VO|Verordnung|[A-ZÄÖÜ][a-zäöüß]*ordnung)\s+"
                            r"wurde\s+[^.]{0,400}?\berlassen")
FN_AUFGRUND_RE = re.compile(r"(?:auf\s*Grund|aufgrund|gem\.|gemäß)\s+(?:des|der|d\.|von|v\.)?\s*"
                            r"(?:§|Art)")


def ef_segments(law):
    """The Eingangsformel of a law as find_citations segments.
    Returns (segments, source); source is "unit", "head", "praeambel"
    or None."""
    segs = [s for s in fc.iter_segments(law)
            if s["utype"] == "eingangsformel" and s["note"] is None
            and s["fieldPath"] != "title"]
    if segs:
        return segs, "unit"
    head = law.get("preambleText") or ""
    if head and (VERORDNET_RE.search(head) or AUFGRUND_RE.search(head)) \
            and not GESETZ_EF_RE.search(head[:200]):
        return [{"unit": None, "label": "", "utype": "eingangsformel", "anlageCtx": None,
                 "path": [], "fieldPath": "preambleText", "text": head, "note": None}], "head"
    for u in law["units"]:
        if u["type"] != "praeambel":
            continue
        txt = " ".join(a.get("fulltext") or a["text"] for a in u["absaetze"])
        if VERORDNET_RE.search(txt) and AUFGRUND_RE.search(txt):
            segs = [s for s in fc.iter_segments(law)
                    if s["unit"] == u["id"] and s["note"] is None and s["fieldPath"] != "title"]
            for s in segs:
                s["utype"] = "eingangsformel"
            return segs, "praeambel"
    return [], None


def ef_text(segs):
    return " ".join(s["text"] for s in segs if s["text"])


def regulation_signal(law, segs):
    """(is_regulation, reason). A law is a regulation when its
    Eingangsformel says so ("verordnet", "wird ... verordnet"); without
    one, when the editorial note says "Die V wurde ...", or when its title
    or abbreviation says so and it is not a Gesetz."""
    text = ef_text(segs)
    title = law.get("title") or ""
    jurabk = law.get("jurabk") or ""
    fn = law.get("footnotes") or ""
    if text:
        if GESETZ_EF_RE.search(text[:300]):
            return False, "efGesetz"
        if VERORDNET_RE.search(text):
            return True, "efVerordnet"
    if FN_REG_RE.search(fn):
        return True, "noteV"
    if FN_LAW_RE.search(fn):
        return False, "noteG"
    if re.match(r"^(Gesetz|Bekanntmachung|Allgemeine\s+Verwaltungsvorschrift|Vertrag|"
                r"Abkommen|Erlass|Anordnung|Vorschlag|Ausführungsanordnung)", title):
        return False, "titleOther"
    if TITLE_VO_RE.search(title) or (re.search(r"(?:V|VO)(?:\s*\d{4})?$", jurabk)
                                     and re.search(r"ordnung", title, re.I)):
        return True, "titleV"
    if text and AUFGRUND_RE.search(text) and re.search(r"ordnung", title):
        return True, "ordnungAufGrund"
    return False, "none"


# ---------------------------------------------------------------- history

MONTHS_RE = "|".join(fc.MONTHS)
DATE_RX = r"\d{1,2}\.\s*(?:(?:" + MONTHS_RE + r")|\d{1,2}\.)\s*\d{4}"
# "durch Artikel 3 Nr. 2 des Gesetzes vom 5. Mai 2004": the amending act
AMEND_BY = re.compile(
    r"(?<![\wäöüß])(?:(?:geändert|eingefügt|angefügt|neu\s+gefasst|neugefasst|neugefaßt|"
    r"neu\s+gefaßt|ersetzt|aufgehoben|umbenannt|berichtigt)\s+gemäß|durch)\s+"
    r"(?=(?:den\s+|die\s+|das\s+)?(?:Artikel|Art\.|§|Nr\.|Nummer|Abschnitt|Kapitel|Anlage|"
    r"Gesetz|Verordnung|Bekanntmachung|Erlass|Erlaß|Vertrag|Einigungsvertrag|"
    r"[A-ZÄÖÜ][\wäöüß-]*(?:gesetz|verordnung)\b))")
AMEND_END = re.compile(r"vom\s+" + DATE_RX + r"|v\.\s*\d{1,2}\.\s*\d{1,2}\.\s*\d{2,4}")
# relative clause: ", der zuletzt durch ... geändert worden ist"
REL_START = re.compile(r"(?:,|^)\s*(?:(?:der|die|das|welche[rs]?)\s+(?=[a-zäöüß])|"
                       r"(?:dessen|deren|von\s+denen)\s+)")
HIST_END = re.compile(r"\b(?:worden|wurde|wurden)(?:\s+(?:ist|sind))?(?![\wäöüß])|"
                      r"\b(?:geändert|eingefügt|angefügt|neu\s+gefasst|neugefasst|neugefaßt|"
                      r"ersetzt)\s+(?:ist|sind)(?![\wäöüß])")
HIST_VERB = re.compile(
    r"(?<![\wäöüß])(?:geändert|eingefügt|angefügt|neu\s+gefasst|neugefasst|neugefaßt|"
    r"neu\s+gefaßt|aufgehoben|ersetzt|umbenannt|berichtigt|eingeführt|erlassen|"
    r"verkündet|bekanntgemacht|bekannt\s+gemacht|angepasst|angepaßt|erweitert|"
    r"gestrichen|vorangestellt)(?![\wäöüß])")
# a clause that resumes the basis after an amendment note
RESUME = re.compile(r"(?:,\s*|\s+)(?:auch\s+|jeweils\s+|sowie\s+|und\s+)*(?:in\s+Verbindung\s+mit|"
                    r"i\.\s?V\.\s?m\.|auf\s*Grund|aufgrund|verordne[tn]?|wird|werden|"
                    r"im\s+Einvernehmen|mit\s+Zustimmung|nach\s+Anhörung)(?![\wäöüß])"
                    r"|\s[–-]\s+(?:des|der|den|dem)\s|;")
FASSUNG_ART = re.compile(r"in\s+der\s+Fassung\s+(?:des|der)\s+(?:Artikels?|Art\.|§|Nummer|Nr\.)\s"
                         r"[^;:]{0,250}?vom\s+" + DATE_RX)
PAREN_RE = re.compile(r"\((?:[^()]|\([^()]*\))*\)")
PAREN_HIST = re.compile(r"BGBl|Bundesgesetzbl|Gesetzbl|RGBl|Reichsgesetzbl|GBl|BAnz|"
                        r"Bundesanzeiger|Amtsbl|VkBl|\bS\.\s*\d|"
                        r"(?:Artikel|Art\.)\s+\S+\s+(?:des|der)\s+(?:Gesetzes|Verordnung|Vertrages|"
                        r"Einigungsvertrages)\b|\bvom\s+\d")


def history_spans(text):
    """Spans of amendment notes and publication references in an
    Eingangsformel (executable heuristic), merged and sorted."""
    spans = []
    for m in PAREN_RE.finditer(text):
        if PAREN_HIST.search(m.group(0)):
            spans.append((m.start(), m.end()))
    # "durch Artikel 3 des Gesetzes vom 5. Mai 2004 (BGBl. ...)"
    for m in AMEND_BY.finditer(text):
        tail = text[m.end():m.end() + 300]
        e = AMEND_END.search(tail)
        r = RESUME.search(tail)
        if e and (not r or e.start() < r.start()):
            end = m.end() + e.end()
        elif r:
            end = m.end() + r.start()
        else:
            end = m.end() + len(tail)
        spans.append((m.start(), end))
    # "in der Fassung des Artikels 3 des Gesetzes über ... vom 16. Juli
    # 1957": the version the citation refers to, not a basis
    for m in FASSUNG_ART.finditer(text):
        spans.append((m.start(), m.end()))
    # relative clauses ending in "worden ist/sind": all of it
    for m in REL_START.finditer(text):
        pos = m.end()
        end = None
        while True:
            tail = text[pos:pos + 900]
            e = HIST_END.search(tail)
            if not e:
                break
            seg = tail[:e.start()]
            if AUFGRUND_RE.search(seg) or re.search(r"in\s+Verbindung\s+mit|verordne", seg):
                break
            if not (HIST_VERB.search(text[m.end():pos + e.end() + 30])
                    or re.search(r"\bdurch\b", text[m.end():pos + e.start()])):
                break
            end = pos + e.end()
            pos = end
            # "... eingefügt worden ist und § 5 durch ... geändert worden ist"
            if not re.match(r"\s*(?:,\s*)?(?:und|sowie|,)\s", text[pos:pos + 12]):
                break
        if end is not None:
            spans.append((m.start(), end))
    spans.sort()
    spans = _merge(spans)
    # "§ 44 Abs. 6 eingefügt ▒ und § 95 Abs. 1 zuletzt geändert ▒": the
    # subject of an amendment note whose "durch ..." part is masked
    masked = mask(text, spans)
    for m in SUBJ_HIST.finditer(masked):
        spans.append((m.start(1), m.end()))
    spans.sort()
    return _merge(spans)


SUBJ_HIST = re.compile(r"(?:^|[,;]|\bund|\bsowie)\s+((?:die\s+)?(?:§§?|Absatz|Absätze|Abs\.|Satz|Nummer|Nr\.|"
                       r"Artikel|Art\.)\s[^,;:]{0,80}?)\s+(?:zuletzt\s+|jeweils\s+)?"
                       r"(?:geändert|eingefügt|angefügt|neu\s+gefasst|neugefasst|neugefaßt|"
                       r"aufgehoben|ersetzt)(?=\s{3,}|\s*$)")


def _merge(spans):
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def mask(text, spans):
    chars = list(text)
    for a, b in spans:
        for i in range(a, min(b, len(chars))):
            chars[i] = " "
    return "".join(chars)


# ---------------------------------------------------------------- roles

PROC_RE = re.compile(r"(?<![\wäöüß])(nach\s+Anhörung|im\s+Benehmen|im\s+Einvernehmen|"
                     r"unter\s+Wahrung|mit\s+Zustimmung|nach\s+Beteiligung|nach\s+Maßgabe\s+des\s+"
                     r"Beschlusses|unter\s+Berücksichtigung)(?![\wäöüß])")
BASIS_RE = re.compile(r"(?<![\wäöüß])(auf\s*Grund|aufgrund|in\s+Ausführung|zur\s+Ausführung|"
                      r"zur\s+Durchführung|kraft|gemäß|gem\.|nach|Ermächtigung)(?![\wäöüß])", re.I)
IVM_RE = re.compile(r"(?<![\wäöüß])(in\s+Verbindung\s+mit|i\.\s?V\.\s?m\.)(?![\wäöüß])")
VERORDNET_ONLY = re.compile(r"(?<![\wäöüß])(verordnet|verordnen|verordne|ordne|ordnet|"
                            r"angeordnet|beschlossen|bestimmt)(?![\wäöüß])")


GENITIVE_BEFORE = re.compile(r"(?:^|[,;:–-]|\bund|\bsowie|\bferner)\s*(?:des|der)\s+$")


def role_of(text, offset, bounds=()):
    """Role of a citation at `offset` of a masked Eingangsformel: the
    last marker before it decides. `bounds`: start offsets of the list
    items the text was joined from; inside an item, only the item's own
    markers count, and an item without one continues the head
    ("Auf Grund …" followed by "- des § 22 Nr. 3 des FlRG verordnet ...")."""
    start = max([b for b in bounds if b <= offset], default=0)
    if start:
        own = role_of(text[start:], offset - start)
        if own == "procedure" and GENITIVE_BEFORE.search(text[max(start, offset - 12):offset]):
            return "basis"
        if any(rx.search(text[start:offset]) for rx in (BASIS_RE, IVM_RE, PROC_RE, VERORDNET_ONLY)):
            return own
        return "basis" if AUFGRUND_RE.search(text[:start]) or IVM_RE.search(text[:start]) \
            else own
    before = text[:offset]
    marks = []
    for rx, role in ((BASIS_RE, "basis"), (IVM_RE, "ivm"), (PROC_RE, "procedure"),
                     (VERORDNET_ONLY, "after")):
        for m in rx.finditer(before):
            r = role
            if role == "basis" and re.match(r"(?i)gemäß|gem\.|nach$", m.group(1)):
                # "nach Anhörung des Hauptausschusses ... gemäß § 19 Nr. 1 des
                # Berufsbildungsförderungsgesetzes": the procedure's basis
                prev = [p for p in PROC_RE.finditer(before, 0, m.start())]
                if prev and not re.search(r"auf\s*Grund|aufgrund|verordne|in\s+Verbindung|;",
                                          before[prev[-1].end():m.start()], re.I) \
                        and m.start() - prev[-1].end() < 200:
                    r = "procedure"
            marks.append((m.end(), r))
    if not marks:
        return "basis"     # "§ 5 des X-Gesetzes verordnet ..." (rare): the basis
    marks.sort()
    pos, role = marks[-1]
    if role in ("after", "procedure") and ":" in text[pos:offset]:
        # "Auf Grund … verordnet die Bundesregierung: - des § 69 Abs. 1
        # ...": the list after the colon continues the "Auf Grund"
        prev = [m for m in marks if m[1] in ("basis", "ivm") and m[0] < pos]
        if prev and not re.search(r"(?<![\wäöüß])(nach\s+Anhörung|im\s+Benehmen|im\s+Einvernehmen)",
                                  text[pos:offset]):
            return "basis"
    if role in ("after", "procedure") and GENITIVE_BEFORE.search(text[max(0, offset - 12):offset]):
        # ", des § 7 Absatz 1 ...": a genitive after a comma continues "auf Grund"
        return "basis"
    if role == "after":
        return "procedure"
    return role


# ---------------------------------------------------------------- finder

class LazyStructs(dict):
    """find_citations structures, built on first use from model/."""

    def __init__(self, model_dir, slugs):
        super().__init__()
        self.model_dir = model_dir
        self.slugs = set(slugs)
        self.laws = {}

    def __contains__(self, slug):
        return slug in self.slugs

    def __missing__(self, slug):
        if slug not in self.slugs:
            raise KeyError(slug)
        st = fc.build_struct(self.law(slug))
        self[slug] = st
        return st

    def law(self, slug):
        if slug not in self.laws:
            with open(os.path.join(self.model_dir, slug + ".json"), encoding="utf-8") as fh:
                self.laws[slug] = json.load(fh)
        return self.laws[slug]


F_LABEL = re.compile(r"(?<![\d.])(\d{1,4})f(?=[\s,;:)]|$)")
F_LABEL_BACK = re.compile(r"(?<![\d.])(\d{1,4})z(?=[\s,;:)]|$)")


def find_rows(law, segs, names, structs, dates, masked=True):
    """Citation rows of the Eingangsformel segments (history masked when
    `masked`), resolved as unit C resolves them. Each row carries
    "_seg" (index of its segment); returns (rows, texts, spans, bounds):
    several segments (list items) are joined into one text, `bounds`
    holds the offsets where items start."""
    law = dict(law)
    law["hasArt"] = any(u["type"] == "art" for u in law["units"])
    law["kind"] = "verordnung"
    f = fc.Finder(names, law)
    rows, texts, spans_all = [], [], []
    bounds = []
    if len(segs) > 1:
        # one text: the law name often stands in another list item than
        # the § it belongs to ("Auf Grund folgender Bestimmungen des
        # Wertpapierhandelsgesetzes: - § 9 Abs. 4, - ...")
        parts, pos = [], 0
        for sg in segs:
            if not sg["text"]:
                continue
            if parts:
                bounds.append(pos)
            parts.append(sg["text"])
            pos += len(sg["text"]) + 1
        segs = [dict(segs[0], path=[], fieldPath="eingangsformel", text=" ".join(parts))]
    for i, seg in enumerate(segs):
        seg = dict(seg)
        spans = history_spans(seg["text"] or "")
        if masked:
            seg["text"] = mask(seg["text"] or "", spans)
        texts.append(seg["text"])
        # unit C's label pattern rejects a letter "f" not followed by a
        # dot ("§ 32f", read as "§ 32 f." = "and the following"), so
        # "§ 32f Absatz 6 der Strafprozessordnung" yields no citation at
        # all. Scan with "z" in its place and restore the label.
        fixed = set()

        def _f(m):
            if re.search(r"(?:§|Art\.|Artikel)", seg["text"][max(0, m.start() - 40):m.start()]):
                fixed.add(m.group(1))
                return m.group(1) + "z"
            return m.group(0)
        seg["text"] = F_LABEL.sub(_f, seg["text"])
        spans_all.append(spans)
        seg["unitHasDecimal"] = False
        for hit in f.scan(seg):
            r = fc.make_row(seg, hit, law)
            attr = r["_attr"]
            r = fc.resolve_row(r, structs, dates)
            r["attrRaw"] = dict(attr) if attr else None
            r = fc.ordered(r)
            r["_seg"] = i
            if fixed:
                lab = r["target"].get("label") or ""
                if lab.endswith("z") and lab[:-1] in fixed:
                    r["target"]["label"] = lab[:-1] + "f"
                    # the verdict was computed for "...z": recompute later
                    r["fLabel"] = True
                r["text"] = F_LABEL_BACK.sub(lambda m: m.group(1) + "f"
                                             if m.group(1) in fixed else m.group(0), r["text"])
            rows.append(r)
    return rows, texts, spans_all, bounds
