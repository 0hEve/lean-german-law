#!/usr/bin/env python3
"""Find, resolve and classify plain-text citations in GII federal law.

Input:  $DELAW_DATA/raw/gii/<slug>.xml (parsed with tools/parse_gii.py,
        so unit ids equal those in model/<slug>.json)
        $DELAW_DATA/model/index.json (law-name table, tools/lawnames.py)
Output: $DELAW_DATA/refs/<slug>.jsonl      one row per citation target
        $DELAW_DATA/refs/laws-names.json   the law-name table
        results/citations-summary.json     counts (generated)
        results/citations-faults.csv       every fault row, with context

Usage:  python3 -I tools/find_citations.py [slug,slug,...]
        (no argument: every law in model/index.json)

What it does, in order (all executable, nothing here is proved):

1. Scan every text field of every unit (title, Absatz, Nummer,
   Buchstabe ..., footnotes) for citation chains: "§ 823 Abs. 1
   Satz 2 Nr. 3 Buchstabe a", "§§ 3 bis 5", "Art. 74 Abs. 1 Nr. 11",
   "Anlage 1 Nummer 3", relative "Satz 1 Nummer 3", reversed
   "Absatz 2 des § 5", "Nummer 3 der Anlage 1".
2. Read the attribution after the chain: an abbreviation ("BGB"),
   a genitive name ("des Einkommensteuergesetzes"), "dieses
   Gesetzes", or a marker of a class that is out of scope (EU act,
   treaty, Landesrecht, repealed law, dated amending act, a generic
   "des Gesetzes" in a regulation, a pinned former version).
3. Resolve every target against the structural model: law, unit
   (labels with range expansion, anlageCtx), subdivision path
   (abs/nr/bst/dbst), repealed units and paths, and (separately,
   heuristic) the Satz count.

Footnotes, in-text footnotes and "(+++ ... +++)" notes are scanned
too, but their rows always get status outOfScope / class "note";
the verdict they would have had is kept in "noteStatus". So no
consumer can count a note as a fault of the law.
"""
import collections
import csv
import json
import os
import re
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import parse_gii  # noqa: E402
import lawnames   # noqa: E402

FAULT_STATUSES = ("unitMissing", "pathMissing", "repealedTarget", "satzMissing")

# ---------------------------------------------------------------- regexes

UNIT_KW = re.compile(
    r"(§§|§|Art\.|Artikeln|Artikels|Artikel|Anlagen|Anlage|Anl\.|"
    r"Anhänge|Anhängen|Anhangs|Anhang)(?![\w])")
UNIT_TYPE = {"§§": "para", "§": "para", "Art.": "art", "Artikeln": "art",
             "Artikels": "art", "Artikel": "art", "Anlagen": "anlage",
             "Anlage": "anlage", "Anl.": "anlage", "Anhänge": "anhang",
             "Anhängen": "anhang", "Anhangs": "anhang", "Anhang": "anhang"}

LEVEL_DEFS = [
    ("dbst", r"Doppelbuchstaben|Doppelbuchstabe|Doppelbuchst\."),
    ("tbst", r"Dreifachbuchstaben|Dreifachbuchstabe|Dreifachbuchst\."),
    ("bst", r"Buchstaben|Buchstabe|Buchst\.|lit\."),
    ("uabs", r"Unterabsätzen|Unterabsätze|Unterabsatzes|Unterabsatz|Unterabs\."),
    ("abs", r"Absätzen|Absätze|Absatzes|Absatz|Abs\."),
    ("hs", r"Halbsatzes|Halbsätze|Halbsatz|Halbs\.|Hs\."),
    ("satz", r"Sätzen|Sätze|Satzes|Satz"),
    ("lfdnr", r"laufenden\s+Nummern|laufenden\s+Nummer|laufende\s+Nummer|lfd\.\s?Nr\."),
    ("nr", r"Nummern|Nummer|Nrn\.|Nr\.|Ziffern|Ziffer|Ziff\."),
    ("alt", r"Alternativen|Alternative|Alt\.|Varianten|Variante|Var\."),
    ("unterabschn", r"Unterabschnitts|Unterabschnittes|Unterabschnitte|Unterabschnitt"),
    ("abschn", r"Abschnitts|Abschnittes|Abschnitte|Abschnitt|Abschn\."),
    ("teil", r"Teils|Teile|Teil"),
    ("kap", r"Kapitels|Kapitel"),
    ("tabelle", r"Tabellen|Tabelle"),
    ("spalte", r"Spalten|Spalte"),
    ("zeile", r"Zeilen|Zeile"),
    ("anstrich", r"Spiegelstrich|Anstrich|Gedankenstrich"),
    ("rn", r"Randnummer|Rn\."),
    ("regel", r"Regeln|Regel"),
]
LEVEL_RE = re.compile("|".join(f"(?P<{k}>{v})" for k, v in LEVEL_DEFS)
                      + r"(?![\w])")
RANK = {"teil": 0.1, "kap": 0.15, "abschn": 0.2, "unterabschn": 0.25,
        "tabelle": 0.3, "abs": 1, "uabs": 1.5, "satz": 2, "nr": 3,
        "bst": 4, "dbst": 5, "tbst": 6, "anstrich": 6.5, "hs": 7, "alt": 8,
        "spalte": 9, "zeile": 9.5, "rn": 9.8, "regel": 0.5, "lfdnr": 3}
PATH_LEVELS = ("abs", "nr", "bst", "dbst", "tbst")
REL_STARTERS = {"abs", "satz", "nr", "bst", "dbst", "tbst", "hs"}
REL_START_WORDS = re.compile(r"Ziffer|Ziffern|Ziff\.")

LABEL_RE = {
    "unit": re.compile(r"\d+(?:\.\d+[a-z]?)+(?![\wäöüß])"
                       r"|\d+(?:[a-z]{1,2}|\s[a-eg-z](?![\wäöüß.)]))?(?![\wäöüß])(?!\.\d)"
                       r"|[IVX]+(?![\wäöüß])"),
    "anlage": re.compile(r"\d+[a-z]?(?:\.\d+)*(?![\wäöüß])|[IVX]+\s?[A-D]?(?![\wäöüß])"
                         r"|[A-Z](?![\wäöüß.])"),
    "abs": re.compile(r"\d+[a-z]?(?:\.\d+)*(?![\wäöüß])"),
    "uabs": re.compile(r"\d+(?![\wäöüß])"),
    "satz": re.compile(r"\d+(?![\wäöüß])"),
    "hs": re.compile(r"\d+(?![\wäöüß])"),
    "alt": re.compile(r"\d+(?![\wäöüß])"),
    "lfdnr": re.compile(r"\d+[a-z]{0,2}(?:\.\d+[a-z]?)*(?![\wäöüß])"),
    "nr": re.compile(r"\d+[a-z]{0,2}(?:\.\d+[a-z]?)*(?![\wäöüß])(?!/)"
                     r"|[ivx]{1,4}(?![\wäöüß])"),
    "bst": re.compile(r"([a-z])\1?(?![\wäöüß])"),
    "dbst": re.compile(r"([a-z])\1(?![\wäöüß])"),
    "tbst": re.compile(r"([a-z])\1\1(?![\wäöüß])"),
    "other": re.compile(r"\d+[a-z]?(?:\.\d+)*(?![\wäöüß])|[IVX]+(?![\wäöüß])"
                        r"|[A-Z](?![\wäöüß.])"),
}

CONN_RE = re.compile(r"(,\s*(?:und|oder|sowie)?|und/oder|oder|und|sowie|"
                     r"bzw\.|beziehungsweise|u\.|bis\s+einschließlich|bis|–|-)"
                     r"(?=\s|$)|(,)")
FF_RE = re.compile(r"(ff\.|f\.)(?=\s|$|[,;)])")
ORD_RE = re.compile(r"(erster|zweiter|dritter|vierter|fünfter|letzter|"
                    r"erste|zweite|dritte|vierte|fünfte|letzte|ersten|zweiten|"
                    r"dritten|letzten)\s+(Halbsatz(?:es)?|Alternative|Variante|Fall(?:es)?)\b")
ART_WORD = re.compile(r"(des|der|dem|den|die|in|im)\s+")
MEASURE_RE = re.compile(
    r"\s*(Prozent|vom\s+Hundert|von\s+Hundert|v\.\s?H\.|%|Euro|Cent|Jahre|Jahren|"
    r"Jahr|Jahres|Monate|Monaten|Monat|Wochen|Woche|Tage|Tagen|Tag|"
    r"Kalendertage|Arbeitstage|Stunden|Stunde|Minuten|Sekunden|Kilogramm|Gramm|"
    r"Tonnen|Meter|Zentimeter|Millimeter|Kilometer|Liter|Hektar|Mal|Uhr|"
    r"Personen|Mitglieder|Stimmen|Punkte|Punkten|Grad|kg|g|m|cm|mm|km|t|l|ha|"
    r"Stück|Seiten|Exemplare|Prozentpunkte|DM|Mark)(?![\wäöüß])"
    r"|\.\s*(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|"
    r"November|Dezember)\b|\.\d{1,2}\.\d{2,4}")

# document identifiers: "BGBl. I Nr. 24", "(EU) Nr. 575/2013", "ABl. L 1"
DOCID_BEFORE = re.compile(
    r"(BGBl|Bundesgesetzbl\w*|Gesetzbl\w*|GBl|ABl|Amtsbl\w*|BAnz|Bundesanzeiger|"
    r"VkBl|MinBl\w*|Ministerialbl\w*|GMBl|RGBl|Drucksache|Drs|BR-Drs|BT-Drs|"
    r"Heft|Blatt|Ausgabe|Jahrgang|Band|Bd\.|Vordruck|Muster|Formblatt|"
    r"UN-Regelung|ECE-Regelung|Position|Tarifstelle|Kennzahl|Kennziffer|"
    r"Zolltarifnummer|Codenummer|Unterposition|Warennummer|TARIC|"
    r"DIN|ISO|EN|IEC|VDE|VDI|Az\.|Aktenzeichen)"
    r"[^;:()§]{0,28}$")
NORM_BEFORE = re.compile(r"(?<![\wäöüß])(DIN|EN|ISO|IEC|VDE|VDI|DVGW|ASTM|CEN|ECE)"
                         r"[^;:()§]{0,30}$")
EU_NUM_BEFORE = re.compile(r"\((EU|EG|EWG|Euratom|EGKS|GASP|JI)\)\s*$")

# attribution: internal
INTERNAL_RE = re.compile(
    r"(dieses|dieser|diesem)\s+(Gesetzes|Gesetzbuchs|Gesetzbuches|Buches|"
    r"Buchs|Verordnung|Rechtsverordnung|Anordnung|Bekanntmachung|Satzung|"
    r"Ordnung|Vertrages|Vertrags|Abkommens|Übereinkommens|Erlasses|Statuts|"
    r"Protokolls|Vereinbarung|Staatsvertrages|Richtlinie|Regelung|Teils|"
    r"Abschnitts|Abschnittes|Unterabschnitts|Kapitels|Titels|Artikels|"
    r"Gesetz|Gesetzbuch|Buch|Vertrag|Abkommen|Übereinkommen|Erlass)(?![\wäöüß])")
GENERIC_RE = re.compile(
    r"(des|der)\s+(Gesetzes|Verordnung|Rechtsverordnung|Anordnung|"
    r"Durchführungsverordnung|Bekanntmachung|Einführungsgesetzes|Grundgesetzes|"
    r"Ausführungsgesetzes|Änderungsgesetzes|Änderungsverordnung|Erlasses|"
    r"Mantelgesetzes|Stammgesetzes|Gesetzbuchs|Gesetzbuches|Buches)(?![\wäöüß])")
ANAPHORIC_RE = re.compile(
    r"((des|der)\s+(genannten|vorgenannten|vorstehend\s+genannten|"
    r"oben\s+genannten|vorbezeichneten|bezeichneten|betreffenden|jeweiligen|"
    r"jeweils\s+anzuwendenden|entsprechenden|einschlägigen|anzuwendenden|"
    r"zugrunde\s+liegenden|ermächtigenden|in\s+(?:\S+\s+){1,4}(?:genannten|bezeichneten|"
    r"geänderten|aufgeführten|erwähnten))|"
    r"desselben|derselben|jenes|jener)\s+"
    r"(Gesetzes|Verordnung|Rechtsverordnung|Anordnung|Vertrages|Vertrags|Abkommens|"
    r"Übereinkommens|Richtlinie|Bestimmung|Vorschrift|Satzung|Gesetzbuchs|"
    r"Gesetzbuches|Buches|Regelung|Bekanntmachung|Durchführungsverordnung)")
