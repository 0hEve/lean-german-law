#!/usr/bin/env python3
"""Find Legaldefinitionen in every GII law (unit D, executable).

Input:  $DELAW_DATA/model/<slug>.json      (tools/parse_gii.py)
Output: $DELAW_DATA/defs/<slug>.jsonl      one row per extracted definition
        $DELAW_DATA/defs/summary.json      counts by kind and scope
Usage:  python3 -I tools/find_definitions.py [slug,slug,...]

German federal law has no Definition tag: definitions are found in
the text. Every rule below is a pattern over plain text, so this is an
executable extraction whose precision is measured on a hand-read
sample (results/definitions-sample-extraction.csv). Rules (`kind`):

  scoped      "Abfälle im Sinne dieses Gesetzes sind ...",
              "Eine Entledigung im Sinne des Absatzes 1 ist ...",
              "Unter T im Sinne ... ist ... zu verstehen"
  scopeFirst  "Im Sinne dieses Gesetzes ist Verbraucher jede ..."
  listItem    items of a definition list: "Im Sinne dieses Gesetzes
              ist oder sind … 1. „Anruf“ eine ...", "1. Umgang: ...",
              "2. Unternehmer jede natürliche Person, ..."
  determiner  "Verbraucher ist jede natürliche Person", "T ist, wer",
              "T sind alle / diejenigen ...", "T bedeutet das ..."
  titled      "T ist|sind ..." as the first words of a unit whose title
              is a Begriffsbestimmung or the term itself (BGB § 13)
  fiction     "Als T gilt ...", "... gilt als T" (Legalfiktion),
              "Als T im Sinne dieses Gesetzes sind ... anzusehen"
  begriff     "Der Begriff T umfasst ..."
  gehoeren    "Zu den Einkünften aus Kapitalvermögen gehören ...",
              "Zur Besoldung im Sinne dieser Verordnung gehören ..."
  bracket     "(Kaufpreis)", "(Kreditgeschäft)": a parenthesised term
              after the phrase it names (Klammerdefinition); only in §§
              and Artikel, and only when the law uses the term outside
              parentheses as well
  abbrev      "(KWG)", "(Bundesanstalt)"-style short names in capitals
  folgend     "(im Folgenden Bundesanstalt)", "– nachstehend „X“ genannt –"

Each row: law, unit id, designation, anlageCtx, path (as
tools/generate_lean.py unit_paths), the term, its canonical keys
(tools/def_text.py), the rule, the scope (law, section, unit,
provisions, implicit, other) with the words that state it, and the
sentence.
"""
import collections
import json
import os
import re
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402
import find_citations as fc  # noqa: E402
from def_text import (ADJ_RE, ARTICLES, CONJ, LINKS, canon_word, is_noun, np_forward,  # noqa: E402
                      phrase_words, sentences, term_keys)

SKIP_UNIT_TYPES = {"inhalt", "eingangsformel", "schlussformel", "praeambel"}

VERB = (r"(?P<verb>liegt\s+(?:auch\s+|nur\s+|insbesondere\s+)?vor|liegen\s+(?:auch\s+|nur\s+|"
        r"insbesondere\s+)?vor|ist\s+oder\s+sind|sind\s+oder\s+ist|ist|sind|bedeutet|bedeuten|"
        r"bezeichnet|bezeichnen|umfasst|umfassen|gilt|gelten|gehören|zählen|"
        r"versteht\s+man|werden)")
SCOPE_BODY = r"(?:[^;,:]|,\s*(?=§|Art|Abs|Nr|Satz|der\s+§|des\s+§|und\s|sowie\s|oder\s))"
SCOPE = (r"(?P<scope>(?:im\s+Sinne|für\s+die\s+Zwecke|zum\s+Zwecke?)\s+"
         + SCOPE_BODY + r"{1,250}?)")

R_SCOPED = re.compile(
    r"^(?P<pre>(?:(?:Ein|Eine|Der|Die|Das|Als|Unter|Auch|Ferner)\s+)?)"
    r"(?P<np>[^,;:()]{1,140}?)\s*(?:\((?P<par>[^()]{1,160})\)\s*)?" + SCOPE
    + r"\s+" + VERB + r"\b(?P<rest>.*)$", re.S)
