"""Applicability rules engine service (Phase 2).

Company data -> facts (facts.py) -> Phase 1 decision-tree engine (unchanged) -> Phase 2 status -> stored results + history.

Status mapping (documented in docs/phase2/05_rule_evaluation_methodology.md):
  APPLIES / APPLIES_MODIFIED                       -> APPLICABLE
  NOT_APPLICABLE                                   -> NOT_APPLICABLE  (exemption or exclusion in the tree)
  NOT_TRIGGERED, pre-incorporation trigger only,
    company already incorporated                   -> NOT_APPLICABLE  (stage has passed)
  NOT_TRIGGERED otherwise                          -> CONDITIONAL     (applies when the trigger event happens)
  REVIEW_REQUIRED caused by a missing fact         -> INFORMATION_REQUIRED
  REVIEW_REQUIRED caused by an unverified or
    missing threshold version                      -> PROFESSIONAL_REVIEW_REQUIRED
  REVIEW_REQUIRED returned by the tree itself      -> PROFESSIONAL_REVIEW_REQUIRED
  OUT_OF_SCOPE                                     -> PROFESSIONAL_REVIEW_REQUIRED (referral)
Events answered "Not sure" are evaluated both ways. If the outcome differs -> INFORMATION_REQUIRED.
"""
from __future__ import annotations

import datetime as dt
import itertools
import re
import time

from . import db as D
from .facts import build_facts
from .kb import DERIVED_DEPS, ENGINE_VERSION, EVENT_LABELS, REPORT_CATEGORIES, report_category
from .questionnaire import BY_ID as QUESTIONS, context as q_context, visible as q_visible

STATUSES = ["APPLICABLE", "NOT_APPLICABLE", "CONDITIONAL", "INFORMATION_REQUIRED", "PROFESSIONAL_REVIEW_REQUIRED"]
STATUS_LABEL = {"APPLICABLE": "Applicable", "NOT_APPLICABLE": "Not applicable", "CONDITIONAL": "Conditional",
                "INFORMATION_REQUIRED": "Information required", "PROFESSIONAL_REVIEW_REQUIRED": "Professional review required"}

FACT_LABELS = {
    "entity_type": "company type", "is_opc": "company type", "has_share_capital": "paid-up share capital",
    "incorporation_date": "incorporation date", "first_fy_completed": "incorporation date",
    "paid_up_capital": "paid-up share capital", "turnover_prev_fy": "last financial year's turnover",
    "net_worth_prev_fy": "last financial year's net worth", "net_profit_prev_fy": "last financial year's net profit",
    "max_bank_borrowings_prev_fy": "last year's highest bank borrowings",
    "max_bank_borrowings_curr_fy": "this year's highest bank borrowings",
    "public_borrowings": "bank borrowings and deposits (last financial year)",
    "paid_up_plus_reserves": "this year's reserves and surplus", "total_revenue_curr_fy": "this year's revenue",
    "is_holding_company": "whether you own another company", "is_subsidiary_company": "whether another company owns you",
    "is_holding_or_subsidiary_of_public": "whether a linked company is public",
    "is_section8": "special company type", "is_government_company": "special company type",
    "is_special_act_company": "special company type", "is_dpiit_startup": "start-up recognition (DPIIT)",
    "ro_address_in_spice": "how your office address was registered", "has_corporate_shareholder": "who your shareholders are",
    "books_electronic": "how you keep your accounts", "has_din": "your directors' DINs", "director_count": "your directors",
    "director_count_after_event": "your directors", "has_resident_director": "whether a director lives in India",
    "has_outstanding_loans_or_receipts": "money owed other than share capital",
    "has_mse_dues_over_45_days": "payments due to small suppliers",
}

_MISSING = re.compile(r"missing fact '(\w+)'")
_UNVERIFIED = re.compile(r"threshold (\S+) v(\d+) is not verified")
_NOT_IN_FORCE = re.compile(r"no version of (\S+) in force")


# ---------------------------------------------------------------- expression rendering (read-only)
def render(e) -> str:
    if "all" in e:
        return "(" + " AND ".join(render(x) for x in e["all"]) + ")"
    if "any" in e:
        return "(" + " OR ".join(render(x) for x in e["any"]) + ")"
    if "not" in e:
        return "NOT " + render(e["not"])
    if "event" in e:
        return f"event {e['event']}"
    if "derived" in e:
        return f"{e['derived']}()"
    if "fact" in e:
        for op, sym in (("eq", "="), ("ne", "≠"), ("lt", "<"), ("lte", "≤"), ("gt", ">"), ("gte", "≥")):
            if op in e:
                v = e[op]
                v = v["threshold"] if isinstance(v, dict) and "threshold" in v else v
                return f"{e['fact']} {sym} {v}"
    return str(e)