DATED_RE = re.compile(r"vom\s+\d{1,2}\.\s*(?:[A-ZÄÖÜ][a-zäöü]+|\d{1,2}\.)\s*\d{4}"
                      r"|v\.\s*\d{1,2}\.\s*\d{1,2}\.\s*\d{2,4}"
                      r"|vom\s+\d{1,2}\.\s*\d{1,2}\.\s*\d{2,4}")
EU_RE = re.compile(
    r"(der|des|dem|den)\s+(?:Delegierten\s+|delegierten\s+)?"
    r"(?:Verordnung|Richtlinie|Durchführungsverordnung|Durchführungsrichtlinie|"
    r"Entscheidung|Beschlusses|Rahmenbeschlusses|Empfehlung|"
    r"Durchführungsbeschlusses|Leitlinie)"
    r"\s*(?:\((EU|EG|EWG|Euratom|EGKS|GASP)\)|Nr\.\s*\d+/\d+|\d+/\d+/(?:EU|EG|EWG|Euratom|JI|GASP)"
    r"|\d{2,4}/\d+(?:/\w+)?\b|des\s+Rates|der\s+Kommission|des\s+Europäischen)")
EU_TREATY_RE = re.compile(
    r"(des|der)\s+(?:Vertrag(?:e)?s\s+(?:über\s+die\s+Arbeitsweise\s+der\s+Europäischen\s+Union|"
    r"über\s+die\s+Europäische\s+Union|zur\s+Gründung\s+der\s+Europäischen|"
    r"von\s+(?:Lissabon|Amsterdam|Nizza|Maastricht)|über\s+die\s+Europäische\s+Gemeinschaft)|"
    r"EG-Vertrag(?:e)?s|EWG-Vertrag(?:e)?s|Charta\s+der\s+Grundrechte|"
    r"Satzung\s+des\s+Europäischen|Zollkodex|Unionszollkodex|"
    r"Abkommens\s+über\s+den\s+Europäischen\s+Wirtschaftsraum|"
    r"Protokolls\s+(?:\(Nr\.\s*\d+\)\s+)?über\s+die\s+(?:Vorrechte|Satzung|Rolle)|"
    r"Kombinierten\s+Nomenklatur|Datenschutz-Grundverordnung)")
INTL_RE = re.compile(
    r"(des|der|dem)\s+(?:[A-ZÄÖÜ][\wäöüß.-]*(?:en|er|es|schen)\s+){0,3}"
    r"(?:[A-ZÄÖÜ][\wäöüß-]*(?:abkommens|übereinkommens|vertrag(?:e)?s|protokolls|"
    r"konvention|statuts|pakts|übereinkunft|charta)|"
    r"Abkommens|Übereinkommens|Vertrag(?:e)?s|Protokolls|"
    r"Konvention|Statuts|Notenwechsels|Pakts|Übereinkunft|Charta|Akte|"
    r"Regelungen|Ordnung\s+für\s+die\s+internationale|"
    r"Satzung\s+der\s+Vereinten|[\w-]*Codes?)(?![\wäöüß])")
LAND_RE = re.compile(
    r"(des|der|dem)\s+(?:[A-ZÄÖÜ][\wäöüß-]*(?:en|er)\s+)?(?:" + lawnames.LANDER_ADJ +
    r"\w*|Landes\w+|Landesverfassung|Verfassung\s+des\s+(?:Landes|Freistaates)|"
    r"Staatsvertrag(?:e)?s|\w+staatsvertrag(?:e)?s|Kommunalabgabengesetzes|"
    r"Gemeindeordnung|Kommunalverfassung|Bauordnung|Landkreisordnung|"
    r"Schulgesetzes|Polizeigesetzes|Hochschulgesetzes|Gesetzes\s+des\s+Landes)")
DDR_RE = re.compile(r"(der\s+(?:ehemaligen\s+)?Deutschen\s+Demokratischen\s+Republik|der\s+DDR|"
                    r"(?:des|der)\s+(?:Zivilgesetzbuch|Arbeitsgesetzbuch|Familiengesetzbuch)"
                    r"(?:e?s)?\s+der)")
OTHER_INSTR_RE = re.compile(
    r"(des|der)\s+(?:Satzung|Geschäftsordnung|Tarifvertrag(?:e)?s|Gesellschaftsvertrag(?:e)?s|"
    r"Dienstvereinbarung|Betriebsvereinbarung|Hauptsatzung|Gemeinsamen\s+Geschäftsordnung|"
    r"Leitlinien|Richtlinien|Grundsätze|Norm|Verwaltungsvorschrift|"
    r"Allgemeinen\s+Verwaltungsvorschrift|Vereinbarung|Rahmenvereinbarung|"
    r"Musterberufsordnung|Berufsordnung|Prüfungsordnung|Studienordnung|"
    r"Gebührenordnung|Benutzungsordnung|Verfahrensordnung|Dienstordnung|"
    r"Wahlordnung|Schiedsordnung)(?![\wäöüß])")
UNKNOWN_NAME_RE = re.compile(
    r"(des|der)\s+((?:[A-ZÄÖÜ][\wäöüß-]*(?:en|ten)\s+){0,3}"
    r"(?:[A-ZÄÖÜ][\wäöüß]*-\s+(?:und|oder)\s+)?"
    r"[A-ZÄÖÜ][\wäöüß-]*(?:gesetz(?:es)?|gesetzbuch(?:e?s)?|ordnung|verordnung|"
    r"abkommens|statuts|Gesetzes|Verordnung)(?![\wäöüß]))")
TITLE_CONT_RE = re.compile(r"\s+(über|zur|zum|zu|betreffend|für|vom|zwischen|"
                           r"des|der|von|auf|gegen|bei|mit|im|in\s+der\s+Fassung)\b")
FORMER_RE = re.compile(
    r"^[\s,]*(?:vom\s+\d{1,2}\.\s*\S+\s+\d{4}\s*)?(?:\([^()]{0,80}\)\s*)?(?:,\s*)?(?:jeweils\s+)?"
    r"(?:in\s+der\s+Fassung\s+(?:des|der)\s+(?:Gesetzes|Artikels|Verordnung\s+vom|"
    r"Gesetzes\s+vom)[^;]{0,80}?\d{4}|"
    r"in\s+(?:der|seiner|ihrer)\s+"
    r"(?!jeweils|jeweiligen|aktuellen|derzeit)(?:(?!Fassung)[^;]){0,90}?"
    r"(?:geltenden|gültigen|anzuwendenden|maßgeblichen|maßgebenden|gültig\s+gewesenen|"
    r"geltend\s+gewesenen|bisherigen|früheren|alten)\s+Fassung|"
    r"a\.\s?F\.|aF(?![\wäöüß])|alter\s+Fassung|in\s+der\s+(?:bis|vor)\s)")
MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember")
MONTH_NUM = {m: i + 1 for i, m in enumerate(MONTHS)}
DATE_AFTER_RE = re.compile(r"\s+vom\s+(\d{1,2})\.\s*(?:(" + "|".join(MONTHS) +
                           r")|(\d{1,2})\.)\s*(\d{4})")


def parse_date(m):
    d = int(m.group(1))
    mo = MONTH_NUM.get(m.group(2)) if m.group(2) else int(m.group(3))
    return f"{m.group(4)}-{mo:02d}-{d:02d}"


FASSUNG_VOM_RE = re.compile(r"^[\s,]*(?:vom\s+\d{1,2}\.\s*\S+\s+\d{4}\s*)?"
                            r"in\s+der\s+Fassung\s+vom\s+\d{1,2}\.\s*\S+\s+\d{4}")
TREATY_LAW_RE = re.compile(r"^(?:Gesetz|Verordnung)\s+zu\s+(?:dem|den|der)\s")
FORMER_NEEDS_DATE = re.compile(r"\d{4}|Inkrafttreten|Verkündung|Tag|bisherigen|früheren|"
                               r"alten|a\.\s?F\.|aF|alter|gewesenen")

AMEND_SENT_RE = re.compile(
    r"((?:wird|werden)\b[^.;]{0,250}?\b(?:ersetzt|eingefügt|gestrichen|angefügt|"
    r"vorangestellt|nachgestellt|neu\s+gefasst)\b|wie\s+folgt\s+(?:geändert|ergänzt)|"
    r"erhält\s+folgende\s+Fassung|(?:§|Artikel|Absatz|Satz|Nummer|Buchstabe)\s+"
    r"\S+\s+(?:wird|werden)\s+aufgehoben\b)")
NOTE_SPAN_RE = re.compile(r"\(\+\+\+.*?\+\+\+\)", re.S)

STARTER_RE = re.compile(
    r"(?<![\wäöüß-])(§|Art\.|Artikel|Anlage|Anl\.|Anhang|Anhänge|"
    r"Absatz|Absätze|Absatzes|Abs\.|Satz|Sätze|Satzes|Nummer|"
    r"Nummern|Nr\.|Nrn\.|Buchstabe|Buchstaben|"
    r"Buchst\.|Doppelbuchstabe|Doppelbuchstaben|Doppelbuchst\.|"
    r"Dreifachbuchstabe|Halbsatz|Halbs\.)")
LFD_ANY = re.compile(r"laufende[nr]?\s+Nummer|lfd\.\s?Nr\.")
LFD_BEFORE = re.compile(r"(?:laufende[nr]?|lfd\.)\s+$")
DOC_IMMEDIATE = re.compile(r"(?<![\wäöüß])(?:Gesetz|Gesetzes|Anordnung|Regelung|Richtlinie|"
                           r"Beschluss|Entscheidung|Empfehlung|Liste|Rundschreiben|"
                           r"Verfügung|Mitteilung|Verzeichnis|Formular|Merkblatt|"
                           r"Erlass|Tarifvertrag|Protokoll)\s+$")
REL_CONTAINER_AFTER = re.compile(
    r"\s+(?:des|der)\s+(?!Anlage|Anhang|Absatz|Absatzes|Satz|Satzes|Nummer|Buchstabe|"
    r"Gesetzes\b|Verordnung\b|Vorschrift\b|Bestimmung\b)[A-ZÄÖÜ][\wäöüß-]+")
STARTER_QUICK = re.compile(r"§|Art\.|Artikel|Anlage|Anl\.|Anhang|Absatz|Abs\.|"
                           r"Satz|Sätze|Nr\.|Nummer|Ziffer|Buchst|Halbs")
IVM_GAP = re.compile(r"\s*,?\s*(?:auch\s+|jeweils\s+|jeweils\s+auch\s+|und\s+)?"
                     r"(?:in\s+Verbindung\s+mit|i\.\s?V\.\s?m\.|insbesondere(?:\s+nach)?)"
                     r"\s*(?:den|dem|der|des)?\s*")
POSSESSIVE_RE = re.compile(r"(?<![\wäöüß])(?:seine[mnrs]?|ihre[mnrs]?|dessen|deren)\s+"
                           r"(?:\w+\s+)?$")
MENTION_RE = re.compile(r"(?<![\wäöüß])(?:des|der|dem|das|die|den|im|zum|zur|vom)\s+"
                        r"(?=[A-ZÄÖÜ])")
ABBR_MENTION_RE = re.compile(r"(?<![\wäöüß])[A-ZÄÖÜ][\wäöüß-]*[A-ZÄÖÜ][\wäöüß-]*"
                             r"(?: [IVX]+(?![\wäöüß]))?")
EU_MENTION_RE = re.compile(r"\((?:EU|EG|EWG|Euratom)\)|\d{2,4}/\d+/(?:EU|EG|EWG)|"
                           r"(?:Richtlinie|Verordnung)\s+(?:\(\w+\)\s+)?(?:Nr\.\s*)?\d+/\d+|"
                           r"AEUV|Delegierten\s+Verordnung|Durchführungsverordnung\s+\(EU\)")
UNKNOWN_MENTION_RE = re.compile(
    r"(?:[A-ZÄÖÜ][\wäöüß]*-\s+und\s+)?[A-ZÄÖÜ][\wäöüß/-]*(?:gesetz|gesetzes|gesetzbuch|gesetzbuchs|"
    r"gesetzbuches|verordnung|ordnung|richtlinie|abkommens?|übereinkommens?|vertrag|"
    r"vertrages|vertrags|statuts?)(?![\wäöüß])")
INTL_MENTION_RE = re.compile(r"(?<![\wäöüß])[A-ZÄÖÜ][\wäöüß-]*(?:[Üü]bereinkommen|[Aa]bkommen|"
                             r"[Kk]onvention)s?(?![\wäöüß])")
