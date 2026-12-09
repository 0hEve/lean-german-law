import DeLaw.Basic

/-!
# DeLaw.Sound: what the generated theorems mean

The shards prove, per law, `Law.valid t = true`, and per reference
list, `check ts rs = ⟨unitMissing, pathMissing, repealedTarget, []⟩`.
This file proves, once for all laws, that these statements mean what
the fault lists say:

- `Tree.get?_eq`: on a `sized` tree, `get? i` is the `i`-th entry of the
  in-order list, so the positions index the table as listed.
- `absent_of_gap`: on a `valid` table, a key whose `gap` holds is
  carried by no entry at all. So a reference in a proved
  `unitMissing` list names a designation the law does not have,
  whatever positions the generator assigned.
- `verdict_unitMissing`: the verdict `unitMissing` on a valid target
  table means exactly that absence.

Core Lean only.
-/

set_option linter.unusedSimpArgs false

namespace DeLaw

/-! ## The order on keys is a strict total order -/

theorem charsLt_irrefl : ∀ a : List Char, charsLt a a = false
  | [] => rfl
  | c :: cs => by simp [charsLt, charsLt_irrefl cs]

theorem charsLt_trans : ∀ a b c : List Char,
    charsLt a b = true → charsLt b c = true → charsLt a c = true
  | [], [], _, h, _ => by simp [charsLt] at h
  | [], _ :: _, [], _, h => by simp [charsLt] at h
  | [], _ :: _, _ :: _, _, _ => rfl
  | _ :: _, [], _, h, _ => by simp [charsLt] at h
  | _ :: _, _ :: _, [], _, h => by simp [charsLt] at h
  | x :: xs, y :: ys, z :: zs, h1, h2 => by
    simp only [charsLt] at h1 h2 ⊢
    by_cases a1 : x.toNat < y.toNat
    · by_cases a2 : y.toNat < z.toNat
      · simp [show x.toNat < z.toNat by omega]
      · by_cases a3 : y.toNat = z.toNat
        · simp [show x.toNat < z.toNat by omega]
        · simp [a2, a3] at h2
    · by_cases b1 : x.toNat = y.toNat
      · simp [a1, b1] at h1
        by_cases a2 : y.toNat < z.toNat
        · simp [show x.toNat < z.toNat by omega]
        · by_cases a3 : y.toNat = z.toNat
          · simp [a2, a3] at h2
            simp [show ¬ x.toNat < z.toNat by omega, show x.toNat = z.toNat by omega,
              charsLt_trans xs ys zs h1 h2]
          · simp [a2, a3] at h2
      · simp [a1, b1] at h1

theorem charsLt_total : ∀ a b : List Char,
    a ≠ b → charsLt a b = true ∨ charsLt b a = true
  | [], [], h => absurd rfl h
  | [], _ :: _, _ => Or.inl rfl
  | _ :: _, [], _ => Or.inr rfl
  | x :: xs, y :: ys, h => by
    simp only [charsLt]
    by_cases a1 : x.toNat < y.toNat
    · simp [a1]
    · by_cases b1 : x.toNat = y.toNat
      · have hx : x = y := Char.ext (UInt32.toNat_inj.mp b1)
        subst hx
        have : xs ≠ ys := fun e => h (by rw [e])
        simpa using charsLt_total xs ys this
      · simp [show y.toNat < x.toNat by omega]

theorem strLt_irrefl (a : String) : strLt a a = false := charsLt_irrefl a.data

theorem strLt_trans (a b c : String) (h1 : strLt a b = true) (h2 : strLt b c = true) :
    strLt a c = true := charsLt_trans _ _ _ h1 h2

theorem strLt_total (a b : String) (h : a ≠ b) : strLt a b = true ∨ strLt b a = true :=
  charsLt_total _ _ (fun e => h (String.ext e))

theorem UKind.idx_inj : ∀ a b : UKind, a.idx = b.idx → a = b := by
  intro a b; cases a <;> cases b <;> simp [UKind.idx]

theorem Key.lt_irrefl (a : Key) : Key.lt a a = false := by
  simp [Key.lt, strLt_irrefl]

