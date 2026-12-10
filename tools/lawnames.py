#!/usr/bin/env python3
"""Law-name table: which federal law does a name or abbreviation mean?

Input:  $DELAW_DATA/model/index.json  (tools/parse_gii.py)
Output: $DELAW_DATA/refs/laws-names.json  (when run as a script)

The table is generated from the index: for every law its jurabk,
amtabk, title (<langue>) and kurztitel (<kurzue>), plus forms
generated from them:

- abbreviations: jurabk, amtabk, jurabk without a trailing year or
  number ("AO 1977" -> "AO", "UStG 1980" -> "UStG"), Roman/Arabic
  variants for the Sozialgesetzbuch books ("SGB V" = "SGB 5");
- names: nominative and genitive of title and kurztitel ("des
  Einkommensteuergesetzes", "der Abgabenordnung", "des Bürgerlichen
  Gesetzbuchs", "des Fünften Buches Sozialgesetzbuch"), with and
  without a parenthesised tail, and the head noun alone when that
  noun is a compound that names exactly one law ("des
  Grundgesetzes").

A key that names several laws is kept with every candidate; the
caller treats it as ambiguous. Names are matched case-insensitively
after folding ß to ss and normalising hyphens and spaces.

Also here: hand-made lists of names that are *not* in the index on
purpose (repealed federal laws, EU acts, treaties) so a citation of
them is classified instead of reported as an unknown law. These
lists are a classification aid, not a resolver; they are reported
in the coverage block.
"""
import json
import os
import re
import sys

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII",
         8: "VIII", 9: "IX", 10: "X", 11: "XI", 12: "XII", 13: "XIII",
         14: "XIV"}
ORD_NOM = {1: "Erstes", 2: "Zweites", 3: "Drittes", 4: "Viertes",
           5: "Fünftes", 6: "Sechstes", 7: "Siebtes", 8: "Achtes",
           9: "Neuntes", 10: "Zehntes", 11: "Elftes", 12: "Zwölftes",
           13: "Dreizehntes", 14: "Vierzehntes"}

# Head nouns too generic to stand alone as a law name.
GENERIC_HEADS = {
    "gesetz", "verordnung", "rechtsverordnung", "ordnung", "bekanntmachung",
    "anordnung", "erlass", "vertrag", "abkommen", "übereinkommen",
    "satzung", "durchführungsverordnung", "verwaltungsvorschrift",
    "allgemeine", "richtlinie", "beschluss", "statut", "protokoll",
    "vereinbarung", "regelung", "bestimmungen", "gesetzbuch", "buch",
    "änderungsgesetz", "änderungsverordnung", "einführungsgesetz",
    "ausführungsgesetz", "staatsvertrag", "zusatzabkommen", "notenwechsel",
    "verwaltungsabkommen", "zustimmungsgesetz", "vertragsgesetz",
    "ausbildungsverordnung", "prüfungsordnung", "gebührenordnung",
    "kostenverordnung", "zuständigkeitsverordnung", "dienstanweisung",
}

FEMININE_END = ("ung", "ion", "heit", "keit", "schaft", "tät", "ie", "e",
                "ur", "ik", "ei", "nz", "anz", "enz", "akte", "charta")


def fold(s):
    """Matching key: lower case, ß->ss, one space, unified dashes."""
    s = s.replace("ß", "ss").replace("ẞ", "ss")
    s = re.sub(r"[‐-―−]", "-", s)
    s = s.replace("„", '"').replace("“", '"').replace("”", '"')
    s = re.sub(r"(?<=\w)-(?=\w)", "", s)          # Erneuerbare-Energien-Gesetz
    s = re.sub(r"([fmnlt])\1\1", r"\1\1", s)       # Schifffahrt = Schiffahrt
    s = re.sub(r"(?i)gesetzesbuch", "gesetzbuch", s)  # "Gesetzesbuchs" (SprAuG § 28)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def genitive_noun(w):
    """Genitive singular forms of a German head noun (best effort)."""
    lw = w.lower()
    if lw.endswith(FEMININE_END) and not lw.endswith(("gesetz", "buch")):
        return [w]
    if lw.endswith(("en", "el", "er")):          # Abkommen, Statut? no
        return [w + "s"]
    if lw.endswith(("s", "ß", "x", "z")):
        return [w + "es"]
    return [w + "es", w + "s"]