ABBR_TOKEN_RE = re.compile(r"[A-ZÄÖÜ0-9][\wÄÖÜäöüß\-/.]*")
ABBR_SHAPE = re.compile(r"^(?=.*[A-ZÄÖÜ].*[A-ZÄÖÜ])[A-ZÄÖÜ][\wÄÖÜäöüß\-/]*$"
                        r"|^[A-ZÄÖÜ][a-zäöüß]+[A-ZÄÖÜ][\wäöüß]*$"
                        r"|^[A-ZÄÖÜ][a-zäöü]*(?:G|V|O|VO|StV)$")
NOT_ABBR = {"EU", "EG", "EWG", "DDR", "GmbH", "AG", "KG", "OHG", "UG", "SE", "SCE",
            "EWIV", "DIN", "EN", "ISO", "IEC", "CE", "UN", "OECD", "NATO", "UNO",
            "BGBl", "ABl", "BAnz", "VkBl", "RGBl", "GBl", "MinBl", "I", "II", "III",
            "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV",
            "BMF", "BMJ", "BMI", "BMG", "BMAS", "IHK", "HWK", "KfW", "BaFin",
            "BfArM", "PEI", "RKI", "BSI", "BKA", "BND", "BfV", "ICAO", "IMO",
            "WHO", "CO", "CO2", "NOx", "SO2", "PM", "USA", "EUR", "Euro", "Satz",
            "Nr", "Abs", "Art", "Absatz", "Nummer", "Buchstabe", "Anlage",
            "Halbsatz", "In", "Im", "Die", "Der", "Das", "Den", "Dem", "Des",
            "Für", "Bei", "Nach", "Von", "Zu", "Zur", "Zum", "Auf", "Aus",
            "Mit", "Ab", "Bis", "Als", "Wenn", "Soweit", "Sofern", "Ist", "Sind",
            "Wird", "Werden", "Gilt", "Gelten", "Hat", "Haben", "Kann", "Können",
            "Darf", "Dürfen", "Muss", "Müssen", "Soll", "Sollen", "Ein", "Eine",
            "Einer", "Eines", "Einem", "Einen", "Abweichend", "Unbeschadet",
            "Satz1", "PDF", "XML", "IT", "KI", "TV", "PKW", "LKW", "Kfz",
            "MwSt", "UStIdNr", "IBAN", "BIC", "SEPA", "ID", "EDV", "GPS", "SMS",
            "BIP", "EWR", "EFTA", "WTO", "IAO", "ILO", "UNESCO", "UNICEF"}
LAND_CODES = re.compile(r"\s+(NRW|NW|Bln|BE|BW|BY|Bay|Bbg|BB|Brem|HB|HH|Hmb|He|HE|"
                        r"Hess|MV|M-V|Nds|NI|RP|RhPf|Saar|SL|Sachs|SN|LSA|ST|SH|"
                        r"S-H|Thür|TH|Th)\b")



# ---------------------------------------------------------------- helpers

def ws(text, pos):
    n = len(text)
    while pos < n and text[pos] in " \t\n ":
        pos += 1
    return pos


def norm_unit_label(lab):
    lab = re.sub(r"\s+", "", lab)
    return lab


def anlage_key(lab):
    """Normalise an Anlage designation: '1 (zu § 2)' -> '1', '(zu § 3)' -> ''."""
    lab = (lab or "").strip()
    m = re.match(r"^(\d+[a-zA-Z]?(?:\.\d+)*|[IVX]+\s?[A-D]?|[A-Z])(?![\wäöüß])", lab)
    if m:
        return re.sub(r"\s+", "", m.group(1))
    return ""


def item_level(lab):
    if re.fullmatch(r"\d+[a-z]{0,2}(?:\.\d+[a-z]?)*", lab):
        return "nr"
    if re.fullmatch(r"([a-z])\1\1", lab):
        return "tbst"
    if re.fullmatch(r"([a-z])\1", lab):
        return "dbst"
    if re.fullmatch(r"[a-z]", lab):
        return "bst"
    return None


def path_str(levels):
    return "/".join(f"{k}:{v}" for k, v in levels if k in PATH_LEVELS)


SENT_ABBR = re.compile(
    r"(?:\b(?:Abs|Nr|Nrn|Art|S|Buchst|Doppelbuchst|Ziff|bzw|vgl|ff|f|z|B|d|h|u|a|i|V|m|v|"
    r"Halbs|Alt|lit|ca|evtl|ggf|einschl|insbes|sog|usw|etc|Anl|Bek|BGBl|RGBl|ABl|Kap|Tz|"
    r"Rn|Abschn|Unterabs|Dr|Prof|St|Bd|Mio|Mrd|geb|gem|zzgl|abzgl|inkl|Std|Min|max|min|"
    r"Tab|Abb|Gew|Vol|lfd|Anm|Fn|Hs|Var|Pos|Gr|Kl|Nds|Bln|Hess|Bay|Bbg|Sachs|Thür|Brem|"
    r"Hmb|Schl|Holst|Westf|Württ|Bad|Rheinl|Pf|Ges|Verw|Bundesgesetzbl|Reg|Bl|Sp|Ziffn|"
    r"jew|ggfs|o|e|g|Ltd|Inc|Co|Corp|Nachf|Ver|Verf|Verz|Ord|zul|geänd|Vers|Abschl|"
    r"Gem|Bekl|Kl|Sa|So|Mo|Di|Mi|Do|Fr|Mill|Ztr|Pfd|Kfz|Pkw|Lkw|lt|zz|zzt|Anh|Anlg)"
    r"|\b[A-ZÄÖÜ])\.$")


def count_sentences(text):
    """Executable heuristic: number of sentences in the full text of an
    Absatz (nested list text included). A sentence ends at '.', '?' or
    '!' followed by a capital letter, '§' or '„', unless the word
    before the stop is a known abbreviation, an initial, or a number
    that is a date or ordinal rather than the end of a citation.
    List labels ("1.", "a)") never start a sentence, so a list of
    full sentences can only raise the count (the check that uses it,
    satzMissing, is then less likely to fire, not more)."""
    t = NOTE_SPAN_RE.sub(" ", text or "").strip()
    if not t:
        return 0
    n = 1
    for m in re.finditer(r"([.?!])\s+(?=[A-ZÄÖÜ§„(\"])", t):
        before = t[max(0, m.start() - 60): m.start() + 1]
        if m.group(1) == "." and SENT_ABBR.search(before):
            continue
        if m.group(1) == "." and re.search(r"\d\.$", before):
            after = t[m.end():m.end() + 12]
            if any(after.startswith(mo) for mo in MONTHS):
                continue
            mnum = re.search(r"(\S+)\s+(\d+)\.$", before)
            num = re.search(r"(\d+)\.$", before).group(1)
            prev = mnum.group(1) if mnum else ""
            if len(num) == 4:
                pass  # a year ends the sentence
            elif not re.match(r"^(§§?|Nr\.|Nrn\.|Nummer|Nummern|Satz|Sätze|Absatz|Absätze|"
                              r"Abs\.|Artikel|Art\.|Anlage|Halbsatz|Ziffer|und|bis|oder|"
                              r"sowie|Buchst\.|Kapitel|Teil|Abschnitt|Prozent|Spalte|"
                              r"Zeile|Tabelle|.*,)$", prev):
                continue
        n += 1
    return n


def abs_labels(u):
    """Effective Absatz label of every entry of u['absaetze']: an
    unlabelled paragraph continues the previous Absatz; a first
    unlabelled paragraph followed by '(2)' with no '(1)' is Absatz 1
    (GII sometimes omits the '(1)')."""
    labs = [a["label"] for a in u["absaetze"]]
    out = []
    cur = None
    implicit_one = (labs and not labs[0] and "2" in labs and "1" not in labs
                    and labs.index("2") == next(i for i, x in enumerate(labs) if x))
    for i, lab in enumerate(labs):
        if lab:
            cur = lab
        elif implicit_one and cur is None:
            out.append(("1", True))
            continue
        out.append((cur, False))
    return out


# ---------------------------------------------------------------- segments

def iter_segments(law):
    """Yield every text field to scan, with its location."""
    for u in law["units"]:
        if u["type"] == "inhalt":
            continue
        base = {"unit": u["id"], "label": u["label"], "utype": u["type"],
                "anlageCtx": u["anlageCtx"]}
        if u.get("title"):
            yield dict(base, path=[], fieldPath="title", text=u["title"], note=None)
        eff = abs_labels(u)
        for i, a in enumerate(u["absaetze"]):
            cur, implicit = eff[i]
            path = [("abs", cur)] if cur else []
            if a["label"] or implicit:
                fp = f"abs:{cur}"
            else:
                fp = (f"abs:{cur}/" if cur else "") + f"p:{i}"
            yield dict(base, path=path, fieldPath=fp, text=a["text"], note=None)

            def walk(items, path, fp):
                for j, it in enumerate(items):
                    lvl = item_level(it["label"])
                    if lvl:
                        p2 = path + [(lvl, it["label"])]
                        f2 = (fp + "/" if fp else "") + f"{lvl}:{it['label']}"
                    else:
                        p2 = path
                        f2 = (fp + "/" if fp else "") + f"item:{j}"
                    yield dict(base, path=p2, fieldPath=f2, text=it["text"], note=None)
                    yield from walk(it["items"], p2, f2)
            yield from walk(a["items"], path, fp)
        if u.get("footnotes"):
            yield dict(base, path=[], fieldPath="fn", text=u["footnotes"], note="footnote")
        if u.get("textFootnotes"):
            yield dict(base, path=[], fieldPath="tfn", text=u["textFootnotes"],
                       note="textFootnote")
    head = {"unit": None, "label": "", "utype": "head", "anlageCtx": None}
    if law.get("footnotes"):
        yield dict(head, path=[], fieldPath="lawfn", text=law["footnotes"], note="lawNote")


# ---------------------------------------------------------------- structure

TEXT_NR = re.compile(r"(?:^|(?<=\s))(\d+[a-z]?(?:\.\d+)*)\.(?=\s)(?!\s+(?:"
                     + "|".join(MONTHS) + r"))")
TEXT_DEC = re.compile(r"(?<!\S)(\d+(?:\.\d+)+)\.?(?=\s)")
TEXT_BST = re.compile(r"(?:^|(?<=\s))([a-z]{1,3})\)(?=\s)")


def build_struct(law):
    """Compact structure of a law for resolving targets."""
    keys = collections.defaultdict(list)
    units = {}
    for u in law["units"]:
        t = u["type"]
        info = {"rep": u["repealed"], "type": t}
        if t in ("para", "art"):
            for lab in (u["labels"] or [u["label"]]):
                keys[(u["anlageCtx"], t, norm_unit_label(lab))].append(u["id"])
                m = re.match(r"^([IVX]+|\d+[a-z]?)\s*§\s*(\S+)$", lab)
                if t == "art" and m:
                    g = (u["anlageCtx"], "art", m.group(1))
                    if u["id"] not in keys[g]:
                        keys[g].append(u["id"])
        elif t == "anlage":
            labs = u["labels"] or [u["label"]]
            for lab in labs:
                keys[(None, "anlage", anlage_key(lab))].append(u["id"])
        elif t == "other" and re.match(r"^Anhang", u["enbez"] or ""):
            lab = re.sub(r"^Anhang\s*", "", u["enbez"])
            keys[(None, "anhang", anlage_key(lab))].append(u["id"])
        if u["anlageCtx"]:
            m = re.match(r"^Anlagen?\s*(.*)$", u["anlageCtx"])
            if m:
                k = (None, "anlage", anlage_key(m.group(1)))
                if not keys.get(k):
                    keys[k].append(u["id"])
        # paths, repealed paths, Satz counts, list labels seen in text
        paths, rpaths, satz, tlabels = set(), set(), {}, {}
        eff = abs_labels(u)
        numbered = any(lab for lab, _ in eff)
        full = collections.defaultdict(list)
        recmax = {}

        def walk(items, prefix):
            for it in items:
                lvl = item_level(it["label"])
                if not lvl:
                    walk(it["items"], prefix)
                    continue
                p = (prefix + "/" if prefix else "") + f"{lvl}:{it['label']}"
                paths.add(p)
                if parse_gii.WEGGEFALLEN.match(it["text"] or "") and not it["items"]:
                    rpaths.add(p)
                walk(it["items"], p)
        for i, a in enumerate(u["absaetze"]):
            cur = eff[i][0]
            prefix = f"abs:{cur}" if cur else ""
            if cur and (a["label"] or eff[i][1]):
                paths.add(prefix)
                if parse_gii.WEGGEFALLEN.match(a["text"] or "") and not a["items"]:
                    rpaths.add(prefix)
            walk(a["items"], prefix)
            full[prefix].append(a.get("fulltext") or a["text"])
            if a.get("satzMax"):
                recmax[prefix] = max(recmax.get(prefix, 0), a["satzMax"])
        for k, v in full.items():
            txt = " ".join(v)
            satz[k] = recmax.get(k) or count_sentences(txt)
            tl = set(TEXT_NR.findall(txt)) | set(TEXT_BST.findall(txt)) | \
                set(TEXT_DEC.findall(txt))
            if tl:
                tlabels[k] = tl
        info.update(paths=paths, rpaths=rpaths, satz=satz, numbered=numbered,
                    tlabels=tlabels, satzExact=bool(recmax))
        units[u["id"]] = info
    return {"slug": law["slug"], "kind": law["kind"], "keys": dict(keys),
            "units": units, "title": law["title"]}