R_SCOPE_FIRST = re.compile(
    r"^(?:(?:Des\s+Weiteren|Ferner|Weiter|Außerdem|Darüber\s+hinaus|Zudem)\s+)?"
    r"(?P<scope>(?:Im|im)\s+Sinne\s+" + SCOPE_BODY + r"{1,200}?|Für\s+die\s+Zwecke\s+"
    + SCOPE_BODY + r"{1,200}?|In\s+diese(?:m|r)\s+(?:Gesetz|Verordnung|Abschnitt|Teil|"
    r"Kapitel|Vorschrift|Anlage|Buch)|Für\s+die\s+Anwendung\s+" + SCOPE_BODY
    + r"{1,200}?|Für\s+(?:dieses\s+Gesetz|diese\s+Verordnung))"
    r"\s*,?\s*(?P<verb>ist\s+oder\s+sind|sind\s+oder\s+ist|ist|sind|bedeutet|bedeuten|"
    r"bezeichnet\s+(?:der\s+Ausdruck|der\s+Begriff)?|bedeutet\s+der\s+Ausdruck|"
    r"gelten\s+(?:die\s+)?folgende\s+Begriffsbestimmungen|gelten\s+die\s+folgenden\s+"
    r"Begriffsbestimmungen|gelten\s+als|gilt\s+als|gilt|gelten|umfasst|umfassen|"
    r"sind\s+zu\s+verstehen|ist\s+zu\s+verstehen|bezeichnen)\b(?P<rest>.*)$", re.S)
R_DETERMINER = re.compile(
    r"^(?P<pre>(?:(?:Ein|Eine|Der|Die|Das)\s+)?)(?P<np>[^,;:()]{1,100}?)\s+"
    r"(?P<verb>ist|sind)(?:\s*,\s*wer\b|\s+(?:jede|jeder|jedes|jeden|jedermann|alle|"
    r"sämtliche|diejenigen|diejenige|derjenige|dasjenige)\b)", re.S)
R_LIEGT_VOR = re.compile(
    r"^(?P<pre>(?:(?:Ein|Eine|Der|Die|Das)\s+)?)(?P<np>[^,;:()]{1,100}?)\s+"
    r"(?P<verb>liegt|liegen)\s+(?:auch\s+|nur\s+|insbesondere\s+|stets\s+|regelmäßig\s+)?"
    r"vor\s*,\s*(?:wenn|soweit|sofern|falls)\b", re.S)
R_BEDEUTET = re.compile(
    r"^(?P<pre>(?:(?:Der|Die|Das)\s+)?)(?P<np>[^,;:()]{1,100}?)\s+(?P<verb>bedeutet|bedeuten)"
    r"\s+(?:der|die|das|den|dem|ein|eine|einen|jede|jeder|jedes|alle)\b", re.S)
R_TITLED = re.compile(
    r"^(?P<pre>(?:(?:Ein|Eine|Der|Die|Das)\s+)?)(?P<np>[^,;:()]{1,100}?)\s+"
    r"(?P<verb>ist|sind|bedeutet|bezeichnet|umfasst|umfassen)\b(?P<rest>.*)$", re.S)
R_ALS = re.compile(
    r"^(?:(?:Ferner|Auch|Ebenso|Insbesondere)\s+)?Als\s+(?P<np>[^,;:()]{1,120}?)"
    r"(?:\s+" + SCOPE + r")?\s+(?P<verb>gilt|gelten|gelten\s+auch|gilt\s+auch)\b", re.S)
R_GILT_ALS = re.compile(
    r"\b(?P<verb>gilt|gelten)\s+(?P<neg>(?:(?:auch|ebenfalls|nicht|insoweit|jeweils|"
    r"stets|nur|dabei|ferner|insbesondere|in\s+diesem\s+Fall|in\s+diesen\s+Fällen)\s+)*)"
    r"als\s+(?P<np>[^,;:()]{1,100}?)(?=\s*(?:im\s+Sinne|[,.;]|$|\s+(?:wenn|soweit|auch|"
    r"sofern|solange|nach|gemäß|des|der|von|eines|einer)\b))", re.S)
R_UNTER = re.compile(
    r"^Unter\s+(?P<np>[^,;:()]{1,120}?)(?:\s+" + SCOPE + r")?\s+(?:ist|sind|versteht\s+man|"
    r"werden)\b.*\b(?:zu\s+verstehen|verstanden)\b", re.S)
R_BEGRIFF = re.compile(
    r"\b(?:Der|der)\s+Begriff\s+(?:des\s+|der\s+|„)?(?P<np>[^,;:()“]{1,100}?)“?"
    r"(?:\s+" + SCOPE + r")?\s+(?:umfasst|bezeichnet|bedeutet|ist|schließt|erfasst|"
    r"beinhaltet)\b", re.S)
R_BRACKET = re.compile(r"\((?P<pre>(?:im\s+Folgenden|nachfolgend|nachstehend|folgend|"
                       r"fortan|kurz)\s*:?\s*(?:als\s+)?)?(?P<t>[^()]{1,90})\)")
R_FOLGEND = re.compile(
    r"[-–,]\s*(?:im\s+Folgenden|nachfolgend|nachstehend)\s*:?\s*(?:als\s+)?"
    r"(?P<t>„[^“”]{1,80}[“”]|[^,–\-;()]{1,80}?)\s*(?:genannt|bezeichnet)?\s*(?=[-–,)])")

