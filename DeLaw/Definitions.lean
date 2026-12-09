import DeLaw.Basic
import DeLaw.Sound

/-!
# DeLaw.Definitions: definition references (unit D)

"T im Sinne des § X Abs. Y": does the cited provision carry a
definition of T? The facts are the output of two executable tools:
`tools/find_definitions.py` extracts definitions from the text (German
federal law has no Definition tag), and `tools/check_definitions.py`
finds the references and their terms. Neither is proved. What the
kernel checks is the lookup: given the extracted definitions of a law
and the references into it, the generated shards (`Gen/Definitions/`)
state the exact list of references whose target carries no extracted
definition of the referring term, and prove it by `decide`.

## Tables

A definition table (`DefTable`) holds one entry per (unit key,
canonical term key, path): the designation the definition sits in (or
is stated for), the term in canonical form (lower case, umlauts folded,
inflection endings stripped, see tools/def_text.py), and the
subdivision path. Entries are sorted by (key, term), not strictly:
one term can be defined at several paths of one unit.

## References

A reference (`DRef`) names its site, the target table, the target key
and path, and its candidate term keys. Each candidate carries the
block `[lo, hi)` of table positions whose entries have (key, term) =
(target key, candidate), computed by the generator. The kernel checks
the block: the entry before `lo` is smaller, the entry at `hi` larger,
every entry inside has the pair. A target *carries a definition* when
some candidate's block holds an entry whose path is compatible with the
cited path (`compat`: equal, or one inside the other). A block whose
bounds do not check gives `badPosition`, and every shard proves that
no reference has it.

`dverdict_undefined` below proves, once for all laws, that on a valid
table the verdict `undefined` means no entry of the table has the
target key, one of the candidate terms and a compatible path, whatever
blocks the generator wrote.
-/

namespace DeLaw

/-- One definition entry: where it applies (unit key and path) and the
    canonical key of the defined term. -/
structure DefEntry where
  key : Key
  term : String
  path : String
  deriving Repr

/-- The sort key of an entry. -/
def DefEntry.dk (e : DefEntry) : Key × String := (e.key, e.term)

/-- Strict order on (key, term) pairs: by key, then term. -/
def dkLt (a b : Key × String) : Bool :=
  if a.1 = b.1 then strLt a.2 b.2 else Key.lt a.1 b.1

/-- A law's definition table. -/
structure DefTable where
  slug : String
  defs : Tree DefEntry
  deriving Repr

/-- The table is a sorted index by (key, term). Proved per table in
    the shards. -/
def DefTable.valid (t : DefTable) : Bool := t.defs.sortedOn DefEntry.dk dkLt

/-- `a` is a prefix of `b` (character lists). -/
def charsPrefix : List Char → List Char → Bool
  | [], _ => true
  | _ :: _, [] => false
  | a :: as, b :: bs => decide (a = b) && charsPrefix as bs

/-- Path `p` lies inside path `q` (`abs:1/nr:2` inside `abs:1`), or is it. -/
def within (p q : String) : Bool :=
  decide (p = q) || charsPrefix (q.data ++ ['/']) p.data

/-- Two paths are compatible: one of them is empty (the whole unit), or
    one lies inside the other. -/
def compat (p q : String) : Bool :=
  decide (p = "") || decide (q = "") || within p q || within q p

/-- A candidate term of a reference, with its block in the target
    table. -/
structure Cand where
  term : String
  lo : Nat
  hi : Nat
  deriving Repr

/-- A definition reference: citing site, target table index, target
    key and path, candidate terms. -/
structure DRef where
  site : String
  tgt : Nat
  key : Key
  path : String
  cands : List Cand
  deriving Repr

/-- How a reference fares. -/
inductive DVerdict where
  | defined      -- some candidate is defined at a compatible path
  | undefined    -- no candidate is (proved from the blocks)
  | badPosition  -- the blocks prove nothing (never generated)
  deriving DecidableEq, Repr

/-- Scan `n` entries from position `i`: `some true` when one has pair
    `dk` and a path compatible with `p`; `some false` when all have pair
    `dk` and none a compatible path; `none` when one does not have
    pair `dk` (or is missing). -/
