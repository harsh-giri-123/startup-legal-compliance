"""
Build every Phase 1 artefact from src/legal_data.py:

  data/legal_kb.json                 complete knowledge base (JSON export)
  data/csv/*.csv                     one CSV per sheet
  data/legal_obligation_master.xlsx  Excel workbook (6 required sheets + reference sheets)
  db/seed.sql                        PostgreSQL seed (load after db/schema.sql)
  docs/03_applicability_decision_trees.md   (generated)
  docs/05_legal_source_register.md          (generated)
  docs/07_validation_report.md + data/validation_report.json
  site/kb.json                       data for the published site

Run:  python3 src/build.py
"""
import csv
import io
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import legal_data as L  # noqa: E402
from xlsx_writer import write_xlsx  # noqa: E402
from engine.applicability import Engine  # noqa: E402

J = lambda v: "; ".join(v) if isinstance(v, list) else ("" if v is None else v)


def out(*p):
    path = os.path.join(ROOT, *p)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


# ------------------------------------------------------------------------- expression → text
def expr_text(e):
    if "all" in e:
        return "(" + " AND ".join(expr_text(x) for x in e["all"]) + ")"
    if "any" in e:
        return "(" + " OR ".join(expr_text(x) for x in e["any"]) + ")"
    if "not" in e:
        return "NOT " + expr_text(e["not"])
    if "event" in e:
        return f"event {e['event']}"
    if "derived" in e:
        return e["derived"].replace("_", " ")
    if "fact" in e:
        for op, sym in (("eq", "="), ("ne", "≠"), ("lt", "<"), ("lte", "≤"), ("gt", ">"), ("gte", "≥")):
            if op in e:
                v = e[op]
                v = v["threshold"] if isinstance(v, dict) else json.dumps(v)
                return f"{e['fact']} {sym} {v}"
    return json.dumps(e)


def tree_rows():
    rows = []
    for o in L.OBLIGATIONS:
        for i, n in enumerate(o["decision_tree"]):
            if "else" in n:
                rows.append([o["obligation_id"], o["obligation_name"], i, "ELSE", "", n["else"], n.get("variant", ""), n.get("ref", "")])
            else:
                rows.append([o["obligation_id"], o["obligation_name"], i, "IF", expr_text(n["if"]), n["then"],
                             n.get("variant") or n.get("reason", ""), n.get("ref", "")])
    return rows


def thresholds_in(e, acc):
    if isinstance(e, dict):
        if "threshold" in e:
            acc.add(e["threshold"])
        for v in e.values():
            thresholds_in(v, acc)
    elif isinstance(e, list):
        for v in e:
            thresholds_in(v, acc)
    return acc


# ------------------------------------------------------------------------- validation
def run_tests():
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"))
    buf = io.StringIO()
    res = unittest.TextTestRunner(stream=buf, verbosity=2).run(suite)
    return {"run": res.testsRun, "failures": len(res.failures), "errors": len(res.errors),
            "passed": res.testsRun - len(res.failures) - len(res.errors), "log": buf.getvalue()}