# ---------------------------------------------------------------- the parser

class NameTable:
    def __init__(self, table):
        self.abbr = table["abbr"]
        self.names = table["names"]
        self.rep_names = table["repealedNames"]
        self.rep_abbr = table["repealedAbbr"]
        self.eu_abbr = set(table["euAbbr"])
        self.intl_abbr = set(table["intlAbbr"])
        self.by_first = collections.defaultdict(list)
        for k in list(self.names) + list(self.rep_names):
            self.by_first[k.split(" ", 1)[0]].append(k)
        for v in self.by_first.values():
            v.sort(key=len, reverse=True)
        self.abbr_max_tokens = max((k.count(" ") + 1 for k in self.abbr), default=1)
        self.generic_first = {"gesetzes", "gesetz", "verordnung", "bekanntmachung",
                              "anordnung", "erlasses", "erlass", "vertrages",
                              "vertrags", "abkommens", "übereinkommens", "satzung",
                              "ordnung", "rechtsverordnung", "zweite", "zweiten",
                              "erste", "ersten", "dritte", "dritten", "allgemeine",
                              "allgemeinen", "durchführungsverordnung"}

    def match_name(self, text, pos):
        """Longest table name starting at text[pos:]. Returns
        (slugs|None, repealedAbbr|None, end, matchedText) or None."""
        window = text[pos:pos + 400]
        wf = lawnames.fold(window)
        first = wf.split(" ", 1)[0] if wf else ""
        first = re.sub(r"[^\wäöüß\-]+$", "", first)
        cands = self.by_first.get(first, [])
        for k in cands:
            if not wf.startswith(k):
                continue
            nxt = wf[len(k):len(k) + 1]
            if nxt and (nxt.isalnum() or nxt in "-"):
                continue
            # a generic head ("Gesetzes über ...") must not be the prefix of
            # a longer title that is not in the table
            nwords = k.count(" ") + 1
            end = pos
            toks = list(re.finditer(r"\S+", window))
            if len(toks) < nwords:
                continue
            last = toks[nwords - 1]
            # the last token may carry trailing punctuation
            lt = last.group(0)
            klast = k.rsplit(" ", 1)[-1]
            cut = len(lt)
            while cut > 0 and lawnames.fold(lt[:cut]) != klast:
                cut -= 1
            if cut == 0:
                cut = len(lt)
            end = pos + last.start() + cut
            if first in self.generic_first:
                rest = text[end:end + 60]
                mcont = re.match(r"\s+(und|über|zur|zum|sowie)\s+(\S+)", rest)
                if mcont and not re.match(r"(§|Art|Artikel|Anlage|der|des|den|dem|die|"
                                          r"Fassung|jeweils|geltenden)", mcont.group(2)):
                    continue
            if k in self.names:
                return self.names[k], None, end, text[pos:end]
            return None, self.rep_names[k], end, text[pos:end]
        return None

    def match_abbr(self, text, pos):
        """Abbreviation at pos. Returns (kind, value, end, matched) where
        kind is 'law' (value = slugs), 'repealed', 'eu', 'intl'."""
        toks = []
        p = pos
        for _ in range(self.abbr_max_tokens + 1):
            m = ABBR_TOKEN_RE.match(text, p)
            if not m:
                break
            toks.append(m)
            p2 = ws(text, m.end())
            if p2 == m.end():
                break
            p = p2
        for n in range(len(toks), 0, -1):
            s = text[pos:toks[n - 1].end()]
            for cand in (s, s.rstrip(".,;:)")):
                cand = re.sub(r"\s+", " ", cand)
                if not cand:
                    continue
                end = pos + len(s) - (len(s) - len(s.rstrip(".,;:)")) if cand != s else 0)
                if cand in self.abbr:
                    return "law", self.abbr[cand], end, cand
                if cand in self.rep_abbr:
                    return "repealed", cand, end, cand
                if cand in self.eu_abbr:
                    return "eu", cand, end, cand
                if cand in self.intl_abbr:
                    return "intl", cand, end, cand
        return None


