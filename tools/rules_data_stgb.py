"""Hand-encoded rules: Strafgesetzbuch (slug stgb).

Slice: §§ 13, 15, 16, 17 (omission, intent, mistakes) and §§ 32 to 35
(Notwehr, Notwehrexzess, rechtfertigender and entschuldigender Notstand).

Conventions:
- "handelt nicht rechtswidrig" makes a rule a `justification`;
  "handelt ohne Schuld" an `excuse`. § 33 ("wird nicht bestraft") is
  carried as an `excuse`, following the prevailing reading that it is an
  Entschuldigungsgrund; the edge quotes its own words.
- The target of a justification or excuse is the act committed, not one
  provision: `Target.other`.
- "kann nach § 49 Abs. 1 gemildert werden" is a `sanction` rule (it sets
  the punishment frame) with a `strafmilderung` edge to § 49 Abs. 1,
  which is outside the slice.
"""
from rules_schema import E, O, P, R, S

T = "stgb"


def PA(label, path="", satz=""):
    return S(T, "para", label, path, satz)


ACT = O("the act committed (any offence)")
P49 = P(T, "para", "49", "abs:1")

RULES = [
    # ---------------------------------------------------------------- § 13
    R("StGB-13-1", PA("13", "abs:1"), "definition", "courts applying criminal statutes",
      "A person who fails to avert a result that belongs to the definition of a criminal offence is punishable under that statute only if he is legally responsible for ensuring that the result does not occur, and if the omission corresponds to bringing about the offence by a positive act.",
      ["failure to avert a result", "the result belongs to the statutory definition of an offence", "a legal duty to ensure that the result does not occur (guarantor position)", "the omission is equivalent to commission by a positive act"],
      "Liability for the offence by omission; without these conditions, no liability by omission.",
      "Wer es unterläßt, einen Erfolg abzuwenden, der zum Tatbestand eines Strafgesetzes gehört, ist nach diesem Gesetz nur dann strafbar, wenn er rechtlich dafür einzustehen hat, daß der Erfolg nicht eintritt, und wenn das Unterlassen der Verwirklichung des gesetzlichen Tatbestandes durch ein Tun entspricht.",
      [E("beschraenkt", O("every offence whose definition includes a result"), "nur dann strafbar",
         note="Extends result offences to omissions and limits that extension at once.")]),
    R("StGB-13-2", PA("13", "abs:2"), "sanction", "the court",
      "The penalty may be mitigated under § 49 Abs. 1.",
      ["liability by omission under Abs. 1"],
      "Optional mitigation of the penalty.",
      "Die Strafe kann nach § 49 Abs. 1 gemildert werden.",
      [E("strafmilderung", P49, "nach § 49 Abs. 1 gemildert"),
       E("verweis", "StGB-13-1", "Die Strafe", explicit=False)]),

    # ---------------------------------------------------------------- § 15
    R("StGB-15", PA("15"), "definition", "courts applying criminal statutes",
      "Only intentional conduct is punishable, unless the law expressly makes negligent conduct punishable.",
      ["intentional conduct, or", "negligent conduct where a statute expressly penalises it"],
      "Without intent, and without an express negligence offence, the conduct is not punishable.",
      "Strafbar ist nur vorsätzliches Handeln, wenn nicht das Gesetz fahrlässiges Handeln ausdrücklich mit Strafe bedroht.",
      [E("ausnahme", O("statutes that expressly penalise negligent conduct"), "wenn nicht das Gesetz fahrlässiges Handeln ausdrücklich mit Strafe bedroht")],
      culpa="vorsatz"),

    # ---------------------------------------------------------------- § 16
    R("StGB-16-1-1", PA("16", "abs:1", "1"), "definition", "courts",
      "A person who, when committing the act, is unaware of a circumstance that belongs to the statutory definition of the offence does not act intentionally (mistake of fact).",
      ["at the time of the act", "unaware of a circumstance belonging to the statutory definition"],
      "No intent; liability for the intentional offence is excluded.",
      "Wer bei Begehung der Tat einen Umstand nicht kennt, der zum gesetzlichen Tatbestand gehört, handelt nicht vorsätzlich.",
      [E("verweis", "StGB-15", "handelt nicht vorsätzlich", explicit=False,
         note="Negates the intent that § 15 requires; not an exception to § 15.")],
      note="Kind (fix cycle 3): negative delimitation of intent, the counterpart to the unwritten definition of Vorsatz; carried as `definition` (first pass: exception)."),
    R("StGB-16-1-2", PA("16", "abs:1", "2"), "saving", "courts",
      "Liability for negligent commission remains unaffected.",
      [],
      "The person may still be punished for a negligence offence where one exists.",
      "Die Strafbarkeit wegen fahrlässiger Begehung bleibt unberührt.",
      [E("unbeschadet", "StGB-15", "bleibt unberührt", explicit=False,
         note="Keeps the negligence branch of § 15; § 15 is not cited.")]),
    R("StGB-16-2", PA("16", "abs:2"), "limitation", "courts",
      "A person who, when committing the act, mistakenly assumes circumstances that would satisfy the elements of a more lenient offence may be punished for intentional commission only under the more lenient provision.",
      ["at the time of the act", "mistaken assumption of circumstances", "those circumstances would satisfy a more lenient offence"],
      "Punishment for intent only under the more lenient provision.",
      "Wer bei Begehung der Tat irrig Umstände annimmt, welche den Tatbestand eines milderen Gesetzes verwirklichen würden, kann wegen vorsätzlicher Begehung nur nach dem milderen Gesetz bestraft werden.",
      [E("beschraenkt", O("the more severe offence actually committed"), "nur nach dem milderen Gesetz bestraft werden")]),

    # ---------------------------------------------------------------- § 17
    R("StGB-17-1", PA("17", "", "1"), "excuse", "courts",
      "If, when committing the act, the offender lacks the awareness that he is acting unlawfully, he acts without guilt if he could not have avoided this mistake (mistake of law).",
      ["at the time of the act", "lack of awareness of acting unlawfully", "the mistake was unavoidable"],
      "No guilt; the offender is not punished.",
      "Fehlt dem Täter bei Begehung der Tat die Einsicht, Unrecht zu tun, so handelt er ohne Schuld, wenn er diesen Irrtum nicht vermeiden konnte.",
      [E("entschuldigt", ACT, "so handelt er ohne Schuld")]),
    R("StGB-17-2", PA("17", "", "2"), "sanction", "the court",
      "If the offender could have avoided the mistake, the penalty may be mitigated under § 49 Abs. 1.",
      ["the mistake of law was avoidable"],
      "Optional mitigation; guilt remains.",
      "Konnte der Täter den Irrtum vermeiden, so kann die Strafe nach § 49 Abs. 1 gemildert werden.",
      [E("strafmilderung", P49, "nach § 49 Abs. 1 gemildert"),
       E("verweis", "StGB-17-1", "Konnte der Täter den Irrtum vermeiden",
         note="The avoidable-mistake counterpart of Satz 1, not an exception to it.")]),

    # ---------------------------------------------------------------- § 32
    R("StGB-32-1", PA("32", "abs:1"), "justification", "anyone acting in self-defence",
      "A person who commits an act required by self-defence does not act unlawfully.",
      ["the act is required (geboten) by self-defence as defined in Abs. 2"],
      "The act is not unlawful (justified); no criminal liability, and the attacker must tolerate it.",
      "Wer eine Tat begeht, die durch Notwehr geboten ist, handelt nicht rechtswidrig.",
      [E("rechtfertigt", ACT, "handelt nicht rechtswidrig"),
       E("verweis", "StGB-32-2", "durch Notwehr geboten",
         note="'Notwehr' is the term Abs. 2 defines.")]),
    R("StGB-32-2", PA("32", "abs:2"), "definition", "the Act",
      "Self-defence is the defence necessary to avert a present unlawful attack on oneself or another.",
      ["an attack", "present (gegenwärtig)", "unlawful", "on oneself or another person", "the defence is necessary to avert it"],
      "Defines Notwehr for Abs. 1 and § 33.",
      "Notwehr ist die Verteidigung, die erforderlich ist, um einen gegenwärtigen rechtswidrigen Angriff von sich oder einem anderen abzuwenden."),

    # ---------------------------------------------------------------- § 33
    R("StGB-33", PA("33"), "excuse", "a person exceeding self-defence",
      "An offender who exceeds the limits of self-defence out of confusion, fear or terror is not punished.",
      ["a self-defence situation exists", "its limits are exceeded", "out of confusion, fear or terror"],
      "No punishment (the act stays unlawful).",
      "Überschreitet der Täter die Grenzen der Notwehr aus Verwirrung, Furcht oder Schrecken, so wird er nicht bestraft.",
      [E("entschuldigt", ACT, "so wird er nicht bestraft",
         note="The text says 'nicht bestraft', not 'ohne Schuld'; the classification as an excuse is the prevailing reading."),
       E("verweis", "StGB-32-2", "die Grenzen der Notwehr")]),

    # ---------------------------------------------------------------- § 34
    R("StGB-34-1", PA("34", "", "1"), "justification", "anyone acting in necessity",
      "A person who, faced with a present danger to life, limb, freedom, honour, property or another legal interest which cannot otherwise be averted, commits an act to avert the danger from himself or another, does not act unlawfully if, upon weighing the conflicting interests, in particular the affected legal interests and the degree of danger threatening them, the protected interest substantially outweighs the interest interfered with.",
      ["a danger to life, limb, freedom, honour, property or another legal interest", "the danger is present", "it cannot be averted otherwise", "the act is committed to avert it from oneself or another", "the protected interest substantially outweighs the interest interfered with", "the act is an appropriate means (Satz 2)"],
      "The act is not unlawful (justified).",
      "Wer in einer gegenwärtigen, nicht anders abwendbaren Gefahr für Leben, Leib, Freiheit, Ehre, Eigentum oder ein anderes Rechtsgut eine Tat begeht, um die Gefahr von sich oder einem anderen abzuwenden, handelt nicht rechtswidrig, wenn bei Abwägung der widerstreitenden Interessen, namentlich der betroffenen Rechtsgüter und des Grades der ihnen drohenden Gefahren, das geschützte Interesse das beeinträchtigte wesentlich überwiegt.",
      [E("rechtfertigt", ACT, "handelt nicht rechtswidrig")],
      goods=["leben", "leib", "freiheit", "ehre", "eigentum", "anderesRechtsgut"]),
    R("StGB-34-2", PA("34", "", "2"), "limitation", "anyone acting in necessity",
      "This applies only to the extent that the act is an appropriate means to avert the danger.",
      ["the act is an appropriate means to avert the danger"],
      "Without appropriateness, no justification under Satz 1.",
      "Dies gilt jedoch nur, soweit die Tat ein angemessenes Mittel ist, die Gefahr abzuwenden.",
      [E("beschraenkt", "StGB-34-1", "Dies gilt jedoch nur")]),

    # ---------------------------------------------------------------- § 35
    R("StGB-35-1-1", PA("35", "abs:1", "1"), "excuse", "anyone acting in necessity",
      "A person who, faced with a present danger to life, limb or freedom which cannot otherwise be averted, commits an unlawful act to avert the danger from himself, a relative or another person close to him, acts without guilt.",
      ["a danger to life, limb or freedom", "the danger is present", "it cannot be averted otherwise", "the act is unlawful", "the act is committed to avert the danger from oneself, a relative or a person close to the actor"],
      "No guilt; the act remains unlawful.",
      "Wer in einer gegenwärtigen, nicht anders abwendbaren Gefahr für Leben, Leib oder Freiheit eine rechtswidrige Tat begeht, um die Gefahr von sich, einem Angehörigen oder einer anderen ihm nahestehenden Person abzuwenden, handelt ohne Schuld.",
      [E("entschuldigt", ACT, "handelt ohne Schuld")],
      goods=["leben", "leib", "freiheit"]),
    R("StGB-35-1-2", PA("35", "abs:1", "2"), "exception", "anyone acting in necessity",
      "This does not apply if the offender could be expected under the circumstances to accept the danger, in particular because he caused the danger himself or because he stood in a special legal relationship.",
      ["the offender could be expected to accept the danger", "in particular: he caused the danger himself, or he stood in a special legal relationship"],
      "No excuse under Satz 1.",
      "Dies gilt nicht, soweit dem Täter nach den Umständen, namentlich weil er die Gefahr selbst verursacht hat oder weil er in einem besonderen Rechtsverhältnis stand, zugemutet werden konnte, die Gefahr hinzunehmen",
      [E("ausnahme", "StGB-35-1-1", "Dies gilt nicht")]),
    R("StGB-35-1-3", PA("35", "abs:1", "2"), "sanction", "the court",
      "In that case the penalty may nevertheless be mitigated under § 49 Abs. 1, unless the offender had to accept the danger because of a special legal relationship.",
      ["the excuse is excluded under the first half of Satz 2", "the offender did not have to accept the danger because of a special legal relationship"],
      "Optional mitigation of the penalty.",
      "jedoch kann die Strafe nach § 49 Abs. 1 gemildert werden, wenn der Täter nicht mit Rücksicht auf ein besonderes Rechtsverhältnis die Gefahr hinzunehmen hatte",
      [E("strafmilderung", P49, "nach § 49 Abs. 1 gemildert"),
       E("verweis", "StGB-35-1-2", "jedoch kann die Strafe", explicit=False)]),
    R("StGB-35-2", PA("35", "abs:2", "1-2"), "excuse", "anyone mistaken about necessity",
      "If the offender, when committing the act, mistakenly assumes circumstances that would excuse him under Abs. 1, he is punished only if he could have avoided the mistake. The penalty must then be mitigated under § 49 Abs. 1.",
      ["at the time of the act", "mistaken assumption of circumstances that would excuse under Abs. 1", "for punishment: the mistake was avoidable"],
      "Unavoidable mistake: no punishment. Avoidable mistake: punishment with mandatory mitigation.",
      "Nimmt der Täter bei Begehung der Tat irrig Umstände an, welche ihn nach Absatz 1 entschuldigen würden, so wird er nur dann bestraft, wenn er den Irrtum vermeiden konnte. Die Strafe ist nach § 49 Abs. 1 zu mildern.",
      [E("entschuldigt", ACT, "so wird er nur dann bestraft, wenn er den Irrtum vermeiden konnte"),
       E("verweis", "StGB-35-1-1", "nach Absatz 1 entschuldigen"),
       E("strafmilderung", P49, "Die Strafe ist nach § 49 Abs. 1 zu mildern")]),
]

