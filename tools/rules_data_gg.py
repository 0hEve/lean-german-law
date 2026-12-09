"""Hand-encoded rules: Grundgesetz (slug gg).

Slice: Art. 1 to 19 (Grundrechte, including Art. 12a, 16a, 17a), Art. 20,
Art. 79 Abs. 3, Art. 80 Abs. 1, and the Verfassungsbeschwerde. The brief
named "Art. 93 Abs. 1 Nr. 4a"; in the consolidated GII text the
jurisdiction catalogue of the Bundesverfassungsgericht now stands in
Art. 94 Abs. 1 (Art. 93 holds the court's organisation), so the rule is
encoded from Art. 94 Abs. 1 Nr. 4a and Rules/GG.lean proves that Art. 93
has no path abs:1/nr:4a.

Not encoded: Art. 12a Abs. 3, 4 and Abs. 5 Satz 2-3 (civil service duties
in a state of defence).

Conventions (stated once, applied to every rule):
- A Grundrecht guarantee is kind `right` whatever its grammatical form
  ("Niemand darf ...", "... ist unverletzlich", "... wird gewährleistet");
  the statement says so where the text is a prohibition on the state.
- A Schranke is its own rule of kind `limitation` with an edge to the
  right it limits; a limit inside the same sentence as the right
  ("soweit er nicht ...", "außer ...") is split into its own rule when
  the words can be quoted separately, else carried as a condition.
- Addressee: who the norm binds or empowers.
"""
from rules_schema import E, O, P, R, S

G = "gg"


def A(label, path="", satz=""):
    return S(G, "art", label, path, satz)


STATE = "all state authority (legislature, executive, judiciary)"
LEG = "the federal legislature"
LEGX = "the legislature (federal or Land, within its competence)"
COMP = "the legislature, and the authorities and courts that fix compensation in the individual case"