class Finder:
    def __init__(self, names, law):
        self.T = names
        self.law = law
        self.slug = law["slug"]
        self.is_vo = law["kind"] == "verordnung"
        self.unit_ctx = {}
        self.unit_last = {}
        self.unit_lfd = set()

    # -- labels
    def read_labels(self, text, pos, kind):
        """Read 'L (conn L)*' at pos. Returns (labels, end) where labels is a
        list of (label, rangeFlag, innerFlag, ff)."""
        rx = LABEL_RE[kind if kind in LABEL_RE else "other"]
        out = []
        p = ws(text, pos)
        m = rx.match(text, p)
        if not m or self.measure_follows(text, m.end()):
            return [], pos
        out.append([m.group(0), False, False, False])
        end = m.end()
        while True:
            q = ws(text, end)
            mf = FF_RE.match(text, q)
            if mf:
                out[-1][3] = True
                end = mf.end()
                q = ws(text, end)
            mc = CONN_RE.match(text, q)
            if not mc:
                break
            conn = mc.group(0).strip(" ,") or ","
            q2 = ws(text, mc.end())
            m2 = rx.match(text, q2)
            if not m2 or self.measure_follows(text, m2.end()):
                break
            if big_jump(kind, out[-1][0], m2.group(0)):
                # "§§ 16, 18a Satz 1, 27 und 28": 27 is a §, not a Satz
                break
            mlv = LEVEL_RE.match(text, ws(text, m2.end()))
            if mlv and kind in RANK and RANK[mlv.lastgroup] <= 1 < RANK[kind]:
                # "Satz 5, 178 Absatz 3": 178 is a new §, not a Satz
                break
            # "Satz 1 und 2 Nr. 3": fine; but "§ 5 und 6 Monate" rejected above
            if conn in ("bis", "bis einschließlich", "–", "-"):
                a, b = out[-1][0], m2.group(0)
                out[-1][1] = True
                inner = expand_range(a, b, kind)
                for x in inner:
                    out.append([x, True, True, False])
                out.append([b, True, False, False])
            else:
                if conn in ("–", "-"):
                    break
                out.append([m2.group(0), False, False, False])
            end = m2.end()
        return out, end

    @staticmethod
    def measure_follows(text, pos):
        return bool(MEASURE_RE.match(text, pos))

    # -- one chain
    def parse_chain(self, text, start):
        """Parse a citation chain beginning at `start`.
        Returns (frames, end) or None.

        A frame is one target: unit (type, label) or None for a relative
        citation, plus subdivision levels. Labels joined by 'und', ',',
        'bis' ... become sibling frames. A level keyword directly after
        a label goes into the same frame ("Abs. 1 Satz 2"); after a
        connector it opens a sibling under the same unit ("Abs. 1 Satz 2
        und Abs. 3"). An attribution ("BGB", "des X") applies to every
        non-relative frame of the sub-chain before it."""
        frames = []
        cur = []            # frame indices of the open sub-chain
        closed = []         # frame indices whose sub-chain had an attribution
        pos = start
        first = True
        pending_range = False
        group = 0
        while True:
            p = ws(text, pos)
            mu = UNIT_KW.match(text, p)
            ml = None if mu else LEVEL_RE.match(text, p)
            if mu:
                r = self.read_unit(text, mu)
                if not r:
                    break
                utype, labels, lend = r
                if pending_range and cur and frames[cur[-1]]["unit"] \
                        and frames[cur[-1]]["unit"][0] == utype and len(labels) == 1:
                    prev = frames[cur[-1]]
                    prev["range"] = True
                    for x in expand_range(prev["unit"][1], labels[0][0], "unit"):
                        frames.append(self.new_frame(utype, x, True, True, False))
                        cur.append(len(frames) - 1)
                    labels[0][1] = True
                pending_range = False
                group += 1
                for i in cur:
                    frames[i].setdefault("group", group - 1)
                for lab, rng, inner, ff in labels:
                    frames.append(self.new_frame(utype, lab, rng, inner, ff))
                    frames[-1]["group"] = group
                    cur.append(len(frames) - 1)
                pos = lend
            elif ml:
                lvl = ml.lastgroup
                labels, lend = self.read_labels(text, ml.end(), lvl)
                if not labels:
                    break
                base = frames[cur[-1]] if cur else None
                if first or base is None:
                    # a new relative citation
                    if lvl not in REL_STARTERS:
                        break
                    frames.append(self.new_frame(None, None, False, False, False))
                    cur.append(len(frames) - 1)
                    self.attach(frames, cur, lvl, labels)
                else:
                    # sibling under the same unit (or relative again)
                    nf = self.new_frame(base["unit"][0] if base["unit"] else None,
                                        base["unit"][1] if base["unit"] else None,
                                        False, False, False)
                    nf["levels"] = self.prefix_before(base["levels"], lvl)
                    nf["reversed"] = base["reversed"]
                    frames.append(nf)
                    cur.append(len(frames) - 1)
                    self.attach(frames, cur, lvl, labels)
                pos = lend
            else:
                break
            first = False
            pos = self.read_deeper(text, pos, frames, cur)
            pos = self.read_reversed(text, pos, frames, cur)
            attr, aend = self.read_attribution(text, pos)
            if attr:
                last_group = frames[cur[-1]].get("group") if cur else None
                for i in cur:
                    if frames[i]["unit"] is None and attr["kind"] != "internal":
                        frames[i]["relAttr"] = attr
                    if frames[i]["unit"] is not None and frames[i]["attr"] is None:
                        frames[i]["attr"] = attr
                        if frames[i].get("group") != last_group:
                            frames[i]["attrShared"] = True
                pos = aend
                closed += cur
                cur = []
            # connector + another unit or level keyword continues the chain
            action = None
            while True:
                p = ws(text, pos)
                mc = CONN_RE.match(text, p)
                if not mc:
                    break
                q = ws(text, mc.end())
                ma = re.match(r"(des|der|den|dem|die)\s+", text[q:q + 8])
                q2 = q + ma.end() if ma else q
                conn = mc.group(0).strip(" ,") or ","
                if UNIT_KW.match(text, q2):
                    pending_range = conn in ("bis", "bis einschließlich")
                    pos = q2
                    action = "unit"
                    break
                last = (cur + closed)[-1] if (cur + closed) else None
                last_unit = frames[last]["unit"] if last is not None else None
                mnum = LABEL_RE["unit"].match(text, q2)
                nxt_lv = LEVEL_RE.match(text, ws(text, mnum.end())) if mnum else None
                deepest = frames[last]["levels"][-1] if last is not None and \
                    frames[last]["levels"] else None
                if (mnum and not ma and last_unit and last_unit[0] in ("para", "art")
                        and deepest
                        and ((nxt_lv and RANK[nxt_lv.lastgroup] <= 1)
                             or big_jump(deepest[0], deepest[1], mnum.group(0)))
                        and conn not in ("bis", "bis einschließlich", "–", "-")):
                    # "§ 171 Absatz 5 Satz 5, 178 Absatz 3": a new § of the list
                    frames.append(self.new_frame(last_unit[0], mnum.group(0), False, False,
                                                 False))
                    cur.append(len(frames) - 1)
                    pos = self.read_deeper(text, mnum.end(), frames, cur)
                    attr, aend = self.read_attribution(text, pos)
                    if attr:
                        for i in cur:
                            if frames[i]["unit"] is None and attr["kind"] != "internal":
                                frames[i]["relAttr"] = attr
                            if frames[i]["unit"] is not None and frames[i]["attr"] is None:
                                frames[i]["attr"] = attr
                        pos = aend
                        closed += cur
                        cur = []
                    continue
                ml = LEVEL_RE.match(text, q2)
                if ml and not ma:
                    if not cur and ml.lastgroup not in REL_STARTERS:
                        break
                    if not cur:
                        first = True     # after "§ 5 BGB und Absatz 2": relative
                    pos = q2
                    action = "level"
                break
            if action is None:
                break
        if not frames:
            return None
        return frames, pos

    def read_unit(self, text, mu):
        kw = mu.group(1)
        utype = UNIT_TYPE[kw]
        lkind = "anlage" if utype in ("anlage", "anhang") else "unit"
        labels, lend = self.read_labels(text, mu.end(), lkind)
        if not labels:
            if kw in ("Anlage", "Anhang"):
                # bare "Anlage" only with "zu diesem Gesetz" / "zu § 3"
                mz = re.match(r"\s+(zu\s+(?:diesem|dieser|§|Artikel|den)\b|"
                              r"dieses\s+Gesetzes|dieser\s+Verordnung)",
                              text[mu.end():mu.end() + 40])
                if not mz:
                    return None
                labels, lend = [["", False, False, False]], mu.end()
            else:
                return None
        if utype == "art" and len(labels) == 1:
            mc = re.match(r"\s*(§§?)\s*", text[lend:lend + 6])
            if mc:
                sub, send = self.read_labels(text, lend + mc.end(), "unit")
                if sub:
                    art = labels[0][0]
                    labels = [[f"{art} § {x[0]}", x[1], x[2], x[3]] for x in sub]
                    lend = send
        if utype in ("anlage", "anhang"):
            mz = re.match(r"\s+(?:zu|zum|zur)\s+(?:den\s+)?(§§?|Artikeln?|Art\.)\s*"
                          r"\d+[a-z]?(?:\s+(?:Abs\.|Absatz|Satz|Nr\.|Nummer)\s*\d+[a-z]?)*",
                          text[lend:lend + 80])
            if mz:
                lend += mz.end()
        return utype, labels, lend

    @staticmethod
    def prefix_before(levels, lvl):
        out = []
        for k, v in levels:
            if RANK[k] >= RANK[lvl]:
                break
            out.append((k, v))
        return out

    def read_deeper(self, text, pos, frames, cur):
        while cur:
            p = ws(text, pos)
            mo = ORD_RE.match(text, p)
            if mo:
                pos = mo.end()
                continue
            ml = LEVEL_RE.match(text, p)
            if not ml:
                break
            labels, lend = self.read_labels(text, ml.end(), ml.lastgroup)
            if not labels:
                break
            self.attach(frames, cur, ml.lastgroup, labels)
            pos = lend
        return pos

    def read_reversed(self, text, pos, frames, cur):
        """'Absatz 2 des § 5', 'Nummer 3 der Anlage 1', 'Satz 1 des Absatzes 3'."""
        if not cur or frames[cur[-1]]["unit"] is not None:
            return pos
        p = ws(text, pos)
        mrev = re.match(r"(des|der)\s+", text[p:p + 6])
        if not mrev:
            return pos
        q = p + mrev.end()
        mu = UNIT_KW.match(text, q)
        if mu:
            r = self.read_unit(text, mu)
            if not r:
                if mu.group(1) not in ("Anlage", "Anhang", "Anhangs"):
                    return pos
                # "Nummer 3 der Anlage", "Teil A des Anhangs"
                r = (UNIT_TYPE[mu.group(1)], [["", False, False, False]], mu.end())
            utype, labels, lend = r
            if len(labels) != 1:
                return pos
            for i in cur:
                if frames[i]["unit"] is None:
                    frames[i]["unit"] = (utype, labels[0][0])
                    frames[i]["reversed"] = True
            pos = lend
            # "Satz 2 des § 5 Absatz 1" (rare): levels of the unit
            p2 = ws(text, pos)
            ml = LEVEL_RE.match(text, p2)
            if ml and ml.lastgroup in PATH_LEVELS:
                labs, lend2 = self.read_labels(text, ml.end(), ml.lastgroup)
                if len(labs) == 1:
                    for i in cur:
                        lv = frames[i]["levels"]
                        if all(RANK[k] > RANK[ml.lastgroup] for k, _ in lv):
                            frames[i]["levels"] = [(ml.lastgroup, labs[0][0])] + lv
                    pos = lend2
            return pos
        ml = LEVEL_RE.match(text, q)
        if ml and ml.lastgroup in PATH_LEVELS:
            labs, lend = self.read_labels(text, ml.end(), ml.lastgroup)
            if len(labs) == 1:
                done = False
                for i in cur:
                    lv = frames[i]["levels"]
                    if all(RANK[k] > RANK[ml.lastgroup] for k, _ in lv):
                        frames[i]["levels"] = [(ml.lastgroup, labs[0][0])] + lv
                        done = True
                if done:
                    pos = lend
                    # and maybe "des § 5" after that
                    return self.read_reversed(text, pos, frames, cur)
        return pos

    @staticmethod
    def new_frame(utype, label, rng, inner, ff):
        return {"unit": (utype, label) if utype else None, "levels": [],
                "range": rng, "inner": inner, "ff": ff, "attr": None,
                "reversed": False}

    def attach(self, frames, cur, lvl, labels):
        """Put level labels on the last frame of the sub-chain; labels
        after the first become sibling frames."""
        base = frames[cur[-1]]
        grp = base.get("group")
        prefix = list(base["levels"])
        for j, (lab, rng, inner, ff) in enumerate(labels):
            if j == 0:
                base["levels"].append((lvl, lab))
                base["range"] = base["range"] or rng
                base["inner"] = base["inner"] or inner
                base["ff"] = base["ff"] or ff
                continue
            nf = self.new_frame(base["unit"][0] if base["unit"] else None,
                                base["unit"][1] if base["unit"] else None,
                                rng, inner, ff)
            nf["levels"] = prefix + [(lvl, lab)]
            nf["reversed"] = base["reversed"]
            if grp is not None:
                nf["group"] = grp
            frames.append(nf)
            cur.append(len(frames) - 1)

    # -- attribution
    def read_attribution(self, text, pos):
        """What instrument the sub-chain belongs to. Returns (attr, end).
        A law name followed by "vom <date>" records the date, so a citation
        of an older law of the same name can be told apart."""
        attr, end = self._read_attribution(text, pos)
        if attr and attr["kind"] == "law":
            md = DATE_AFTER_RE.match(text, end)
            if md:
                d = parse_date(md)
                if d:
                    attr = dict(attr, dated=d)
        return attr, end

    def _read_attribution(self, text, pos):
        T = self.T
        p = ws(text, pos)
        rest = text[p:p + 400]
        if not rest:
            return None, pos
        # explicit internal
        m = INTERNAL_RE.match(rest)
        if m:
            noun = m.group(2)
            title = self.law.get("title") or ""
            if re.match(r"(Vertrag|Abkommen|Übereinkommen|Protokoll|Statut|Vereinbarung|"
                        r"Staatsvertrag)", noun):
                stem = re.sub(r"e?s$", "", noun)
                if not (stem in title and self.law.get("hasArt")):
                    return ({"kind": "oos", "cls": "international", "text": m.group(0)},
                            p + m.end())
            elif (noun in ("Verordnung", "Rechtsverordnung") and self.law["kind"] == "gesetz") or \
                    (noun.startswith("Gesetz") and self.law["kind"] == "verordnung"):
                # "dieser Verordnung" in a Gesetz points at a regulation named
                # before it (often an EU act)
                return {"kind": "demonstrative", "text": m.group(0)}, p + m.end()
            return {"kind": "internal", "text": m.group(0)}, p + m.end()
        m = re.match(r"(?:zu|zum|zur)\s+(?:diesem|dieser)\s+(Gesetz|Verordnung|"
                     r"Anordnung|Bekanntmachung|Abkommen|Vertrag|Übereinkommen)\b", rest)
        if m:
            return {"kind": "internal", "text": m.group(0)}, p + m.end()
        # abbreviation directly after the chain
        if rest[:1].isupper() or rest[:1].isdigit():
            ab = T.match_abbr(text, p)
            if ab:
                kind, val, end, matched = ab
                if kind == "law" and matched == "VO":
                    return {"kind": "oos", "cls": "generic", "text": matched}, end
                if kind == "law":
                    mland = LAND_CODES.match(text, end)
                    if mland:
                        return ({"kind": "oos", "cls": "landesrecht",
                                 "text": text[p:mland.end()]}, mland.end())
                    return {"kind": "law", "slugs": val, "text": matched}, end
                if kind == "repealed":
                    return {"kind": "oos", "cls": "repealedLaw", "text": matched}, end
                if kind == "eu":
                    return {"kind": "oos", "cls": "eu", "text": matched}, end
                if kind == "intl":
                    return {"kind": "oos", "cls": "international", "text": matched}, end
            # nominative name without article ("§ 5 Einkommensteuergesetz")
            nm = T.match_name(text, p)
            if nm:
                slugs, rep, end, matched = nm
                if slugs:
                    return {"kind": "law", "slugs": slugs, "text": matched}, end
                return {"kind": "oos", "cls": "repealedLaw", "text": matched}, end
            mt = ABBR_TOKEN_RE.match(text, p)
            if mt:
                tok = mt.group(0).rstrip(".,;:")
                if (ABBR_SHAPE.match(tok) and tok not in NOT_ABBR
                        and not tok.isdigit() and len(tok) <= 20
                        and not re.match(r"^[IVX]+$", tok)):
                    end = p + len(tok)
                    mland = LAND_CODES.match(text, end)
                    if mland:
                        return ({"kind": "oos", "cls": "landesrecht",
                                 "text": text[p:mland.end()]}, mland.end())
                    if re.match(r"^(EU|EG|EWG)-", tok) or tok.endswith(("-VO", "-RL")):
                        return {"kind": "oos", "cls": "eu", "text": tok}, end
                    if tok in ("VO", "RVO-alt"):
                        return {"kind": "oos", "cls": "generic", "text": tok}, end
                    return {"kind": "unknownLaw", "text": tok}, end
        # "der Anlage 2 zum Übereinkommen", "des Anhangs I der Verordnung (EU)":
        # the cited unit lives in an annex of another instrument
        mx = re.match(r"(?:der|des)\s+(?:Anlage|Anhangs?)\s*(?:[IVX]+|\d+[a-z]?)?\s+"
                      r"(?=(?:zu[mr]?|des|der)\s)", rest)
        if mx:
            sub, send = self.read_attribution(text, p + mx.end())
            if sub and sub["kind"] == "oos":
                return dict(sub, text=text[p:send]), send
            if sub:
                return ({"kind": "oos", "cls": "anlageText", "text": text[p:send]}, send)
        # EU / treaty
        m = EU_RE.match(rest) or EU_TREATY_RE.match(rest)
        if m:
            return {"kind": "oos", "cls": "eu", "text": m.group(0)}, p + m.end()
        mz = re.match(r"(?:zu\s+der|zu\s+dem|zur|zum)\s+", rest)
        if mz:
            r2 = rest[mz.end():]
            m = EU_RE.match("der " + r2) or EU_TREATY_RE.match("der " + r2)
            if m and m.group(0).startswith("der "):
                return ({"kind": "oos", "cls": "eu", "text": text[p:p + mz.end() + m.end() - 4]},
                        p + mz.end() + m.end() - 4)
            mg = re.match(r"(?:Gesetz|Verordnung|Rechtsverordnung)(?![\wäöüß])", r2)
            if mg:
                return ({"kind": "oos", "cls": "generic",
                         "text": text[p:p + mz.end() + mg.end()]}, p + mz.end() + mg.end())
            if re.match(r"[\wäöüß-]*(?:[Üü]bereinkommen|[Aa]bkommen|[Vv]ertrag|"
                        r"[Pp]rotokoll|[Kk]onvention)\b", r2):
                me = re.match(r"\S+", r2)
                return ({"kind": "oos", "cls": "international",
                         "text": text[p:p + mz.end() + me.end()]}, p + mz.end() + me.end())
        # a law named after a comma: "§ 33 Absatz 1, auch in Verbindung mit
        # Absatz 2, der Handwerksordnung"
        mcomma = re.match(r",\s+(des|der)\s+", rest)
        if mcomma:
            nm = T.match_name(text, p + mcomma.end())
            if nm and nm[0]:
                return {"kind": "law", "slugs": nm[0], "text": nm[3]}, nm[2]
        # article + table name
        ma = re.match(r"(des|der|dem|im|zum|zur|zu\s+der|zu\s+dem|in\s+der|in\s+dem)\s+",
                      rest)
        if ma:
            q = p + ma.end()
            nm = T.match_name(text, q)
            if nm:
                slugs, rep, end, matched = nm
                if slugs:
                    return {"kind": "law", "slugs": slugs, "text": matched}, end
                return {"kind": "oos", "cls": "repealedLaw", "text": matched}, end
        m = ANAPHORIC_RE.match(rest)
        if m:
            return {"kind": "oos", "cls": "anaphoric", "text": m.group(0)}, p + m.end()
        m = DDR_RE.match(rest)
        if m:
            return {"kind": "oos", "cls": "ddr", "text": m.group(0)}, p + m.end()
        m = LAND_RE.match(rest)
        if m:
            return {"kind": "oos", "cls": "landesrecht", "text": m.group(0)}, p + m.end()
        m = OTHER_INSTR_RE.match(rest)
        if m:
            return {"kind": "oos", "cls": "otherInstrument", "text": m.group(0)}, p + m.end()
        m = INTL_RE.match(rest)
        if m:
            # EU marker later in the same phrase?
            tail = rest[m.end():m.end() + 160].split(";")[0]
            if re.search(r"Europäischen\s+(Union|Gemeinschaft|Wirtschaftsgemeinschaft)",
                         tail[:80]) and not re.search(r"Europäischen\s+(Übereinkommens|"
                                                      r"Abkommens)", m.group(0)):
                return {"kind": "oos", "cls": "eu", "text": m.group(0)}, p + m.end()
            return {"kind": "oos", "cls": "international", "text": m.group(0)}, p + m.end()
        m = OTHER_INSTR_RE.match(rest)
        if m:
            return {"kind": "oos", "cls": "otherInstrument", "text": m.group(0)}, p + m.end()
        m = GENERIC_RE.match(rest)
        if m:
            after = rest[m.end():]
            if DATED_RE.match(after.lstrip()):
                md = DATED_RE.match(after.lstrip())
                end = p + m.end() + (len(after) - len(after.lstrip())) + md.end()
                return {"kind": "oos", "cls": "datedAct", "text": text[p:end]}, end
            mt = TITLE_CONT_RE.match(after)
            if mt and mt.group(1) not in ("in der Fassung",):
                # an unknown title: "des Gesetzes über ... (vom ...)"
                title_end = self.title_extent(rest, m.end())
                title = rest[:title_end]
                if DATED_RE.search(title):
                    return {"kind": "oos", "cls": "datedAct", "text": title}, p + title_end
                return {"kind": "unknownLaw", "text": title}, p + title_end
            return {"kind": "oos", "cls": "generic", "text": m.group(0)}, p + m.end()
        m = UNKNOWN_NAME_RE.match(rest)
        if m:
            after = rest[m.end():]
            md = DATED_RE.match(after.lstrip())
            if md and re.search(r"(gesetz|Gesetz)(es)?$", m.group(2)) is None:
                pass
            return {"kind": "unknownLaw", "text": m.group(0)}, p + m.end()
        # dated acts of every other shape: "des Gesetzes zur ... vom 12. März 1990"
        return None, pos

    @staticmethod
    def title_extent(rest, start):
        """End of an unknown law title beginning in rest: up to '(' ',' ';'
        or the end of a 'vom <date>' phrase."""
        md = DATED_RE.search(rest, start)
        stop = re.search(r"[;()]|,\s|\s(?:in\s+der\s+Fassung|gilt|gelten|ist|sind|wird|"
                         r"werden|findet|finden|entsprechend|bleibt|bleiben)\b",
                         rest[start:])
        s_end = start + stop.start() if stop else min(len(rest), start + 200)
        if md and md.start() <= s_end + 1:
            return md.end()
        return s_end

    # -- scanning a segment
    def find_mentions(self, text):
        """Instruments named anywhere in a text: (pos, entry), entry is
        {"slugs": [...]} for a law in the table or {"cls": ...}."""
        out = []
        T = self.T
        for m in MENTION_RE.finditer(text):
            nm = T.match_name(text, m.end())
            if nm and nm[0]:
                out.append((m.start(), {"slugs": nm[0], "text": nm[3]}))
            elif nm:
                out.append((m.start(), {"cls": "repealedLaw", "text": nm[3]}))
            else:
                mu = UNKNOWN_MENTION_RE.match(text, m.end())
                if mu:
                    out.append((m.start(), {"cls": "unknownInstrument",
                                            "text": mu.group(0)}))
        for m in ABBR_MENTION_RE.finditer(text):
            tok = m.group(0)
            if tok in T.abbr and tok not in NOT_ABBR and len(tok) > 1:
                out.append((m.start(), {"slugs": T.abbr[tok], "text": tok}))
        for m in EU_MENTION_RE.finditer(text):
            out.append((m.start(), {"cls": "eu", "text": m.group(0)}))
        for m in INTL_MENTION_RE.finditer(text):
            out.append((m.start(), {"cls": "international", "text": m.group(0)}))
        out.sort(key=lambda x: x[0])
        return out

    def scan(self, seg):
        text = seg["text"] or ""
        out = []
        if not text:
            return out
        ukey = seg["unit"]
        uctx = self.unit_ctx.setdefault(ukey, [])
        if not STARTER_QUICK.search(text):
            uctx.extend(e for _, e in self.find_mentions(text))
            return out
        mentions = self.find_mentions(text)
        note_spans = [(m.start(), m.end()) for m in NOTE_SPAN_RE.finditer(text)]
        amend_spans = self.amend_spans(text, seg)
        chains = []
        pos = 0
        mlfd = LFD_ANY.search(text)
        lfd_pos = mlfd.start() if mlfd else None
        while True:
            m = STARTER_RE.search(text, pos)
            if not m:
                break
            s = m.start()
            kw = m.group(1)
            before = text[max(0, s - 40):s]
            if kw in ("Nr.", "Nummer", "Nrn.", "Ziffer", "Abs.", "Absatz", "Satz"):
                if DOCID_BEFORE.search(before) or EU_NUM_BEFORE.search(before):
                    pos = m.end()
                    continue
            elif kw in ("Anhang", "Anlage", "Art.", "Artikel") and NORM_BEFORE.search(before):
                pos = m.end()
                continue
            res = self.parse_chain(text, s)
            if not res or res[1] <= s:
                pos = m.end()
                continue
            frames, end = res
            # a relative chain after "in Verbindung mit" continues the unit
            # cited just before it: "§ 5 Absatz 1 in Verbindung mit Absatz 3"
            if chains and any(fr["unit"] is None for fr in frames):
                gap = text[chains[-1][1]:s]
                prev = chains[-1][2][-1]
                if prev["unit"] is not None and IVM_GAP.fullmatch(gap):
                    for fr in frames:
                        if fr["unit"] is None:
                            first_rank = RANK[fr["levels"][0][0]] if fr["levels"] else 99
                            fr["levels"] = [lv for lv in prev["levels"]
                                            if RANK[lv[0]] < first_rank] + fr["levels"]
                            fr["unit"] = prev["unit"]
                            fr["attr"] = fr.get("relAttr") or prev["attr"]
                            fr["inherited"] = True
            possessive = bool(POSSESSIVE_RE.search(text[max(0, s - 30):s]))
            rel = any(fr["unit"] is None for fr in frames)
            if rel and kw not in ("§", "Art.", "Artikel", "Anlage", "Anl.", "Anhang",
                                  "Anhänge") and (
                    re.search(r"(?<![\wäöüß])\d+(?:\.\d+)*[a-z]?\s*,?\s*$",
                              text[max(0, s - 16):s])
                    or DOC_IMMEDIATE.search(text[max(0, s - 40):s])):
                # "Nummern 8 Buchstaben d und g, 10 Buchstaben c": a fragment of
                # a list this parser did not read; not emitted
                pos = max(end, m.end())
                continue
            if lfd_pos is not None and lfd_pos < s:
                self.unit_lfd.add(ukey)
            if rel and (LFD_BEFORE.search(text[max(0, s - 12):s])
                        or REL_CONTAINER_AFTER.match(text, end)
                        or (ukey in self.unit_lfd and frames[0]["levels"]
                            and frames[0]["levels"][0][0] in ("nr", "bst"))):
                # "unter den laufenden Nummern 5 bis 11", "Nummern 1 bis 62 des
                # Gebührenverzeichnisses": parts of another list
                for fr in frames:
                    if fr["unit"] is None:
                        fr["unanchored"] = True
            if rel and (possessive or seg["utype"] == "eingangsformel"):
                # "im Sinne von dessen Absatz 1", or a relative reference in an
                # Eingangsformel: it continues the unit cited before it
                prev = chains[-1][2][-1] if chains else None
                for fr in frames:
                    if fr["unit"] is not None:
                        continue
                    if prev is not None and prev["unit"] is not None:
                        first_rank = RANK[fr["levels"][0][0]] if fr["levels"] else 99
                        fr["levels"] = [lv for lv in prev["levels"]
                                        if RANK[lv[0]] < first_rank] + fr["levels"]
                        fr["unit"] = prev["unit"]
                        fr["attr"] = fr.get("relAttr") or prev["attr"]
                        fr["inherited"] = True
                    else:
                        fr["unanchored"] = True
            if rel:
                last = self.unit_last.get(ukey)
                if last is not None:
                    for fr in frames:
                        if fr["unit"] is None:
                            fr["alt"] = last
            for fr in frames:
                if fr["unit"] is not None and fr["unit"][0] in ("para", "art"):
                    self.unit_last[ukey] = {"unit": fr["unit"], "attr": fr.get("attr"),
                                            "levels": list(fr["levels"])}
            chains.append((s, end, frames, possessive))
            for fr in frames:
                at = fr.get("attr")
                if at and at["kind"] == "law":
                    mentions.append((s, {"slugs": at["slugs"], "text": at["text"]}))
                elif at and at["kind"] == "oos" and at["cls"] in ("eu", "international"):
                    mentions.append((s, {"cls": at["cls"], "text": at["text"]}))
            pos = max(end, m.end())
        mentions.sort(key=lambda x: x[0])
        for i, (s, end, frames, possessive) in enumerate(chains):
            cands = []
            if i + 1 < len(chains) and IVM_GAP.fullmatch(text[end:chains[i + 1][0]]):
                for fr in chains[i + 1][2]:
                    at = fr.get("attr")
                    if at and at["kind"] == "law":
                        cands.append({"slugs": at["slugs"], "text": at["text"], "by": "ivm"})
                        break
                    if at and at["kind"] == "oos":
                        cands.append({"cls": at["cls"], "text": at["text"], "by": "ivm"})
                        break
            def gen():
                yield from cands
                for p, e in reversed(mentions):
                    if p < s:
                        yield dict(e, by="before")
                for p, e in mentions:
                    if s <= p < end:
                        yield dict(e, by="within")
                for p, e in mentions:
                    if p >= end:
                        yield dict(e, by="after")
                for e in reversed(uctx):
                    yield dict(e, by="unit")
            seen, cl = set(), []
            for c in gen():
                k = tuple(c["slugs"]) if "slugs" in c else c["cls"]
                if k in seen:
                    continue
                seen.add(k)
                cl.append(c)
                if len(cl) >= 6:
                    break
            chain_text = text[s:end].strip()
            former = self.former_version(text, end)
            ctx = text[max(0, s - 90):min(len(text), end + 90)]
            in_note = seg["note"] or next(("textnachweis" for a, b in note_spans
                                           if a <= s < b), None)
            in_amend = any(a <= s < b for a, b in amend_spans)
            for fr in frames:
                out.append({"frame": fr, "text": chain_text, "ctx": ctx,
                            "offset": s, "former": former, "note": in_note,
                            "amend": in_amend, "possessive": possessive,
                            "context": cl})
        uctx.extend(e for _, e in mentions)
        return out

    @staticmethod
    def former_version(text, end):
        m = FORMER_RE.match(text[end:end + 160])
        if not m:
            mf = FASSUNG_VOM_RE.match(text[end:end + 200])
            if mf and not re.search(r"zuletzt|geändert|jeweils", text[end + mf.end():end + 260]):
                return mf.group(0).strip(" ,")
            return None
        g = m.group(0)
        if not FORMER_NEEDS_DATE.search(g):
            return None
        return g.strip(" ,")

    @staticmethod
    def amend_spans(text, seg):
        spans = []
        if seg.get("utitle_amend"):
            return [(0, len(text))]
        for sm in re.finditer(r"[^.;]*(?:[.;]|$)", text):
            s = sm.group(0)
            if s and AMEND_SENT_RE.search(s) and (
                    "„" in s or '"' in s or "wie folgt" in s or "Fassung" in s
                    or re.search(r"\b(die|der|das)\s+(Angabe|Wörter|Wort|Zahl|Zahlen)\b", s)
                    or re.search(r"(wird|werden)\s+aufgehoben", s)):
                spans.append((sm.start(), sm.end()))
        return spans


