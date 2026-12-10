#!/usr/bin/env python3
"""Provision text straight from the official GII XML, for the rules pilot.

The quote check of the rules layer must not depend on the structural
model it is checking against, so this module reads `raw/gii/<slug>.xml`
itself. It finds the body <norm> whose <enbez> is "§ 823" / "Art 1",
and returns the text of the whole unit, of one Absatz ("(2) ..."), or of
one list item (Nummer "4a." under Absatz 1), with tags stripped and
whitespace collapsed. Footnotes and headings are not part of the text.

Sentence (Satz) splitting is a heuristic, as everywhere in this project
(docs/SCHEMA.md): split after ". ", "? ", "! " before a capital letter,
except after an ordinal number ("18. Lebensjahr") or a citation
abbreviation ("Abs.", "Nr.", "Art."). It is used only for the
executable Satz check, never for a kernel-checked claim.
"""
import os
import re
import xml.etree.ElementTree as ET

ABS_START = re.compile(r"^\((\d+[a-z]?)\)\s*")


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def text_of(el):
    """Text of an element, tags stripped; <BR/>, list terms and list
    entries separated by a space."""
    parts = []

    def walk(e):
        if e.tag in ("BR", "DT", "DD", "LA", "P"):
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                parts.append(c.tail)
        if e.tag in ("DT", "DD", "LA", "P"):
            parts.append(" ")
    walk(el)
    return norm_ws("".join(parts))


def enbez_of(kind, label):
    return ("§ " if kind == "para" else "Art ") + label


_cache = {}


def load_law(slug):
    if slug not in _cache:
        path = os.path.join(data_dir(), "raw", "gii", slug + ".xml")
        _cache[slug] = ET.parse(path).getroot()
    return _cache[slug]


def find_norm(slug, kind, label):
    """The first body <norm> with this designation (Anlage norms carry a
    gliederung context; the slice has none, and the first match in
    document order is the body unit)."""
    want = enbez_of(kind, label)
    for n in load_law(slug).iter("norm"):
        e = n.find("metadaten/enbez")
        if e is not None and norm_ws(e.text) == want:
            return n
    return None


def content_of(norm):
    return norm.find("textdaten/text/Content")


def absaetze(norm):
    """[(label, [P elements])] in order. A <P> that starts with "(n)"
    opens Absatz n; a <P> without a number continues the current one.
    A unit with no numbered <P> is one Absatz with label ""."""
    out = []
    c = content_of(norm)
    if c is None:
        return out
    for p in c.findall("P"):
        t = text_of(p)
        m = ABS_START.match(t)
        if m:
            out.append([m.group(1), [p]])
        elif out:
            out[-1][1].append(p)
        else:
            out.append(["", [p]])
    return out


def unit_text(slug, kind, label):
    n = find_norm(slug, kind, label)
    if n is None:
        return None
    c = content_of(n)
    return text_of(c) if c is not None else ""


def item_text(ps, labels):
    """Text of the list item reached by `labels` (["4a"], ["1", "b"])
    under the given <P> elements, or None."""
    def search(els, labs):
        for el in els:
            for dl in el.iter("DL"):
                kids = list(dl)
                for i, k in enumerate(kids):
                    if k.tag == "DT" and norm_ws(k.text or "").rstrip(".)") == labs[0]:
                        dd = kids[i + 1] if i + 1 < len(kids) else None
                        if dd is None:
                            return None
                        if len(labs) == 1:
                            return text_of(dd)
                        return search([dd], labs[1:])
        return None
    return search(ps, labels)


def path_text(slug, kind, label, path):
    """Text at a layer-1 path: "" (whole unit), "abs:2", "abs:1/nr:4a",
    "nr:3". The Absatz number "(2)" is stripped from the front."""
    n = find_norm(slug, kind, label)
    if n is None:
        return None
    if path == "":
        return unit_text(slug, kind, label)
    parts = [p.split(":", 1) for p in path.split("/")]
    if parts[0][0] == "abs":
        for lab, ps in absaetze(n):
            if lab == parts[0][1]:
                if len(parts) == 1:
                    return ABS_START.sub("", norm_ws(" ".join(text_of(p) for p in ps)), count=1)
                return item_text(ps, [q[1] for q in parts[1:]])
        return None
    c = content_of(n)
    return item_text([c], [q[1] for q in parts]) if c is not None else None


ABBREV = ("Abs", "Nr", "Art", "Buchst", "Satz", "S", "bzw", "vgl", "z.B", "Ziff")


def sentences(text):
    """Heuristic sentence split (see module docstring)."""
    out, start = [], 0
    for m in re.finditer(r"[.?!]\s+(?=[A-ZÄÖÜ])", text):
        before = text[start:m.start()]
        last = re.split(r"\s", before)[-1] if before else ""
        if re.fullmatch(r"\d+", last) or last in ABBREV:
            continue
        out.append(text[start:m.start() + 1].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


def satz_text(text, satz):
    """The sentences named by `satz` ("2", "1-3"), joined, or None if the
    heuristic split has fewer sentences."""
    if not satz:
        return text
    ss = sentences(text)
    if "-" in satz:
        a, b = (int(x) for x in satz.split("-"))
    else:
        a = b = int(satz)
    if b > len(ss):
        return None
    return " ".join(ss[a - 1:b])