EXTRA_UNITS = [("para", "49")]

COMBOS = r'''
/-! ## Combination theorems over the encoding -/

/-- The justifications and excuses of the slice. -/
theorem justifications : idsOfKind rules .justification = ["StGB-32-1", "StGB-34-1"] := by
  decide +kernel

theorem excuses :
    idsOfKind rules .excuse = ["StGB-17-1", "StGB-33", "StGB-35-1-1", "StGB-35-2"] := by
  decide +kernel

/-- § 32 is a justification, § 33 and § 35 excuses, and the two kinds
    remove different stages: unlawfulness vs. guilt. -/
theorem notwehr_vs_excess :
    kindOf rules "StGB-32-1" = some .justification ∧
    kindOf rules "StGB-33" = some .excuse ∧
    kindOf rules "StGB-35-1-1" = some .excuse ∧
    Kind.removes .justification = some .rechtswidrigkeit ∧
    Kind.removes .excuse = some .schuld ∧
    Kind.removes .justification ≠ Kind.removes .excuse := by decide +kernel

/-- § 35 lists a strict subset of the goods § 34 lists: honour,
    property and other legal interests justify, but do not excuse. -/
theorem necessity_goods :
    goodsSubset (goodsOf rules "StGB-35-1-1") (goodsOf rules "StGB-34-1") = true ∧
    goodsSubset (goodsOf rules "StGB-34-1") (goodsOf rules "StGB-35-1-1") = false ∧
    (goodsOf rules "StGB-34-1").filter (fun g => !(goodsOf rules "StGB-35-1-1").contains g) =
      [.ehre, .eigentum, .anderesRechtsgut] := by decide +kernel

/-- § 33 and § 32 Abs. 1 both use the term Notwehr that § 32 Abs. 2
    defines. -/
theorem notwehr_term : sourcesOf rules .verweis "StGB-32-2" = ["StGB-32-1", "StGB-33"] := by
  decide +kernel

/-- § 49 Abs. 1 is the mitigation frame for four rules; it lies outside
    the slice, and the kernel has checked it exists (`prov_edges_exist`). -/
theorem mitigation_rules :
    (rules.filter (fun r => r.edges.any (fun e => e.rel == .strafmilderung))).map (·.id) =
    ["StGB-13-2", "StGB-17-2", "StGB-35-1-3", "StGB-35-2"] := by decide +kernel

/-- Each excuse or justification with a limit or exception attached:
    § 34 S. 2 narrows § 34 S. 1; § 35 Abs. 1 S. 2 excepts from S. 1. -/
theorem attached_limits :
    sourcesOf rules .beschraenkt "StGB-34-1" = ["StGB-34-2"] ∧
    sourcesOf rules .ausnahme "StGB-35-1-1" = ["StGB-35-1-2"] := by decide +kernel
'''