def _walk_refs(e, acc):
    if isinstance(e, dict):
        for k in ("fact", "event", "derived"):
            if k in e:
                acc[k].add(e[k])
        for k, v in e.items():
            if isinstance(v, dict) and "threshold" in v:
                acc["threshold"].add(v["threshold"])
            if k in ("all", "any", "not"):
                _walk_refs(v, acc)
    elif isinstance(e, list):
        for x in e:
            _walk_refs(x, acc)


def node_role(n) -> str:
    out = n.get("then", n.get("else"))
    if "else" in n:
        return "Default"
    return {"OUT_OF_SCOPE": "Scope check", "NOT_APPLICABLE": "Exemption / exclusion check",
            "REVIEW_REQUIRED": "Review condition", "NOT_TRIGGERED": "Trigger check"}.get(out, "Applicability condition")


# ---------------------------------------------------------------- classification of one engine result
def classify(kb, o, res, built) -> dict:
    raw, var = res["outcome"], res["variant"] or ""
    deps = kb.deps[o["obligation_id"]]
    out = {"raw_outcome": raw, "variant": var, "legal_ref": res["legal_ref"], "missing": [], "thresholds_blocked": []}
    if raw in ("APPLIES", "APPLIES_MODIFIED"):
        out.update(status="APPLICABLE", reason=var or "The legal conditions for this requirement are met.")
    elif raw == "NOT_APPLICABLE":
        out.update(status="NOT_APPLICABLE", reason=var or "A legal condition or exemption means this does not apply.")
    elif raw == "NOT_TRIGGERED":
        trig = [e for e in deps["events"] if not (e == "INCORPORATED" and built.inc)]
        if built.inc and trig and set(trig) <= {"INCORPORATION_PLANNED"}:
            out.update(status="NOT_APPLICABLE", reason="This step comes before incorporation. Your company is already incorporated.")
        else:
            words = [EVENT_LABELS.get(e, e.lower()) for e in trig] or ["its trigger occurs"]
            out.update(status="CONDITIONAL", reason="Applies when " + "; or when ".join(words) + ".", trigger_events=trig)
    elif raw == "REVIEW_REQUIRED":
        unv = _UNVERIFIED.findall(var) + [(t, None) for t in _NOT_IN_FORCE.findall(var)]
        miss = sorted(set(_MISSING.findall(var)))
        if var.startswith("Cannot decide:") and unv:
            out.update(status="PROFESSIONAL_REVIEW_REQUIRED", thresholds_blocked=sorted({t for t, _ in unv}),
                       reason="This depends on a legal limit our legal team is still verifying, so we can't decide automatically.")
            out["missing"] = miss
        elif var.startswith("Cannot decide:") and miss == ["incorporation_date"] and not built.inc:
            # Not incorporated yet: the date is not unknown, it does not exist. The tree's own ELSE for this case is
            # NOT_TRIGGERED (only OB-POST-003 compares the date), so report it the same way as other post-incorporation steps.
            out.update(status="CONDITIONAL", reason="Applies once the company is incorporated.", trigger_events=["INCORPORATED"])
        elif var.startswith("Cannot decide:") and miss:
            out.update(status="INFORMATION_REQUIRED", missing=miss,
                       reason="We need more information: " + ", ".join(sorted({FACT_LABELS.get(m, m) for m in miss})) + ".")
        else:
            out.update(status="PROFESSIONAL_REVIEW_REQUIRED",
                       reason=(var or "This needs a professional's interpretation.").rstrip(".") + ".")
    elif raw == "OUT_OF_SCOPE":
        out.update(status="PROFESSIONAL_REVIEW_REQUIRED", reason=var or "Outside current coverage. Professional help is recommended.")
    else:
        raise ValueError(f"unexpected engine outcome {raw}")
    return out


def _parse_trail(trail):
    res = {}
    for t in trail:
        m = re.match(r"node (\d+): (TRUE|FALSE|UNKNOWN|ELSE)", t)
        if m:
            res[int(m.group(1))] = m.group(2)
    return res


