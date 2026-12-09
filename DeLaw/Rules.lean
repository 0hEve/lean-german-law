import DeLaw.Basic

/-!
# DeLaw.Rules: typed rules for a bounded slice (unit R, rules pilot)

The third layer. Layer 1 has every federal law as data, layer 2
proves which references point nowhere. This layer encodes, by hand,
what a bounded slice of provisions *says*: the kind of norm, the
conditions (Tatbestandsmerkmale), the legal consequence (Rechtsfolge),
and how each provision relates to others ("unbeschadet", "vorbehaltlich",
"handelt nicht rechtswidrig", ...). The slice and the encoding live in
`tools/rules_data_*.py`; `tools/rules_pilot.py` checks every quote
against the official XML (executable layer) and writes the slice files
`Rules/*.lean`, whose theorems the kernel checks with `decide`.

## Representation, stated plainly

- A rule is data, not a formula. `statement` is the rule in plain
  English, `conditions` its Tatbestandsmerkmale, `consequence` its
  Rechtsfolge, `quote` the source words verbatim. Nothing here decides
  a case; the encoding is tested for faithfulness by a second reading
  (results/rules-second-reading.json), not for legal reasoning.
- A rule's `src` is the law slug, the unit (§ or Artikel) and the
  subdivision path of layer 1 (`abs:2`, `abs:1/nr:4a`, `""` for a unit
  without numbered Absätze). Satz numbers are carried in `satz` but are
  not part of the path: sentence splitting is heuristic (docs/SCHEMA.md),
  so the Satz is checked by the executable layer only.
- Relations are edges, not deletions. A provision that says
  "unbeschadet", "bleibt unberührt", "abweichend", "Dies gilt nicht"
  keeps its own rule; the edge names the target and quotes the trigger
  words. A target is one of: an encoded rule (`Target.rule`, proved to
  resolve), a provision outside the slice (`Target.prov`, proved to
  exist in the structural facts generated from layer 1), or something
  that is not one provision (`Target.other`: "die allgemeinen Gesetze",
  "every statute that limits a Grundrecht").
- `explicit` says whether the text itself points at the target (by
  designation, by an anaphor such as "dieses Recht" / "Dies gilt nicht",
  or by a term the target defines, "Notwehr"), or whether the encoder
  identified the target by subject matter (§ 827 BGB does not cite
  § 823; it excludes "Verantwortlichkeit" for damage). Edges with
  `explicit = false` are encoder judgement and are counted apart.

Core Lean only. Every check below is a `Bool` function by structural
recursion over lists, so `decide +kernel` evaluates it.
-/

namespace DeLaw.Rules
open DeLaw

/-- The kind of norm a rule states. The twelve kinds of the brief, plus
    `principle` (a state-structure principle or declaration with no
    addressee-specific modality: Art. 20 Abs. 1 GG) and `saving` (a
    clause that keeps another provision intact: "bleibt unberührt"),
    both forced by provisions of this slice. -/
inductive Kind where
  | duty
  | prohibition
  | permission
  | power
  | right
  | definition
  | sanction
  | exception
  | justification   -- Rechtfertigungsgrund: the act is not unlawful
  | excuse          -- Entschuldigungsgrund: the actor is not culpable
  | limitation      -- Schranke of a right, or a limit on a consequence
  | procedural
  | principle
  | saving
  deriving DecidableEq, Repr

/-- How a rule relates to another provision. The German trigger words
    are quoted on every edge (`Edge.words`). -/
