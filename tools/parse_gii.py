#!/usr/bin/env python3
"""Parse GII XML (gii-norm DTD) into the structural model.

Input:  $DELAW_DATA/raw/gii/<slug>.xml
Output: $DELAW_DATA/model/<slug>.json   one law, full structure + text
        $DELAW_DATA/model/index.json    every law: ids, names, unit labels

This is layer 1 (structure). It reads only what the XML states; it
does not interpret citations (that is tools/find_citations.py).

Model of one law (JSON):
{
  "slug": "bgb",                 GII directory name, stable id
  "doknr": "BJNR001950896",
  "jurabk": "BGB", "amtabk": "BGB" | null,
  "title": "Bürgerliches Gesetzbuch",        <langue>
  "kurztitel": ... | null,
  "date": "1896-08-18",          <ausfertigung-datum>
  "fundstelle": "RGBl 1896, 195",
  "stand": [{"typ": "Stand", "text": "zuletzt geändert durch ..."}],
  "kind": "gesetz" | "verordnung" | "bekanntmachung" | "sonstige",
  "units": [ Unit, ... ]         in document order
}
Unit:
{
  "id": 17,                      index in units
  "type": "para" | "art" | "anlage" | "anhang" | "praeambel"
          | "eingangsformel" | "schlussformel" | "inhalt" | "other",
  "label": "823",                normalised designation ("" if none)
  "labels": ["3","4","5","6"],   every designation this unit covers
                                 (ranges "§§ 3 bis 6" expanded when
                                 both ends are plain integers)
  "enbez": "§ 823",              raw designation
  "title": "Schadensersatzpflicht" | null,
  "repealed": true|false,        title or text is "(weggefallen)" etc.
  "ctx": ["Buch 2", "Abschnitt 8", ...],   gliederung path
  "anlageCtx": null | "Anlage 1" | "Art 229"   numbering context: set
                                 for units inside an Anlage, and for §§
                                 inside an Artikel heading when § numbers
                                 restart per Artikel (EGBGB Art 229 § 6);
                                 both: "Anlage 1 > Art 2"
  "absaetze": [ Abs, ... ],
  "footnotes": "plain text" | "",        <fussnoten> (editorial notes)
  "textFootnotes": "plain text" | ""     <Footnotes> inside <text>
}
The law also has "headings": designations printed only as headings
(no own text): EGBGB "Art 248" over its §§, a placeholder "Art 2 bis 6"
for spent amending articles, "Anlage I" of the Einigungsvertrag printed
as chapter norms. Each: {"type", "label", "labels", "anlageCtx",
"title", "repealed", "ctx"}. They are designations that exist; later
layers key them like units (never as duplicates of a unit).
The law also has "footnotes": the head norm's <fussnoten>
("(+++ Textnachweis ... +++)" notes on the whole law).
A <norm> that is a heading (<gliederungseinheit>) is a unit as well when
it carries text or an <enbez>: "Art 3" of the EGBGB is printed as a
heading with the article's text (unit "Art 3", title from the heading),
"Art 229" + "§ 1" is a heading and the first § under it in one norm
(unit "§ 1", the heading in its ctx).
Abs: {"label": "1" | "", "labels": ["1"] | ["2","3","4"] | [],
     "text": "...", "items": [Item, ...],
     "continued": 2,        (only if) unnumbered paragraphs after the
                            numbered one that were merged into it
     "satzMax": 3 | null}   highest official sentence number
                            (<SUP class="Rec">) in the Absatz, if printed
Text: block elements (table cells, list labels, paragraphs) are
separated by one space; <SUP class="Rec"> sentence numbers are left
out of the text.
Item: {"label": "1" | "a" | "aa", "labels": ["1"] | ["3","4","5","6"],
       "text": "...", "items": [...]}  ("3. bis 6. (weggefallen)" is one
       item with label "3" and labels 3 to 6)
  "text" of an Abs or Item is its own text with nested list text
  removed; "fulltext" is everything, for citation search.
"""
import json
from collections import defaultdict
import os
import re
import sys
import xml.etree.ElementTree as ET

