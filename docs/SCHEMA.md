# Data contracts

Workstreams run in parallel and meet at these files. Change a
contract only in its own PR, and say so in the PR title.

All intermediate data is committed in the repository under
`data/` (the default for `$DELAW_DATA`; set the variable to use
another copy), so a clone has everything without re-fetching. Committed outputs go to
`results/` (tables, summaries) and `Gen/` (Lean shards).

```
$DELAW_DATA/
  raw/gii/<slug>.xml          tools/fetch_gii.py      (GII source)
  raw/gii/manifest.json
  raw/neuris/...              tools/fetch_neuris.py   (unit N)
  model/<slug>.json           tools/parse_gii.py      (layer 1)
  model/index.json
  refs/<slug>.jsonl           tools/find_citations.py (unit C)
  refs/laws-names.json        law-name resolver table (unit C)
  defs/<slug>.jsonl           tools/find_definitions.py (unit D)
  defs/defrefs.jsonl, usages.jsonl, derived.jsonl, families.json
                              tools/check_definitions.py (unit D)
```

## Model (layer 1)

Documented in the docstring of `tools/parse_gii.py`. Key points:

- A law is identified by its GII `slug` (`bgb`, `estg`, `gg`).
- A unit is a `<norm>` with a designation. `type` is `para` (§),
  `art` (Artikel), `anlage`, or a non-numbered kind.
- A unit's identity is `(anlageCtx, type, label)`. Units inside an
  Anlage may restart numbering; `anlageCtx` is null in the body.
- `labels` expands a range designation: "(XXXX) §§ 3 bis 6" with
  title "(weggefallen)" covers § 3, § 4, § 5, § 6, all repealed.
- `repealed` is true for "(weggefallen)" / "(aufgehoben)" units.
- `headings`: designations printed only as headings, without own
  text (EGBGB "Art 248" over its §§, a placeholder "Art 2 bis 6" for
  spent amending articles, "Anlage I" of the Einigungsvertrag, which
  GII prints as chapter norms). They are designations that exist:
  find_citations and generate_lean key them like units, never as a
  duplicate of a unit.
- Numbering that restarts gets a context where designations collide
  (S: §§ per Artikel, "Art 229"; C: Artikel per Abschnitt in the
  VerkFinG, "Abschnitt II"; Anlagen per Anhang in the LwAltschV,
  "Anhang #1").
- Subdivision path strings, used by every later layer:
  `abs:2`, `abs:2/nr:1`, `abs:2/nr:1/bst:a`, `abs:2/nr:1/bst:a/dbst:aa`.
  A unit without numbered Absätze has its lists directly under it:
  `nr:3`, `nr:3/bst:b`. Sentences (Satz) are not in paths: sentence
  splitting is a heuristic, so Satz checks are executable-only.

## Citations (layer 2 input), `refs/<slug>.jsonl`

One JSON object per line, one per citation *target* (a range
"§§ 3 bis 5" yields one row per target, with `range: true`; the
inner targets also carry `rangeInner: true`; an inner number that is
not a unit of the target law at all is not emitted).

```json
{
  "src":   {"slug": "bgb", "unit": 503, "label": "434", "type": "para",
            "anlageCtx": null, "path": "abs:2", "fieldPath": "abs:2"},
  "text":  "Satz 1 Nummer 1",
  "ctx":   "… Zu der Beschaffenheit nach Satz 1 Nummer 1 gehören …",
  "offset": 37,
  "form":  "relative" | "internal" | "external" | "unknown",
  "target": {
    "slug": "bgb" | null,
    "lawText": "des Bürgerlichen Gesetzbuchs" | null,
    "unitType": "para" | "art" | "anlage" | "anhang" | null,
    "label": "434" | null,
    "anlageCtx": "" | "Art 229" | "Anlage 1" | null,
    "path": "abs:2/nr:1" | "",
    "satz": "1" | null
  },
  "range": false, "rangeInner": false, "ff": false,
  "status": "resolved" | "unitMissing" | "pathMissing"
          | "repealedTarget" | "satzMissing"
          | "lawUnresolved" | "outOfScope",
  "outOfScopeClass": null | "eu" | "international" | "landesrecht"
          | "ddr" | "repealedLaw" | "datedAct" | "generic"
          | "anaphoric" | "otherInstrument" | "unitTypeAbsent"
          | "pinnedVersion" | "amendment" | "amendingArticle"
          | "ambiguousContext" | "anlageText" | "unanchored" | "note"
}
```

- `relative`: no § given ("nach Absatz 2", "Satz 1 Nummer 3");
  the target unit is the citing unit.
