#!/usr/bin/env python3
"""Generate the Lean shards (layer 2) from the model and the citations.

Input:  $DELAW_DATA/model/<slug>.json, model/index.json  (tools/parse_gii.py)
        $DELAW_DATA/refs/<slug>.jsonl                     (unit C), optional
Output: Gen/Tables/T<nnn>.lean   designation tables, built by `lake build`
        Gen/Checks/C<nnn>.lean   reference lists + theorems, checked by
                                 `lake env lean` (tools/build-all.sh)
        results/faults-*.csv     the fault lists stated in the theorems
        results/counts.json      generated counts
        Gen/manifest.json        which shard holds which law

One computation decides every fault list: `verdict()` below mirrors
`DeLaw.verdict` in DeLaw/Basic.lean. The same list is written once
into the theorem statement and once into the CSV. If the mirror were
wrong, the kernel would reject the theorem and the build would fail;
tools/lean_check_faults.py re-reads the theorems from Gen/ and compares
them to the CSVs.

Usage:
  python3 tools/generate_lean.py                     all laws in model/
  python3 tools/generate_lean.py --only bgb,gg,hgb   a subset
  python3 tools/generate_lean.py --raw --only bgb    parse raw XML instead
                                                     of model/ (development)
  python3 tools/generate_lean.py --refs tests/fixtures/refs   other refs dir

Design (see DeLaw/Basic.lean for the checks):
- Every law's designation table (one entry per designation, range
  units expanded, sorted by key) is defined once, in a table module.
  Table modules are grouped by size and built in parallel by lake.
- A check shard imports DeLaw.Basic and only the table modules that hold
  its own laws and the laws they cite. Imports are memory-mapped
  .olean files, so a shard pays only for the tables it touches.
- Every reference carries the position of its target in the target
  table and of its path in the entry's paths. The kernel does one
  lookup and one comparison per reference, and a full search only for
  references that fail the lookup (the faults).
"""
import argparse
import bisect
import csv
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402

KINDS = {"para": 0, "art": 1, "anlage": 2}
FORMS = ("relative", "internal", "external")
# citation rows with these executable statuses are not checked in Lean
SKIP_STATUS = ("outOfScope", "lawUnresolved")
CLASS_SHORT = {"relative": "rel", "internal": "int", "external": "ext"}
CHECKS = ("unitMissing", "pathMissing", "repealedTarget")

# size targets (bytes of Lean source); measured, see REPRODUCE.md
TABLE_CHUNK_BYTES = 400_000
CHECK_SHARD_COST = 10_000_000   # estimated microseconds per shard
REFS_PER_THEOREM = 2000         # bounds the kernel cache per theorem
LIST_CHUNK = 2000            # elements per list literal


# ---------------------------------------------------------------- paths

def item_kind(label):
    """Subdivision kind of a list item label, or None if the label is
    not an addressable designation (dashes, bullets, empty, 'I.1').
    Kinds: nr (1, 3a, 6.1), bst (a), dbst (aa), tbst (aaa)."""
    if re.fullmatch(r"\d+[a-z]?(\.\d+[a-z]?)*", label):   # 3, 3a, 6.1
        return "nr"
    if re.fullmatch(r"[a-z]", label):
        return "bst"
    if re.fullmatch(r"([a-z])\1", label):
        return "dbst"
    if re.fullmatch(r"([a-z])\1\1", label):
        return "tbst"
    return None


