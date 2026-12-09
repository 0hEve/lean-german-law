"""Text helpers for the definition tools (unit D).

Shared by tools/find_definitions.py (extraction) and
tools/check_definitions.py (definition references). Everything here
is a heuristic over plain text; nothing is proved.

Term identity. A term is compared through its *canonical keys*:
lower case, umlauts folded (ä -> a, ß -> ss), and inflection endings
stripped word by word (`canon_word`). Nouns lose -innen, -in, -en,
-es, -e, -n, -s (twice at most); "Unternehmer" and "Unternehmen" stay
apart ("unternehmer", "unternehm"), because -er is never stripped
from a noun. Adjectives (lower-case words) also lose -er, -em, -es.
A term of several words has several keys: the whole phrase, its head
noun, and for "Erzeuger von Abfällen" its first noun (`term_keys`).
Two terms match when they share a key. Both tools use the same
function, so the Lean check (which compares keys by string equality)
and the Python check agree by construction.
"""
import re

UML = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "Ä": "a", "Ö": "o", "Ü": "u",
                     "ß": "ss", "é": "e", "è": "e"})

NOUN_SUFFIXES = ("innen", "in", "en", "es", "e", "n", "s")
ADJ_SUFFIXES = ("en", "er", "em", "es", "e")

ARTICLES = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "eines",
            "einem", "einen", "als", "jede", "jeder", "jedes", "alle", "auch", "sonstige",
            "sonstigen", "sonstiger"}
# words that link a noun to a following complement inside one term:
# "Erzeuger von Abfällen", "Einkünfte aus Kapitalvermögen"
LINKS = {"von", "aus", "des", "der", "für", "zur", "zum", "mit", "im", "in", "am", "an",
         "nach", "über", "auf", "bei", "unter", "einer", "eines", "eines", "dem", "den",
         "vom", "ohne", "gegen", "zu"}
FORWARD_LINKS = {"von", "aus", "des", "der", "für", "zur", "zum", "eines", "einer"}
CONJ = {"und", "oder", "sowie", "bzw.", "beziehungsweise"}

WORD = r"[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß]*(?:-[\wÄÖÜäöüß]+)*-?"


def fold(s):
    return s.translate(UML).lower()


def canon_word(w):
    """Canonical form of one word (see module docstring)."""
    w = w.strip("„“”\"'‚‘’»«()[],;:.")
    if not w:
        return ""
    noun = w[0].isupper()
    s = fold(w)
    # hyphenated compound: canonicalise the last part only
    head, sep, last = s.rpartition("-")
    if sep and last:
        return head + "-" + _strip(last, noun)
    return _strip(s, noun)


def _strip(s, noun):
    # "Geheimnis", "Geheimnisses", "Geheimnisse": the stem keeps -nis
    m = re.match(r"^(.*nis)(?:s|se|sen|ses)?$", s)
    if noun and m and len(m.group(1)) >= 5:
        return m.group(1)
    if noun:
        # Latin plurals: "Materialien"/"Material", "Kriterien"/"Kriterium"
        if s.endswith("ialien") and len(s) > 7:
            return s[:-3]
        if s.endswith("ium") and len(s) > 5:
            return s[:-2]
        # nominalised adjectives and participles: "Schutzberechtigter",
        # "Angehöriger", "Verantwortlicher", "Versicherter" lose -er like
        # "Schutzberechtigte"/"Schutzberechtigten" lose -e/-en; "Mieter",
        # "Arbeiter", "Vertreter", "Meister", "Zahlungsdienstleister" keep it
        m = re.match(r"^(.*(?:ig|lich|isch|[^eis]t))er$", s)
        if m and len(m.group(1)) >= 5:
            return m.group(1)
    for _ in range(2):
        for suf in (NOUN_SUFFIXES if noun else ADJ_SUFFIXES + ("n", "s")):
            if s.endswith(suf) and len(s) - len(suf) >= 3:
                s = s[:-len(suf)]
                break
        else:
            break
        if not noun:
            break
    return s