def is_feminine(w):
    lw = w.lower()
    return lw.endswith(FEMININE_END) and not lw.endswith(("gesetz", "buch"))


def inflect_adj(w):
    """Strong nominative adjective/ordinal -> weak genitive."""
    for suf in ("es", "er", "e"):
        if w.endswith(suf) and len(w) > len(suf) + 2:
            return w[: -len(suf)] + "en"
    return w


def genitive_phrase(name):
    """'Bürgerliches Gesetzbuch' -> ['Bürgerlichen Gesetzbuchs', ...].
    'Gesetz über die X' -> ['Gesetzes über die X'].
    Returns (forms, article) where article is 'des' or 'der'."""
    words = name.split(" ")
    # find the head noun: first capitalised word that is not an
    # adjective/ordinal directly followed by another capitalised word;
    # "Sanierungs- und Abwicklungsgesetz": the head is after "und"
    i = 0
    adjs = []
    pre = []
    while i < len(words) - 2 and words[i].endswith("-") and words[i + 1] in ("und", "oder"):
        pre += words[i:i + 2]
        i += 2
    if (len(words) > 1 and all(w[:1].isupper() or w[:1].isdigit() for w in words)
            and re.search(r"(gesetz|gesetzbuch|ordnung|verordnung|vertrag|abkommen)$",
                          words[-1].lower())):
        # "Artikel 115-Gesetz", "Deutsches Richtergesetz": head is the last word
        mods = [inflect_adj(w) if re.search(r"(es|er|e)$", w) and not w[:1].isdigit()
                else w for w in words[:-1]]
        out = [" ".join(mods + [g]) for g in genitive_noun(words[-1])]
        out += [" ".join(words[:-1] + [g]) for g in genitive_noun(words[-1])]
        return list(dict.fromkeys(out)), ("der" if is_feminine(words[-1]) else "des")
    while i < len(words) - 1:
        w = words[i]
        nxt = words[i + 1]
        if (w[:1].isupper() and re.search(r"(es|er|e)$", w)
                and nxt[:1].isupper() and not re.search(
                    r"(gesetz|buch|ordnung|verordnung|abkommen|vertrag)$",
                    w.lower())):
            adjs.append(w)
            i += 1
            continue
        break
    head = words[i]
    rest = words[i + 1:]
    fem = is_feminine(head)
    out = []
    if "/" in head:                                  # Freizügigkeitsgesetz/EU
        h1, h2 = head.split("/", 1)
        gens = [g + "/" + h2 for g in genitive_noun(h1)]
    else:
        gens = genitive_noun(head)
    for g in gens:
        for adj_inflected in ({tuple(inflect_adj(a) for a in adjs), tuple(adjs)}
                              if adjs else {()}):
            out.append(" ".join(pre + list(adj_inflected) + [g] + rest))
    return out, ("der" if fem else "des")


def strip_tail(t):
    """Remove a parenthesised tail and trailing designations from a title.
    'Sozialgesetzbuch (SGB) Fünftes Buch (V) - Gesetzliche ...' kept for
    SGB special handling; here: 'X (Abk)' -> 'X'."""
    t = re.sub(r"\s*\((?:[^()]|\([^()]*\))*\)\s*$", "", t).strip()
    return t


def sgb_book(jurabk):
    m = re.match(r"^SGB\s+(\d+|[IVX]+)(?:\s+\d{4})?$", jurabk or "")
    if not m:
        return None
    v = m.group(1)
    if v.isdigit():
        return int(v)
    inv = {r: n for n, r in ROMAN.items()}
    return inv.get(v)