ITEM_QUOTED = re.compile(r"^(?:(?:ist|sind|der|die|das)\s+)?[„\"‚](?P<t>[^“”\"‘’]{1,100})[“”\"‘’]")
ITEM_COLON = re.compile(r"^(?:(?:der|die|das)\s+)?(?P<t>[^:;,()]{1,100}?)\s*(?:\([^()]{0,80}\)\s*)?:\s")
ITEM_DET = re.compile(r"^\s*(?:\([^()]{0,80}\)\s*)?(?:im\s+Sinne\s+" + SCOPE_BODY + r"{1,150}?\s+)?"
                      r"(?P<det>jede|jeder|jedes|jeden|jedermann|eine|ein|einer|einen|der|die|"
                      r"das|den|alle|diejenige|diejenigen|derjenige|dasjenige|solche|sämtliche|"
                      r"natürliche|juristische|Personen|Stoffe|Unternehmen|Anlagen|Einrichtungen|"
                      r"Gegenstände|Waren|Erzeugnisse|Tätigkeiten|Maßnahmen|Flächen)\b")

TERM_LIST_INTRO = re.compile(
    r"(?:im\s+Sinne\s+(?:dies|der\s+folgenden)|für\s+die\s+Zwecke\s+dies|Begriffsbestimmung|"
    r"bezeichnet\s+der\s+Ausdruck|bedeutet\s+der\s+Ausdruck|folgende\s+Begriffe|"
    r"Begriffe\s+(?:haben|gelten|bedeuten)|In\s+diese[mr]\s+(?:Gesetz|Verordnung))", re.I)
GATED_TITLE = re.compile(r"Begriff|Definition|Bezeichnung", re.I)

REJECT_AFTER_VERB = re.compile(
    r"^\s*(?:\S+\s+){0,3}?(?:anzunehmen|anzuwenden|verpflichtet|berechtigt|befugt|"
    r"zulässig|unzulässig|anzuzeigen|unberührt|entsprechend|nichtig|unwirksam|wirksam|"
    r"zuständig\s+für|zu\s+\w+en\b|ausgeschlossen|frei\b|befreit|gleichgestellt|"
    r"vorbehalten|maßgebend|maßgeblich|erfüllt|gegeben|beizufügen|möglich|erforderlich)")
NP_AFTER_VERB = re.compile(
    r"^\s*(?:(?:der|die|das|den|dem|ein|eine|einer|eines|einem|einen|jede|jeder|jedes|jeden|"
    r"alle|sämtliche|diejenige|diejenigen|derjenige|dasjenige|solche)\b|[A-ZÄÖÜ„]|"
    r"[a-zäöüß][\wäöüß-]*(?:e|en|er|es|em)\s+(?:(?:und|oder|sowie)\s+[a-zäöüß][\wäöüß-]*\s+)?"
    r"(?:[a-zäöüß][\wäöüß-]*(?:e|en|er|es|em)\s+)?[A-ZÄÖÜ])")
R_GEHOEREN = re.compile(
    r"^(?:Zu|Zum|Zur)\s+(?:den|dem|der|einem|einer)?\s*(?P<np>[^,;:()]{1,120}?)"
    r"(?:\s+" + SCOPE + r")?\s+(?:gehören|gehört|zählen|zählt)\b", re.S)
R_ALS_ANZUSEHEN = re.compile(
    r"^Als\s+(?P<np>[^,;:()]{1,120}?)(?:\s+" + SCOPE + r")?\s+(?:ist|sind|gilt|gelten)\b"
    r"[^.;]*\banzusehen\b", re.S)
REJECT_END = re.compile(
    r"\b(?:zu\s+\w+(?:en|ern|eln)|\w+zu\w+(?:en|ern|eln)|befreit|verpflichtet|berechtigt|"
    r"zulässig|unzulässig|unberührt|ausgeschlossen|erlaubt|untersagt|verboten|anwendbar|"
    r"entsprechend\s+anzuwenden|nicht\s+anzuwenden|zuständig|befugt)\s*[.;:]?\s*$")
ACCEPT_AFTER_VERB = re.compile(
    r"^\s*(?:,\s*(?:wenn|soweit|sofern|falls)\b|,\s*wer\b|,|:|…|$|(?:der|die|das|den|dem|des|ein|eine|einer|eines|einem|einen|"
    r"jede|jeder|jedes|jeden|jedermann|alle|allen|sämtliche|diejenige|diejenigen|"
    r"derjenige|dasjenige|solche|solcher|auch|insbesondere|nur|ferner|neben|"
    r"unabhängig|abweichend|vorbehaltlich|unbeschadet|wer|als|folgende|natürliche|"
    r"juristische|Personen|Stoffe|in\s+der\s+Regel)\b|[A-ZÄÖÜ„\"])")

