# Lean German Law

German federal law, written in Lean 4, so a proof checker can check
what the law says about itself and find where it fails.

**Status: under construction.** Numbers appear here only once they
are generated from the official data and checked. See
[docs/PLAN.md](docs/PLAN.md) for the work units and
[docs/SOURCES.md](docs/SOURCES.md) for where the data comes from.

Every consolidated federal law and regulation from
[gesetze-im-internet.de](https://www.gesetze-im-internet.de/) is
turned into structural data: §§ and Artikel, Absätze, Nummern,
Buchstaben, and the cross-references between them. Then Lean checks
the references. Where a reference points nowhere, the failure is
proved, and the fault is listed in `results/`.

Unlike the Canadian federal XML, the German XML does not tag
cross-references. "§ 823 Abs. 1 BGB" is plain text. Every reference
here is found by a citation parser, and the parser's precision is
measured by hand-read samples and stated next to every count.

## Reproduce

```sh
python3 tools/fetch_gii.py      # ~6,150 laws, free, into $DELAW_DATA
python3 tools/parse_gii.py      # structural model
python3 -I tools/find_citations.py   # citations: refs/, results/citations-*
python3 -I tools/find_definitions.py   # definitions: $DELAW_DATA/defs/
python3 -I tools/check_definitions.py  # definition references: results/definitions-*
python3 tools/generate_definitions_lean.py && sh tools/build-definitions.sh
```

Further steps are added as the units land.

## Definitions (unit D)

German drafting has no Definition tag, so Legaldefinitionen are found
in the text: Begriffsbestimmungen lists, "T im Sinne dieses Gesetzes
ist ...", "T ist, wer ...", "Als T gilt ...", "Zu den T gehören ...",
bracketed terms "(Kaufpreis)". Each definition is stored with its
location (unit and path) and its scope ("dieses Gesetzes", "dieses
Abschnitts", "des Absatzes 1"). Then every "T im Sinne des § X" is
looked up: does § X carry a definition of T?

What is proved and what is not. The kernel proves, per law, the exact
list of "im Sinne des § X" references whose target unit or path
carries no extracted definition of the term
(`DeLaw/Definitions.lean`, `Gen/Definitions/`; `dverdict_undefined`
states what the list means). The facts it checks are executable
output: which sentences are definitions, which term a reference uses,
where unit C resolved the target. That list is a lookup result, not a
list of faults: most entries cite a provision that describes the term
without defining it. Every finer class (stale reference, chains,
undefined "im Sinne dieses Gesetzes" usages, family scope) is an
executable check, labelled as such in `results/definitions-summary.json`,
with hand-read samples and their verdicts in
`results/definitions-verdicts.json`. No class met the 90 % bar for
being called a fault; the hand-confirmed stale references are listed
row by row in the verdicts.

## Credit

Method: Lexifina's
[Formally detecting logical errors in US law](https://lexifina.com/blog/logical-errors-in-us-law)
([lexifina/lean-us-law](https://github.com/lexifina/lean-us-law)) and
Richardson's
[lean-canadian-law](https://github.com/richardsondx/lean-canadian-law).
This repository is independent work from the German official sources.

## Licence

Code: MIT. The legal texts are official works (§ 5 UrhG).