def scanBlock (t : Tree DefEntry) (dk : Key × String) (p : String) : Nat → Nat → Option Bool
  | _, 0 => some false
  | i, n + 1 =>
    match t.get? i with
    | none => none
    | some e =>
      if e.dk = dk then (if compat e.path p then some true else scanBlock t dk p (i + 1) n)
      else none

/-- The entry before `lo` (if any) is smaller than `dk`. -/
def below (t : Tree DefEntry) (dk : Key × String) : Nat → Bool
  | 0 => true
  | j + 1 => match t.get? j with
    | some e => dkLt e.dk dk
    | none => false

/-- The entry at `hi` (if any) is larger than `dk`. -/
def above (t : Tree DefEntry) (dk : Key × String) (hi : Nat) : Bool :=
  match t.get? hi with
  | some e => dkLt dk e.dk
  | none => true

/-- The verdict for one candidate. -/
def candVerdict (t : Tree DefEntry) (k : Key) (p : String) (c : Cand) : DVerdict :=
  match scanBlock t (k, c.term) p c.lo (c.hi - c.lo) with
  | some true => .defined
  | some false =>
    if Nat.ble c.lo c.hi && below t (k, c.term) c.lo && above t (k, c.term) c.hi
    then .undefined else .badPosition
  | none => .badPosition

/-- The verdict over all candidates: defined if one is, undefined if
    all are. -/
def candsVerdict (t : Tree DefEntry) (k : Key) (p : String) : List Cand → DVerdict
  | [] => .undefined
  | c :: cs =>
    match candVerdict t k p c, candsVerdict t k p cs with
    | .defined, _ => .defined
    | _, .defined => .defined
    | .undefined, .undefined => .undefined
    | _, _ => .badPosition

/-- The verdict for one reference. -/
def dverdict (ts : List DefTable) (r : DRef) : DVerdict :=
  match nth? ts r.tgt with
  | none => .badPosition
  | some t => candsVerdict t.defs r.key r.path r.cands

/-- A proved fault: site, target slug, target key, target path, the
    first candidate term. -/
abbrev DFault := String × String × Key × String × String

/-- The slug of table `i`. -/
def dslugOf (ts : List DefTable) (i : Nat) : String :=
  match nth? ts i with
  | some t => t.slug
  | none => ""

/-- The fault a reference is reported as. -/
def DRef.fault (ts : List DefTable) (r : DRef) : DFault :=
  (r.site, dslugOf ts r.tgt, r.key, r.path,
   match r.cands with
   | c :: _ => c.term
   | [] => "")

/-- The references whose verdict is `v`, as faults, in order. -/
def dfaultsOf (v : DVerdict) (ts : List DefTable) : List DRef → List DFault
  | [] => []
  | r :: rs => if dverdict ts r = v then r.fault ts :: dfaultsOf v ts rs else dfaultsOf v ts rs

/-- References whose target carries no extracted definition of the
    term. -/
def undefinedRefs (ts : List DefTable) (rs : List DRef) : List DFault :=
  dfaultsOf .undefined ts rs

/-- References whose blocks prove nothing (empty for every generated
    list: a guard). -/
def badRefs (ts : List DefTable) (rs : List DRef) : List DFault :=
  dfaultsOf .badPosition ts rs

/-- Both lists. -/
structure DReport where
  undefined : List DFault
  badPosition : List DFault
  deriving DecidableEq, Repr

/-- Sort one reference into the report. -/
def DReport.add (ts : List DefTable) (r : DRef) (rep : DReport) : DReport :=
  match dverdict ts r with
  | .defined => rep
  | .undefined => { rep with undefined := r.fault ts :: rep.undefined }
  | .badPosition => { rep with badPosition := r.fault ts :: rep.badPosition }

/-- Both lists in one pass, each verdict computed once. -/
def dcheck (ts : List DefTable) : List DRef → DReport
  | [] => ⟨[], []⟩
  | r :: rs => DReport.add ts r (dcheck ts rs)

