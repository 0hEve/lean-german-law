"""Hand-encoded rules: Bürgerliches Gesetzbuch (slug bgb).

Slice: §§ 823, 826, 827, 828, 831 (tort) and §§ 249, 253 (damages).

Conventions:
- A liability rule ("ist ... zum Ersatz ... verpflichtet") is kind `duty`.
- An exclusion of responsibility ("ist ... nicht verantwortlich") is
  kind `exception` with a `haftungsausschluss` edge to each liability
  rule it excludes. §§ 827, 828 do not cite § 823, § 826 or § 831; they
  exclude "Verantwortlichkeit" for damage caused, so those edges are
  encoder judgement (`explicit = False`). § 831 is a target of § 827 S. 1,
  § 828 Abs. 1 and Abs. 3: it is liability for the principal's own
  presumed fault, so the principal must be verschuldensfähig (prevailing
  view; fix cycle 3, after the independent reader). § 828 Abs. 2 is not
  extended to § 831: it concerns the child's own conduct in traffic.
- § 249 and § 253 Abs. 2 attach to every obligation to pay damages by
  their own words ("Wer zum Schadensersatz verpflichtet ist"); the
  `rechtsfolge` edges to the encoded liability rules are encoder
  judgement for the same reason.
"""
from rules_schema import E, O, P, R, S

B = "bgb"


def PA(label, path="", satz=""):
    return S(B, "para", label, path, satz)


LIAB = ["BGB-823-1", "BGB-823-2-1", "BGB-826", "BGB-831-1-1", "BGB-831-2"]
FAULT = ["BGB-823-1", "BGB-823-2-1", "BGB-826"]
FAULT_831 = FAULT + ["BGB-831-1-1", "BGB-831-2"]