WEGGEFALLEN = re.compile(r"^\s*\(?\s*(weggefallen|wegefallen|aufgehoben|gegenstandslos|"
                         r"entfällt|entfallen|gestrichen|-|–|—)\s*\)?\s*\.?\s*$", re.I)
# the same marker as the last part of a title: "(zu § 32) (weggefallen)",
# "Nährstoffvergleich (aufgehoben)"
WEGGEFALLEN_TAIL = re.compile(r"\(\s*(weggefallen|wegefallen|aufgehoben|gegenstandslos|"
                              r"entfallen|gestrichen)\s*\)\s*\.?\s*$", re.I)
DASH_ONLY = re.compile(r"^[\s\-–—.]*$")
# a gliederungsbez that is itself a unit designation
HEADING_DESIG = re.compile(r"^(\(X+\)\s*)?(§§?|Artikel|Art\.?|Anlagen?|Anl\.)\s*\S")
ART_HEADING = re.compile(r"^(Artikel|Art\.?|Unterartikel)\s+\S")


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


# Block-level elements: their text is separated by a space from its
# neighbours. Without this, table cells run together ("§ 5" + "12" in the
# next cell read as "§ 512", "KWG" + "nach" as "KWGnach").
BLOCK_TAGS = {"BR", "P", "DT", "DD", "LA", "entry", "row", "Title",
              "Subtitle", "pre", "Footnote", "table", "DL", "TOC", "Ident"}


def is_satz_number(e):
    """<SUP class="Rec">2</SUP>: an official sentence number (EStG, KStG
    and others print them). Not legal text: kept out of "text" and
    counted in the Absatz's "satzMax"."""
    return e.tag == "SUP" and e.get("class") == "Rec"


def satz_max(el):
    nums = [int(x.text) for x in el.iter("SUP")
            if is_satz_number(x) and (x.text or "").strip().isdigit()]
    return max(nums) if nums else None


def text_of(el, skip=()):
    """All text inside el, whitespace-normalised. Block elements and
    footnote superscripts are separated by spaces; sentence numbers are
    left out. Children whose tag is in `skip` are left out."""
    if el is None:
        return ""
    parts = []

    def walk(e):
        if is_satz_number(e):
            parts.append(" ")
            return
        if e.tag in BLOCK_TAGS or e.tag == "SUP":
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            if c.tag not in skip:
                walk(c)
            if c.tail:
                parts.append(c.tail)
        if e.tag in BLOCK_TAGS:
            parts.append(" ")
    walk(el)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def norm_label(s):
    """'§ 823' -> '823', 'Art 74' -> '74', '§ 5a' -> '5a'."""
    s = re.sub(r"\s+", " ", s or "").strip()
    s = re.sub(r"^\(X+\)\s*", "", s)
    s = re.sub(r"^(§§?|Artikel|Art\.?|Anlagen|Anlage|Anl\.?|Anhänge|Anhang)\s*", "", s)
    # repeated prefixes inside ranges and lists: "1 bis Art 7" -> "1 bis 7"
    s = re.sub(r"((?:\bbis|\bund|\bu\.|,)\s*)(§§?|Artikel|Art\.?|Anlagen|Anlage|Anl\.?)\s*"
               r"(?=[0-9IVX])", r"\1", s)
    # "Anlage 3 (zu § 5)": the parenthesis names the referring provision
    s = re.sub(r"\s*\(zu\b[^)]*\)\s*$", "", s)
    # "Anlage 6 zum Anhang": the Anlage's number is 6; its Anhang is a
    # numbering context where numbers collide (see restart_contexts)
    s = re.sub(r"\s+zu[mr]?\s+(?:Anhang|Anlage)\b.*$", "", s)
    return s.strip()