def unit_paths(u, stats=None):
    """Every subdivision path of a unit, in document order, no repeats.
    `abs:2`, `abs:2/nr:1`, `abs:2/nr:1/bst:a`, `abs:2/nr:1/bst:a/dbst:aa`;
    lists outside a numbered Absatz hang directly under the unit
    (`nr:3`, `nr:3/bst:b`)."""
    out, seen = [], set()

    def add(p):
        if p not in seen:
            seen.add(p)
            out.append(p)

    def walk(items, prefix):
        for it in items:
            k = item_kind(it.get("label", ""))
            if k is None:
                # an unlabelled or dash item is transparent: its
                # sub-items hang under the enclosing designation
                walk(it.get("items", []), prefix)
                continue
            p = (prefix + "/" if prefix else "") + f"{k}:{it['label']}"
            add(p)
            for lab in it.get("labels") or []:
                # "3. bis 6. (weggefallen)": Nummern 4, 5, 6 exist too
                if lab != it["label"] and item_kind(lab) == k:
                    add((prefix + "/" if prefix else "") + f"{k}:{lab}")
            if stats is not None:
                stats[k] += 1
            walk(it.get("items", []), p)

    for a in u.get("absaetze", []):
        lab = a.get("label", "")
        if lab:
            add(f"abs:{lab}")
            for more in a.get("labels") or []:
                add(f"abs:{more}")        # "(4) bis (6) (weggefallen)"
            if stats is not None:
                stats["abs"] += 1
            walk(a.get("items", []), f"abs:{lab}")
        else:
            walk(a.get("items", []), "")
    return out


# ---------------------------------------------------------------- tables

def unit_keys(u):
    """The keys a unit designates: [(ctx, kind, label), ...]."""
    if u["type"] not in KINDS:
        return []
    ctx = u.get("anlageCtx") or ""
    return [(ctx, u["type"], lab) for lab in (u.get("labels") or []) if lab]


RANGE_LABEL = re.compile(r"^(\d+[a-z]{0,2})\s*(?:bis|-|–)\s*(\d+[a-z]{0,2})$")


def label_order(lab):
    """'368c' -> (368, 'c'); None for labels that are not '<n><letters>'."""
    m = re.fullmatch(r"(\d+)([a-z]{0,2})", lab or "")
    return (int(m.group(1)), m.group(2)) if m else None


def sort_key(k):
    return (k[0], KINDS[k[1]], k[2])


