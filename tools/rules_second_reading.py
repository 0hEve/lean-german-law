#!/usr/bin/env python3
"""Second reading of the rules pilot: verdicts, written by hand, and the
counts computed from them.

    python3 tools/rules_second_reading.py   # writes results/rules-second-reading.json

Method. After the first-pass encoding was committed (commit
cb07431; the encoding at that commit is the one judged),
every rule was re-read in a separate pass against the full text of its
unit, printed straight from the official XML (tools/rules_text.py), field
by field: kind, addressee, statement, conditions, consequence, edges.
A field is `defect` if it misstates, adds to, or omits something the text
says, or if an edge carries the wrong relation, misses a target the
encoding itself implies, or quotes the wrong trigger words. Doctrinal
glosses that the text does not state but that are uncontroversial (for
example "the attacker must tolerate it" for § 32 StGB) are not counted as
defects; they are noted. The defects were fixed, every fixed rule was
re-read against the text, and one fix that was only partly right went
through a second cycle.

Limit, stated plainly: the second reader is the same agent that encoded
the rules, in a separate pass. That is not an independent reading. The
reference project's independent second reader found defects in 8 of 20
first-pass rules; this pass found defects in 23 of 153 (9 of 153 in the
brief's five fields). The gap is more likely reader bias than better
encoding, and the figures should be read as a lower bound on the error
rate.

The brief names five fields (kind, statement, conditions, consequence,
edges). Addressee is reported as a sixth field and counted separately.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import rules_data_bgb  # noqa: E402
import rules_data_gg  # noqa: E402
import rules_data_stgb  # noqa: E402

FIELDS = ("kind", "addressee", "statement", "conditions", "consequence", "edges")
BRIEF_FIELDS = ("kind", "statement", "conditions", "consequence", "edges")

FED_ADDR = ("First pass: 'the federal legislature'. The reservation is not confined to federal "
            "law; Land legislatures limit this right within their competence.")

# Defects found in the first-pass encoding: {id: {field: note}}
DEFECTS = {
    "GG-2-1-S": {"consequence": "First pass said 'conduct within these limits is not protected', which inverts "
                 "the meaning: it is conduct that violates the rights of others, the constitutional order "
                 "or the moral law that is not protected."},
    "GG-6-3": {"statement": "First pass said 'in danger of serious neglect'; the text says only "
               "'zu verwahrlosen drohen' ('serious' added)."},
    "GG-7-4-4": {"edges": "Relation `ausnahme` to Satz 3 is wrong: Satz 4 adds a further mandatory ground "
                 "for refusal that narrows the claim of Satz 3; `beschraenkt`."},
    "GG-7-5": {"statement": "First pass rendered 'Gemeinschaftsschule' as 'non-denominational'; it is an "
               "interdenominational (community) school. The conditions field had it right."},
    "GG-16a-3": {"edges": "The statutory-reservation edge quoted the presumption of Satz 2 as its trigger "
                 "words; the statutory trigger is 'Durch Gesetz, das der Zustimmung des Bundesrates "
                 "bedarf, können Staaten bestimmt werden'."},
    "BGB-253-2": {"edges": "rechtsfolge edges cover § 823, § 826 and § 831 Abs. 1 but omit § 831 Abs. 2, "
                  "which § 249 Abs. 1 (correctly) covers; inconsistent coverage."},
    "BGB-827-2-1": {"edges": "The deeming edge pointed at § 823 Abs. 1 only; the deemed negligence also "
                    "supplies fault for § 823 Abs. 2 (the rule the culpa computation says is restored)."},
    "StGB-16-1-1": {"edges": "Relation `ausnahme` to § 15 is wrong: § 16 Abs. 1 S. 1 negates the intent "
                    "§ 15 requires, it is not an exception to § 15; `verweis`."},
    "StGB-17-2": {"edges": "Relation `ausnahme` to § 17 S. 1 is wrong: S. 2 is the avoidable-mistake "
                  "counterpart, not an exception; `verweis`."},
}
for rid in ["GG-2-2-3", "GG-5-2", "GG-6-5", "GG-8-2", "GG-10-2-1", "GG-10-2-2", "GG-12-1-2",
            "GG-14-1-2", "GG-14-3-1", "GG-14-3-3", "GG-15-1", "GG-15-2", "GG-19-1-1", "GG-19-1-2"]:
    DEFECTS.setdefault(rid, {})["addressee"] = FED_ADDR
DEFECTS["GG-6-5"]["addressee"] = ("First pass: 'the federal legislature'. The text says 'durch die "
                                  "Gesetzgebung', every legislature.")
DEFECTS["GG-14-3-3"]["addressee"] = ("First pass: 'the federal legislature'. Compensation is fixed by "
                                     "the legislature and, in the individual case, by authorities and courts.")
DEFECTS["GG-15-2"]["addressee"] = DEFECTS["GG-14-3-3"]["addressee"]

# Fields judged right but with something the reader wants on record.
NOTES = {
    "GG-1-1-1": {"consequence": "'No justification is available' is the settled reading of 'unantastbar', not words of the text."},
    "GG-2-1-S": {"edges": "Carried as a constitutional limit; the 'verfassungsmäßige Ordnung' limb works like a general statutory reservation in practice. Classification choice, recorded in the edge note."},
    "GG-5-1-3": {"edges": "Schranken-Schranke edge to Abs. 2 is doctrinal (marked explicit = false)."},
    "GG-11-2": {"addressee": "Federal legislature is right here: Freizügigkeit is exclusive federal competence (Art. 73 Abs. 1 Nr. 3)."},
    "GG-12-1-2": {"edges": "Edge to Satz 1 follows the Federal Constitutional Court's single-right reading; the words cover practice only. Noted on the edge."},
    "GG-12-3": {"kind": "Carried as a right with the exception as a condition; the sentence cannot be split."},
    "GG-15-2": {"kind": "A reference rule ('gilt entsprechend'); carried with the kind of the imported content. Strain on the typology."},
    "GG-17": {"consequence": "'Including a right to receive a decision' is the settled reading, not words of the text."},
    "GG-18-1": {"edges": "Art. 9 is cited whole; edge to Abs. 1 only. Noted on the edge."},
    "GG-79-3": {"edges": "No edge to Art. 20 Abs. 4 (encoding choice, recorded in the rule note); the words alone are ambiguous."},
    "GG-94-1-4a": {"kind": "Encoded from Art. 94: the brief's Art. 93 Abs. 1 Nr. 4a no longer exists in the consolidated text."},
    "BGB-823-1": {"conditions": "Causation between conduct and injury is implicit in 'verletzt'; not listed separately. Judged acceptable."},
    "StGB-13-1": {"kind": "Carried as `definition` (of liability by omission). It extends and limits liability at once; strain on the typology."},
    "StGB-32-1": {"consequence": "'The attacker must tolerate it' is the settled consequence of justification, not words of § 32."},
    "StGB-33": {"kind": "Text says 'wird nicht bestraft'; `excuse` follows the prevailing reading (noted on the edge). Whether extensive excess is covered is not settled by the text."},
}

# Fix cycle 3 (after the independent reading, results/verify-rules-*.json):
# every rule changed, with the reader's verdict it answers and the change.
# The self-review counts above are left as they were (over the 153 rules
# of the first pass); rules added in cycle 3 are not counted in them.
ADDED_CYCLE3 = {"GG-12-3-X"}
CYCLE3 = {
    "GG-14-2": ("wrong (edges), debatable (kind, addressee)", "Edge now `verweis` to GG-14-1-2 (directs the Inhalts- und Schrankenbestimmung), not a constitutional limit on GG-14-1-1; kind `principle`; addressee the legislature and courts (prevailing reading, BVerfGE 37, 132; 52, 1)."),
    "GG-19-3": ("wrong (edges)", "Added `entsprechend` edge to the basic rights (Art. 1 to 19), explicit."),
    "BGB-253-1": ("wrong (edges)", "Target is § 251 (outside the slice), not § 249 Abs. 2 S. 1."),
    "BGB-827-1": ("wrong (edges)", "Added haftungsausschluss edges to § 831 Abs. 1 and Abs. 2."),
    "BGB-828-1": ("follows from BGB-827-1", "Added haftungsausschluss edges to § 831 Abs. 1 and Abs. 2."),
    "BGB-828-3": ("follows from BGB-827-1", "Added haftungsausschluss edges to § 831 Abs. 1 and Abs. 2. § 828 Abs. 2 not extended (child's own conduct in traffic)."),
    "BGB-827-2-1": ("debatable (edges)", "Deeming edges added to § 831; the § 823 Abs. 2 edge now notes it holds only for Schutzgesetze that negligence can breach."),
    "GG-13-4-1": ("debatable (edges)", "Trigger words now the purpose clause; note on the general Vorbehalt des Gesetzes."),
    "GG-16-1-2": ("debatable (edges)", "Target now 'protection against loss' (other), not the absolute ban on deprivation in S. 1."),
    "GG-16a-5": ("debatable (edges)", "Added edges to GG-16a-2-2 and GG-16a-2-3."),
    "BGB-249-2-2": ("debatable (edges)", "Trigger words now include the narrowing clause."),
    "StGB-16-1-1": ("debatable (kind)", "Kind `definition` (negative delimitation of intent)."),
    "GG-2-1-S": ("theorem without_statutory_reservation (debatable)", "Split into a `gesetzesvorbehalt` edge ('gegen die verfassungsmäßige Ordnung', prevailing reading BVerfGE 6, 32) and a `verfassungsschranke` edge (rights of others, moral law)."),
    "GG-6-3": ("theorem with_statutory_reservation (debatable)", "Edge to GG-6-1 is now a plain reference; Art. 6 Abs. 1 classed as vorbehaltlos."),
    "GG-12-3": ("theorem constitutionally_limited_only (debatable)", "Limit split out into GG-12-3-X."),
    "GG-12-3-X": ("theorem constitutionally_limited_only (debatable)", "New rule: the limit of Art. 12 Abs. 3, verfassungsschranke to GG-12-3."),
    "GG-12a-2-2": ("theorem schranken_schranken_general (debatable)", "Relation now `schrankenSchranke` (was beschraenkt)."),
    "GG-12a-2-3": ("theorem schranken_schranken_general (debatable)", "Added `schrankenSchranke` edge."),
    "GG-14-3-1": ("theorem schranken_schranken_general (debatable)", "Added `schrankenSchranke` edge (Junktimklausel)."),
    "GG-16-2-2": ("theorem schranken_schranken_general (debatable)", "Added `schrankenSchranke` edge (rule-of-law clause)."),
}

# Re-reading of the fixed rules after fix cycle 1: fields still not right.
CYCLE1_STILL_WRONG = {
    "GG-14-3-3": {"addressee": "Fix 1 set 'the legislature (federal or Land)'; still incomplete, authorities and courts also fix compensation. Fixed in cycle 2."},
    "GG-15-2": {"addressee": "Same as GG-14-3-3. Fixed in cycle 2."},
}


def main():
    rules = rules_data_gg.RULES + rules_data_bgb.RULES + rules_data_stgb.RULES
    ids = [r["id"] for r in rules]
    for rid in list(DEFECTS) + list(NOTES) + list(CYCLE1_STILL_WRONG) + list(CYCLE3):
        assert rid in ids, rid
    out_rules = []
    for r in rules:
        if r["id"] in ADDED_CYCLE3:
            continue
        d = DEFECTS.get(r["id"], {})
        n = NOTES.get(r["id"], {})
        c1 = CYCLE1_STILL_WRONG.get(r["id"], {})
        fields = {}
        for f in FIELDS:
            if f in d:
                fields[f] = {"first": "defect", "note": d[f],
                             "after_cycle1": "defect" if f in c1 else "ok",
                             "after_cycle2": "ok"}
                if f in c1:
                    fields[f]["cycle1_note"] = c1[f]
            else:
                fields[f] = {"first": "ok", "note": n.get(f, ""),
                             "after_cycle1": "ok", "after_cycle2": "ok"}
        out_rules.append({"id": r["id"], "fields": fields,
                          "fixed": bool(d), "re_read_after_fix": bool(d)})

    def count(stage, flds):
        per_field = {f: sum(1 for x in out_rules if x["fields"][f][stage] == "ok") for f in flds}
        all_ok = sum(1 for x in out_rules if all(x["fields"][f][stage] == "ok" for f in flds))
        return {"rules_all_fields_ok": all_ok, "per_field_ok": per_field}

    n = len(out_rules)
    res = {
        "method": __doc__.strip(),
        "rules_read": n,
        "fields": list(FIELDS),
        "brief_fields": list(BRIEF_FIELDS),
        "first_reading": {"brief_fields": count("first", BRIEF_FIELDS),
                          "with_addressee": count("first", FIELDS)},
        "after_fix_cycle_1": {"brief_fields": count("after_cycle1", BRIEF_FIELDS),
                              "with_addressee": count("after_cycle1", FIELDS)},
        "after_fix_cycle_2": {"brief_fields": count("after_cycle2", BRIEF_FIELDS),
                              "with_addressee": count("after_cycle2", FIELDS)},
        "fix_cycle_3": {
            "trigger": "Independent reading of a 45-rule sample (results/verify-rules-verdicts.json, results/verify-rules-summary.json; not modified here).",
            "changes": {k: {"answers": v[0], "change": v[1]} for k, v in CYCLE3.items()},
            "rules_added": sorted(ADDED_CYCLE3),
            "re_read": "Every rule changed in cycle 3 was re-read against the XML text after the change; no field was found wrong. Self-review, not independent.",
        },
        "rules_fixed": sorted(DEFECTS),
        "rules_re_read_after_fix": sorted(DEFECTS),
        "defect_classes": {
            "systematic addressee error": "14 GG rules used one constant ('the federal legislature') for reservations that Land legislatures also use. One encoding shortcut produced 14 defects.",
            "wrong edge relation": "3 edges used `ausnahme` where the provision narrows or complements its target (GG-7-4-4, StGB-16-1-1, StGB-17-2).",
            "incomplete edge set": "2 rules missed a target that the rest of the encoding implies (BGB-253-2, BGB-827-2-1); one combination theorem now ties the deeming edges to the computed set.",
            "wrong trigger words": "1 edge quoted the wrong part of its Absatz (GG-16a-3).",
            "statement drift": "2 statements added or mistranslated a word (GG-6-3 'serious', GG-7-5 'non-denominational').",
            "inverted consequence": "1 consequence said the opposite of the text through loose wording (GG-2-1-S).",
        },
        "rules": out_rules,
    }
    with open(os.path.join(ROOT, "results", "rules-second-reading.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: res[k] for k in ("rules_read", "first_reading", "after_fix_cycle_1",
                                          "after_fix_cycle_2")}, indent=1))


if __name__ == "__main__":
    main()