RULES = [
    # ---------------------------------------------------------------- § 249
    R("BGB-249-1", PA("249", "abs:1"), "duty", "whoever is liable to pay damages",
      "A person liable to pay damages must restore the position that would exist if the circumstance giving rise to liability had not occurred (restitution in kind).",
      ["the person is obliged to pay damages (under any provision)"],
      "Restoration of the hypothetical position without the damaging event.",
      "Wer zum Schadensersatz verpflichtet ist, hat den Zustand herzustellen, der bestehen würde, wenn der zum Ersatz verpflichtende Umstand nicht eingetreten wäre.",
      [E("rechtsfolge", t, "Wer zum Schadensersatz verpflichtet ist", explicit=False) for t in LIAB]
      + [E("rechtsfolge", O("every other obligation to pay damages"), "Wer zum Schadensersatz verpflichtet ist")]),
    R("BGB-249-2-1", PA("249", "abs:2", "1"), "right", "the creditor (injured party)",
      "Where damages are payable for injury to a person or damage to a thing, the creditor may demand, instead of restoration, the sum of money required for it.",
      ["damages are owed for injury to a person or damage to a thing"],
      "The creditor may elect money in place of restoration in kind.",
      "Ist wegen Verletzung einer Person oder wegen Beschädigung einer Sache Schadensersatz zu leisten, so kann der Gläubiger statt der Herstellung den dazu erforderlichen Geldbetrag verlangen.",
      [E("abweichend", "BGB-249-1", "statt der Herstellung")]),
    R("BGB-249-2-2", PA("249", "abs:2", "2"), "limitation", "the creditor",
      "Where a thing is damaged, the sum required under Satz 1 includes value-added tax only if and to the extent that it has actually been incurred.",
      ["damage to a thing", "VAT has actually been incurred (only to that extent)"],
      "VAT is recoverable only as actually incurred.",
      "Bei der Beschädigung einer Sache schließt der nach Satz 1 erforderliche Geldbetrag die Umsatzsteuer nur mit ein, wenn und soweit sie tatsächlich angefallen ist.",
      [E("beschraenkt", "BGB-249-2-1", "schließt der nach Satz 1 erforderliche Geldbetrag die Umsatzsteuer nur mit ein, wenn und soweit sie tatsächlich angefallen ist",
         note="Fix cycle 3: the quoted words now include the narrowing clause, not only the name of the target.")]),

    # ---------------------------------------------------------------- § 253
    R("BGB-253-1", PA("253", "abs:1"), "limitation", "the injured party",
      "Monetary compensation for non-pecuniary damage can be demanded only in the cases specified by law.",
      ["the damage is non-pecuniary", "no statutory provision grants money compensation for it"],
      "No money compensation for non-pecuniary damage outside the cases specified by law (restitution in kind stays possible).",
      "Wegen eines Schadens, der nicht Vermögensschaden ist, kann Entschädigung in Geld nur in den durch das Gesetz bestimmten Fällen gefordert werden.",
      [E("beschraenkt", P(B, "para", "251"), "Entschädigung in Geld nur in den durch das Gesetz bestimmten Fällen", explicit=False,
         note="Fix cycle 3: 'Entschädigung in Geld' is compensation under § 251 (outside the slice). The sum needed for restoration under § 249 Abs. 2 S. 1 is a form of restitution and is not barred (prevailing view); the first pass targeted § 249 Abs. 2 S. 1, which the independent reader judged wrong.")]),
    R("BGB-253-2", PA("253", "abs:2"), "right", "the injured party",
      "Where damages are payable for injury to body, health, freedom or sexual self-determination, equitable monetary compensation may also be demanded for non-pecuniary damage.",
      ["damages are owed for injury to body, health, freedom or sexual self-determination"],
      "Equitable money compensation for non-pecuniary damage (pain and suffering).",
      "Ist wegen einer Verletzung des Körpers, der Gesundheit, der Freiheit oder der sexuellen Selbstbestimmung Schadensersatz zu leisten, kann auch wegen des Schadens, der nicht Vermögensschaden ist, eine billige Entschädigung in Geld gefordert werden.",
      [E("ausnahme", "BGB-253-1", "kann auch wegen des Schadens, der nicht Vermögensschaden ist", explicit=False,
         note="One of the 'durch das Gesetz bestimmten Fälle' of Abs. 1."),
       E("rechtsfolge", "BGB-823-1", "Schadensersatz zu leisten", explicit=False),
       E("rechtsfolge", "BGB-823-2-1", "Schadensersatz zu leisten", explicit=False),
       E("rechtsfolge", "BGB-826", "Schadensersatz zu leisten", explicit=False),
       E("rechtsfolge", "BGB-831-1-1", "Schadensersatz zu leisten", explicit=False),
       E("rechtsfolge", "BGB-831-2", "Schadensersatz zu leisten", explicit=False)],
      goods=["koerper", "gesundheit", "freiheit", "sexuelleSelbstbestimmung"]),

    # ---------------------------------------------------------------- § 823
    R("BGB-823-1", PA("823", "abs:1"), "duty", "anyone who injures a protected interest of another",
      "A person who, intentionally or negligently, unlawfully injures the life, body, health, freedom, property or another right of another person is liable to compensate that person for the resulting damage.",
      ["intent or negligence", "injury to life, body, health, freedom, property or another (absolute) right", "of another person", "unlawfully (widerrechtlich)", "damage resulting from the injury"],
      "Liability to compensate the resulting damage (measured by §§ 249 ff.).",
      "Wer vorsätzlich oder fahrlässig das Leben, den Körper, die Gesundheit, die Freiheit, das Eigentum oder ein sonstiges Recht eines anderen widerrechtlich verletzt, ist dem anderen zum Ersatz des daraus entstehenden Schadens verpflichtet.",
      goods=["leben", "koerper", "gesundheit", "freiheit", "eigentum", "sonstigesRecht"],
      culpa="vorsatzOderFahrlaessigkeit"),
    R("BGB-823-2-1", PA("823", "abs:2", "1"), "duty", "anyone who breaches a protective statute",
      "The same obligation applies to a person who breaches a statute intended to protect another person.",
      ["breach of a statute", "the statute is intended to protect another (Schutzgesetz)", "fault where Satz 2 requires it"],
      "Liability to compensate the resulting damage, as under Abs. 1.",
      "Die gleiche Verpflichtung trifft denjenigen, welcher gegen ein den Schutz eines anderen bezweckendes Gesetz verstößt.",
      [E("entsprechend", "BGB-823-1", "Die gleiche Verpflichtung")]),
    R("BGB-823-2-2", PA("823", "abs:2", "2"), "limitation", "anyone who breaches a protective statute",
      "If, according to its content, the protective statute can be breached without fault, liability to compensate arises only if there is fault.",
      ["the protective statute can be breached without fault"],
      "Liability under Satz 1 requires fault in that case.",
      "Ist nach dem Inhalt des Gesetzes ein Verstoß gegen dieses auch ohne Verschulden möglich, so tritt die Ersatzpflicht nur im Falle des Verschuldens ein.",
      [E("beschraenkt", "BGB-823-2-1", "so tritt die Ersatzpflicht nur im Falle des Verschuldens ein")],
      culpa="verschulden"),

    # ---------------------------------------------------------------- § 826
    R("BGB-826", PA("826"), "duty", "anyone who intentionally damages another contrary to public policy",
      "A person who intentionally inflicts damage on another person in a manner contrary to public policy (gute Sitten) is liable to compensate the other for the damage.",
      ["conduct contrary to public policy", "infliction of damage on another (any damage, including pure economic loss)", "intent"],
      "Liability to compensate the damage.",
      "Wer in einer gegen die guten Sitten verstoßenden Weise einem anderen vorsätzlich Schaden zufügt, ist dem anderen zum Ersatz des Schadens verpflichtet.",
      culpa="vorsatz"),

    # ---------------------------------------------------------------- § 827
    R("BGB-827-1", PA("827", "", "1"), "exception", "a person causing damage while unconscious or mentally disturbed",
      "A person who causes damage to another while unconscious or in a state of pathological mental disturbance that excludes free determination of will is not responsible for the damage.",
      ["unconsciousness, or a pathological mental disturbance excluding free will", "at the time the damage is caused"],
      "No tortious responsibility for that damage.",
      "Wer im Zustand der Bewusstlosigkeit oder in einem die freie Willensbestimmung ausschließenden Zustand krankhafter Störung der Geistestätigkeit einem anderen Schaden zufügt, ist für den Schaden nicht verantwortlich.",
      [E("haftungsausschluss", t, "ist für den Schaden nicht verantwortlich", explicit=False) for t in FAULT_831]),
    R("BGB-827-2-1", PA("827", "", "2"), "exception", "a person who made himself temporarily incapable",
      "If the person put himself into a temporary state of this kind by alcoholic drinks or similar means, he is responsible for damage he unlawfully causes in that state in the same way as if negligence were imputable to him.",
      ["the person brought about a temporary state of the kind in Satz 1", "by alcoholic drinks or similar means", "the damage is caused unlawfully in that state"],
      "Responsibility as for negligence (a deeming), notwithstanding Satz 1.",
      "Hat er sich durch geistige Getränke oder ähnliche Mittel in einen vorübergehenden Zustand dieser Art versetzt, so ist er für einen Schaden, den er in diesem Zustand widerrechtlich verursacht, in gleicher Weise verantwortlich, wie wenn ihm Fahrlässigkeit zur Last fiele",
      [E("ausnahme", "BGB-827-1", "in einen vorübergehenden Zustand dieser Art versetzt"),
       E("fiktion", "BGB-823-1", "wie wenn ihm Fahrlässigkeit zur Last fiele", explicit=False,
         note="The deemed negligence suffices for liability rules that require only negligence; it does not supply intent (§ 826)."),
       E("fiktion", "BGB-823-2-1", "wie wenn ihm Fahrlässigkeit zur Last fiele", explicit=False,
         note="Position (fix cycle 3): only for protective statutes that negligence can breach. Where the Schutzgesetz requires intent (an intentional offence), deemed negligence does not restore liability; the encoding cannot distinguish Schutzgesetze, so this edge holds for the negligence case only."),
       E("fiktion", "BGB-831-1-1", "wie wenn ihm Fahrlässigkeit zur Last fiele", explicit=False,
         note="Fix cycle 3: § 831 rests on the principal's own presumed negligence, so the deeming reaches it as it reaches § 823 Abs. 1."),
       E("fiktion", "BGB-831-2", "wie wenn ihm Fahrlässigkeit zur Last fiele", explicit=False)],
      culpa="fahrlaessigkeit"),
    R("BGB-827-2-2", PA("827", "", "2"), "exception", "a person who made himself temporarily incapable",
      "Responsibility does not arise if the person got into that state without fault.",
      ["the person got into the state without fault"],
      "No responsibility under the first half of Satz 2.",
      "die Verantwortlichkeit tritt nicht ein, wenn er ohne Verschulden in den Zustand geraten ist",
      [E("ausnahme", "BGB-827-2-1", "die Verantwortlichkeit tritt nicht ein")]),

    # ---------------------------------------------------------------- § 828
    R("BGB-828-1", PA("828", "abs:1"), "exception", "a child under seven",
      "A person who has not reached the age of seven is not responsible for damage caused to another.",
      ["the person has not completed the seventh year of life"],
      "No tortious responsibility.",
      "Wer nicht das siebente Lebensjahr vollendet hat, ist für einen Schaden, den er einem anderen zufügt, nicht verantwortlich.",
      [E("haftungsausschluss", t, "nicht verantwortlich", explicit=False) for t in FAULT_831]),
    R("BGB-828-2-1", PA("828", "abs:2", "1"), "exception", "a child aged seven to nine",
      "A person who has reached seven but not ten years of age is not responsible for damage caused to another in an accident involving a motor vehicle, a railway or a suspension railway.",
      ["aged seven or over, not yet ten", "the damage is caused in an accident with a motor vehicle, a railway or a suspension railway"],
      "No tortious responsibility for that damage.",
      "Wer das siebente, aber nicht das zehnte Lebensjahr vollendet hat, ist für den Schaden, den er bei einem Unfall mit einem Kraftfahrzeug, einer Schienenbahn oder einer Schwebebahn einem anderen zufügt, nicht verantwortlich.",
      [E("haftungsausschluss", t, "nicht verantwortlich", explicit=False) for t in FAULT]),
    R("BGB-828-2-2", PA("828", "abs:2", "2"), "exception", "a child aged seven to nine",
      "This does not apply if the child caused the injury intentionally.",
      ["the child brought about the injury intentionally"],
      "The exclusion of Satz 1 does not apply (responsibility then follows Abs. 3).",
      "Dies gilt nicht, wenn er die Verletzung vorsätzlich herbeigeführt hat.",
      [E("ausnahme", "BGB-828-2-1", "Dies gilt nicht")]),
    R("BGB-828-3", PA("828", "abs:3"), "exception", "a minor under eighteen",
      "A person under eighteen, unless already not responsible under Abs. 1 or 2, is not responsible for damage caused to another if, when committing the damaging act, he lacked the insight required to recognise his responsibility.",
      ["the person has not completed the eighteenth year", "responsibility not already excluded under Abs. 1 or 2", "lack of the insight required to recognise responsibility at the time of the act"],
      "No tortious responsibility.",
      "Wer das 18. Lebensjahr noch nicht vollendet hat, ist, sofern seine Verantwortlichkeit nicht nach Absatz 1 oder 2 ausgeschlossen ist, für den Schaden, den er einem anderen zufügt, nicht verantwortlich, wenn er bei der Begehung der schädigenden Handlung nicht die zur Erkenntnis der Verantwortlichkeit erforderliche Einsicht hat.",
      [E("haftungsausschluss", t, "nicht verantwortlich", explicit=False) for t in FAULT_831]
      + [E("vorbehaltlich", "BGB-828-1", "sofern seine Verantwortlichkeit nicht nach Absatz 1 oder 2 ausgeschlossen ist"),
         E("vorbehaltlich", "BGB-828-2-1", "sofern seine Verantwortlichkeit nicht nach Absatz 1 oder 2 ausgeschlossen ist")]),

    # ---------------------------------------------------------------- § 831
    R("BGB-831-1-1", PA("831", "abs:1", "1"), "duty", "a principal who appoints another to perform a task",
      "A person who appoints another to perform a task is liable to compensate the damage that the other unlawfully causes to a third party in carrying out the task.",
      ["appointment of another to perform a task (Verrichtungsgehilfe)", "the other causes damage to a third party", "unlawfully", "in carrying out the task", "no exculpation under Satz 2"],
      "Liability of the principal for the damage (for his own presumed fault).",
      "Wer einen anderen zu einer Verrichtung bestellt, ist zum Ersatz des Schadens verpflichtet, den der andere in Ausführung der Verrichtung einem Dritten widerrechtlich zufügt."),
    R("BGB-831-1-2", PA("831", "abs:1", "2"), "exception", "the principal",
      "Liability does not arise if the principal exercised due care in selecting the person appointed and, where he has to provide equipment or supervise the work, in providing or supervising, or if the damage would have occurred even if that care had been exercised.",
      ["due care in selection, and (where applicable) in providing equipment or directing the work, or", "the damage would have occurred even with due care"],
      "No liability under Satz 1 (exculpation; burden on the principal).",
      "Die Ersatzpflicht tritt nicht ein, wenn der Geschäftsherr bei der Auswahl der bestellten Person und, sofern er Vorrichtungen oder Gerätschaften zu beschaffen oder die Ausführung der Verrichtung zu leiten hat, bei der Beschaffung oder der Leitung die im Verkehr erforderliche Sorgfalt beobachtet oder wenn der Schaden auch bei Anwendung dieser Sorgfalt entstanden sein würde.",
      [E("ausnahme", "BGB-831-1-1", "Die Ersatzpflicht tritt nicht ein")]),
    R("BGB-831-2", PA("831", "abs:2"), "duty", "a person who contractually takes over the principal's tasks",
      "The same responsibility applies to a person who assumes by contract, for the principal, one of the tasks named in Abs. 1 Satz 2.",
      ["the person contractually takes over, for the principal, selection, provision of equipment or direction of the work"],
      "Liability as under Abs. 1, including the exculpation of Abs. 1 Satz 2.",
      "Die gleiche Verantwortlichkeit trifft denjenigen, welcher für den Geschäftsherrn die Besorgung eines der im Absatz 1 Satz 2 bezeichneten Geschäfte durch Vertrag übernimmt.",
      [E("entsprechend", "BGB-831-1-1", "Die gleiche Verantwortlichkeit"),
       E("verweis", "BGB-831-1-2", "im Absatz 1 Satz 2 bezeichneten Geschäfte")]),
]