def unit_type(enbez):
    e = (enbez or "").strip()
    e2 = re.sub(r"^\(X+\)\s*", "", e)
    if e2.startswith("§"):
        return "para"
    if re.match(r"^(Art\.?|Artikel)\s", e2):
        return "art"
    if re.match(r"^(Anlage|Anl\.)", e2):
        return "anlage"
    if re.match(r"^Anh(ang|änge)\b", e2):
        return "anhang"
    if e2.startswith("Präambel"):
        return "praeambel"
    if e2.startswith("Eingangsformel"):
        return "eingangsformel"
    if e2.startswith("Schlussformel"):
        return "schlussformel"
    if re.match(r"^(Inhalt|Übersicht|Gliederung)", e2):
        return "inhalt"
    return "other"


ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roman_value(s):
    """'XIV' -> 14; None if s is not an upper-case Roman numeral."""
    if not s or not re.fullmatch(r"[IVXLC]+", s):
        return None
    total = 0
    for i, ch in enumerate(s):
        v = ROMAN[ch]
        total += -v if i + 1 < len(s) and ROMAN[s[i + 1]] > v else v
    return total


def to_roman(n):
    out = ""
    for v, r in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"),
                 (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out += r
            n -= v
    return out


def expand_range(a, b):
    """Labels covered by 'a bis b'. Integer ends: every integer. Ends with
    a letter suffix ('67 bis 70b', '59a bis 61'): the ends plus every plain
    integer between them (lettered units in between are unknown and not
    listed). Same number ('10a bis 10c'): every letter. Roman ends: every
    numeral. None if the ends are not understood."""
    ma = re.fullmatch(r"(\d+)([a-z]?)", a)
    mb = re.fullmatch(r"(\d+)([a-z]?)", b)
    if ma and mb:
        na, sa, nb, sb = int(ma.group(1)), ma.group(2), int(mb.group(1)), mb.group(2)
        if na == nb:
            if sa and sb and sa <= sb:
                return [str(na) + chr(c) for c in range(ord(sa), ord(sb) + 1)]
            if not sa and sb:
                return [str(na)] + [str(na) + chr(c) for c in range(ord("a"), ord(sb) + 1)]
            return None
        # wide repealed ranges exist: RVO "§§ 537 bis 1160 (weggefallen)"
        if not 0 < nb - na <= 5000:
            return None
        out = [a] + [str(k) for k in range(na + 1, nb + 1)]
        if sb:
            out.append(b)
        return out
    ra, rb = roman_value(a), roman_value(b)
    if ra and rb and 0 < rb - ra <= 100:
        return [to_roman(k) for k in range(ra, rb + 1)]
    return None


def expand_labels(enbez):
    """'§§ 3 bis 6' -> ['3','4','5','6']; '§§ 7, 8' -> ['7','8'];
    '§ 5a' -> ['5a']; '§§ 10a bis 10c' -> ['10a','10b','10c'];
    '§§ 48a, 49 und 49a' -> ['48a','49','49a']; '§§ 26 u. 27' -> ['26','27'];
    'Art 1 bis Art 7' -> ['1',...,'7']; 'Art I bis Art III' -> ['I','II','III'];
    '§§ 67 bis 70b' -> ['67','68','69','70','70b']."""
    lab = norm_label(enbez)
    if not lab:
        return []
    parts = [p.strip() for p in re.split(r"\s*(?:,|\bund\b|\bu\.)\s*", lab) if p.strip()]
    out = []
    for p in parts:
        m = re.fullmatch(r"(\S+)\s*(?:bis|-|–)\s*(\S+)", p)
        if m:
            r = expand_range(m.group(1), m.group(2))
            if r is None:
                return [lab]
            out.extend(r)
        elif re.fullmatch(r"\d+[a-z]{0,2}|[IVXLC]+[a-z]?", p) and len(parts) > 1:
            out.append(p)
        elif len(parts) == 1:
            out.append(p)
        else:
            return [lab]
    return out or [lab]


ITEM_LABEL = re.compile(r"^\s*([0-9]+[a-z]?|[a-z]{1,3}|[ivxlc]+)\s*[.)]?\s*$", re.I)


def parse_dl(dl):
    items = []
    cur = None
    for c in dl:
        if c.tag == "DT":
            lab = text_of(c)
            m = ITEM_LABEL.match(lab)
            cur = {"label": (m.group(1) if m else lab).strip(),
                   "rawLabel": lab, "text": "", "items": []}
            items.append(cur)
        elif c.tag == "DD" and cur is not None:
            own, nested = split_nested(c)
            cur["text"] = own
            cur["items"] = nested
            # "3." + "bis 6. (weggefallen)": one item covering 3 to 6
            m = ITEM_RANGE.match(own)
            if m and cur["label"]:
                cur["labels"] = item_range(cur["label"], m.group(2)) or [cur["label"]]
    for it in items:
        it.setdefault("labels", [it["label"]] if it["label"] else [])
    return items


ITEM_RANGE = re.compile(r"^(bis|-|–)\s*(\d+[a-z]{0,2}|[a-z]{1,3})\s*[.)]")


def item_range(a, b):
    """'3','6' -> 3..6; 'a','f' -> a..f; 'aa','cc' -> aa,bb,cc."""
    r = expand_range(a, b)
    if r:
        return r
    if re.fullmatch(r"[a-z]", a) and re.fullmatch(r"[a-z]", b) and a < b:
        return [chr(c) for c in range(ord(a), ord(b) + 1)]
    if re.fullmatch(r"([a-z])\1", a) and re.fullmatch(r"([a-z])\1", b) and a < b:
        return [chr(c) * 2 for c in range(ord(a[0]), ord(b[0]) + 1)]
    return None


def split_nested(el):
    """Own text of el (nested DL removed) and the nested items."""
    nested = []
    parts = []

    def walk(e, top):
        if e.tag == "DL" and not top:
            nested.extend(parse_dl(e))
            parts.append(" … ")
            return
        if is_satz_number(e):
            parts.append(" ")
            return
        if e.tag in BLOCK_TAGS or e.tag == "SUP":
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c, False)
            if c.tail:
                parts.append(c.tail)
        if e.tag in BLOCK_TAGS and not top:
            parts.append(" ")
    walk(el, True)
    return re.sub(r"\s+", " ", "".join(parts)).strip(), nested