def name_forms(law):
    """All (form, kind) pairs naming this law; kind is 'abbr' or 'name'."""
    out = []
    jur = (law.get("jurabk") or "").strip()
    amt = (law.get("amtabk") or "").strip()
    for a in {jur, amt}:
        if not a:
            continue
        out.append((a, "abbr"))
        m = re.match(r"^(.*\S)\s+(\d{4}|\d{1,3})$", a)
        if m and not a.startswith("SGB"):
            out.append((m.group(1), "abbr-noyear"))
    # "Einführungsgesetz zum X": juris writes "XEG", the text "EGX"
    title = law.get("title") or ""
    for a in {jur, amt}:
        m = re.match(r"^(.+?)EG(\s+\d{4})?$", a or "")
        if m and title.startswith("Einführungsgesetz"):
            out.append(("EG" + m.group(1), "abbr"))
    book = sgb_book(jur) or sgb_book(amt)
    if book:
        out += [(f"SGB {ROMAN[book]}", "abbr"), (f"SGB {book}", "abbr")]
        ordn = ORD_NOM[book]
        gen = inflect_adj(ordn)
        out += [(f"{ordn} Buch Sozialgesetzbuch", "name"),
                (f"{gen} Buches Sozialgesetzbuch", "name"),
                (f"{gen} Buchs Sozialgesetzbuch", "name"),
                (f"{gen} Buches des Sozialgesetzbuchs", "name"),
                (f"{gen} Buches des Sozialgesetzbuches", "name"),
                (f"Sozialgesetzbuch {ordn} Buch", "name"),
                (f"Sozialgesetzbuch {ordn} Buch ({ROMAN[book]})", "name"),
                (f"Sozialgesetzbuchs {ordn} Buch", "name"),
                (f"Sozialgesetzbuches {ordn} Buch", "name"),
                (f"Sozialgesetzbuch - {ordn} Buch", "name"),
                (f"{ordn} Buch des Sozialgesetzbuchs", "name"),
                (f"{ordn} Buch des Sozialgesetzbuches", "name"),
                # inside social law: "§ 220 des Sechsten Buches"
                (f"{gen} Buches", "name"),
                (f"{gen} Buchs", "name"),
                (f"{ordn} Buch", "name"),
                (f"{gen} Buch Sozialgesetzbuch", "name"),   # zum Sechsten Buch ...
                (f"{gen} Buch des Sozialgesetzbuches", "name"),
                (f"{gen} Buch des Sozialgesetzbuchs", "name")]
        return out
    names = []
    for t in (law.get("title"), law.get("kurztitel")):
        if not t:
            continue
        t = re.sub(r"\s+", " ", t).strip().rstrip(".")
        names.append(t)
        st = strip_tail(t)
        if st and st != t:
            names.append(st)
        # "Kurztitel - Abk" forms are rare; "(Kurztitel - Abk)" tails
        m = re.search(r"\(([^()]{3,80})\)\s*$", t)
        if m:
            inner = m.group(1)
            inner = re.split(r"\s+[-–]\s+", inner)[0]
            # "(Vereinsgesetz)" at the end of "Verordnung zur Durchführung des
            # Gesetzes ... (Vereinsgesetz)" names the other law: keep the
            # tail only when its kind matches the title's own head noun
            head = re.match(r"(?:\S+(?:es|er|e)\s+)*(\S+)", t).group(1).lower()
            kinds = (("gesetz", "gesetz"), ("verordnung", "verordnung"),
                     ("ordnung", "ordnung"), ("abkommen", "abkommen"),
                     ("vertrag", "vertrag"), ("übereinkommen", "übereinkommen"))
            ok = any(head.endswith(h) and inner.lower().endswith(i) for h, i in kinds)
            if ok and re.search(r"(gesetz|ordnung|verordnung|buch|vertrag|abkommen)$",
                                inner.lower()):
                names.append(inner)
            elif re.match(r"(Verordnung|Gesetz)\s", inner) and head.endswith(
                    inner.split(" ")[0].lower()):
                # "Achtunddreißigste Verordnung zur Durchführung ...
                # (Verordnung zur Festlegung weiterer Bestimmungen ...)"
                names.append(inner)
    for n in dict.fromkeys(names):
        out.append((n, "name"))
        forms, _art = genitive_phrase(n)
        for g in forms:
            out.append((g, "name"))
        d = dative_phrase(n)
        if d != n:
            out.append((d, "name"))
    return out


