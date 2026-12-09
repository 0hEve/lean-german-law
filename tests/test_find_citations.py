#!/usr/bin/env python3
"""Regression tests for the citation parser (tools/find_citations.py) on
small hand-made laws. Each case is a pattern an independent reader found
to be a parser artefact (results/verify2-faults-verdicts.json) or a real
loose end that must stay a fault.

Run: python3 -I tests/test_find_citations.py   (no data directory needed)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import find_citations as fc  # noqa: E402
import lawnames  # noqa: E402


def item(label, text, items=()):
    return {"label": label, "labels": [label], "text": text, "items": list(items)}


def absatz(label, text, items=()):
    return {"label": label, "labels": [label] if label else [], "text": text,
            "items": list(items), "fulltext": text}


def unit(uid, typ, label, absaetze, title="", repealed=False, ctx=(), anlage_ctx=None):
    return {"id": uid, "type": typ, "label": label, "labels": [label] if label else [],
            "enbez": ("§ " if typ == "para" else "Artikel ") + label, "title": title,
            "repealed": repealed, "ctx": list(ctx), "anlageCtx": anlage_ctx,
            "absaetze": absaetze, "footnotes": "", "textFootnotes": ""}


def law(slug, title, units, jurabk=None, kind="gesetz", kurztitel=None, date="2000-01-01"):
    return {"slug": slug, "title": title, "kurztitel": kurztitel, "jurabk": jurabk or slug.upper(),
            "amtabk": None, "kind": kind, "date": date, "units": units, "headings": [],
            "footnotes": "", "stand": []}


# --- the laws --------------------------------------------------------------

ZIELG = law("zielg", "Zielgesetz", [
    # § 3: Absatz 1 with a list, Absatz 2 without
    unit(0, "para", "3", [absatz("1", "Es gilt: …", [item("1", "eins"), item("2", "zwei"),
                                                     item("3", "drei")]),
                          absatz("2", "Weiteres.")]),
    # § 4: one unnumbered paragraph with a list
    unit(1, "para", "4", [absatz("", "Es gilt Satz 1. Ferner: …",
                                 [item("1", "eins"), item("2", "zwei")])]),
    # § 5: Absatz 2 "(weggefallen)"
    unit(2, "para", "5", [absatz("1", "Text."), absatz("2", "(weggefallen)")]),
    # § 6: one unnumbered paragraph, no list
    unit(3, "para", "6", [absatz("", "Ein Satz.")]),
], jurabk="ZielG", kurztitel="Zielgesetz", date="2000-01-01")

CONTAINER = law("cscgkosto", "Kostenordnung für Maßnahmen nach dem Gesetz zu dem Übereinkommen "
                "über sichere Container", [unit(0, "para", "1", [absatz("", "Gebühren.")])],
                jurabk="CSCGKostO")

INTB = law("intbestg", "Gesetz zu dem Übereinkommen über die Bekämpfung der Bestechung",
           [unit(0, "art", "1", [absatz("", "Zustimmung.")]),
            unit(1, "para", "2", [absatz("", "Bestechung.")], ctx=["Art 2 Durchführung"]),
            unit(2, "art", "3", [absatz("", "Inkrafttreten.")])],
           jurabk="IntBestG", kurztitel="Gesetz zur Bekämpfung internationaler Bestechung")

GG = law("gg", "Grundgesetz für die Bundesrepublik Deutschland",
         [unit(0, "art", "1", [absatz("1", "Würde.")])], jurabk="GG")

SRC = law("quellv", "Quellverordnung", [
    unit(0, "para", "1", [
        absatz("1", "Nach § 3 Nr. 2 des Zielgesetzes wird verfahren."),          # absOmitted
        absatz("2", "Nach § 4 Absatz 1 Nummer 2 des Zielgesetzes wird verfahren."),  # singleAbs
        absatz("3", "Nach § 4 Absatz 1 Nummer 9 des Zielgesetzes wird verfahren."),  # real
        absatz("4", "Nach § 3 Nr. 7 des Zielgesetzes wird verfahren."),          # real
        absatz("5", "Nach § 5 Absatz 2 Nummer 1 des Zielgesetzes wird verfahren."),  # repealed
        absatz("6", "Die Gebühr nach § 26 der Kostenordnung bleibt unberührt."),
        absatz("7", "Nach Artikel 2 § 2 des Gesetzes zur Bekämpfung internationaler "
                    "Bestechung wird verfahren."),
        absatz("8", "Der Artikel I des Grundgesetzes wird abgebildet."),
        absatz("9", "Nach § 6 Absatz 1 und Absatz 3 des Zielgesetzes wird verfahren."),
        absatz("10", "Nach § 3 Satz 5 Nr. 2 des Zielgesetzes wird verfahren."),     # real
    ]),
    unit(1, "para", "2", [absatz("", "§ 9 tritt am 1. Juli 2023 außer Kraft.")],
         title="Inkrafttreten, Außerkrafttreten"),
    unit(2, "para", "3", [absatz("", "Diese Verordnung gilt, zuletzt geändert durch § 8 "
                                     "des Zielgesetzes vom 1. Januar 2000, weiter.")]),
    unit(3, "other", "", [absatz("", "Auf Grund des § 7 des Zielgesetzes vom 1. Januar 2000 "
                                     "(BGBl. I S. 1) übertrage ich dem Amt die Aufgaben.")]),
    unit(4, "para", "4", [absatz("1", "Es gilt: …", [item("1", "eins"), item("6", "sechs")]),
                          absatz("2", "Nach § 3 Absatz 1 in Verbindung mit Absatz 1 Nummer 6 "
                                      "wird verfahren.")]),
], jurabk="QuellV", kind="verordnung")

LAWS = [ZIELG, CONTAINER, INTB, GG, SRC]


def run():
    index = [{k: l[k] for k in ("slug", "jurabk", "amtabk", "title", "kurztitel", "kind", "date")}
             for l in LAWS]
    table = lawnames.build(index)
    fc.G["T"] = fc.NameTable(table)
    structs = {l["slug"]: fc.build_struct(l) for l in LAWS}
    dates = {l["slug"]: l["date"] for l in LAWS}
    src = dict(SRC, hasArt=False)
    f = fc.Finder(fc.G["T"], src)
    rows = []
    for seg in fc.iter_segments(src):
        for hit in f.scan(seg):
            rows.append(fc.resolve_row(fc.make_row(seg, hit, src), structs, dates,
                                       fc.companion_docs(index)))
    return rows


ROWS = run()


def find(text_part, path_start=None):
    out = [r for r in ROWS if text_part in r["text"] and (
        path_start is None or (r["target"]["path"] or "").startswith(path_start)
        or r["src"]["path"].startswith(path_start))]
    assert out, f"no row for {text_part!r}"
    return out


class CitationParserTest(unittest.TestCase):
    def test_absatz_omitted_resolves_to_absatz_1(self):
        r = find("§ 3 Nr. 2")[0]
        self.assertEqual(r["status"], "resolved")
        self.assertEqual(r["target"]["path"], "abs:1/nr:2")
        self.assertEqual(r["pathNote"], "absOmitted")

    def test_absatz_omitted_with_satz_stays_a_fault(self):
        # "§ 236a Satz 5 Nr. 1" of a § now split into Absätze: not Absatz 1
        self.assertEqual(find("§ 3 Satz 5 Nr. 2")[0]["status"], "pathMissing")

    def test_absatz_omitted_missing_item_stays_a_fault(self):
        self.assertEqual(find("§ 3 Nr. 7")[0]["status"], "pathMissing")

    def test_single_paragraph_absatz_1_checks_the_rest(self):
        r = find("§ 4 Absatz 1 Nummer 2")[0]
        self.assertEqual((r["status"], r["target"]["path"], r["pathNote"]),
                         ("resolved", "nr:2", "singleAbs"))
        r = find("§ 4 Absatz 1 Nummer 9")[0]
        self.assertEqual((r["status"], r["target"]["path"]), ("pathMissing", "nr:9"))

    def test_single_paragraph_with_higher_absatz_cited_stays_a_fault(self):
        # "§ 6 Absatz 1 und Absatz 3": the § had numbered Absätze once
        rows = find("§ 6 Absatz 1 und Absatz 3")
        self.assertTrue(all(r["status"] == "pathMissing" for r in rows))

    def test_item_under_repealed_absatz_is_repealed_target(self):
        r = find("§ 5 Absatz 2 Nummer 1")[0]
        self.assertEqual((r["status"], r["target"]["path"]), ("repealedTarget", "abs:2"))

    def test_repealed_law_name_beats_head_of_another_title(self):
        r = find("§ 26 der Kostenordnung")[0]
        self.assertEqual((r["status"], r["outOfScopeClass"]), ("outOfScope", "repealedLaw"))

    def test_artikel_paragraph_under_artikel_heading(self):
        r = find("Artikel 2 § 2")[0]
        self.assertEqual(r["status"], "resolved")
        self.assertEqual((r["target"]["unitType"], r["target"]["label"]), ("para", "2"))

    def test_roman_artikel_in_arabic_law(self):
        r = find("Artikel I des Grundgesetzes")[0]
        self.assertEqual((r["status"], r["target"]["label"]), ("resolved", "1"))

    def test_expiry_clause(self):
        r = [x for x in ROWS if x["text"] == "§ 9"][0]
        self.assertEqual((r["status"], r["outOfScopeClass"]), ("outOfScope", "inForceClause"))

    def test_amendment_history(self):
        r = find("§ 8 des Zielgesetzes")[0]
        self.assertEqual((r["status"], r["outOfScopeClass"]), ("outOfScope", "amendment"))

    def test_enabling_formula_in_body(self):
        r = find("§ 7 des Zielgesetzes")[0]
        self.assertEqual((r["status"], r["outOfScopeClass"]), ("outOfScope", "enablingClause"))

    def test_ivm_own_provision(self):
        # "§ 3 Absatz 1 in Verbindung mit Absatz 1 Nummer 6": § 3 Abs. 1 has
        # no Nummer 6, the citing § 4 Abs. 1 has
        r = find("Absatz 1 Nummer 6")[0]
        self.assertEqual((r["status"], r["form"], r["target"]["label"], r["target"]["path"]),
                         ("resolved", "relative", "4", "abs:1/nr:6"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
