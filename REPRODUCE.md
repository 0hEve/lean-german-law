# Reproduce

Exact commands, from a clone of this repository. Data lives in
`$DELAW_DATA` (default `data/` in this repository, committed, so
step 1 can be skipped on a fresh clone), see docs/SCHEMA.md.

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
python3 -I tools/find_citations.py   # refs/<slug>.jsonl, results/citations-summary.json,
                                     # results/citations-faults.csv (unit C)
python3 -I tools/cit_check_lean.py   # refs/ verdicts vs generate_lean.py verdicts
python3 -I tools/cit_sample.py 20261210   # precision sample (results/citations-sample.csv)
python3 -I tools/cit_remap.py        # sample rows in the current refs/
python3 -I tools/cit_recall.py 30 20261211   # Absätze for the recall check
```

`find_citations.py` reads `model/` (all laws are loaded, because
targets need every law's structure) and runs on 16 processes
(`DELAW_PROCS`); about 1 to 2 minutes on 18 cores.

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

## 2b. Definitions (unit D)

```sh
python3 -I tools/find_definitions.py        # $DELAW_DATA/defs/<slug>.jsonl (about 10 s)
python3 -I tools/check_definitions.py       # defs/defrefs.jsonl, defs/usages.jsonl,
                                            # defs/derived.jsonl, results/definitions-*
python3 tools/generate_definitions_lean.py  # Gen/Definitions/D*.lean,
                                            # results/definitions-lean*.{csv,json}
python3 -I tools/def_lean_check.py          # theorem lists == definitions-lean-undefined.csv
sh tools/build-definitions.sh 11 > results/definitions-build-log.txt 2>&1
python3 -I tools/def_sample.py 20261209     # precision samples (results/definitions-sample-*)
python3 -I tools/def_verdicts.py            # merge hand-read verdicts, count precision
python3 -I tools/check_definitions.py       # again, to copy the precision into the summary
```

`check_definitions.py` needs refs/ (unit C). `def_sample.py` rewrites
the sample files without verdict columns; `def_verdicts.py` puts them
back and fails if a sample row has no verdict. The shards import only
`DeLaw.Definitions` (built by `lake build DeLaw`), each shard carries
the definition tables it needs.

## 2c. Enabling authority (unit E)

```sh
python3 -I tools/check_enabling.py          # results/enabling-*.csv, enabling-summary.json,
                                            # $DELAW_DATA/enabling/{rows,regs}.jsonl
python3 -I tools/generate_enabling_lean.py  # Gen/Enabling/*.lean, results/enabling-lean.{csv,json}
python3 -I tools/enabling_powers.py         # results/enabling-unused-powers.csv (observation)
sh tools/build-enabling.sh 12 > results/enabling-build-log.txt 2>&1
python3 -I tools/enabling_sample.py 20261212   # results/enabling-sample-*.csv
python3 -I tools/enabling_sample.py --score    # precision from results/enabling-verdicts.json
```

`check_enabling.py` reads every Eingangsformel of a regulation, masks the
amendment notes in it, finds the citations with unit C's finder and
checks each enabling citation against the current text (about 20 s).
`generate_enabling_lean.py` writes one theorem per regulation: the exact
lists of cited targets that are absent, or whose path is absent, or that
are "(weggefallen)" in the cited law's designation table. It imports unit
L's tables from Gen/Tables where their source is identical to what the
current model gives, and writes the others to Gen/Enabling/Tables (lake
lib `GenEnabling`); rerun it whenever Gen/Tables or the model changes.
`build-enabling.sh` kernel-checks the shards (about 40 s).

## 3. Tests

```sh
python3 -I tests/test_find_citations.py   # citation parser, small hand-made laws
sh tools/lean_test_fixtures.sh            # Lean layer, hand-made fixture
```

`test_find_citations.py` needs no data directory: it builds a few
small laws in memory and checks each parser rule of CORRECTIONS.md
section 6 on a case that must resolve and one that must stay a fault.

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