RULES = [
    # ---------------------------------------------------------------- Art 1
    R("GG-1-1-1", A("1", "abs:1", "1"), "right", STATE,
      "Human dignity is inviolable. No limitation of it is provided for.",
      [],
      "Any state measure that touches human dignity is unconstitutional; no justification is available.",
      "Die Würde des Menschen ist unantastbar."),
    R("GG-1-1-2", A("1", "abs:1", "2"), "duty", STATE,
      "All state authority must respect human dignity and protect it.",
      [],
      "Duty to refrain from violating dignity (respect) and to protect it against violation by others (protect).",
      "Sie zu achten und zu schützen ist Verpflichtung aller staatlichen Gewalt.",
      [E("verweis", "GG-1-1-1", "Sie zu achten und zu schützen",
         note="'Sie' refers to the dignity of Satz 1.")]),
    R("GG-1-2", A("1", "abs:2"), "principle", "the German people (constitution-giver)",
      "Because of human dignity, the German people acknowledge inviolable and inalienable human rights as the basis of every community, of peace and of justice in the world.",
      [],
      "A declaration of commitment to human rights; no individual right or duty is stated.",
      "Das Deutsche Volk bekennt sich darum zu unverletzlichen und unveräußerlichen Menschenrechten als Grundlage jeder menschlichen Gemeinschaft, des Friedens und der Gerechtigkeit in der Welt.",
      [E("verweis", "GG-1-1-1", "bekennt sich darum",
         note="'darum' derives the commitment from the dignity guarantee of Abs. 1.")]),
    R("GG-1-3", A("1", "abs:3"), "duty", STATE,
      "The basic rights that follow bind the legislature, the executive and the judiciary as directly applicable law.",
      [],
      "Every branch of state power is bound by the basic rights of Art. 2 to 19 as directly enforceable law, without a statute implementing them.",
      "Die nachfolgenden Grundrechte binden Gesetzgebung, vollziehende Gewalt und Rechtsprechung als unmittelbar geltendes Recht.",
      [E("verweis", O("the basic rights that follow (Art. 2 to 19 GG)"), "Die nachfolgenden Grundrechte")]),

    # ---------------------------------------------------------------- Art 2
    R("GG-2-1", A("2", "abs:1"), "right", STATE,
      "Everyone has the right to the free development of their personality (general freedom of action).",
      ["holder: everyone (natural persons)"],
      "Protection of the free development of personality against state interference, subject to the limits in the same Absatz.",
      "Jeder hat das Recht auf die freie Entfaltung seiner Persönlichkeit"),
    R("GG-2-1-S", A("2", "abs:1"), "limitation", STATE,
      "The right to free development of personality reaches only so far as the holder does not violate the rights of others and does not offend against the constitutional order or the moral law (Schrankentrias).",
      ["the holder violates the rights of others, or", "offends against the constitutional order, or", "offends against the moral law"],
      "Conduct that violates the rights of others, the constitutional order or the moral law is not protected by Art. 2 Abs. 1; under the Federal Constitutional Court's reading, 'verfassungsmäßige Ordnung' covers every formally and materially constitutional statute.",
      "soweit er nicht die Rechte anderer verletzt und nicht gegen die verfassungsmäßige Ordnung oder das Sittengesetz verstößt",
      [E("gesetzesvorbehalt", "GG-2-1", "gegen die verfassungsmäßige Ordnung",
         note="Position (fix cycle 3): the prevailing reading since BVerfGE 6, 32 (Elfes) takes 'verfassungsmäßige Ordnung' to mean every formally and materially constitutional statute, so this limb works as a general statutory reservation. The words do not say 'durch Gesetz'; the text-literal reading would make Art. 2 Abs. 1 vorbehaltlos."),
       E("verfassungsschranke", "GG-2-1", "soweit er nicht die Rechte anderer verletzt",
         note="The rights of others and the moral law are limits stated by the constitution itself.")]),
    R("GG-2-2-1", A("2", "abs:2", "1"), "right", STATE,
      "Everyone has the right to life and to physical integrity.",
      ["holder: everyone"],
      "Protection of life and physical integrity; encroachment only on the basis of a statute (Satz 3).",
      "Jeder hat das Recht auf Leben und körperliche Unversehrtheit.",
      goods=["leben", "koerperlicheUnversehrtheit"]),
    R("GG-2-2-2", A("2", "abs:2", "2"), "right", STATE,
      "The freedom of the person (physical liberty of movement) is inviolable.",
      [],
      "Protection of personal liberty; encroachment only on the basis of a statute (Satz 3).",
      "Die Freiheit der Person ist unverletzlich.",
      goods=["freiheit"]),
    R("GG-2-2-3", A("2", "abs:2", "3"), "limitation", LEGX,
      "The rights to life, physical integrity and freedom of the person may be encroached upon only on the basis of a statute.",
      ["there is a statutory basis for the encroachment"],
      "Encroachments without a statutory basis are unconstitutional; with one, they are possible.",
      "In diese Rechte darf nur auf Grund eines Gesetzes eingegriffen werden.",
      [E("gesetzesvorbehalt", "GG-2-2-1", "In diese Rechte darf nur auf Grund eines Gesetzes eingegriffen werden"),
       E("gesetzesvorbehalt", "GG-2-2-2", "In diese Rechte darf nur auf Grund eines Gesetzes eingegriffen werden")]),

    # ---------------------------------------------------------------- Art 3
    R("GG-3-1", A("3", "abs:1"), "right", STATE,
      "All persons are equal before the law (general equality right).",
      [],
      "Unequal treatment of essentially equal cases (and equal treatment of essentially unequal ones) without sufficient reason is unconstitutional; no statutory reservation.",
      "Alle Menschen sind vor dem Gesetz gleich."),
    R("GG-3-2-1", A("3", "abs:2", "1"), "right", STATE,
      "Men and women have equal rights.",
      [],
      "Differentiation by sex in law is prohibited (special equality right).",
      "Männer und Frauen sind gleichberechtigt."),
    R("GG-3-2-2", A("3", "abs:2", "2"), "duty", "the state",
      "The state promotes the actual implementation of equal rights for women and men and works towards eliminating existing disadvantages.",
      [],
      "A state mandate to promote factual equality and remove existing disadvantages; it states no individual claim.",
      "Der Staat fördert die tatsächliche Durchsetzung der Gleichberechtigung von Frauen und Männern und wirkt auf die Beseitigung bestehender Nachteile hin.",
      [E("verweis", "GG-3-2-1", "Durchsetzung der Gleichberechtigung", explicit=False)]),
    R("GG-3-3-1", A("3", "abs:3", "1"), "right", STATE,
      "No one may be disadvantaged or favoured because of sex, parentage, race, language, homeland and origin, faith, or religious or political opinions. (Worded as a prohibition on the state; carried as a right by convention.)",
      ["the disadvantage or preference is because of one of the listed characteristics"],
      "Disadvantage or preference based on a listed characteristic is prohibited.",
      "Niemand darf wegen seines Geschlechtes, seiner Abstammung, seiner Rasse, seiner Sprache, seiner Heimat und Herkunft, seines Glaubens, seiner religiösen oder politischen Anschauungen benachteiligt oder bevorzugt werden."),
    R("GG-3-3-2", A("3", "abs:3", "2"), "right", STATE,
      "No one may be disadvantaged because of disability. Only disadvantage is prohibited, not preference.",
      ["the disadvantage is because of a disability"],
      "Disadvantage because of disability is prohibited; favourable treatment is not.",
      "Niemand darf wegen seiner Behinderung benachteiligt werden."),

    # ---------------------------------------------------------------- Art 4
    R("GG-4-1", A("4", "abs:1"), "right", STATE,
      "Freedom of faith and of conscience, and freedom to profess a religious or philosophical creed, are inviolable.",
      [],
      "Protection of belief, conscience and creed; no statutory reservation is stated.",
      "Die Freiheit des Glaubens, des Gewissens und die Freiheit des religiösen und weltanschaulichen Bekenntnisses sind unverletzlich."),
    R("GG-4-2", A("4", "abs:2"), "right", STATE,
      "The undisturbed practice of religion is guaranteed.",
      [],
      "Protection of religious practice; no statutory reservation is stated.",
      "Die ungestörte Religionsausübung wird gewährleistet."),
    R("GG-4-3-1", A("4", "abs:3", "1"), "right", STATE,
      "No one may be compelled against their conscience to render military service involving the use of arms. (Worded as a prohibition; carried as a right.)",
      ["the service is military service with arms", "it is against the person's conscience"],
      "Compulsion to armed military service against conscience is prohibited.",
      "Niemand darf gegen sein Gewissen zum Kriegsdienst mit der Waffe gezwungen werden."),
    R("GG-4-3-2", A("4", "abs:3", "2"), "power", LEG,
      "Details of the right of conscientious objection are regulated by a federal statute.",
      [],
      "The federal legislature regulates the details (procedure) of conscientious objection; this shapes the right and does not authorise limiting it.",
      "Das Nähere regelt ein Bundesgesetz.",
      [E("ausgestaltung", "GG-4-3-1", "Das Nähere regelt ein Bundesgesetz")]),

    # ---------------------------------------------------------------- Art 5
    R("GG-5-1-1", A("5", "abs:1", "1"), "right", STATE,
      "Everyone has the right freely to express and disseminate their opinion in speech, writing and pictures, and to inform themselves without hindrance from generally accessible sources.",
      [],
      "Protection of freedom of opinion and of information; limits in Abs. 2.",
      "Jeder hat das Recht, seine Meinung in Wort, Schrift und Bild frei zu äußern und zu verbreiten und sich aus allgemein zugänglichen Quellen ungehindert zu unterrichten."),
    R("GG-5-1-2", A("5", "abs:1", "2"), "right", STATE,
      "Freedom of the press and freedom of reporting by broadcast and film are guaranteed.",
      [],
      "Protection of press and broadcasting freedom; limits in Abs. 2.",
      "Die Pressefreiheit und die Freiheit der Berichterstattung durch Rundfunk und Film werden gewährleistet."),
    R("GG-5-1-3", A("5", "abs:1", "3"), "prohibition", STATE,
      "There is no censorship.",
      [],
      "Censorship (read by the Federal Constitutional Court as prior censorship) is absolutely prohibited; it is a limit on the limits of Abs. 2.",
      "Eine Zensur findet nicht statt.",
      [E("schrankenSchranke", "GG-5-2", "Eine Zensur findet nicht statt", explicit=False,
         note="Doctrinal link: the prohibition also binds the 'allgemeine Gesetze' of Abs. 2.")]),
    R("GG-5-2", A("5", "abs:2"), "limitation", LEGX,
      "The rights of Abs. 1 are limited by the provisions of general laws, statutory provisions for the protection of young persons, and the right to personal honour.",
      ["the limiting provision is a general law, a youth-protection statute, or the right to personal honour"],
      "The rights of Abs. 1 Satz 1 and 2 may be limited, but only by these three kinds of law.",
      "Diese Rechte finden ihre Schranken in den Vorschriften der allgemeinen Gesetze, den gesetzlichen Bestimmungen zum Schutze der Jugend und in dem Recht der persönlichen Ehre.",
      [E("qualifiziert", "GG-5-1-1", "Diese Rechte finden ihre Schranken"),
       E("qualifiziert", "GG-5-1-2", "Diese Rechte finden ihre Schranken")]),
    R("GG-5-3-1", A("5", "abs:3", "1"), "right", STATE,
      "Art and science, research and teaching are free.",
      [],
      "Protection of artistic and academic freedom; no statutory reservation is stated.",
      "Kunst und Wissenschaft, Forschung und Lehre sind frei."),
    R("GG-5-3-2", A("5", "abs:3", "2"), "limitation", "academic teachers",
      "Freedom of teaching does not release anyone from loyalty to the constitution.",
      ["the conduct is teaching"],
      "Teaching freedom is limited by the duty of loyalty to the constitution.",
      "Die Freiheit der Lehre entbindet nicht von der Treue zur Verfassung.",
      [E("verfassungsschranke", "GG-5-3-1", "entbindet nicht von der Treue zur Verfassung")]),

    # ---------------------------------------------------------------- Art 6
    R("GG-6-1", A("6", "abs:1"), "right", "the state",
      "Marriage and family enjoy the special protection of the state. (An institutional guarantee, a protective duty and a defensive right in one; carried as a right.)",
      [],
      "The state must protect marriage and family and may not interfere with or disadvantage them.",
      "Ehe und Familie stehen unter dem besonderen Schutze der staatlichen Ordnung."),
    R("GG-6-2-1", A("6", "abs:2", "1"), "right", "the state; parents",
      "The care and upbringing of children are the natural right of parents and a duty primarily incumbent on them.",
      ["holder: the parents"],
      "Parents have a right, and the primary duty, to care for and bring up their children.",
      "Pflege und Erziehung der Kinder sind das natürliche Recht der Eltern und die zuvörderst ihnen obliegende Pflicht."),
    R("GG-6-2-2", A("6", "abs:2", "2"), "power", "the state (staatliche Gemeinschaft)",
      "The state community watches over the parents' exercise of their right and duty (guardian office).",
      [],
      "The state may supervise and, where needed, intervene in the parents' exercise of the right.",
      "Über ihre Betätigung wacht die staatliche Gemeinschaft.",
      [E("verfassungsschranke", "GG-6-2-1", "Über ihre Betätigung wacht die staatliche Gemeinschaft")]),
    R("GG-6-3", A("6", "abs:3"), "limitation", "the state",
      "Children may be separated from their families against the will of those entitled to bring them up only on the basis of a statute, and only if those persons fail or the children are in danger of neglect for other reasons.",
      ["against the will of the persons entitled to bring up the child", "on the basis of a statute", "the persons entitled fail, or the children are in danger of neglect for other reasons"],
      "Separation is lawful only under these conditions.",
      "Gegen den Willen der Erziehungsberechtigten dürfen Kinder nur auf Grund eines Gesetzes von der Familie getrennt werden, wenn die Erziehungsberechtigten versagen oder wenn die Kinder aus anderen Gründen zu verwahrlosen drohen.",
      [E("qualifiziert", "GG-6-2-1", "nur auf Grund eines Gesetzes", explicit=False),
       E("verweis", "GG-6-1", "von der Familie getrennt", explicit=False,
         note="Position (fix cycle 3): Abs. 3 is the qualified reservation of the parental right (Abs. 2). Art. 6 Abs. 1 is classed as vorbehaltlos, as usual; the words 'von der Familie getrennt' would also support an edge to Abs. 1, so the relation is recorded as a plain reference.")]),
    R("GG-6-4", A("6", "abs:4"), "right", "the community (the state)",
      "Every mother is entitled to the protection and care of the community.",
      ["holder: every mother"],
      "A claim to protection and care; content shaped by the legislature.",
      "Jede Mutter hat Anspruch auf den Schutz und die Fürsorge der Gemeinschaft."),
    R("GG-6-5", A("6", "abs:5"), "duty", LEGX,
      "Legislation must give children born outside marriage the same conditions for their physical and mental development and their position in society as children born within marriage.",
      [],
      "A mandate to the legislature to equalise the position of children born outside marriage.",
      "Den unehelichen Kindern sind durch die Gesetzgebung die gleichen Bedingungen für ihre leibliche und seelische Entwicklung und ihre Stellung in der Gesellschaft zu schaffen wie den ehelichen Kindern."),

    # ---------------------------------------------------------------- Art 7
    R("GG-7-1", A("7", "abs:1"), "power", "the state",
      "The entire school system is under the supervision of the state.",
      [],
      "The state has the power to organise, plan and supervise the school system.",
      "Das gesamte Schulwesen steht unter der Aufsicht des Staates."),
    R("GG-7-2", A("7", "abs:2"), "right", "the state; schools",
      "Those entitled to bring up a child have the right to decide whether the child takes part in religious instruction.",
      ["holder: the persons entitled to bring up the child"],
      "The decision on participation in religious instruction belongs to them.",
      "Die Erziehungsberechtigten haben das Recht, über die Teilnahme des Kindes am Religionsunterricht zu bestimmen."),
    R("GG-7-3-1", A("7", "abs:3", "1"), "duty", "the state (school authorities)",
      "Religious instruction is a regular subject in state schools, except in non-denominational schools.",
      ["the school is a state school", "the school is not a non-denominational school"],
      "Religious instruction must be offered as a regular subject in those schools.",
      "Der Religionsunterricht ist in den öffentlichen Schulen mit Ausnahme der bekenntnisfreien Schulen ordentliches Lehrfach."),
    R("GG-7-3-2", A("7", "abs:3", "2"), "duty", "the state (school authorities)",
      "Without prejudice to the state's right of supervision, religious instruction is given in accordance with the tenets of the religious communities.",
      [],
      "The content of religious instruction follows the religious community's tenets; the state's supervision under Abs. 1 remains.",
      "Unbeschadet des staatlichen Aufsichtsrechtes wird der Religionsunterricht in Übereinstimmung mit den Grundsätzen der Religionsgemeinschaften erteilt.",
      [E("unbeschadet", "GG-7-1", "Unbeschadet des staatlichen Aufsichtsrechtes", explicit=False,
         note="The 'staatliches Aufsichtsrecht' is the supervision of Abs. 1; not cited by number.")]),
    R("GG-7-3-3", A("7", "abs:3", "3"), "right", "the state (school authorities)",
      "No teacher may be obliged against their will to give religious instruction. (Worded as a prohibition; carried as a right of the teacher.)",
      ["holder: a teacher"],
      "A teacher cannot be required to teach religion against their will.",
      "Kein Lehrer darf gegen seinen Willen verpflichtet werden, Religionsunterricht zu erteilen."),
    R("GG-7-4-1", A("7", "abs:4", "1"), "right", "the state",
      "The right to establish private schools is guaranteed.",
      [],
      "Private schools may be founded; limits in Satz 2 to 4 and Abs. 5.",
      "Das Recht zur Errichtung von privaten Schulen wird gewährleistet."),
    R("GG-7-4-2", A("7", "abs:4", "2"), "limitation", "founders of private substitute schools",
      "Private schools that serve as substitutes for state schools require the approval of the state and are subject to the laws of the Länder.",
      ["the private school is a substitute for a state school"],
      "Such schools need state approval and are governed by Land statutes.",
      "Private Schulen als Ersatz für öffentliche Schulen bedürfen der Genehmigung des Staates und unterstehen den Landesgesetzen.",
      [E("verfassungsschranke", "GG-7-4-1", "bedürfen der Genehmigung des Staates", explicit=False),
       E("gesetzesvorbehalt", "GG-7-4-1", "unterstehen den Landesgesetzen", explicit=False)]),
    R("GG-7-4-3", A("7", "abs:4", "3"), "duty", "the state (approving authority)",
      "Approval must be granted if the private school is not inferior to state schools in its educational aims, facilities and the professional training of its teachers, and does not encourage segregation of pupils according to the means of their parents.",
      ["not inferior in educational aims and facilities", "not inferior in the academic training of teachers", "no segregation of pupils by parental wealth is encouraged"],
      "The founder has a claim to approval when the conditions are met.",
      "Die Genehmigung ist zu erteilen, wenn die privaten Schulen in ihren Lehrzielen und Einrichtungen sowie in der wissenschaftlichen Ausbildung ihrer Lehrkräfte nicht hinter den öffentlichen Schulen zurückstehen und eine Sonderung der Schüler nach den Besitzverhältnissen der Eltern nicht gefördert wird.",
      [E("verweis", "GG-7-4-2", "Die Genehmigung ist zu erteilen")]),
    R("GG-7-4-4", A("7", "abs:4", "4"), "duty", "the state (approving authority)",
      "Approval must be refused if the economic and legal position of the teachers is not adequately secured.",
      ["the teachers' economic and legal position is not adequately secured"],
      "Approval must be refused.",
      "Die Genehmigung ist zu versagen, wenn die wirtschaftliche und rechtliche Stellung der Lehrkräfte nicht genügend gesichert ist.",
      [E("beschraenkt", "GG-7-4-3", "Die Genehmigung ist zu versagen",
         note="A further, mandatory ground for refusal that narrows the claim of Satz 3.")]),
    R("GG-7-5", A("7", "abs:5"), "limitation", "the state (school administration)",
      "A private elementary school may be admitted only if the education authority finds that it serves a special pedagogical interest, or, on application of parents or guardians, if it is to be an interdenominational (Gemeinschaftsschule), denominational or philosophical school and no state elementary school of that type exists in the municipality.",
      ["the education authority recognises a special pedagogical interest, or", "on application of persons entitled to bring up children: it is to be established as an interdenominational, denominational or philosophical school, and no state elementary school of that type exists in the municipality"],
      "Admission of a private elementary school is lawful only in these cases.",
      "Eine private Volksschule ist nur zuzulassen, wenn die Unterrichtsverwaltung ein besonderes pädagogisches Interesse anerkennt oder, auf Antrag von Erziehungsberechtigten, wenn sie als Gemeinschaftsschule, als Bekenntnis- oder Weltanschauungsschule errichtet werden soll und eine öffentliche Volksschule dieser Art in der Gemeinde nicht besteht.",
      [E("verfassungsschranke", "GG-7-4-1", "ist nur zuzulassen, wenn", explicit=False)]),
    R("GG-7-6", A("7", "abs:6"), "prohibition", "the state",
      "Preparatory schools (Vorschulen) remain abolished.",
      [],
      "Preparatory schools may not be (re-)established.",
      "Vorschulen bleiben aufgehoben."),

    # ---------------------------------------------------------------- Art 8
    R("GG-8-1", A("8", "abs:1"), "right", STATE,
      "All Germans have the right to assemble peacefully and unarmed without prior notification or permission.",
      ["holder: Germans", "the assembly is peaceful", "the participants are unarmed"],
      "Peaceful, unarmed assemblies need neither notification nor permission.",
      "Alle Deutschen haben das Recht, sich ohne Anmeldung oder Erlaubnis friedlich und ohne Waffen zu versammeln."),
    R("GG-8-2", A("8", "abs:2"), "limitation", LEGX,
      "For outdoor assemblies, this right may be restricted by or pursuant to a statute.",
      ["the assembly is held in the open air", "the restriction is by or pursuant to a statute"],
      "Outdoor assemblies may be restricted by statute; indoor assemblies have no statutory reservation.",
      "Für Versammlungen unter freiem Himmel kann dieses Recht durch Gesetz oder auf Grund eines Gesetzes beschränkt werden.",
      [E("gesetzesvorbehalt", "GG-8-1", "kann dieses Recht durch Gesetz oder auf Grund eines Gesetzes beschränkt werden",
         note="Applies only to assemblies in the open air.")]),

    # ---------------------------------------------------------------- Art 9
    R("GG-9-1", A("9", "abs:1"), "right", STATE,
      "All Germans have the right to form associations and societies.",
      ["holder: Germans"],
      "Protection of freedom of association; no statutory reservation is stated.",
      "Alle Deutschen haben das Recht, Vereine und Gesellschaften zu bilden."),
    R("GG-9-2", A("9", "abs:2"), "limitation", "associations; the state",
      "Associations whose aims or activities contravene the criminal laws, or that are directed against the constitutional order or the concept of international understanding, are prohibited.",
      ["the aims or activities contravene the criminal laws, or", "the association is directed against the constitutional order, or", "against the concept of international understanding"],
      "Such associations are prohibited directly by the constitution (the ban is declared by an authority).",
      "Vereinigungen, deren Zwecke oder deren Tätigkeit den Strafgesetzen zuwiderlaufen oder die sich gegen die verfassungsmäßige Ordnung oder gegen den Gedanken der Völkerverständigung richten, sind verboten.",
      [E("verfassungsschranke", "GG-9-1", "sind verboten", explicit=False)]),
    R("GG-9-3-1", A("9", "abs:3", "1"), "right", "the state and private parties",
      "The right to form associations to safeguard and improve working and economic conditions (freedom of coalition) is guaranteed to everyone and to all trades, occupations and professions.",
      ["holder: everyone, in every occupation", "the association's purpose is to safeguard and improve working and economic conditions"],
      "Protection of freedom of coalition, also against private parties (Satz 2).",
      "Das Recht, zur Wahrung und Förderung der Arbeits- und Wirtschaftsbedingungen Vereinigungen zu bilden, ist für jedermann und für alle Berufe gewährleistet."),
    R("GG-9-3-2", A("9", "abs:3", "2"), "sanction", "private parties (employers, unions, others)",
      "Agreements that restrict or seek to impair this right are null and void; measures directed to this end are unlawful.",
      ["an agreement restricts or seeks to impair freedom of coalition, or a measure is directed to that end"],
      "The agreement is void; the measure is unlawful (direct effect between private parties).",
      "Abreden, die dieses Recht einschränken oder zu behindern suchen, sind nichtig, hierauf gerichtete Maßnahmen sind rechtswidrig.",
      [E("verweis", "GG-9-3-1", "dieses Recht")]),
    R("GG-9-3-3", A("9", "abs:3", "3"), "prohibition", "the state (authorities acting under the emergency provisions)",
      "Measures taken under Art. 12a, Art. 35 Abs. 2 and 3, Art. 87a Abs. 4 and Art. 91 may not be directed against industrial disputes conducted by associations within the meaning of Satz 1 to safeguard and improve working and economic conditions.",
      ["the measure is taken under Art. 12a, 35 Abs. 2 or 3, 87a Abs. 4 or 91", "it is directed against an industrial dispute of an association within Satz 1"],
      "Such measures are prohibited; industrial disputes are carved out of the emergency powers.",
      "Maßnahmen nach den Artikeln 12a, 35 Abs. 2 und 3, Artikel 87a Abs. 4 und Artikel 91 dürfen sich nicht gegen Arbeitskämpfe richten, die zur Wahrung und Förderung der Arbeits- und Wirtschaftsbedingungen von Vereinigungen im Sinne des Satzes 1 geführt werden.",
      [E("ausnahme", P(G, "art", "12a"), "Maßnahmen nach den Artikeln 12a"),
       E("ausnahme", P(G, "art", "35", "abs:2"), "35 Abs. 2 und 3"),
       E("ausnahme", P(G, "art", "35", "abs:3"), "35 Abs. 2 und 3"),
       E("ausnahme", P(G, "art", "87a", "abs:4"), "Artikel 87a Abs. 4"),
       E("ausnahme", P(G, "art", "91"), "Artikel 91"),
       E("verweis", "GG-9-3-1", "von Vereinigungen im Sinne des Satzes 1")]),

    # ---------------------------------------------------------------- Art 10
    R("GG-10-1", A("10", "abs:1"), "right", STATE,
      "The privacy of correspondence, posts and telecommunications is inviolable.",
      [],
      "Protection of the secrecy of letters, post and telecommunications; limits in Abs. 2.",
      "Das Briefgeheimnis sowie das Post- und Fernmeldegeheimnis sind unverletzlich."),
    R("GG-10-2-1", A("10", "abs:2", "1"), "limitation", LEGX,
      "Restrictions of this privacy may be ordered only pursuant to a statute.",
      ["there is a statutory basis"],
      "Restrictions are lawful only on a statutory basis.",
      "Beschränkungen dürfen nur auf Grund eines Gesetzes angeordnet werden.",
      [E("gesetzesvorbehalt", "GG-10-1", "nur auf Grund eines Gesetzes", explicit=False)]),
    R("GG-10-2-2", A("10", "abs:2", "2"), "limitation", LEGX,
      "If a restriction serves to protect the free democratic basic order or the existence or security of the Federation or a Land, the statute may provide that the person affected is not informed and that review by bodies and auxiliary bodies appointed by Parliament replaces recourse to the courts.",
      ["the restriction serves to protect the free democratic basic order, or the existence or security of the Federation or a Land", "a statute so provides"],
      "Notification of the person affected may be dispensed with, and parliamentary review may replace judicial review.",
      "Dient die Beschränkung dem Schutze der freiheitlichen demokratischen Grundordnung oder des Bestandes oder der Sicherung des Bundes oder eines Landes, so kann das Gesetz bestimmen, daß sie dem Betroffenen nicht mitgeteilt wird und daß an die Stelle des Rechtsweges die Nachprüfung durch von der Volksvertretung bestellte Organe und Hilfsorgane tritt.",
      [E("qualifiziert", "GG-10-1", "so kann das Gesetz bestimmen", explicit=False),
       E("abweichend", "GG-19-4-1", "an die Stelle des Rechtsweges", explicit=False,
         note="Displaces the guarantee of recourse to the courts; Art. 19 Abs. 4 Satz 3 saves this provision in turn.")]),

    # ---------------------------------------------------------------- Art 11
    R("GG-11-1", A("11", "abs:1"), "right", STATE,
      "All Germans enjoy freedom of movement throughout the federal territory.",
      ["holder: Germans"],
      "Protection of freedom of movement and residence within Germany; limits in Abs. 2.",
      "Alle Deutschen genießen Freizügigkeit im ganzen Bundesgebiet."),
    R("GG-11-2", A("11", "abs:2"), "limitation", LEG,
      "Freedom of movement may be restricted only by or pursuant to a statute, and only in the cases listed: lack of an adequate basis of existence causing special burdens to the community; averting an imminent danger to the existence or the free democratic basic order of the Federation or a Land; combating the danger of epidemics, natural disasters or particularly grave accidents; protecting young persons from neglect; or preventing crime.",
      ["by or pursuant to a statute", "an adequate basis of existence is lacking and special burdens would arise for the community, or", "necessary to avert an imminent danger to the existence or free democratic basic order of the Federation or a Land, or", "to combat the danger of epidemics, natural disasters or particularly grave accidents, or", "to protect young persons from neglect, or", "to prevent criminal acts"],
      "Restrictions are lawful only by statute and only for these purposes.",
      "Dieses Recht darf nur durch Gesetz oder auf Grund eines Gesetzes und nur für die Fälle eingeschränkt werden, in denen eine ausreichende Lebensgrundlage nicht vorhanden ist und der Allgemeinheit daraus besondere Lasten entstehen würden oder in denen es zur Abwehr einer drohenden Gefahr für den Bestand oder die freiheitliche demokratische Grundordnung des Bundes oder eines Landes, zur Bekämpfung von Seuchengefahr, Naturkatastrophen oder besonders schweren Unglücksfällen, zum Schutze der Jugend vor Verwahrlosung oder um strafbaren Handlungen vorzubeugen, erforderlich ist.",
      [E("qualifiziert", "GG-11-1", "Dieses Recht darf nur durch Gesetz oder auf Grund eines Gesetzes und nur für die Fälle eingeschränkt werden")]),

    # ---------------------------------------------------------------- Art 12
    R("GG-12-1-1", A("12", "abs:1", "1"), "right", STATE,
      "All Germans have the right freely to choose their occupation, place of work and place of training.",
      ["holder: Germans"],
      "Protection of the free choice of occupation, workplace and training place.",
      "Alle Deutschen haben das Recht, Beruf, Arbeitsplatz und Ausbildungsstätte frei zu wählen."),
    R("GG-12-1-2", A("12", "abs:1", "2"), "limitation", LEGX,
      "The practice of an occupation may be regulated by or pursuant to a statute.",
      ["the regulation is by or pursuant to a statute"],
      "Occupational practice may be regulated; the Federal Constitutional Court reads the reservation as covering the whole of Abs. 1 (graded by intensity).",
      "Die Berufsausübung kann durch Gesetz oder auf Grund eines Gesetzes geregelt werden.",
      [E("gesetzesvorbehalt", "GG-12-1-1", "Die Berufsausübung kann durch Gesetz oder auf Grund eines Gesetzes geregelt werden", explicit=False,
         note="The words cover practice, not choice; the edge to Satz 1 follows the Court's single-right reading.")]),
    R("GG-12-2", A("12", "abs:2"), "right", STATE,
      "No one may be compelled to perform a particular kind of work. (Worded as a prohibition; carried as a right.)",
      [],
      "Compulsion to a particular work is prohibited, except as stated in the same sentence (GG-12-2-X).",
      "Niemand darf zu einer bestimmten Arbeit gezwungen werden"),
    R("GG-12-2-X", A("12", "abs:2"), "limitation", "the state",
      "The prohibition of compelled work does not extend to a traditional duty of public service that applies generally and equally to all.",
      ["the duty is a traditional, general public service duty equal for all"],
      "Such service duties are permitted.",
      "außer im Rahmen einer herkömmlichen allgemeinen, für alle gleichen öffentlichen Dienstleistungspflicht",
      [E("verfassungsschranke", "GG-12-2", "außer im Rahmen einer herkömmlichen allgemeinen, für alle gleichen öffentlichen Dienstleistungspflicht")]),
    R("GG-12-3", A("12", "abs:3"), "right", STATE,
      "Forced labour is prohibited, except as stated in the same sentence (GG-12-3-X).",
      [],
      "Forced labour outside a court-ordered deprivation of liberty is prohibited.",
      "Zwangsarbeit ist nur bei einer gerichtlich angeordneten Freiheitsentziehung zulässig.",
      note="Fix cycle 3: the limit is split into GG-12-3-X (as at Art. 12 Abs. 2), so the classification theorems see it."),
    R("GG-12-3-X", A("12", "abs:3"), "limitation", "the state (courts ordering deprivation of liberty)",
      "Forced labour is permissible in connection with a court-ordered deprivation of liberty.",
      ["a deprivation of liberty ordered by a court"],
      "Forced labour is permitted in that case.",
      "nur bei einer gerichtlich angeordneten Freiheitsentziehung zulässig",
      [E("verfassungsschranke", "GG-12-3", "nur bei einer gerichtlich angeordneten Freiheitsentziehung zulässig")]),

    # ---------------------------------------------------------------- Art 12a
    R("GG-12a-1", A("12a", "abs:1"), "power", LEG,
      "Men who have reached the age of eighteen may be required to serve in the armed forces, the Federal Border Police or a civil defence organisation.",
      ["male", "aged eighteen or over"],
      "Compulsory military or civil-defence service may be imposed.",
      "Männer können vom vollendeten achtzehnten Lebensjahr an zum Dienst in den Streitkräften, im Bundesgrenzschutz oder in einem Zivilschutzverband verpflichtet werden.",
      [E("abweichend", "GG-12-2", "verpflichtet werden", explicit=False,
         note="Special rule to the freedom from compelled work of Art. 12 Abs. 2.")]),
    R("GG-12a-2-1", A("12a", "abs:2", "1"), "power", LEG,
      "A person who refuses military service with arms on grounds of conscience may be required to perform alternative service.",
      ["the person refuses armed military service on grounds of conscience"],
      "Alternative service may be imposed.",
      "Wer aus Gewissensgründen den Kriegsdienst mit der Waffe verweigert, kann zu einem Ersatzdienst verpflichtet werden.",
      [E("verweis", "GG-4-3-1", "Wer aus Gewissensgründen den Kriegsdienst mit der Waffe verweigert", explicit=False)]),
    R("GG-12a-2-2", A("12a", "abs:2", "2"), "limitation", LEG,
      "Alternative service may not last longer than military service.",
      [],
      "A statute providing a longer alternative service is unconstitutional.",
      "Die Dauer des Ersatzdienstes darf die Dauer des Wehrdienstes nicht übersteigen.",
      [E("schrankenSchranke", "GG-12a-2-1", "Die Dauer des Ersatzdienstes darf die Dauer des Wehrdienstes nicht übersteigen",
         note="Fix cycle 3: a limit on the power to impose alternative service, commonly read as a Schranken-Schranke (first pass: beschraenkt).")]),
    R("GG-12a-2-3", A("12a", "abs:2", "3"), "duty", LEG,
      "Details are regulated by a statute, which may not impair freedom of conscience and must also provide for alternative service unconnected with the armed forces and the Federal Border Police.",
      [],
      "The legislature must regulate alternative service within these limits.",
      "Das Nähere regelt ein Gesetz, das die Freiheit der Gewissensentscheidung nicht beeinträchtigen darf und auch eine Möglichkeit des Ersatzdienstes vorsehen muß, die in keinem Zusammenhang mit den Verbänden der Streitkräfte und des Bundesgrenzschutzes steht.",
      [E("ausgestaltung", "GG-12a-2-1", "Das Nähere regelt ein Gesetz"),
       E("schrankenSchranke", "GG-12a-2-1", "das die Freiheit der Gewissensentscheidung nicht beeinträchtigen darf",
         note="Fix cycle 3: the statute may not impair freedom of conscience.")]),
    R("GG-12a-5-1", A("12a", "abs:5", "1"), "limitation", LEG,
      "Before a state of defence, obligations under Abs. 3 may be imposed only in accordance with Art. 80a Abs. 1.",
      ["the time is before a state of defence", "the obligation is one under Abs. 3"],
      "Such obligations may be imposed only under the conditions of Art. 80a Abs. 1 (state of tension or Bundestag approval).",
      "Für die Zeit vor dem Verteidigungsfalle können Verpflichtungen nach Absatz 3 nur nach Maßgabe des Artikels 80a Abs. 1 begründet werden.",
      [E("nachMassgabe", P(G, "art", "80a", "abs:1"), "nur nach Maßgabe des Artikels 80a Abs. 1"),
       E("beschraenkt", P(G, "art", "12a", "abs:3"), "Verpflichtungen nach Absatz 3")]),
    R("GG-12a-6-1", A("12a", "abs:6", "1"), "limitation", LEG,
      "If, in a state of defence, the need for workers in the areas named in Abs. 3 Satz 2 cannot be met voluntarily, the freedom of Germans to give up an occupation or place of work may be restricted by or pursuant to a statute to meet that need.",
      ["a state of defence", "the need for workers in the areas of Abs. 3 Satz 2 cannot be met voluntarily", "by or pursuant to a statute", "the restriction serves to meet that need"],
      "The freedom to give up an occupation or workplace may be restricted.",
      "Kann im Verteidigungsfalle der Bedarf an Arbeitskräften für die in Absatz 3 Satz 2 genannten Bereiche auf freiwilliger Grundlage nicht gedeckt werden, so kann zur Sicherung dieses Bedarfs die Freiheit der Deutschen, die Ausübung eines Berufs oder den Arbeitsplatz aufzugeben, durch Gesetz oder auf Grund eines Gesetzes eingeschränkt werden.",
      [E("qualifiziert", "GG-12-1-1", "durch Gesetz oder auf Grund eines Gesetzes eingeschränkt werden", explicit=False),
       E("verweis", P(G, "art", "12a", "abs:3"), "die in Absatz 3 Satz 2 genannten Bereiche")]),
    R("GG-12a-6-2", A("12a", "abs:6", "2"), "limitation", LEG,
      "Before a state of defence, Abs. 5 Satz 1 applies accordingly.",
      ["the time is before a state of defence"],
      "Restrictions under Satz 1 before a state of defence may be imposed only in accordance with Art. 80a Abs. 1.",
      "Vor Eintritt des Verteidigungsfalles gilt Absatz 5 Satz 1 entsprechend.",
      [E("entsprechend", "GG-12a-5-1", "gilt Absatz 5 Satz 1 entsprechend")]),

    # ---------------------------------------------------------------- Art 13
    R("GG-13-1", A("13", "abs:1"), "right", STATE,
      "The home is inviolable.",
      [],
      "Protection of the home against state intrusion; limits in Abs. 2 to 7.",
      "Die Wohnung ist unverletzlich."),
    R("GG-13-2", A("13", "abs:2"), "limitation", "the state (judges; other organs named by statute)",
      "Searches may be ordered only by a judge or, when delay would entail danger, by other organs designated by statute, and carried out only in the form prescribed by law.",
      ["ordered by a judge, or, if delay would entail danger, by another organ provided for by statute", "carried out in the form prescribed by law"],
      "Searches are lawful only under these procedural conditions (judicial reservation).",
      "Durchsuchungen dürfen nur durch den Richter, bei Gefahr im Verzuge auch durch die in den Gesetzen vorgesehenen anderen Organe angeordnet und nur in der dort vorgeschriebenen Form durchgeführt werden.",
      [E("qualifiziert", "GG-13-1", "nur durch den Richter, bei Gefahr im Verzuge auch durch die in den Gesetzen vorgesehenen anderen Organe angeordnet", explicit=False)]),
    R("GG-13-3-1", A("13", "abs:3", "1"), "limitation", "the state (prosecution, courts)",
      "If specific facts give rise to the suspicion that a person has committed an especially serious crime specifically defined by statute, technical means of acoustic surveillance of homes in which the accused is presumably staying may be used to prosecute the crime, on the basis of a judicial order, if investigating the facts otherwise would be disproportionately difficult or futile.",
      ["specific facts justify the suspicion of an especially serious crime individually defined by statute", "the purpose is prosecution of that crime", "a judicial order", "the home is one in which the accused is presumably staying", "investigation otherwise disproportionately difficult or futile"],
      "Acoustic surveillance of homes is permitted under these conditions.",
      "Begründen bestimmte Tatsachen den Verdacht, daß jemand eine durch Gesetz einzeln bestimmte besonders schwere Straftat begangen hat, so dürfen zur Verfolgung der Tat auf Grund richterlicher Anordnung technische Mittel zur akustischen Überwachung von Wohnungen, in denen der Beschuldigte sich vermutlich aufhält, eingesetzt werden, wenn die Erforschung des Sachverhalts auf andere Weise unverhältnismäßig erschwert oder aussichtslos wäre.",
      [E("qualifiziert", "GG-13-1", "eine durch Gesetz einzeln bestimmte besonders schwere Straftat", explicit=False)]),
    R("GG-13-3-2", A("13", "abs:3", "2-4"), "procedural", "the courts",
      "The measure must be limited in time. It is ordered by a panel of three judges; when delay would entail danger, a single judge may order it.",
      ["single judge only if delay would entail danger"],
      "Time limit; three-judge panel, single judge in urgent cases.",
      "Die Maßnahme ist zu befristen. Die Anordnung erfolgt durch einen mit drei Richtern besetzten Spruchkörper. Bei Gefahr im Verzuge kann sie auch durch einen einzelnen Richter getroffen werden.",
      [E("verweis", "GG-13-3-1", "Die Maßnahme ist zu befristen")]),
    R("GG-13-4-1", A("13", "abs:4", "1"), "limitation", "the state (police, courts)",
      "To avert acute dangers to public safety, especially a danger to the public or to life, technical means of surveillance of homes may be used only on the basis of a judicial order.",
      ["the purpose is to avert acute dangers to public safety (in particular a common danger or a danger to life)", "a judicial order"],
      "Preventive surveillance of homes is permitted only on judicial order.",
      "Zur Abwehr dringender Gefahren für die öffentliche Sicherheit, insbesondere einer gemeinen Gefahr oder einer Lebensgefahr, dürfen technische Mittel zur Überwachung von Wohnungen nur auf Grund richterlicher Anordnung eingesetzt werden.",
      [E("qualifiziert", "GG-13-1", "Zur Abwehr dringender Gefahren für die öffentliche Sicherheit", explicit=False,
         note="Position (fix cycle 3): Abs. 4 is counted among the qualified limits of Art. 13; the qualifying words are the purpose clause (first pass quoted the judicial-order safeguard). Abs. 4 names no statute: the statutory basis rests on the general Vorbehalt des Gesetzes (Abs. 4 S. 2 speaks of a 'gesetzlich bestimmte Stelle').")]),
    R("GG-13-4-2", A("13", "abs:4", "2"), "procedural", "the state (other bodies designated by statute; courts)",
      "When delay would entail danger, the measure may also be ordered by another body designated by statute; a judicial decision must be obtained without delay.",
      ["delay would entail danger", "the body is designated by statute"],
      "Emergency order by a non-judicial body, followed promptly by a judicial decision.",
      "Bei Gefahr im Verzuge kann die Maßnahme auch durch eine andere gesetzlich bestimmte Stelle angeordnet werden; eine richterliche Entscheidung ist unverzüglich nachzuholen.",
      [E("ausnahme", "GG-13-4-1", "Bei Gefahr im Verzuge kann die Maßnahme auch durch eine andere gesetzlich bestimmte Stelle angeordnet werden")]),
    R("GG-13-5-1", A("13", "abs:5", "1"), "limitation", "the state (bodies designated by statute)",
      "If technical means are intended solely to protect persons officially deployed inside a home, the measure may be ordered by a body designated by statute.",
      ["the technical means are intended exclusively for the protection of persons acting in the home in an operation", "the ordering body is designated by statute"],
      "No judicial order is needed for such protective use.",
      "Sind technische Mittel ausschließlich zum Schutze der bei einem Einsatz in Wohnungen tätigen Personen vorgesehen, kann die Maßnahme durch eine gesetzlich bestimmte Stelle angeordnet werden.",
      [E("qualifiziert", "GG-13-1", "durch eine gesetzlich bestimmte Stelle angeordnet werden", explicit=False)]),
    R("GG-13-5-2", A("13", "abs:5", "2"), "prohibition", "the state",
      "Information obtained in this way may be used for other purposes only for prosecution or to avert danger, and only if the lawfulness of the measure has first been established by a judge; when delay would entail danger, the judicial decision must be obtained without delay.",
      ["use for prosecution or averting danger", "prior judicial finding that the measure was lawful (if delay would entail danger: judicial decision obtained without delay)"],
      "Other use of the information is prohibited.",
      "Eine anderweitige Verwertung der hierbei erlangten Erkenntnisse ist nur zum Zwecke der Strafverfolgung oder der Gefahrenabwehr und nur zulässig, wenn zuvor die Rechtmäßigkeit der Maßnahme richterlich festgestellt ist; bei Gefahr im Verzuge ist die richterliche Entscheidung unverzüglich nachzuholen.",
      [E("verweis", "GG-13-5-1", "der hierbei erlangten Erkenntnisse")]),
    R("GG-13-6-1", A("13", "abs:6", "1"), "duty", "the Federal Government",
      "The Federal Government reports to the Bundestag every year on the use of technical means under Abs. 3, under Abs. 4 within the Federation's competence, and under Abs. 5 insofar as judicial review is required.",
      [],
      "Annual report to the Bundestag.",
      "Die Bundesregierung unterrichtet den Bundestag jährlich über den nach Absatz 3 sowie über den im Zuständigkeitsbereich des Bundes nach Absatz 4 und, soweit richterlich überprüfungsbedürftig, nach Absatz 5 erfolgten Einsatz technischer Mittel.",
      [E("verweis", "GG-13-3-1", "nach Absatz 3"),
       E("verweis", "GG-13-4-1", "nach Absatz 4"),
       E("verweis", "GG-13-5-1", "nach Absatz 5")]),
    R("GG-13-6-2", A("13", "abs:6", "2-3"), "procedural", "a Bundestag committee; the Länder",
      "A panel elected by the Bundestag exercises parliamentary control on the basis of this report. The Länder ensure equivalent parliamentary control.",
      [],
      "Parliamentary oversight at federal and Land level.",
      "Ein vom Bundestag gewähltes Gremium übt auf der Grundlage dieses Berichts die parlamentarische Kontrolle aus. Die Länder gewährleisten eine gleichwertige parlamentarische Kontrolle.",
      [E("verweis", "GG-13-6-1", "auf der Grundlage dieses Berichts")]),
    R("GG-13-7", A("13", "abs:7"), "limitation", "the state",
      "Otherwise, interferences and restrictions are permissible only to avert a common danger or a danger to the life of individuals, and, pursuant to a statute, also to prevent acute dangers to public safety and order, in particular to relieve a housing shortage, to combat the danger of epidemics, or to protect young persons at risk.",
      ["to avert a common danger or a danger to life of individual persons, or", "pursuant to a statute: to prevent acute dangers to public safety and order (in particular housing shortage, epidemics, endangered young persons)"],
      "Other interferences with the home are lawful only for these purposes.",
      "Eingriffe und Beschränkungen dürfen im übrigen nur zur Abwehr einer gemeinen Gefahr oder einer Lebensgefahr für einzelne Personen, auf Grund eines Gesetzes auch zur Verhütung dringender Gefahren für die öffentliche Sicherheit und Ordnung, insbesondere zur Behebung der Raumnot, zur Bekämpfung von Seuchengefahr oder zum Schutze gefährdeter Jugendlicher vorgenommen werden.",
      [E("verfassungsschranke", "GG-13-1", "nur zur Abwehr einer gemeinen Gefahr oder einer Lebensgefahr für einzelne Personen", explicit=False),
       E("qualifiziert", "GG-13-1", "auf Grund eines Gesetzes auch zur Verhütung dringender Gefahren für die öffentliche Sicherheit und Ordnung", explicit=False),
       E("vorbehaltlich", "GG-13-2", "im übrigen", explicit=False),
       E("vorbehaltlich", "GG-13-3-1", "im übrigen", explicit=False),
       E("vorbehaltlich", "GG-13-4-1", "im übrigen", explicit=False),
       E("vorbehaltlich", "GG-13-5-1", "im übrigen", explicit=False)]),

    # ---------------------------------------------------------------- Art 14
    R("GG-14-1-1", A("14", "abs:1", "1"), "right", STATE,
      "Property and the right of inheritance are guaranteed.",
      [],
      "Protection of property and inheritance; content and limits are defined by statute (Satz 2).",
      "Das Eigentum und das Erbrecht werden gewährleistet."),
    R("GG-14-1-2", A("14", "abs:1", "2"), "limitation", LEGX,
      "Their content and limits are defined by the laws.",
      [],
      "The legislature defines the content and limits of property and inheritance.",
      "Inhalt und Schranken werden durch die Gesetze bestimmt.",
      [E("gesetzesvorbehalt", "GG-14-1-1", "Inhalt und Schranken werden durch die Gesetze bestimmt")]),
    R("GG-14-2", A("14", "abs:2", "1-2"), "principle", "the legislature defining content and limits of property (Abs. 1 S. 2), and courts interpreting statutes",
      "Property entails obligations. Its use shall also serve the public good.",
      [],
      "A directive for the legislature's definition of the content and limits of property under Abs. 1 S. 2; on the prevailing reading it does not limit property without a statute.",
      "Eigentum verpflichtet. Sein Gebrauch soll zugleich dem Wohle der Allgemeinheit dienen.",
      [E("verweis", "GG-14-1-2", "Sein Gebrauch soll zugleich dem Wohle der Allgemeinheit dienen", explicit=False,
         note="Fix cycle 3: directs the Inhalts- und Schrankenbestimmung of Abs. 1 S. 2 (BVerfGE 37, 132; 52, 1). First pass carried it as a constitutional limit on Abs. 1 S. 1, which the independent reader judged wrong.")],
      note="Kind and addressee (fix cycle 3): literally a duty of the owner; the encoding follows the prevailing reading, a principle directing the legislature."),
    R("GG-14-3-1", A("14", "abs:3", "1-2"), "limitation", LEGX,
      "Expropriation is permissible only for the public good. It may be effected only by or pursuant to a statute that determines the nature and extent of compensation.",
      ["for the public good", "by or pursuant to a statute", "the statute regulates the nature and extent of compensation"],
      "Expropriation without these conditions is unconstitutional.",
      "Eine Enteignung ist nur zum Wohle der Allgemeinheit zulässig. Sie darf nur durch Gesetz oder auf Grund eines Gesetzes erfolgen, das Art und Ausmaß der Entschädigung regelt.",
      [E("qualifiziert", "GG-14-1-1", "Sie darf nur durch Gesetz oder auf Grund eines Gesetzes erfolgen, das Art und Ausmaß der Entschädigung regelt", explicit=False),
       E("schrankenSchranke", O("the expropriating statute"), "das Art und Ausmaß der Entschädigung regelt",
         note="Fix cycle 3: the Junktimklausel binds the statute that limits property.")]),
    R("GG-14-3-3", A("14", "abs:3", "3"), "duty", COMP,
      "Compensation is determined by an equitable balance between the public interest and the interests of those affected.",
      [],
      "Compensation must be fixed by equitable balancing, not necessarily at market value.",
      "Die Entschädigung ist unter gerechter Abwägung der Interessen der Allgemeinheit und der Beteiligten zu bestimmen.",
      [E("verweis", "GG-14-3-1", "Die Entschädigung")]),
    R("GG-14-3-4", A("14", "abs:3", "4"), "procedural", "the ordinary courts",
      "In case of dispute about the amount of compensation, recourse may be had to the ordinary courts.",
      ["dispute about the amount of compensation"],
      "The ordinary courts have jurisdiction.",
      "Wegen der Höhe der Entschädigung steht im Streitfalle der Rechtsweg vor den ordentlichen Gerichten offen.",
      [E("verweis", "GG-14-3-3", "Wegen der Höhe der Entschädigung")]),

    # ---------------------------------------------------------------- Art 15
    R("GG-15-1", A("15", "", "1"), "power", LEGX,
      "For the purpose of socialisation, land, natural resources and means of production may be transferred to public ownership or other forms of public enterprise by a statute that regulates the nature and extent of compensation.",
      ["object: land, natural resources or means of production", "purpose: socialisation", "by a statute that regulates nature and extent of compensation"],
      "Socialisation is permitted.",
      "Grund und Boden, Naturschätze und Produktionsmittel können zum Zwecke der Vergesellschaftung durch ein Gesetz, das Art und Ausmaß der Entschädigung regelt, in Gemeineigentum oder in andere Formen der Gemeinwirtschaft überführt werden.",
      [E("qualifiziert", "GG-14-1-1", "durch ein Gesetz, das Art und Ausmaß der Entschädigung regelt", explicit=False)]),
    R("GG-15-2", A("15", "", "2"), "duty", COMP,
      "Art. 14 Abs. 3 Satz 3 and 4 apply accordingly to the compensation.",
      [],
      "Compensation is fixed by equitable balancing, with recourse to the ordinary courts on its amount.",
      "Für die Entschädigung gilt Artikel 14 Abs. 3 Satz 3 und 4 entsprechend.",
      [E("entsprechend", "GG-14-3-3", "gilt Artikel 14 Abs. 3 Satz 3 und 4 entsprechend"),
       E("entsprechend", "GG-14-3-4", "gilt Artikel 14 Abs. 3 Satz 3 und 4 entsprechend")],
      note="A reference rule; carried with the kind of the main imported content (a duty)."),

    # ---------------------------------------------------------------- Art 16
    R("GG-16-1-1", A("16", "abs:1", "1"), "right", STATE,
      "No German may be deprived of German citizenship. (Worded as a prohibition; carried as a right.)",
      [],
      "Deprivation of citizenship is prohibited.",
      "Die deutsche Staatsangehörigkeit darf nicht entzogen werden."),
    R("GG-16-1-2", A("16", "abs:1", "2"), "limitation", LEG,
      "Citizenship may be lost only pursuant to a statute, and against the will of the person affected only if that person does not thereby become stateless.",
      ["pursuant to a statute", "if against the will of the person: the person does not become stateless"],
      "Loss of citizenship is lawful only under these conditions.",
      "Der Verlust der Staatsangehörigkeit darf nur auf Grund eines Gesetzes und gegen den Willen des Betroffenen nur dann eintreten, wenn der Betroffene dadurch nicht staatenlos wird.",
      [E("qualifiziert", O("protection of German citizenship against loss (Verlust), Art. 16 Abs. 1"), "nur auf Grund eines Gesetzes", explicit=False,
         note="Position (fix cycle 3): the ban on deprivation (Entziehung) in Satz 1 is absolute (BVerfGE 116, 24); Satz 2 reserves only loss (Verlust). The edge therefore does not point at GG-16-1-1, which the classification theorems treat as vorbehaltlos.")]),
    R("GG-16-2-1", A("16", "abs:2", "1"), "right", STATE,
      "No German may be extradited to a foreign country. (Worded as a prohibition; carried as a right.)",
      ["holder: Germans"],
      "Extradition of Germans is prohibited, subject to Satz 2.",
      "Kein Deutscher darf an das Ausland ausgeliefert werden."),
    R("GG-16-2-2", A("16", "abs:2", "2"), "limitation", LEG,
      "A statute may provide otherwise for extraditions to a member state of the European Union or to an international court, provided that the rule of law is upheld.",
      ["by statute", "extradition to an EU member state or to an international court", "the principles of the rule of law are upheld"],
      "Extradition is possible under such a statute.",
      "Durch Gesetz kann eine abweichende Regelung für Auslieferungen an einen Mitgliedstaat der Europäischen Union oder an einen internationalen Gerichtshof getroffen werden, soweit rechtsstaatliche Grundsätze gewahrt sind.",
      [E("abweichend", "GG-16-2-1", "eine abweichende Regelung", explicit=False),
       E("qualifiziert", "GG-16-2-1", "Durch Gesetz kann eine abweichende Regelung", explicit=False),
       E("schrankenSchranke", O("the extradition statute under Satz 2"), "soweit rechtsstaatliche Grundsätze gewahrt sind",
         note="Fix cycle 3: binds the statute that limits the right.")]),

    # ---------------------------------------------------------------- Art 16a
    R("GG-16a-1", A("16a", "abs:1"), "right", STATE,
      "Persons persecuted on political grounds have the right of asylum.",
      ["holder: a person persecuted on political grounds"],
      "A right to asylum, limited by Abs. 2 to 5.",
      "Politisch Verfolgte genießen Asylrecht."),
    R("GG-16a-2-1", A("16a", "abs:2", "1"), "limitation", "asylum seekers; the state",
      "Abs. 1 may not be invoked by a person who enters from a member state of the European Communities or from another third state in which the application of the Refugee Convention and the European Convention on Human Rights is assured.",
      ["entry from an EC member state, or", "entry from another third state in which application of the Refugee Convention and the ECHR is assured"],
      "The person cannot rely on the right of asylum.",
      "Auf Absatz 1 kann sich nicht berufen, wer aus einem Mitgliedstaat der Europäischen Gemeinschaften oder aus einem anderen Drittstaat einreist, in dem die Anwendung des Abkommens über die Rechtsstellung der Flüchtlinge und der Konvention zum Schutze der Menschenrechte und Grundfreiheiten sichergestellt ist.",
      [E("verfassungsschranke", "GG-16a-1", "Auf Absatz 1 kann sich nicht berufen")]),
    R("GG-16a-2-2", A("16a", "abs:2", "2"), "power", "the federal legislature with the consent of the Bundesrat",
      "The states outside the European Communities that meet the conditions of Satz 1 are specified by a statute requiring the consent of the Bundesrat.",
      ["the statute has the consent of the Bundesrat"],
      "The legislature designates the safe third states.",
      "Die Staaten außerhalb der Europäischen Gemeinschaften, auf die die Voraussetzungen des Satzes 1 zutreffen, werden durch Gesetz, das der Zustimmung des Bundesrates bedarf, bestimmt.",
      [E("verweis", "GG-16a-2-1", "die Voraussetzungen des Satzes 1")]),
    R("GG-16a-2-3", A("16a", "abs:2", "3"), "permission", "the authorities",
      "In the cases of Satz 1, measures terminating residence may be carried out regardless of any legal remedy lodged against them.",
      ["a case under Satz 1"],
      "Removal may be enforced although a remedy is pending (no suspensive effect).",
      "In den Fällen des Satzes 1 können aufenthaltsbeendende Maßnahmen unabhängig von einem hiergegen eingelegten Rechtsbehelf vollzogen werden.",
      [E("verweis", "GG-16a-2-1", "In den Fällen des Satzes 1")]),
    R("GG-16a-3", A("16a", "abs:3", "1-2"), "power", "the federal legislature with the consent of the Bundesrat",
      "A statute requiring the consent of the Bundesrat may specify states in which, by reason of their laws, enforcement practices and general political conditions, it appears assured that neither political persecution nor inhuman or degrading punishment or treatment exists. A foreigner from such a state is presumed not to be persecuted unless he presents facts supporting the conclusion that, contrary to that presumption, he is persecuted on political grounds.",
      ["the statute has the consent of the Bundesrat", "the legal situation, application of law and general political conditions make absence of persecution and inhuman treatment appear assured"],
      "Designation of safe countries of origin; a rebuttable presumption of non-persecution for their nationals.",
      "Durch Gesetz, das der Zustimmung des Bundesrates bedarf, können Staaten bestimmt werden, bei denen auf Grund der Rechtslage, der Rechtsanwendung und der allgemeinen politischen Verhältnisse gewährleistet erscheint, daß dort weder politische Verfolgung noch unmenschliche oder erniedrigende Bestrafung oder Behandlung stattfindet. Es wird vermutet, daß ein Ausländer aus einem solchen Staat nicht verfolgt wird, solange er nicht Tatsachen vorträgt, die die Annahme begründen, daß er entgegen dieser Vermutung politisch verfolgt wird.",
      [E("qualifiziert", "GG-16a-1", "Durch Gesetz, das der Zustimmung des Bundesrates bedarf, können Staaten bestimmt werden", explicit=False,
         note="The statute designates the states; Satz 2 attaches the presumption that limits reliance on Abs. 1.")]),
    R("GG-16a-4", A("16a", "abs:4", "1-2"), "procedural", "the courts",
      "In the cases of Abs. 3 and in other cases that are manifestly unfounded or deemed so, the court suspends enforcement of measures terminating residence only if there are serious doubts about their lawfulness; the scope of review may be limited and late submissions disregarded. Details are to be determined by statute.",
      ["a case under Abs. 3, or another case that is or is deemed manifestly unfounded"],
      "Suspension only on serious doubts as to lawfulness; restricted review possible.",
      "Die Vollziehung aufenthaltsbeendender Maßnahmen wird in den Fällen des Absatzes 3 und in anderen Fällen, die offensichtlich unbegründet sind oder als offensichtlich unbegründet gelten, durch das Gericht nur ausgesetzt, wenn ernstliche Zweifel an der Rechtmäßigkeit der Maßnahme bestehen; der Prüfungsumfang kann eingeschränkt werden und verspätetes Vorbringen unberücksichtigt bleiben. Das Nähere ist durch Gesetz zu bestimmen.",
      [E("verweis", "GG-16a-3", "in den Fällen des Absatzes 3")]),
    R("GG-16a-5", A("16a", "abs:5"), "exception", "the state (treaty-making)",
      "Abs. 1 to 4 do not preclude treaties among EC member states, or with third states, that set rules on responsibility for examining asylum applications, including mutual recognition of asylum decisions, provided they respect the obligations under the Refugee Convention and the ECHR, whose application must be assured in the contracting states.",
      ["treaty of EC member states among themselves or with third states", "the treaty respects the Refugee Convention and the ECHR, whose application is assured in the contracting states", "it regulates responsibility for examining asylum applications"],
      "Abs. 1 to 4 yield to such treaties.",
      "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen von Mitgliedstaaten der Europäischen Gemeinschaften untereinander und mit dritten Staaten nicht entgegen, die unter Beachtung der Verpflichtungen aus dem Abkommen über die Rechtsstellung der Flüchtlinge und der Konvention zum Schutze der Menschenrechte und Grundfreiheiten, deren Anwendung in den Vertragsstaaten sichergestellt sein muß, Zuständigkeitsregelungen für die Prüfung von Asylbegehren einschließlich der gegenseitigen Anerkennung von Asylentscheidungen treffen.",
      [E("ausnahme", "GG-16a-1", "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen"),
       E("ausnahme", "GG-16a-2-1", "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen"),
       E("ausnahme", "GG-16a-2-2", "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen"),
       E("ausnahme", "GG-16a-2-3", "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen"),
       E("ausnahme", "GG-16a-3", "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen"),
       E("ausnahme", "GG-16a-4", "Die Absätze 1 bis 4 stehen völkerrechtlichen Verträgen")]),

    # ---------------------------------------------------------------- Art 17
    R("GG-17", A("17"), "right", "the competent authorities and Parliament",
      "Everyone has the right, individually or jointly with others, to address written requests or complaints to the competent authorities and to Parliament.",
      ["holder: everyone", "in writing"],
      "A right to petition, including a right to receive a decision on the petition.",
      "Jedermann hat das Recht, sich einzeln oder in Gemeinschaft mit anderen schriftlich mit Bitten oder Beschwerden an die zuständigen Stellen und an die Volksvertretung zu wenden."),

    # ---------------------------------------------------------------- Art 17a
    R("GG-17a-1", A("17a", "abs:1"), "limitation", LEG,
      "Statutes on military and alternative service may provide that, during their service, members of the armed forces and of the alternative service are restricted in the right to express and disseminate opinions (Art. 5 Abs. 1 Satz 1 first half), in freedom of assembly (Art. 8), and in the right of petition insofar as it is exercised jointly with others (Art. 17).",
      ["the statute is on military or alternative service", "the person is a member of the armed forces or the alternative service", "during the period of service"],
      "These rights may be restricted for this group.",
      "Gesetze über Wehrdienst und Ersatzdienst können bestimmen, daß für die Angehörigen der Streitkräfte und des Ersatzdienstes während der Zeit des Wehr- oder Ersatzdienstes das Grundrecht, seine Meinung in Wort, Schrift und Bild frei zu äußern und zu verbreiten (Artikel 5 Abs. 1 Satz 1 erster Halbsatz), das Grundrecht der Versammlungsfreiheit (Artikel 8) und das Petitionsrecht (Artikel 17), soweit es das Recht gewährt, Bitten oder Beschwerden in Gemeinschaft mit anderen vorzubringen, eingeschränkt werden.",
      [E("qualifiziert", "GG-5-1-1", "(Artikel 5 Abs. 1 Satz 1 erster Halbsatz)"),
       E("qualifiziert", "GG-8-1", "das Grundrecht der Versammlungsfreiheit (Artikel 8)"),
       E("qualifiziert", "GG-17", "das Petitionsrecht (Artikel 17), soweit es das Recht gewährt, Bitten oder Beschwerden in Gemeinschaft mit anderen vorzubringen, eingeschränkt werden")]),
    R("GG-17a-2", A("17a", "abs:2"), "limitation", LEG,
      "Statutes serving defence, including the protection of the civilian population, may provide for restriction of freedom of movement (Art. 11) and of the inviolability of the home (Art. 13).",
      ["the statute serves defence or the protection of the civilian population"],
      "These two rights may be restricted for defence purposes.",
      "Gesetze, die der Verteidigung einschließlich des Schutzes der Zivilbevölkerung dienen, können bestimmen, daß die Grundrechte der Freizügigkeit (Artikel 11) und der Unverletzlichkeit der Wohnung (Artikel 13) eingeschränkt werden.",
      [E("qualifiziert", "GG-11-1", "die Grundrechte der Freizügigkeit (Artikel 11)"),
       E("qualifiziert", "GG-13-1", "der Unverletzlichkeit der Wohnung (Artikel 13)")]),

    # ---------------------------------------------------------------- Art 18
    R("GG-18-1", A("18", "", "1"), "sanction", "any holder of the listed rights",
      "Whoever abuses freedom of expression, in particular freedom of the press (Art. 5 Abs. 1), freedom of teaching (Art. 5 Abs. 3), freedom of assembly (Art. 8), freedom of association (Art. 9), privacy of correspondence, posts and telecommunications (Art. 10), property (Art. 14) or the right of asylum (Art. 16a) in order to combat the free democratic basic order forfeits these basic rights.",
      ["abuse of one of the listed rights", "in order to combat the free democratic basic order", "a forfeiture declared by the Federal Constitutional Court (Satz 2)"],
      "Forfeiture of the abused basic rights.",
      "Wer die Freiheit der Meinungsäußerung, insbesondere die Pressefreiheit (Artikel 5 Abs. 1), die Lehrfreiheit (Artikel 5 Abs. 3), die Versammlungsfreiheit (Artikel 8), die Vereinigungsfreiheit (Artikel 9), das Brief-, Post- und Fernmeldegeheimnis (Artikel 10), das Eigentum (Artikel 14) oder das Asylrecht (Artikel 16a) zum Kampfe gegen die freiheitliche demokratische Grundordnung mißbraucht, verwirkt diese Grundrechte.",
      [E("verwirkung", "GG-5-1-1", "Wer die Freiheit der Meinungsäußerung"),
       E("verwirkung", "GG-5-1-2", "die Pressefreiheit (Artikel 5 Abs. 1)"),
       E("verwirkung", "GG-5-3-1", "die Lehrfreiheit (Artikel 5 Abs. 3)"),
       E("verwirkung", "GG-8-1", "die Versammlungsfreiheit (Artikel 8)"),
       E("verwirkung", "GG-9-1", "die Vereinigungsfreiheit (Artikel 9)",
         note="Art. 9 is cited whole; the edge goes to Abs. 1 (Vereinigungsfreiheit). Whether Abs. 3 (coalition) is included is not settled by the text."),
       E("verwirkung", "GG-10-1", "das Brief-, Post- und Fernmeldegeheimnis (Artikel 10)"),
       E("verwirkung", "GG-14-1-1", "das Eigentum (Artikel 14)"),
       E("verwirkung", "GG-16a-1", "das Asylrecht (Artikel 16a)")]),
    R("GG-18-2", A("18", "", "2"), "power", "the Federal Constitutional Court",
      "Forfeiture and its extent are declared by the Federal Constitutional Court.",
      [],
      "Only the Federal Constitutional Court may declare a forfeiture.",
      "Die Verwirkung und ihr Ausmaß werden durch das Bundesverfassungsgericht ausgesprochen.",
      [E("verweis", "GG-18-1", "Die Verwirkung")]),

    # ---------------------------------------------------------------- Art 19
    R("GG-19-1-1", A("19", "abs:1", "1"), "duty", LEGX,
      "Insofar as, under the Basic Law, a basic right may be restricted by or pursuant to a statute, the statute must apply generally and not merely to a single case.",
      ["a basic right may be restricted by or pursuant to a statute under the Basic Law"],
      "Individual-case statutes restricting a basic right are unconstitutional.",
      "Soweit nach diesem Grundgesetz ein Grundrecht durch Gesetz oder auf Grund eines Gesetzes eingeschränkt werden kann, muß das Gesetz allgemein und nicht nur für den Einzelfall gelten.",
      [E("schrankenSchranke", O("every statutory reservation for a basic right in the Basic Law"),
         "Soweit nach diesem Grundgesetz ein Grundrecht durch Gesetz oder auf Grund eines Gesetzes eingeschränkt werden kann")]),
    R("GG-19-1-2", A("19", "abs:1", "2"), "duty", LEGX,
      "In addition, the statute must name the basic right and the Article affected (Zitiergebot).",
      ["the statute restricts a basic right under Satz 1"],
      "A restricting statute that does not cite the right and the Article is unconstitutional.",
      "Außerdem muß das Gesetz das Grundrecht unter Angabe des Artikels nennen.",
      [E("schrankenSchranke", O("every statutory reservation for a basic right in the Basic Law"),
         "Außerdem muß das Gesetz das Grundrecht unter Angabe des Artikels nennen"),
       E("verweis", "GG-19-1-1", "Außerdem muß das Gesetz")]),
    R("GG-19-2", A("19", "abs:2"), "prohibition", STATE,
      "In no case may the essence of a basic right be affected.",
      [],
      "A restriction that touches the essential content of a basic right is unconstitutional.",
      "In keinem Falle darf ein Grundrecht in seinem Wesensgehalt angetastet werden.",
      [E("schrankenSchranke", O("every limitation of a basic right"), "In keinem Falle")]),
    R("GG-19-3", A("19", "abs:3"), "definition", STATE,
      "The basic rights also apply to domestic legal persons to the extent that the nature of such rights permits.",
      ["the legal person is domestic", "the right is by its nature applicable to it"],
      "Such legal persons are holders of the basic right.",
      "Die Grundrechte gelten auch für inländische juristische Personen, soweit sie ihrem Wesen nach auf diese anwendbar sind.",
      [E("entsprechend", O("the basic rights (Art. 1 to 19 GG)"), "Die Grundrechte gelten auch für inländische juristische Personen",
         note="Fix cycle 3: extends the basic rights to domestic legal persons (missing in the first pass).")]),
    R("GG-19-4-1", A("19", "abs:4", "1"), "right", "the state (courts)",
      "Anyone whose rights are violated by public authority has recourse to the courts.",
      ["a right of the person is violated", "by public authority"],
      "Access to effective judicial protection.",
      "Wird jemand durch die öffentliche Gewalt in seinen Rechten verletzt, so steht ihm der Rechtsweg offen."),
    R("GG-19-4-2", A("19", "abs:4", "2"), "procedural", "the courts",
      "If no other jurisdiction has been established, recourse is to the ordinary courts.",
      ["no other jurisdiction is established"],
      "The ordinary courts have residual jurisdiction.",
      "Soweit eine andere Zuständigkeit nicht begründet ist, ist der ordentliche Rechtsweg gegeben.",
      [E("verweis", "GG-19-4-1", "der ordentliche Rechtsweg", explicit=False)]),
    R("GG-19-4-3", A("19", "abs:4", "3"), "saving", "the state",
      "Art. 10 Abs. 2 Satz 2 is not affected.",
      [],
      "The exclusion of recourse to the courts permitted by Art. 10 Abs. 2 Satz 2 stands despite Satz 1.",
      "Artikel 10 Abs. 2 Satz 2 bleibt unberührt.",
      [E("unbeschadet", "GG-10-2-2", "Artikel 10 Abs. 2 Satz 2 bleibt unberührt")]),

    # ---------------------------------------------------------------- Art 20
    R("GG-20-1", A("20", "abs:1"), "principle", STATE,
      "The Federal Republic of Germany is a democratic and social federal state.",
      [],
      "States the democratic, social and federal principles.",
      "Die Bundesrepublik Deutschland ist ein demokratischer und sozialer Bundesstaat."),
    R("GG-20-2", A("20", "abs:2", "1-2"), "principle", STATE,
      "All state authority is derived from the people. It is exercised by the people through elections and other votes and through specific legislative, executive and judicial bodies.",
      [],
      "Popular sovereignty and the separation of powers.",
      "Alle Staatsgewalt geht vom Volke aus. Sie wird vom Volke in Wahlen und Abstimmungen und durch besondere Organe der Gesetzgebung, der vollziehenden Gewalt und der Rechtsprechung ausgeübt."),
    R("GG-20-3", A("20", "abs:3"), "duty", STATE,
      "The legislature is bound by the constitutional order, the executive and the judiciary by law and justice.",
      [],
      "Rule of law: precedence of the constitution and of statute.",
      "Die Gesetzgebung ist an die verfassungsmäßige Ordnung, die vollziehende Gewalt und die Rechtsprechung sind an Gesetz und Recht gebunden."),
    R("GG-20-4", A("20", "abs:4"), "right", "anyone who undertakes to abolish the order",
      "All Germans have the right to resist anyone who seeks to abolish this constitutional order, if no other remedy is available.",
      ["holder: Germans", "someone undertakes to abolish the order of Art. 20", "no other remedy is possible"],
      "Resistance is lawful.",
      "Gegen jeden, der es unternimmt, diese Ordnung zu beseitigen, haben alle Deutschen das Recht zum Widerstand, wenn andere Abhilfe nicht möglich ist.",
      [E("verweis", "GG-20-1", "diese Ordnung"),
       E("verweis", "GG-20-2", "diese Ordnung"),
       E("verweis", "GG-20-3", "diese Ordnung")]),

    # ---------------------------------------------------------------- Art 79 (3)
    R("GG-79-3", A("79", "abs:3"), "prohibition", "the legislature amending the constitution",
      "Amendments to the Basic Law affecting the division of the Federation into Länder, their participation in principle in legislation, or the principles laid down in Art. 1 and 20 are inadmissible.",
      ["the amendment affects the division into Länder, or", "the participation in principle of the Länder in legislation, or", "the principles laid down in Art. 1 and 20"],
      "Such an amendment is void (entrenchment clause).",
      "Eine Änderung dieses Grundgesetzes, durch welche die Gliederung des Bundes in Länder, die grundsätzliche Mitwirkung der Länder bei der Gesetzgebung oder die in den Artikeln 1 und 20 niedergelegten Grundsätze berührt werden, ist unzulässig.",
      [E("ewigkeit", "GG-1-1-1", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", "GG-1-1-2", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", "GG-1-2", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", "GG-1-3", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", "GG-20-1", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", "GG-20-2", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", "GG-20-3", "die in den Artikeln 1 und 20 niedergelegten Grundsätze"),
       E("ewigkeit", O("the division of the Federation into Länder and their participation in principle in legislation"),
         "die Gliederung des Bundes in Länder, die grundsätzliche Mitwirkung der Länder bei der Gesetzgebung")],
      note="No edge to Art. 20 Abs. 4: it was added by amendment in 1968 and states a right, not a 'Grundsatz'; the prevailing view excludes it. The words alone are ambiguous; this is an encoding choice."),

    # ---------------------------------------------------------------- Art 80 (1)
    R("GG-80-1-1", A("80", "abs:1", "1"), "power", LEG,
      "The Federal Government, a Federal Minister or the Land governments may be authorised by statute to issue statutory instruments.",
      ["the authorisation is by statute", "the delegate is the Federal Government, a Federal Minister or a Land government"],
      "The named executive bodies may issue statutory instruments within the authorisation.",
      "Durch Gesetz können die Bundesregierung, ein Bundesminister oder die Landesregierungen ermächtigt werden, Rechtsverordnungen zu erlassen."),
    R("GG-80-1-2", A("80", "abs:1", "2"), "duty", LEG,
      "The content, purpose and scope of the authority conferred must be specified in the statute.",
      [],
      "An authorisation lacking such specification is unconstitutional (and instruments under it are void).",
      "Dabei müssen Inhalt, Zweck und Ausmaß der erteilten Ermächtigung im Gesetze bestimmt werden.",
      [E("beschraenkt", "GG-80-1-1", "der erteilten Ermächtigung")]),
    R("GG-80-1-3", A("80", "abs:1", "3"), "duty", "the issuer of a statutory instrument",
      "Each statutory instrument must state its legal basis.",
      [],
      "An instrument that does not cite its enabling provision is void (citation requirement).",
      "Die Rechtsgrundlage ist in der Verordnung anzugeben.",
      [E("verweis", "GG-80-1-1", "in der Verordnung", explicit=False)]),
    R("GG-80-1-4", A("80", "abs:1", "4"), "procedural", "the delegate",
      "If a statute provides that an authority to issue instruments may be further delegated, the further delegation requires a statutory instrument.",
      ["a statute provides that the authorisation may be delegated further"],
      "The sub-delegation must be made by statutory instrument.",
      "Ist durch Gesetz vorgesehen, daß eine Ermächtigung weiter übertragen werden kann, so bedarf es zur Übertragung der Ermächtigung einer Rechtsverordnung.",
      [E("verweis", "GG-80-1-1", "eine Ermächtigung", explicit=False)]),

    # ---------------------------------------------------------------- Art 94 (1) Nr. 4a
    R("GG-94-1-4a", A("94", "abs:1/nr:4a"), "power", "the Federal Constitutional Court",
      "The Federal Constitutional Court rules on constitutional complaints, which may be filed by any person alleging that public authority has violated one of their basic rights or one of their rights under Art. 20 Abs. 4, 33, 38, 101, 103 or 104.",
      ["complainant: anyone", "allegation of a violation by public authority", "of a basic right, or of a right under Art. 20 Abs. 4, 33, 38, 101, 103 or 104"],
      "Jurisdiction of the Court over constitutional complaints (and the corresponding procedural right of everyone).",
      "über Verfassungsbeschwerden, die von jedermann mit der Behauptung erhoben werden können, durch die öffentliche Gewalt in einem seiner Grundrechte oder in einem seiner in Artikel 20 Absatz 4, 33, 38, 101, 103 und 104 enthaltenen Rechte verletzt zu sein",
      [E("verweis", O("the basic rights (Art. 1 to 19 GG)"), "in einem seiner Grundrechte"),
       E("verweis", "GG-20-4", "Artikel 20 Absatz 4"),
       E("verweis", P(G, "art", "33"), "in Artikel 20 Absatz 4, 33, 38, 101, 103 und 104 enthaltenen Rechte"),
       E("verweis", P(G, "art", "38"), "in Artikel 20 Absatz 4, 33, 38, 101, 103 und 104 enthaltenen Rechte"),
       E("verweis", P(G, "art", "101"), "in Artikel 20 Absatz 4, 33, 38, 101, 103 und 104 enthaltenen Rechte"),
       E("verweis", P(G, "art", "103"), "in Artikel 20 Absatz 4, 33, 38, 101, 103 und 104 enthaltenen Rechte"),
       E("verweis", P(G, "art", "104"), "in Artikel 20 Absatz 4, 33, 38, 101, 103 und 104 enthaltenen Rechte")],
      note="The brief named Art. 93 Abs. 1 Nr. 4a; the consolidated text has the catalogue in Art. 94 Abs. 1."),
]

