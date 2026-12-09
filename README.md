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
```

Further steps are added as the units land.

## Credit

Method: Lexifina's
[Formally detecting logical errors in US law](https://lexifina.com/blog/logical-errors-in-us-law)
([lexifina/lean-us-law](https://github.com/lexifina/lean-us-law)) and
Richardson's
[lean-canadian-law](https://github.com/richardsondx/lean-canadian-law).
This repository is independent work from the German official sources.

## Licence

Code: MIT. The legal texts are official works (§ 5 UrhG).
