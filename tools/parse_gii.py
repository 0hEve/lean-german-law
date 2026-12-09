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
  "type": "para" | "art" | "anlage" | "praeambel" | "eingangsformel"
          | "schlussformel" | "inhalt" | "other",
  "label": "823",                normalised designation ("" if none)
  "labels": ["3","4","5","6"],   every designation this unit covers
                                 (ranges "§§ 3 bis 6" expanded when
                                 both ends are plain integers)
  "enbez": "§ 823",              raw designation
  "title": "Schadensersatzpflicht" | null,
  "repealed": true|false,        title or text is "(weggefallen)" etc.
  "ctx": ["Buch 2", "Abschnitt 8", ...],   gliederung path
  "anlageCtx": null | "Anlage 1"  set for units inside an Anlage
  "absaetze": [ Abs, ... ],
  "footnotes": "plain text" | ""
}
Abs: {"label": "1" | "", "text": "...", "items": [Item, ...]}
Item: {"label": "1" | "a" | "aa", "text": "...", "items": [...]}
  "text" of an Abs or Item is its own text with nested list text
  removed; "fulltext" is everything, for citation search.
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

WEGGEFALLEN = re.compile(r"^\s*\(?\s*(weggefallen|aufgehoben|gegenstandslos|"
                         r"entfällt|-)\s*\)?\s*\.?\s*$", re.I)


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.expanduser(
        "~/Documents/coding/lean-german-law-data")


def text_of(el):
    """All text inside el, whitespace-normalised, BR -> space."""
    if el is None:
        return ""
    parts = []

    def walk(e):
        if e.tag in ("BR",):
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                parts.append(c.tail)
    walk(el)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def norm_label(s):
    """'§ 823' -> '823', 'Art 74' -> '74', '§ 5a' -> '5a'."""
    s = re.sub(r"\s+", " ", s or "").strip()
    s = re.sub(r"^\(X+\)\s*", "", s)
    s = re.sub(r"^(§§?|Art\.?|Artikel|Anlage|Anl\.?)\s*", "", s)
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
    if e2.startswith("Präambel"):
        return "praeambel"
    if e2.startswith("Eingangsformel"):
        return "eingangsformel"
    if e2.startswith("Schlussformel"):
        return "schlussformel"
    if e2.startswith("Inhaltsübersicht") or e2.startswith("Inhaltsverzeichnis"):
        return "inhalt"
    return "other"


def expand_labels(enbez):
    """'§§ 3 bis 6' -> ['3','4','5','6']; '§§ 7, 8' -> ['7','8'];
    '§ 5a' -> ['5a']; '§§ 10a bis 10c' -> ['10a','10b','10c']."""
    lab = norm_label(enbez)
    m = re.match(r"^(\d+)\s*(?:bis|-|–)\s*(\d+)$", lab)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if 0 <= b - a <= 500:
            return [str(k) for k in range(a, b + 1)]
    m = re.match(r"^(\d+)([a-z])\s*(?:bis|-|–)\s*(\d+)([a-z])$", lab)
    if m and m.group(1) == m.group(3) and m.group(2) <= m.group(4):
        return [m.group(1) + chr(c) for c in range(ord(m.group(2)), ord(m.group(4)) + 1)]
    m = re.match(r"^(\d+[a-z]?)\s*(?:und|,)\s*(\d+[a-z]?)$", lab)
    if m:
        return [m.group(1), m.group(2)]
    return [lab] if lab else []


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
    return items


def split_nested(el):
    """Own text of el (nested DL removed) and the nested items."""
    nested = []
    parts = []

    def walk(e, top):
        if e.tag == "DL" and not top:
            nested.extend(parse_dl(e))
            parts.append(" … ")
            return
        if e.tag == "BR":
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c, False)
            if c.tail:
                parts.append(c.tail)
    walk(el, True)
    return re.sub(r"\s+", " ", "".join(parts)).strip(), nested


ABS_RE = re.compile(r"^\((\d+[a-z]?)\)\s*")


def parse_content(content):
    """Content element -> list of Abs."""
    out = []
    if content is None:
        return out
    for p in content:
        if p.tag not in ("P",):
            # tables, pre etc. are kept as unlabelled text
            t = text_of(p)
            if t:
                out.append({"label": "", "text": t, "items": [], "fulltext": t})
            continue
        own, nested = split_nested(p)
        full = text_of(p)
        m = ABS_RE.match(own)
        label = ""
        if m:
            label = m.group(1)
            own = own[m.end():]
            full = ABS_RE.sub("", full, count=1)
        if not own and not nested:
            continue
        out.append({"label": label, "text": own, "items": nested, "fulltext": full})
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


def parse_file(path, slug):
    tree = ET.parse(path)
    root = tree.getroot()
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
    }
    law["kind"] = law_kind(law["title"], law["jurabk"])
    units = []
    ctx = []  # list of (kennzahl, bez)
    anlage = None
    for n in norms[1:]:
        md = n.find("metadaten")
        g = md.find("gliederungseinheit")
        if g is not None:
            kz = g.findtext("gliederungskennzahl") or ""
            bez = text_of(g.find("gliederungsbez"))
            tit = text_of(g.find("gliederungstitel"))
            ctx = [c for c in ctx if kz.startswith(c[0]) and len(c[0]) < len(kz)]
            ctx.append((kz, (bez + (" " + tit if tit else "")).strip()))
            # a gliederungseinheit named Anlage opens an Anlage context
            anlage = bez if re.match(r"^Anlage", bez or "") else (
                anlage if any(c[1].startswith("Anlage") for c in ctx) else None)
            continue
        enbez = text_of(md.find("enbez"))
        title = text_of(md.find("titel")) or None
        content = n.find("textdaten/text/Content")
        absaetze = parse_content(content)
        if content is None:
            t = text_of(n.find("textdaten/text"))
            if t:
                absaetze = [{"label": "", "text": t, "items": [], "fulltext": t}]
        body = " ".join(a["fulltext"] for a in absaetze).strip()
        repealed = bool(
            (title and WEGGEFALLEN.match(title) and len(body) < 80)
            or (not title and body and WEGGEFALLEN.match(body))
            or (title is None and not body and enbez.startswith("(XXXX)")))
        if title and WEGGEFALLEN.match(title) and not body:
            repealed = True
        ut = unit_type(enbez)
        u = {
            "id": len(units),
            "doknr": n.get("doknr"),
            "type": ut,
            "label": norm_label(enbez) if ut in ("para", "art", "anlage") else "",
            "labels": expand_labels(enbez) if ut in ("para", "art", "anlage") else [],
            "enbez": enbez,
            "title": title,
            "repealed": repealed,
            "ctx": [c[1] for c in ctx],
            "anlageCtx": anlage if ut != "anlage" else None,
            "absaetze": absaetze,
            "footnotes": text_of(n.find("textdaten/fussnoten")),
        }
        units.append(u)
    law["units"] = units
    return law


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
