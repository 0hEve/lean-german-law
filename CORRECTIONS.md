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

## 6. Citation parser fix 2, Dec 9, 2026

The independent verifier of section 5 found the citation parser, not
the law, behind 42 of the 140 rows it read in the three reference
lists. This fix addresses the causes it named (tools/find_citations.py,
tools/lawnames.py; regression tests in tests/test_find_citations.py):

1. An Absatz left out: "§ 96 Nr. 2 bis 4 InsO" for § 96 Abs. 1
   Nr. 2 bis 4. Read as Absatz 1 when Absatz 1 has the item and no
   Satz is cited ("§ 236a Satz 5 Nr. 1 SGB VI" of a § now split into
   Absätze stays a fault).
2. "Absatz 1 Satz 3 Nummer 1" of a § printed without Absatz numbers:
   the Nummer is checked in the §. A bare "§ 18 Absatz 1" of such a
   § stays a fault, because in several read rows the content is gone.
3. An item under an Absatz that is "(weggefallen)" is a repealed
   target, not a missing path.
4. In-force and expiry clauses ("§ 2 tritt am 1. Juli 2023 außer
   Kraft", "Es treten in Kraft: … die § 1400 Abs. 1 Satz 2"),
   amendment history ("zuletzt geändert durch Artikel 279 des
   EGStGB") and legal-basis formulas in the body text ("Auf Grund
   des § 172 BBG … übertrage ich", "Nach § 174 Abs. 3 BBG wird …
   übertragen") are classified out of scope, as the Eingangsformel
   already was.
5. "Kostenordnung" was resolved to the Container-Kostenordnung, and
   "Gemeinsame Geschäftsordnung (der Bundesministerien)" to the
   rules of the Vermittlungsausschuss: a title's head noun no longer
   names a law when it is also the name of a repealed law or of an
   instrument outside the index.
6. "Artikel 2 § 2 IntBestG": a § under an Artikel heading of the body
   is found; "Artikel I des Grundgesetzes" is Art. 1 in a law with
   Arabic Artikel numbers; a § of an Anhang that GII publishes as a
   document of its own (BinSchUO 2018 Anhang II) is found there.
7. "§ 29 Absatz 1 in Verbindung mit Satz 1 Nummer 1": when the
   inherited reading does not exist and the citing provision's own
   Satz 1 Nummer 1 does, the own provision is meant.
8. Smaller: an unknown law title no longer runs into the next citation
   ("§ 290 des Gesetzes über … Gerichtspraxis in Verbindung mit … § 12
   Absatz 1"), "des bisherigen § 7a" and longer "in der Fassung der
   … Verordnung vom …" phrases mark a former version, "die dort in
   Satz 2 … nach Satz 2" and "in der Anlage 11 unter den Nummern 1
   bis 8" are not read as the citing §.

| List | Before (section 4) | After fix 2 |
|---|---:|---:|
| target § / Artikel / Anlage does not exist | 601 | 495 |
| target Absatz / Nummer / Buchstabe does not exist | 1,595 | 1,407 |
| target is repealed ("weggefallen") | 2,624 | 2,521 |
| duplicate designation inside one law | 8 | 8 |

Checked how:

- The section 5 sample on the new lists: all 98 rows judged real are
  still listed; 33 of the 42 artefacts are gone.
- The first verifier's sample (PR #7): 70 of its 72 real rows are
  still listed. The two others are an in-force clause and a
  legal-basis formula, which the second verifier's rules count as
  artefacts and the first verifier's as real.
- A third independent reader (seed 20261216, official XML only, no
  access to the code) read 50 rows the change removed and 40 rows it
  kept, on an intermediate run. Removed: 46 artefacts, 4 real; the
  "Absatz left out" rule behind 3 of the 4 was narrowed (Absatz 1
  only, no Satz) and the 4th followed; all 4 are listed again. Kept
  and still listed now: 25 of 38 real (66 %, 95 % interval 50–79 %).
  File: results/verify3-parser-check.json.
- Lean: 96 of 96 check shards, the 11 definition shards and the
  enabling shards pass; 0 theorem/CSV mismatches; the refs and the
  Lean verdicts agree on every checked row; the fixture test passes.

Not fixed here: Absätze the structure parser merges when "(2a)"
follows a list inside one paragraph element (2 of the 38 kept rows),
and a law of the same name that is not the one meant (DMBilG 1949).
