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