EXTRA_UNITS = [("para", "251")]

COMBOS = r'''
/-! ## Combination theorems over the encoding -/

/-- §§ 827 and 828 limit fault liability: each of § 823 Abs. 1,
    § 823 Abs. 2 and § 826 is excluded by the same four rules. -/
theorem exclusions_823_1 :
    sourcesOf rules .haftungsausschluss "BGB-823-1" =
    ["BGB-827-1", "BGB-828-1", "BGB-828-2-1", "BGB-828-3"] := by decide +kernel

theorem exclusions_same_for_fault_liability :
    sourcesOf rules .haftungsausschluss "BGB-823-2-1" = sourcesOf rules .haftungsausschluss "BGB-823-1" ∧
    sourcesOf rules .haftungsausschluss "BGB-826" = sourcesOf rules .haftungsausschluss "BGB-823-1" := by
  decide +kernel

/-- §§ 827 S. 1, 828 Abs. 1 and 3 also exclude the principal's own
    liability under § 831 (Abs. 1 and Abs. 2): it rests on his presumed
    fault, so he must be verschuldensfähig. § 828 Abs. 2 (the child's own
    conduct in traffic) is not extended to § 831. This replaces the first
    encoding's `no_exclusion_831`, which the independent reader judged
    wrong in law. -/
theorem exclusions_831 :
    sourcesOf rules .haftungsausschluss "BGB-831-1-1" = ["BGB-827-1", "BGB-828-1", "BGB-828-3"] ∧
    sourcesOf rules .haftungsausschluss "BGB-831-2" = ["BGB-827-1", "BGB-828-1", "BGB-828-3"] := by
  decide +kernel

/-- Every exclusion of responsibility is encoded as an `exception`. -/
theorem exclusions_are_exceptions :
    (["BGB-827-1", "BGB-828-1", "BGB-828-2-1", "BGB-828-3"].all
      (fun i => kindOf rules i == some .exception)) = true := by decide +kernel

/-- § 828 Abs. 3 yields to Abs. 1 and 2. -/
theorem minors_order :
    targetsOf rules "BGB-828-3" .vorbehaltlich = ["BGB-828-1", "BGB-828-2-1"] := by decide +kernel

/-- § 827 S. 2 deems negligence. Of the liability rules that § 827 S. 1
    excludes, the deeming can restore only those whose stated mental
    element is not intent: § 823 Abs. 1, § 823 Abs. 2, § 831 Abs. 1 and 2,
    not § 826. Position on § 823 Abs. 2: the restoration holds only for
    protective statutes that negligence can breach; a Schutzgesetz that
    requires intent is not satisfied by deemed negligence. The encoding
    does not distinguish Schutzgesetze, so this list states the negligence
    case. -/
def restorableBy827 : List String :=
  ["BGB-823-1", "BGB-823-2-1", "BGB-826", "BGB-831-1-1", "BGB-831-2"].filter
    (fun t => edgeExists rules "BGB-827-1" t .haftungsausschluss && culpaOf rules t != .vorsatz)

theorem restorable_by_827 :
    restorableBy827 = ["BGB-823-1", "BGB-823-2-1", "BGB-831-1-1", "BGB-831-2"] := by decide +kernel

/-- The deeming edges of § 827 S. 2 point at exactly the rules the
    culpa computation says it can restore. -/
theorem fiction_edges_match : targetsOf rules "BGB-827-2-1" .fiktion = restorableBy827 := by
  decide +kernel

/-- § 249 Abs. 1 supplies the consequence of every encoded liability
    rule. -/
theorem restitution_for_all_liability :
    (rules.filter (fun r => r.kind == .duty && r.id != "BGB-249-1")).all
      (fun r => edgeExists rules "BGB-249-1" r.id .rechtsfolge) = true := by decide +kernel

/-- Immaterial damages: of the goods § 823 Abs. 1 protects, § 253 Abs. 2
    grants money for non-pecuniary loss for body, health and freedom
    only; life, property and other rights are not listed. -/
theorem pain_and_suffering_goods :
    (goodsOf rules "BGB-823-1").filter (fun g => (goodsOf rules "BGB-253-2").contains g) =
      [.koerper, .gesundheit, .freiheit] ∧
    (goodsOf rules "BGB-823-1").filter (fun g => !(goodsOf rules "BGB-253-2").contains g) =
      [.leben, .eigentum, .sonstigesRecht] := by decide +kernel

/-- § 253 Abs. 2 is the statutory case that § 253 Abs. 1 reserves. -/
theorem immaterial_exception :
    edgeExists rules "BGB-253-2" "BGB-253-1" .ausnahme = true ∧
    kindOf rules "BGB-253-1" = some .limitation := by decide +kernel

/-- The mental elements, as the texts state them. -/
theorem culpa_profile :
    culpaOf rules "BGB-823-1" = .vorsatzOderFahrlaessigkeit ∧
    culpaOf rules "BGB-826" = .vorsatz ∧
    culpaOf rules "BGB-823-2-2" = .verschulden ∧
    culpaOf rules "BGB-831-1-1" = .keine := by decide +kernel
'''