STOP_BRACKET_FIRST = {"Anlage", "Artikel", "Absatz", "Nummer", "Satz", "Buchstabe", "Teil",
                      "Abschnitt", "Kapitel", "Paragraph", "Gesetz", "Richtlinie",
                      "Verordnung", "Vgl", "Siehe", "Fundstelle", "Inkrafttreten",
                      "Muster", "Formblatt", "Tabelle", "Spalte", "Zeile", "ABl", "BGBl",
                      "Amtsblatt", "Bundesgesetzblatt", "Bundesanzeiger", "Stand",
                      "Fußnote", "Anhang", "Ausnahme", "Ausnahmen", "Beispiel", "Hinweis",
                      "Ergänzung", "Bezeichnung", "Gesamtschuldner", "Unterabsatz",
                      "Halbsatz", "Doppelbuchstabe", "Ziffer", "Position", "Zeitpunkt",
                      "Rn", "Leitsatz", "Ausgabe", "Seite", "Eingang", "Inkraft",
                      "Gültig", "Gültigkeit", "Geltung"}
VERBISH = re.compile(r"^(?:ist|sind|wird|werden|wurde|wurden|hat|haben|kann|können|muss|"
                     r"müssen|soll|sollen|darf|dürfen|gilt|gelten|nicht|bis|ab|bei|nach|"
                     r"gemäß|vom|ohne|einschließlich|ausschließlich|soweit|sofern|wenn|"
                     r"z|zum\s+Beispiel|etwa|vgl|siehe|s|insbesondere|mit|in|im|für|"
                     r"auf|über|zu|zur|zum|als)$", re.I)


FUNC_START = (LINKS | CONJ | {"nicht", "kein", "keine", "keiner", "keines", "auch", "bei",
               "soweit", "wenn", "dies", "diese", "dieser", "dieses", "diesem", "es",
               "sie", "er", "hierbei", "dabei", "insoweit", "ferner", "außerdem", "zudem",
               "hiervon", "hierzu", "daneben", "sofern", "solange", "ob", "wer", "was",
               "welche", "welcher", "jedoch", "aber", "so", "dann", "nur", "ebenso",
               "insbesondere", "weitere", "weiterer", "andere", "anderen", "im", "in",
               "zu", "für", "ist", "sind", "wird", "werden", "hat", "haben", "kann",
               "können", "muss", "soll", "sollen", "darf", "als", "ihr", "ihre", "sein",
               "seine", "deren", "dessen", "denen", "hier", "dort", "damit", "daher",
               "dazu", "darüber", "hierfür", "hierüber", "dafür", "davon", "nach", "vor",
               "seit", "während", "durch", "gegenüber", "neben", "abweichend", "unbeschadet",
               "vorbehaltlich", "unabhängig", "gleichzeitig", "ausschließlich", "jede",
               "jeder", "jedes", "alle", "beide", "mehrere", "einzelne", "sämtliche",
               "sonst", "folgende", "folgenden", "genannte", "genannten", "bezeichnete",
               "bezeichneten", "vorstehende", "nachstehende", "übrigen", "satz", "absatz",
               "nummer", "buchstabe", "paragraph", "artikel"})
INNER_STOP = {"ist", "sind", "wird", "werden", "hat", "haben", "nicht", "kann", "muss", "soll",
              "darf", "wer", "was", "dass", "daß", "wenn", "soweit", "sofern", "auch", "nur",
              "noch", "bereits", "jedoch"}


def np_valid(np, allow_adj_term=False, max_words=8):
    """A term phrase: nouns, adjectives, link words and conjunctions
    only, at least one noun (or, with allow_adj_term, one adjective:
    "Gefährlich im Sinne dieses Gesetzes sind ..."), no digits."""
    np = np.strip(" „“\"")
    if not np or re.search(r"\d|§|\bArt\.|\bAbs\.|\bNr\.", np):
        return False
    ws = [w for w in phrase_words(np) if re.match(r"[\wÄÖÜäöüß]", w)]
    if not ws or len(ws) > max_words:
        return False
    if re.search(r"[^\wÄÖÜäöüß\s\-„“'’/.]", np):
        return False
    if ws[0].lower() in FUNC_START:
        return False
    nouns = 0
    for i, w in enumerate(ws):
        wl = w.lower()
        if wl in INNER_STOP:
            return False
        if is_noun(w):
            if i == 0 and wl in ARTICLES:
                return False
            nouns += 1
        elif wl in LINKS or wl in CONJ:
            continue
        elif wl in ARTICLES:
            return False
        elif ADJ_RE.match(w) or w.endswith("-"):
            continue
        else:
            return False
    if ws[-1].lower() in LINKS | CONJ | ARTICLES:
        return False
    if nouns == 0:
        return allow_adj_term and len(ws) == 1 and len(ws[0]) > 3
    return True


def first_noun_capitalised_adj(np):
    """Sentence-initial "Große Unternehmen": lower-case a capitalised
    adjective in front of a noun, so its key matches "große"."""
    ws = np.split(" ")
    if len(ws) > 1 and ws[0][:1].isupper() and ADJ_RE.match(ws[0].lower()) and is_noun(ws[1]) \
            and not ws[0].endswith("er"):
        ws[0] = ws[0].lower()
    return " ".join(ws)