- `internal`: a § of the same law ("§ 12 Abs. 3", "§ 5 dieses
  Gesetzes").
- `external`: another instrument named by abbreviation or title
  ("§ 823 BGB", "§ 5 des Einkommensteuergesetzes"), or found by
  context (`attrBy` says how).
- `unknown`: a generic or anaphoric name ("des Gesetzes", "des
  genannten Gesetzes").
- Target identity is the model's: key `(anlageCtx, unitType, label)`
  as `unit_keys()` in tools/generate_lean.py, path as `unit_paths()`.
  `target.anlageCtx` is the context the unit was found in ("" = the
  body). "Artikel 229 § 6 EGBGB" is `unitType: para, label: 6,
  anlageCtx: "Art 229"`. `anhang` targets are Anhang units (type
  `anhang` in the model); Lean does not check them.
- `status` is the executable verdict. The Lean layer re-proves the
  unit and path parts of it (see below); `satzMissing` and
  everything about law-name resolution stay executable.
- Notes are never faults: citations in footnotes, in-text footnotes
  and "(+++ ... +++)" notes have `status: outOfScope`,
  `outOfScopeClass: note`, `noteKind`, and the verdict they would have
  had in `noteStatus`. Other classified rows keep their would-be
  verdict in `noteStatus` too.

Optional fields (present only when they apply):

| field | meaning |
|---|---|
| `pathChecked` | the path was compared with the model |
| `pathUnchecked` | the cited path; only `target.path` (a prefix) is checked. Anlage paths, lists printed as tables (`pathNote: textLabel`), Absatz 1 printed without "(1)" (`implicitAbs1`) |
| `pathNote` | `absOmitted` ("§ 5 Nr. 3" where § 5 has numbered Absätze), `letterUnit` ("Artikel 115 Buchstabe a" = Art. 115a), `nrInOtherAbs`, `textLabel`, `implicitAbs1` |
| `repealedLevel: "path"` | the Absatz or Nummer, not the unit, is "(weggefallen)"; the model has no repeal flag below units, so Lean sees `ok` or `pathMissing` here |
| `targetVia` | `heading` / `unlabelled` / `artPara`: the target exists only as a heading (Anlage I of the Einigungsvertrag) or as an unnumbered Anlage; not a key in Lean's table |
| `targetUnits` | several units carry the key (duplicate designation) |
| `satzCount`, `satzCountExact` | sentences counted (heuristic) or read from the official sentence numbers |
| `attrBy` | `context:before/after/within/unit/ivm/lawTitle`, `treatyLaw`: the law was not named next to the citation |
| `inherited` | the unit came from the citation before it ("§ 5 Abs. 1 in Verbindung mit Absatz 3") or from the previous list item (`"list"`) |
| `attrNotShared` | "§ 93 Abs. 1a und § 4 des X": the name was taken to belong to the last § only |
| `lawAmbiguous` | several laws share the name; the most recent was taken |
| `pinnedVersion`, `citedDate` | the citation names a former or future version |
| `contextNames`, `altTarget` | what made a row `ambiguousContext` |
| `subdiv` | levels not in paths (Teil, Abschnitt, Spalte, Halbsatz, Alternative, ...) |
| `enablingClause` | the citing unit is the Eingangsformel: the legal basis as it stood at enactment. Kept in refs/; the Lean fault lists skip these rows (unit E checks them) |
| `srcRepealed` | the citing unit is itself repealed; the Lean fault lists skip these rows |

The Lean fault lists also skip every row with `pinnedVersion` or
`citedDate`, whatever its status. A cited § inside a repealed range
whose inner labels the model cannot list ("§§ 368 bis 376d
(weggefallen)" covers § 368c) is a repealed entry in the Lean table
(`targetVia: rangeCover` here). Among equal keys the live unit comes
first, so a reference to a designation printed twice (a repealed
placeholder and a live unit) is checked against the live one.

`refs/laws-names.json` is the law-name table (tools/lawnames.py) with
its coverage block.

## Definitions (unit D), `defs/<slug>.jsonl`

One row per extracted definition: `slug`, `unit` (id), `type`,
`label`, `anlageCtx`, `path` (as `unit_paths()`), `fieldPath`,
`offset`, `term`, `keys` (canonical term keys, tools/def_text.py),
`kind` (scoped, scopeFirst, listItem, determiner, titled, fiction,
fictionNeg, gehoeren, begriff, bracket, abbrev, folgend), `scope`
(law, section, unit, provisions, implicit, other), `scopeText`,
`sentence`. `defs/defrefs.jsonl` holds every "im Sinne des § X"
reference with its term, candidate keys, C's target rows and the
verdict per target; `defs/derived.jsonl` the definitions stated for
named provisions of the same law ("T im Sinne des Absatzes 1 ist
..."), entered at those provisions as well. All executable.

## Lean (layer 2)

`tools/generate_lean.py` reads `model/` and `refs/` and writes
`Gen/*.lean`. For each law, theorems proved by `decide` state the
exact list of internal and relative references whose target unit
or path is not in the law, and the exact list of external
references whose target is not in the target law. Positions are
precomputed by the generator and checked by the kernel (see the
reference project's README for why the position form is needed).

## Results

`results/*.csv` and `results/*.json`, all generated, none typed by
hand except files named `*-verdicts.json` (hand-read samples).
