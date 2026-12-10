#!/usr/bin/env python3
"""Parse NeuRIS LegalDocML.de into the same structural model as GII.

Input:  $DELAW_DATA/raw/neuris/docs/<key>/regelungstext-1.xml
        $DELAW_DATA/raw/neuris/docs/<key>/anlage-regelungstext-N.xml
        $DELAW_DATA/raw/neuris/docs/<key>/expression.json
        (written by tools/fetch_neuris.py)
Output: $DELAW_DATA/model-neuris/<key>.json   one law
        $DELAW_DATA/model-neuris/index.json   every law: ids, names, units

The unit model is the one documented in tools/parse_gii.py; the
designation helpers (unit_type, norm_label, expand_labels, the
"(weggefallen)" test) are imported from there, so both sources are
labelled by the same code. Differences in the law-level fields:

  "key": "bgbl-1_1975_s1760"     work ELI without eli/bund/, "/" -> "_"
  "eli": "eli/bund/bgbl-1/1975/s1760"           work
  "expression": "eli/bund/bgbl-1/1975/s1760/1998-01-29/10/deu"
  "manifestation": "2026-11-26"  generation date of the file
  "jurabk": risAbbreviation (juris abbreviation, the GII jurabk)
  "amtabk": amtliche Abkürzung from the long title, or null
  "abbreviation": the API's abbreviation (official, else RIS)
  "title", "kurztitel", "date" (Ausfertigung), "fundstelle"
  "stand": [{"typ": "Stand", "text": ...}]  from expression.json
           standangabe (+ standDerDokumentarischenBearbeitung)
  "fullCitation": the API's full citation

Text: footnote bodies (akn:authorialNote), footnote markers (akn:ref to
a "...fnote..." target) and official sentence numbers (akn:sup
refersTo="satzzahl-amtlich") are not part of the text.

Mapping LegalDocML -> units:
  akn:article                 -> unit (enbez = akn:num, title = akn:heading)
  akn:paragraph               -> Abs (label from "(1)")
  akn:blockList/akn:item      -> Item (label from "1.", "a)", "aa)")
  book/part/chapter/section/title/subtitle/... with akn:num -> ctx
  akn:preamble formula "eingangsformel"  -> unit "Eingangsformel"
  other akn:preamble content             -> unit "Präambel"
  akn:conclusions formula "schlussformel" -> unit "Schlussformel"
  anlage-regelungstext-N.xml  -> unit type from its number ("Anlage 1",
      "Anhang 2"); title = bezug + heading, as GII prints it. akn:article
      elements inside an Anlage become units with anlageCtx set.
  footnotes: akn:authorialNote text inside the article, and akn:note
      elements of the meta block whose placementBase points into it.
      Footnote bodies and footnote markers (akn:ref to a "...fnote..."
      target) are not part of the unit text, as in GII.
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_gii import (ABS_RE, ART_HEADING, DASH_ONLY, HEADING_DESIG, ITEM_RANGE,  # noqa: E402
                       WEGGEFALLEN,
                       WEGGEFALLEN_TAIL, expand_labels, expand_range, item_range,
                       norm_label, unit_type)

AKN = "{http://rechtsinformationen.bund.de/schema/norm/0.1}"
CONTAINERS = {"book", "part", "chapter", "section", "subsection", "title", "subtitle",
              "division", "subdivision", "hcontainer", "subchapter", "subpart",
              "tome", "level", "clause"}
SKIP_TEXT = {"num", "heading", "authorialNote"}
BLOCKISH = {"p", "td", "th", "tr", "tocItem", "item", "num", "heading", "li"}
TEXT_BLOCKS = {"paragraph", "content", "p", "blockList", "table", "intro", "wrapUp"}


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def local(el):
    return el.tag.split("}", 1)[-1] if isinstance(el.tag, str) else ""


def is_satz_number(e):
    """<akn:sup refersTo="satzzahl-amtlich">2</akn:sup>: an official
    sentence number, not legal text (parse_gii leaves GII's
    <SUP class="Rec"> out of the text the same way)."""
    return local(e) == "sup" and e.get("refersTo") == "satzzahl-amtlich"


def is_fn_ref(e):
    """<akn:ref href="#..._amtlfnote-n1">2</akn:ref>: a footnote marker,
    not text (GII prints it as an empty <FnR/>)."""
    return local(e) == "ref" and "fnote" in (e.get("href") or "")


def text_of(el, skip=("authorialNote",)):
    """All text inside el, whitespace-normalised, br -> space.
    Footnote bodies (authorialNote) are left out."""
    if el is None:
        return ""
    parts = []

    def walk(e):
        t = local(e)
        if t in skip or is_fn_ref(e):
            return
        if is_satz_number(e):
            parts.append(" ")
            return
        if t == "br":
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                parts.append(c.tail)
        if t in BLOCKISH:
            parts.append(" ")
    walk(el)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


ITEM_LABEL = re.compile(r"^\s*([0-9]+[a-z]?|[a-z]{1,3}|[ivxlc]+)\s*[.)]?\s*$", re.I)


def own_and_items(el):
    """Own text of el with nested blockLists replaced by ' … ', and the
    items of those blockLists (the GII parser does the same for DL)."""
    items, parts = [], []

    def walk(e, top):
        t = local(e)
        if t == "blockList" and not top:
            items.extend(parse_list(e))
            parts.append(" … ")
            return
        if (t in SKIP_TEXT and not top) or is_fn_ref(e):
            return
        if is_satz_number(e):
            parts.append(" ")
            return
        if t == "br":
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c, False)
            if c.tail:
                parts.append(c.tail)
        if t in BLOCKISH:
            parts.append(" ")
    walk(el, True)
    return re.sub(r"\s+", " ", "".join(parts)).strip(), items


def parse_list(bl):
    out = []
    for it in bl:
        t = local(it)
        if t != "item":
            continue
        num = it.find(AKN + "num")
        lab = text_of(num)
        m = ITEM_LABEL.match(lab)
        own, nested = own_and_items(it)
        label = (m.group(1) if m else lab).strip()
        labels = [label] if label else []
        mr = ITEM_RANGE.match(own)
        if mr and label:
            labels = item_range(label, mr.group(2)) or [label]
        out.append({"label": label, "labels": labels, "rawLabel": lab,
                    "text": own, "items": nested})
    return out


RANGE_REST = re.compile(r"^(bis|und|u\.|,|-|–)\s*\(\d+[a-z]?\)")


def abs_labels(m):
    """ABS_RE match -> (label, labels), as parse_gii.parse_content does."""
    label = m.group(1)
    labels = [label]
    if m.group(3):
        if m.group(2) in ("bis", "-", "–"):
            labels = expand_range(m.group(1), m.group(3)) or [label, m.group(3)]
        else:
            labels = [label, m.group(3)]
    return label, labels


STATS = {"absLabelFromText": 0}


def parse_article_body(art):
    """Children of an article (or Anlage mainBody) -> list of Abs."""
    out = []
    for c in art:
        t = local(c)
        if t in ("num", "heading", "authorialNote", "article"):
            continue
        if t == "paragraph":
            lab = text_of(c.find(AKN + "num"))
            m = ABS_RE.match(lab)
            if m and m.end() < len(lab):
                m = None
            own, items = own_and_items(c)
            body = ET.Element("x")
            body.extend([x for x in c if local(x) != "num"])
            full = text_of(body)
            label, labels = abs_labels(m) if m else ("", [])
            if m and not m.group(3) and RANGE_REST.match(own):
                # num "(5)", text "bis (7) (weggefallen)": GII reads the
                # printed "(5) bis (7)" as one label covering 5 to 7
                mj = ABS_RE.match(lab + " " + own)
                if mj and mj.group(3):
                    label, labels = abs_labels(mj)
                    own = (lab + " " + own)[mj.end():]
                    full = ABS_RE.sub("", lab + " " + full, count=1)
            if not m and lab:
                own = (lab + " " + own).strip()
            if not lab:
                # empty <num> but the text starts "(2) ...": label it from the
                # text, the rule tools/parse_gii.py applies to every GII <P>
                mt = ABS_RE.match(own)
                if mt:
                    label, labels = abs_labels(mt)
                    own = own[mt.end():]
                    full = ABS_RE.sub("", full, count=1)
                    STATS["absLabelFromText"] += 1
            # a numbered Absatz with no text is kept, as in parse_gii
            if not own and not items and not label:
                continue
            out.append({"label": label, "labels": labels, "text": own, "items": items,
                        "fulltext": full})
        elif t == "blockList":
            items = parse_list(c)
            full = text_of(c)
            out.append({"label": "", "text": "", "items": items, "fulltext": full})
        else:
            own, items = own_and_items(c)
            full = text_of(c)
            if not own and not items:
                continue
            out.append({"label": "", "text": own, "items": items, "fulltext": full})
    return out


def note_index(root):
    """eId prefix -> footnote texts, from <akn:notes> in meta."""
    idx = {}
    for n in root.iter(AKN + "note"):
        pb = (n.get("placementBase") or "").lstrip("#")
        if pb:
            idx.setdefault(pb, []).append(text_of(n))
    return idx


def footnotes_for(art, notes):
    eid = art.get("eId") or ""
    out = [text_of(a, skip=()) for a in art.iter(AKN + "authorialNote")]
    for pb, txts in notes.items():
        if eid and (pb == eid or pb.startswith(eid + "_")):
            out.extend(txts)
    return " ".join(x for x in out if x)


def make_unit(units, enbez, title, absaetze, ctx, anlage, footnotes, eid):
    """ctx: list of (name, designation) of the enclosing containers."""
    for a in absaetze:
        a.setdefault("labels", [a["label"]] if a["label"] else [])
    body = " ".join(a["fulltext"] for a in absaetze).strip()
    # the repeal test of parse_gii.parse_file, plus one NeuRIS case
    repealed = bool(
        (title and WEGGEFALLEN.match(title) and len(body) < 80)
        or (not title and body and WEGGEFALLEN.match(body))
        # GII marks an omitted, untitled, empty unit "(XXXX) §§ 329 bis 336";
        # NeuRIS prints the same unit without the marker and with no text.
        or (title is None and not body and bool(enbez))
        or (title and body and WEGGEFALLEN.match(body) and not DASH_ONLY.match(body))
        or (title and WEGGEFALLEN_TAIL.search(title) and len(body) < 80))
    if title and WEGGEFALLEN.match(title) and not body:
        repealed = True
    ut = unit_type(enbez)
    arts = [c[1] for c in ctx if ART_HEADING.match(c[1] or "")]
    units.append({
        "id": len(units),
        "eId": eid,
        "type": ut,
        "label": norm_label(enbez) if ut in ("para", "art", "anlage") else "",
        "labels": expand_labels(enbez) if ut in ("para", "art", "anlage") else [],
        "enbez": enbez,
        "title": title,
        "repealed": repealed,
        "ctx": [c[0] for c in ctx],
        "anlageCtx": anlage if ut != "anlage" else None,
        "absaetze": absaetze,
        "footnotes": footnotes,
        "_art": arts[-1] if arts and ut == "para" else None,
    })


def artikel_contexts(units):
    """§§ inside Artikel containers that restart their numbering get the
    Artikel as numbering context, by the rule of parse_gii.parse_file:
    only when labels collide across Artikel."""
    owners, collide = {}, False
    for u in units:
        if u["_art"]:
            for lab in u["labels"]:
                if owners.setdefault((u["anlageCtx"], lab), u["_art"]) != u["_art"]:
                    collide = True
    for u in units:
        art = u.pop("_art")
        if collide and art:
            u["anlageCtx"] = (u["anlageCtx"] + " > " if u["anlageCtx"] else "") + art


def walk_body(el, units, ctx, anlage, notes, own=None):
    """Articles -> units, containers -> ctx. Runs of text blocks
    directly inside a container (no article) -> one undesignated unit;
    the first run becomes the unit of the container itself when the
    container's number is a designation (own = {"num", "head"}): GII prints
    "Art 5 Inkrafttreten" with text as a heading that is a unit."""
    loose = []

    def flush():
        if loose:
            holder = ET.Element("x")
            holder.extend(loose)
            ab = parse_article_body(holder)
            if ab:
                if own and not own.get("used"):
                    make_unit(units, own["num"], own["head"] or None, ab, ctx[:-1], anlage, "",
                              loose[0].get("eId"))
                    own["used"] = True
                else:
                    make_unit(units, "", None, ab, ctx, anlage, "", loose[0].get("eId"))
            del loose[:]

    for c in el:
        t = local(c)
        if t == "article":
            flush()
            enbez = text_of(c.find(AKN + "num"))
            title = text_of(c.find(AKN + "heading")) or None
            make_unit(units, enbez, title, parse_article_body(c), ctx, anlage,
                      footnotes_for(c, notes), c.get("eId"))
            # articles nested in an article (rare): keep them as units too
            if c.find(AKN + "article") is not None:
                walk_body(c, units, ctx, anlage, notes)
        elif t in CONTAINERS:
            flush()
            num = text_of(c.find(AKN + "num"))
            head = text_of(c.find(AKN + "heading"))
            name = (num + (" " + head if head else "")).strip()
            if not name:
                # an unnamed wrapper (NeuRIS: book "Art 4" > hcontainer > text):
                # its text still belongs to the enclosing designated container
                walk_body(c, units, ctx, anlage, notes, own=own)
            else:
                walk_body(c, units, ctx + [(name, num)], anlage, notes,
                          own={"num": num, "head": head} if HEADING_DESIG.match(num or "")
                          else None)
        elif t in TEXT_BLOCKS:
            loose.append(c)
    flush()


def parse_anlage(path, units):
    root = ET.parse(path).getroot()
    doc = root.find(AKN + "doc")
    if doc is None:
        doc = root[0]
    num = bezug = heading = ""
    other_title = []
    for inl in doc.iter(AKN + "inline"):
        r = inl.get("refersTo") or ""
        if r == "anlageregelungstext-num":
            num = text_of(inl)
        elif r == "anlageregelungstext-bezug":
            bezug = text_of(inl)
        elif r == "anlageregelungstext-heading":
            heading = text_of(inl)
    if not num:
        dt = doc.find(".//" + AKN + "docTitle")
        other_title.append(text_of(dt))
    enbez = num or (other_title[0] if other_title else "")
    title = " ".join(x for x in (bezug, heading) if x) or None
    notes = note_index(root)
    main = doc.find(AKN + "mainBody")
    if main is None:
        absaetze, has_art = [], False
    else:
        has_art = main.find(".//" + AKN + "article") is not None
        absaetze = parse_article_body_flat(main) if has_art else parse_article_body(main)
    make_unit(units, enbez, title, absaetze, [], None,
              " ".join(t for v in notes.values() for t in v), doc.get("eId"))
    if has_art:
        # an Anlage with its own §§ / Artikel: those become units in its context
        walk_body(main, units, [], enbez, notes)


def parse_article_body_flat(main):
    """Text of an Anlage mainBody outside its articles/containers."""
    out = []
    for c in main:
        if local(c) in ("article",) or local(c) in CONTAINERS:
            continue
        own, items = own_and_items(c)
        if own or items:
            out.append({"label": "", "text": own, "items": items, "fulltext": text_of(c)})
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


def fundstelle_of(eli):
    """eli/bund/bgbl-1/1975/s1760 -> 'BGBl I 1975, 1760'."""
    p = eli.split("/")
    if len(p) < 5:
        return ""
    gaz, year, nat = p[2], p[3], p[4]
    names = {"bgbl-1": "BGBl I", "bgbl-2": "BGBl II", "banz-at": "BAnz AT",
             "banz": "BAnz", "bgbl": "BGBl", "hist": "hist"}
    return f"{names.get(gaz, gaz)} {year}, {re.sub(r'^s', '', nat)}"


def parse_dir(d, key):
    with open(os.path.join(d, "expression.json"), encoding="utf-8") as f:
        ex = json.load(f)
    root = ET.parse(os.path.join(d, "regelungstext-1.xml")).getroot()
    act = root[0]
    notes = note_index(root)
    pre = act.find(AKN + "preface")
    title = kurz = amtabk = None
    date = None
    if pre is not None:
        title = text_of(pre.find(".//" + AKN + "docTitle")) or None
        kurz = text_of(pre.find(".//" + AKN + "shortTitle")) or None
        for inl in pre.iter(AKN + "inline"):
            if inl.get("refersTo") == "amtliche-abkuerzung":
                amtabk = text_of(inl) or None
        for dt in pre.iter(AKN + "date"):
            if dt.get("refersTo") == "ausfertigung-datum":
                date = dt.get("date")
    risabk = None
    for e in root.iter():
        if local(e) == "abkuerzung":
            risabk = (e.text or "").strip() or None
            break
    work = ex["exampleOfWork"]["legislationIdentifier"]
    stand = [{"typ": "Stand", "text": s} for s in ex.get("standangabe") or []]
    stand += [{"typ": "Dok", "text": s} for s in ex.get("standDerDokumentarischenBearbeitung") or []]
    law = {
        "key": key,
        "eli": work,
        "expression": ex["legislationIdentifier"],
        "manifestation": None,
        "jurabk": ex.get("risAbbreviation") or risabk or "",
        "amtabk": amtabk,
        "abbreviation": ex.get("abbreviation"),
        "title": title or ex.get("name") or "",
        "kurztitel": kurz or ex.get("alternateName"),
        "date": date or ex["exampleOfWork"].get("legislationDate"),
        "fundstelle": fundstelle_of(work),
        "stand": stand,
        "fullCitation": ex.get("fullCitation"),
        "legalForce": ex.get("legislationLegalForce"),
    }
    for e in root.iter():
        if local(e) == "FRBRManifestation":
            for c in e:
                if local(c) == "FRBRdate":
                    law["manifestation"] = c.get("date")
            break
    law["kind"] = law_kind(law["title"], law["jurabk"])
    units = []
    # preamble: Eingangsformel / Präambel
    pa = act.find(AKN + "preamble")
    if pa is not None:
        for c in pa:
            if local(c) == "formula" and c.get("refersTo") == "eingangsformel":
                make_unit(units, "Eingangsformel", None, parse_article_body(c), [], None,
                          footnotes_for(c, notes), c.get("eId"))
            else:
                ab = parse_article_body(c) if len(c) else []
                if not ab and text_of(c):
                    ab = [{"label": "", "text": text_of(c), "items": [], "fulltext": text_of(c)}]
                if not ab:
                    continue
                if c.get("refersTo") == "inhaltsuebersicht":
                    make_unit(units, "Inhaltsübersicht", None, ab, [], None, "", c.get("eId"))
                else:
                    make_unit(units, "Präambel", None, ab, [], None, "", c.get("eId"))
    body = act.find(AKN + "body")
    if body is not None:
        walk_body(body, units, [], None, notes)
    conc = act.find(AKN + "conclusions")
    if conc is not None:
        for c in conc:
            if local(c) == "formula" and c.get("refersTo") == "schlussformel":
                make_unit(units, "Schlussformel", None, parse_article_body(c), [], None,
                          "", c.get("eId"))
    # Anlagen, in the order the main text lists them
    missing = []
    for ref in act.iter(AKN + "documentRef"):
        name = (ref.get("href") or "").rsplit("/", 1)[-1]
        p = os.path.join(d, name)
        if not os.path.exists(p):
            missing.append(name)
            continue
        parse_anlage(p, units)
    law["missingFiles"] = missing
    artikel_contexts(units)
    law["units"] = units
    return law


def main():
    d = data_dir()
    rawdir = os.path.join(d, "raw", "neuris", "docs")
    outdir = os.path.join(d, "model-neuris")
    os.makedirs(outdir, exist_ok=True)
    only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
    index, errors = [], {}
    for key in sorted(os.listdir(rawdir)):
        if only and key not in only:
            continue
        p = os.path.join(rawdir, key)
        if not (os.path.exists(os.path.join(p, "regelungstext-1.xml"))
                and os.path.exists(os.path.join(p, "expression.json"))):
            errors[key] = "incomplete download (regelungstext-1.xml or expression.json missing)"
            continue
        try:
            law = parse_dir(p, key)
        except Exception as e:  # noqa: BLE001
            errors[key] = repr(e)
            continue
        with open(os.path.join(outdir, key + ".json"), "w", encoding="utf-8") as fh:
            json.dump(law, fh, ensure_ascii=False)
        index.append({
            "key": key, "eli": law["eli"], "expression": law["expression"],
            "jurabk": law["jurabk"], "amtabk": law["amtabk"],
            "abbreviation": law["abbreviation"], "title": law["title"],
            "kurztitel": law["kurztitel"], "kind": law["kind"], "date": law["date"],
            "fundstelle": law["fundstelle"], "stand": law["stand"],
            "missingFiles": law["missingFiles"],
            "units": [[u["type"], u["label"], u["labels"], u["repealed"],
                       u["anlageCtx"]] for u in law["units"]],
        })
    if not only:
        with open(os.path.join(outdir, "index.json"), "w", encoding="utf-8") as fh:
            json.dump({"laws": index, "errors": errors, "stats": STATS}, fh, ensure_ascii=False)
    print(f"parsed {len(index)} laws, {len(errors)} errors, {STATS}", file=sys.stderr)
    for k, v in list(errors.items())[:20]:
        print("  ERR", k, v, file=sys.stderr)


if __name__ == "__main__":
    main()