def _trace(kb, o, res, built, as_of, registry):
    """Company input -> rule condition -> exemption check -> final result, for the administration workspace."""
    states = _parse_trail(res["trail"])
    nodes = []
    for i, n in enumerate(o["decision_tree"]):
        acc = {"fact": set(), "event": set(), "derived": set(), "threshold": set()}
        if "if" in n:
            _walk_refs(n["if"], acc)
        for d in list(acc["derived"]):
            stack = [d]
            while stack:
                x = stack.pop()
                acc["fact"] |= set(DERIVED_DEPS[x]["facts"])
                acc["threshold"] |= set(DERIVED_DEPS[x]["thresholds"])
                stack += DERIVED_DEPS[x]["derived"]
        th = []
        for t in sorted(acc["threshold"]):
            try:
                r = registry.resolve(t, as_of)
                th.append({"id": t, "version": r["version"], "value": r["value"], "unit": r["unit"],
                           "verification": r["verification_status"], "valid_from": r["valid_from"], "source": r["source_id"]})
            except Exception as ex:   # noqa: BLE001 - engine signals unverified / not in force with Unknown
                th.append({"id": t, "error": str(ex)})
        nodes.append({
            "index": i, "role": node_role(n), "condition": render(n["if"]) if "if" in n else "ELSE",
            "result": states.get(i, "not reached"), "then": n.get("then", n.get("else")),
            "note": n.get("variant") or n.get("reason") or "", "ref": n.get("ref"),
            "inputs": [{"fact": f, **{k: built.prov.get(f, {}).get(k) for k in ("value", "source", "note")}} for f in sorted(acc["fact"])],
            "events": [{"event": e, **built.event_prov.get(e, {"value": e in built.events, "source": "derived"})} for e in sorted(acc["event"])],
            "thresholds": th})
    return nodes


def evaluate_company(kb, built, as_of, with_trace=True):
    eng, registry = kb.engine(), kb.threshold_registry()
    results = []
    for o in kb.obligations:
        oid = o["obligation_id"]
        t0 = time.perf_counter()
        unk = sorted(set(kb.deps[oid]["events"]) & built.unknown_events)
        combos = list(itertools.product([False, True], repeat=len(unk))) if len(unk) <= 8 else [None]
        evals = []
        for combo in combos:
            p = dict(built.facts)
            ev = set(built.events)
            if combo:
                ev |= {e for e, on in zip(unk, combo) if on}
            p["events"] = sorted(ev)
            r = eng.evaluate(o, p, as_of)
            evals.append((combo, r, classify(kb, o, r, built)))
        first = evals[0][2]
        same = all((c["status"], c["raw_outcome"], c["variant"]) == (first["status"], first["raw_outcome"], first["variant"]) for _, _, c in evals)
        if same and combos != [None]:
            cls, r = dict(first), evals[0][1]
        else:
            cls, r = dict(first), evals[0][1]
            outcomes = sorted({STATUS_LABEL[c["status"]] for _, _, c in evals})
            qids = sorted({QUESTIONS_FOR_EVENT.get(e, "") for e in unk} - {""})
            cls.update(status="INFORMATION_REQUIRED", missing=sorted(set(cls["missing"])),
                       missing_events=unk, missing_questions=qids,
                       reason="The answer depends on something you marked 'Not sure' or haven't answered yet: "
                              + "; ".join(EVENT_LABELS.get(e, e) for e in unk) + f". Possible results: {', '.join(outcomes)}.")
        missing_info = [{"fact": m, "label": FACT_LABELS.get(m, m), "provide": built.prov.get(m, {}).get("provide")}
                        for m in cls.get("missing", [])]
        for e in cls.get("missing_events", []):
            missing_info.append({"event": e, "label": EVENT_LABELS.get(e, e),
                                 "provide": {"kind": "question", "id": QUESTIONS_FOR_EVENT.get(e)}})
        states = _parse_trail(r["trail"])
        triggered, excluded = [], []
        for i, n in enumerate(o["decision_tree"]):
            st = states.get(i)
            if st is None or "if" not in n:
                continue
            item = {"node": i, "condition": render(n["if"]), "result": st, "note": n.get("variant") or n.get("reason") or ""}
            if n["then"] in ("NOT_APPLICABLE", "OUT_OF_SCOPE"):
                excluded.append(item)
            elif st == "TRUE":
                triggered.append(item)
        if states and max(states) < len(o["decision_tree"]) and states.get(max(states)) == "ELSE":
            triggered.append({"node": max(states), "condition": "ELSE (no earlier condition matched)", "result": "ELSE",
                              "note": r["variant"]})
        dur = int((time.perf_counter() - t0) * 1e6)
        results.append({
            "obligation_id": oid, "status": cls["status"], "reason": cls["reason"], "raw_outcome": cls["raw_outcome"],
            "variant": cls["variant"], "legal_ref": cls["legal_ref"], "missing_information": missing_info,
            "thresholds_blocked": cls.get("thresholds_blocked", []), "triggered_conditions": triggered,
            "excluded_conditions": excluded, "legal_review_status": o["legal_review_status"],
            "research_status": o["research_status"], "category": report_category(o),
            "evaluations": len(evals), "duration_us": dur,
            "trace": {"nodes": _trace(kb, o, r, built, as_of, registry), "unknown_events": unk,
                      "combinations": [{"assumed_present": [e for e, on in zip(unk, c or []) if on],
                                        "raw_outcome": rr["outcome"], "status": cc["status"]} for c, rr, cc in evals],
                      "engine_trail": r["trail"], "thresholds_used": r["thresholds_used"]} if with_trace else None})
    return results