def big_jump(kind, prev, new):
    """A continuation number too large for the level it would continue."""
    try:
        a, b = int(re.match(r"\d+", prev).group(0)), int(re.match(r"\d+", new).group(0))
    except (AttributeError, ValueError):
        return False
    if kind in ("satz", "hs"):
        return b > max(a + 4, 9)
    if kind == "abs":
        return b > a + 9
    return False


def expand_range(a, b, kind):
    """Inner labels of a range a..b (exclusive of both ends)."""
    ma = re.fullmatch(r"(\d+)([a-z]?)", a.replace(" ", ""))
    mb = re.fullmatch(r"(\d+)([a-z]?)", b.replace(" ", ""))
    if ma and mb:
        x, y = int(ma.group(1)), int(mb.group(1))
        if x < y and y - x <= 200:
            return [str(k) for k in range(x + 1, y)] + \
                ([str(y)] if mb.group(2) else [])
        if x == y and ma.group(2) < mb.group(2):
            lo = ord(ma.group(2)) + 1 if ma.group(2) else ord("a")
            return [f"{x}{chr(c)}" for c in range(lo, ord(mb.group(2)))]
        return []
    if re.fullmatch(r"[a-z]", a) and re.fullmatch(r"[a-z]", b) and a < b:
        return [chr(c) for c in range(ord(a) + 1, ord(b))]
    if re.fullmatch(r"([a-z])\1", a) and re.fullmatch(r"([a-z])\1", b) and a < b:
        return [chr(c) * 2 for c in range(ord(a[0]) + 1, ord(b[0]))]
    return []