def validate():
    src = {s["source_id"]: s for s in L.SOURCES}
    rules = {r["rule_id"] for r in L.RULES}
    forms = {f["form_code"]: f for f in L.FORMS}
    pens = {p["penalty_id"] for p in L.PENALTIES}
    dls = {}
    for d in L.DEADLINE_RULES:
        dls.setdefault(d["deadline_rule_id"], []).append(d)
    ths = {}
    for t in L.THRESHOLDS:
        ths.setdefault(t["threshold_id"], []).append(t)
    sec_base = {s["section_no"].split("(")[0] for s in L.SECTIONS if s["act_id"] == "ACT-CA2013"}
    obs = {o["obligation_id"] for o in L.OBLIGATIONS}

    issues, checks = [], []

    def check(name, failures, severity="error"):
        checks.append({"check": name, "status": "PASS" if not failures else ("FAIL" if severity == "error" else "WARN"),
                       "count": len(failures), "items": failures})
        if failures:
            issues.extend({"check": name, "severity": severity, "item": f} for f in failures)

    ins = L.IN_SCOPE
    # 1 traceable source
    check("Every obligation has a traceable legal source",
          [o["obligation_id"] for o in L.OBLIGATIONS if not o["source_ids"] and o["product_status"] == "In Scope"]
          + [f"{o['obligation_id']} → {s}" for o in L.OBLIGATIONS for s in o["source_ids"] if s not in src])
    # 2 statutory references
    missing_ref = [o["obligation_id"] for o in ins
                   if not [s for s in o["sections"] if s != "–"] and not o["rules"]]
    check("Every in-scope obligation cites a section or rule", missing_ref)
    unknown_sec = sorted({f"{o['obligation_id']} → s.{s}" for o in L.OBLIGATIONS for s in o["sections"]
                          if s not in ("–",) and s.split("(")[0] not in sec_base})
    check("Cited sections exist in Legal_Sections", unknown_sec)
    check("Cited rules exist in Legal_Rules", [f"{o['obligation_id']} → {r}" for o in L.OBLIGATIONS for r in o["rules"] if r not in rules])
    check("Cited forms exist in Legal_Forms", [f"{o['obligation_id']} → {f}" for o in L.OBLIGATIONS for f in o["mca_forms"] if f not in forms])
    check("No superseded / outdated MCA form presented as current",
          [f"{o['obligation_id']} → {f} ({forms[f]['status']})" for o in ins for f in o["mca_forms"]
           if f in forms and forms[f]["status"] != "Current"])
    check("Cited penalties exist in Penalty_Rules", [f"{o['obligation_id']} → {p}" for o in L.OBLIGATIONS for p in o["penalty_ids"] if p not in pens])
    # 3 deadlines
    missing_dl = [o["obligation_id"] for o in ins if not o["deadline_rule_ids"]]
    check("Every in-scope obligation has a deadline calculation rule", missing_dl)
    check("Deadline rule ids resolve", [f"{o['obligation_id']} → {d}" for o in L.OBLIGATIONS for d in o["deadline_rule_ids"] if d not in dls])
    unverified_dl = sorted({f"{d['deadline_rule_id']} v{d['version']}" for d in L.DEADLINE_RULES
                            if d["verification_status"] == "Needs-Verification" and not d.get("valid_to")})
    check("Current deadline rules verified (unverified rules are not computed)", unverified_dl, "warning")
    # 4 thresholds
    th_fields = [f"{t['threshold_id']} v{t['version']}" for t in L.THRESHOLDS
                 if not (t["section_ref"] and t["rule_ref"] and t["valid_from"] and t["company_class"] and t["source_id"] in src)]
    check("Every threshold has statute, rule, effective date, class and source", th_fields)
    used = set()
    for o in L.OBLIGATIONS:
        thresholds_in(o["decision_tree"], used)
    check("Thresholds used in decision trees exist", sorted(t for t in used if t not in ths))
    unverified_th = sorted({f"{t['threshold_id']} v{t['version']}" for t in L.THRESHOLDS if t["verification_status"] == "Needs-Verification"})
    check("Thresholds verified (unverified thresholds are blocked in the engine)", unverified_th, "warning")
    check("Unverified thresholds are not used by any decision tree",
          sorted(t for t in used if any(v["verification_status"] == "Needs-Verification" for v in ths.get(t, []))))
    # 5 exemptions carry a statutory reference
    ex = []
    for o in ins:
        for n in o["decision_tree"]:
            out_ = n.get("then") or n.get("else")
            if out_ in ("APPLIES_MODIFIED", "NOT_APPLICABLE") and "if" in n:
                txt = " ".join([n.get("ref", ""), n.get("variant", ""), n.get("reason", "")])
                if not re.search(r"s\.\d|Rule|\(s\.|CARO|Order|exempt|Small|small|demat|form|MGT|AOC|half|Credit|Transfer|XBRL|rotation|Cash|Abridged|Annual|Verified|Maintain|Board fills|Government|Incorporated", txt):
                    ex.append(o["obligation_id"])
    check("Every exemption / modified node carries a statutory reason", sorted(set(ex)))
    # 6 approval discipline
    check("No unverified obligation marked Approved",
          [o["obligation_id"] for o in L.OBLIGATIONS if o["legal_review_status"] == "Approved" and o["research_status"] == "Needs-Verification"])
    check("No obligation marked Approved without professional review",
          [o["obligation_id"] for o in L.OBLIGATIONS if o["legal_review_status"] == "Approved"])
    # 7 out-of-scope documentation
    check("Out-of-scope areas carry the referral message",
          [o["obligation_id"] for o in L.OUT_SCOPE if not o["consequence"].startswith("Outside current product scope")])
    # 8 historical traceability
    am = []
    allrefs = set(ths) | set(dls) | rules | pens
    for a in L.AMENDMENTS:
        if a["source_id"] not in src:
            am.append(f"{a['amendment_id']} source")
        am += [f"{a['amendment_id']} → {t}" for t in a["affects"] if t not in allrefs]
        am += [f"{a['amendment_id']} → {o}" for o in a["obligations"] if o not in obs]
    check("Amendments link to existing sources, targets and obligations", am)
    overlap = []
    for group in (ths, dls):
        for k, vs in group.items():
            vs = sorted(vs, key=lambda v: v["valid_from"])
            for a, b in zip(vs, vs[1:]):
                if not a["valid_to"] or a["valid_to"] >= b["valid_from"]:
                    overlap.append(f"{k} v{a['version']}/v{b['version']}")
    check("Versioned rules do not overlap in time", overlap)
    # 9 tests
    t = run_tests()
    check("Decision-tree and deadline test cases pass", [] if t["failures"] + t["errors"] == 0 else [t["log"][-2000:]])

    verified = [o for o in ins if o["research_status"] != "Needs-Verification"]
    fully = [o for o in verified
             if not o["review_flags"]
             and all(d["verification_status"] != "Needs-Verification" for dl in o["deadline_rule_ids"] for d in dls.get(dl, []) if not d["valid_to"])]
    metrics = {
        "total_obligations": len(L.OBLIGATIONS),
        "in_scope_obligations": len(ins),
        "out_of_scope_obligations": len(L.OUT_SCOPE),
        "research_verified_obligations": len(verified),
        "research_verified_no_open_flags": len(fully),
        "pending_legal_reviews": sum(1 for o in L.OBLIGATIONS if o["legal_review_status"] != "Approved"),
        "obligations_with_open_review_flags": sum(1 for o in ins if o["review_flags"]),
        "approved_obligations": sum(1 for o in L.OBLIGATIONS if o["legal_review_status"] == "Approved"),
        "missing_statutory_references": len(missing_ref),
        "unverified_thresholds": len(unverified_th),
        "missing_deadline_calculations": len(missing_dl),
        "unverified_current_deadline_rules": len(unverified_dl),
        "penalties_needing_quantum_verification": sum(1 for p in L.PENALTIES if p["quantum_status"] == "Needs-Verification"),
        "sources_total": len(L.SOURCES),
        "sources_url_checked": sum(1 for s in L.SOURCES if s["url_checked"]),
        "tests_run": t["run"], "tests_passed": t["passed"],
        "confidence": {c: sum(1 for o in ins if o["confidence"] == c) for c in ("High", "Medium", "Low")},
        "by_category": {c: sum(1 for o in ins if o["category"] == c) for c in ("Incorporation", "Post-Incorporation", "Annual", "Governance", "Event-based")},
    }
    return {"generated_on": L.LAST_VERIFIED, "metrics": metrics, "checks": checks, "issues": issues, "test_log": t["log"]}