def dative_phrase(name):
    """'Bürgerliches Gesetzbuch' -> 'Bürgerlichen Gesetzbuch' (after
    'zum'/'im'); the noun itself is unchanged in the dative."""
    words = name.split(" ")
    i = 0
    while (i < len(words) - 1 and words[i][:1].isupper()
           and re.search(r"(es|er|e)$", words[i]) and words[i + 1][:1].isupper()
           and not re.search(r"(gesetz|buch|ordnung|verordnung|abkommen|vertrag)$",
                             words[i].lower())):
        words[i] = inflect_adj(words[i])
        i += 1
    return " ".join(words)


def head_only_forms(law):
    """Head noun phrase of a title when it is specific ('Grundgesetz für
    die Bundesrepublik Deutschland' -> 'Grundgesetz', 'Grundgesetzes')."""
    out = []
    for t in (law.get("title"), law.get("kurztitel")):
        if not t:
            continue
        words = strip_tail(t).split(" ")
        if len(words) < 2:
            continue
        # adjectives + head
        k = 0
        while k < len(words) - 1 and words[k][:1].isupper() and re.search(
                r"(es|er|e)$", words[k]) and words[k + 1][:1].isupper():
            k += 1
        head = words[k]
        if not head[:1].isupper() or head.lower() in GENERIC_HEADS:
            continue
        if not re.search(r"(gesetz|gesetzbuch|ordnung|vertrag|abkommen)$",
                         head.lower()):
            continue
        phrase = " ".join(words[: k + 1])
        if phrase == t:
            continue
        out.append(phrase)
        forms, _ = genitive_phrase(phrase)
        out += forms
    return out


# --- names that are deliberately not resolved -----------------------------

