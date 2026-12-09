"""Read the entries of an Inhaltsübersicht (table of contents) unit.

Helper of tools/check_structure.py. GII prints a table of contents in
several shapes: <TOC> with <Ident>/<Title> headings and two-column
tables, <Content> with tables, definition lists (<DL>) or preformatted
text. This module turns any of them into lines and the lines into
entries:

  {"kind": "unit", "type": "para"|"art"|"anlage", "enbez": "§ 4a",
   "labels": ["4a"], "title": "Zugang zur Erwerbstätigkeit",
   "line": raw line}
  {"kind": "heading", "text": "Abschnitt 2 Einreise"}

Only what the TOC prints is read; nothing is inferred.
"""
import re

import parse_gii as P

BLOCK = {"P", "Ident", "Title", "Subtitle", "pre", "DL", "table", "tgroup",
         "tbody", "thead", "TOC", "Content", "LA", "Footnotes", "Footnote"}


def _text(el):
    """Text of el with BR as space."""
    return P.text_of(el)


def _br_parts(el):
    """Text of el split at <BR/>, empty parts dropped."""
    parts, cur = [], []

    def walk(e):
        if e.tag == "BR":
            parts.append("".join(cur))
            cur.clear()
        if e.text:
            cur.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                cur.append(c.tail)
    walk(el)
    parts.append("".join(cur))
    return [re.sub(r"\s+", " ", p).strip() for p in parts if p.strip()]


def toc_lines(el):
    """Linearise a TOC element into (line, origin) pairs. origin is
    'row' (a table row; cells joined by ' | '), 'ident'/'title' (TOC
    heading elements) or 'text' (P, pre, DL)."""
    out = []
    cur = []

    def flush(origin="text"):
        t = re.sub(r"\s+", " ", "".join(cur)).strip()
        if t:
            out.append((t, origin))
        cur.clear()

    def walk(e):
        tag = e.tag
        if tag == "row":
            flush()
            cells = [_text(c) for c in e if c.tag == "entry"]
            # one row may hold several entries: "§ 56<BR/>§ 57" next to
            # "title 56<BR/>title 57"
            split = [_br_parts(c) for c in e if c.tag == "entry"]
            if (len(split) >= 2 and len(split[0]) > 1 and len(split[0]) == len(split[-1])
                    and all(re.match(r"^(§|Art|Anl)", x) for x in split[0])):
                for i in range(len(split[0])):
                    out.append((" | ".join(p[i] if i < len(p) else "" for p in split), "row"))
                return
            lead = 0
            while lead < len(cells) - 1 and not cells[lead].strip():
                lead += 1  # spacer cells that indent an entry
            if re.match(r"^(§|Art|Anl)", cells[lead].strip()):
                cells = cells[lead:]
            line = " | ".join(cells).rstrip(" |").lstrip()
            if line.strip("| "):
                out.append((line, "row"))
            return
        if tag in ("Ident", "Title", "Subtitle"):
            flush()
            t = _text(e)
            if t:
                out.append((t, "ident" if tag == "Ident" else "title"))
            return
        if tag == "Footnotes":
            flush()
            return
        if tag == "DT":
            flush()
            cur.append(_text(e) + " ")
            return
        if tag == "BR":
            flush()
        if tag in BLOCK:
            flush()
        if e.text:
            if tag == "pre" or "\n" in e.text:
                pieces = e.text.split("\n")
                for i, piece in enumerate(pieces):
                    if i:
                        flush()
                    cur.append(piece)
            else:
                cur.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                pieces = c.tail.split("\n")
                for i, piece in enumerate(pieces):
                    if i:
                        flush()
                    cur.append(piece)
        if tag in BLOCK:
            flush()

    walk(el)
    flush()
    return out


ORD = (r"(?:Erste[rs]?|Zweite[rs]?|Dritte[rs]?|Vierte[rs]?|Fünfte[rs]?|Sechste[rs]?|"
       r"Siebente[rs]?|Siebte[rs]?|Achte[rs]?|Neunte[rs]?|Zehnte[rs]?|Elfte[rs]?|"
       r"Zwölfte[rs]?|[A-ZÄÖÜ][a-zäöü]+(?:zehnte|zigste|ßigste)[rs]?)")