theorem Key.lt_trans (a b c : Key) (h1 : Key.lt a b = true) (h2 : Key.lt b c = true) :
    Key.lt a c = true := by
  obtain ⟨ac, ak, al⟩ := a
  obtain ⟨bc, bk, bl⟩ := b
  obtain ⟨cc, ck, cl⟩ := c
  simp only [Key.lt] at *
  by_cases e1 : ac = bc
  · subst e1
    by_cases e2 : ac = cc
    · subst e2
      simp only [if_true] at h1 h2 ⊢
      by_cases k1 : ak = bk
      · subst k1
        by_cases k2 : ak = ck
        · subst k2
          simp only [if_true] at h1 h2 ⊢
          exact strLt_trans _ _ _ h1 h2
        · simp only [k2, if_false] at h2 ⊢
          exact h2
      · simp only [k1, if_false, decide_eq_true_eq] at h1
        by_cases k2 : bk = ck
        · subst k2
          simp only [k1, if_false, decide_eq_true_eq]
          exact h1
        · simp only [k2, if_false, decide_eq_true_eq] at h2
          have : ak ≠ ck := fun e => by subst e; omega
          simp only [this, if_false, decide_eq_true_eq]
          omega
    · simp only [e2, if_true, if_false] at h2 ⊢
      exact h2
  · simp only [e1, if_false] at h1
    by_cases e2 : bc = cc
    · subst e2
      simp only [e1, if_false]
      exact h1
    · simp only [e2, if_false] at h2
      have : ac ≠ cc := fun e => by
        subst e
        have := strLt_trans _ _ _ h1 h2
        rw [strLt_irrefl] at this
        exact Bool.false_ne_true this
      simp only [this, if_false]
      exact strLt_trans _ _ _ h1 h2

theorem Key.lt_total (a b : Key) (h : a ≠ b) : Key.lt a b = true ∨ Key.lt b a = true := by
  obtain ⟨ac, ak, al⟩ := a
  obtain ⟨bc, bk, bl⟩ := b
  simp only [Key.lt]
  by_cases e1 : ac = bc
  · subst e1
    simp only [if_true]
    by_cases k1 : ak = bk
    · subst k1
      simp only [if_true]
      exact strLt_total _ _ (fun e => h (by rw [e]))
    · have k2 : bk ≠ ak := fun e => k1 e.symm
      simp only [k1, k2, if_false, decide_eq_true_eq]
      have : ak.idx ≠ bk.idx := fun e => k1 (UKind.idx_inj _ _ e)
      omega
  · have e2 : bc ≠ ac := fun e => e1 e.symm
    simp only [e1, e2, if_false]
    exact strLt_total _ _ e1

/-! ## Ascending lists are pairwise ordered

For any strict order `lt` that is irreflexive, transitive and total
(on distinct elements), "not smaller" is transitive, so a list in
which no element is smaller than its predecessor is pairwise ordered.
Instantiated below for keys (`Key.lt`) and paths (`strLt`). -/

section Generic
variable {α β : Type}

theorem notLt_trans (lt : β → β → Bool)
    (trans : ∀ a b c, lt a b = true → lt b c = true → lt a c = true)
    (total : ∀ a b, a ≠ b → lt a b = true ∨ lt b a = true)
    (a b c : β) (h1 : lt b a = false) (h2 : lt c b = false) : lt c a = false := by
  cases h : lt c a
  · rfl
  · exfalso
    by_cases e : a = b
    · subst e; rw [h] at h2; exact Bool.false_ne_true h2.symm
    · rcases total a b e with h3 | h3
      · have := trans _ _ _ h h3
        rw [h2] at this; exact Bool.false_ne_true this
      · rw [h1] at h3; exact Bool.false_ne_true h3