# ------------------------------------------------------------------------- tables
def obligation_rows():
    H = ["Obligation ID", "Obligation Name", "Category", "Plain-language summary", "Act", "Section", "Applicable Rule",
         "MCA Form", "Applicability", "Trigger Condition", "Threshold", "Deadline", "Deadline Calculation (rule ids)",
         "Responsible Person", "Required Documents", "Consequence", "Penalty refs", "Source Citation", "Effective From",
         "Last Verified", "Research Status", "Confidence", "Legal Review Status", "Requirement Type", "Product Status",
         "Review Flags", "Good-practice notes"]
    rules = {r["rule_id"]: f"{r['rules_name']} – Rule {r['rule_no']}" for r in L.RULES}
    src = {s["source_id"]: f"{s['source_id']}: {s['title']} ({s['reference']})" for s in L.SOURCES}
    dls = {}
    for d in L.DEADLINE_RULES:
        dls[d["deadline_rule_id"]] = d
    rows = []
    for o in L.OBLIGATIONS:
        calc = "; ".join(f"{d} [{dls[d]['type']}: {dls[d]['anchor']} + {json.dumps(dls[d]['offset']) if dls[d]['offset'] else '–'}]" for d in o["deadline_rule_ids"] if d in dls)
        rows.append([o["obligation_id"], o["obligation_name"], o["category"], o["plain_summary"], o["act"],
                     J(["s." + s if s != "–" else s for s in o["sections"]]), J([rules.get(r, r) for r in o["rules"]]),
                     J(o["mca_forms"]), o["applicability"], o["trigger_condition"], o["threshold"], o["deadline"], calc,
                     o["responsible_person"], J(o["required_documents"]), o["consequence"], J(o["penalty_ids"]),
                     J([src.get(s, s) for s in o["source_ids"]]), o["effective_from"], o["last_verified"],
                     o["research_status"], o["confidence"], o["legal_review_status"], o["requirement_type"],
                     o["product_status"], J(o["review_flags"]), o["good_practice_notes"]])
    W = [12, 34, 14, 60, 18, 16, 40, 22, 30, 30, 34, 34, 40, 22, 44, 44, 16, 50, 12, 12, 16, 10, 12, 12, 12, 50, 40]
    return H, rows, W