def scope_of(phrase):
    """(scope kind, words) of a scope phrase such as "im Sinne dieses
    Gesetzes"."""
    if not phrase:
        return "implicit", ""
    p = re.sub(r"\s+", " ", phrase.strip())
    if re.search(r"(dieses|diesem) (Gesetz|Gesetzes|Gesetzbuchs|Gesetzbuches|Buches|Buchs|"
                 r"Vertrages|Vertrags|Abkommens|Übereinkommens|Protokolls|Statuts|"
                 r"Staatsvertrages|Staatsvertrags|Rechts)\b|(dieser|diese) (Verordnung|"
                 r"Anordnung|Satzung|\w*[oO]rdnung|Bekanntmachung|Richtlinien?|"
                 r"Verwaltungsvorschrift|Vereinbarung|Allgemeinverfügung|Regelung)\b", p):
        return "law", p
    if re.search(r"(dieses|diesem|dieser) (Abschnitts|Abschnittes|Abschnitt|Unterabschnitts|"
                 r"Unterabschnittes|Teils|Teiles|Teil|Kapitels|Kapitel|Titels|Untertitels|"
                 r"Unterkapitels|Buchteils|Unterteils|Gliederungsabschnitts)\b", p):
        return "section", p
    if re.search(r"(dieser|diese|dieses|diesem) (Vorschrift|Paragraphen|Paragrafen|Artikels|"
                 r"Bestimmung|Anlage|Nummer|Absatzes|Satzes)\b", p):
        return "unit", p
    if re.search(r"§|Artikel|Art\.|Absatz|Absätze|Abs\.|Satz|Sätze|Nummer|Vorschriften|"
                 r"Anlage", p):
        return "provisions", p
    return "other", p