theorem ascendingFrom_pairwise (f : α → β) (lt : β → β → Bool)
    (trans : ∀ a b c, lt a b = true → lt b c = true → lt a c = true)
    (total : ∀ a b, a ≠ b → lt a b = true ∨ lt b a = true) :
    ∀ (p : α) (l : List α), ascendingFrom f lt p l = true →
      List.Pairwise (fun x y => lt (f y) (f x) = false) (p :: l)
  | p, [], _ => by simp
  | p, b :: rest, h => by
    simp only [ascendingFrom, Bool.and_eq_true, Bool.not_eq_true'] at h
    have ih := ascendingFrom_pairwise f lt trans total b rest h.2
    refine List.Pairwise.cons ?_ ih
    intro x hx
    rcases List.mem_cons.mp hx with hx | hx
    · subst hx; exact h.1
    · exact notLt_trans lt trans total _ _ _ h.1 (List.rel_of_pairwise_cons ih hx)

theorem ascendingOn_pairwise (f : α → β) (lt : β → β → Bool)
    (trans : ∀ a b c, lt a b = true → lt b c = true → lt a c = true)
    (total : ∀ a b, a ≠ b → lt a b = true ∨ lt b a = true)
    (l : List α) (h : ascendingOn f lt l = true) :
    List.Pairwise (fun x y => lt (f y) (f x) = false) l := by
  cases l with
  | nil => simp
  | cons a rest => exact ascendingFrom_pairwise f lt trans total a rest h

end Generic

/-! ## Trees index their in-order list -/

namespace Tree
variable {α : Type}

theorem toListAux_eq : ∀ (t : Tree α) (acc : List α), toListAux t acc = toList t ++ acc
  | leaf, acc => rfl
  | node _ l x r, acc => by
    simp only [toList, toListAux]
    rw [toListAux_eq l, toListAux_eq r, toListAux_eq l (x :: toListAux r []), toListAux_eq r]
    simp

theorem toList_node (nl : Nat) (l : Tree α) (x : α) (r : Tree α) :
    toList (node nl l x r) = toList l ++ x :: toList r := by
  show toListAux l (x :: toListAux r []) = _
  rw [toListAux_eq l]
  rfl

theorem count_eq : ∀ t : Tree α, count t = (toList t).length
  | leaf => rfl
  | node _ l _ r => by
    rw [toList_node]; simp [count, count_eq l, count_eq r]; omega

theorem get?_eq : ∀ (t : Tree α) (i : Nat), sized t = true → get? t i = (toList t)[i]?
  | leaf, i, _ => by simp [get?, toList, toListAux]
  | node nl l x r, i, h => by
    simp only [sized, Bool.and_eq_true, Nat.beq_eq] at h
    obtain ⟨⟨hn, hl⟩, hr⟩ := h
    rw [count_eq] at hn
    rw [toList_node]
    simp only [get?]
    cases hb : Nat.ble nl i
    · have : i < (toList l).length := by
        have : ¬ nl ≤ i := fun h' => by rw [Nat.ble_eq_true_of_le h'] at hb; cases hb
        omega
      rw [get?_eq l i hl, List.getElem?_append_left this]
    · have hle : nl ≤ i := Nat.le_of_ble_eq_true hb
      cases he : Nat.beq i nl
      · have hne : i ≠ nl := fun h' => by rw [h', Nat.beq_refl] at he; cases he
        rw [get?_eq r _ hr, List.getElem?_append_right (by omega)]
        rw [List.getElem?_cons]
        simp [show i - (toList l).length ≠ 0 by omega]
        congr 1; omega
      · have hi : i = nl := Nat.eq_of_beq_eq_true he
        rw [List.getElem?_append_right (by omega)]
        simp [hi, hn]

end Tree

/-! ## A gap proves absence -/

theorem nth?_eq {α : Type} : ∀ (l : List α) (i : Nat), nth? l i = l[i]?
  | [], _ => rfl
  | _ :: _, 0 => rfl
  | _ :: as, n + 1 => by simp [nth?, nth?_eq as n]