class Table:
    """A law's designation table, as the Lean `Law` value states it."""

    def __init__(self, law, stats):
        self.slug = law["slug"]
        self.jurabk = law.get("jurabk") or ""
        self.title = law.get("title") or ""
        ents = []
        self.ranges = []      # repealed range units: (ctx, kind, lo, hi, enbez)
        self.covered = 0
        self.covered_keys = set()
        self.unit_info = {}   # unit id -> (ctx, kind, first label or None)
        self.key_units = defaultdict(list)   # key -> [(unit id, enbez)]
        for u in law["units"]:
            stats["units"] += 1
            stats["units_" + u["type"]] += 1
            if u.get("repealed"):
                stats["repealedUnits"] += 1
            paths = sorted(unit_paths(u, stats))   # code-point order = DeLaw.strLt
            keys = unit_keys(u)
            self.unit_info[u["id"]] = (u.get("anlageCtx") or "", u["type"],
                                       keys[0][2] if keys else None)
            for k in keys:
                ents.append((k, bool(u.get("repealed")), paths))
                self.key_units[k].append((u["id"], u.get("enbez", "")))
            m = RANGE_LABEL.match(u.get("label") or "")
            if m and u.get("repealed") and u["type"] in KINDS:
                self.ranges.append(((u.get("anlageCtx") or ""), u["type"],
                                    label_order(m.group(1)), label_order(m.group(2)),
                                    u.get("enbez", "")))
        # Designations printed only as headings (parse_gii "headings"):
        # EGBGB Art 248 over its §§, "Art 2 bis 6" placeholders, Anlage I
        # of the Einigungsvertrag. They exist; they never duplicate a unit.
        have = {e[0] for e in ents}
        for h in law.get("headings") or []:
            if h["type"] not in KINDS:
                continue
            for lab in h.get("labels") or []:
                k = (h.get("anlageCtx") or "", h["type"], lab)
                if lab and k not in have:
                    have.add(k)
                    ents.append((k, bool(h.get("repealed")), []))
                    self.key_units[k].append(("heading", h.get("partsPrintedAs")
                                              or f"(heading) {lab}"))
                    stats["headingEntries"] += 1
        self._ents = ents
        self.finalize()
        stats["entries"] += len(ents)
        stats["entriesRepealed"] += sum(1 for e in ents if e[1])
        stats["paths"] += sum(len(e[2]) for e in ents)

    def finalize(self):
        ents = self._ents
        # equal keys: the live unit first, so a reference to a designation
        # printed twice (a repealed placeholder and a live unit, ZHG § 12)
        # is checked against the live one; Lean only needs ascending keys
        ents.sort(key=lambda e: (sort_key(e[0]), e[1]))
        self.entries = ents
        self.sort_keys = [sort_key(e[0]) for e in ents]
        self.pos = {}
        for i, (k, _, _) in enumerate(ents):
            self.pos.setdefault(k, i)
        # Cited labels arrive without whitespace (find_citations.py
        # strips it: "40 b" -> "40b"), while a few model labels keep an
        # inner space ("Anlage I A"). Map the space-free spelling back
        # to the model's own key, but only when exactly one key has it,
        # so distinct labels ("Kap I I", "Kap II") are never merged.
        squeezed = defaultdict(set)
        for k in self.pos:
            squeezed[(k[0], k[1], re.sub(r"\s+", "", k[2]))].add(k)
        self.nospace = {sk: next(iter(ks)) for sk, ks in squeezed.items()
                        if len(ks) == 1 and next(iter(ks))[2] != sk[2]}

    def canon(self, key):
        """The model's key for a cited key (see `nospace`)."""
        if key in self.pos:
            return key
        return self.nospace.get(key, key)

    def cover(self, key):
        """A cited designation inside a repealed range whose inner labels
        the model cannot list ("§§ 368 bis 376d (weggefallen)" covers
        § 368c): add it as a repealed entry. Returns True if added."""
        if key in self.pos or key in self.covered_keys:
            return False
        o = label_order(key[2])
        if o is None:
            return False
        for ctx, kind, lo, hi, enbez in self.ranges:
            if ctx == key[0] and kind == key[1] and lo and hi and lo <= o <= hi:
                self._ents.append((key, True, []))
                self.covered_keys.add(key)
                self.key_units[key].append(("range", enbez))
                self.covered += 1
                return True
        return False

    def duplicates(self):
        """Mirror of DeLaw.duplicates on a sorted table."""
        out = []
        for a, b in zip(self.entries, self.entries[1:]):
            if a[0] == b[0]:
                out.append(b[0])
        return out

    def lookup(self, key):
        """(position, entry): the first entry with the key, or the gap
        where the key would stand (bisect on the sorted keys)."""
        i = self.pos.get(key)
        if i is not None:
            return i, self.entries[i]
        return bisect.bisect_left(self.sort_keys, sort_key(key)), None


def verdict(tbl, key, path):
    """Mirror of DeLaw.verdict: (verdict, upos, ppos). Positions of
    missing keys and paths are their gaps (bisect on sorted lists)."""
    upos, e = tbl.lookup(key)
    if e is None:
        return "unitMissing", upos, 0
    ppos = bisect.bisect_left(e[2], path)   # e[2] is sorted
    if e[1]:
        return "repealedTarget", upos, ppos
    if path == "":
        return "ok", upos, ppos
    if ppos < len(e[2]) and e[2][ppos] == path:
        return "ok", upos, ppos
    return "pathMissing", upos, ppos


# ---------------------------------------------------------------- Lean text

def lstr(s):
    """Lean string literal."""
    out = ['"']
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\x%02x" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def lkey(k):
    return f"⟨{lstr(k[0])}, .{k[1]}, {lstr(k[2])}⟩"


def lfault(f):
    site, slug, key, path = f
    return f"({lstr(site)}, {lstr(slug)}, {lkey(key)}, {lstr(path)})"


def llist(items):
    return "[" + ", ".join(items) + "]"