# Repealed federal (or Reich) laws still cited in force text.
# (abbreviation, nominative name); genitive generated.
REPEALED_LAWS = [
    ("AFG", "Arbeitsförderungsgesetz"),
    ("BSHG", "Bundessozialhilfegesetz"),
    ("AVG", "Angestelltenversicherungsgesetz"),
    ("RKG", "Reichsknappschaftsgesetz"),
    ("KO", "Konkursordnung"),
    ("VglO", "Vergleichsordnung"),
    ("GesO", "Gesamtvollstreckungsordnung"),
    ("BRAGO", "Bundesgebührenordnung für Rechtsanwälte"),
    ("AGBG", "AGB-Gesetz"),
    ("AGBG", "Gesetz zur Regelung des Rechts der Allgemeinen Geschäftsbedingungen"),
    ("VerbrKrG", "Verbraucherkreditgesetz"),
    ("HWiG", "Haustürwiderrufsgesetz"),
    ("FernAbsG", "Fernabsatzgesetz"),
    ("AbzG", "Abzahlungsgesetz"),
    ("TzWrG", "Teilzeit-Wohnrechtegesetz"),
    ("JWG", "Jugendwohlfahrtsgesetz"),
    ("JWG", "Gesetz für Jugendwohlfahrt"),
    ("BSeuchG", "Bundes-Seuchengesetz"),
    ("BSeuchG", "Bundesseuchengesetz"),
    ("GeschlKrG", "Gesetz zur Bekämpfung der Geschlechtskrankheiten"),
    ("SchwbG", "Schwerbehindertengesetz"),
    ("RehaAnglG", "Rehabilitationsangleichungsgesetz"),
    ("BErzGG", "Bundeserziehungsgeldgesetz"),
    ("LMBG", "Lebensmittel- und Bedarfsgegenständegesetz"),
    ("TDG", "Teledienstegesetz"),
    ("TDDSG", "Teledienstedatenschutzgesetz"),
    ("TMG", "Telemediengesetz"),
    ("NetzDG", "Netzwerkdurchsetzungsgesetz"),
    ("TTDSG", "Telekommunikation-Telemedien-Datenschutz-Gesetz"),
    ("GSG", "Gerätesicherheitsgesetz"),
    ("BBauG", "Bundesbaugesetz"),
    ("StBauFG", "Städtebauförderungsgesetz"),
    ("RAO", "Reichsabgabenordnung"),
    ("EheG", "Ehegesetz"),
    ("RuStAG", "Reichs- und Staatsangehörigkeitsgesetz"),
    ("AuslG", "Ausländergesetz"),
    ("AsylVfG", "Asylverfahrensgesetz"),
    ("MHG", "Gesetz zur Regelung der Miethöhe"),
    ("KAGG", "Gesetz über Kapitalanlagegesellschaften"),
    ("AuslInvestmG", "Auslandinvestment-Gesetz"),
    ("InvG", "Investmentgesetz"),
    ("II. WoBauG", "Zweites Wohnungsbaugesetz"),
    ("ZSEG", "Gesetz über die Entschädigung von Zeugen und Sachverständigen"),
    ("EhrRiEG", "Gesetz über die Entschädigung der ehrenamtlichen Richter"),
    ("FGG", "Gesetz über die Angelegenheiten der freiwilligen Gerichtsbarkeit"),
    ("VAHRG", "Gesetz zur Regelung von Härten im Versorgungsausgleich"),
    ("KrPflG", "Krankenpflegegesetz"),
    ("AltPflG", "Altenpflegegesetz"),
    ("BeschFG", "Beschäftigungsförderungsgesetz"),
    ("GSiG", "Grundsicherungsgesetz"),
    ("EnEG", "Energieeinsparungsgesetz"),
    ("EnEV", "Energieeinsparverordnung"),
    ("EEWärmeG", "Erneuerbare-Energien-Wärmegesetz"),
    ("KrW-/AbfG", "Kreislaufwirtschafts- und Abfallgesetz"),
    ("AbfG", "Abfallgesetz"),
    ("SigG", "Signaturgesetz"),
    ("GjS", "Gesetz über die Verbreitung jugendgefährdender Schriften"),
    ("GjSM", "Gesetz über die Verbreitung jugendgefährdender Schriften und Medieninhalte"),
    ("JÖSchG", "Gesetz zum Schutze der Jugend in der Öffentlichkeit"),
    ("RBerG", "Rechtsberatungsgesetz"),
    ("UrhWG", "Urheberrechtswahrnehmungsgesetz"),
    ("WahrnG", "Wahrnehmungsgesetz"),
    ("KostO", "Kostenordnung"),
    ("PostVerfG", "Postverfassungsgesetz"),
    ("FAG", "Gesetz über Fernmeldeanlagen"),
    ("FAG", "Fernmeldeanlagengesetz"),
    ("SachBezV", "Sachbezugsverordnung"),
    ("ArEV", "Arbeitsentgeltverordnung"),
    ("KVStG", "Kapitalverkehrsteuergesetz"),
    ("WechselStG", "Wechselsteuergesetz"),
    ("VerkProspG", "Verkaufsprospektgesetz"),
    ("ZollG", "Zollgesetz"),
    ("OpiumG", "Opiumgesetz"),
    ("SeemG", "Seemannsgesetz"),
    ("BVG", "Bundesversorgungsgesetz"),
    ("WZG", "Warenzeichengesetz"),
    ("TierSG", "Tierseuchengesetz"),
    ("FlHG", "Fleischhygienegesetz"),
    ("GFlHG", "Geflügelfleischhygienegesetz"),
    ("MinöStG", "Mineralölsteuergesetz"),
    ("BDO", "Bundesdisziplinarordnung"),
    ("MStGB", "Militärstrafgesetzbuch"),
    ("StRegG", "Strafregistergesetz"),
    ("VwKostG", "Verwaltungskostengesetz"),
    ("BSHG", "Bundessozialhilfegesetz"),
    ("ArbFG", "Arbeitsförderungsgesetz"),
    ("SchwbG", "Gesetz zur Sicherung der Eingliederung Schwerbehinderter in Arbeit, Beruf und Gesellschaft"),
    ("GüKG 1952", "Güterkraftverkehrsgesetz 1952"),
]

