# Plan

Goal: German federal law in Lean 4, so a proof checker can check
what the law says about itself, and a list of every loose end it
finds: references that point nowhere, references to repealed
provisions, regulations whose enabling provision is gone,
structural defects, and divergences between the two official
consolidations.

Three layers, as in the reference project:

1. Structure (`tools/parse_gii.py`): every law as data.
2. Reference proofs (Lean, `by decide`): exact fault lists, kernel-
   checked.
3. Executable checks (Python): everything heuristic, labelled as
   executable wherever its numbers appear.

## Units

Wave 1 runs in parallel, one git worktree and one branch each.

| Unit | Branch | Owns |
|------|--------|------|
| C, citations | `unit/citations` | `tools/find_citations.py`, `tools/lawnames.py`, `refs/`, `results/citations-*`, precision sample |
| L, Lean | `unit/lean` | `DeLaw/`, `tools/generate_lean.py`, `tools/build-all.sh`, `Gen/` |
| S, structure | `unit/structure` | `tools/check_structure.py`, `results/structure-*` |
| N, NeuRIS | `unit/neuris` | `tools/fetch_neuris.py`, `tools/compare_neuris.py`, `results/neuris-*` |

Wave 2, after C merges:

| Unit | Owns |
|------|------|
| E, enabling authority | regulations whose Eingangsformel cites an enabling provision that no longer exists |
| D, definitions | "im Sinne des § X" and "im Sinne dieses Gesetzes" checks |
| G, Grundgesetz | GG-specific checks, Art. 80 GG citation duty |
| R, rules pilot | typed rules for a bounded slice (GG Art. 1 to 19, BGB §§ 823 to 826) |

Wave 3: independent verifiers re-read samples of every class of
result and file corrections (CORRECTIONS.md).

## Rules for every unit

- Counts in README are generated, never typed by hand.
- A heuristic is never called a proof. Kernel-proved and
  executable numbers are kept apart.
- Every fault class with more than a handful of rows gets a seeded
  random sample read in context, with verdicts committed.
- Raw data and the model are committed under `data/` (the
  default `$DELAW_DATA`), so a clone needs no re-fetch.
- Free sources only.