QUESTIONS_FOR_EVENT = {e: q["id"] for q in QUESTIONS.values() for e in q["feeds"].get("events", [])}


def classification(kb, built, as_of):
    eng = kb.engine()
    out = {}
    for name in ("is_small_company", "demat_mandatory", "caro_exempt"):
        try:
            out[name] = getattr(eng, name)(dict(built.facts), as_of)
        except Exception:   # noqa: BLE001 - Unknown: not enough information
            out[name] = None
    return out


def summarise(results):
    counts = {s: 0 for s in STATUSES}
    by_cat = {c: {s: 0 for s in STATUSES} for c in REPORT_CATEGORIES}
    for r in results:
        counts[r["status"]] += 1
        by_cat[r["category"]][r["status"]] += 1
    return {"counts": counts, "by_category": by_cat, "total": len(results)}


# ---------------------------------------------------------------- persistence
def load_company_bundle(con, company_id):
    c = D.row(con, "SELECT * FROM companies WHERE id = ?", (company_id,))
    dirs = D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? ORDER BY appointment_date, created_at", (company_id,))
    # Phase 4: a shareholder whose recorded holding fell to zero (all shares transferred) is no longer a member
    sh = D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND NOT (status = 'active' AND number_of_shares = 0 "
                     "AND shareholding_percentage = 0) ORDER BY created_at", (company_id,))
    fin = D.rows(con, "SELECT * FROM company_financial_profiles WHERE company_id = ? ORDER BY financial_year", (company_id,))
    return c, dirs, sh, fin


def latest_completed(con, company_id):
    return D.row(con, "SELECT * FROM applicability_assessments WHERE company_id = ? AND assessment_status = 'completed' "
                      "ORDER BY assessment_version DESC LIMIT 1", (company_id,))


def draft(con, company_id):
    return D.row(con, "SELECT * FROM applicability_assessments WHERE company_id = ? AND assessment_status = 'draft'", (company_id,))


def responses(con, assessment_id):
    out = {}
    for r in D.rows(con, "SELECT * FROM applicability_responses WHERE assessment_id = ?", (assessment_id,)):
        out[r["question_id"]] = {"value": D.jload(r["response_value"]), "state": r["response_state"],
                                 "answered_at": r["answered_at"], "metadata": D.jload(r["response_metadata"])}
    return out


def current_answers(con, company_id):
    d = draft(con, company_id) or latest_completed(con, company_id)
    return (responses(con, d["id"]) if d else {}), d


def ensure_draft(con, company_id, user_id):
    d = draft(con, company_id)
    if d:
        return d
    prev = latest_completed(con, company_id)
    mx = D.row(con, "SELECT COALESCE(MAX(assessment_version), 0) AS m FROM applicability_assessments WHERE company_id = ?", (company_id,))["m"]
    aid, ts = D.new_id(), D.now()
    con.execute("INSERT INTO applicability_assessments(id, company_id, assessment_version, assessment_status, trigger, "
                "started_at, last_updated, created_by) VALUES (?,?,?,?,?,?,?,?)",
                (aid, company_id, mx + 1, "draft", "questionnaire", ts, ts, user_id))
    if prev:
        con.execute("INSERT INTO applicability_responses(id, assessment_id, question_id, response_value, response_state, "
                    "response_metadata, answered_at) SELECT lower(hex(randomblob(16))), ?, question_id, response_value, "
                    "response_state, response_metadata, answered_at FROM applicability_responses WHERE assessment_id = ?",
                    (aid, prev["id"]))
    return draft(con, company_id)