# ---------------------------------------------------------------- per law

G = {}


def init_worker(table, raw_dir):
    G["T"] = NameTable(table)
    G["raw"] = raw_dir


NONPATH_LEVELS = {"teil", "kap", "abschn", "unterabschn", "tabelle", "spalte", "zeile",
                  "anstrich", "rn", "uabs", "regel", "lfdnr"}


def make_row(seg, hit, law):
    fr = hit["frame"]
    levels = fr["levels"]
    satz = None
    path_levels = []
    other = []
    seen_nr = False
    truncated = False
    for k, v in levels:
        if k in NONPATH_LEVELS:
            truncated = True
            other.append(f"{k}:{v}")
        elif k in PATH_LEVELS and not truncated:
            path_levels.append((k, v))
            if k == "nr":
                seen_nr = True
        elif k == "satz" and not seen_nr and not truncated and satz is None:
            satz = v
        else:
            other.append(f"{k}:{v}")
    relative = fr["unit"] is None
    attr = fr.get("attr")
    if relative:
        utype, label = seg["utype"], seg["label"]
        first_rank = RANK[levels[0][0]] if levels else 99
        src_levels = [lv for lv in seg["path"] if RANK[lv[0]] < first_rank]
        path_levels = [lv for lv in src_levels if lv[0] in PATH_LEVELS] + path_levels
        form = "relative"
    else:
        utype, label = fr["unit"]
        form = "internal"
        if attr and attr["kind"] in ("law", "unknownLaw", "oos"):
            if attr["kind"] == "law" and law["slug"] in attr["slugs"]:
                form = "internal"
            elif attr["kind"] == "oos" and attr["cls"] in ("generic", "anaphoric"):
                form = "unknown"
            else:
                form = "external"
    row = {
        "src": {"slug": law["slug"], "unit": seg["unit"], "label": seg["label"],
                "type": seg["utype"], "anlageCtx": seg["anlageCtx"],
                "path": path_str(seg["path"]), "fieldPath": seg["fieldPath"]},
        "text": hit["text"],
        "ctx": hit["ctx"],
        "offset": hit["offset"],
        "form": form,
        "_utype": utype, "_label": label, "_attr": attr,
        "_pathLevels": path_levels, "_satz": satz, "_other": other,
        "range": bool(fr["range"]), "rangeInner": bool(fr["inner"]),
        "ff": bool(fr["ff"]),
        "_former": hit["former"], "_note": hit["note"], "_amend": hit["amend"],
        "_possessive": hit["possessive"], "_context": hit["context"],
    }
    if fr.get("inherited"):
        row["inherited"] = True
    if relative:
        own = [k for k, _ in levels]
        ranks = [RANK[k] for k in own if k in PATH_LEVELS]
        if fr.get("unanchored") or not any(k in PATH_LEVELS or k == "satz" for k in own) \
                or ranks != sorted(ranks):
            # "laufende Nummer 3", "Nummer 9 Abs. 3": not a part of this unit
            row["_unanchored"] = True
        if fr.get("relAttr"):
            row["_relAttr"] = fr["relAttr"]
        if fr.get("alt"):
            row["_alt"] = fr["alt"]
            row["_ownLevels"] = levels
    if fr.get("attrShared"):
        row["_attrShared"] = True
    if truncated:
        row["_truncated"] = True
    return row


def process_law(slug):
    """Parse one law: its structure and its unresolved citation rows."""
    path = os.path.join(G["raw"], slug + ".xml")
    t0 = time.time()
    try:
        law = parse_gii.parse_file(path, slug)
    except Exception as e:  # noqa: BLE001
        return slug, None, None, repr(e)
    struct = build_struct(law)
    law["hasArt"] = any(u["type"] == "art" for u in law["units"])
    f = Finder(G["T"], law)
    rows = []
    amend_units = {u["id"] for u in law["units"]
                   if u["title"] and re.match(r"^\(?(Änderung|Aufhebung)\s+(des|der|von)\b",
                                              u["title"])}
    for seg in iter_segments(law):
        if seg["unit"] in amend_units and seg["note"] is None:
            seg["utitle_amend"] = True
        for hit in f.scan(seg):
            rows.append(make_row(seg, hit, law))
    struct["seconds"] = round(time.time() - t0, 2)
    return slug, struct, rows, None


# ---------------------------------------------------------------- resolve

def pick_law(slugs, dates):
    """Several laws share a name: take the most recent one."""
    if len(slugs) == 1:
        return slugs[0], False
    best = sorted(slugs, key=lambda s: dates.get(s) or "", reverse=True)[0]
    return best, True


def find_unit(struct, utype, label, src_ctx, src_label=None, same_law=False):
    """uids for a target designation, preferring the source's anlageCtx."""
    keys = struct["keys"]
    if utype in ("anlage", "anhang"):
        k = anlage_key(label) if label else ""
        u = keys.get((None, utype, k))
        if u:
            return u
        if k == "":
            anl = [v for kk, v in keys.items() if kk[1] == utype]
            if anl:
                return anl[0]
        return None
    lab = norm_unit_label(label)
    # "§ 5" inside "Art 1 § 3" of an Artikelgesetz: "Art 1 § 5"
    if same_law and utype == "para" and src_label:
        m = re.match(r"^([IVX]+|\d+[a-z]?)\s*§", src_label)
        if m:
            u = keys.get((src_ctx, "art", f"{m.group(1)}§{lab}")) or \
                keys.get((None, "art", f"{m.group(1)}§{lab}"))
            if u:
                return u
    for ctx in ((src_ctx, None) if same_law else (None,)):
        u = keys.get((ctx, utype, lab))
        if u:
            return u
    if not same_law:
        cands = [v for kk, v in keys.items() if kk[1] == utype and kk[2] == lab]
        if cands:
            return cands[0]
    return None


def check_target(st, utype, label, path, satz, src, same_law, relative):
    """Executable verdict for one target in one law structure.
    Returns (status, extras)."""
    ex = {}
    if relative:
        uids = [src["unit"]] if src["unit"] is not None else None
    else:
        uids = find_unit(st, utype, label or "", src["anlageCtx"], src["label"], same_law)
    if not uids:
        return "unitMissing", ex
    infos = [st["units"][u] for u in uids]
    if len(uids) > 1 and utype in ("para", "art"):
        ex["targetUnits"] = len(uids)
    if all(i["rep"] for i in infos):
        return "repealedTarget", ex
    if utype in ("anlage", "anhang") or any(i["type"] in ("anlage", "other") for i in infos):
        return "resolved", ex
    infos = [i for i in infos if not i["rep"]]
    if path:
        ex["pathChecked"] = True
        if any(path in i["paths"] for i in infos):
            if all(path in i["rpaths"] for i in infos if path in i["paths"]):
                return "repealedTarget", ex
        else:
            # list labels printed in text (tables used as lists)
            pre, _, rest = path.partition("/") if path.startswith("abs:") else ("", "", path)
            want = [x.split(":", 1)[1] for x in rest.split("/") if x]
            if (not pre or pre in set().union(*(i["paths"] for i in infos))) and want and any(
                    all(w in i["tlabels"].get(pre, ()) for w in want) for i in infos):
                ex["pathNote"] = "textLabel"
            elif re.fullmatch(r"bst:[a-z]", path) and find_unit(
                    st, utype, (label or "") + path[-1], src["anlageCtx"], src["label"],
                    same_law):
                # "Artikel 115 Buchstabe a" = Artikel 115a (older style)
                ex["pathNote"] = "letterUnit"
            elif relative and re.fullmatch(r"abs:[^/]+/nr:[^/]+", path) and \
                    not any(x.startswith(path.split("/")[0] + "/") for i in infos
                            for x in i["paths"]) and \
                    sum(1 for i in infos for x in i["paths"]
                        if re.fullmatch(r"abs:[^/]+/" + re.escape(path.split("/")[1]), x)) == 1:
                # "die unter Nummern 4 bis 6 bezeichneten Personen" in an
                # Absatz without a list: the one list of the § that has it
                ex["pathNote"] = "nrInOtherAbs"
            else:
                if path.startswith(("nr:", "bst:")) and any(
                        i["numbered"] and any(x.endswith("/" + path) for x in i["paths"])
                        for i in infos):
                    ex["pathNote"] = "absOmitted"
                return "pathMissing", ex
    if satz:
        sk = path if (path == "" or re.fullmatch(r"abs:[^/]+", path)) else None
        if sk is not None:
            counts = [i["satz"].get(sk) for i in infos
                      if (sk == "" and not i["numbered"]) or (sk and sk in i["satz"])]
            counts = [c for c in counts if c]
            if counts:
                ex["satzCount"] = max(counts)
                if any(i.get("satzExact") for i in infos):
                    ex["satzCountExact"] = True
                if int(re.sub(r"\D", "", satz) or 0) > max(counts):
                    return "satzMissing", ex
    return "resolved", ex