ABS_RE = re.compile(r"^\((\d+[a-z]?)\)(?:\s*(bis|und|u\.|,|-|–)\s*\((\d+[a-z]?)\))?\s*")


def parse_content(content):
    """Content element -> list of Abs.
    "(2) bis (4) (weggefallen)" is one Abs with label "2" and labels
    ["2","3","4"]; an Absatz printed as its number only ("(1)" with no
    text, text not reproduced) is kept with empty text."""
    out = []
    if content is None:
        return out

    def add(a):
        # A paragraph without "(n)" after a numbered Absatz continues that
        # Absatz (text after a list or table, a table inside the Absatz).
        prev = out[-1] if out else None
        if prev is not None and prev["label"] and not a["label"]:
            prev["text"] = (prev["text"] + " " + a["text"]).strip()
            prev["fulltext"] = (prev["fulltext"] + " " + a["fulltext"]).strip()
            prev["items"] = prev["items"] + a["items"]
            sm = [x for x in (prev.get("satzMax"), a.get("satzMax")) if x]
            prev["satzMax"] = max(sm) if sm else None
            prev["continued"] = prev.get("continued", 0) + 1
            return
        out.append(a)
    for p in content:
        if p.tag not in ("P",):
            # tables, pre etc. are kept as unlabelled text
            t = text_of(p)
            if t:
                add({"label": "", "labels": [], "text": t, "items": [], "fulltext": t,
                     "satzMax": satz_max(p)})
            continue
        own, nested = split_nested(p)
        full = text_of(p)
        m = ABS_RE.match(own)
        label, labels = "", []
        if m:
            label = m.group(1)
            labels = [label]
            if m.group(3):
                if m.group(2) in ("bis", "-", "–"):
                    labels = expand_range(m.group(1), m.group(3)) or [label, m.group(3)]
                else:
                    labels = [label, m.group(3)]
            own = own[m.end():]
            full = ABS_RE.sub("", full, count=1)
        if not own and not nested and not label:
            continue
        add({"label": label, "labels": labels, "text": own, "items": nested,
             "fulltext": full, "satzMax": satz_max(p)})
    return out