def sheets(val):
    oh, orows, ow = obligation_rows()
    in_rows = [r for r in orows if r[24] == "In Scope"]
    ex_rows = [r for r in orows if r[24] == "Out of Scope"]
    ap_h = ["Obligation ID", "Obligation Name", "Node", "Type", "Condition", "Outcome", "Variant / reason", "Legal ref"]
    dl_h = ["Deadline Rule ID", "Version", "Type", "Anchor (trigger)", "Offset", "Counting", "Holiday roll", "Valid From", "Valid To",
            "Displayed deadline", "Statutory basis", "Verification", "Extra parameters"]
    base = {"deadline_rule_id", "version", "type", "anchor", "offset", "counting", "roll", "valid_from", "valid_to", "display_text", "statutory_basis", "verification_status"}
    dl_rows = [[d["deadline_rule_id"], d["version"], d["type"], d["anchor"], json.dumps(d["offset"]) if d["offset"] else "",
                d["counting"], d["roll"], d["valid_from"], d["valid_to"] or "", d["display_text"], d["statutory_basis"],
                d["verification_status"], json.dumps({k: v for k, v in d.items() if k not in base}, ensure_ascii=False) if set(d) - base else ""]
               for d in L.DEADLINE_RULES]
    src_h = ["Source ID", "Title", "Type", "Issuer", "Reference", "Official URL", "Alternative URL", "Authority", "Effective date", "Amendment reference", "Research status", "URL checked", "Note"]
    src_rows = [[s["source_id"], s["title"], s["type"], s["issuer"], s["reference"], s["url"], s.get("alt_url", ""), s["authority"],
                 s["effective_date"], s["amendment_ref"], s["research_status"], "Yes" if s["url_checked"] else "No – confirm", s.get("note", "")] for s in L.SOURCES]
    pr_h = ["Item type", "ID", "Name", "Research status", "Confidence", "Open review points", "Legal Review Status"]
    pr_rows = [["Obligation", o["obligation_id"], o["obligation_name"], o["research_status"], o["confidence"],
                J(o["review_flags"]) or "General professional review", o["legal_review_status"]] for o in L.OBLIGATIONS]
    pr_rows += [["Threshold", f"{t['threshold_id']} v{t['version']}", t["metric"], t["verification_status"], "", t["note"], "Pending"]
                for t in L.THRESHOLDS if t["verification_status"] != "Verified-Statute"]
    pr_rows += [["Deadline rule", f"{d['deadline_rule_id']} v{d['version']}", d["display_text"], d["verification_status"], "", d.get("note", ""), "Pending"]
                for d in L.DEADLINE_RULES if d["verification_status"] != "Verified-Statute"]
    pr_rows += [["Penalty", p["penalty_id"], f"s.{p['section_ref']}", p["quantum_status"], "", p["text"], "Pending"]
                for p in L.PENALTIES if p["quantum_status"] == "Needs-Verification"]
    pr_rows += [["Source", s["source_id"], s["title"], s["research_status"], "", s.get("note", "") or "Confirm Gazette text / URL", "Pending"]
                for s in L.SOURCES if s["research_status"] != "Verified-Statute"]
    th_h = ["Threshold ID", "Version", "Metric", "Operator", "Value", "Unit", "Valid From", "Valid To", "Section", "Rule", "Source", "Company class", "Verification", "Note"]
    th_rows = [[t["threshold_id"], t["version"], t["metric"], t["operator"], t["value"], t["unit"], t["valid_from"], t["valid_to"] or "",
                "s." + t["section_ref"], t["rule_ref"], t["source_id"], t["company_class"], t["verification_status"], t["note"]] for t in L.THRESHOLDS]
    pen_h = ["Penalty ID", "Section", "Applies to", "Consequence", "Nature", "Quantum status"]
    pen_rows = [[p["penalty_id"], p["section_ref"], p["applies_to"], p["text"], p["nature"], p["quantum_status"]] for p in L.PENALTIES]
    form_h = ["Form", "Name", "Purpose", "Section", "Rule", "Status", "Portal", "Note"]
    form_rows = [[f["form_code"], f["form_name"], f["purpose"], f["section_ref"], f["rule_ref"], f["status"], f["portal"], f["note"]] for f in L.FORMS]
    am_h = ["Amendment ID", "Title", "Instrument", "Dated", "Effective", "Change type", "Affects", "Obligations", "Source", "Research status"]
    am_rows = [[a["amendment_id"], a["title"], a["instrument"], a["dated"], a["effective"], a["change_type"], J(a["affects"]), J(a["obligations"]), a["source_id"], a["research_status"]] for a in L.AMENDMENTS]
    v_h = ["Check", "Status", "Count", "Items"]
    v_rows = [[c["check"], c["status"], c["count"], J([str(i) for i in c["items"]])[:3000]] for c in val["checks"]]
    v_rows += [["METRIC: " + k, "", json.dumps(v) if isinstance(v, dict) else v, ""] for k, v in val["metrics"].items()]
    return [
        ("Legal Obligations", oh, in_rows, ow),
        ("Applicability Rules", ap_h, tree_rows(), [12, 34, 6, 6, 70, 18, 50, 20]),
        ("Deadline Rules", dl_h, dl_rows, [16, 8, 15, 28, 18, 18, 10, 12, 12, 50, 30, 18, 50]),
        ("Legal Sources", src_h, src_rows, [10, 50, 14, 24, 34, 44, 44, 20, 12, 40, 18, 12, 40]),
        ("Excluded Requirements", oh, ex_rows, ow),
        ("Pending Legal Reviews", pr_h, pr_rows, [14, 20, 40, 18, 10, 80, 14]),
        ("Thresholds", th_h, th_rows, [16, 8, 24, 8, 16, 8, 12, 12, 10, 22, 10, 40, 18, 50]),
        ("Penalty Rules", pen_h, pen_rows, [14, 14, 30, 80, 24, 18]),
        ("MCA Forms", form_h, form_rows, [24, 44, 40, 12, 14, 22, 10, 50]),
        ("Amendments", am_h, am_rows, [10, 60, 30, 12, 12, 24, 30, 30, 10, 18]),
        ("Validation", v_h, v_rows, [60, 10, 10, 100]),
    ]