inductive Rel where
  | unbeschadet          -- "unbeschadet", "bleibt unberührt": target kept intact
  | vorbehaltlich        -- "vorbehaltlich", "sofern ... nicht nach Absatz 1 ... ausgeschlossen", "im übrigen": this rule yields to the target
  | abweichend           -- "abweichend", "an die Stelle ... tritt", "statt": derogates from the target
  | nachMassgabe         -- "nach Maßgabe": operates only within the target's terms
  | gesetzesvorbehalt    -- simple statutory reservation: "durch Gesetz oder auf Grund eines Gesetzes", "durch die Gesetze"
  | qualifiziert         -- qualified statutory reservation: statute only for named ends or on named conditions
  | verfassungsschranke  -- limit stated by the constitution itself, no statute needed
  | schrankenSchranke    -- limit on the limitation of a right (Art. 19 Abs. 1, 2 GG)
  | ausgestaltung        -- "Das Nähere regelt ein Bundesgesetz": statute shapes, does not limit
  | verwirkung           -- forfeiture of the target right (Art. 18 GG)
  | ewigkeit             -- entrenchment against constitutional amendment (Art. 79 Abs. 3 GG)
  | ausnahme             -- "es sei denn", "Dies gilt nicht", "außer", "tritt nicht ein, wenn": exception to the target
  | beschraenkt          -- "nur", "jedoch nur, soweit": narrows the target's consequence
  | entsprechend         -- "gilt entsprechend", "Die gleiche Verpflichtung trifft": applies the target to another case
  | fiktion              -- "wie wenn": deeming
  | rechtfertigt         -- "handelt nicht rechtswidrig": removes unlawfulness of the target act
  | entschuldigt         -- "handelt ohne Schuld", "wird nicht bestraft": removes culpability / punishment
  | haftungsausschluss   -- "ist ... nicht verantwortlich": excludes civil responsibility under the target
  | strafmilderung       -- "kann nach § 49 Abs. 1 gemildert werden"
  | rechtsfolge          -- supplies the content of the target's consequence ("Wer zum Schadensersatz verpflichtet ist")
  | verweis              -- plain reference or use of a term the target defines
  deriving DecidableEq, Repr

/-- What an edge points at. -/
inductive Target where
  | rule (id : String)
  | prov (slug : String) (kind : UKind) (label : String) (path : String)
  | other (what : String)
  deriving DecidableEq, Repr

/-- One relation edge. `words`: the trigger words, verbatim from the
    source text (checked by tools/rules_pilot.py). -/
structure Edge where
  rel : Rel
  target : Target
  explicit : Bool
  words : String
  note : String
  deriving DecidableEq, Repr

/-- Where a rule comes from: law slug, unit kind and label, layer-1
    subdivision path, and Satz ("" for the whole path, "2", "1-2"). -/
structure Source where
  slug : String
  kind : UKind
  label : String
  path : String
  satz : String
  deriving DecidableEq, Repr

/-- Legal goods (Rechtsgüter) a rule lists, in the words of the text:
    `leib` (StGB) and `koerper` (BGB) are kept apart, as the texts are. -/
inductive Gut where
  | leben
  | koerper
  | gesundheit
  | leib
  | koerperlicheUnversehrtheit
  | freiheit
  | ehre
  | eigentum
  | sexuelleSelbstbestimmung
  | sonstigesRecht
  | anderesRechtsgut
  deriving DecidableEq, Repr

/-- The mental element a rule states as a condition. `keine` means the
    rule states none. -/
inductive Culpa where
  | keine
  | vorsatz
  | vorsatzOderFahrlaessigkeit
  | fahrlaessigkeit
  | verschulden
  deriving DecidableEq, Repr

/-- One hand-encoded rule. -/
structure Rule where
  id : String
  src : Source
  kind : Kind
  addressee : String
  statement : String
  conditions : List String
  consequence : String
  edges : List Edge
  goods : List Gut
  culpa : Culpa
  quote : String
  deriving Repr

/-- A unit of layer 1, as far as the rules need it: key, the heading it
    stands under (innermost Gliederung), whether it is repealed, and all
    its subdivision paths. Generated from `model/<slug>.json`. -/
structure UnitFact where
  slug : String
  kind : UKind
  label : String
  heading : String
  repealed : Bool
  paths : List String
  deriving Repr

/-! ## Lookups -/

/-- The fact for a unit, if generated. -/
def findUnit (fs : List UnitFact) (slug : String) (k : UKind) (label : String) :
    Option UnitFact :=
  fs.find? (fun f => f.slug == slug && decide (f.kind = k) && f.label == label)