class Extractor:
    def __init__(self, law):
        self.law = law
        self.out = []
        self.seen = set()

    def add(self, seg, term, kind, scope_phrase, sent, offset, extra=None):
        term = re.sub(r"\s+", " ", term).strip(" „“\"‚‘’»«,;:.-–")
        if not term:
            return
        if kind not in ("bracket", "abbrev", "folgend"):
            term = first_noun_capitalised_adj(term)
        keys = term_keys(term)
        if not keys:
            return
        path = fc.path_str(seg["path"])
        dk = (seg["unit"], path, keys[0])
        if dk in self.seen:
            return
        self.seen.add(dk)
        sk, st = scope_of(scope_phrase)
        u = self.units[seg["unit"]]
        row = {"slug": self.law["slug"], "unit": seg["unit"], "type": u["type"],
               "label": u["label"], "anlageCtx": u.get("anlageCtx"), "path": path,
               "fieldPath": seg["fieldPath"], "term": term, "keys": keys, "kind": kind,
               "scope": sk, "scopeText": st, "offset": offset,
               "sentence": re.sub(r"\s+", " ", sent.strip())[:400]}
        if extra:
            row.update(extra)
        self.out.append(row)

    # ---- per sentence rules

    def sentence_rules(self, seg, text, a, b, gated, title_keys, is_first):
        s = text[a:b]
        ss = s.lstrip()
        off = a + (len(s) - len(ss))
        found = False
        m = R_SCOPED.match(ss)
        if m and not re.search(r"\b(?:im\s+Sinne|für\s+die\s+Zwecke)\b", m.group("np")):
            np = m.group("np")
            pre = m.group("pre").strip()
            rest = m.group("rest")
            verb = m.group("verb")
            ok = np_valid(np, allow_adj_term=True)
            if pre == "Als" and not verb.startswith("gelt") and not verb.startswith("gilt"):
                ok = False
            if verb in ("werden",) and pre != "Unter":
                ok = False
            if verb.startswith(("liegt", "liegen")) and not re.match(
                    r"\s*,\s*(?:wenn|soweit|sofern|falls)\b", rest):
                ok = False
            if verb in ("gilt", "gelten") and pre != "Als":
                # "T im Sinne des § 5 gilt entsprechend" is no definition
                ok = ok and re.match(r"\s*(?:auch\s+|ferner\s+)?als\b", rest) is not None
            if ok and pre not in ("Als", "Unter") and REJECT_AFTER_VERB.match(rest):
                ok = False
            if ok and pre not in ("Als", "Unter") and not NP_AFTER_VERB.match(rest):
                # the complement is not a noun phrase ("ist auch dann ...
                # befreit"): only a definition if no rule-like ending
                if REJECT_AFTER_VERB.match(rest) or REJECT_END.search(rest):
                    ok = False
                elif not ACCEPT_AFTER_VERB.match(rest) and \
                        verb not in ("ist oder sind", "sind oder ist"):
                    ok = False
            if ok:
                kind = "fiction" if pre == "Als" else "scoped"
                self.add(seg, np, kind, m.group("scope"), ss, off)
                found = True
                par = m.group("par")
                if par and np_valid(par, max_words=4) and not GENDER.search(par) and \
                        not re.search(r"\s(?:und|oder|sowie)\s|,", par):
                    self.add(seg, par, "bracket", m.group("scope"), ss, off + m.start("par"))
        if not found:
            m = R_SCOPE_FIRST.match(ss)
            if m:
                rest = m.group("rest").strip()
                if not rest or rest[0] in ":…" or rest.startswith("folgende"):
                    self.list_intro[(seg["unit"], seg["fieldPath"])] = m.group("scope")
                    found = True
                elif not REJECT_AFTER_VERB.match(rest) and not REJECT_END.search(rest) \
                        and not m.group("verb").startswith(("gilt", "gelten")):
                    rest0 = re.sub(r"^(?:als|auch|ferner|insbesondere)\s+", "", rest)
                    t, e = np_forward(rest0, 0)
                    if t and np_valid(t):
                        after = rest0[e:]
                        if ACCEPT_AFTER_VERB.match(after) or re.match(r"\s*\(", after):
                            self.add(seg, t, "scopeFirst", m.group("scope"), ss, off)
                            found = True
        if not found:
            m = R_DETERMINER.match(ss) or R_BEDEUTET.match(ss) or R_LIEGT_VOR.match(ss)
            if m and np_valid(m.group("np")) and not REJECT_END.search(ss):
                self.add(seg, m.group("np"), "determiner", None, ss, off)
                found = True
        if not found and (gated or is_first):
            m = R_TITLED.match(ss)
            if m and np_valid(m.group("np")):
                keys = set(term_keys(first_noun_capitalised_adj(m.group("np"))))
                rest = m.group("rest")
                if (gated or (is_first and keys & title_keys)) and \
                        not REJECT_AFTER_VERB.match(rest) and not REJECT_END.search(rest) \
                        and ACCEPT_AFTER_VERB.match(rest):
                    self.add(seg, m.group("np"), "titled", None, ss, off)
                    found = True
        m = R_ALS.match(ss)
        if m and np_valid(m.group("np")):
            self.add(seg, m.group("np"), "fiction", m.groupdict().get("scope"), ss, off)
        for m in R_GILT_ALS.finditer(ss):
            np0, _e = np_forward(ss, m.start("np"))
            np = (np0 or m.group("np")).strip()
            # cut a trailing scope phrase or verb tail
            np = re.split(r"\s+(?:im\s+Sinne|für\s+die\s+Zwecke)\b", np)[0]
            ws = np.split()
            if ws and is_noun(ws[-1]) and np_valid(np) and is_noun(
                    next((w for w in ws if w.lower() not in ARTICLES), "")) or (
                    ws and np_valid(np) and any(is_noun(w) for w in ws)):
                tail = ss[_e:] if np0 else ss[m.end():]
                sm = re.match(r"[^,;:]{0,80}?(im\s+Sinne\s+" + SCOPE_BODY + r"{1,200}?)(?=[,.;]|$|\s+(?:wenn|soweit|sofern))", tail)
                kind = "fictionNeg" if "nicht" in m.group("neg") else "fiction"
                np2 = re.sub(r"^(?:ein|eine|einer|eines|der|die|das)\s+", "", np)
                if np_valid(np2):
                    self.add(seg, np2, kind, sm.group(1) if sm else None, ss, off + m.start("np"))
        m = R_GEHOEREN.match(ss)
        if m and np_valid(m.group("np")):
            self.add(seg, m.group("np"), "gehoeren", m.groupdict().get("scope"), ss, off)
        m = R_ALS_ANZUSEHEN.match(ss)
        if m and np_valid(m.group("np")):
            self.add(seg, m.group("np"), "fiction", m.groupdict().get("scope"), ss, off)
        m = R_UNTER.match(ss)
        if m and np_valid(m.group("np")):
            self.add(seg, m.group("np"), "scoped", m.groupdict().get("scope"), ss, off)
        for m in R_BEGRIFF.finditer(ss):
            if np_valid(m.group("np")):
                self.add(seg, m.group("np"), "begriff", m.groupdict().get("scope"), ss,
                         off + m.start("np"))

    def bracket_rules(self, seg, text):
        for m in R_BRACKET.finditer(text):
            t = m.group("t").strip()
            pre = m.group("pre")
            t = re.sub(r"\s+(?:genannt|bezeichnet)$", "", t).strip()
            t = t.strip("„“\"‚‘’ :")
            before = text[:m.start()].rstrip()
            if not before or before.endswith(("§", "Art.", "Nr.", "Abs.")) or \
                    re.search(r"(?:^|[.;:]\s*)$", before) or re.search(r"\d$", before):
                continue
            if not t or not (t[0].isupper()):
                continue
            first = re.split(r"[\s.\-]", t)[0]
            if first in STOP_BRACKET_FIRST or GENDER.search(t):
                continue
            ws = t.split()
            if any(VERBISH.match(w) for w in ws):
                continue
            after = text[m.end():m.end() + 6]
            if t in EU_ABBR or re.match(r"\s*(?:Nr\.|\d)", after):
                continue
            if len(ws) == 1 and re.fullmatch(r"[A-ZÄÖÜ][A-ZÄÖÜa-zäöüß\-]*", t) and \
                    sum(c.isupper() for c in t) >= 2 and not re.search(r"[a-zäöüß]{4}", t):
                kind = "abbrev"
            elif pre:
                kind = "folgend"
            else:
                kind = "bracket"
            if kind != "abbrev" and not np_valid(t, max_words=6):
                continue
            if kind == "bracket" and re.search(r"\s(?:und|oder|sowie)\s|,", t):
                continue   # "Kosten (Gebühren und Auslagen)": an explanation, not a name
            if kind == "abbrev" and t in self.abbrev_seen:
                continue
            if kind in ("bracket", "abbrev") and not self.reused(t, kind):
                # a Klammerdefinition names something the law goes on to use;
                # a name used nowhere else is a place, a taxon, a symbol
                continue
            self.abbrev_seen.add(t)
            self.add(seg, t, kind, None, sentence_around(text, m.start()), m.start())
        for m in R_FOLGEND.finditer(text):
            t = m.group("t").strip().strip("„“\"")
            if t and t[0].isupper() and np_valid(t, max_words=6):
                self.add(seg, t, "folgend", None, sentence_around(text, m.start()), m.start())

    def item_rules(self, seg, text, scope_phrase, confirmed=True):
        t = text.lstrip()
        m = ITEM_QUOTED.match(t)
        if m and np_valid(m.group("t"), allow_adj_term=True, max_words=10):
            self.add(seg, m.group("t"), "listItem", scope_phrase, t, 0)
            return
        m = ITEM_COLON.match(t)
        if m and np_valid(m.group("t"), allow_adj_term=True):
            self.add(seg, m.group("t"), "listItem", scope_phrase, t, 0)
            return
        t2 = re.sub(r"^(?:ist|sind)\s+", "", t)
        if re.match(r"(?:der|die|das|ein|eine|einer|eines|dem|den|des)\s", t2) or \
                re.match(r"\(?weggefallen|\(?aufgehoben", t2):
            return
        term, e = np_forward(t2, 0)
        if not term or not np_valid(term):
            return
        if ITEM_DET.match(t2[e:]):
            self.add(seg, term, "listItem", scope_phrase, t, 0)
        elif confirmed and re.match(r"\s*(?:im\s+\w+\s+)?(?:\(|[A-ZÄÖÜ„]|[a-zäöüß]+(?:e|en|er|es|em)\s)",
                                    t2[e:]):
            # a term list ("Im Sinne dieses Gesetzes ist oder sind …"):
            # "Ausspeisekapazität im Gasbereich das maximale Volumen ...",
            # "Abrechnungsinformationen Informationen, die ..."
            self.add(seg, term, "listItem", scope_phrase, t, 0)

    def run(self):
        law = self.law
        self.units = {u["id"]: u for u in law["units"]}
        self.list_intro = {}
        self.abbrev_seen = set()
        self.outside = None
        segs = [s for s in fc.iter_segments(law)
                if s["note"] is None and s["fieldPath"] != "title"
                and s["unit"] is not None]
        first_seen = set()
        for seg in segs:
            u = self.units[seg["unit"]]
            if u["type"] in SKIP_UNIT_TYPES or u.get("repealed"):
                continue
            text = seg["text"] or ""
            if not text.strip():
                continue
            title = u.get("title") or ""
            gated = bool(GATED_TITLE.search(title))
            title_keys = set(term_keys(title)) if title and np_valid(title, max_words=4) else set()
            fp = seg["fieldPath"]
            parent = fp.rsplit("/", 1)[0] if "/" in fp else None
            if parent is not None and (seg["unit"], parent) in self.list_intro:
                self.item_rules(seg, text, self.list_intro[(seg["unit"], parent)])
            elif parent is not None and gated and (seg["unit"], parent) in self.gated_open:
                self.item_rules(seg, text, None, confirmed=False)
            is_first = seg["unit"] not in first_seen
            first_seen.add(seg["unit"])
            for i, (a, b) in enumerate(sentences(text)):
                self.sentence_rules(seg, text, a, b, gated, title_keys, is_first and i == 0)
            # a list intro without a term ("Im Sinne dieses Gesetzes sind: …",
            # or in a Begriffsbestimmungen unit "Es bedeuten: …")
            tail = text.rstrip()
            if (tail.endswith(":") or tail.endswith("…")) and (seg["unit"], fp) not in self.list_intro:
                if TERM_LIST_INTRO.search(text) and not self.intro_has_term(text):
                    mm = re.search(r"(?:im\s+Sinne|für\s+die\s+Zwecke)\s+" + SCOPE_BODY
                                   + r"{1,200}?(?=\s+(?:ist|sind|bezeichnet|bedeutet|gelten|"
                                   r"gilt)\b|\s*[:,…])", text, re.I)
                    self.list_intro[(seg["unit"], fp)] = mm.group(0) if mm else None
                elif gated and re.search(r"\b(?:bedeuten|bezeichnen|sind|ist|gelten)\s*"
                                         r"(?:folgende\s+Begriffe\s*)?[:…]\s*$", tail) \
                        and not self.intro_has_term(text):
                    self.gated_open.add((seg["unit"], fp))
            if u["type"] in ("para", "art"):
                # in Anlagen and Anhänge, brackets are mostly table notes,
                # place names, symbols: not read there
                self.bracket_rules(seg, text)
        return self.out

    gated_open = None

    def reused(self, t, kind):
        """The bracketed term occurs in the law's text outside
        parentheses (abbreviations: as a token; terms: their head word,
        inflection-tolerant)."""
        if self.outside is None:
            words, toks = set(), set()
            for s2 in fc.iter_segments(self.law):
                if s2["note"] is not None:
                    continue
                txt = s2["text"] or ""
                prev = None
                while prev != txt:
                    prev, txt = txt, re.sub(r"\([^()]*\)", " ", txt)
                for w in re.findall(r"[\wÄÖÜäöüß]+(?:-[\wÄÖÜäöüß]+)*", txt):
                    toks.add(w)
                    words.add(canon_word(w))
            self.outside = (words, toks)
        words, toks = self.outside
        if kind == "abbrev":
            return t in toks
        head = [w for w in phrase_words(t) if re.match(r"[\wÄÖÜäöüß]", w)]
        return bool(head) and canon_word(head[-1]) in words

    def intro_has_term(self, text):
        """The intro states a term itself ("Bankgeschäfte sind …"):
        its items are parts of one definition, not terms."""
        last = sentences(text)[-1]
        s = text[last[0]:last[1]].strip()
        m = re.match(r"^(?P<np>[^,;:()]{1,100}?)\s+(?:im\s+Sinne\s+[^:…]{1,150}?\s+)?"
                     r"(?:ist|sind|umfasst|umfassen|bedeutet|gelten\s+als|gilt\s+als)\s*[:…]",
                     s)
        return bool(m and np_valid(m.group("np")) and not re.match(
            r"(?:Im|im)\s+Sinne|Für\s+die\s+Zwecke|Des\s+Weiteren|Ferner|In\s+diese",
            m.group("np")))