# ------------------------------------------------------------------------- SQL seed
def q(v):
    if v is None or v == "":
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (dict, list)) and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
        return "'" + json.dumps(v, ensure_ascii=False).replace("'", "''") + "'::jsonb"
    if isinstance(v, list):
        return "ARRAY[" + ",".join(q(x) for x in v) + "]::text[]" if v else "'{}'::text[]"
    return "'" + str(v).replace("'", "''") + "'"


def ins(table, cols, rows):
    if not rows:
        return ""
    vals = ",\n  ".join("(" + ", ".join(q(v) for v in r) + ")" for r in rows)
    return f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n  {vals};\n\n"


def seed_sql():
    s = ["-- GENERATED by src/build.py – do not edit by hand.\nSET search_path TO legal, public;\nBEGIN;\n\n"]
    s.append(ins("legal_acts", ["act_id", "short_name", "act_number", "enacted_on", "principal_commencement", "note"],
                 [[a["act_id"], a["short_name"], a["act_number"], a["enacted_on"], a["principal_commencement"], a["note"]] for a in L.ACTS]))
    s.append(ins("legal_sources", ["source_id", "title", "source_type", "issuer", "reference", "url", "alt_url", "authority", "effective_date", "amendment_ref", "research_status", "url_checked", "note"],
                 [[x["source_id"], x["title"], x["type"], x["issuer"], x["reference"], x["url"], x.get("alt_url"), x["authority"], x["effective_date"] or None,
                   x["amendment_ref"], x["research_status"], x["url_checked"], x.get("note")] for x in L.SOURCES]))
    s.append(ins("legal_sections", ["section_id", "act_id", "section_no", "title", "effective_from", "note"],
                 [[x["section_id"], x["act_id"], x["section_no"], x["title"], x["effective_from"], x["note"]] for x in L.SECTIONS]))
    s.append(ins("legal_rules", ["rule_id", "rules_name", "rule_no", "title", "source_id", "effective_from"],
                 [[r["rule_id"], r["rules_name"], r["rule_no"], r["title"], r["source_id"], r["effective_from"]] for r in L.RULES]))
    s.append(ins("legal_forms", ["form_code", "form_name", "purpose", "section_ref", "rule_ref", "status", "portal", "note"],
                 [[f["form_code"], f["form_name"], f["purpose"], f["section_ref"], f["rule_ref"], f["status"], f["portal"], f["note"]] for f in L.FORMS]))
    s.append(ins("penalty_rules", ["penalty_id", "section_ref", "applies_to", "penalty_text", "nature", "quantum_status", "source_id"],
                 [[p["penalty_id"], p["section_ref"], p["applies_to"], p["text"], p["nature"], p["quantum_status"], p["source_id"]] for p in L.PENALTIES]))
    base = {"deadline_rule_id", "version", "type", "anchor", "offset", "counting", "roll", "valid_from", "valid_to", "display_text", "statutory_basis", "verification_status"}
    s.append(ins("deadline_rules", ["deadline_rule_id", "version", "rule_type", "anchor", "offset_spec", "counting", "roll", "params", "valid_from", "valid_to", "display_text", "statutory_basis", "verification_status"],
                 [[d["deadline_rule_id"], d["version"], d["type"], d["anchor"], d["offset"], d["counting"], d["roll"],
                   {k: v for k, v in d.items() if k not in base}, d["valid_from"], d["valid_to"], d["display_text"], d["statutory_basis"], d["verification_status"]] for d in L.DEADLINE_RULES]))
    s.append(ins("legal_thresholds", ["threshold_id", "version", "metric", "operator", "value", "unit", "valid_from", "valid_to", "section_ref", "rule_ref", "source_id", "company_class", "verification_status", "note"],
                 [[t["threshold_id"], t["version"], t["metric"], t["operator"], t["value"], t["unit"], t["valid_from"], t["valid_to"], t["section_ref"], t["rule_ref"],
                   t["source_id"], t["company_class"], t["verification_status"], t["note"]] for t in L.THRESHOLDS]))
    s.append(ins("legal_obligations", ["obligation_id", "obligation_name", "category", "plain_summary", "applicability", "trigger_condition", "threshold_text", "deadline_text",
                                       "responsible_person", "required_documents", "consequence", "effective_from", "last_verified", "research_status", "confidence",
                                       "legal_review_status", "requirement_type", "product_status", "review_flags", "good_practice_notes"],
                 [[o["obligation_id"], o["obligation_name"], o["category"], o["plain_summary"], o["applicability"], o["trigger_condition"], o["threshold"], o["deadline"],
                   o["responsible_person"], o["required_documents"], o["consequence"], o["effective_from"] or None, o["last_verified"], o["research_status"], o["confidence"],
                   o["legal_review_status"], o["requirement_type"], o["product_status"], o["review_flags"], o["good_practice_notes"]] for o in L.OBLIGATIONS]))
    s.append(ins("obligation_sections", ["obligation_id", "act_id", "section_ref"],
                 sorted({(o["obligation_id"], "ACT-CA2013", x) for o in L.OBLIGATIONS for x in o["sections"] if x != "–"})))
    s.append(ins("obligation_rules", ["obligation_id", "rule_id"], [[o["obligation_id"], r] for o in L.OBLIGATIONS for r in o["rules"]]))
    s.append(ins("obligation_forms", ["obligation_id", "form_code"], [[o["obligation_id"], f] for o in L.OBLIGATIONS for f in o["mca_forms"]]))
    s.append(ins("obligation_sources", ["obligation_id", "source_id"], [[o["obligation_id"], x] for o in L.OBLIGATIONS for x in o["source_ids"]]))
    s.append(ins("obligation_penalties", ["obligation_id", "penalty_id"], [[o["obligation_id"], p] for o in L.OBLIGATIONS for p in o["penalty_ids"]]))
    s.append(ins("obligation_deadlines", ["obligation_id", "deadline_rule_id"], [[o["obligation_id"], d] for o in L.OBLIGATIONS for d in o["deadline_rule_ids"]]))
    conds, nodes = [], []
    for o in L.OBLIGATIONS:
        k = 0
        for i, n in enumerate(o["decision_tree"]):
            nodes.append([o["obligation_id"], i, "else" in n, n.get("if"), n.get("then") or n.get("else"), n.get("variant") or n.get("reason"), n.get("ref")])
            for kind, subject, op, val, th in atoms(n.get("if")):
                k += 1
                conds.append([f"{o['obligation_id']}-C{k:02d}", o["obligation_id"], kind, subject, op, val, th, n.get("ref")])
    s.append(ins("applicability_conditions", ["condition_id", "obligation_id", "kind", "subject", "operator", "value_json", "threshold_id", "legal_ref"], conds))
    s.append(ins("decision_tree_rules", ["obligation_id", "node_order", "is_else", "condition_json", "outcome", "variant", "legal_ref"], nodes))
    s.append(ins("legal_amendments", ["amendment_id", "title", "instrument", "dated", "effective", "change_type", "is_temporary", "applies_to_fy", "source_id", "research_status"],
                 [[a["amendment_id"], a["title"], a["instrument"], a["dated"] or None, a["effective"] or None, a["change_type"], a.get("temporary", False),
                   a.get("applies_to_fy"), a["source_id"], a["research_status"]] for a in L.AMENDMENTS]))
    s.append(ins("amendment_targets", ["amendment_id", "target_ref"], [[a["amendment_id"], t] for a in L.AMENDMENTS for t in a["affects"]]))
    s.append(ins("amendment_obligations", ["amendment_id", "obligation_id"], [[a["amendment_id"], o] for a in L.AMENDMENTS for o in a["obligations"]]))
    s.append(ins("legal_review_history", ["review_id", "obligation_id", "reviewed_on", "reviewer", "reviewer_role", "from_status", "to_status", "comment"],
                 [[r["review_id"], r["obligation_id"], r["reviewed_on"], r["reviewer"], r["reviewer_role"], r["from_status"], r["to_status"], r["comment"]] for r in L.REVIEW_HISTORY]))
    s.append("COMMIT;\n")
    return "".join(s)