/-- A unit exists, is not repealed, and has `path` (or `path` is `""`). -/
def provExists (fs : List UnitFact) (slug : String) (k : UKind) (label path : String) : Bool :=
  match findUnit fs slug k label with
  | some f => !f.repealed && (path == "" || f.paths.contains path)
  | none => false

/-- The rule with this id. -/
def findRule (rs : List Rule) (id : String) : Option Rule :=
  rs.find? (fun r => r.id == id)

/-- The heading a rule's unit stands under. -/
def headingOf (fs : List UnitFact) (r : Rule) : String :=
  match findUnit fs r.src.slug r.src.kind r.src.label with
  | some f => f.heading
  | none => ""

/-! ## The mechanical checks every slice file proves -/

/-- All rule ids are distinct. -/
def idsUnique (rs : List Rule) : Bool :=
  (rs.map (·.id)).eraseDups.length == rs.length

/-- Every rule's source unit and path exist in layer 1 and are not
    repealed. -/
def sourcesExist (fs : List UnitFact) (rs : List Rule) : Bool :=
  rs.all (fun r => provExists fs r.src.slug r.src.kind r.src.label r.src.path)

/-- Every rule carries a quote, a statement, a consequence, and every
    edge carries its trigger words. -/
def textPresent (rs : List Rule) : Bool :=
  rs.all (fun r => !r.quote.isEmpty && !r.statement.isEmpty && !r.consequence.isEmpty &&
    r.edges.all (fun e => !e.words.isEmpty))

/-- Every edge marked internal (`Target.rule`) resolves to an encoded
    rule other than the rule itself. -/
def internalEdgesResolve (rs : List Rule) : Bool :=
  rs.all (fun r => r.edges.all (fun e =>
    match e.target with
    | .rule t => t != r.id && (findRule rs t).isSome
    | _ => true))

/-- Every edge to a provision outside the slice names a unit and path
    that exist in layer 1. -/
def provEdgesExist (fs : List UnitFact) (rs : List Rule) : Bool :=
  rs.all (fun r => r.edges.all (fun e =>
    match e.target with
    | .prov s k l p => provExists fs s k l p
    | _ => true))

/-- An edge marked as outside the slice really is: no encoded rule
    comes from exactly that unit and path. (A whole-unit target `""`
    of a unit with encoded rules at deeper paths is allowed: it names
    the whole Artikel.) -/
def provEdgesOutside (rs : List Rule) : Bool :=
  rs.all (fun r => r.edges.all (fun e =>
    match e.target with
    | .prov s k l p => !(rs.any (fun r2 =>
        r2.src.slug == s && decide (r2.src.kind = k) && r2.src.label == l && r2.src.path == p))
    | _ => true))

/-- Edge relations that limit a right. -/
def Rel.limits : Rel → Bool
  | .gesetzesvorbehalt | .qualifiziert | .verfassungsschranke | .verwirkung => true
  | _ => false

/-- Statutory reservations (simple or qualified). -/
def Rel.statutory : Rel → Bool
  | .gesetzesvorbehalt | .qualifiziert => true
  | _ => false

/-- Kind and edges agree: an edge that removes unlawfulness sits on a
    justification and every justification carries one; the same for
    excuses; an edge that limits a right points at a rule of kind
    `right`; a liability exclusion sits on an exception. -/
def kindsConsistent (rs : List Rule) : Bool :=
  rs.all (fun r =>
    (r.edges.any (fun e => e.rel == .rechtfertigt)) == (r.kind == .justification) &&
    (r.edges.any (fun e => e.rel == .entschuldigt)) == (r.kind == .excuse) &&
    r.edges.all (fun e =>
      (!(e.rel == .haftungsausschluss) || r.kind == .exception) &&
      (!e.rel.limits || match e.target with
        | .rule t => match findRule rs t with
          | some r2 => r2.kind == .right
          | none => false
        | _ => true)))

/-! ## Queries used by the combination theorems