def law_kind(title, jurabk):
    t = (title or "").lower()
    if "verordnung" in t or (jurabk or "").endswith("V"):
        return "verordnung"
    if "bekanntmachung" in t:
        return "bekanntmachung"
    if "gesetz" in t or "gesetzbuch" in t or "ordnung" in t:
        return "gesetz"
    return "sonstige"


def parse_file(path, slug, root=None):
    """Parse one GII XML file. root: an already parsed root element of
    path (optional, saves a second parse for callers that need the XML)."""
    if root is None:
        root = ET.parse(path).getroot()
    norms = root.findall("norm")
    if not norms:
        raise RuntimeError("no norm")
    head = norms[0].find("metadaten")
    law = {
        "slug": slug,
        "doknr": norms[0].get("doknr"),
        "builddate": norms[0].get("builddate"),
        "jurabk": (head.findtext("jurabk") or "").strip(),
        "amtabk": (head.findtext("amtabk") or "").strip() or None,
        "title": text_of(head.find("langue")),
        "kurztitel": text_of(head.find("kurzue")) or None,
        "date": head.findtext("ausfertigung-datum"),
        "fundstelle": " ".join(filter(None, [head.findtext("fundstelle/periodikum"),
                                             head.findtext("fundstelle/zitstelle")])),
        "stand": [{"typ": s.findtext("standtyp"), "text": text_of(s.find("standkommentar"))}
                  for s in head.findall("standangabe")],
        "preambleText": text_of(norms[0].find("textdaten/text")),
        # notes on the whole law: "(+++ Textnachweis ... +++)" etc.
        "footnotes": text_of(norms[0].find("textdaten/fussnoten")),
    }
    law["kind"] = law_kind(law["title"], law["jurabk"])
    units = []
    headings = []
    ctx = []  # list of (kennzahl, "bez title", bez)
    anlage = None
    for n in norms[1:]:
        md = n.find("metadaten")
        g = md.find("gliederungseinheit")
        enbez = text_of(md.find("enbez"))
        title = text_of(md.find("titel")) or None
        unit_ctx = None
        if g is not None:
            kz = g.findtext("gliederungskennzahl") or ""
            bez = text_of(g.find("gliederungsbez"))
            tit = text_of(g.find("gliederungstitel"))
            has_text = bool(text_of(n.find("textdaten/text")))
            # A § norm may repeat its enclosing Artikel as gliederungseinheit
            # with the kennzahl of a heading already open (Rentenüberleitungs-
            # gesetz: "Art 2" + kennzahl of "Erster Abschnitt" + "§ 2"). That
            # is not a new heading.
            repeat = bool(enbez) and any(c[0] == kz or c[2] == bez for c in ctx)
            if not repeat:
                ctx = [c for c in ctx if kz.startswith(c[0]) and len(c[0]) < len(kz)]
                ctx.append((kz, (bez + (" " + tit if tit else "")).strip(), bez))
                # a gliederungseinheit named Anlage opens an Anlage context
                anlage = bez if re.match(r"^Anlage", bez or "") else (
                    anlage if any(c[1].startswith("Anlage") for c in ctx) else None)
            # A heading norm may carry text: EGBGB "Art 3" is a heading with
            # the article's text, "Art 229" + "§ 1" is a heading and the
            # first § under it in one norm. Such norms are units as well.
            if not enbez and not has_text:
                if HEADING_DESIG.match(bez or "") and not repeat:
                    # a designation printed only as a heading: EGBGB "Art 248"
                    # over its §§, a textless placeholder "Art 2 bis 6" for
                    # spent amending articles. It exists; it has no text.
                    ht = unit_type(bez)
                    if ht in ("para", "art", "anlage", "anhang"):
                        outer = [c for c in ctx[:-1]]
                        headings.append({
                            "type": ht, "label": norm_label(bez),
                            "labels": expand_labels(bez),
                            "anlageCtx": anlage if ht != "anlage" and anlage != bez else None,
                            "title": tit or None,
                            "repealed": bool(tit and (WEGGEFALLEN.match(tit)
                                                      or WEGGEFALLEN_TAIL.search(tit))),
                            "ctx": [c[1] for c in outer], "doknr": n.get("doknr")})
                continue
            if not enbez:
                if HEADING_DESIG.match(bez or ""):
                    enbez, title = bez, tit or None   # the heading is the unit
                    unit_ctx = ctx[:-1]
                else:
                    title = (bez + (" " + tit if tit else "")).strip() or None
        content = n.find("textdaten/text/Content")
        absaetze = parse_content(content)
        if content is None:
            t = text_of(n.find("textdaten/text"), skip=("Footnotes",))
            if t:
                absaetze = [{"label": "", "labels": [], "text": t, "items": [],
                             "fulltext": t}]
        body = " ".join(a["fulltext"] for a in absaetze).strip()
        repealed = bool(
            (title and WEGGEFALLEN.match(title) and len(body) < 80)
            or (not title and body and WEGGEFALLEN.match(body))
            or (title is None and not body and enbez.startswith("(XXXX)"))
            # a titled unit whose whole text is a repeal marker; a bare dash
            # under a title marks text not reproduced, not a repeal
            or (title and body and WEGGEFALLEN.match(body) and not DASH_ONLY.match(body))
            or (title and WEGGEFALLEN_TAIL.search(title) and len(body) < 80))
        if title and WEGGEFALLEN.match(title) and not body:
            repealed = True
        ut = unit_type(enbez)
        uctx = ctx if unit_ctx is None else unit_ctx
        arts = [c[2] for c in uctx if ART_HEADING.match(c[2] or "")]
        u = {
            "id": len(units),
            "doknr": n.get("doknr"),
            "type": ut,
            "label": norm_label(enbez) if ut in ("para", "art", "anlage", "anhang") else "",
            "labels": expand_labels(enbez) if ut in ("para", "art", "anlage", "anhang") else [],
            "enbez": enbez,
            "title": title,
            "repealed": repealed,
            "ctx": [c[1] for c in uctx],
            "anlageCtx": anlage if ut != "anlage" else None,
            "absaetze": absaetze,
            "footnotes": text_of(n.find("textdaten/fussnoten")),
            # footnotes printed inside the text (<Footnotes> next to
            # <Content>): "Amtlicher Hinweis", pending amendments
            "textFootnotes": text_of(n.find("textdaten/text/Footnotes")),
            "_art": arts[-1] if arts and ut == "para" else None,
        }
        units.append(u)
    # §§ inside Artikel headings (EGBGB "Art 229 § 6", Mantelverordnungen
    # "Art 2 § 1") restart their numbering in each Artikel. When labels
    # collide across Artikel, the Artikel becomes the numbering context.
    owners = {}
    collide = False
    for u in units:
        if u["_art"]:
            for lab in u["labels"]:
                key = (u["anlageCtx"], lab)
                if owners.setdefault(key, u["_art"]) != u["_art"]:
                    collide = True
    for u in units:
        art = u.pop("_art")
        if collide and art:
            u["anlageCtx"] = (u["anlageCtx"] + " > " if u["anlageCtx"] else "") + art
    restart_contexts(units)
    # Anlage I of the Einigungsvertrag is printed as chapter norms
    # ("Anlage I Kap III C III"): the Anlage itself exists as a heading.
    have = {(u["anlageCtx"], u["type"], lab) for u in units for lab in u["labels"]}
    have |= {(h["anlageCtx"], h["type"], lab) for h in headings for lab in h["labels"]}
    for u in units:
        if u["type"] in ("anlage", "anhang"):
            m = re.match(r"^(\S+)\s+(?:Kap|Kapitel|Teil|Abschnitt|Abschn)\b", u["label"] or "")
            if m and (u["anlageCtx"], u["type"], m.group(1)) not in have:
                have.add((u["anlageCtx"], u["type"], m.group(1)))
                headings.append({"type": u["type"], "label": m.group(1),
                                 "labels": [m.group(1)], "anlageCtx": u["anlageCtx"],
                                 "title": None, "repealed": False, "ctx": u["ctx"],
                                 "doknr": None, "partsPrintedAs": u["enbez"]})
    law["units"] = units
    law["headings"] = headings
    return law