IDENT_OK = re.compile(r"[^A-Za-z0-9_]")


def make_idents(slugs):
    """slug -> Lean identifier fragment, unique."""
    out, used = {}, set()
    for s in sorted(slugs):
        base = "l_" + IDENT_OK.sub("_", s)
        name, n = base, 2
        while name in used:
            name, n = f"{base}_{n}", n + 1
        used.add(name)
        out[s] = name
    return out


def emit_list_def(lines, name, typ, items):
    """`def name : typ := ...`, split into chunks of LIST_CHUNK."""
    if len(items) <= LIST_CHUNK:
        lines.append(f"def {name} : {typ} := {llist(items)}")
        return
    parts = []
    for i in range(0, len(items), LIST_CHUNK):
        pn = f"{name}_{i // LIST_CHUNK}"
        lines.append(f"def {pn} : {typ} := {llist(items[i:i + LIST_CHUNK])}")
        parts.append(pn)
    lines.append(f"def {name} : {typ} := " + " ++ ".join(parts))


LEAF_BLOCK = 16   # entries per innermost tree definition


def ltree(items):
    """A balanced `Tree` over items (already Lean source), in order."""
    if not items:
        return ".leaf"
    m = len(items) // 2
    return f"(.node {m} {ltree(items[:m])} {items[m]} {ltree(items[m + 1:])})"


def emit_tree(lines, prefix, items, typ, counter):
    """A balanced tree over items (Lean source, in order). Small trees
    are written inline; larger ones are split into definitions, since
    Lean's parser slows down sharply on deeply nested parentheses: no
    definition nests more than log2(LEAF_BLOCK) levels. Returns a term."""
    if len(items) <= LEAF_BLOCK:
        return ltree(items)

    def tdef(lo, hi):
        counter[0] += 1
        name = f"{prefix}{counter[0]}"
        if hi - lo <= LEAF_BLOCK:
            lines.append(f"def {name} : Tree {typ} :=\n  {ltree(items[lo:hi])}")
            return name
        m = lo + (hi - lo) // 2
        left = tdef(lo, m)
        right = tdef(m + 1, hi)
        lines.append(f"def {name} : Tree {typ} := .node {m - lo} {left}\n  {items[m]}\n  {right}")
        return name

    return tdef(0, len(items))


def table_source(tbl, ident):
    """The law as a `Law`: entries and each entry's paths as balanced
    trees in sorted order (the order `Law.valid` proves)."""
    lines = []
    counter = [0]
    ents = []
    for (k, rep, paths) in tbl.entries:
        pt = emit_tree(lines, f"{ident}.p", [lstr(p) for p in paths], "String", counter)
        ents.append(f"⟨{lkey(k)}, {'true' if rep else 'false'}, {pt}⟩")
    root = emit_tree(lines, f"{ident}.t", ents, "Entry", counter)
    lines.append(f"def {ident} : Law := ⟨{lstr(tbl.slug)}, {lstr(tbl.jurabk)}, {lstr(tbl.title)}, {root}⟩")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- refs

def site_of(info, path):
    ctx, typ, label = info
    s = (ctx + "|" if ctx else "") + (f"{typ}:{label}" if label else typ)
    return s + ("/" + path if path else "")


def load_refs(refs_dir, slug):
    p = os.path.join(refs_dir, slug + ".jsonl")
    if not refs_dir or not os.path.exists(p):
        return None
    rows = []
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("//"):
                rows.append(json.loads(line))
    return rows