EU_ABBR = {"EU", "EG", "EWG", "EGKS", "EAG", "EURATOM", "Euratom", "EGV", "AEUV", "EUV"}
GENDER = re.compile(r"(\w+)innen\s+(?:und|oder|bzw\.)\s+\1|(\w+)\s+(?:und|oder)\s+\2innen|"
                    r"(\w+)in\s+(?:und|oder)\s+\3\b|(\w+)\s+(?:oder|und)\s+\4in\b")


def split_terms(t):
    """'Kernbrennstoffe und sonstige radioaktive Stoffe' -> both parts,
    when each part has a noun."""
    parts = re.split(r"\s*,\s*|\s+(?:und|oder|sowie)\s+", t)
    if len(parts) > 1 and all(any(is_noun(w) for w in p.split()) for p in parts) and \
            not any(p.endswith("-") for p in parts):
        return parts
    return [t]


def sentence_around(text, pos):
    for a, b in sentences(text):
        if a <= pos < b:
            return text[a:b]
    return text[max(0, pos - 150):pos + 150]


def process(slug):
    d = parse_gii.data_dir()
    with open(os.path.join(d, "model", slug + ".json"), encoding="utf-8") as fh:
        law = json.load(fh)
    ex = Extractor(law)
    ex.gated_open = set()
    rows = ex.run()
    out = os.path.join(d, "defs", slug + ".jsonl")
    with open(out, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    c = collections.Counter()
    for r in rows:
        c["kind:" + r["kind"]] += 1
        c["scope:" + r["scope"]] += 1
    return slug, len(rows), c


def main(argv):
    d = parse_gii.data_dir()
    os.makedirs(os.path.join(d, "defs"), exist_ok=True)
    if len(argv) > 1:
        slugs = argv[1].split(",")
    else:
        with open(os.path.join(d, "model", "index.json"), encoding="utf-8") as fh:
            slugs = [l["slug"] for l in json.load(fh)["laws"]]
    t0 = time.time()
    total = collections.Counter()
    per_law = {}
    with Pool(int(os.environ.get("DELAW_PROCS", "16"))) as pool:
        for slug, n, c in pool.imap_unordered(process, slugs, chunksize=8):
            per_law[slug] = n
            total.update(c)
            total["definitions"] += n
    summ = {"generatedBy": "tools/find_definitions.py", "laws": len(slugs),
            "lawsWithDefinitions": sum(1 for v in per_law.values() if v),
            "definitions": total["definitions"],
            "byKind": {k[5:]: v for k, v in sorted(total.items()) if k.startswith("kind:")},
            "byScope": {k[6:]: v for k, v in sorted(total.items()) if k.startswith("scope:")},
            "seconds": round(time.time() - t0, 1)}
    if len(argv) <= 1:
        with open(os.path.join(d, "defs", "summary.json"), "w", encoding="utf-8") as fh:
            json.dump(summ, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv)