def atoms(e):
    if not e:
        return []
    if "all" in e or "any" in e:
        return [a for x in (e.get("all") or e.get("any")) for a in atoms(x)]
    if "not" in e:
        return atoms(e["not"])
    if "event" in e:
        return [("event", e["event"], None, None, None)]
    if "derived" in e:
        return [("derived", e["derived"], None, None, None)]
    for op in ("eq", "ne", "lt", "lte", "gt", "gte"):
        if op in e:
            v = e[op]
            th = v["threshold"] if isinstance(v, dict) else None
            return [("threshold" if th else "fact", e["fact"], op, {"value": v}, th)]
    return []


# ------------------------------------------------------------------------- markdown
def md_table(h, rows):
    esc = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    return "| " + " | ".join(h) + " |\n|" + "---|" * len(h) + "\n" + "".join("| " + " | ".join(esc(c) for c in r) + " |\n" for r in rows)


def decision_tree_md():
    lines = ["# Deliverable 3 – Applicability Decision Trees", "",
             "_Generated from `src/legal_data.py` by `src/build.py`. Do not edit by hand._", "",
             "Each tree is evaluated top-down; the first TRUE node wins. A condition that needs a missing fact, or a threshold "
             "that is not verified, returns **REVIEW_REQUIRED**. The engine never guesses. Grammar and engine: "
             "`src/engine/applicability.py`. Test cases: `tests/test_engine.py`.", "",
             "## Derived facts", "",
             "- **is_small_company** = entity_type is PRIVATE_LIMITED AND NOT (holding OR subsidiary OR s.8 OR special-Act company) "
             "AND paid_up_capital ≤ TH-SMALL-PUC(as-of) AND turnover_prev_fy ≤ TH-SMALL-TO(as-of). s.2(85); Rule 2(1)(t).",
             "- **demat_mandatory** = private AND NOT government company AND NOT small. Rule 9B PAS Rules.",
             "- **caro_exempt** = private AND NOT holding/subsidiary of a public company AND paid-up+reserves ≤ ₹1 cr AND bank borrowings ≤ ₹1 cr AND revenue ≤ ₹10 cr. CARO 2020 para 1(2)(v).", "",
             "## Threshold register (versioned)", "",
             md_table(["ID", "v", "Metric", "Test", "Valid", "Statute", "Rule", "Status"],
                      [[t["threshold_id"], t["version"], t["metric"], f"{t['operator']} {t['value']:,} {t['unit']}",
                        f"{t['valid_from']} → {t['valid_to'] or 'current'}", "s." + t["section_ref"], t["rule_ref"], t["verification_status"]] for t in L.THRESHOLDS]),
             ""]
    for o in L.OBLIGATIONS:
        lines += [f"## {o['obligation_id']} – {o['obligation_name']}", "",
                  f"_Sections: {', '.join('s.'+s for s in o['sections'])} · Sources: {', '.join(o['source_ids']) or '–'} · Status: {o['product_status']}_", "", "```"]
        for n in o["decision_tree"]:
            if "else" in n:
                lines.append(f"ELSE → {n['else']}" + (f"  [{n.get('variant')}]" if n.get("variant") else ""))
            else:
                extra = n.get("variant") or n.get("reason") or ""
                lines.append(f"IF {expr_text(n['if'])}\n   THEN {n['then']}" + (f"  [{extra}]" if extra else "") + (f"  ({n['ref']})" if n.get("ref") else ""))
        lines += ["```", ""]
    return "\n".join(lines)


