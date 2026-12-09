/-!
# DeLaw.Basic: core types and checks for formalised German federal law

German federal law as plain Lean values, faults as data, checks as
decidable functions whose results are proved by `decide` in the
generated shards (`Gen/`). Core Lean only, no Mathlib.

Every function below is defined by structural recursion, so the kernel
can evaluate it.

## What a law is here

A law (`Law`) is its GII slug, its abbreviation, its title and its
designation table (`entries`). One entry is one designation: an
identity `Key` = (Anlage context, kind, label), whether the unit is
repealed ("(weggefallen)"), and the subdivision paths the unit has
(`abs:2`, `abs:2/nr:1`, `abs:2/nr:1/bst:a`, `nr:3`, ...; see
docs/SCHEMA.md). A range unit "§§ 3 bis 6 (weggefallen)" is four
entries, § 3 to § 6, all repealed.

The entries are in ascending key order (`Key.lt`), stored as a
balanced binary tree whose nodes carry their sizes. Per law, the
shards prove `Law.valid`: the sizes are right and the in-order list of
entries is ascending. That order makes the duplicate check exact with
one comparison per neighbouring pair (`duplicates`), and it makes
absence provable from two neighbours (`gap`).

## What a reference is here

A reference (`Ref`) names a citing site, a target table (an index into
the list of tables the check is given), a target `Key` and a target
path. It also carries two positions, computed by the generator: where
the key stands in the target table (`upos`) and where the path stands
in the entry's paths (`ppos`). For a key that is not in the table,
`upos` is the gap where it would stand.

Why positions: searching a table per reference is what ran the
reference project (lean-canadian-law) out of memory, and walking a
list to a position costs the kernel memory in proportion to the
position (measured here: 300 lookups into the BGB's 2,800 entries took
4 GB). With the tree, one lookup is about log2(n) steps. A reference
that resolves costs one lookup and one key comparison (and a short
path search). A reference whose key is missing costs two lookups and
two comparisons: the entries on both sides of the gap. Positions are
not trusted: a position that neither holds the key nor marks its gap
gives the verdict `badPosition`, and every shard proves that no
reference has it.

DeLaw/Sound.lean proves, once for all laws, that on a `valid` table a
`unitMissing` verdict means the cited key is carried by no entry
(`verdict_unitMissing`), and `check_eq` below proves that the one-pass
`check` the shards state is the three fault lists `unitMissing`,
`pathMissing`, `repealedTarget` plus the empty guard `badPosition`.
-/

namespace DeLaw

/-- What a designation designates. -/
inductive UKind where
  | para    -- § (Paragraph)
  | art     -- Artikel
  | anlage  -- Anlage
  deriving DecidableEq, Repr

/-- Order of kinds, used for the table order. -/
def UKind.idx : UKind → Nat
  | .para => 0
  | .art => 1
  | .anlage => 2

/-- Identity of a designation inside one law: the Anlage the unit sits
    in (`""` in the body, `"Anlage 1"` inside Anlage 1, where numbering
    may restart), the kind, and the label (`"823"`, `"5a"`, `"74"`). -/
structure Key where
  ctx : String
  kind : UKind
  label : String
  deriving DecidableEq, Repr

/-- Strict lexicographic order on character lists, by code point. -/
def charsLt : List Char → List Char → Bool
  | [], [] => false
  | [], _ :: _ => true
  | _ :: _, [] => false
  | a :: as, b :: bs =>
    if a.toNat < b.toNat then true
    else if a.toNat = b.toNat then charsLt as bs
    else false