# Head noun phrases of an indexed title that, cited alone, mean an
# instrument that is not in the index: "§ 47 der Gemeinsamen
# Geschäftsordnung der Bundesministerien" (GGO) is not the "Gemeinsame
# Geschäftsordnung des Bundestages und des Bundesrates für den Ausschuß
# nach Artikel 77 des Grundgesetzes".
HEAD_NOT_A_LAW = ["Gemeinsame Geschäftsordnung"]

# Markers of EU law in an attribution phrase.
EU_ABBRS = {"AEUV", "EUV", "EGV", "EG-Vertrag", "EGV-Nizza", "EWGV",
            "EWG-Vertrag", "EAGV", "EGKSV", "GRCh", "DSGVO", "DS-GVO",
            "EU-DSGVO", "UZK", "ZK", "MiFIR", "EMIR", "CRR", "SFDR", "MAR",
            "EuGVVO", "EuInsVO", "Brüssel Ia-VO", "Rom I-VO", "Rom II-VO",
            "EuErbVO", "EUV-Lissabon", "EuGH-Satzung", "VO (EU)", "VO (EG)",
            "KN", "EU-Taxonomie-VO", "MiCAR", "DORA", "AIFM-RL", "OGAW-RL",
            "GVO", "ESZB-Satzung", "EuMVVO", "EuBagatellVO", "EuVTVO",
            "EuEheVO", "EuUnthVO", "EuZustVO", "EuBVO", "Rom III-VO",
            "Brüssel IIa-VO", "Brüssel IIb-VO", "KI-VO", "AI Act", "DSA",
            "DMA", "DGA", "NIS-2-Richtlinie", "eIDAS-Verordnung", "eIDAS-VO",
            "PSD2", "MiFID II", "CSRD", "MWStSystRL", "ESMA", "EBA", "EZB"}
INTL_ABBRS = {"EMRK", "GFK", "NTS", "ZA-NTS", "NATO-Truppenstatut", "CMR",
              "COTIF", "CIM", "CIV", "WÜD", "WÜK", "WVK", "CISG", "SOLAS",
              "MARPOL", "SRÜ", "ADR", "RID", "ADN", "EPÜ", "PCT", "TRIPS",
              "GATT", "GATS", "IGV", "WHO", "ILO", "UN-BRK", "UN-KRK",
              "MÜ", "WA", "CMNI", "HBÜ", "HZÜ", "HKÜ", "KSÜ", "ESÜ",
              "HUÜ", "HUP", "LugÜ", "EuGVÜ", "EVÜ", "IPbpR", "IPwskR",
              "StÜbk", "UNCLOS", "BWÜ", "CWÜ", "NVV", "PVÜ", "RBÜ",
              "WUA", "MMA", "PMMA", "UPOV", "ITU", "UPU", "ICAO", "IMO",
              "STCW", "COLREG", "KVR", "SUA", "AETR", "ESC", "EuAuslÜbk",
              "EuRHÜbk", "SDÜ", "Schengener Durchführungsübereinkommen",
              "OECD-MA", "OECD-Musterabkommen", "DBA", "ZA-NTS-Abk", "ADR/RID",
              "RID/ADR", "ADN/ADR", "MLI", "BEPS-MLI", "ES-TRIN", "IMDG-Code",
              "STCW-Code", "ISM-Code", "ISPS-Code", "IBC-Code", "IGC-Code",
              "HSC-Code", "FSS-Code", "LSA-Code", "IMSBC-Code", "CSC", "CDNI"}

LANDER_ADJ = (r"(?:Badisch|Württembergisch|Preußisch|Bayerisch|Baden-Württembergisch|Berliner|Brandenburgisch|"
              r"Bremisch|Hamburgisch|Hessisch|Mecklenburg-Vorpommersch|"
              r"Niedersächsisch|Nordrhein-Westfälisch|Rheinland-Pfälzisch|"
              r"Saarländisch|Sächsisch|Sachsen-Anhaltisch|"
              r"Schleswig-Holsteinisch|Thüringer)")


