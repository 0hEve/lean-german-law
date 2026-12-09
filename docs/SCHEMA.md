# Data contracts

Workstreams run in parallel and meet at these files. Change a
contract only in its own PR, and say so in the PR title.

All intermediate data lives outside the repository, in
`$DELAW_DATA` (default `~/Documents/coding/lean-german-law-data`),
so every git worktree shares one copy. Committed outputs go to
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
- Subdivision path strings, used by every later layer:
  `abs:2`, `abs:2/nr:1`, `abs:2/nr:1/bst:a`, `abs:2/nr:1/bst:a/dbst:aa`.
  A unit without numbered Absätze has its lists directly under it:
  `nr:3`, `nr:3/bst:b`. Sentences (Satz) are not in paths: sentence
  splitting is a heuristic, so Satz checks are executable-only.

## Citations (layer 2 input), `refs/<slug>.jsonl`

One JSON object per line, one per citation *target* (a range
"§§ 3 bis 5" yields one row per target, with `range: true`).

```json
{
  "src":   {"slug": "bgb", "unit": 503, "label": "434",
            "path": "abs:2", "fieldPath": "abs:2"},
  "text":  "Satz 1 Nummer 1",
  "ctx":   "… Zu der Beschaffenheit nach Satz 1 Nummer 1 gehören …",
  "form":  "relative" | "internal" | "external" | "unknown",
  "target": {
    "slug": "bgb" | null,
    "lawText": "des Bürgerlichen Gesetzbuchs" | null,
    "unitType": "para" | "art" | "anlage" | null,
    "label": "434" | null,
    "path": "abs:2/nr:1" | "",
    "satz": "1" | null
  },
  "range": false,
  "status": "resolved" | "unitMissing" | "pathMissing"
          | "repealedTarget" | "satzMissing"
          | "lawUnresolved" | "outOfScope",
  "outOfScopeClass": null | "eu" | "landesrecht" | "international"
          | "repealedLaw" | "generic" | ...
}
```

- `relative`: no § given ("nach Absatz 2", "Satz 1 Nummer 3");
  the target unit is the citing unit.
- `internal`: a § of the same law ("§ 12 Abs. 3", "§ 5 dieses
  Gesetzes").
- `external`: another federal law named by abbreviation or title
  ("§ 823 BGB", "§ 5 des Einkommensteuergesetzes").
- `status` is the executable verdict. The Lean layer re-proves the
  unit and path parts of it (see below); `satzMissing` and
  everything about law-name resolution stay executable.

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
