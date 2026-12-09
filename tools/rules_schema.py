"""Constructors for the hand-encoded rule data (tools/rules_data_*.py).

A rule is a dict; see DeLaw/Rules.lean for the meaning of every field.
Targets: a string "GG-10-2-2" is an encoded rule (internal edge),
P(slug, kind, label, path) a provision outside the slice, O(text)
something that is not one provision.
"""

KINDS = ("duty", "prohibition", "permission", "power", "right", "definition",
         "sanction", "exception", "justification", "excuse", "limitation",
         "procedural", "principle", "saving")
RELS = ("unbeschadet", "vorbehaltlich", "abweichend", "nachMassgabe",
        "gesetzesvorbehalt", "qualifiziert", "verfassungsschranke",
        "schrankenSchranke", "ausgestaltung", "verwirkung", "ewigkeit",
        "ausnahme", "beschraenkt", "entsprechend", "fiktion", "rechtfertigt",
        "entschuldigt", "haftungsausschluss", "strafmilderung", "rechtsfolge",
        "verweis")
GOODS = ("leben", "koerper", "gesundheit", "leib", "koerperlicheUnversehrtheit",
         "freiheit", "ehre", "eigentum", "sexuelleSelbstbestimmung",
         "sonstigesRecht", "anderesRechtsgut")
CULPA = ("keine", "vorsatz", "vorsatzOderFahrlaessigkeit", "fahrlaessigkeit",
         "verschulden")


def S(slug, kind, label, path="", satz=""):
    return {"slug": slug, "kind": kind, "label": label, "path": path, "satz": satz}


def P(slug, kind, label, path=""):
    return ("prov", slug, kind, label, path)


def O(what):
    return ("other", what)


def E(rel, target, words, explicit=True, note=""):
    assert rel in RELS, rel
    if isinstance(target, str):
        target = ("rule", target)
    return {"rel": rel, "target": target, "explicit": explicit, "words": words,
            "note": note}


def R(id, src, kind, addressee, statement, conditions, consequence, quote,
      edges=(), goods=(), culpa="keine", note=""):
    assert kind in KINDS, (id, kind)
    assert culpa in CULPA, (id, culpa)
    for g in goods:
        assert g in GOODS, (id, g)
    return {"id": id, "src": src, "kind": kind, "addressee": addressee,
            "statement": statement, "conditions": list(conditions),
            "consequence": consequence, "edges": list(edges),
            "goods": list(goods), "culpa": culpa, "quote": quote, "note": note}