/-- `dcheck` is the two lists, each as its own function states it. -/
theorem dcheck_eq (ts : List DefTable) (rs : List DRef) :
    dcheck ts rs = ⟨undefinedRefs ts rs, badRefs ts rs⟩ := by
  induction rs with
  | nil => rfl
  | cons r rs ih =>
    simp only [dcheck, ih, DReport.add, undefinedRefs, badRefs, dfaultsOf]
    cases dverdict ts r <;> rfl

/-! ## Soundness: `undefined` means absent -/

theorem dkLt_irrefl (a : Key × String) : dkLt a a = false := by
  simp [dkLt, strLt_irrefl]

theorem dkLt_trans (a b c : Key × String) (h1 : dkLt a b = true) (h2 : dkLt b c = true) :
    dkLt a c = true := by
  obtain ⟨ak, at'⟩ := a
  obtain ⟨bk, bt⟩ := b
  obtain ⟨ck, ct⟩ := c
  simp only [dkLt] at *
  by_cases e1 : ak = bk
  · subst e1
    simp only [if_true] at h1
    by_cases e2 : ak = ck
    · subst e2
      simp only [if_true] at h2 ⊢
      exact strLt_trans _ _ _ h1 h2
    · simp only [e2, if_false] at h2 ⊢
      exact h2
  · simp only [e1, if_false] at h1
    by_cases e2 : bk = ck
    · subst e2
      simp only [e1, if_false]
      exact h1
    · simp only [e2, if_false] at h2
      have hac : ak ≠ ck := fun e => by
        subst e
        have := Key.lt_trans _ _ _ h1 h2
        rw [Key.lt_irrefl] at this
        exact Bool.false_ne_true this
      simp only [hac, if_false]
      exact Key.lt_trans _ _ _ h1 h2

theorem dkLt_total (a b : Key × String) (h : a ≠ b) : dkLt a b = true ∨ dkLt b a = true := by
  obtain ⟨ak, at'⟩ := a
  obtain ⟨bk, bt⟩ := b
  simp only [dkLt]
  by_cases e1 : ak = bk
  · subst e1
    simp only [if_true]
    exact strLt_total _ _ (fun e => h (by rw [e]))
  · have e2 : bk ≠ ak := fun e => e1 e.symm
    simp only [e1, e2, if_false]
    exact Key.lt_total _ _ e1

/-- A block scan that ends in `some false` covers only entries with the
    pair, none with a compatible path. -/
theorem scanBlock_false (t : Tree DefEntry) (dk : Key × String) (p : String) :
    ∀ (n i : Nat), scanBlock t dk p i n = some false →
      ∀ j e, i ≤ j → j < i + n → t.get? j = some e → compat e.path p = false := by
  intro n
  induction n with
  | zero => intro i _ j e h1 h2; omega
  | succ n ih =>
    intro i h j e hij hjn hget
    simp only [scanBlock] at h
    cases hgi : t.get? i with
    | none => rw [hgi] at h; simp at h
    | some e' =>
      rw [hgi] at h
      simp only at h
      by_cases hdk : e'.dk = dk
      · simp only [hdk, if_true] at h
        cases hc : compat e'.path p
        · simp only [hc] at h
          by_cases hji : j = i
          · subst hji
            rw [hgi] at hget
            cases hget
            exact hc
          · exact ih (i + 1) h j e (by omega) (by omega) hget
        · simp [hc] at h
      · simp [hdk] at h

/-- On a valid table, an `undefined` candidate verdict means no entry
    has the target key, the candidate term and a compatible path. -/