def is_noun(w):
    w = w.strip("„“”\"'‚‘’»«()")
    return bool(w) and (w[0].isupper() or (w[0].isdigit() and "-" in w))


def phrase_words(s):
    return re.findall(r"[\wÄÖÜäöüß]+(?:-[\wÄÖÜäöüß]*)*|\S", s)


def term_keys(term):
    """Canonical keys of a term: whole phrase, head noun, first noun of
    an "X von Y" phrase, and the last part of a hyphen compound
    ("CRR-Kreditinstitut" -> also "kreditinstitut")."""
    ws = [w for w in phrase_words(term) if re.match(r"[\wÄÖÜäöüß]", w)]
    # leading articles are not part of the term
    while ws and ws[0].lower() in ARTICLES and len(ws) > 1:
        ws = ws[1:]
    if not ws:
        return []
    keys = []

    def add(k):
        if k and k not in keys and len(k) >= 2:
            keys.append(k)
    cw = [canon_word(w) for w in ws]
    add(" ".join(cw))
    # the core: words up to the first link word ("Erzeuger von Abfällen")
    core = []
    for w in ws:
        if w.lower() in LINKS and core and is_noun(core[-1]):
            break
        core.append(w)
    nouns = [w for w in core if is_noun(w)]
    if nouns:
        add(canon_word(nouns[-1]))
        # adjectives + head noun of the core
        add(" ".join(canon_word(w) for w in core[core.index(nouns[-1]) - min(
            core.index(nouns[-1]), 2):core.index(nouns[-1]) + 1]))
    else:
        add(canon_word(core[-1]))
    for k in list(keys):
        if "-" in k.split(" ")[-1]:
            tail = k.split(" ")[-1].rsplit("-", 1)[1]
            if len(tail) >= 4:
                add(tail)
    return keys


# ---------------------------------------------------------------- sentences

ABBR = {"abs", "nr", "nrn", "art", "s", "satz", "buchst", "bzw", "vgl", "ff", "f", "ziff",
        "lit", "bgbl", "bl", "kap", "anl", "abschn", "st", "std", "ca", "etc", "dr",
        "rd", "v", "i", "ggf", "prof", "dipl", "lfd", "gem", "mio", "mrd", "usw", "tz",
        "rn", "anh", "bek", "z", "b", "d", "h", "u", "a", "o", "g", "e", "m", "verf",
        "hs", "halbs", "unterabs", "uabs", "spiegelstr", "allg", "inkl", "evtl", "max",
        "min", "zzgl", "abzgl", "einschl", "sog", "insb", "bzgl", "geb", "jew", "anm",
        "fn", "aufl", "vo", "rl", "eg", "ewg", "ew", "nachf", "str", "co", "kg", "gmbh",
        "ag", "mbh", "ev", "e.v", "jan", "feb", "apr", "aug", "sept", "sep", "okt",
        "nov", "dez", "zt", "tsd", "ziffer", "pos", "ord", "gez", "ref"}

SENT_END = re.compile(r"(?<=[.;!?])\s+(?=[„\"(A-ZÄÖÜ0-9])|(?<=\S:)\s+(?=[„\"A-ZÄÖÜ])|\s+…\s+(?=[A-ZÄÖÜ„])")


def sentences(text):
    """Split a text field into sentences: (start, end) spans. A full
    stop after an abbreviation, a number or a single letter does not
    end a sentence."""
    spans, start = [], 0
    for m in SENT_END.finditer(text):
        pre = text[start:m.start()]
        mw = re.search(r"([\wÄÖÜäöüß.]+)[.;!?:]$", pre)
        if pre.endswith("."):
            last = (mw.group(1) if mw else "").rstrip(".").lower()
            if (last in ABBR or re.fullmatch(r"[\divx]+", last) or len(last) <= 1
                    or re.search(r"\b[a-z]\.[a-z]$", last)):
                continue
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


# ---------------------------------------------------------------- noun phrases

ADJ_RE = re.compile(r"^[a-zäöüß][\wäöüß-]*(?:e|en|er|es|em)$|^[a-zäöüß][\wäöüß]*(?:-|isch|lich|ig)$")


