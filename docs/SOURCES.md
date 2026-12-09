# Sources

Every source this project uses is official, public, and free. No
paid database (juris, beck-online) is used or needed.

## 1. gesetze-im-internet.de (GII), primary source

- Publisher: Bundesministerium der Justiz (BMJ), with juris GmbH.
- What: the consolidated text of (nearly) all federal laws and
  regulations currently in force. About 6,150 instruments.
- Table of contents: https://www.gesetze-im-internet.de/gii-toc.xml
  lists one `xml.zip` per instrument.
- Format: one XML file per instrument, DTD `gii-norm`
  (https://www.gesetze-im-internet.de/dtd/1.01/gii-norm.dtd).
  Every `<norm>` element is one unit: the instrument's head (first
  norm), a heading (`<gliederungseinheit>`), or a provision with
  a designation (`<enbez>`: "§ 823", "Art 74", "Anlage 2").
  Text is in `<Content>`: `<P>` paragraphs ("(1) ..." is an
  Absatz), `<DL>/<DT>/<DD>` numbered lists (Nummern "1.",
  Buchstaben "a)", Doppelbuchstaben "aa)").
- Licence: laws and official texts are not protected by copyright
  (§ 5 Abs. 1 UrhG, amtliche Werke). The XML is offered for free
  reuse.
- Fetch: `python3 tools/fetch_gii.py` (polite: 8 workers, retries).

What the GII XML does not have, and why it matters here: cross-
references are not tagged. The Canadian LIMS XML marks every
reference with `XRefInternal` / `XRefExternal`; GII prints
"§ 823 Abs. 1 BGB" as plain text. So every reference this project
checks is found by a citation parser (`tools/find_citations.py`),
and the parser's precision is measured by hand-read samples and
reported with every count.

## 2. NeuRIS / rechtsinformationen.bund.de, second source

- Publisher: BMJ, the new federal legal information portal
  (successor project to GII), public test phase.
- API: https://testphase.rechtsinformationen.bund.de/v1/legislation
  (JSON-LD, no key, free). About 5,500 instruments at the time of
  writing, identified by ELI
  (`eli/bund/bgbl-1/2019/s692/2019-06-24/1/deu`).
- Format: LegalDocML.de (Akoma Ntoso profile). References are not
  tagged with `akn:ref` either (checked on a sample).
- Use here: an independent second consolidation. Comparing it
  against GII unit by unit is this project's analogue of the
  Canadian English/French divergence check.

### NeuRIS in this project (unit N)

Fetch (`tools/fetch_neuris.py`):

- API docs: https://docs.rechtsinformationen.bund.de/ ; OpenAPI:
  https://docs.rechtsinformationen.bund.de/v3/api-docs .
- Listing: `GET /v1/legislation?mostRelevantOn=<today>&sort=legislationIdentifier&size=300`.
  `mostRelevantOn` returns exactly one expression per work: the one
  in force on that day, else the next upcoming, else the most
  recent. `size` is at most 300; paging is capped at 10,000 results
  (the listing is below that). The test phase holds only currently
  valid versions.
- Per expression: the expression JSON (Stand notes, `hasPart`), the
  main text `regelungstext-1.xml`, and every
  `anlage-regelungstext-N.xml` the main text links to with
  `akn:documentRef` (Anlagen are separate files in LegalDocML.de).
  HTML, images and PDFs are not stored.
- Politeness: at most 4 concurrent requests, at most 6 requests per
  second (documented limit: about 600 per minute per IP), 429
  answered by waiting `Retry-After`, other errors retried with
  exponential backoff. User-Agent `lean-german-law/0.1 (research;
  open-source; stdlib urllib)`.
- TLS: the macOS system Python 3.9 (LibreSSL 2.8.3) fails the TLS
  handshake with the NeuRIS host; run the fetcher with a Python
  linked against OpenSSL (e.g. Homebrew `python3`). Parsing and
  comparison run on the system Python.
- A bulk ZIP of all legislation also exists (`GET /v1/bulk-zip-links`,
  about 670 MB, XML plus HTML and images); it is not used, because
  the per-file route stores only the XML and gives the listing
  metadata with it.

Parse (`tools/parse_neuris.py`): LegalDocML.de to the GII unit model
(see its docstring for the element mapping). Designations, ranges and
the "(weggefallen)" test use the same functions as `parse_gii.py`.

Compare (`tools/compare_neuris.py`): instrument matching, unit
comparison, benign/candidate categories, seeded samples. Its
docstring defines every class and category.

Reproduce (the fetcher needs an OpenSSL Python, see above; the rest
runs on any Python 3.9+):

```sh
python3 -I tools/fetch_neuris.py      # ~5,500 works, about 860 MB of XML
python3 -I tools/parse_neuris.py      # -> $DELAW_DATA/model-neuris/
python3 -I tools/compare_neuris.py    # -> results/neuris-*
```

`compare_neuris.py` reads the shared GII model (`$DELAW_DATA/model/`)
and records the mtime of its `index.json` in
`results/neuris-summary.json` (`giiModel`). Rerun it after the GII
model is rebuilt. The summary's `precision` block counts the
hand-read verdicts in `results/neuris-verdicts.json` that still match
the current sample rows; rows without a matching verdict are listed
as `unjudged`, so a changed sample shows up instead of being counted.

What the comparison found (counts: `results/neuris-summary.json`):

- Coverage: the NeuRIS test phase lists fewer works than GII. Most
  GII-only instruments are simply not in the test phase yet (among
  them GG, BGB, StGB, ZPO, InsO, MarkenG). That is a coverage gap of
  the portal, not a defect of the law.
- Where both sources hold a law, they come from the same
  documentation (identical juris abbreviation and, in all but a few
  cases, identical Stand notes), and almost every unit agrees.
- Real divergences (hand-checked in the raw XML of both sources):
  §§ and Artikel missing from the NeuRIS text while GII has them
  with text and the Stand is the same (AktG § 76, IfSG §§ 18, 39,
  73, six §§ of the IRegG, ...; several of them are still listed in
  NeuRIS's own Inhaltsübersicht), and parenthesised numbers that
  NeuRIS drops ("sehr gut (1)" becomes "sehr gut ", "Gleichung (1)"
  becomes "Gleichung "). One case runs the other way: GII prints
  "(5) (5)" in BLEG § 10.
- Benign classes: Anlagen (tables, lists in table cells, Absatz
  numbers as plain text), list-placement order, Inhaltsübersichten,
  repealed placeholders that one source omits, and differences in
  consolidation date (Stand).

## 3. Not used, and why

- juris, beck-online: paid.
- Landesrecht (the 16 states): out of scope. The state portals
  differ per state and several are juris-run with restrictive
  terms. This project is federal law only.
- EU law (EUR-Lex): free, but a different legal order. EU
  citations found in federal text are classified, not resolved.
- bundestag/gesetze (GitHub markdown mirror): unofficial and
  no longer updated.
- Bundesgesetzblatt (recht.bund.de): the promulgated amending
  acts, not consolidated text. Possible later use for the bill
  check (DIP API of the Bundestag, free public key).

## Prior work credited

- Lexifina, [Formally detecting logical errors in US law](https://lexifina.com/blog/logical-errors-in-us-law),
  and [lexifina/lean-us-law](https://github.com/lexifina/lean-us-law).
- Richardson, [richardsondx/lean-canadian-law](https://github.com/richardsondx/lean-canadian-law):
  the method this repository follows (structure as Lean values,
  reference checks proved by `decide`, executable layers labelled
  as executable, hand-read precision samples, a corrections log).
  This repository is independent work from the German sources;
  no code is copied.