theorem candVerdict_undefined (t : DefTable) (hv : t.valid = true) (k : Key) (p : String)
    (c : Cand) (h : candVerdict t.defs k p c = .undefined) :
    ∀ e ∈ t.defs.toList, e.key = k → e.term = c.term → compat e.path p = false := by
  simp only [DefTable.valid, Tree.sortedOn, Bool.and_eq_true] at hv
  obtain ⟨hs, ha⟩ := hv
  have hpw := List.pairwise_iff_getElem.mp
    (ascendingOn_pairwise DefEntry.dk dkLt dkLt_trans dkLt_total _ ha)
  simp only [candVerdict] at h
  cases hsc : scanBlock t.defs (k, c.term) p c.lo (c.hi - c.lo) with
  | none => rw [hsc] at h; simp at h
  | some b =>
    rw [hsc] at h
    cases b with
    | true => simp at h
    | false =>
      simp only at h
      split at h
      · rename_i hb
        simp only [Bool.and_eq_true, Nat.ble_eq] at hb
        obtain ⟨⟨hle, hbel⟩, habv⟩ := hb
        intro e he hk htm
        obtain ⟨j, hj, rfl⟩ := List.getElem_of_mem he
        have hdk : DefEntry.dk t.defs.toList[j] = (k, c.term) := by
          simp [DefEntry.dk, hk, htm]
        by_cases hlo : j < c.lo
        · -- the entry before the block is smaller than the pair
          exfalso
          cases hl : c.lo with
          | zero => omega
          | succ l =>
            rw [hl] at hbel
            simp only [below, Tree.get?_eq _ _ hs] at hbel
            have hl' : l < t.defs.toList.length := by
              cases h' : t.defs.toList[l]? with
              | none => rw [h'] at hbel; simp at hbel
              | some _ => exact (List.getElem?_eq_some_iff.mp h').1
            rw [List.getElem?_eq_getElem hl'] at hbel
            simp only at hbel
            have hnot : dkLt (DefEntry.dk t.defs.toList[l]) (DefEntry.dk t.defs.toList[j])
                = false := by
              by_cases hjl : j = l
              · subst hjl; exact dkLt_irrefl _
              · exact hpw j l hj hl' (by omega)
            rw [hdk, hbel] at hnot
            exact Bool.false_ne_true hnot.symm
        · by_cases hhi : c.hi ≤ j
          · -- the entry after the block is larger than the pair
            exfalso
            simp only [above, Tree.get?_eq _ _ hs] at habv
            have hh : c.hi < t.defs.toList.length := by omega
            rw [List.getElem?_eq_getElem hh] at habv
            simp only at habv
            have hnot : dkLt (DefEntry.dk t.defs.toList[j]) (DefEntry.dk t.defs.toList[c.hi])
                = false := by
              by_cases hij : c.hi = j
              · subst hij; exact dkLt_irrefl _
              · exact hpw c.hi j hh hj (by omega)
            rw [hdk, habv] at hnot
            exact Bool.false_ne_true hnot.symm
          · -- inside the block: the scan saw it
            apply scanBlock_false t.defs (k, c.term) p (c.hi - c.lo) c.lo hsc j _ (by omega)
              (by omega)
            rw [Tree.get?_eq _ _ hs]
            exact List.getElem?_eq_getElem hj
      · simp at h

theorem candsVerdict_undefined (t : DefTable) (hv : t.valid = true) (k : Key) (p : String) :
    ∀ (cs : List Cand), candsVerdict t.defs k p cs = .undefined →
      ∀ c ∈ cs, ∀ e ∈ t.defs.toList, e.key = k → e.term = c.term →
        compat e.path p = false
  | [], _, c, hc => by simp at hc
  | c :: cs, h, c', hc' => by
    simp only [candsVerdict] at h
    have hboth : candVerdict t.defs k p c = .undefined ∧
        candsVerdict t.defs k p cs = .undefined := by
      revert h
      cases candVerdict t.defs k p c <;> cases candsVerdict t.defs k p cs <;> simp
    rcases List.mem_cons.mp hc' with h1 | h1
    · subst h1
      exact candVerdict_undefined t hv k p _ hboth.1
    · exact candsVerdict_undefined t hv k p cs hboth.2 c' h1

/-- The verdict `undefined` on a valid target table means: no entry of
    the table has the cited key, one of the reference's candidate
    terms, and a path compatible with the cited path. -/
theorem dverdict_undefined (ts : List DefTable) (r : DRef) (t : DefTable)
    (ht : nth? ts r.tgt = some t) (hv : t.valid = true) (h : dverdict ts r = .undefined) :
    ∀ e ∈ t.defs.toList, e.key = r.key → e.term ∈ r.cands.map Cand.term →
      compat e.path r.path = false := by
  intro e he hk hterm
  simp only [dverdict, ht] at h
  obtain ⟨c, hc, hct⟩ := List.mem_map.mp hterm
  exact candsVerdict_undefined t hv r.key r.path r.cands h c hc e he hk hct.symm

end DeLaw