def source_register_md():
    rows = [[s["source_id"], s["title"], s["reference"], s["url"], s["amendment_ref"], s["effective_date"], s["research_status"],
             "yes" if s["url_checked"] else "no"] for s in L.SOURCES]
    a = [[x["amendment_id"], x["title"], x["instrument"], x["effective"], x["change_type"], ", ".join(x["affects"]), x["research_status"]] for x in L.AMENDMENTS]
    use = {}
    for o in L.OBLIGATIONS:
        for s in o["source_ids"]:
            use.setdefault(s, []).append(o["obligation_id"])
    return "\n".join([
        "# Deliverable 5 – Legal Source Register", "",
        "_Generated by `src/build.py`._ Research status: **Verified-Statute** = checked against the statutory wording; "
        "**Verified-Secondary** = recent change confirmed by two or more independent secondary sources, Gazette text not yet retrieved; "
        "**Needs-Verification** = must be confirmed before use. `URL checked = no` means the link is the expected official location "
        "but was not opened during this research pass. Confirm it during professional review.", "",
        md_table(["ID", "Source", "Reference", "Official URL", "Amendment reference", "Effective", "Research status", "URL checked"], rows), "",
        "## Amendment & version history", "", md_table(["ID", "Change", "Instrument", "Effective", "Type", "Affects", "Status"], a), "",
        "## Source → obligation usage", "",
        md_table(["Source", "Obligations"], [[k, ", ".join(v)] for k, v in sorted(use.items())]), ""])


def validation_md(v):
    m = v["metrics"]
    rows = [[c["check"], c["status"], c["count"]] for c in v["checks"]]
    det = []
    for c in v["checks"]:
        if c["items"] and c["check"] != "Decision-tree and deadline test cases pass":
            det += [f"### {c['check']} ({c['status']})", ""] + [f"- {i}" for i in c["items"]] + [""]
    return "\n".join([
        "# Phase 1 Validation Report", "", f"_Generated {v['generated_on']} by `src/build.py`._", "",
        "## Summary", "",
        md_table(["Metric", "Value"], [
            ["Total obligations created", m["total_obligations"]],
            ["In-scope obligations", m["in_scope_obligations"]],
            ["Out-of-scope obligations (documented with referral)", m["out_of_scope_obligations"]],
            ["Research-verified obligations (statute or 2+ secondary sources)", m["research_verified_obligations"]],
            ["…of which have no open review flags", m["research_verified_no_open_flags"]],
            ["Pending legal reviews (no professional sign-off yet)", m["pending_legal_reviews"]],
            ["Approved obligations", m["approved_obligations"]],
            ["Missing statutory references", m["missing_statutory_references"]],
            ["Unverified thresholds (blocked in engine)", m["unverified_thresholds"]],
            ["Missing deadline calculations", m["missing_deadline_calculations"]],
            ["Unverified current deadline rules (not computed)", m["unverified_current_deadline_rules"]],
            ["Penalties needing quantum verification", m["penalties_needing_quantum_verification"]],
            ["Sources whose URL has been click-checked", f"{m['sources_url_checked']} / {m['sources_total']}"],
            ["Decision-tree & deadline tests", f"{m['tests_passed']} / {m['tests_run']} passed"],
            ["Confidence (High / Medium / Low)", f"{m['confidence']['High']} / {m['confidence']['Medium']} / {m['confidence']['Low']}"],
        ]), "",
        "## QA checklist", "", md_table(["Check", "Result", "Items"], rows), "",
        "## Phase 1 exit position", "",
        "Every structural QA gate passes: traceability, references, deadline rules, threshold metadata, no outdated forms, "
        "out-of-scope documentation, version history and tests. The warnings are open legal-verification items, and they are "
        "deliberately blocked in the engine. **No obligation is marked Approved.** Approval needs sign-off by a practising "
        "Company Secretary or advocate, and the database enforces this with a trigger. Phase 1 is complete as a research "
        "foundation. Professional review of the Pending Legal Reviews sheet is the gate to Phase 2.", "",
        "## Details", ""] + det + ["## Test log", "", "```", v["test_log"].strip(), "```", ""])