def classify_ref(row, slug, tables, stats):
    """A citation row -> (form, target slug, key, path, site) or None
    (with the reason counted in stats)."""
    form = row.get("form")
    if form not in FORMS:
        stats["skip_form_" + str(form)] += 1
        return None
    status = row.get("status")
    if status in SKIP_STATUS:
        # not a reference into federal law in force (EU, notes, dated
        # acts, ...) or the law name did not resolve: executable only
        stats[f"skip_{status}_{row.get('outOfScopeClass') or ''}".rstrip("_")] += 1
        return None
    src0 = row.get("src") or {}
    if src0.get("type") == "eingangsformel":
        # the enabling clause states the legal basis as it stood when the
        # regulation was made; unit E checks those separately
        stats["skip_eingangsformel"] += 1
        return None
    if row.get("pinnedVersion") or row.get("citedDate") or row.get("srcRepealed"):
        stats["skip_pinnedOrRepealedSource"] += 1
        return None
    if row.get("rangeInner"):
        # "§§ 3 bis 9": the ends are cited, the inner targets are only
        # implied (and ranges often span repealed units); not checked
        stats["skip_rangeInner"] += 1
        return None
    tgt = row.get("target") or {}
    src = row.get("src") or {}
    own = tables[slug]
    info = own.unit_info.get(src.get("unit"))
    if info is None:
        stats["skip_srcUnitUnknown"] += 1
        return None
    spath = src.get("path") or ""
    site = site_of(info, spath)
    path = tgt.get("path") or ""
    if form == "relative":
        # the target unit is the citing unit itself
        if info[2] is None or info[1] not in KINDS:
            stats["skip_relativeFromUndesignated"] += 1
            return None
        return form, slug, (info[0], info[1], info[2]), path, site
    kind = tgt.get("unitType")
    label = re.sub(r"\s+", "", tgt.get("label") or "")   # "40 b" -> "40b"
    if kind not in KINDS or not label:
        stats["skip_targetNotDesignation"] += 1
        return None
    tslug = slug if form == "internal" else tgt.get("slug")
    if not tslug:
        stats["skip_lawUnresolved"] += 1
        return None
    if tslug not in tables:
        stats["skip_lawNotInModel"] += 1
        return None
    if "anlageCtx" in tgt and tgt["anlageCtx"] is not None:
        ctx = tgt["anlageCtx"]
    elif form == "internal" and info[0] and (info[0], kind, label) in tables[tslug].pos:
        # inside an Anlage that restarts numbering, "§ 3" is the Anlage's § 3
        ctx = info[0]
    else:
        ctx = ""
    return form, tslug, tables[tslug].canon((ctx, kind, label)), path, site


# ---------------------------------------------------------------- main

def data_dir():
    return parse_gii.data_dir()


def load_laws(args):
    d = data_dir()
    only = set(args.only.split(",")) if args.only else None
    if args.raw:
        rawdir = os.path.join(d, "raw", "gii")
        slugs = sorted(only) if only else sorted(
            f[:-4] for f in os.listdir(rawdir) if f.endswith(".xml") and f != "gii-toc.xml")
        for s in slugs:
            yield parse_gii.parse_file(os.path.join(rawdir, s + ".xml"), s)
        return
    mdir = os.path.join(d, "model")
    idx = os.path.join(mdir, "index.json")
    if os.path.exists(idx):
        with open(idx, encoding="utf-8") as fh:
            slugs = [l["slug"] for l in json.load(fh)["laws"]]
    else:
        slugs = sorted(f[:-5] for f in os.listdir(mdir) if f.endswith(".json"))
    for s in slugs:
        if only and s not in only:
            continue
        with open(os.path.join(mdir, s + ".json"), encoding="utf-8") as fh:
            yield json.load(fh)


def snapshot(d, ext):
    """Files, total bytes and newest modification time (UTC) of the
    input directory, so a result names the data it was made from."""
    if not os.path.isdir(d):
        return None
    n = size = newest = 0
    for f in os.listdir(d):
        if f.endswith(ext):
            st = os.stat(os.path.join(d, f))
            n, size, newest = n + 1, size + st.st_size, max(newest, st.st_mtime)
    import datetime
    return {"files": n, "bytes": size,
            "newest": datetime.datetime.utcfromtimestamp(newest).strftime("%Y-%m-%dT%H:%M:%SZ")}