LEVEL = (r"(?:Buch|Teil|Kapitel|Abschnitt|Unterabschnitt|Titel|Untertitel|"
         r"Hauptstück|Unterkapitel|Sachgebiet|Gruppe)")
HEADING_RE = re.compile(
    r"^(?:" + ORD + r"\s+" + LEVEL + r"\b|" + LEVEL +
    r"\s+(?:\d+[a-z]?|[IVXLC]+[a-z]?|[A-Z])\b\.?|[A-Z]\.\s|[IVXLC]+\.\s)")
LAB = r"(?:\d+(?:[a-z]{1,3}|[A-Z]{1,2}(?![a-zäöüß]))?(?:\.\d+[a-z]?)?|[IVXLC]+[a-z]?)"
SEP = r"\s*(?:bis|und|u\.|,|-|–)\s*(?:§§?\s*|Art\.?\s*|Artikel\s*|Anlagen?\s*)?"
UNIT_RE = re.compile(
    r"^(?P<pref>§§?|Artikel|Art\.?|Anlagen|Anlage|Anl\.)\s*"
    r"(?P<lab>" + LAB + r"(?:" + SEP + LAB + r")*)?"
    r"(?P<rest>(?:\s|$|[:.)|]).*)$")
TRAIL_RE = re.compile(
    r"^(?P<rest>.+?)\s*(?:\.{3,}|…+)\s*(?P<pref>§§?|Artikel|Art\.?)\s*"
    r"(?P<lab>" + LAB + r"(?:" + SEP + LAB + r")*)\s*$")
FOOTMARK = re.compile(r"(\s*\*+|\s*\d+\))$")


def _type(pref):
    if pref.startswith("§"):
        return "para"
    if pref.startswith("Art"):
        return "art"
    return "anlage"


def _entry(pref, lab, title, line):
    lab = (lab or "").strip()
    # a roman "label" right after § is not a designation
    if pref.startswith("§") and not re.match(r"\d", lab):
        return None
    if not lab and not pref.startswith("Anl"):
        return None
    enbez = pref + (" " + lab if lab else "")
    title = re.sub(r"^[\s:.|]+", "", title).strip()
    title = FOOTMARK.sub("", title).strip()
    typ = _type(pref)
    labels = P.expand_labels(enbez) if lab else []
    return {"kind": "unit", "type": typ, "enbez": enbez, "labels": labels,
            "label": P.norm_label(enbez), "title": title, "line": line}


def toc_entries(el):
    """Entries of the TOC element el (see module docstring)."""
    entries = []
    last = None
    for line, origin in toc_lines(el):
        clean = line.strip()
        m = UNIT_RE.match(clean)
        if m and (m.group("lab") or m.group("pref").startswith("Anl")):
            e = _entry(m.group("pref"), m.group("lab"), m.group("rest"), line)
            if e:
                entries.append(e)
                last = e
                continue
        if origin == "row" and " | " in clean:
            # "Steuerberechtigte | § 1": title first, designation in the last cell
            cells = [c.strip() for c in clean.split(" | ")]
            m = re.fullmatch(r"(§|Art\.?|Artikel|Anlage)\s*(" + LAB + r")", cells[-1])
            title = " ".join(c for c in cells[:-1] if c)
            if m and title and not re.search(r"\.{3,}|…", title):
                e = _entry(m.group(1), m.group(2), title, line)
                if e:
                    entries.append(e)
                    last = e
                    continue
        m = TRAIL_RE.match(clean)
        if m:
            e = _entry(m.group("pref"), m.group("lab"), m.group("rest"), line)
            if e:
                entries.append(e)
                last = e
                continue
        if origin == "ident" or HEADING_RE.match(clean):
            last = {"kind": "heading", "text": clean, "line": line}
            entries.append(last)
            continue
        if origin == "title":
            if last is not None and last["kind"] == "heading":
                last["text"] += " " + clean
            continue
        # continuation line: a wrapped title. A table row holds a whole
        # entry, so a row that is not an entry is a heading or a spacer.
        if origin == "row":
            last = {"kind": "heading", "text": clean.strip("| "), "line": line}
            entries.append(last)
            continue
        if last is not None and last["kind"] == "unit":
            last["title"] = (last["title"] + " " + clean).strip()
        elif last is not None and last["kind"] == "heading":
            last["text"] += " " + clean
    return entries