def resolve_row(row, structs, dates):
    attr = row["_attr"]
    tgt = {"slug": None, "lawText": None, "unitType": None, "label": None,
           "path": "", "satz": row["_satz"]}
    status, cls = None, None
    src = row["src"]
    src_slug = src["slug"]
    utype, label = row["_utype"], row["_label"]
    relative = row["form"] == "relative"
    tgt["unitType"] = {"anhang": "anlage"}.get(utype, utype)
    tgt["label"] = label
    if utype == "anhang":
        row["anhang"] = True
    tgt["path"] = path_str(row["_pathLevels"])
    if row["_other"]:
        row["subdiv"] = row["_other"]
    demonstrative = bool(attr and attr["kind"] == "demonstrative")
    if demonstrative:
        row["demonstrative"] = attr["text"]
        attr = None
    bare = not relative and (attr is None)
    ex = {}
    if relative or attr is None or attr["kind"] == "internal":
        tgt["slug"] = src_slug
        if attr and attr["kind"] == "internal":
            tgt["lawText"] = attr["text"]
        status, ex = check_target(structs[src_slug], utype, label, tgt["path"], tgt["satz"],
                                  src, True, relative)
    elif attr["kind"] == "law":
        slug, amb = pick_law(attr["slugs"], dates)
        tgt["slug"] = slug
        tgt["lawText"] = attr["text"]
        if amb:
            row["lawAmbiguous"] = sorted(attr["slugs"])
        if slug not in structs:
            status = "lawUnresolved"
            row["lawNotLoaded"] = True
        elif slug != src_slug and utype in ("para", "art", "anhang") and not any(
                k[1] == utype for k in structs[slug]["keys"]):
            # "Artikel 3 des Gesetzes über X" where X (as consolidated) has
            # only §§: the article of the original act, not checkable here
            status, cls = "outOfScope", "unitTypeAbsent"
        else:
            status, ex = check_target(structs[slug], utype, label, tgt["path"], tgt["satz"],
                                      src, slug == src_slug, False)
            if status != "resolved" and row.get("_attrShared") and slug != src_slug:
                # "§ 93 Absatz 1a und § 4 des Betriebsrentengesetzes": the
                # name may belong to the last § only
                st2, ex2 = check_target(structs[src_slug], utype, label, tgt["path"],
                                        tgt["satz"], src, True, False)
                if st2 == "resolved":
                    status, ex = st2, ex2
                    tgt["slug"] = src_slug
                    tgt["lawText"] = None
                    row["form"] = "internal"
                    row["attrNotShared"] = True
            dated = attr.get("dated")
            if dated and dates.get(tgt["slug"]) and dated != dates.get(tgt["slug"]) \
                    and status != "resolved":
                row["citedDate"] = dated
                row["noteStatus"] = status
                status, cls = "outOfScope", "pinnedVersion"
    elif attr["kind"] == "unknownLaw":
        tgt["lawText"] = attr["text"]
        status = "lawUnresolved"
        if re.search(r"\bEU\b|EU-|Europäisch|Eurojust|Europol|Kommission|Delegierten",
                     attr["text"]):
            status, cls = "outOfScope", "eu"
        elif re.match(r"^[A-ZÄÖÜ][\wÄÖÜäöüß]*TV$", attr["text"]):
            status, cls = "outOfScope", "otherInstrument"
    else:
        tgt["lawText"] = attr["text"]
        status, cls = "outOfScope", attr["cls"]
    row.update(ex)
    # a bare citation that does not resolve in its own law may belong to an
    # instrument named nearby ("die Vorschriften der Zivilprozessordnung
    # über Zustellungen (§§ 166 bis 190)", "§ 543 in Verbindung mit § 569
    # des Bürgerlichen Gesetzbuchs", the enabling law in an Eingangsformel)
    if relative and (row.get("_relAttr") or row.get("_unanchored")):
        ra = row.get("_relAttr")
        row["noteStatus"] = status
        status, cls = "outOfScope", "unanchored"
        if ra and ra["kind"] == "oos":
            cls = ra["cls"]
        if ra:
            tgt["lawText"] = ra["text"]
            tgt["slug"] = None
        for k in ex:
            row.pop(k, None)
    elif relative and status != "resolved" and row.get("_alt"):
        # in a list ("1. entgegen § 5 Absatz 1 ..., 2. entgegen Absatz 3
        # ..."), a relative reference may continue the § cited before it
        alt = row["_alt"]
        at = alt["attr"]
        aslug = None
        if at is None or at["kind"] == "internal":
            aslug = src_slug
        elif at["kind"] == "law":
            aslug = pick_law(at["slugs"], dates)[0]
        if aslug in structs:
            own = row["_ownLevels"]
            first_rank = RANK[own[0][0]] if own else 99
            lv = [x for x in alt["levels"] if RANK[x[0]] < first_rank] + own
            apath = path_str([x for x in lv if x[0] in PATH_LEVELS])
            st2, ex2 = check_target(structs[aslug], alt["unit"][0], alt["unit"][1], apath,
                                    tgt["satz"], src, aslug == src_slug, False)
            if st2 == "resolved":
                for k in ex:
                    row.pop(k, None)
                row.update(ex2)
                status = st2
                tgt.update(slug=aslug, unitType=alt["unit"][0], label=alt["unit"][1],
                           path=apath, lawText=at["text"] if at else None)
                row["form"] = "internal" if aslug == src_slug else "external"
                row["inherited"] = "list"
            else:
                row["noteStatus"] = status
                row["altTarget"] = f"{alt['unit'][0]} {alt['unit'][1]} {apath}".strip()
                status, cls = "outOfScope", "ambiguousContext"
    context_first = src["type"] == "eingangsformel" or row["_possessive"] or demonstrative
    if bare and (status != "resolved" or context_first):
        own_status, own_ex = status, ex
        for c in row["_context"]:
            if "slugs" not in c:
                continue
            slug, _ = pick_law(c["slugs"], dates)
            if slug == src_slug or slug not in structs:
                continue
            st2, ex2 = check_target(structs[slug], utype, label, tgt["path"], tgt["satz"],
                                    src, False, False)
            if st2 == "resolved":
                for k in own_ex:
                    row.pop(k, None)
                row.update(ex2)
                status = st2
                tgt["slug"] = slug
                tgt["lawText"] = c["text"]
                row["form"] = "external"
                row["attrBy"] = "context:" + c["by"]
                break
        else:
            if row["_context"] and (own_status != "resolved" or context_first):
                row["noteStatus"] = own_status
                near = row["_context"][0]
                if "cls" in near and near["cls"] in ("eu", "international", "repealedLaw"):
                    status, cls = "outOfScope", near["cls"]
                    row["attrBy"] = "context:" + near["by"]
                    tgt["lawText"] = near["text"]
                else:
                    status, cls = "outOfScope", "ambiguousContext"
                row["contextNames"] = [c["text"] for c in row["_context"][:3]]
            elif row["_possessive"] or demonstrative:
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "anaphoric"
            elif own_status != "resolved" and (src["type"] == "anlage" or src["anlageCtx"]):
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "anlageText"
            elif own_status != "resolved" and utype == "art" and TREATY_LAW_RE.match(
                    structs[src_slug].get("title") or ""):
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "international"
                row["attrBy"] = "treatyLaw"
    elif (attr and attr["kind"] == "internal" and status not in ("resolved", None)
          and (src["type"] == "anlage" or src["anlageCtx"])):
        # "dieses Gesetzes" inside an Anlage that reproduces another text
        row["noteStatus"] = status
        status, cls = "outOfScope", "anlageText"
    if row.get("_truncated"):
        row["pathChecked"] = False
    row.setdefault("pathChecked", False)
    # range inner targets: a repealed inner unit is not a fault
    if row["rangeInner"] and status == "repealedTarget":
        row["targetRepealed"] = True
        status = "resolved"
    # classes that override the executable verdict
    if status == "outOfScope":
        pass
    elif row["_amend"]:
        row["noteStatus"] = status
        status, cls = "outOfScope", "amendment"
    elif row["_former"]:
        row["pinnedVersion"] = row["_former"]
        row["noteStatus"] = status
        status, cls = "outOfScope", "pinnedVersion"
    if row["_note"]:
        row["noteKind"] = row["_note"]
        row["noteStatus"] = row.get("noteStatus", status)
        status, cls = "outOfScope", "note"
    row["target"] = tgt
    row["status"] = status
    row["outOfScopeClass"] = cls
    for k in [k for k in row if k.startswith("_")]:
        del row[k]
    return row


ORDER = ["src", "text", "ctx", "offset", "form", "target", "range", "rangeInner",
         "ff", "status", "outOfScopeClass"]


def ordered(row):
    out = {k: row[k] for k in ORDER if k in row}
    for k, v in row.items():
        if k not in out:
            out[k] = v
    return out


# ---------------------------------------------------------------- main

def data_dir():
    return parse_gii.data_dir()


def load_index(d):
    p = os.path.join(d, "model", "index.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)["laws"], "model/index.json"
    # development fallback: heads of the raw files on disk
    raw = os.path.join(d, "raw", "gii")
    laws = []
    for f in sorted(os.listdir(raw)):
        if not f.endswith(".xml") or f == "gii-toc.xml":
            continue
        try:
            with open(os.path.join(raw, f), encoding="utf-8") as fh:
                s = fh.read(20000)
            i = s.find("</metadaten>")
            j = s.find("<metadaten>")
            md = parse_gii.ET.fromstring(s[j:i + 12])
        except Exception:  # noqa: BLE001
            continue
        title = parse_gii.text_of(md.find("langue"))
        jur = (md.findtext("jurabk") or "").strip()
        laws.append({"slug": f[:-4], "jurabk": jur,
                     "amtabk": (md.findtext("amtabk") or "").strip() or None,
                     "title": title,
                     "kurztitel": parse_gii.text_of(md.find("kurzue")) or None,
                     "kind": parse_gii.law_kind(title, jur),
                     "date": md.findtext("ausfertigung-datum")})
    return laws, "raw heads (index.json not yet written)"


def main(argv):
    t0 = time.time()
    d = data_dir()
    out_dir = os.path.join(d, "refs")
    os.makedirs(out_dir, exist_ok=True)
    results_dir = os.path.join(os.path.dirname(HERE), "results")
    laws, index_src = load_index(d)
    table = lawnames.build(laws)
    with open(os.path.join(out_dir, "laws-names.json"), "w", encoding="utf-8") as fh:
        json.dump(table, fh, ensure_ascii=False)
    dates = {law["slug"]: law.get("date") for law in laws}
    only = None
    write_results = True
    if len(argv) > 1 and argv[1] not in ("--all",):
        only = set(argv[1].split(","))
        write_results = "--results" in argv
    raw = os.path.join(d, "raw", "gii")
    slugs = [law["slug"] for law in laws
             if os.path.exists(os.path.join(raw, law["slug"] + ".xml"))]
    # targets need the structure of every law, so all laws are parsed even
    # when only some are written
    structs, rows_by = {}, {}
    errors = {}
    with Pool(int(os.environ.get("DELAW_PROCS", "16")), initializer=init_worker,
              initargs=(table, raw)) as pool:
        for slug, struct, rows, err in pool.imap_unordered(process_law, slugs, chunksize=4):
            if err:
                errors[slug] = err
                continue
            structs[slug] = struct
            if only is None or slug in only:
                rows_by[slug] = rows
    t1 = time.time()
    summary = collections.Counter()
    by_form_status = collections.Counter()
    by_class = collections.Counter()
    by_note = collections.Counter()
    fault_rows = []
    n_rows = 0
    inner_gaps = 0
    for slug in sorted(rows_by):
        rows = []
        for r in rows_by[slug]:
            r = resolve_row(r, structs, dates)
            if r["rangeInner"] and "unitMissing" in (r["status"], r.get("noteStatus")):
                # a gap inside "§§ 3 bis 9" is not a citation of the gap
                inner_gaps += 1
                continue
            rows.append(ordered(r))
        with open(os.path.join(out_dir, slug + ".jsonl"), "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        for r in rows:
            n_rows += 1
            summary[r["status"]] += 1
            by_form_status[(r["form"], r["status"])] += 1
            if r["outOfScopeClass"]:
                by_class[r["outOfScopeClass"]] += 1
            if r.get("noteKind"):
                by_note[(r["noteKind"], r.get("noteStatus"))] += 1
            if r["status"] in FAULT_STATUSES:
                fault_rows.append(r)
    t2 = time.time()
    slow = sorted(structs.values(), key=lambda x: -x.get("seconds", 0))[:5]
    print("slowest:", [(x["slug"], x["seconds"]) for x in slow], file=sys.stderr)
    print(f"laws parsed {len(structs)}, errors {len(errors)}, rows {n_rows}, "
          f"parse {t1 - t0:.0f}s, resolve {t2 - t1:.0f}s", file=sys.stderr)
    print(json.dumps(dict(summary), indent=1), file=sys.stderr)
    if not write_results:
        return 0
    os.makedirs(results_dir, exist_ok=True)
    lawrows = collections.Counter(r for r in rows_by for _ in [0])
    summ = {
        "generatedBy": "tools/find_citations.py",
        "indexSource": index_src,
        "laws": len(structs),
        "lawsWithCitations": sum(1 for s in rows_by if rows_by[s]),
        "parseErrors": errors,
        "rows": n_rows,
        "byStatus": dict(sorted(summary.items())),
        "byFormStatus": {f"{f}/{s}": n for (f, s), n in sorted(by_form_status.items())},
        "byOutOfScopeClass": dict(sorted(by_class.items())),
        "notesByKindAndVerdict": {f"{k}/{s}": n for (k, s), n in sorted(by_note.items())},
        "faultRows": len(fault_rows),
        "rangeInnerGapsDropped": inner_gaps,
        "nameTableCoverage": table["coverage"],
    }
    del lawrows
    with open(os.path.join(results_dir, "citations-summary.json"), "w",
              encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(results_dir, "citations-faults.csv"), "w", encoding="utf-8",
              newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["status", "form", "srcSlug", "srcUnit", "srcLabel", "srcPath",
                    "fieldPath", "text", "targetSlug", "targetType", "targetLabel",
                    "targetPath", "targetSatz", "satzCount", "pathNote", "ctx"])
        for r in fault_rows:
            t = r["target"]
            w.writerow([r["status"], r["form"], r["src"]["slug"], r["src"]["unit"],
                        r["src"]["label"], r["src"]["path"], r["src"]["fieldPath"],
                        r["text"], t["slug"], t["unitType"], t["label"], t["path"],
                        t["satz"], r.get("satzCount", ""), r.get("pathNote", ""), r["ctx"]])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