def write_if_changed(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            if fh.read() == text:
                return
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


HEADER = "-- Generated by tools/generate_lean.py. Do not edit by hand.\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated slugs")
    ap.add_argument("--raw", action="store_true", help="parse raw XML, not model/")
    ap.add_argument("--refs", help="refs dir (default $DELAW_DATA/refs)")
    ap.add_argument("--out", default=os.path.join(ROOT, "Gen"))
    ap.add_argument("--results", default=os.path.join(ROOT, "results"))
    ap.add_argument("--table-bytes", type=int, default=TABLE_CHUNK_BYTES)
    ap.add_argument("--shard-cost", type=int, default=CHECK_SHARD_COST)
    ap.add_argument("--tactic", default="decide +kernel")
    ap.add_argument("--refs-per-theorem", type=int, default=REFS_PER_THEOREM)
    args = ap.parse_args()
    refs_dir = args.refs or os.path.join(data_dir(), "refs")

    stats = Counter()
    tables = {}
    for law in load_laws(args):
        tables[law["slug"]] = Table(law, stats)
        stats["laws"] += 1
    print(f"tables: {len(tables)} laws, {stats['entries']} entries", file=sys.stderr)
    idents = make_idents(tables)

    # ---- designations covered by repealed ranges (needs the refs)
    cover_stats = Counter()
    for slug in sorted(tables):
        rows = load_refs(refs_dir, slug)
        for row in rows or []:
            c = classify_ref(row, slug, tables, cover_stats)
            if c is not None:
                tables[c[1]].cover(c[2])
    for t in tables.values():
        if t.covered:
            t.finalize()
            stats["entries"] += t.covered
            stats["entriesCoveredByRange"] += t.covered
            stats["entriesRepealed"] += t.covered

    # ---- references, verdicts (the one computation)
    per_law = {}      # slug -> {form: [(ref tuple...)]}
    faults = defaultdict(list)   # check -> rows
    refstats = Counter()
    for slug in sorted(tables):
        rows = load_refs(refs_dir, slug)
        if rows is None:
            continue
        refstats["lawsWithRefs"] += 1
        lists = {f: [] for f in FORMS}
        for row in rows:
            refstats["rows"] += 1
            c = classify_ref(row, slug, tables, refstats)
            if c is None:
                continue
            form, tslug, key, path, site = c
            v, upos, ppos = verdict(tables[tslug], key, path)
            lists[form].append(dict(site=site, tslug=tslug, key=key, path=path,
                                    upos=upos, ppos=ppos, v=v, row=row))
            refstats["checked_" + form] += 1
            refstats[f"verdict_{form}_{v}"] += 1
            # agreement with the executable verdict of tools/find_citations.py
            st = row.get("status") or "none"
            refstats[f"agree_{'resolved' if v == 'ok' else v}_vs_{st}"] += 1
        per_law[slug] = lists

    # ---- table modules
    out = args.out
    for sub in ("Tables", "Checks"):
        if os.path.isdir(os.path.join(out, sub)):
            shutil.rmtree(os.path.join(out, sub))
    table_mod = {}
    chunk, chunk_bytes, n_chunk = [], 0, 0
    table_files = []

    def flush_tables():
        nonlocal chunk, chunk_bytes, n_chunk
        if not chunk:
            return
        name = f"T{n_chunk:03d}"
        src = (HEADER + "import DeLaw.Basic\n\nset_option maxRecDepth 100000\n\n"
               "namespace DeLaw.Gen\nopen DeLaw\nnoncomputable section\n\n" + "\n".join(chunk) + "\nend\nend DeLaw.Gen\n")
        write_if_changed(os.path.join(out, "Tables", name + ".lean"), src)
        table_files.append(name)
        chunk, chunk_bytes, n_chunk = [], 0, n_chunk + 1

    for slug in sorted(tables):
        src = table_source(tables[slug], idents[slug])
        if chunk and chunk_bytes + len(src) > args.table_bytes:
            flush_tables()
        chunk.append(src)
        chunk_bytes += len(src)
        table_mod[slug] = f"T{n_chunk:03d}"
    flush_tables()
    write_if_changed(os.path.join(out, "Tables.lean"),
                     HEADER + "".join(f"import Gen.Tables.{t}\n" for t in table_files))

    # ---- check shards
    def ref_src(r, tix):
        k = r["key"]
        return (f"⟨{lstr(r['site'])}, {tix}, {lkey(k)}, {lstr(r['path'])}, "
                f"{r['upos']}, {r['ppos']}⟩")

    shard_laws, shard_cost, n_shard = [], 0, 0
    manifest = {"tables": table_mod, "checks": {}}
    theorems = 0
    tactic = args.tactic

    def law_block(slug):
        nonlocal theorems
        ident = idents[slug]
        tbl = tables[slug]
        L = [f"-- {slug}: {tbl.jurabk} {tbl.title}"[:200]]
        L.append(f"theorem {ident}.valid : Law.valid {ident} = true := by {tactic}")
        dups = tbl.duplicates()
        L.append(f"theorem {ident}.duplicates_eq : Law.duplicates {ident} = "
                 f"{llist([lkey(k) for k in dups])} := by {tactic}")
        theorems += 2
        for k in dups:
            faults["duplicateDesignation"].append(dict(
                theorem=f"DeLaw.Gen.{ident}.duplicates_eq", law=slug, cls="", site="",
                tslug=slug, key=k, path="",
                row={"src": {"unit": ";".join(str(i) for i, _ in tbl.key_units[k])},
                     "text": " | ".join(e for _, e in tbl.key_units[k])}))
        imports = {table_mod[slug]}
        lists = per_law.get(slug)
        if lists:
            for form in FORMS:
                rs = lists[form]
                if not rs:
                    continue
                short = CLASS_SHORT[form]
                tl = [slug] if form != "external" else sorted({r["tslug"] for r in rs})
                tix = {s: i for i, s in enumerate(tl)}
                imports |= {table_mod[s] for s in tl}
                L.append(f"def {ident}.{short}Tables : List Law := "
                         + llist([idents[s] for s in tl]))
                parts = [rs[i:i + args.refs_per_theorem]
                         for i in range(0, len(rs), args.refs_per_theorem)]
                for pi, part in enumerate(parts):
                    thm = f"{ident}.{short}" + (str(pi) if len(parts) > 1 else "")
                    emit_list_def(L, f"{thm}Refs", "List Ref",
                                  [ref_src(r, tix[r["tslug"]]) for r in part])
                    by_check = {c: [r for r in part if r["v"] == c] for c in CHECKS}
                    fsrc = {c: llist([lfault((r["site"], r["tslug"], r["key"], r["path"]))
                                      for r in by_check[c]]) for c in CHECKS}
                    L.append(f"theorem {thm} : check {ident}.{short}Tables {thm}Refs = "
                             f"⟨{fsrc['unitMissing']}, {fsrc['pathMissing']}, "
                             f"{fsrc['repealedTarget']}, []⟩ := by {tactic}")
                    theorems += 1
                    for check in CHECKS:
                        for r in by_check[check]:
                            faults[check].append(dict(theorem=f"DeLaw.Gen.{thm}", law=slug,
                                                      cls=form, site=r["site"], tslug=r["tslug"],
                                                      key=r["key"], path=r["path"], row=r["row"]))
        return "\n".join(L) + "\n", imports

    def law_cost(slug):
        """Estimated kernel + elaboration time in microseconds (measured
        on the BGB: about 1 ms per designation for `valid` and
        `duplicates`, about 1.5 ms per reference)."""
        c = 20_000 + len(tables[slug].entries) * 1_000
        for rs in (per_law.get(slug) or {}).values():
            c += len(rs) * 1_500
        return c

    def flush_shard():
        nonlocal shard_laws, shard_cost, n_shard
        if not shard_laws:
            return
        name = f"C{n_shard:03d}"
        blocks, imports = [], set()
        for s in shard_laws:
            b, im = law_block(s)
            blocks.append(b)
            imports |= im
            manifest["checks"][s] = name
        src = (HEADER + "import DeLaw.Basic\n" + "".join(f"import Gen.Tables.{t}\n" for t in sorted(imports))
               + "\nset_option maxRecDepth 100000\nset_option maxHeartbeats 0\n\n"
               "namespace DeLaw.Gen\nopen DeLaw\nnoncomputable section\n\n" + "\n".join(blocks) + "\nend\nend DeLaw.Gen\n")
        write_if_changed(os.path.join(out, "Checks", name + ".lean"), src)
        shard_laws, shard_cost, n_shard = [], 0, n_shard + 1

    for slug in sorted(tables):
        c = law_cost(slug)
        if shard_laws and shard_cost + c > args.shard_cost:
            flush_shard()
        shard_laws.append(slug)
        shard_cost += c
    flush_shard()
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=0, sort_keys=True)

    # ---- results
    os.makedirs(args.results, exist_ok=True)
    cols = ["theorem", "law", "class", "site", "target_slug", "target_ctx", "target_kind",
            "target_label", "target_path", "src_unit", "src_label", "text", "status_executable"]
    names = {"unitMissing": "unit-missing", "pathMissing": "path-missing",
             "repealedTarget": "repealed-target", "duplicateDesignation": "duplicate-designation"}
    for check, fname in names.items():
        with open(os.path.join(args.results, f"faults-{fname}.csv"), "w", newline="",
                  encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            for f in faults[check]:
                row = f["row"] or {}
                src = row.get("src") or {}
                k = f["key"]
                w.writerow([f["theorem"], f["law"], f["cls"], f["site"], f["tslug"], k[0], k[1], k[2],
                            f["path"], src.get("unit", ""), src.get("label", ""),
                            row.get("text", ""), row.get("status", "")])

    counts = {
        "laws": stats["laws"],
        "units": stats["units"],
        "unitsByType": {k[6:]: v for k, v in sorted(stats.items()) if k.startswith("units_")},
        "repealedUnits": stats["repealedUnits"],
        "designations": stats["entries"],
        "designationsRepealed": stats["entriesRepealed"],
        "absaetze": stats["abs"],
        "nummern": stats["nr"],
        "buchstaben": stats["bst"],
        "doppelbuchstaben": stats["dbst"],
        "dreifachbuchstaben": stats["tbst"],
        "paths": stats["paths"],
        "lawsWithRefs": refstats["lawsWithRefs"],
        "refRows": refstats["rows"],
        "refsChecked": {f: refstats["checked_" + f] for f in FORMS},
        "refsSkipped": {k[5:]: v for k, v in sorted(refstats.items()) if k.startswith("skip_")},
        "verdicts": {f: {v: refstats[f"verdict_{f}_{v}"] for v in ("ok",) + CHECKS} for f in FORMS},
        "faults": {c: len(faults[c]) for c in names},
        "leanVsExecutable": {k[6:]: v for k, v in sorted(refstats.items()) if k.startswith("agree_")},
        "faultsByClass": {c: dict(Counter(f["cls"] for f in faults[c])) for c in CHECKS},
        "lawsWithDuplicates": len({f["law"] for f in faults["duplicateDesignation"]}),
        "theorems": theorems,
        "tableModules": len(table_files),
        "checkShards": n_shard,
        "refsDir": os.path.relpath(refs_dir, ROOT) if refs_dir.startswith(ROOT) else "$DELAW_DATA/refs",
        "refsSnapshot": snapshot(refs_dir, ".jsonl"),
        "modelSnapshot": snapshot(os.path.join(data_dir(), "model"), ".json"),
    }
    with open(os.path.join(args.results, "counts.json"), "w", encoding="utf-8") as fh:
        json.dump(counts, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(json.dumps(counts, ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