/-- Strict order on strings, by code point (Python's `str` order). -/
def strLt (a b : String) : Bool := charsLt a.data b.data

/-- Strict order on keys: by context, then kind, then label. -/
def Key.lt (a b : Key) : Bool :=
  if a.ctx = b.ctx then
    if a.kind = b.kind then strLt a.label b.label
    else decide (a.kind.idx < b.kind.idx)
  else strLt a.ctx b.ctx

/-- A binary tree whose nodes carry the number of elements in their
    left subtree, so finding the `i`-th element compares `i` with a
    number literal at each level. -/
inductive Tree (α : Type) where
  | leaf
  | node (nl : Nat) (l : Tree α) (x : α) (r : Tree α)
  deriving Repr

namespace Tree
variable {α : Type}

/-- The number of elements, counted. -/
def count : Tree α → Nat
  | leaf => 0
  | node _ l _ r => l.count + r.count + 1

/-- Every node's `nl` is the count of its left subtree. -/
def sized : Tree α → Bool
  | leaf => true
  | node nl l _ r => Nat.beq nl l.count && l.sized && r.sized

/-- In-order elements, prepended to `acc`. -/
def toListAux : Tree α → List α → List α
  | leaf, acc => acc
  | node _ l x r, acc => toListAux l (x :: toListAux r acc)

/-- In-order elements. -/
def toList (t : Tree α) : List α := toListAux t []

/-- The `i`-th element in order (0-based), in about log2(count) steps
    on a balanced, `sized` tree. Written with `Nat.ble`/`Nat.beq`,
    which the kernel evaluates on literals directly. -/
def get? : Tree α → Nat → Option α
  | leaf, _ => none
  | node nl l x r, i =>
    match Nat.ble nl i with
    | false => l.get? i
    | true =>
      match Nat.beq i nl with
      | true => some x
      | false => r.get? (i - nl - 1)

end Tree

/-- One designation of a law: its key, whether it is repealed, and
    its subdivision paths, in ascending order (`strLt`), as a tree. -/
structure Entry where
  key : Key
  repealed : Bool
  paths : Tree String
  deriving Repr

/-- One law: slug (GII directory name), abbreviation, title, and its
    designation table. -/
structure Law where
  slug : String
  jurabk : String
  title : String
  entries : Tree Entry
  deriving Repr

/-- A reference from a citing site to a designation (and possibly a
    subdivision path) in the law `tgt` of the table list the check is
    given. `site` is `"para:434/abs:2"` style (prefixed by the Anlage
    context and `|` inside an Anlage). -/
structure Ref where
  site : String
  tgt : Nat
  key : Key
  path : String
  upos : Nat
  ppos : Nat
  deriving Repr

/-- A proved fault: citing site, target law slug, target key, target
    path. -/
abbrev Fault := String × String × Key × String

/-- `n`-th element of a list, by structural recursion (used only on
    the short list of tables a check is given). -/
def nth? {α : Type} : List α → Nat → Option α
  | [], _ => none
  | a :: _, 0 => some a
  | _ :: as, n + 1 => nth? as n

section Order
variable {α β : Type} (f : α → β) (lt : β → β → Bool)

/-- No element of the list is smaller (by `lt` on `f`) than its
    predecessor, `prev` first. -/
def ascendingFrom (prev : α) : List α → Bool
  | [] => true
  | b :: rest => !(lt (f b) (f prev)) && ascendingFrom b rest

/-- Non-descending order: no element is followed by a smaller one. -/
def ascendingOn : List α → Bool
  | [] => true
  | a :: rest => ascendingFrom f lt a rest

/-- `k` belongs strictly between positions `i - 1` and `i` of the tree
    (in order): the element before `i` (if any) is smaller and the
    element at `i` (if any) larger. On a `sized` tree whose in-order
    list is `ascendingOn`, this means no element equals `k`
    (DeLaw/Sound.lean). -/
def gapOn (t : Tree α) (k : β) (i : Nat) : Bool :=
  (match i with
   | 0 => true
   | j + 1 => match t.get? j with
     | some e => lt (f e) k
     | none => false) &&
  (match t.get? i with
   | some e => lt k (f e)
   | none => true)

end Order

/-- A tree is a sorted index: its sizes are right and its in-order
    list ascends. -/
def Tree.sortedOn {α β : Type} (f : α → β) (lt : β → β → Bool) (t : Tree α) : Bool :=
  t.sized && ascendingOn f lt t.toList

/-- Keys equal to their predecessor, `prev` first. -/
def duplicatesFrom (prev : Entry) : List Entry → List Key
  | [] => []
  | b :: rest =>
    if prev.key = b.key then b.key :: duplicatesFrom b rest else duplicatesFrom b rest

/-- Keys that occur twice in a row. On an ascending list, equal keys
    stand next to each other, so this lists every duplicate
    designation (a key three times appears twice). -/
def duplicates : List Entry → List Key
  | [] => []
  | a :: rest => duplicatesFrom a rest

/-- Every entry's paths form a sorted index. -/
def pathsSorted : List Entry → Bool
  | [] => true
  | e :: es => e.paths.sortedOn id strLt && pathsSorted es

/-- The table is well formed: the entries form a sorted index by key
    (so `Tree.get?` finds the `i`-th entry in order, and `gap` proves
    absence), and so do the paths of every entry. Proved per law in
    the shards. -/
def Law.valid (t : Law) : Bool :=
  t.entries.sortedOn Entry.key Key.lt && pathsSorted t.entries.toList

/-- Duplicate designations of a law (exact on a `valid` table). -/
def Law.duplicates (t : Law) : List Key := DeLaw.duplicates t.entries.toList

/-- The gap for a key among the entries. -/
def gap (es : Tree Entry) (k : Key) (i : Nat) : Bool := gapOn Entry.key Key.lt es k i

/-- The gap for a path among an entry's paths. -/
def pathGap (e : Entry) (p : String) (i : Nat) : Bool := gapOn id strLt e.paths p i

/-- How a reference fares against its target table. -/
inductive Verdict where
  | ok
  | unitMissing  -- no designation with the cited key
  | repealed     -- the designation exists but is repealed
  | pathMissing  -- the designation exists, the cited path does not
  | badPosition  -- the positions prove nothing (never generated)
  deriving DecidableEq, Repr

/-- The verdict on a reference whose target entry `e` was found. A
    repealed target is reported as repealed whatever path is cited.
    The path is found at `ppos`, or `ppos` is its gap (missing). -/
def foundVerdict (e : Entry) (r : Ref) : Verdict :=
  if e.repealed then .repealed
  else if r.path = "" then .ok
  else match e.paths.get? r.ppos with
    | some q =>
      if q = r.path then .ok
      else if pathGap e r.path r.ppos then .pathMissing
      else .badPosition
    | none => if pathGap e r.path r.ppos then .pathMissing else .badPosition

/-- The verdict for one reference. The entry at `upos` either has the
    cited key (found), or `upos` is the gap where the key would stand
    (missing), or the generator's position is wrong (`badPosition`). -/
def verdict (ts : List Law) (r : Ref) : Verdict :=
  match nth? ts r.tgt with
  | none => .badPosition
  | some t =>
    match t.entries.get? r.upos with
    | some e =>
      if e.key = r.key then foundVerdict e r
      else if gap t.entries r.key r.upos then .unitMissing
      else .badPosition
    | none => if gap t.entries r.key r.upos then .unitMissing else .badPosition

/-- The slug of table `i`. -/
def slugOf (ts : List Law) (i : Nat) : String :=
  match nth? ts i with
  | some t => t.slug
  | none => ""

/-- The fault a reference is reported as. -/
def Ref.fault (ts : List Law) (r : Ref) : Fault := (r.site, slugOf ts r.tgt, r.key, r.path)

/-- The references whose verdict is `v`, as faults, in order. -/
def faultsOf (v : Verdict) (ts : List Law) : List Ref → List Fault
  | [] => []
  | r :: rs => if verdict ts r = v then r.fault ts :: faultsOf v ts rs else faultsOf v ts rs

/-- References whose target designation does not exist. -/
def unitMissing (ts : List Law) (rs : List Ref) : List Fault := faultsOf .unitMissing ts rs

/-- References whose target designation exists but not the cited
    subdivision path. -/
def pathMissing (ts : List Law) (rs : List Ref) : List Fault := faultsOf .pathMissing ts rs

/-- References whose target designation is repealed: not dangling,
    but a loose end. -/
def repealedTarget (ts : List Law) (rs : List Ref) : List Fault := faultsOf .repealed ts rs

/-- References whose positions prove nothing. Empty for every list
    the generator writes; a guard, so that no reference can drop out of
    all three fault lists unseen. -/
def badPosition (ts : List Law) (rs : List Ref) : List Fault := faultsOf .badPosition ts rs

/-- The four lists of one reference list. -/
structure Report where
  unitMissing : List Fault
  pathMissing : List Fault
  repealedTarget : List Fault
  badPosition : List Fault
  deriving DecidableEq, Repr

/-- Sort one reference into the report, by its verdict. -/
def Report.add (ts : List Law) (r : Ref) (rep : Report) : Report :=
  match verdict ts r with
  | .ok => rep
  | .unitMissing => { rep with unitMissing := r.fault ts :: rep.unitMissing }
  | .pathMissing => { rep with pathMissing := r.fault ts :: rep.pathMissing }
  | .repealed => { rep with repealedTarget := r.fault ts :: rep.repealedTarget }
  | .badPosition => { rep with badPosition := r.fault ts :: rep.badPosition }

/-- All four lists in one pass over the references, so each verdict
    is computed once. `check_eq` proves it equal to the four separate
    lists. -/
def check (ts : List Law) : List Ref → Report
  | [] => ⟨[], [], [], []⟩
  | r :: rs => Report.add ts r (check ts rs)

/-- `check` is the four fault lists, each exactly as its own function
    states it. -/
theorem check_eq (ts : List Law) (rs : List Ref) :
    check ts rs = ⟨unitMissing ts rs, pathMissing ts rs, repealedTarget ts rs,
      badPosition ts rs⟩ := by
  induction rs with
  | nil => rfl
  | cons r rs ih =>
    simp only [check, ih, Report.add, unitMissing, pathMissing, repealedTarget,
      badPosition, faultsOf]
    cases verdict ts r <;> rfl

end DeLaw