def build(laws):
    """laws: iterable of index entries (dicts with slug, jurabk, amtabk,
    title, kurztitel, kind). Returns the table dict."""
    abbr = {}
    names = {}
    per_law = {}
    head_candidates = {}
    for law in laws:
        slug = law["slug"]
        forms = name_forms(law)
        per_law[slug] = len(forms)
        for f, kind in forms:
            if kind.startswith("abbr"):
                key = re.sub(r"\s+", " ", f).strip()
                e = abbr.setdefault(key, {"exact": [], "noyear": []})
                lst = e["exact"] if kind == "abbr" else e["noyear"]
                if slug not in lst:
                    lst.append(slug)
            else:
                key = fold(f)
                if len(key) < 4:
                    continue
                names.setdefault(key, [])
                if slug not in names[key]:
                    names[key].append(slug)
        for h in head_only_forms(law):
            head_candidates.setdefault(fold(h), set()).add(slug)
    head_added = 0
    # a head noun phrase never stands for a law when it is also the name
    # of a repealed law ("Kostenordnung": the KostO, not the
    # "Kostenordnung für Maßnahmen nach dem Gesetz zu dem Übereinkommen
    # ... über sichere Container") or of an instrument not in the index
    blocked = {fold(f) for nm in [n for _, n in REPEALED_LAWS] + list(HEAD_NOT_A_LAW)
               for f in [nm] + genitive_phrase(nm)[0]}
    for k, slugs in head_candidates.items():
        if k in names or len(slugs) != 1 or k in blocked:
            continue
        names[k] = sorted(slugs)
        head_added += 1
    repealed = {}
    for ab, nm in REPEALED_LAWS:
        for f in [nm] + genitive_phrase(nm)[0]:
            k = fold(f)
            if k not in names:
                repealed[k] = ab
    # an exact jurabk/amtabk beats a year-stripped one ("AO" = amtabk
    # of "AO 1977"; "UStG" stripped from "UStG 1980")
    abbr_res = {k: (v["exact"] or v["noyear"]) for k, v in abbr.items()}
    rep_abbr = {ab: nm for ab, nm in REPEALED_LAWS if ab not in abbr_res}
    ambiguous_names = sum(1 for v in names.values() if len(v) > 1)
    ambiguous_abbr = sum(1 for v in abbr_res.values() if len(v) > 1)
    nlaws = len(per_law)
    with_abbr = len({s for v in abbr_res.values() for s in v})
    with_name = len({s for v in names.values() for s in v})
    table = {
        "abbr": abbr_res,
        "names": names,
        "repealedNames": repealed,
        # every name and abbreviation of a law, to test "Haushaltsgesetz 2021"
        "meta": {l["slug"]: " ".join(x for x in (l.get("jurabk"), l.get("amtabk"),
                                                    l.get("title"), l.get("kurztitel")) if x)
                 for l in laws},
        "repealedAbbr": rep_abbr,
        "euAbbr": sorted(EU_ABBRS),
        "intlAbbr": sorted(INTL_ABBRS),
        "coverage": {
            "laws": nlaws,
            "lawsWithAbbr": with_abbr,
            "lawsWithName": with_name,
            "abbrKeys": len(abbr),
            "abbrKeysAmbiguous": ambiguous_abbr,
            "nameKeys": len(names),
            "nameKeysAmbiguous": ambiguous_names,
            "headOnlyNameKeys": head_added,
            "repealedNameKeys": len(repealed),
            "repealedAbbrKeys": len(rep_abbr),
        },
    }
    return table


def data_dir():
    return os.environ.get("DELAW_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def main():
    d = data_dir()
    idx = json.load(open(os.path.join(d, "model", "index.json"), encoding="utf-8"))
    table = build(idx["laws"])
    os.makedirs(os.path.join(d, "refs"), exist_ok=True)
    with open(os.path.join(d, "refs", "laws-names.json"), "w", encoding="utf-8") as fh:
        json.dump(table, fh, ensure_ascii=False)
    print(json.dumps(table["coverage"], indent=1))


if __name__ == "__main__":
    sys.exit(main())