/-- On a sorted index, a value whose gap holds is no element's value. -/
theorem absent_of_gapOn {α β : Type} (f : α → β) (lt : β → β → Bool)
    (irrefl : ∀ a, lt a a = false)
    (trans : ∀ a b c, lt a b = true → lt b c = true → lt a c = true)
    (total : ∀ a b, a ≠ b → lt a b = true ∨ lt b a = true)
    (t : Tree α) (k : β) (i : Nat) (hv : t.sortedOn f lt = true)
    (hg : gapOn f lt t k i = true) : ∀ e ∈ t.toList, f e ≠ k := by
  simp only [Tree.sortedOn, Bool.and_eq_true] at hv
  obtain ⟨hs, ha⟩ := hv
  have hpw := List.pairwise_iff_getElem.mp (ascendingOn_pairwise f lt trans total _ ha)
  intro e he hek
  obtain ⟨j, hj, rfl⟩ := List.getElem_of_mem he
  simp only [gapOn, Bool.and_eq_true] at hg
  obtain ⟨hlo, hhi⟩ := hg
  by_cases hji : j < i
  · -- the element before the gap is smaller than k, and not smaller than e
    cases i with
    | zero => omega
    | succ i' =>
      simp only [Tree.get?_eq _ _ hs] at hlo
      have hi' : i' < t.toList.length := by
        cases h : t.toList[i']? with
        | none => rw [h] at hlo; simp at hlo
        | some _ => exact (List.getElem?_eq_some_iff.mp h).1
      rw [List.getElem?_eq_getElem hi'] at hlo
      simp only at hlo
      have hle : lt (f t.toList[i']) (f t.toList[j]) = false := by
        by_cases hji' : j = i'
        · subst hji'; exact irrefl _
        · exact hpw j i' hj hi' (by omega)
      rw [hek, hlo] at hle
      exact Bool.false_ne_true hle.symm
  · -- the element at the gap is larger than k, and not larger than e
    simp only [Tree.get?_eq _ _ hs] at hhi
    have hi : i < t.toList.length := by omega
    rw [List.getElem?_eq_getElem hi] at hhi
    simp only at hhi
    have hle : lt (f t.toList[j]) (f t.toList[i]) = false := by
      by_cases hij : i = j
      · subst hij; exact irrefl _
      · exact hpw i j hi hj (by omega)
    rw [hek, hhi] at hle
    exact Bool.false_ne_true hle.symm

/-- On a valid table, a key whose gap holds is carried by no entry. -/
theorem absent_of_gap (t : Law) (k : Key) (i : Nat) (hv : t.valid = true)
    (hg : gap t.entries k i = true) : ∀ e ∈ t.entries.toList, e.key ≠ k := by
  simp only [Law.valid, Bool.and_eq_true] at hv
  exact absent_of_gapOn Entry.key Key.lt Key.lt_irrefl Key.lt_trans Key.lt_total
    t.entries k i hv.1 hg

theorem pathsSorted_mem : ∀ (es : List Entry) (e : Entry), pathsSorted es = true → e ∈ es →
    e.paths.sortedOn id strLt = true
  | [], _, _, h => by simp at h
  | x :: xs, e, hs, hm => by
    simp only [pathsSorted, Bool.and_eq_true] at hs
    rcases List.mem_cons.mp hm with h | h
    · subst h; exact hs.1
    · exact pathsSorted_mem xs e hs.2 h

/-- On a valid table, a path whose gap holds in an entry of the table
    is not a path of that entry. -/
theorem absent_of_pathGap (t : Law) (e : Entry) (he : e ∈ t.entries.toList) (p : String)
    (i : Nat) (hv : t.valid = true) (hg : pathGap e p i = true) : p ∉ e.paths.toList := by
  simp only [Law.valid, Bool.and_eq_true] at hv
  have hs := pathsSorted_mem _ e hv.2 he
  intro hm
  exact absent_of_gapOn id strLt strLt_irrefl strLt_trans strLt_total e.paths p i hs hg p hm rfl

/-- The verdict `unitMissing` on a valid target table means the cited
    key is carried by no entry of the target law. -/
theorem verdict_unitMissing (ts : List Law) (r : Ref) (t : Law)
    (ht : nth? ts r.tgt = some t) (hv : t.valid = true)
    (h : verdict ts r = .unitMissing) : ∀ e ∈ t.entries.toList, e.key ≠ r.key := by
  apply absent_of_gap t r.key r.upos hv
  simp only [verdict, ht] at h
  split at h
  · split at h
    · unfold foundVerdict at h
      repeat (first | split at h | simp_all)
    · split at h
      · assumption
      · simp at h
  · split at h
    · assumption
    · simp at h

/-- The verdict `pathMissing` on a valid target table means the cited
    key is there (at `upos`) and the cited path is not among its paths. -/
theorem verdict_pathMissing (ts : List Law) (r : Ref) (t : Law)
    (ht : nth? ts r.tgt = some t) (hv : t.valid = true)
    (h : verdict ts r = .pathMissing) :
    ∃ e, t.entries.get? r.upos = some e ∧ e.key = r.key ∧ e.repealed = false ∧
      r.path ∉ e.paths.toList := by
  simp only [verdict, ht] at h
  split at h
  · rename_i e he
    split at h
    · rename_i hk
      refine ⟨e, he, hk, ?_, ?_⟩
      · unfold foundVerdict at h; split at h <;> simp_all
      · have hmem : e ∈ t.entries.toList := by
          simp only [Law.valid, Tree.sortedOn, Bool.and_eq_true] at hv
          rw [Tree.get?_eq _ _ hv.1.1] at he
          exact List.mem_of_getElem? he
        apply absent_of_pathGap t e hmem r.path r.ppos hv
        unfold foundVerdict at h
        repeat (first | split at h | simp_all)
    · split at h <;> simp at h
  · split at h <;> simp at h

end DeLaw