Facts about the encoding, computed over it. They are as good as the
encoding, which the second reading measures. -/

/-- Ids of the rules of a kind. -/
def idsOfKind (rs : List Rule) (k : Kind) : List String :=
  (rs.filter (fun r => r.kind == k)).map (·.id)

/-- The rules that carry an edge of relation `rel` to rule `t`. -/
def sourcesOf (rs : List Rule) (rel : Rel) (t : String) : List String :=
  (rs.filter (fun r => r.edges.any (fun e => e.rel == rel && e.target == .rule t))).map (·.id)

/-- The encoded rules that rule `id` points at with relation `rel`. -/
def targetsOf (rs : List Rule) (id : String) (rel : Rel) : List String :=
  match findRule rs id with
  | some r => r.edges.filterMap (fun e =>
      if e.rel == rel then match e.target with
        | .rule t => some t
        | _ => none
      else none)
  | none => []

/-- An edge of relation `rel` from rule `src` to rule `tgt` exists. -/
def edgeExists (rs : List Rule) (src tgt : String) (rel : Rel) : Bool :=
  (targetsOf rs src rel).contains tgt

/-- Ids of the rights whose unit stands under `heading`. -/
def rightsUnder (fs : List UnitFact) (rs : List Rule) (heading : String) : List String :=
  (rs.filter (fun r => r.kind == .right && headingOf fs r == heading)).map (·.id)

/-- The rules that limit right `t` by a statutory reservation. -/
def statutoryLimitsOf (rs : List Rule) (t : String) : List String :=
  (rs.filter (fun r => r.edges.any (fun e => e.rel.statutory && e.target == .rule t))).map (·.id)

/-- Rights (from the list `ids`) that some statute may limit. -/
def withStatutoryReservation (rs : List Rule) (ids : List String) : List String :=
  ids.filter (fun t => !(statutoryLimitsOf rs t).isEmpty)

/-- Rights (from `ids`) with no statutory reservation anywhere in the
    encoding: "vorbehaltlos". -/
def withoutStatutoryReservation (rs : List Rule) (ids : List String) : List String :=
  ids.filter (fun t => (statutoryLimitsOf rs t).isEmpty)

/-- Rights (from `ids`) limited by the constitution itself only: some
    limiting or derogating edge (`abweichend`: Art. 10 Abs. 2 S. 2
    displaces Art. 19 Abs. 4 S. 1), none statutory. -/
def constitutionallyLimitedOnly (rs : List Rule) (ids : List String) : List String :=
  ids.filter (fun t => (statutoryLimitsOf rs t).isEmpty &&
    rs.any (fun r => r.edges.any (fun e =>
      (e.rel.limits || e.rel == .abweichend) && e.target == .rule t)))

/-- The goods a rule lists. -/
def goodsOf (rs : List Rule) (id : String) : List Gut :=
  match findRule rs id with
  | some r => r.goods
  | none => []

/-- The mental element a rule states. -/
def culpaOf (rs : List Rule) (id : String) : Culpa :=
  match findRule rs id with
  | some r => r.culpa
  | none => .keine

/-- The kind of a rule. -/
def kindOf (rs : List Rule) (id : String) : Option Kind :=
  (findRule rs id).map (·.kind)

/-- `a` lists only goods that `b` lists too. -/
def goodsSubset (a b : List Gut) : Bool := a.all (fun g => b.contains g)

/-- The step of the three-stage offence structure (Tatbestand,
    Rechtswidrigkeit, Schuld) at which a kind of rule removes
    liability. A justification removes the second, an excuse the third.
    This is the doctrinal reading of the two kinds, stated once here so
    that the combination theorems can state the difference. -/
inductive Stage where
  | tatbestand
  | rechtswidrigkeit
  | schuld
  deriving DecidableEq, Repr

/-- The stage a kind removes, for the two kinds that remove one. -/
def Kind.removes : Kind → Option Stage
  | .justification => some .rechtswidrigkeit
  | .excuse => some .schuld
  | _ => none

end DeLaw.Rules
