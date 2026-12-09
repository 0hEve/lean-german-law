# Reproduce

Exact commands, from a clone of this repository. Data lives outside
the repository in `$DELAW_DATA` (default
`~/Documents/coding/lean-german-law-data`), see docs/SCHEMA.md.

## Toolchain

```sh
curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh
export PATH="$HOME/.elan/bin:$PATH"
lake --version        # installs leanprover/lean4:v4.23.0 from lean-toolchain
```

Core Lean only (no Mathlib). Python 3.9 or later, standard library only.

## 1. Data (layer 1)

```sh
python3 tools/fetch_gii.py      # ~6,150 laws from gesetze-im-internet.de
python3 tools/parse_gii.py      # model/<slug>.json + model/index.json
python3 tools/find_citations.py # refs/<slug>.jsonl (unit C)
```

## 2. Lean shards and fault lists (layer 2)

```sh
python3 tools/generate_lean.py          # Gen/, results/faults-*.csv, results/counts.json
sh tools/build-all.sh 18 > results/build-log.txt 2>&1   # kernel-check everything
python3 tools/lean_check_faults.py      # theorems in Gen/ == results/faults-*.csv
```

`generate_lean.py` reads every `model/<slug>.json` and whatever
`refs/<slug>.jsonl` exist (none is fine: then only the structure
theorems are written). Options: `--only bgb,gg` for a subset,
`--refs DIR` for another citation directory, `--raw` to parse the raw
XML instead of `model/`.

`build-all.sh [jobs]` builds `DeLaw` (types, checks, and the proofs in
`DeLaw/Sound.lean`), builds the table modules `Gen/Tables/*.lean` with
lake, then runs `lake env lean` on every check shard `Gen/Checks/*.lean`
in parallel and prints `PASS|FAIL shard seconds peakRSS` per shard. It
exits 0 only if every shard passed.

## 3. Test on the hand-made fixture

```sh
sh tools/lean_test_fixtures.sh
```

Generates shards for BGB, HGB and GG from `tests/fixtures/refs/`
(real citations plus deliberately broken ones: a § after the last §,
a missing Absatz, targets in "(weggefallen)" ranges, an Article 147
GG) into a temporary directory, kernel-checks them, and checks that
every fixture row lands in the fault list its `status` names. It does
not touch `Gen/` or `results/`.

## Measured (Apple M-series, 18 cores, 48 GB; 9 Dec 2026)

See `results/build-log.txt` for the run behind the committed results
and the PR description for the measurements.

## Clean up

```sh
rm -rf .lake/build       # build artifacts (the toolchain stays in ~/.elan)
```