def np_backward(text, end, max_words=6):
    """The noun phrase that ends at text[:end] (the words directly
    before a phrase such as "im Sinne"). Returns (term, start) or
    (None, end). Walks back over: a parenthesis directly before,
    a head noun (or an adjective used as the term, "gefährlich im
    Sinne"), adjectives, and one complement "X von Y" / "X des Y".
    Stops at punctuation, verbs and articles."""
    s = text[:end].rstrip()
    # a parenthesis directly before ("Stoffe (Kernbrennstoffe) im Sinne")
    m = re.search(r"\s*\([^()]{0,120}\)$", s)
    if m:
        s = s[:m.start()].rstrip()
    toks = list(re.finditer(r"„?[\wÄÖÜäöüß]+(?:-[\wÄÖÜäöüß]*)*“?", s))
    if not toks or toks[-1].end() != len(s):
        return None, end
    words = []
    i = len(toks) - 1
    # contiguous tokens only (separated by single spaces)

    def gap_ok(a, b):
        return re.fullmatch(r"\s+", s[a.end():b.start()]) is not None

    head = toks[i]
    words.append(head)
    i -= 1
    state = "afterHead"
    while i >= 0 and len(words) < max_words:
        t = toks[i]
        if not gap_ok(t, words[-1]):
            break
        w = t.group(0).strip("„“")
        wl = w.lower()
        if state in ("afterHead", "adj") and ADJ_RE.match(w) and wl not in ARTICLES \
                and wl not in LINKS:
            words.append(t)
            state = "adj"
            i -= 1
            continue
        if state in ("afterHead", "adj") and wl in CONJ and words and ADJ_RE.match(
                words[-1].group(0)) and i >= 1 and ADJ_RE.match(toks[i - 1].group(0)):
            # "kleine und mittlere Unternehmen"
            words.append(t)
            state = "adj"
            i -= 1
            continue
        if state in ("afterHead", "adj") and wl in LINKS and wl not in ("zu",):
            # complement: look for a noun before the link word
            j = i - 1
            if j >= 0 and is_noun(toks[j].group(0)) and gap_ok(toks[j], t) and \
                    toks[j].group(0).lower() not in ARTICLES:
                words.append(t)
                words.append(toks[j])
                state = "afterHead"
                i = j - 1
                continue
            break
        break
    words.sort(key=lambda t: t.start())
    a, b = words[0].start(), words[-1].end()
    term = s[a:b].strip("„“ ")
    return term, a


def np_forward(text, start, max_words=6):
    """The noun phrase that starts at text[start:] ("Im Sinne dieses
    Gesetzes ist Verbraucher jede natürliche Person": the phrase after
    "ist"). Article, adjectives, one head noun, an optional complement
    "von Abfällen". Returns (term, end) or (None, start)."""
    rest = text[start:]
    m = re.match(r"\s*(?:(?:der|die|das|ein|eine|einer|eines|auch|ferner|weiter|"
                 r"insbesondere)\s+)*", rest)
    pos = m.end()
    toks = []
    for t in re.finditer(r"„?[\wÄÖÜäöüß]+(?:-[\wÄÖÜäöüß]*)*“?|\S", rest[pos:]):
        toks.append(t)
        if len(toks) > max_words + 2:
            break
    words, seen_noun = [], False
    k = 0
    while k < len(toks) and len(words) < max_words:
        w = toks[k].group(0).strip("„“")
        if not re.match(r"[\wÄÖÜäöüß]", w):
            break
        if not seen_noun:
            if is_noun(w):
                words.append(toks[k])
                seen_noun = True
            elif ADJ_RE.match(w) or (w in CONJ and words):
                words.append(toks[k])
            else:
                return None, start
        else:
            if w.lower() in FORWARD_LINKS and k + 1 < len(toks) and is_noun(
                    toks[k + 1].group(0)):
                words.append(toks[k])
                words.append(toks[k + 1])
                k += 2
                break
            break
        k += 1
    if not seen_noun:
        return None, start
    a = start + pos + words[0].start()
    b = start + pos + words[-1].end()
    return text[a:b].strip("„“ "), b