def ownership_complete(sh):
    act = [s for s in sh if s["status"] == "active"]
    if not act or any(s["shareholding_percentage"] is None for s in act):
        return False
    return abs(sum(s["shareholding_percentage"] for s in act) - 100.0) <= 0.01


def build_for(con, kb, company_id, answers, as_of):
    c, dirs, sh, fin = load_company_bundle(con, company_id)
    ctx = q_context(c, answers, ownership_complete(sh), as_of)
    vis = [q["id"] for q in q_visible(ctx)]
    from .governance_rules import record_events
    built = build_facts(c, dirs, sh, fin, answers, as_of, set(vis), record_events(con, company_id, as_of))
    return c, built, vis


def _inputs_signature(built):
    return {"facts": built.facts, "unknown_events": sorted(built.unknown_events)}


def run(con, kb, company_id, user_id, trigger, reason, as_of=None, force=False):
    """Evaluate and store a new assessment version (caller holds the transaction).

    Returns {"created": bool, "assessment": row, "changes": [...]}. When nothing that the engine reads has changed and the
    results are identical, no new version is created (unless force=True): the company's applicability did not change.
    """
    as_of = as_of or dt.date.today()
    answers, src = current_answers(con, company_id)
    c, built, vis = build_for(con, kb, company_id, answers, as_of)
    results = evaluate_company(kb, built, as_of)
    prev = latest_completed(con, company_id)
    prev_rows = {}
    if prev:
        prev_rows = {r["legal_obligation_id"]: r for r in D.rows(con, "SELECT * FROM company_obligations WHERE assessment_id = ?", (prev["id"],))}
    sig = _inputs_signature(built)
    prev_sig = {"facts": D.jload(prev["facts_json"]), "unknown_events": (D.jload(prev["provenance_json"]) or {}).get("unknown_events", [])} if prev else None
    status_changes = [r for r in results if r["obligation_id"] not in prev_rows
                      or prev_rows[r["obligation_id"]]["applicability_status"] != r["status"]
                      or prev_rows[r["obligation_id"]]["raw_outcome"] != r["raw_outcome"]
                      or (prev_rows[r["obligation_id"]]["variant"] or "") != (r["variant"] or "")]
    if prev and not force and prev_sig == sig and not status_changes:
        D.audit(con, user_id, company_id, "assessment.unchanged", "assessment", prev["id"], {"trigger": trigger, "reason": reason})
        return {"created": False, "assessment": prev, "changes": []}

    changed_inputs = {}
    if prev_sig:
        keys = set(sig["facts"]) | set(prev_sig["facts"])
        for k in sorted(keys):
            if sig["facts"].get(k) != prev_sig["facts"].get(k):
                changed_inputs[k] = {"from": prev_sig["facts"].get(k), "to": sig["facts"].get(k)}
        if sig["unknown_events"] != prev_sig["unknown_events"]:
            changed_inputs["unknown_events"] = {"from": prev_sig["unknown_events"], "to": sig["unknown_events"]}
        if prev["as_of_date"] != as_of.isoformat():
            changed_inputs["assessment_date"] = {"from": prev["as_of_date"], "to": as_of.isoformat()}
    changed_names = set(changed_inputs) - {"assessment_date", "unknown_events", "events"}
    ev_changed = set()
    if "events" in changed_inputs:
        ev_changed = set(changed_inputs["events"]["from"] or []) ^ set(changed_inputs["events"]["to"] or [])
    if "unknown_events" in changed_inputs:
        ev_changed |= set(changed_inputs["unknown_events"]["from"]) ^ set(changed_inputs["unknown_events"]["to"])
    affected = sorted(oid for oid, d in kb.deps.items()
                      if (set(d["facts"]) & changed_names) or (set(d["events"]) & ev_changed)) if prev else [r["obligation_id"] for r in results]

    ts = D.now()
    d = draft(con, company_id)
    summary = summarise(results)
    summary["classification"] = classification(kb, built, as_of)
    prov = {"facts": built.prov, "events": built.event_prov, "unknown_events": sorted(built.unknown_events),
            "visible_questions": vis, "curr_fy": built.curr_fy, "prev_fy": built.prev_fy, "no_preceding_fy": built.no_preceding_fy}
    fields = (trigger, reason, as_of.isoformat(), kb.version, ENGINE_VERSION, D.jdump(built.facts), D.jdump(prov),
              D.jdump(built.assumptions), D.jdump(summary), D.jdump(changed_inputs), D.jdump(affected), ts, ts)
    if d:
        aid, version = d["id"], d["assessment_version"]
        con.execute("UPDATE applicability_assessments SET assessment_status='completed', trigger=?, trigger_reason=?, as_of_date=?, "
                    "kb_version=?, engine_version=?, facts_json=?, provenance_json=?, assumptions_json=?, summary_json=?, "
                    "changed_inputs_json=?, affected_json=?, completed_at=?, last_updated=? WHERE id=?", fields + (aid,))
    else:
        aid = D.new_id()
        version = D.row(con, "SELECT COALESCE(MAX(assessment_version), 0) + 1 AS v FROM applicability_assessments WHERE company_id = ?", (company_id,))["v"]
        con.execute("INSERT INTO applicability_assessments(id, company_id, assessment_version, assessment_status, trigger, trigger_reason, "
                    "as_of_date, kb_version, engine_version, facts_json, provenance_json, assumptions_json, summary_json, "
                    "changed_inputs_json, affected_json, completed_at, last_updated, started_at, created_by) "
                    "VALUES (?,?,?,'completed',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (aid, company_id, version) + fields + (ts, user_id))
        if src:   # carry the answers forward so every version holds its own inputs
            con.execute("INSERT INTO applicability_responses(id, assessment_id, question_id, response_value, response_state, "
                        "response_metadata, answered_at) SELECT lower(hex(randomblob(16))), ?, question_id, response_value, "
                        "response_state, response_metadata, answered_at FROM applicability_responses WHERE assessment_id = ?",
                        (aid, src["id"]))
    records = {r["legal_obligation_id"] for r in D.rows(con, "SELECT legal_obligation_id FROM compliance_records WHERE company_id = ?", (company_id,))}
    changes = []
    for r in results:
        oid = r["obligation_id"]
        con.execute("INSERT INTO company_obligations(id, company_id, assessment_id, legal_obligation_id, assessment_version, "
                    "applicability_status, applicability_reason, raw_outcome, variant, legal_ref, triggered_conditions, "
                    "excluded_conditions, missing_information, evaluated_at, legal_review_status, research_status) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (D.new_id(), company_id, aid, oid, version, r["status"], r["reason"], r["raw_outcome"], r["variant"],
                     r["legal_ref"], D.jdump(r["triggered_conditions"]), D.jdump(r["excluded_conditions"]),
                     D.jdump(r["missing_information"]), ts, r["legal_review_status"], r["research_status"]))
        con.execute("INSERT INTO rule_execution_log(id, assessment_id, legal_obligation_id, trace_json, evaluations, duration_us, created_at) "
                    "VALUES (?,?,?,?,?,?,?)", (D.new_id(), aid, oid, D.jdump(r["trace"]), r["evaluations"], r["duration_us"], ts))
        p = prev_rows.get(oid)
        if p is None or p["applicability_status"] != r["status"]:
            dep = kb.deps[oid]
            rel = {k: v for k, v in changed_inputs.items() if k in dep["facts"] or k in ("assessment_date",)
                   or (k in ("events", "unknown_events"))}
            note = None
            if p and oid in records and r["status"] != "APPLICABLE":
                note = "Your compliance records for this requirement are kept."
            why = reason if p else "First assessment"
            if p and oid not in affected and "assessment_date" in changed_inputs:
                why = (reason + ". " if reason else "") + "Changed because of the assessment date (financial year or legal limits in force)."
            con.execute("INSERT INTO applicability_history(id, company_id, assessment_id, legal_obligation_id, previous_status, new_status, "
                        "change_reason, changed_inputs, compliance_note, changed_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (D.new_id(), company_id, aid, oid, p["applicability_status"] if p else None, r["status"], why or "Reassessment",
                         D.jdump(rel), note, ts))
            if p:
                changes.append({"obligation_id": oid, "title": kb.title(oid), "from": p["applicability_status"], "to": r["status"]})
    return {"created": True, "assessment": D.row(con, "SELECT * FROM applicability_assessments WHERE id = ?", (aid,)),
            "changes": changes}
