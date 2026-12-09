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
    ("bst", r"Buchstabens|Buchstaben|Buchstabe|Buchst\.|lit\."),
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
    ("gliedz", r"Gliederungsziffern|Gliederungsziffer|Gliederungsnummer|Gliederungspunkt"),
]
LEVEL_RE = re.compile("|".join(f"(?P<{k}>{v})" for k, v in LEVEL_DEFS)
                      + r"(?![\w])")
RANK = {"teil": 0.1, "kap": 0.15, "abschn": 0.2, "unterabschn": 0.25,
        "tabelle": 0.3, "abs": 1, "uabs": 1.5, "satz": 2, "nr": 3,
        "bst": 4, "dbst": 5, "tbst": 6, "anstrich": 6.5, "hs": 7, "alt": 8,
        "spalte": 9, "zeile": 9.5, "rn": 9.8, "regel": 0.5, "lfdnr": 3, "gliedz": 0.6}
PATH_LEVELS = ("abs", "nr", "bst", "dbst", "tbst")
REL_STARTERS = {"abs", "satz", "nr", "bst", "dbst", "tbst", "hs"}
REL_START_WORDS = re.compile(r"Ziffer|Ziffern|Ziff\.")

LABEL_RE = {
    "unit": re.compile(r"\d+(?:\.\d+[a-z]?)+(?![\wäöüß])"
                       r"|\d+(?:(?!ff(?![a-z])|f\.)[a-z]{1,2}|\s[a-eg-z](?![\wäöüß.)]))?"
                       r"(?![\wäöüß])(?!\.\d)"
                       r"|[IVX]+(?![\wäöüß])"),
    "anlage": re.compile(r"\d+[a-z]?(?:\.\d+)*(?![\wäöüß])|[IVX]+(?:\s?[A-D]|[a-z])?(?![\wäöüß])"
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
    r"|\s+vom\s+\d{1,2}\.\s*(?:\d{1,2}\.|[A-ZÄ])|\s+v\.\s*\d{1,2}\.\s*\d"
    r"|\.\s*(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|"
    r"November|Dezember)\b|\.\d{1,2}\.\d{2,4}")

# document identifiers: "BGBl. I Nr. 24", "(EU) Nr. 575/2013", "ABl. L 1"
DOCID_BEFORE = re.compile(
    r"(BGBl|Bundesgesetzbl\w*|Gesetzbl\w*|GBl|ABl|Amtsbl\w*|BAnz|Bundesanzeiger|"
    r"VkBl|MinBl\w*|Ministerialbl\w*|GMBl|RGBl|Drucksache|Drs|BR-Drs|BT-Drs|"
    r"Heft|Blatt|Ausgabe|Jahrgang|Band|Bd\.|Vordruck|Muster|Formblatt|"
    r"UN-Regelung|ECE-Regelung|Position|Tarifstelle|Kennzahl|Kennziffer|"
    r"Zolltarifnummer|Codenummer|Unterposition|Warennummer|TARIC|Reichsanzeiger|"
    r"Staatsanzeiger|Anzeiger|Gazette|Zeitung|Mitteilungen|Verfügungen|"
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
    r"(des|der)\s+(?:(?:Ersten|Zweiten|Dritten|Vierten|Fünften|Sechsten|Siebten|Achten|"
    r"Neunten|Zehnten|[A-ZÄÖÜ][a-zäöüß]+(?:zehnten|zigsten|ßigsten))\s+)?(Gesetzes|Verordnung|Rechtsverordnung|Anordnung|"
    r"Durchführungsverordnung|Bekanntmachung|Einführungsgesetzes|Grundgesetzes|"
    r"Ausführungsgesetzes|Änderungsgesetzes|Änderungsverordnung|Erlasses|"
    r"Mantelgesetzes|Stammgesetzes|Gesetzbuchs|Gesetzbuches|Buches)(?![\wäöüß])")
ANAPHORIC_RE = re.compile(
    r"((des|der)\s+(genannten|vorgenannten|vorstehend\s+genannten|"
    r"oben\s+genannten|vorbezeichneten|bezeichneten|betreffenden|jeweiligen|"
    r"jeweils\s+anzuwendenden|entsprechenden|einschlägigen|anzuwendenden|"
    r"zugrunde\s+liegenden|ermächtigenden|in\s+(?:\S+\s+){1,8}(?:genannten|bezeichneten|"
    r"geänderten|aufgeführten|erwähnten))|"
    r"desselben|derselben|jenes|jener)\s+"
    r"(Gesetzes|Verordnungen|Verordnung|Rechtsverordnungen|Rechtsverordnung|Anordnung|Vertrages|"
    r"Vertrags|Abkommens|Gesetze|Vorschriften|"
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
    r"(?:preußischen|bayerischen|badischen|württembergischen|sächsischen|hessischen|"
    r"hamburgischen|bremischen|oldenburgischen|braunschweigischen|thüringischen)\s+\w+|"
    r"Gemeindeordnung|Kommunalverfassung|Bauordnung|Landkreisordnung|"
    r"Schulgesetzes|Polizeigesetzes|Hochschulgesetzes|Gesetzes\s+des\s+Landes)")
DDR_RE = re.compile(r"(der\s+(?:ehemaligen\s+)?Deutschen\s+Demokratischen\s+Republik|der\s+DDR|"
                    r"(?:des|der)\s+(?:Zivilgesetzbuch|Arbeitsgesetzbuch|Familiengesetzbuch)"
                    r"(?:e?s)?\s+der)")
OTHER_INSTR_RE = re.compile(
    r"(des|der)\s+(?:[\wäöüß-]*[Tt]arifvertrag(?:e)?s|[\wäöüß-]*[Tt]arifvertrag\b|Satzung|"
    r"Geschäftsordnung|Tarifvertrag(?:e)?s|Gesellschaftsvertrag(?:e)?s|"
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
                           r"in\s+der\s+Fassung)\b")
FORMER_RE = re.compile(
    r"^[\s,]*(?:vom\s+\d{1,2}\.\s*\S+\s+\d{4}\s*)?(?:\([^()]{0,80}\)\s*)?(?:,\s*)?"
    r"(?:(?:gilt|gelten|ist|sind|bleibt|bleiben|findet|finden)\s+(?:auch\s+)?)?(?:jeweils\s+)?"
    r"(?:in\s+der\s+Fassung\s+(?:des|der)\s+(?:Artikels?\s+[\dIVX]+|Nummer\s+\S+|"
    r"[A-ZÄÖÜ][\wäöüß-]*(?:gesetzes|verordnung))(?=[\s,.;)])|in\s+der\s+Fassung\s+"
    r"(?:dieses|dieser)\s+(?:Gesetzes|Verordnung)|"
    r"(?:in\s+der\s+Fassung\s+(?:des|der)\s+(?:\w+\s+){0,6}(?:Gesetzes|Artikels|Verordnung|"
    r"Gesetzes\s+vom)[^;]{0,160}?\d{4}|"
    r"(?:in\s+)?der\s+(?:vorgenannten|vorstehend\s+genannten|bisherigen|früheren)\s+Fassung|"
    r"in\s+der\s+in\s+(?:\S+\s+){1,6}genannten\s+Fassung|"
    r"in\s+(?:der|seiner|ihrer)\s+"
    r"(?!jeweils\s+geltenden|jeweiligen|aktuellen|derzeit)(?:(?!Fassung)[^;]){0,260}?"
    r"(?:geltenden|gültigen|anzuwendenden|anwendbaren|maßgeblichen|maßgebenden|gültig\s+gewesenen|"
    r"geltend\s+gewesenen|bisherigen|früheren|alten)\s+Fassung|"
    r"a\.\s?F\.|aF(?![\wäöüß])|alter\s+Fassung|in\s+der\s+(?:bis|vor)\s))")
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
BEK_AFTER_RE = re.compile(r"\s*,?\s*in\s+der\s+(?:durch\s[^;]{0,200}?geänderten\s+)?"
                          r"Fassung\s+der\s+Bekanntmachung\s+vom\s+"
                          r"(\d{1,2})\.\s*(?:(" + "|".join(MONTHS) + r")|(\d{1,2})\.)\s*(\d{4})")
FORMER_BEFORE = re.compile(r"(?:in\s+der|[Dd]ie|[Dd]er)\s+(?:am|bis\s+zum|bis|vor\s+dem)\s[^;]{0,60}?"
                           r"(?:geltenden|gültigen)\s+Fassung(?:en)?\s+(?:des|der|von)\s*$"
                           r"|(?<![\wäöüß])(?:des|der|dem|den|die)\s+bisherigen\s+$")
TREATY_LAW_RE = re.compile(r"^(?:Gesetz|Verordnung)\s+zu\s+(?:dem|den|der)\s")
SENT_FORMER_RE = re.compile(
    r"in\s+der\s+(?:jeweils\s+)?(?:bis\s+(?:zum|einschließlich)|bis|am|vor\s+dem|ab\s+dem)\s"
    r"[^;]{0,280}?(?:geltenden|gültigen|anwendbaren|anzuwendenden)\s+Fassung"
    r"|\ba\.\s?F\.|in\s+der\s+(?:vorgenannten|bisherigen|früheren)\s+Fassung")
FORMER_NEEDS_DATE = re.compile(r"vorgenannten|genannten|Fassung\s+(?:des|der|dieses|dieser)\s+(?:Artikel|Nummer|Gesetzes|"
                               r"Verordnung|[A-ZÄÖÜ])|Datum|\d{4}|Inkrafttreten|Verkündung|Tag|bisherigen|früheren|"
                               r"alten|a\.\s?F\.|aF|alter|gewesenen")

AMEND_SENT_RE = re.compile(
    r"((?:wird|werden)\b[^.;]{0,250}?\b(?:ersetzt|eingefügt|gestrichen|angefügt|"
    r"vorangestellt|nachgestellt|neu\s+gefasst)\b|wie\s+folgt\s+(?:geändert|ergänzt)|"
    r"erhält\s+folgende\s+Fassung|(?:§|Artikel|Absatz|Satz|Nummer|Buchstabe)\s+"
    r"\S+\s+(?:wird|werden)\s+aufgehoben\b)")
NOTE_SPAN_RE = re.compile(r"\(\+\+\+.*?\+\+\+\)", re.S)
# "§ 2 tritt am 1. Juli 2023 außer Kraft", "Artikel 19 Nr. 148, soweit ...
# § 361 ... aufgehoben wird, ... treten ... in Kraft": the clause that puts a
# provision in or out of force names it whether or not it is still there
INFORCE_VERB_RE = re.compile(r"(?<![\wäöüß])(?:tritt|treten)(?![\wäöüß])[^;]{0,300}?"
                             r"(?<![\wäöüß])(?:in|außer)\s+Kraft(?![\wäöüß])"
                             r"|(?<![\wäöüß])(?:in|außer)\s+Kraft\s+(?:gesetzt|zu\s+setzen|setzt|setzen)"
                             r"(?![\wäöüß])")
# "zuletzt geändert durch Artikel 279 des Einführungsgesetzes zum
# Strafgesetzbuch vom 2. März 1974": the act that amended, not a provision
AMENDED_BY_BEFORE = re.compile(
    r"(?<![\wäöüß])(?:geändert|eingefügt|aufgehoben|ersetzt|neu\s+gefasst|angefügt|"
    r"berichtigt|neugefasst)\s+(?:worden\s+)?(?:durch|gemäß)\s+(?:den|die|das|dem)?\s*$")
DURCH_BEFORE = re.compile(r"(?<![\wäöüß])durch\s+(?:den|die|das|dem)?\s*$")
AMENDED_AFTER = re.compile(r"^[^.;]{0,250}?(?<![\wäöüß])(?:geändert|eingefügt|aufgehoben|"
                           r"ersetzt|neu\s+gefasst|angefügt|neugefasst)\s+worden(?![\wäöüß])")
# "Auf Grund des § 7 ... verordnet die Bundesregierung" in a body unit: the
# legal basis as it stood when the instrument was made (as an Eingangsformel)
ENABLING_START_RE = re.compile(r"^\s*(?:\(\d+\)\s*)?(?:Auf\s+Grund|Aufgrund)(?![\wäöüß])")
ENABLING_VERB_RE = re.compile(r"(?<![\wäöüß])(?:verordne[nt]?|wird\s+verordnet|bestimme[nt]?|"
                              r"ordne[nt]?\s+an|wird\s+angeordnet|erlässt|erlasse[n]?|"
                              r"beschließt|beschließen|genehmige|verfüge|ich|wir|übertragen|übertrage|"
                              r"bekannt(?:gemacht|gegeben)?)(?![\wäöüß])")

# "sind die §§ 38 und 40 Absatz 5 und 6 weiter anzuwenden" in a sentence that
# names the version ("in der am 13. Dezember 2006 geltenden Fassung")
GO_ON_AFTER = re.compile(r"^[^.;]{0,80}?(?<![\wäöüß])(?:weiter(?:hin)?\s+(?:anzuwenden|"
                         r"anwendbar|gelten|maßgebend|maßgeblich)|fortgelten|fort)(?![\wäöüß])")

STARTER_RE = re.compile(
    r"(?<![\wäöüß-])(§|Art\.|Artikel|Anlage|Anl\.|Anhang|Anhänge|"
    r"Absatz|Absätze|Absatzes|Abs\.|Satz|Sätze|Satzes|Nummer|"
    r"Nummern|Nr\.|Nrn\.|Buchstabe|Buchstaben|"
    r"Buchst\.|Doppelbuchstabe|Doppelbuchstaben|Doppelbuchst\.|"
    r"Dreifachbuchstabe|Halbsatz|Halbs\.)")
IVM_BEFORE = re.compile(r"(?:in\s+Verbindung\s+mit|i\.\s?V\.\s?m\.)\s*(?:den|dem|der|des)?\s*$")
CONTAINER_WORD = re.compile(r"(?<![\wäöüß])(?:Anlage|Anhang|Anhangs|Gebührenverzeichnis|"
                            r"Kostenverzeichnis|Verzeichnis)(?![\wäöüß])")
CONTAINER_AFTER = re.compile(r"(?<![\wäöüß])(?:der|des|zur|zum|in|im|aus)\s+(?:Anlage|Anhangs?|"
                             r"Anhängen|Anlagen)(?![\wäöüß])|Gedankenstrich\s+(?:des|der)\s"
                             r"|(?<![\wäöüß])(?:der|des|dem|im|in)\s+(?:\w+\s+){0,2}[A-ZÄÖÜ][\wäöüß-]*"
                             r"(?:liste|verzeichnis|verzeichnisses|katalog|katalogs|attest|attests|"
                             r"urkunde|zeugnis|zeugnisses|formular|formulars|vordruck|vordrucks|"
                             r"muster|musters|tabelle|nomenklatur|plan|plans|erklärung)(?![\wäöüß])")
SENT_END_RE = re.compile(r"(?<!\d)(?<!Abs)(?<!Nr)(?<!Art)(?<!bzw)(?<!vgl)(?<!\bS)(?<!Buchst)"
                         r"[.;](?=\s+[A-ZÄÖÜ§„(]|\s*$)")
LFD_ANY = re.compile(r"laufende[nr]?\s+Nummer|lfd\.\s?Nr\.")
ABSCHNITT_BEFORE = re.compile(r"(?<![\wäöüß])(?:Abschnitt|Abschnitts|Teil|Teils|Kapitel|Kapitels|"
                              r"Unterabschnitt|Spalte|Tabelle|Position)\s+[\w.]{1,8}\s*(?:unter\s+|in\s+)?$"
                              r"|(?<![\wäöüß])(?:Unterposten|Posten|Aktivposten|Passivposten)\s+$")
LFD_BEFORE = re.compile(r"(?:laufende[nr]?|lfd\.)\s+$|(?<![\wäöüß])beginnend\s+mit\s+(?:der|dem)\s+$")
DOC_IMMEDIATE = re.compile(r"(?<![\wäöüß])(?:Gesetz|Gesetzes|Anordnung|Regelung|Richtlinie|"
                           r"Beschluss|Entscheidung|Empfehlung|Liste|Rundschreiben|"
                           r"Verfügung|Mitteilung|Verzeichnis|Formular|Merkblatt|"
                           r"Erlass|Tarifvertrag|Protokoll|Exemplare?|Exemplars|Aktivposten|"
                           r"Passivposten|Posten|Unterposten|Formblatt|Formblattes|Schlag|"
                           r"Flurstück|Flurstücke|Flur|Parzelle|Gemarkung|Haus)\s+$")
REL_CONTAINER_AFTER = re.compile(
    r"\s+(?:des|der)\s+(?!Anlage|Anhang|Absatz|Absatzes|Satz|Satzes|Nummer|Buchstabe|"
    r"Gesetzes\b|Verordnung\b|Vorschrift\b|Bestimmung\b)[A-ZÄÖÜ][\wäöüß-]+"
    r"|\s+(?:des|der)\s+(?:von|vom|im|in|zu|zur|zum|unter|nach)\s")
NOUN_BEFORE_NR = re.compile(r"(?<![\wäöüß])([A-ZÄÖÜ][\wäöüß-]*[\wäöüß]|[A-ZÄÖÜ]|[IVX]+\.?)\s+$")
NR_PREV_OK = {"Absatz", "Absatzes", "Abs.", "Satz", "Satzes", "Sätze", "Anlage", "Anlagen",
              "Anhang", "Anhangs", "Artikel", "Artikels", "Art.", "Teil", "Abschnitt",
              "Abschnitts", "Kapitel", "Buchstabe", "Halbsatz", "Spalte", "Zeile", "Tabelle",
              "Ziffer", "Gliederungsziffer", "Unterabschnitt", "Unterabsatz", "Absätze",
              "Absätzen", "Satzes", "Sätzen", "Fällen", "Falle", "Fall", "Maßgabe",
              # sentence-initial function words
              "In", "Im", "Nach", "Für", "Bei", "Unter", "Gemäß", "Abweichend",
              "Entsprechend", "Neben", "Aus", "Mit", "Von", "Vom", "Zu", "Zur", "Zum",
              "Die", "Der", "Das", "Den", "Dem", "Des", "Ab", "Bis", "Soweit", "Sofern",
              "Wird", "Ist", "Auf", "Über", "Vor", "Während", "Außer", "Statt", "Anstelle",
              "Hinsichtlich", "Ausgenommen", "Einschließlich", "Wie", "Als", "Sowie",
              "Und", "Oder", "Auch", "Nur", "Diese", "Dieser", "Dieses", "Eine", "Ein"}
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
EU_MENTION_RE = re.compile(r"\((?:EU|EG|EWG|Euratom)\)|Arbeitsweise\s+der\s+Europäischen\s+Union|"
                           r"Vertrag(?:es)?\s+über\s+die\s+Europäische\s+Union|\d{2,4}/\d+/(?:EU|EG|EWG)|"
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
    m = re.match(r"^(\d+[a-zA-Z]?(?:\.\d+)*|[IVX]+(?:\s?[A-D]|[a-z])?|[A-Z])(?![\wäöüß])", lab)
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
    for m in re.finditer(r"([.?!])\s+(?=[A-ZÄÖÜ§„(\"]|\d+\s+[A-Za-zäöü])", t):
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
            elif not re.match(r"^(§§?|Nr\.|Nrn\.|Nummer|Nummern|Satz|Satzes|Sätze|Absatz|Absatzes|"
                              r"Absätze|Buchstabe|Buchstaben|Halbsatzes|Artikels|Paragraphen|"
                              r"Abs\.|Artikel|Art\.|Anlage|Halbsatz|Ziffer|und|bis|oder|"
                              r"sowie|Buchst\.|Kapitel|Teil|Abschnitt|Prozent|Spalte|"
                              r"Zeile|Tabelle|.*,)$", prev):
                continue
        n += 1
    return n


def implicit_abs1(u):
    """GII sometimes prints Absatz 1 without "(1)": the first paragraph is
    unnumbered and the next one is "(2)"."""
    labs = [a["label"] for a in u["absaetze"]]
    return bool(labs and not labs[0] and "1" not in labs
                and next((x for x in labs if x), None) == "2")


# ---------------------------------------------------------------- segments

def iter_segments(law):
    """Yield every text field to scan, with its location. Paths use the
    model's own designations (as tools/generate_lean.py unit_paths)."""
    for u in law["units"]:
        if u["type"] == "inhalt":
            continue
        base = {"unit": u["id"], "label": u["label"], "utype": u["type"],
                "urepealed": u["repealed"],
                "anlageCtx": u["anlageCtx"]}
        if u.get("title"):
            yield dict(base, path=[], fieldPath="title", text=u["title"], note=None)
        for i, a in enumerate(u["absaetze"]):
            path = [("abs", a["label"])] if a["label"] else []
            fp = f"abs:{a['label']}" if a["label"] else f"p:{i}"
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
KINDS = ("para", "art", "anlage", "anhang")
EMBEDDED_PARA = re.compile(r"(?:^|\s)§\s?(\d+)\s+(?!Abs\b|Absatz|Satz|Nr\b|Nummer)"
                           r"[A-ZÄÖÜ][a-zäöüß]{3,}(?![\wäöüß]*[A-Z])")


def label_order(lab):
    """'368c' -> (368, 'c'); None for labels that are not '<n><letters>'."""
    m = re.fullmatch(r"(\d+)([a-z]{0,2})", lab or "")
    return (int(m.group(1)), m.group(2)) if m else None


def build_struct(law):
    """Compact structure of a law for resolving targets. Unit keys and
    paths follow tools/generate_lean.py exactly: key (anlageCtx or "",
    type, label) for every label in "labels"; paths as unit_paths()."""
    keys = collections.defaultdict(list)
    ctx_anlagen = {}      # Anlage that is only a heading: label -> (ctx, first uid)
    unlabelled = {}       # "Anlage" with no number: type -> [uid]
    sub_anlagen = {}      # "Anlage I Kap VI F III": "I" -> first uid
    art_ctx = {}          # "229" -> "Art 229" (§§ numbered per Artikel)
    art_gl = collections.defaultdict(dict)   # "2" -> {"2": [uid]}: § under an Artikel heading
    units = {}
    for u in law["units"]:
        t = u["type"]
        ctx = u["anlageCtx"] or ""
        info = {"rep": u["repealed"], "type": t, "ctx": ctx}
        if t in KINDS:
            for lab in u["labels"] or []:
                if lab:
                    keys[(ctx, t, norm_unit_label(lab))].append(u["id"])
            if t in ("anlage", "anhang"):
                if not u["label"]:
                    unlabelled.setdefault(t, []).append(u["id"])
                else:
                    m = re.match(r"^(\S+)\s+\S", u["label"])
                    if m:
                        sub_anlagen.setdefault((t, anlage_key(m.group(1))), u["id"])
        if t == "para" and not ctx:
            # "Artikel 2 § 2" where the Artikel is a heading of the body
            # (IntBestG: Art 1, Art 2 Durchführungsbestimmungen §§ 1-4, Art 3)
            for part in u.get("ctx") or []:
                m = re.match(r"^(?:Artikel|Art\.?)\s+([IVX]+|\d+[a-z]?)(?![\wäöüß])", part)
                if m:
                    for lab in u["labels"] or []:
                        if lab:
                            art_gl[m.group(1)].setdefault(norm_unit_label(lab), []).append(u["id"])
        for part in ctx.split(" > ") if ctx else []:
            m = re.match(r"^(?:Artikel|Art\.?|Unterartikel)\s+(\S+)$", part)
            if m:
                art_ctx.setdefault(m.group(1), part if " > " not in ctx else ctx)
            m = re.match(r"^Anlagen?\s*(.*)$", part)
            if m:
                ctx_anlagen.setdefault(anlage_key(m.group(1)), u["id"])
        paths, rpaths, satz, tlabels = [], set(), {}, {}
        seen = set()

        def add(p):
            if p not in seen:
                seen.add(p)
                paths.append(p)

        def walk(items, prefix):
            for it in items:
                lvl = item_level(it["label"])
                if not lvl:
                    walk(it["items"], prefix)
                    continue
                p = (prefix + "/" if prefix else "") + f"{lvl}:{it['label']}"
                add(p)
                for lab in it.get("labels") or []:
                    if lab != it["label"] and item_level(lab) == lvl:
                        add((prefix + "/" if prefix else "") + f"{lvl}:{lab}")
                rep = parse_gii.WEGGEFALLEN.match(it["text"] or "") and not it["items"]
                for lab in it.get("labels") or [it["label"]]:
                    q = (prefix + "/" if prefix else "") + f"{lvl}:{lab}"
                    if rep:
                        rpaths.add(q)
                walk(it["items"], p)
        full = collections.defaultdict(list)
        recmax = {}
        for a in u["absaetze"]:
            prefix = f"abs:{a['label']}" if a["label"] else ""
            if a["label"]:
                add(prefix)
                for more in a.get("labels") or []:
                    add(f"abs:{more}")
                if parse_gii.WEGGEFALLEN.match(a["text"] or "") and not a["items"]:
                    for lab in a.get("labels") or [a["label"]]:
                        rpaths.add(f"abs:{lab}")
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
        body = " ".join(a.get("fulltext") or a["text"] for a in u["absaetze"])
        emb = set(EMBEDDED_PARA.findall(body)) if t in ("anlage", "anhang", "other") else set()
        info.update(paths=set(paths), rpaths=rpaths, satz=satz,
                    numbered=any(a["label"] for a in u["absaetze"]),
                    tlabels=tlabels, satzExact=bool(recmax),
                    implicit1=implicit_abs1(u),
                    # an Anlage reproducing a document with its own §§
                    # (collective agreements, statutes): "§ 1 Geltungsbereich
                    # § 2 ..." printed in the text
                    embedsParas={"1", "2", "3", "4"} <= emb,
                    title=u.get("title") or "")
        units[u["id"]] = info
    # designations printed only as headings (parse_gii "headings"), keyed
    # as tools/generate_lean.py keys them: never a duplicate of a unit
    for j, h in enumerate(law.get("headings") or []):
        if h["type"] not in KINDS:
            continue
        hid = f"h{j}"
        for lab in h.get("labels") or []:
            k = (h.get("anlageCtx") or "", h["type"], norm_unit_label(lab))
            if lab and k not in keys:
                keys[k].append(hid)
                units[hid] = {"rep": bool(h.get("repealed")), "type": h["type"],
                              "ctx": h.get("anlageCtx") or "", "paths": set(),
                              "rpaths": set(), "satz": {}, "numbered": False,
                              "tlabels": {}, "satzExact": False, "implicit1": False,
                              "embedsParas": False, "title": h.get("title") or "",
                              "heading": True}
    ranges = []
    for u in law["units"]:
        m = re.match(r"^(\d+[a-z]{0,2})\s*(?:bis|-|–)\s*(\d+[a-z]{0,2})$", u["label"] or "")
        if m and u["repealed"] and u["type"] in KINDS:
            ranges.append((u["anlageCtx"] or "", u["type"], label_order(m.group(1)),
                           label_order(m.group(2)), u["id"]))
    neuf = None
    for st_ in law.get("stand") or []:
        m = re.search(r"Neugefasst\s+durch\s+Bek\.?\s+v\.\s*(\d{1,2})\.(\d{1,2})\.(\d{4})",
                      st_.get("text") or "")
        if m:
            neuf = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return {"slug": law["slug"], "kind": law["kind"], "keys": dict(keys), "neuf": neuf,
            "units": units, "title": law["title"], "ctxAnlagen": ctx_anlagen,
            "unlabelled": unlabelled, "subAnlagen": sub_anlagen,
            "artCount": sum(1 for k in keys if k[1] == "art"),
            "ranges": ranges,
            "artCtx": art_ctx,
            "artGl": dict(art_gl),
            "hasKinds": sorted({k[1] for k in keys})}


# ---------------------------------------------------------------- the parser

class NameTable:
    def __init__(self, table):
        self.abbr = table["abbr"]
        self.meta = table.get("meta", {})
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
            if first in self.generic_first and nwords <= 5:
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
                if cand in self.abbr and len(cand) > 1:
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
        self.seg_mentions = {}
        self.title_mentions = []
        for t in (law.get("title"), law.get("kurztitel")):
            if t:
                self.title_mentions += [e for _, e in self.find_mentions(t)
                                        if e.get("slugs") != [law["slug"]]]
        self.unit_lfd = set()
        self.seg_text = {}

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
                prevf = next((frames[i] for i in reversed(cur + closed) if frames[i]["unit"]),
                             None)
                if (utype == "para" and not first and prevf and prevf["unit"][0] == "art"
                        and "§" in prevf["unit"][1]):
                    # "Artikel V § 1 Abs. 1 Nr. 4, § 3 Abs. 1": § 3 of Artikel V
                    art = prevf["unit"][1].split("§")[0].strip()
                    utype = "art"
                    labels = [[f"{art} § {x[0]}", x[1], x[2], x[3]] for x in labels]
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
            my = re.match(r"\s+((?:19|20)\d{2})(?![\d/])", text[end:end + 8])
            if my and not any(my.group(1) in self.T.meta.get(sl, "") for sl in attr["slugs"]):
                # "des Haushaltsgesetzes 2021" is not the Haushaltsgesetz 2026
                return ({"kind": "unknownLaw", "text": attr["text"] + " " + my.group(1)},
                        end + my.end())
            md = DATE_AFTER_RE.match(text, end)
            if md:
                d = parse_date(md)
                if d:
                    attr = dict(attr, dated=d)
            mb = BEK_AFTER_RE.match(text, end)
            if mb:
                d = parse_date(mb)
                tail = text[mb.end():mb.end() + 200]
                attr = dict(attr, bekDate=d,
                            bekPinned=not re.search(r"zuletzt|geändert|jeweils", tail))
        return attr, end

    def _read_attribution(self, text, pos):
        T = self.T
        p = ws(text, pos)
        rest = text[p:p + 400]
        if not rest:
            return None, pos
        m = re.match(r"(?:dieser|der)\s+Richtlinie(?:\s+(?=[A-ZÄÖÜ(]|\d)|(?![\wäöüß]))", rest)
        if m and (m.group(0).startswith("dieser") or re.match(
                r"[A-ZÄÖÜ][\wäöüß-]+(?:\s|$)|\(|\d", rest[m.end():])):
            # "Anhang II dieser Richtlinie", "der Richtlinie Europäische
            # Ermittlungsanordnung": a directive is EU law
            return {"kind": "oos", "cls": "eu", "text": m.group(0).strip()}, p + m.end()
        # "Art. 1 Nr. 1 V v. 15.1.2003": a dated amending act (in notes)
        m = re.match(r"(?:d\.\s+)?(?:G|V|VO|Bek\.?|AnO|Vertr\.?|Abk\.?)\s+v\.\s*\d{1,2}\.\s*\d{1,2}\.\s*\d{2,4}",
                     rest)
        if m:
            return {"kind": "oos", "cls": "datedAct", "text": m.group(0)}, p + m.end()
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
                    (noun.startswith("Gesetz") and self.law["kind"] in (
                        "verordnung", "bekanntmachung", "sonstige")):
                # "dieser Verordnung" in a Gesetz points at a regulation named
                # before it (often an EU act)
                return {"kind": "demonstrative", "text": m.group(0)}, p + m.end()
            return {"kind": "internal", "text": m.group(0)}, p + m.end()
        m = re.match(r"(?:zu|zum|zur)\s+(?:diesem|dieser)\s+(Gesetz|Verordnung|"
                     r"Anordnung|Bekanntmachung|Abkommen|Vertrag|Übereinkommen)\b", rest)
        if m:
            if (m.group(1) == "Gesetz" and self.law["kind"] == "verordnung") or \
                    (m.group(1) == "Verordnung" and self.law["kind"] == "gesetz"):
                return {"kind": "demonstrative", "text": m.group(0)}, p + m.end()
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
        # a title never runs into the next citation ("§ 290 des Gesetzes über
        # das Verfahren in Familiensachen ... in Verbindung mit der
        # Überprüfung ... nach § 12 Absatz 1")
        stop = re.search(r"[;()§]|,\s|\s(?:in\s+der\s+Fassung|gilt|gelten|ist|sind|wird|"
                         r"werden|findet|finden|entsprechend|bleibt|bleiben|"
                         r"in\s+Verbindung\s+mit|i\.\s?V\.\s?m\.)(?![\wäöüß])",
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
        fpath = seg.get("fieldPath") or ""
        parts = fpath.split("/")
        lead = []
        lead_in_force = False
        for i in range(1, len(parts)):
            lead += self.seg_mentions.get((ukey, "/".join(parts[:i])), [])
        if len(parts) > 1:
            # a list item under "Es treten in Kraft: …"
            ptxt = self.seg_text.get((ukey, "/".join(parts[:-1])), "")
            tail = ptxt
            for mb in SENT_END_RE.finditer(ptxt):
                if mb.end() < len(ptxt):
                    tail = ptxt[mb.end():]
            lead_in_force = bool(re.search(r"(?::|…)\s*$", tail) and INFORCE_VERB_RE.search(tail))
        self.seg_text[(ukey, fpath)] = text
        if not STARTER_QUICK.search(text):
            ms = [e for _, e in self.find_mentions(text)]
            uctx.extend(ms)
            self.seg_mentions[(ukey, fpath)] = ms + (
                [{"cls": "container", "text": "Anlage"}] if CONTAINER_WORD.search(text) else [])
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
                mn = NOUN_BEFORE_NR.search(before) if kw in ("Nr.", "Nummer", "Nrn.") else None
                if mn and mn.group(1) not in NR_PREV_OK:
                    # "Landstraße I. Ordnung Nr. 71", "Totalreservat Nr. 7a",
                    # "Kontrollratsgesetzes Nr. 5": the number of that thing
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
            if seg["utype"] in ("anlage", "anhang", "other") and self.is_heading(text, s, end,
                                                                               frames):
                # "§ 25 Eintragung ... § 26 Nachweis der Kosten": the table of
                # contents of a document reproduced in an Anlage
                pos = max(end, m.end())
                continue
            # a relative chain after "in Verbindung mit" continues the unit
            # cited just before it: "§ 5 Absatz 1 in Verbindung mit Absatz 3"
            if chains and any(fr["unit"] is None for fr in frames):
                gap = text[chains[-1][1]:s]
                prev = chains[-1][2][-1]
                if prev["unit"] is not None and IVM_GAP.fullmatch(gap):
                    for fr in frames:
                        if fr["unit"] is None:
                            # kept: "§ 29 Absatz 1 in Verbindung mit Satz 1
                            # Nummer 1" may mean the citing provision's Satz 1
                            fr["ivmOwn"] = list(fr["levels"])
                            first_rank = RANK[fr["levels"][0][0]] if fr["levels"] else 99
                            fr["levels"] = [lv for lv in prev["levels"]
                                            if RANK[lv[0]] < first_rank] + fr["levels"]
                            fr["unit"] = prev["unit"]
                            fr["attr"] = fr.get("relAttr") or prev["attr"]
                            fr["inherited"] = True
            if chains and any(fr["unit"] is None for fr in frames) and (
                    chains[-1][2][-1]["unit"] is not None
                    and chains[-1][2][-1]["unit"][0] in ("anlage", "anhang")
                    and re.fullmatch(r"\s+(?:unter|in)\s+(?:den|der|dem)\s+",
                                     text[chains[-1][1]:s])):
                # "in der Anlage 11 unter den Nummern 1 bis 8": numbers of the
                # Anlage just named
                prev = chains[-1][2][-1]
                for fr in frames:
                    if fr["unit"] is None:
                        fr["unit"] = prev["unit"]
                        fr["attr"] = fr.get("relAttr") or prev["attr"]
                        fr["inherited"] = True
            if chains and any(fr["unit"] is None for fr in frames) and (
                    IVM_BEFORE.search(text[max(0, s - 25):s])
                    or re.fullmatch(r"\s*", text[chains[-1][1]:s])
                    or (re.fullmatch(r"\.\s*", text[chains[-1][1]:s])
                        and text[chains[-1][1] - 1:chains[-1][1]].isdigit())
                    or (re.fullmatch(r"\s*,\s*(?:und\s+|sowie\s+|oder\s+)?",
                                     text[chains[-1][1]:s])
                        and chains[-1][2][-1].get("unanchored"))):
                # "§ 1.03 Nummer 3 ... in Verbindung mit Satz 2", "Anhang II
                # Nummer 5.7. Satz 2": the relative part continues the
                # citation before it
                prev = chains[-1][2][-1]
                for fr in frames:
                    if fr["unit"] is not None:
                        continue
                    if prev.get("unanchored") or (prev["unit"] is None and prev.get("relAttr")):
                        fr["unanchored"] = True
                    elif prev["unit"] is not None:
                        if IVM_BEFORE.search(text[max(0, s - 25):s]):
                            fr["ivmOwn"] = list(fr["levels"])
                        first_rank = RANK[fr["levels"][0][0]] if fr["levels"] else 99
                        fr["levels"] = [lv for lv in prev["levels"]
                                        if RANK[lv[0]] < first_rank] + fr["levels"]
                        fr["unit"] = prev["unit"]
                        fr["attr"] = fr.get("relAttr") or prev["attr"]
                        fr["inherited"] = True
            if re.search(r"(?<![\wäöüß])(?:Gesetz|Gesetzes|Verordnung|VO)\s*$", text[max(0, s - 12):s]):
                # "(Gesetz §§ 10, 11)": the enabling law, named generically
                for fr in frames:
                    if fr["unit"] is not None and fr["attr"] is None:
                        fr["attr"] = {"kind": "oos", "cls": "generic",
                                      "text": text[max(0, s - 12):s].strip()}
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
            if rel and ABSCHNITT_BEFORE.search(text[max(0, s - 30):s]):
                # "Abschnitt II Nr. 2", "Teil B Nummer 3": a part of something
                # this parser did not read as a unit
                for fr in frames:
                    if fr["unit"] is None:
                        fr["unanchored"] = True
            if rel and (LFD_BEFORE.search(text[max(0, s - 24):s])
                        or re.search(r"(?<![\wäöüß])dort\s+(?:in|unter|nach)?\s*$",
                                     text[max(0, s - 16):s])
                        or (chain_decimal(frames) and seg["utype"] in ("para", "art")
                            and not seg.get("unitHasDecimal"))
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
            if rel and chains:
                # "die dort in Satz 2 Buchstabe c und d aufgeführten Angaben
                # entfallen und die Angaben nach Satz 2 Buchstabe f und g": the
                # same Satz of the same foreign text, in the same sentence
                for cs, ce, cframes, _ in reversed(chains):
                    if SENT_END_RE.search(text, ce, s):
                        break
                    firsts = {tuple(f["levels"][0]) for f in cframes
                              if f["unit"] is None and f.get("unanchored") and f["levels"]}
                    for fr in frames:
                        if fr["unit"] is None and fr["levels"] and \
                                tuple(fr["levels"][0]) in firsts:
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
                at = fr.get("attr") or fr.get("relAttr")
                if at and at["kind"] == "law":
                    mentions.append((s, {"slugs": at["slugs"], "text": at["text"]}))
                elif at and at["kind"] == "oos":
                    mentions.append((s, {"cls": at["cls"], "text": at["text"]}))
                elif at and at["kind"] == "unknownLaw":
                    mentions.append((s, {"cls": "unknownInstrument", "text": at["text"]}))
            pos = max(end, m.end())
        mentions.sort(key=lambda x: x[0])
        for i in range(1, len(chains)):
            # "des § 24 Abs. 2 in Verbindung mit Abs. 3 des Pfandbriefgesetzes":
            # the name after the construction belongs to both parts
            if IVM_GAP.fullmatch(text[chains[i - 1][1]:chains[i][0]]):
                inh = [fr for fr in chains[i][2] if fr.get("inherited") and fr.get("relAttr")]
                if inh:
                    for fr in chains[i - 1][2]:
                        if fr["unit"] is not None and fr["attr"] is None:
                            fr["attr"] = inh[0]["relAttr"]
                            fr["attrShared"] = True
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
                for e in self.title_mentions:
                    yield dict(e, by="lawTitle")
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
            mend = SENT_END_RE.search(text, end)
            sent_after = text[end:mend.start() + 1 if mend else len(text)]
            # "Nummer 10 Maler ... der Anlage A zur Handwerksordnung", "der
            # Nummern 5 und 6 in Anhang IIA der Richtlinie": the relative
            # part belongs to something named after it
            container_after = bool(CONTAINER_AFTER.search(sent_after)) or any(
                end <= p < end + len(sent_after) and ("slugs" in e or e.get("cls") in (
                    "eu", "international", "repealedLaw", "unknownInstrument"))
                for p, e in mentions)
            msf = SENT_FORMER_RE.search(sent_after)
            # the former version must belong to this citation, not to the
            # citing law ("ist auf ihn diese Verordnung in der bis zum ...
            # geltenden Fassung anzuwenden")
            former_sentence = bool(msf) and not re.search(
                r"(?<![\wäöüß])(?:diese[rs]?|diesem)\s+(?:Verordnung|Gesetz|Gesetzes)\b",
                sent_after[:msf.start()])
            former = self.former_version(text, end)
            mpre = FORMER_BEFORE.search(text[max(0, s - 120):s])
            if not former and mpre:
                former = mpre.group(0).strip()
            sstart = 0
            for mb in SENT_END_RE.finditer(text, 0, s):
                sstart = mb.end()
            sent_before = text[sstart:s]
            sentence = sent_before + text[s:end] + sent_after
            if not former_sentence and GO_ON_AFTER.match(sent_after) and \
                    SENT_FORMER_RE.search(sent_before):
                former_sentence = True
            # the chain is the subject: before the end of "tritt ... in Kraft"
            in_force = any(len(sent_before) < mv.end() and mv.start() < len(sent_before) + (end - s)
                           or len(sent_before) < mv.start()
                           for mv in INFORCE_VERB_RE.finditer(sentence)) or lead_in_force
            amended_by = bool(AMENDED_BY_BEFORE.search(text[max(0, s - 60):s])) or (
                bool(DURCH_BEFORE.search(text[max(0, s - 20):s]))
                and bool(AMENDED_AFTER.match(sent_after)))
            # the enabling formula runs past dates and gazette references
            # ("Bundesgesetzbl. I S. 1776"), so its verb is looked for up to
            # the next semicolon
            enabling_body = seg["utype"] not in ("eingangsformel",) and bool(
                ENABLING_START_RE.match(sent_before) or (
                    seg["utype"] == "other" and re.match(r"\s*(?:\(\d+\)\s*)?(?:Nach|Gemäß)\s",
                                                         sent_before)
                    and re.search(r"(?<![\wäöüß])(?:wird|werden)\s[^.;]{0,300}?übertragen",
                                  text[s:s + 600]))) and bool(
                ENABLING_VERB_RE.search(sent_before + text[s:s + 900].split(";")[0]))
            ctx = text[max(0, s - 90):min(len(text), end + 90)]
            in_note = seg["note"] or next(("textnachweis" for a, b in note_spans
                                           if a <= s < b), None)
            in_amend = any(a <= s < b for a, b in amend_spans)
            for fr in frames:
                out.append({"frame": fr, "text": chain_text, "ctx": ctx,
                            "offset": s, "former": former, "note": in_note,
                            "amend": in_amend, "possessive": possessive,
                            "context": cl, "lead": lead,
                            "containerAfter": container_after,
                            "formerSentence": former_sentence,
                            "inForce": in_force, "amendedBy": amended_by,
                            "enablingBody": enabling_body})
        uctx.extend(e for _, e in mentions)
        self.seg_mentions[(ukey, fpath)] = [e for _, e in mentions] + (
            [{"cls": "container", "text": "Anlage"}] if CONTAINER_WORD.search(text) else [])
        if lfd_pos is not None:
            self.unit_lfd.add(ukey)
        return out

    @staticmethod
    def is_heading(text, s, end, frames):
        if len(frames) != 1 or frames[0]["unit"] is None or frames[0]["levels"] \
                or frames[0].get("attr") or frames[0]["unit"][0] != "para":
            return False
        if not re.match(r"\s+[A-ZÄÖÜ][a-zäöüß]", text[end:end + 3]):
            return False
        m = re.match(r"(\d+)", frames[0]["unit"][1])
        if not m:
            return False
        n = int(m.group(1))
        win = text[max(0, s - 300):end + 300]
        return bool(re.search(rf"§\s?{n - 1}[a-z]?\s+[A-ZÄÖÜ]", win)
                    or re.search(rf"§\s?{n + 1}[a-z]?\s+[A-ZÄÖÜ]", win))

    @staticmethod
    def former_version(text, end):
        m = FORMER_RE.match(text[end:end + 320])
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
                    "„" in s or '"' in s or "wie folgt" in s or "folgende Fassung" in s
                    or re.search(r"\b(die|der|das)\s+(Angabe|Wörter|Wort|Zahl|Zahlen)\b", s)
                    or re.search(r"(?:§|Artikel|Absatz|Satz|Nummer|Buchstabe)\s+\S+\s+"
                                 r"(?:wird|werden)\s+aufgehoben", s)):
                spans.append((sm.start(), sm.end()))
        return spans


def chain_decimal(frames):
    """A chain with a decimal Nummer ("Nummern 8.1, 8.2, 15, 19"): table
    numbering of an Anlage, not the list of a §."""
    return any(k in ("nr", "abs") and re.match(r"\d+\.\d", v)
               for fr in frames for k, v in fr["levels"])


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


def init_worker(table, model_dir):
    G["T"] = NameTable(table)
    G["model"] = model_dir


NONPATH_LEVELS = {"teil", "kap", "abschn", "unterabschn", "tabelle", "spalte", "zeile",
                  "anstrich", "rn", "uabs", "regel", "lfdnr", "gliedz"}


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
        "_lead": hit["lead"], "_containerAfter": hit["containerAfter"],
        "_formerSentence": hit["formerSentence"],
        "_inForce": hit["inForce"], "_amendedBy": hit["amendedBy"],
        "_enablingBody": hit["enablingBody"],
    }
    if fr.get("ivmOwn") is not None:
        row["_ivmOwn"] = fr["ivmOwn"]
    if fr.get("inherited"):
        row["inherited"] = True
    if seg.get("urepealed"):
        row["srcRepealed"] = True       # the citing unit is itself repealed
    if seg["utype"] == "eingangsformel":
        row["enablingClause"] = True    # unit E checks these
    if relative:
        own = [k for k, _ in levels]
        ranks = [RANK[k] for k in own if k in PATH_LEVELS]
        decimal = any(k in ("nr", "abs") and re.match(r"\d+\.\d", v) for k, v in levels)
        big = any(k == "nr" and re.match(r"\d{4,}", v) for k, v in levels)
        if fr.get("unanchored") or not any(k in PATH_LEVELS or k == "satz" for k in own) \
                or ranks != sorted(ranks) or seg["fieldPath"] == "title" or (
                    (decimal and not seg.get("unitHasDecimal") or big)
                    and seg["utype"] in ("para", "art")):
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
    path = os.path.join(G["model"], slug + ".json")
    t0 = time.time()
    try:
        with open(path, encoding="utf-8") as fh:
            law = json.load(fh)
    except Exception as e:  # noqa: BLE001
        return slug, None, None, repr(e)
    struct = build_struct(law)
    law["hasArt"] = any(u["type"] == "art" for u in law["units"])
    f = Finder(G["T"], law)
    rows = []
    amend_units = {u["id"] for u in law["units"]
                   if u["title"] and re.match(r"^\(?(Änderung|Aufhebung)\s+(des|der|von)\b",
                                              u["title"])}
    decimal_units = {u["id"] for u in law["units"]
                     if any("." in x for x in struct["units"][u["id"]]["paths"])}
    for seg in iter_segments(law):
        if seg["unit"] in amend_units and seg["note"] is None:
            seg["utitle_amend"] = True
        seg["unitHasDecimal"] = seg["unit"] in decimal_units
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


def roman_int(s):
    vals = {"I": 1, "V": 5, "X": 10}
    n = 0
    for a, b in zip(s, s[1:] + " "):
        v = vals[a]
        n += -v if b != " " and vals.get(b, 0) > v else v
    return n


def find_unit(st, utype, label, src_ctx, same_law):
    """Units for a target designation. Returns (uids, ctx, how) or None.
    ctx is the numbering context the unit was found in ("" = body); how
    is None for a unit of the model, "heading" for an Anlage or Artikel
    that the model has only as a heading (units inside it carry its name
    in anlageCtx)."""
    keys = st["keys"]
    src_ctx = src_ctx or ""
    raw = (label or "").strip()
    m = re.match(r"^([IVX]+|\d+[a-z]?)\s*§\s*(\S+)$", raw)
    if m and utype == "art":
        # "Artikel 229 § 6 EGBGB": § 6 numbered inside Artikel 229
        ctx = st["artCtx"].get(m.group(1))
        lab = norm_unit_label(m.group(2))
        if ctx is not None and keys.get((ctx, "para", lab)):
            return keys[(ctx, "para", lab)], ctx, "artPara"
        u = keys.get(("", "art", norm_unit_label(raw)))
        if u:
            return u, "", None
        gl = st.get("artGl", {}).get(m.group(1), {}).get(lab)
        if gl and keys.get(("", "para", lab)) == gl:
            # the § under the Artikel heading of the body
            return gl, "", "artPara"
        return None
    lab = norm_unit_label(raw)
    if utype in ("anlage", "anhang"):
        k = anlage_key(lab) if lab else ""
        if k:
            order = [src_ctx, ""] if same_law else [""]
            for ctx in order:
                if keys.get((ctx, utype, k)):
                    return keys[(ctx, utype, k)], ctx, None
            for kk, v in keys.items():
                if kk[1] == utype and kk[2] == k:
                    return v, kk[0], None
            if utype == "anlage" and k in st["ctxAnlagen"]:
                return [st["ctxAnlagen"][k]], "", "heading"
            if (utype, k) in st["subAnlagen"]:
                # "Anlage I" of the Einigungsvertrag: printed as "Anlage I
                # Kap VI F III" etc.
                return [st["subAnlagen"][(utype, k)]], "", "heading"
            return None
        if st["unlabelled"].get(utype):
            # "die Anlage zu diesem Gesetz": the one unnumbered Anlage
            return st["unlabelled"][utype], "", "unlabelled"
        for kk, v in keys.items():
            if kk[1] == utype:
                return v, kk[0], None
        if utype == "anlage" and st["ctxAnlagen"]:
            return [next(iter(st["ctxAnlagen"].values()))], "", "heading"
        # a single unlabelled "Anlage" has no key in the model
        return None
    order = [src_ctx, ""] if same_law and src_ctx else [""]
    for ctx in order:
        if keys.get((ctx, utype, lab)):
            return keys[(ctx, utype, lab)], ctx, None
    if not same_law:
        for kk, v in keys.items():
            if kk[1] == utype and kk[2] == lab:
                return v, kk[0], None
    if utype == "art" and re.fullmatch(r"[IVX]+", lab) and not any(
            k[1] == "art" and re.fullmatch(r"[IVX]+", k[2]) for k in keys):
        # "Artikel I des Grundgesetzes" in a law that numbers its Artikel
        # in Arabic numerals
        n = roman_int(lab)
        if n and keys.get(("", "art", str(n))):
            return keys[("", "art", str(n))], "", "romanArt"
    if utype == "art" and lab in st["artCtx"]:
        ctx = st["artCtx"][lab]
        first = next((v for kk, v in keys.items() if kk[0] == ctx), None)
        if first:
            return first, "", "heading"
    o = label_order(lab)
    if o:
        for ctx, kind, lo, hi, uid in st["ranges"]:
            if kind == utype and lo and hi and lo <= o <= hi and (
                    ctx == "" or (same_law and ctx == src_ctx)):
                # "§§ 368 bis 376d (weggefallen)" covers § 368c
                return [uid], ctx, "rangeCover"
    return None


HIGHER_ABS_RE = re.compile(r"(?<![\wäöüß])(?:Absatz|Abs\.)\s*(?:[2-9]|[1-9]\d)[a-z]?(?![\d])"
                           r"|(?<![\wäöüß])(?:Absätze|Absätzen)(?![\wäöüß])")


def check_target(st, utype, label, path, satz, src, same_law, relative, chain=""):
    """Executable verdict for one target in one law structure.
    Returns (status, extras). extras may rewrite the target: "ctx" (the
    numbering context it was found in), "label2"/"path2" (what the
    citation designates in the model's terms), "pathUnchecked" (the part
    of the cited path that the model cannot show; only the rest, "path2",
    is checked). `chain` is the text of the whole citation chain."""
    ex = {}
    if relative:
        if src["unit"] is None:
            return "unitMissing", ex
        uids, ctx, how = [src["unit"]], src["anlageCtx"] or "", None
    else:
        r = find_unit(st, utype, label, src["anlageCtx"], same_law)
        if not r:
            # "Artikel 115 Buchstabe a" = Artikel 115a (older style)
            mb = re.fullmatch(r"bst:([a-z])", path or "")
            if mb and utype in ("para", "art"):
                r2 = find_unit(st, utype, (label or "") + mb.group(1), src["anlageCtx"],
                               same_law)
                if r2:
                    ex.update(label2=(label or "") + mb.group(1), path2="", ctx=r2[1],
                              pathNote="letterUnit")
                    return check_target(st, utype, ex["label2"], "", None, src, same_law,
                                        False)[0], ex
            return "unitMissing", ex
        uids, ctx, how = r
    ex["ctx"] = ctx
    if how == "artPara":
        # "Artikel 229 § 6": the model's unit is § 6 in context "Art 229"
        ex.update(type2="para", label2=re.split(r"§\s*", label or "")[-1].strip())
    elif how == "romanArt":
        ex.update(label2=str(roman_int(norm_unit_label(label))), targetVia=how)
    elif how:
        ex["targetVia"] = how
    infos = [st["units"][u] for u in uids]
    if len(uids) > 1 and utype in ("para", "art"):
        ex["targetUnits"] = len(uids)
    if how in ("heading", "unlabelled"):
        if path:
            ex.update(path2="", pathUnchecked=path)
        return "resolved", ex
    if all(i["rep"] for i in infos):
        return "repealedTarget", ex
    if utype in ("anlage", "anhang") or any(i["type"] in ("anlage", "anhang", "other")
                                            for i in infos):
        # Anlagen are mostly tables; their inner numbering is not checked
        if path:
            ex.update(path2="", pathUnchecked=path)
        return "resolved", ex
    infos = [i for i in infos if not i["rep"]]
    if path:
        ex["pathChecked"] = True
        allp = set().union(*(i["paths"] for i in infos))
        if path in allp:
            if all(path in i["rpaths"] for i in infos if path in i["paths"]):
                ex["repealedLevel"] = "path"
                return "repealedTarget", ex
        elif any(path in i["rpaths"] for i in infos):
            # "3. bis 6. (weggefallen)": Nummer 4 is in the repealed range
            ex["repealedLevel"] = "path"
            return "repealedTarget", ex
        else:
            pre, _, rest = path.partition("/") if path.startswith("abs:") else ("", "", path)
            want = [x.split(":", 1)[1] for x in rest.split("/") if x]
            m_other = re.fullmatch(r"abs:[^/]+/(nr:[^/]+)", path)
            others = [x for x in allp if m_other and x.endswith("/" + m_other.group(1))
                      and re.fullmatch(r"abs:[^/]+/nr:[^/]+", x)] if m_other else []
            parts = path.split("/")
            rep_anc = next(("/".join(parts[:k]) for k in range(1, len(parts))
                            if "/".join(parts[:k]) in allp and all(
                                "/".join(parts[:k]) in i["rpaths"] for i in infos
                                if "/".join(parts[:k]) in i["paths"])), None)
            omit = sorted({x for i in infos if i["numbered"] for x in i["paths"]
                           if x.startswith("abs:") and x.partition("/")[2] == path}) \
                if path.startswith(("nr:", "bst:")) else []
            # only Absatz 1, and only when no Satz is cited: "§ 236a Satz 5
            # Nr. 1" of a § now split into Absätze is not Absatz 1 Satz 5
            omit_pick = ("abs:1/" + path) if ("abs:1/" + path) in omit and not satz else None
            if rep_anc:
                # "§ 98 Absatz 2b Nummer 1" where Absatz 2b is "(weggefallen)"
                # the kernel checks the repealed Absatz; the rest is below it
                ex.update(repealedLevel="path", pathNote="repealedAncestor", path2=rep_anc,
                          pathUnchecked=path)
                return "repealedTarget", ex
            # (a bare "§ 18 Absatz 1" of a § now printed without Absätze stays
            # a fault: often the other Absätze were repealed and the cited
            # content may be gone; a cited Nummer can be checked)
            if pre == "abs:1" and rest and not any(i["numbered"] or i["implicit1"]
                                                   for i in infos) \
                    and not HIGHER_ABS_RE.search(chain):
                # "§ 184 Absatz 1 Satz 3 Nummer 1" of a § printed without
                # Absatz numbers: the § is its Absatz 1, check the rest
                st2, ex2 = check_target(st, utype, label, rest, satz, src, same_law,
                                        relative, chain)
                ex.update(ex2)
                ex.update(path2=ex2.get("path2", rest), pathNote="singleAbs")
                return st2, ex
            if omit_pick:
                # "§ 96 Nr. 2 bis 4" of a § whose list is in Absatz 1: the
                # Absatz left out (Absatz 1, or the only Absatz with that list)
                ex.update(path2=omit_pick, pathNote="absOmitted")
                if all(omit_pick in i["rpaths"] for i in infos if omit_pick in i["paths"]):
                    ex["repealedLevel"] = "path"
                    return "repealedTarget", ex
                return "resolved", ex
            if pre == "abs:1" and any(i["implicit1"] for i in infos):
                # Absatz 1 printed without "(1)": its items hang under the unit
                p2 = rest if rest in allp else ""
                ex.update(path2=p2, pathUnchecked=path, pathNote="implicitAbs1")
            elif (not pre or pre in allp) and want and any(
                    all(w in i["tlabels"].get(pre, ()) for w in want) for i in infos):
                # list labels printed in the text (a table used as a list)
                ex.update(path2=pre, pathUnchecked=path, pathNote="textLabel")
            elif re.search(r"nr:(\d+)([a-z])$", path) and re.sub(
                    r"nr:(\d+)([a-z])$", r"nr:\1/bst:\2", path) in allp:
                # "§ 10 Ziff. 1, 2, 3a und 3c": Nummer 3 Buchstabe c
                ex.update(path2=re.sub(r"nr:(\d+)([a-z])$", r"nr:\1/bst:\2", path),
                          pathNote="compoundItem")
            elif re.fullmatch(r"bst:[a-z]", path) and utype in ("para", "art") and \
                    find_unit(st, utype, (label or "") + path[-1], src["anlageCtx"], same_law):
                # "Artikel 115 Buchstabe a des Grundgesetzes" = Artikel 115a
                r2 = find_unit(st, utype, (label or "") + path[-1], src["anlageCtx"],
                               same_law)
                ex.update(label2=(label or "") + path[-1], path2="", ctx=r2[1],
                          pathNote="letterUnit")
            elif relative and len(others) == 1:
                # "die unter Nummern 4 bis 6 bezeichneten Personen" in an
                # Absatz whose own list has no such Nummer: the one list of
                # the § that has it
                ex.update(path2=others[0], pathNote="nrInOtherAbs")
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


def apply_ex(tgt, row, ex):
    """Write a reading's extras into the target and row."""
    if "ctx" in ex:
        tgt["anlageCtx"] = ex["ctx"]
    if "label2" in ex:
        tgt["label"] = ex["label2"]
    if "type2" in ex:
        tgt["unitType"] = ex["type2"]
    if "path2" in ex:
        tgt["path"] = ex["path2"]
    for k, v in ex.items():
        if k not in ("ctx", "label2", "path2", "type2"):
            row[k] = v


FAULTS = ("unitMissing", "pathMissing", "repealedTarget", "satzMissing")
INKRAFT_RE = re.compile(r"Inkrafttreten|Außerkrafttreten|Geltungsdauer")



def companion_docs(laws):
    """Annexes that GII publishes as documents of their own ("BinSchUO2018Anh
    II" next to "BinSchUO 2018"): base slug -> companion slugs."""
    by_abk = collections.defaultdict(list)
    for law in laws:
        for a in {law.get("jurabk"), law.get("amtabk")} - {None, ""}:
            by_abk[re.sub(r"\s+", "", a)].append(law["slug"])
    out = collections.defaultdict(list)
    for law in laws:
        m = re.match(r"^(.+?)\s*(?:Anh|Anl)(?:\s|_|$)", law.get("jurabk") or "")
        if not m:
            continue
        for base in by_abk.get(re.sub(r"\s+", "", m.group(1)), []):
            if base != law["slug"]:
                out[base].append(law["slug"])
    return dict(out)


def resolve_row(row, structs, dates, companions=None):
    attr = row["_attr"]
    tgt = {"slug": None, "lawText": None, "unitType": None, "label": None,
           "anlageCtx": None, "path": "", "satz": row["_satz"]}
    status, cls = None, None
    src = row["src"]
    src_slug = src["slug"]
    own_st = structs[src_slug]
    src_info = own_st["units"].get(src["unit"]) if src["unit"] is not None else None
    utype, label = row["_utype"], row["_label"]
    relative = row["form"] == "relative"
    tgt["unitType"] = utype
    tgt["label"] = label
    tgt["path"] = path_str(row["_pathLevels"])
    if row["_other"]:
        row["subdiv"] = row["_other"]
    demonstrative = bool(attr and attr["kind"] == "demonstrative")
    if demonstrative:
        row["demonstrative"] = attr["text"]
        attr = None
    bare = not relative and (attr is None)
    ex = {}
    if row["_amendedBy"]:
        # "zuletzt geändert durch Artikel 279 des Einführungsgesetzes zum
        # Strafgesetzbuch vom 2. März 1974": the amending act
        row["_amend"] = True

    def check(slug, same, ut=utype, lab=label, path=None, rel=False):
        return check_target(structs[slug], ut, lab, tgt["path"] if path is None else path,
                            tgt["satz"], src, same, rel, row["text"])

    if relative or attr is None or attr["kind"] == "internal":
        tgt["slug"] = src_slug
        if attr and attr["kind"] == "internal":
            tgt["lawText"] = attr["text"]
        if bare and utype == "para" and src_info and src_info.get("embedsParas"):
            # "§ 9" inside an Anlage that reproduces a collective agreement
            # with its own §§: the agreement's § 9
            status, cls = "outOfScope", "anlageText"
            row["noteStatus"] = "notChecked"
            bare = False
        else:
            status, ex = check(src_slug, True, rel=relative)
    elif attr["kind"] == "law":
        slug, amb = pick_law(attr["slugs"], dates)
        if amb:
            # several laws carry the name: the citing law itself if it is one
            # of them, else the one where the target resolves, else the most
            # recent (and then never a fault: see below)
            if src_slug in attr["slugs"]:
                slug = src_slug
            else:
                for cand in sorted(attr["slugs"], key=lambda x: dates.get(x) or "",
                                   reverse=True):
                    if cand in structs and check(cand, False)[0] == "resolved":
                        slug = cand
                        break
        tgt["slug"] = slug
        tgt["lawText"] = attr["text"]
        if amb:
            row["lawAmbiguous"] = sorted(attr["slugs"])
        if slug not in structs:
            status = "lawUnresolved"
            row["lawNotLoaded"] = True
        elif row.get("_attrShared") and utype in ("para", "art") and \
                utype not in structs[slug]["hasKinds"]:
            # "entgegen Artikel 14 Abs. 2, auch in Verbindung mit Artikel 14
            # Abs. 3 oder § 63d Nr. 3 der Luftverkehrs-Zulassungs-Ordnung": the
            # name belongs to the § only
            tgt["slug"], tgt["lawText"] = src_slug, None
            status, ex = check(src_slug, True)
            bare = True
            row["form"] = "internal"
            row["attrNotShared"] = True
        elif slug != src_slug and utype in ("para", "art", "anhang") and \
                utype not in structs[slug]["hasKinds"] and not (
                    utype == "art" and structs[slug]["artCtx"]):
            # "Artikel 3 des Gesetzes über X" where X (as consolidated) has
            # only §§: the article of the original act, not checkable here
            status, cls = "outOfScope", "unitTypeAbsent"
        else:
            status, ex = check(slug, slug == src_slug)
            if status != "resolved" and row.get("_attrShared") and slug != src_slug:
                # "§ 93 Absatz 1a und § 4 des Betriebsrentengesetzes": the
                # name may belong to the last § only
                st2, ex2 = check(src_slug, True)
                if st2 == "resolved":
                    status, ex = st2, ex2
                    tgt["slug"] = src_slug
                    tgt["lawText"] = None
                    row["form"] = "internal"
                    row["attrNotShared"] = True
            if status == "unitMissing" and slug != src_slug and companions and \
                    utype in ("para", "art"):
                # "§ 7.03 Nummer 2 der Binnenschiffsuntersuchungsordnung": the
                # § is in its Anhang II, a GII document of its own
                hits = [(comp,) + check(comp, False) for comp in companions.get(slug, ())
                        if comp in structs]
                hits = [h for h in hits if h[1] != "unitMissing"]
                if len(hits) > 1:
                    # "Anhang II Teil III Kapitel 7 § 7.03": the Anhang named
                    before = row["ctx"].split(row["text"])[0]
                    ma = re.search(r"Anh(?:ang|\.)\s+([IVX]+)(?![\wäöüß])[^§]{0,80}$", before)
                    hits = [h for h in hits if ma and h[0].endswith("_" + ma.group(1).lower())] \
                        or [h for h in hits if h[1] == "resolved"]
                if len(hits) == 1:
                    tgt["slug"], status, ex = hits[0][0], hits[0][1], dict(
                        hits[0][2], targetVia="companionDoc")
            if amb and status in FAULTS and slug != src_slug:
                # "Anlage 2 oder 3 EBV": the name fits several laws and the
                # target is in none of them
                row["noteStatus"] = status
                status = "lawUnresolved"
                ex = {}
            law_date = dates.get(tgt["slug"]) or ""
            dated = attr.get("dated")
            bek = attr.get("bekDate")
            neuf = structs[tgt["slug"]].get("neuf") or ""
            if status in FAULTS and ((dated and law_date and dated != law_date)
                                     or (bek and law_date and bek < law_date)
                                     or (bek and neuf and bek < neuf)
                                     or attr.get("bekPinned")):
                # "des Pflanzenschutzgesetzes in der Fassung der Bekanntmachung
                # vom 14. Mai 1998": an earlier law or version of that name
                row["citedDate"] = dated or bek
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
    chosen = ex
    if relative and status in FAULTS and not row.get("_relAttr") and not row.get("_unanchored") \
            and (row["_containerAfter"] or row["_lead"]):
        # "Nummer 10 Maler und Lackierer … der Anlage A zur Handwerksordnung";
        # a list whose lead-in names the instrument ("nach der Anlage
        # Abschnitt A: … Nummer 7 Buchstabe b bis d")
        row["_unanchoredCtx"] = True
    if relative and row.get("_unanchoredCtx") and not row.get("_alt"):
        row["noteStatus"] = status
        status, cls = "outOfScope", "ambiguousContext"
        row["contextNames"] = [c["text"] for c in (row["_lead"] or row["_context"])[:3]]
        ex = {}
    if relative and (row.get("_relAttr") or row.get("_unanchored")):
        ra = row.get("_relAttr")
        row["noteStatus"] = status
        status, cls = "outOfScope", "unanchored"
        if ra and ra["kind"] == "oos":
            cls = ra["cls"]
        if ra:
            tgt["lawText"] = ra["text"]
            tgt["slug"] = None
        chosen = {}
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
            st2, ex2 = check(aslug, aslug == src_slug, ut=alt["unit"][0],
                             lab=alt["unit"][1], path=apath)
            if st2 == "resolved":
                status, chosen = st2, ex2
                tgt.update(slug=aslug, unitType=alt["unit"][0], label=alt["unit"][1],
                           path=apath, lawText=at["text"] if at else None)
                row["form"] = "internal" if aslug == src_slug else "external"
                row["inherited"] = "list"
            elif status in ("unitMissing", "pathMissing") or row.get("_unanchoredCtx"):
                row["noteStatus"] = status
                row["altTarget"] = f"{alt['unit'][0]} {alt['unit'][1]} {apath}".strip()
                status, cls = "outOfScope", "ambiguousContext"
    # a bare citation that does not resolve in its own law may belong to an
    # instrument named nearby ("die Vorschriften der Zivilprozessordnung
    # über Zustellungen (§§ 166 bis 190)", "§ 543 in Verbindung mit § 569
    # des Bürgerlichen Gesetzbuchs", the enabling law in an Eingangsformel)
    if (attr and attr["kind"] == "internal" and status in ("unitMissing", "pathMissing")
            and row["_context"] and not (src["type"] in ("anlage", "anhang") or src["anlageCtx"])):
        # "§§ 44 und 44a dieses Gesetzes" in a Maßgabe to a law named at
        # its start: try that law
        bare = True
    lead = [m for m in row["_lead"] if m.get("cls") != "container"]
    context_first = src["type"] == "eingangsformel" or row["_possessive"] or demonstrative
    if status in FAULTS and row["_formerSentence"] and not row["_former"]:
        # "… § 609 Absatz 7 … in der bis einschließlich 12. Oktober 2023
        # geltenden Fassung": the sentence names a former version
        row["_former"] = "sentence"
    if bare and (row["_former"] or row["_amend"]) and status in FAULTS:
        bare = False      # classified as pinned version / amendment below
    if bare and (status in FAULTS or context_first):
        own_status = status
        for c in row["_context"]:
            if "slugs" not in c:
                continue
            slug, _ = pick_law(c["slugs"], dates)
            if slug == src_slug or slug not in structs:
                continue
            st2, ex2 = check(slug, False)
            if st2 == "resolved":
                status, chosen = st2, ex2
                tgt["slug"] = slug
                tgt["lawText"] = c["text"]
                row["form"] = "external"
                row["attrBy"] = "context:" + c["by"]
                break
        else:
            keep_own = own_status in ("repealedTarget", "satzMissing", "resolved") \
                and not context_first and not lead
            if keep_own:
                pass
            elif row["_context"]:
                row["noteStatus"] = own_status
                near = row["_context"][0]
                if "cls" in near and near["cls"] in ("eu", "international", "repealedLaw"):
                    status, cls = "outOfScope", near["cls"]
                    row["attrBy"] = "context:" + near["by"]
                    tgt["lawText"] = near["text"]
                else:
                    status, cls = "outOfScope", "ambiguousContext"
                row["contextNames"] = [c["text"] for c in row["_context"][:3]]
                chosen = {}
            elif row["_possessive"] or demonstrative:
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "anaphoric"
                chosen = {}
            elif own_status == "unitMissing" and utype not in own_st["hasKinds"] and not (
                    utype == "art" and own_st["artCtx"]):
                # "Artikel 101" in a law of §§ only, nothing named nearby
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "unitTypeAbsent"
                chosen = {}
            elif own_status in ("unitMissing", "pathMissing") and src["fieldPath"] != "title" \
                    and (src["type"] in ("anlage", "anhang") or src["anlageCtx"]):
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "anlageText"
                chosen = {}
            elif own_status == "unitMissing" and utype == "art" and TREATY_LAW_RE.match(
                    own_st.get("title") or ""):
                # "Artikel 49" in a Vertragsgesetz: the treaty's Artikel
                row["noteStatus"] = own_status
                status, cls = "outOfScope", "international"
                row["attrBy"] = "treatyLaw"
                chosen = {}
    elif (attr and attr["kind"] == "internal" and status in ("unitMissing", "pathMissing")
          and src["fieldPath"] != "title"
          and (src["type"] in ("anlage", "anhang") or src["anlageCtx"])):
        # "dieses Gesetzes" inside an Anlage that reproduces another text
        row["noteStatus"] = status
        status, cls = "outOfScope", "anlageText"
        chosen = {}
    if status in ("unitMissing", "pathMissing") and row.get("_ivmOwn") and src["unit"] is not None \
            and src["type"] in ("para", "art") and src_info and not src_info["rep"]:
        # "§ 29 Absatz 1 in Verbindung mit Satz 1 Nummer 1 Buchstabe c": read
        # as § 29 Absatz 1 Satz 1 the target is not there; the citing
        # provision's own Satz 1 is meant
        own = row["_ivmOwn"]
        first_rank = RANK[own[0][0]] if own else 99
        spath = [tuple(x.split(":", 1)) for x in (src["path"] or "").split("/") if ":" in x]
        lv = [x for x in spath if x[0] in PATH_LEVELS and RANK[x[0]] < first_rank] + \
            [x for x in own if x[0] in PATH_LEVELS]
        opath = path_str(lv)
        st2, ex2 = check(src_slug, True, ut=src["type"], lab=src["label"], path=opath, rel=True)
        if st2 == "resolved":
            row["noteStatus"] = status
            status, chosen = st2, ex2
            tgt.update(slug=src_slug, unitType=src["type"], label=src["label"], path=opath,
                       lawText=None, anlageCtx=src["anlageCtx"] or "")
            row["form"] = "relative"
            row["inherited"] = "ivmOwn"
    if status in FAULTS and row["_inForce"]:
        # "§ 2 tritt am 1. Juli 2023 außer Kraft": the in-force or expiry
        # clause names the provision it ends
        row["noteStatus"] = status
        status, cls = "outOfScope", "inForceClause"
        chosen = {}
    elif status in FAULTS and row["_enablingBody"]:
        # "Auf Grund der §§ 172 und 174 Abs. 3 des Bundesbeamtengesetzes in der
        # Fassung vom 22. Oktober 1965 ... wird bestimmt": the legal basis as
        # it stood when the instrument was made (unit E checks these)
        row["noteStatus"] = status
        status, cls = "outOfScope", "enablingClause"
        row["enablingClause"] = True
        chosen = {}
    if (status in FAULTS and utype == "art" and tgt["slug"] == src_slug and src_info
            and (INKRAFT_RE.search(src_info.get("title") or "") or own_st["artCount"] >= 3)):
        # "Artikel 1 § 50 tritt am Tag nach der Verkündung in Kraft" in an
        # amending act: its amending articles are consumed, not loose ends
        row["noteStatus"] = status
        status, cls = "outOfScope", "amendingArticle"
        chosen = {}
    apply_ex(tgt, row, chosen)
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
    if tgt["anlageCtx"] is None and tgt["slug"] and status != "outOfScope" and not relative:
        tgt["anlageCtx"] = ""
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
    companions = companion_docs(laws)
    only = None
    write_results = True
    if len(argv) > 1 and argv[1] not in ("--all",):
        only = set(argv[1].split(","))
        write_results = "--results" in argv
    model = os.path.join(d, "model")
    slugs = [law["slug"] for law in laws
             if os.path.exists(os.path.join(model, law["slug"] + ".json"))]
    # targets need the structure of every law, so all laws are parsed even
    # when only some are written
    structs, rows_by = {}, {}
    errors = {}
    with Pool(int(os.environ.get("DELAW_PROCS", "16")), initializer=init_worker,
              initargs=(table, model)) as pool:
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
            r = resolve_row(r, structs, dates, companions)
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
        "faultsBySourceType": dict(sorted(collections.Counter(
            f"{r['status']}/{r['src']['type']}" for r in fault_rows).items())),
        "faultsPathRepealed": sum(1 for r in fault_rows if r.get("repealedLevel") == "path"),
        "rowsWithTargetVia": dict(collections.Counter(
            r["targetVia"] for rs in [fault_rows] for r in rs if r.get("targetVia"))),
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