def restart_contexts(units):
    """Numbering that restarts inside a law gets a context, as "Art 229"
    does for §§ under EGBGB Artikel: VerkFinG numbers its Artikel afresh
    in each Abschnitt; LwAltschV has two Anhänge, each with its own
    Anlagen 1 to 4.3. Applied only where designations collide, every
    colliding unit sits in a different container, and at least two
    containers start their own numbering at 1 (so a stray duplicate in
    an otherwise continuous numbering is left alone)."""
    def container_gl(u):
        top = (u["ctx"] or [None])[0]
        if not top:
            return None
        m = re.match(r"^(\S+\s+[\dIVXLC]+[a-z]?\.?)(?:\s|$)", top)
        return m.group(1) if m else top
    n_anhang = 0
    cont_an = {}
    cur = None
    for u in units:
        if u["type"] == "anhang":
            n_anhang += 1
            cur = "Anhang " + (u["label"] or f"#{n_anhang}")
        elif u["type"] == "anlage":
            cont_an[u["id"]] = cur
    for kinds, cont in ((("para", "art"), container_gl),
                        (("anlage",), lambda u: cont_an.get(u["id"]))):
        groups = defaultdict(list)
        for u in units:
            if u["type"] in kinds:
                for lab in u["labels"]:
                    groups[(u["anlageCtx"], u["type"], lab)].append(u)
        coll = [g for g in groups.values() if len(g) > 1]
        if not coll:
            continue
        ok = all(len({cont(u) for u in g}) == len(g) and all(cont(u) for u in g) for g in coll)
        starts = {cont(u) for g in groups.values() for u in g if "1" in u["labels"]}
        if not ok or len(starts) < 2:
            continue
        for u in units:
            c = cont(u)
            if u["type"] in kinds and c:
                u["anlageCtx"] = (u["anlageCtx"] + " > " if u["anlageCtx"] else "") + c