# Units outside the encoded rules whose layer-1 facts the Lean file
# also needs (edge targets, and the negative structural theorem).
EXTRA_UNITS = [("art", "33"), ("art", "35"), ("art", "38"), ("art", "80a"),
               ("art", "87a"), ("art", "91"), ("art", "93"), ("art", "101"),
               ("art", "103"), ("art", "104")]

COMBOS = r'''
/-! ## Combination theorems over the encoding

Facts about the encoded rules and their edges, proved by evaluation.
They hold of the encoding; whether the encoding is faithful is what the
second reading (results/rules-second-reading.json) measures. -/

/-- The rights encoded from the Grundrechte section (Art. 1 to 19).
    The count depends on the granularity of the rules and on choices
    stated in the rule notes: Art. 1 Abs. 1 counted as a Grundrecht
    (BVerfG; part of the literature disagrees); Art. 6 Abs. 5 encoded as
    a duty of the legislature, although the BVerfG also reads it as a
    special equality right (BVerfGE 25, 167); Art. 7 Abs. 3 S. 3 and
    Art. 12 Abs. 3 counted as rights of their own. -/
def grundrechte : List String := rightsUnder facts rules "I. Die Grundrechte"

theorem grundrechte_eq : grundrechte =
    ["GG-1-1-1", "GG-2-1", "GG-2-2-1", "GG-2-2-2", "GG-3-1", "GG-3-2-1", "GG-3-3-1",
     "GG-3-3-2", "GG-4-1", "GG-4-2", "GG-4-3-1", "GG-5-1-1", "GG-5-1-2", "GG-5-3-1",
     "GG-6-1", "GG-6-2-1", "GG-6-4", "GG-7-2", "GG-7-3-3", "GG-7-4-1", "GG-8-1",
     "GG-9-1", "GG-9-3-1", "GG-10-1", "GG-11-1", "GG-12-1-1", "GG-12-2", "GG-12-3",
     "GG-13-1", "GG-14-1-1", "GG-16-1-1", "GG-16-2-1", "GG-16a-1", "GG-17",
     "GG-19-4-1"] := by decide +kernel

/-- Rights with a statutory reservation (simple or qualified) somewhere
    in the encoding, including reservations in other Articles (Art. 12a,
    15, 17a). Positions taken (fix cycle 3, after the independent reader):
    - Art. 2 Abs. 1 is listed, following the prevailing reading of
      "verfassungsmäßige Ordnung" as every constitutional statute
      (BVerfGE 6, 32, Elfes); on the text-literal reading it would be
      vorbehaltlos.
    - Art. 6 Abs. 1 is not listed (usual classification: vorbehaltlos;
      Art. 6 Abs. 3 is the reservation of the parental right).
    - Art. 16 Abs. 1 S. 1 is not listed: the ban on deprivation is
      absolute; Satz 2 reserves only loss (BVerfGE 116, 24).
    - Art. 16a Abs. 1 is listed because Abs. 3 calls for a statute; most
      authors read Abs. 2 to 5 as constitutional limits of a right
      without reservation.
    - Art. 7 Abs. 4 S. 1 is listed (approval requirement and "unterstehen
      den Landesgesetzen"); defensible, not settled.
    - Art. 12 Abs. 1 follows the BVerfG's single-right reading. -/
theorem with_statutory_reservation :
    withStatutoryReservation rules grundrechte =
    ["GG-2-1", "GG-2-2-1", "GG-2-2-2", "GG-5-1-1", "GG-5-1-2", "GG-6-2-1", "GG-7-4-1",
     "GG-8-1", "GG-10-1", "GG-11-1", "GG-12-1-1", "GG-13-1", "GG-14-1-1",
     "GG-16-2-1", "GG-16a-1", "GG-17"] := by decide +kernel

/-- "Vorbehaltlos" rights: no statutory reservation anywhere in the
    encoding. Positions: Art. 4 Abs. 1 and 2 follow the BVerfG (Art. 136
    Abs. 1 WRV is not read as a reservation; disputed by part of the
    literature and the BVerwG); Art. 5 Abs. 3 is settled (Mephisto);
    Art. 6 Abs. 1 and Art. 16 Abs. 1 S. 1 as stated above. The equality
    rights of Art. 3 fit neither class well and appear here only because
    no statute may limit them. -/
theorem without_statutory_reservation :
    withoutStatutoryReservation rules grundrechte =
    ["GG-1-1-1", "GG-3-1", "GG-3-2-1", "GG-3-3-1", "GG-3-3-2", "GG-4-1",
     "GG-4-2", "GG-4-3-1", "GG-5-3-1", "GG-6-1", "GG-6-4", "GG-7-2", "GG-7-3-3", "GG-9-1",
     "GG-9-3-1", "GG-12-2", "GG-12-3", "GG-16-1-1", "GG-19-4-1"] := by decide +kernel

/-- Of the vorbehaltlos rights, those that the constitution limits or
    derogates from directly: Art. 5 Abs. 3 (Treueklausel, forfeiture),
    Art. 9 Abs. 1 (ban of Art. 9 Abs. 2, forfeiture), Art. 12 Abs. 2 (its
    own exception, and Art. 12a Abs. 1), Art. 12 Abs. 3 (its own
    exception, split out in fix cycle 3), Art. 19 Abs. 4 S. 1 (displaced
    by Art. 10 Abs. 2 S. 2, counted since fix cycle 3). Art. 2 Abs. 1 left
    this list when its "verfassungsmäßige Ordnung" limb was classed as a
    statutory reservation. -/
theorem constitutionally_limited_only :
    constitutionallyLimitedOnly rules grundrechte =
    ["GG-5-3-1", "GG-9-1", "GG-12-2", "GG-12-3", "GG-19-4-1"] := by decide +kernel

/-- The petition right (Art. 17) has no reservation in its own Article;
    its only statutory limit is Art. 17a Abs. 1. -/
theorem petition_limited_only_by_17a :
    statutoryLimitsOf rules "GG-17" = ["GG-17a-1"] := by decide +kernel

/-- Freedom of assembly: limited in its own Article (Abs. 2, open air)
    and by Art. 17a Abs. 1 (members of the forces). -/
theorem assembly_limits :
    statutoryLimitsOf rules "GG-8-1" = ["GG-8-2", "GG-17a-1"] := by decide +kernel

/-- Art. 79 Abs. 3 protects exactly the rules encoded from Art. 1 and
    Art. 20 Abs. 1 to 3, and no right of Art. 2 to 19. -/
theorem eternity_targets :
    targetsOf rules "GG-79-3" .ewigkeit =
    ["GG-1-1-1", "GG-1-1-2", "GG-1-2", "GG-1-3", "GG-20-1", "GG-20-2", "GG-20-3"] := by
  decide +kernel

theorem eternity_covers_art1 :
    (rules.filter (fun r => r.src.label == "1")).all
      (fun r => edgeExists rules "GG-79-3" r.id .ewigkeit) = true := by decide +kernel

/-- Direct textual targets only. In law Art. 79 Abs. 3 also protects the
    human-dignity core of the other Grundrechte through Art. 1 Abs. 1 and
    3 (BVerfGE 109, 279 tested Art. 13 Abs. 3 against it); the claim is
    not that no other Grundrecht is entrenched. -/
theorem eternity_not_on_other_grundrechte :
    (grundrechte.filter (fun t => edgeExists rules "GG-79-3" t .ewigkeit)) = ["GG-1-1-1"] := by
  decide +kernel

/-- Art. 19 Abs. 4 Satz 3 saves Art. 10 Abs. 2 Satz 2, and Art. 10 Abs. 2
    Satz 2 is the provision that displaces recourse to the courts under
    Art. 19 Abs. 4 Satz 1: the two edges close a loop. -/
theorem rechtsweg_loop :
    edgeExists rules "GG-19-4-3" "GG-10-2-2" .unbeschadet = true ∧
    edgeExists rules "GG-10-2-2" "GG-19-4-1" .abweichend = true := by decide +kernel

/-- Art. 18: the rules carrying the forfeitable rights, all encoded
    rights of section I. The targets are coarser than the rights: GG-5-3-1
    also covers art, science and research (only Lehrfreiheit is listed),
    GG-14-1-1 also the right of inheritance, GG-5-1-1 also the freedom of
    information; whether Art. 9 Abs. 3 is included is open. -/
theorem forfeitable :
    targetsOf rules "GG-18-1" .verwirkung =
    ["GG-5-1-1", "GG-5-1-2", "GG-5-3-1", "GG-8-1", "GG-9-1", "GG-10-1", "GG-14-1-1",
     "GG-16a-1"] := by decide +kernel

theorem forfeitable_are_grundrechte :
    (targetsOf rules "GG-18-1" .verwirkung).all (fun t => grundrechte.contains t) = true := by
  decide +kernel

/-- The constitutional complaint (Art. 94 Abs. 1 Nr. 4a) reaches the
    right of resistance of Art. 20 Abs. 4, which is not in section I. -/
theorem complaint_reaches_resistance :
    edgeExists rules "GG-94-1-4a" "GG-20-4" .verweis = true ∧
    grundrechte.contains "GG-20-4" = false ∧
    kindOf rules "GG-20-4" = some .right := by decide +kernel

/-- The catalogue moved: Art. 94 has Abs. 1 Nr. 4a, Art. 93 has no
    Nr. 4a under Abs. 1 (layer-1 facts). -/
theorem complaint_in_art94_not_93 :
    provExists facts "gg" .art "94" "abs:1/nr:4a" = true ∧
    provExists facts "gg" .art "93" "abs:1/nr:4a" = false := by decide +kernel

/-- The rules that carry a limit on limitations: the Zensurverbot (on
    Art. 5 Abs. 2), Art. 12a Abs. 2 S. 2 and 3 (on the alternative-service
    power), the Junktimklausel of Art. 14 Abs. 3 S. 2, the rule-of-law
    clause of Art. 16 Abs. 2 S. 2 (the last three added in fix cycle 3),
    and Art. 19 Abs. 1 and 2, which are aimed at all reservations, not at
    one provision. -/
theorem schranken_schranken_general :
    (rules.filter (fun r => r.edges.any (fun e => e.rel == .schrankenSchranke))).map (·.id) =
    ["GG-5-1-3", "GG-12a-2-2", "GG-12a-2-3", "GG-14-3-1", "GG-16-2-2", "GG-19-1-1",
     "GG-19-1-2", "GG-19-2"] := by decide +kernel
'''
