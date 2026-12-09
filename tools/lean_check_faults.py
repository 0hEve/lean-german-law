#!/usr/bin/env python3
"""Re-read the theorems in Gen/Checks/*.lean and compare their fault
lists with results/faults-*.csv.

The CSVs and the theorem statements are written by one computation in
tools/generate_lean.py. This script checks that they still agree: it
parses every theorem statement independently of the generator (a small
reader for Lean string, list, tuple and anonymous-constructor
literals), and compares, per theorem and per check, the exact list of
faults (in order) with the CSV rows. It also checks that every
`check` theorem states an empty `badPosition` list.

Exit status 0 when everything agrees.

Usage: python3 tools/lean_check_faults.py [Gen] [results]
"""
import csv
import glob
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Reader:
    """Reads a Lean literal: "str", [..], (..), ⟨..⟩, .ident, number."""

    def __init__(self, s):
        self.s, self.i = s, 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \n\t":
            self.i += 1

    def value(self):
        self.ws()
        c = self.s[self.i]
        if c == '"':
            return self.string()
        if c in "[(⟨":
            close = {"[": "]", "(": ")", "⟨": "⟩"}[c]
            self.i += 1
            items = []
            self.ws()
            if self.s[self.i] == close:
                self.i += 1
                return items
            while True:
                items.append(self.value())
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                    continue
                if self.s[self.i] == close:
                    self.i += 1
                    return items
                raise ValueError(f"unexpected {self.s[self.i]!r} at {self.i}")
        m = re.compile(r"\.?[A-Za-z_][A-Za-z0-9_.]*|\d+").match(self.s, self.i)
        if not m:
            raise ValueError(f"cannot read at {self.i}: {self.s[self.i:self.i + 30]!r}")
        self.i = m.end()
        return m.group(0).lstrip(".")

    def string(self):
        assert self.s[self.i] == '"'
        self.i += 1
        out = []
        while True:
            c = self.s[self.i]
            if c == '"':
                self.i += 1
                return "".join(out)
            if c == "\\":
                n = self.s[self.i + 1]
                if n == "x":
                    out.append(chr(int(self.s[self.i + 2:self.i + 4], 16)))
                    self.i += 4
                    continue
                out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"'}[n])
                self.i += 2
                continue
            out.append(c)
            self.i += 1


THM = re.compile(r"^theorem (\S+) : (check \S+ \S+|Law\.duplicates \S+) = (.*) := by .*$")


def fault_tuple(f):
    site, slug, key, path = f
    ctx, kind, label = key
    return (site, slug, ctx, kind, label, path)


def read_theorems(gen):
    """{(theorem, check): [fault tuple, ...]} and the problems found."""
    out, problems = {}, []
    for path in sorted(glob.glob(os.path.join(gen, "Checks", "*.lean"))):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if not line.startswith("theorem "):
                    continue
                m = THM.match(line.rstrip("\n"))
                if not m:
                    continue
                name = "DeLaw.Gen." + m.group(1)
                val = Reader(m.group(3)).value()
                if m.group(2).startswith("check"):
                    um, pm, rt, bp = val
                    if bp:
                        problems.append(f"{name}: badPosition not empty")
                    out[(name, "unitMissing")] = [fault_tuple(f) for f in um]
                    out[(name, "pathMissing")] = [fault_tuple(f) for f in pm]
                    out[(name, "repealedTarget")] = [fault_tuple(f) for f in rt]
                else:
                    slug = None
                    out[(name, "duplicateDesignation")] = [
                        ("", slug, k[0], k[1], k[2], "") for k in val]
    return out, problems


FILES = {"unitMissing": "unit-missing", "pathMissing": "path-missing",
         "repealedTarget": "repealed-target", "duplicateDesignation": "duplicate-designation"}


def read_csvs(results):
    out = defaultdict(list)
    for check, fname in FILES.items():
        with open(os.path.join(results, f"faults-{fname}.csv"), encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                slug = None if check == "duplicateDesignation" else row["target_slug"]
                out[(row["theorem"], check)].append(
                    (row["site"], slug, row["target_ctx"], row["target_kind"],
                     row["target_label"], row["target_path"]))
    return out


def main():
    gen = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "Gen")
    results = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "results")
    thms, problems = read_theorems(gen)
    csvs = read_csvs(results)
    n_faults = 0
    for k, v in thms.items():
        n_faults += len(v)
        if csvs.get(k, []) != v:
            problems.append(f"{k[0]} {k[1]}: theorem states {len(v)} faults, "
                            f"CSV has {len(csvs.get(k, []))} (or they differ)")
    for k in csvs:
        if k not in thms:
            problems.append(f"{k[0]} {k[1]}: in the CSV but no such theorem")
    n_thm = len({k[0] for k in thms})
    for p in problems[:50]:
        print("MISMATCH", p)
    print(f"{n_thm} theorems, {n_faults} faults stated; "
          f"{len(problems)} problems", file=sys.stderr)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
