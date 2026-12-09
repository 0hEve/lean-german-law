# Corrections

Every number this project published and later changed, with the old
and new figure, what was wrong, and who found it. Nothing is deleted
from this file.

## 1. Kernel-proved reference faults, Dec 9, 2026 (fix cycle 1)

The first full build on the citation data (PR #5) proved these fault
lists. The proofs were right: each fault is a fact about the parsed
model. What was wrong was the model and the citation parser, so many
proved faults were not loose ends in the law.

| List | First published (#5) | After fix cycle 1 (#11) |
|---|---:|---:|
| target § / Artikel / Anlage does not exist | 1,911 | 597 |
| target Absatz / Nummer / Buchstabe does not exist | 2,324 | 1,589 |
| target is repealed ("weggefallen") | 2,730 | 2,604 |
| duplicate designation inside one law | 38 | 8 |

Found by: an independent verifier (PR #7) who read a seeded random
sample of 158 rows (seed 20261212) against the official XML without
seeing the builders' own precision samples. Share of rows that were
real loose ends in the law, first build:

| List | Real | 95 % interval |
|---|---|---|
| unit missing | 17/40 (internal references: 0/15) | 0.29–0.58 |
| path missing | 20/40 (relative references: 0/8) | 0.35–0.65 |
| repealed target | 35/40 | 0.74–0.95 |
| duplicate designation | 7/20 distinct keys | 0.18–0.57 |

What was wrong, in the order of how many rows it moved:

1. The Annexes I and II of the Einigungsvertrag exist in the source
   only as chapter headings, so the model had no designation for
   them, and every "Anlage I Kapitel …" citation was a "missing
   unit". About a third of the first unit-missing list. Headings
   without text (also EGBGB Art 248, placeholders "Art 2 bis 6")
   are now designations.
2. A regulation's Eingangsformel cites its legal basis as it stood
   when the regulation was made ("§ 110b OWiG, der durch Artikel 7
   … eingefügt worden ist"). Checked against today's law, that is
   not a dangling reference. These rows are now kept apart and
   checked by the enabling-authority unit (E) instead.
3. Citations that name a former version ("in der bis zum 1. Januar
   1999 geltenden Fassung") were checked against current law; one
   row flagged as such was still checked. Both fixed.
4. A Nummer that belongs to an instrument named later in the
   sentence or in a list lead-in ("Nummer 10 … der Anlage A zur
   Handwerksordnung") was charged to the citing § itself.
5. Numbering that restarts inside an Abschnitt (VerkFinG) or Anhang
   (LwAltschV) produced false duplicates; a citation of a duplicated
   number resolved to the repealed twin instead of the live one.
6. Smaller causes: "Anlage 6 zum Anhang", "dieses Gesetzes" naming
   another law, an ambiguous abbreviation (EBV), "Haushaltsgesetz
   2021" matched to the 2026 act, gazette and field numbers read as
   Nummern, "Ziff. 3c", a misspelt law name.
7. The range expansion capped at 500 entries, so the Reichsversiche-
   rungsordnung's "§§ 537 bis 1160 (weggefallen)" was not expanded
   and six real repealed-target rows were listed as unit-missing.

Re-judging all 158 sampled rows on the corrected output: 77
artefacts no longer listed, 72 real rows still listed, 6 real rows
moved to the right list, 1 real row (a repealed Absatz inside a
range) no longer stateable in the Lean table and kept in the
executable list, 2 artefacts still listed (a repeal marked only by
italics in the source; an Anlage published as two documents). A
second independent verifier then drew a fresh sample from the
corrected lists; its figures are in the README.

A tooling detail, caught before anything was published: a first
attempt to align cited labels with model labels stripped all
whitespace, which merged two distinct Einigungsvertrag labels ("Kap
I I" and "Kap II") into a false duplicate. It was replaced by a
lookup that maps a label only when exactly one model label matches.

## 2. Rules pilot, Dec 9, 2026

The author's own second reading reported all 153 rules right after
two fix cycles. An independent reader (PR #6), drawing a fresh
stratified sample of 45 rules, found 35/45 (77.8 %, 95 % interval
63.7–87.5) right on all fields; statement, conditions and
consequence were right in 45/45, and every wrong field was an edge:

- GG Art. 14 Abs. 2 was encoded as a limit on property that works
  without a statute; it guides the legislature under Abs. 1 S. 2.
- GG Art. 19 Abs. 3 lacked its edge extending the basic rights to
  domestic legal persons.
- BGB § 253 Abs. 1 pointed at § 249 Abs. 2 instead of § 251.
- BGB §§ 827, 828 lacked their edges to § 831, and the theorem
  `no_exclusion_831` stated the opposite of the law. It was
  replaced by `exclusions_831`.

All four were fixed (PR #9), and nine debatable points were decided
and documented in the rule notes and theorem docstrings (among them
Art. 2 Abs. 1 GG, now read with the prevailing view as carrying a
general statutory reservation). The count of basic rights with a
statutory reservation changed from 17 of 35 to 16 of 35. The fixes
were re-read by the author only.

## 3. NeuRIS comparison after the model change, Dec 9, 2026

Rerunning the comparison on the corrected GII model first reported
52 one-sided units instead of 18: the new Abschnitt and Anhang
numbering contexts (item 5 above) exist only in the GII model.
The comparison now drops those contexts before matching and tells
repeated designations apart by document order, as it does for
NeuRIS. The result is back to 18 one-sided units, all 18 judged by
hand as real (PR #12).

## 4. Citations of §§ with the letter f, Dec 9, 2026

The citation parser refused a trailing "f" after a § number, so that
"§ 280ff." would not be read as a § "280ff". That also refused a
plain "§ 32f", and every such citation was dropped. Found by the
enabling-authority unit (E). Fixed in PR #14: 2,969 more citations
found (685,066 to 688,035), 2,404 more resolved, and the kernel-
proved lists moved from 597 / 1,589 / 2,604 to 601 / 1,595 / 2,624
(unit missing / path missing / repealed target). The second
independent sample (PR #15) was drawn just before this fix; its rows
are unaffected, because the fix only adds citations.

## 5. Precision after fix cycle 1

A second independent verifier (PR #15, seed 20261214, 148 rows)
measured the corrected lists: unit missing 32/50 real (64 %),
path missing 31/50 (weighted 67 %), repealed target 35/40 (87 %),
duplicate designations 7/8. The first build had measured 43 %, 48 %,
94 % and 7/20 distinct keys. These are the figures the README
quotes.