def main():
    d = data_dir()
    rawdir = os.path.join(d, "raw", "gii")
    outdir = os.path.join(d, "model")
    os.makedirs(outdir, exist_ok=True)
    only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
    files = sorted(f for f in os.listdir(rawdir) if f.endswith(".xml") and f != "gii-toc.xml")
    index, errors = [], {}
    for f in files:
        slug = f[:-4]
        if only and slug not in only:
            continue
        try:
            law = parse_file(os.path.join(rawdir, f), slug)
        except Exception as e:  # noqa: BLE001
            errors[slug] = repr(e)
            continue
        with open(os.path.join(outdir, slug + ".json"), "w", encoding="utf-8") as fh:
            json.dump(law, fh, ensure_ascii=False)
        index.append({
            "slug": slug, "jurabk": law["jurabk"], "amtabk": law["amtabk"],
            "title": law["title"], "kurztitel": law["kurztitel"], "kind": law["kind"],
            "date": law["date"], "doknr": law["doknr"],
            "units": [[u["type"], u["label"], u["labels"], u["repealed"],
                       u["anlageCtx"]] for u in law["units"]],
        })
    if not only:
        with open(os.path.join(outdir, "index.json"), "w", encoding="utf-8") as fh:
            json.dump({"laws": index, "errors": errors}, fh, ensure_ascii=False)
    print(f"parsed {len(index)} laws, {len(errors)} errors", file=sys.stderr)
    for k, v in list(errors.items())[:20]:
        print("  ERR", k, v, file=sys.stderr)


if __name__ == "__main__":
    main()