def stamp_site_assets():
    """Version the script and stylesheet links in site/index.html with a hash of each file, so a browser
    never pairs a new page with an old cached script. Only the ?v= query is touched."""
    import hashlib
    page = out("site", "index.html")
    with open(page, encoding="utf-8") as f:
        html = f.read()

    def ver(m):
        with open(out("site", m.group(1)), "rb") as g:
            return f'<script src="{m.group(1)}?v={hashlib.sha256(g.read()).hexdigest()[:10]}"></script>'

    new = re.sub(r'<script src="([\w.-]+\.js)(?:\?v=[0-9a-f]+)?"></script>', ver, html)

    def ver_css(m):
        with open(out("site", m.group(1)), "rb") as g:
            return f'<link rel="stylesheet" href="{m.group(1)}?v={hashlib.sha256(g.read()).hexdigest()[:10]}">'
    new = re.sub(r'<link rel="stylesheet" href="([\w.-]+\.css)(?:\?v=[0-9a-f]+)?">', ver_css, new)
    if new != html:
        with open(page, "w", encoding="utf-8") as f:
            f.write(new)


# ------------------------------------------------------------------------- main
def main():
    val = validate()
    kb = {"meta": {"title": "Indian Startup Legal Compliance Platform – Phase 1 Legal Knowledge Base",
                   "jurisdiction": "India", "entity_scope": "Private Limited Company", "last_verified": L.LAST_VERIFIED,
                   "out_of_scope_message": L.OUT_OF_SCOPE_MSG},
          "acts": L.ACTS, "sources": L.SOURCES, "sections": L.SECTIONS, "rules": L.RULES, "forms": L.FORMS,
          "thresholds": L.THRESHOLDS, "penalties": L.PENALTIES, "deadline_rules": L.DEADLINE_RULES,
          "amendments": L.AMENDMENTS, "obligations": L.OBLIGATIONS, "review_history": L.REVIEW_HISTORY,
          "validation": {k: v for k, v in val.items() if k != "test_log"}}
    with open(out("data", "legal_kb.json"), "w", encoding="utf-8") as f:
        json.dump(kb, f, ensure_ascii=False, indent=2)
    shs = sheets(val)
    write_xlsx(out("data", "legal_obligation_master.xlsx"), shs)
    for name, h, rows, _ in shs:
        with open(out("data", "csv", name.lower().replace(" ", "_") + ".csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(h)
            w.writerows(rows)
    with open(out("db", "seed.sql"), "w", encoding="utf-8") as f:
        f.write(seed_sql())
    with open(out("docs", "03_applicability_decision_trees.md"), "w", encoding="utf-8") as f:
        f.write(decision_tree_md())
    with open(out("docs", "05_legal_source_register.md"), "w", encoding="utf-8") as f:
        f.write(source_register_md())
    with open(out("docs", "07_validation_report.md"), "w", encoding="utf-8") as f:
        f.write(validation_md(val))
    with open(out("data", "validation_report.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in val.items() if k != "test_log"}, f, ensure_ascii=False, indent=2)
    # site data: knowledge base + pre-evaluated sample profiles for the explorer
    with open(out("site", "kb.json"), "w", encoding="utf-8") as f:
        json.dump({k: kb[k] for k in ("meta", "sources", "rules", "thresholds", "deadline_rules", "amendments", "obligations", "forms", "penalties", "validation", "review_history")},
                  f, ensure_ascii=False, separators=(",", ":"))
    stamp_site_assets()
    m = val["metrics"]
    print(json.dumps(m, indent=1))
    for c in val["checks"]:
        print(f"{c['status']:5} {c['count']:3}  {c['check']}")
    return 0 if all(c["status"] != "FAIL" for c in val["checks"]) else 1


if __name__ == "__main__":
    sys.exit(main())
