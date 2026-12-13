"""Settings -> Sample Data: two fictional companies, loaded into the signed-in user's organisation.

Statuses are never assigned here. Profiles and questionnaire answers are inserted, then the backend rules engine
evaluates them exactly like a real company (trigger 'sample'). All names, DINs and CINs are fictional.
Load is idempotent (per organisation, keyed by sample_key). Remove deletes only is_sample companies of that organisation.
"""
from __future__ import annotations

import datetime as dt

from . import assessment as A
from . import db as D
from . import notify as N
from . import pdf
from . import tasks as T
from .questionnaire import BY_ID, context as q_context, validate as q_validate, visible as q_visible

SAMPLES = [
    {"key": "nexora",
     "company": {"company_name": "Nexora Technologies Private Limited", "company_type": "PRIVATE_LIMITED",
                 "cin": "U62011KA2026PTC900001", "incorporation_date": "2026-06-15",
                 "registered_address": "Sample Address, 4th Floor, Example Tech Park", "registered_city": "Bengaluru",
                 "registered_state": "Karnataka", "pin_code": "560001", "industry": "Software & Technology",
                 "nature_of_business": "Software products for small businesses (fictional sample)",
                 "paid_up_share_capital": 100000, "authorised_share_capital": 100000, "employee_count": 3,
                 "external_investment": "no", "shares_issued_after_incorporation": "no", "has_borrowings": "no",
                 "has_employees": "yes"},
     "directors": [
         {"full_name": "Aarav Mehta (sample)", "din": "99000001", "designation": "Director", "appointment_date": "2026-06-15", "is_resident_director": 1},
         {"full_name": "Priya Nair (sample)", "din": "99000002", "designation": "Director", "appointment_date": "2026-06-15", "is_resident_director": 1}],
     "shareholders": [
         {"shareholder_name": "Aarav Mehta (sample)", "shareholder_type": "individual", "number_of_shares": 5000, "shareholding_percentage": 50, "date_of_acquisition": "2026-06-15"},
         {"shareholder_name": "Priya Nair (sample)", "shareholder_type": "individual", "number_of_shares": 5000, "shareholding_percentage": 50, "date_of_acquisition": "2026-06-15"}],
     "financials": [
         {"financial_year": "2026-27", "data_status": "no_revenue", "turnover": 0, "other_income": 0, "paid_up_capital": 100000,
          "reserves_and_surplus": 0, "outstanding_borrowings": 0, "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0,
          "employee_count": 3}],
     "answers": {"A_HOLDING": "no", "A_SUBSIDIARY": "no", "A_SPECIAL_TYPE": "none", "A_RO_IN_SPICE": "yes", "A_DPIIT": "no",
                 "B_NEW_SHARES": ["none"], "B_TRANSFER": "no", "B_AUTH_CAPITAL": "no", "B_REDUCE": ["none"], "B_FOREIGN": "no",
                 "C_OTHER_MONEY": "no", "C_MSME_DUES": "no", "C_MONEY_RECEIVED": "no", "C_LOAN_GIVEN": "no", "C_CHARGE": "no",
                 "D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "no", "D_FIRST_AGM_HELD": "no",
                 "D_MEETINGS": "yes", "D_RO_CHANGE": "none", "D_DIRECTOR_APPOINTED": "no", "D_DIRECTOR_RESIGNED": "no",
                 "D_AUDITOR_CHANGE": "none", "D_RESOLUTIONS": ["none"], "D_RELATED_PARTY": "no", "D_SBO": "no",
                 "D_MAJOR_EVENTS": ["none"], "E_BOOKS_ELECTRONIC": "yes"}},
    {"key": "alpha",
     "company": {"company_name": "Alpha Innovations Private Limited", "company_type": "PRIVATE_LIMITED",
                 "cin": "U72900MH2023PTC900002", "incorporation_date": "2023-04-10",
                 "registered_address": "Sample Address, Unit 12, Example Business Centre", "registered_city": "Pune",
                 "registered_state": "Maharashtra", "pin_code": "411001", "industry": "Software & Technology",
                 "nature_of_business": "Analytics software for manufacturers (fictional sample)",
                 "paid_up_share_capital": 1000000, "authorised_share_capital": 1500000, "employee_count": 18,
                 "external_investment": "yes", "shares_issued_after_incorporation": "yes", "has_borrowings": "yes",
                 "has_employees": "yes"},
     "directors": [
         {"full_name": "Rohan Kapoor (sample)", "din": "99000011", "designation": "Managing Director", "appointment_date": "2023-04-10", "is_resident_director": 1},
         {"full_name": "Meera Iyer (sample)", "din": "99000012", "designation": "Director", "appointment_date": "2023-04-10", "is_resident_director": 1},
         {"full_name": "Daniel Fernandes (sample)", "din": "99000013", "designation": "Nominee Director", "appointment_date": "2024-09-01", "is_resident_director": 0}],
     "shareholders": [
         {"shareholder_name": "Rohan Kapoor (sample)", "shareholder_type": "individual", "number_of_shares": 40000, "shareholding_percentage": 40, "date_of_acquisition": "2023-04-10"},
         {"shareholder_name": "Meera Iyer (sample)", "shareholder_type": "individual", "number_of_shares": 35000, "shareholding_percentage": 35, "date_of_acquisition": "2023-04-10"},
         {"shareholder_name": "Kavya Rao (sample angel investor)", "shareholder_type": "individual", "number_of_shares": 10000, "shareholding_percentage": 10, "date_of_acquisition": "2024-09-01"},
         {"shareholder_name": "Example Seed Fund I (sample)", "shareholder_type": "fund", "number_of_shares": 15000, "shareholding_percentage": 15, "date_of_acquisition": "2024-09-01"}],
     # Only the figures the spec gives. Net worth and net profit were not given, so they stay blank (unknown).
     "financials": [
         {"financial_year": "2025-26", "data_status": "actual", "turnover": 7500000, "other_income": 0, "paid_up_capital": 1000000,
          "outstanding_borrowings": 500000, "bank_borrowings": 500000, "max_bank_borrowings": 500000, "deposits": 0,
          "employee_count": 18}],
     "answers": {"A_HOLDING": "no", "A_SUBSIDIARY": "no", "A_SPECIAL_TYPE": "none", "A_RO_IN_SPICE": "yes", "A_DPIIT": "yes",
                 "B_NEW_SHARES": ["none"], "B_TRANSFER": "no", "B_AUTH_CAPITAL": "no", "B_REDUCE": ["none"], "B_FOREIGN": "no",
                 "C_OTHER_MONEY": "no", "C_MSME_DUES": "no", "C_MONEY_RECEIVED": "no", "C_LOAN_GIVEN": "no", "C_CHARGE": "unknown",
                 "D_FIRST_BOARD_MEETING": "yes", "D_FIRST_AUDITOR": "yes", "D_COMMENCEMENT": "yes", "D_FIRST_AGM_HELD": "yes",
                 "D_AUDITOR_TERM_ENDING": "no", "D_MEETINGS": "yes", "D_RO_CHANGE": "none", "D_DIRECTOR_APPOINTED": "no",
                 "D_DIRECTOR_RESIGNED": "no", "D_AUDITOR_CHANGE": "none", "D_RESOLUTIONS": ["none"], "D_RELATED_PARTY": "no",
                 "D_SBO": "no", "D_MAJOR_EVENTS": ["none"], "E_BOOKS_ELECTRONIC": "yes"}},
]


def _insert(con, table, data, ts, ts_cols=("created_at", "updated_at")):
    row = {"id": D.new_id(), **data, **{c: ts for c in ts_cols}}
    con.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    return row["id"]


def status(con, org_id):
    have = {r["sample_key"]: r["id"] for r in D.rows(con, "SELECT id, sample_key FROM companies WHERE organisation_id = ? AND is_sample = 1", (org_id,))}
    return {"loaded": [s["key"] for s in SAMPLES if s["key"] in have], "available": [s["key"] for s in SAMPLES],
            "names": {s["key"]: s["company"]["company_name"] for s in SAMPLES}, "ids": have}


def load(con, kb, user_id, org_id, as_of=None, ip=None, db_path=None):
    """Adds whichever sample companies are missing. Never touches real companies. All-or-nothing."""
    created = []
    with D.transaction(con):
        for s in SAMPLES:
            if D.row(con, "SELECT 1 FROM companies WHERE organisation_id = ? AND sample_key = ?", (org_id, s["key"])):
                continue
            ts = D.now()
            cid = D.new_id()
            c = s["company"]
            con.execute(f"INSERT INTO companies(id, organisation_id, created_by, is_sample, sample_key, created_at, updated_at, {', '.join(c)}) "
                        f"VALUES (?,?,?,1,?,?,?,{','.join('?' * len(c))})", (cid, org_id, user_id, s["key"], ts, ts, *c.values()))
            for d in s["directors"]:
                _insert(con, "company_directors", {**d, "company_id": cid, "status": "active"}, ts)
            for sh in s["shareholders"]:
                _insert(con, "company_shareholders", {**sh, "company_id": cid, "status": "active"}, ts)
            for f in s["financials"]:
                _insert(con, "company_financial_profiles", {**f, "company_id": cid}, ts, ts_cols=("last_updated",))
            dr = A.ensure_draft(con, cid, user_id)
            company = D.row(con, "SELECT * FROM companies WHERE id = ?", (cid,))
            sh_rows = D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ?", (cid,))
            ctx = q_context(company, {}, A.ownership_complete(sh_rows), as_of or dt.date.today())
            # answers are stored only for questions the company would actually be asked
            answers = {}
            for _ in range(3):   # visibility depends on earlier answers
                ctx["answers"] = {k: {"value": v, "state": "answered"} for k, v in answers.items()}
                vis = {q["id"] for q in q_visible(ctx)}
                answers = {k: v for k, v in s["answers"].items() if k in vis}
            for qid, v in answers.items():
                val, st = q_validate(BY_ID[qid], v)
                con.execute("INSERT INTO applicability_responses(id, assessment_id, question_id, response_value, response_state, "
                            "response_metadata, answered_at) VALUES (?,?,?,?,?,?,?)",
                            (D.new_id(), dr["id"], qid, D.jdump(val), st, D.jdump({"sample": True}), ts))
                for oid, cycle in BY_ID[qid]["feeds"].get("compliance", []):
                    if val == "yes":
                        con.execute("INSERT INTO compliance_records(id, company_id, legal_obligation_id, cycle_key, completed_on, source, notes, "
                                    "created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                    (D.new_id(), cid, oid, cycle, c["incorporation_date"], "sample",
                                     "Sample data: fictional completion, not an MCA filing.", user_id, ts, ts))
            res = A.run(con, kb, cid, user_id, "sample", "Sample data loaded", as_of=as_of, force=True)
            T.sync(con, kb, cid, user_id, as_of=as_of, reason="Sample data loaded")
            _simulate_lifecycle(con, kb, db_path, cid, user_id, s, as_of or dt.date.today())
            created.append({"key": s["key"], "id": cid, "name": c["company_name"],
                            "summary": D.jload(res["assessment"]["summary_json"])["counts"]})
        if created:
            N.run_reminders(con, as_of)
        D.audit(con, user_id, None, "sample.load", "organisation", org_id, {"created": [x["key"] for x in created]}, ip, org_id)
    return {"created": created, **status(con, org_id)}


def remove(con, user_id, org_id, ip=None, db_path=None):
    from . import evidence as EV
    with D.transaction(con):
        ids = [r["id"] for r in D.rows(con, "SELECT id FROM companies WHERE organisation_id = ? AND is_sample = 1", (org_id,))]
        for cid in ids:
            con.execute("DELETE FROM companies WHERE id = ? AND organisation_id = ? AND is_sample = 1", (cid, org_id))
            if db_path:
                EV.remove_company_files(db_path, cid)
        D.audit(con, user_id, None, "sample.remove", "organisation", org_id, {"removed": len(ids)}, ip, org_id)
    return {"removed": len(ids), **status(con, org_id)}


# ---------------------------------------------------------------- Phase 3: a simulated compliance history
# Applied to tasks the real engine generated. Every change is marked simulated / sample; nothing here decides
# applicability or due dates. Sample documents are labelled fictional and are never filing acknowledgements.
LIFECYCLE = {
    "nexora": {"assign": [("OB-POST-003", "once", "Aarav Mehta (sample)"), ("OB-ANN-001", None, "Priya Nair (sample)"),
                          ("OB-ANN-002", None, "Priya Nair (sample)")],
               "complete": [("OB-INC-007", "once", "2026-07-10", None), ("OB-POST-004", "once", "2026-08-10", "share_certificate")],
               "evidence_on_done": [("OB-POST-001", "once", "board_minutes")],
               "status": [("OB-POST-003", "once", "in_progress", "Collecting the bank statement that shows the subscription money (sample).")]},
    "alpha": {"assign": [("OB-ANN-002", None, "Meera Iyer (sample)"), ("OB-ANN-006", None, "Meera Iyer (sample)"),
                         ("OB-ANN-007", None, "Meera Iyer (sample)"), ("OB-ANN-001", None, "Rohan Kapoor (sample)")],
              "complete": [("OB-INC-007", "once", "2023-04-28", None), ("OB-POST-004", "once", "2023-06-02", "share_certificate"),
                           ("OB-ANN-003", "2025-26", "2026-09-05", None), ("OB-ANN-004", "2025-26", "2026-09-05", None),
                           ("OB-ANN-005", "2025-26", "2026-09-12", None), ("OB-ANN-002", "2025-26", "2026-09-20", "board_minutes"),
                           ("OB-ANN-006", "2025-26", "2026-10-15", None), ("OB-ANN-001", "2026-H1", "2026-05-20", "board_minutes")],
              "evidence_on_done": [],
              "status": [("OB-ANN-007", "2025-26", "waiting_for_documents", "Waiting for the final shareholding list from the share registry (sample).")]},
}


def _sample_pdf(company_name, title):
    return pdf.render([("SAMPLE DOCUMENT - FICTIONAL", 18, True), ("", 8, False),
                       (title, 13, True), (company_name, 11, False), ("", 8, False),
                       ("This file was generated by Legally on Track's sample data feature for demonstration.", 10, False),
                       ("It is not a real company record, not an MCA filing and not a government acknowledgement.", 10, False),
                       ("All names and numbers are fictional.", 10, False)])


def _simulate_lifecycle(con, kb, db_path, cid, user_id, s, today):
    plan_ = LIFECYCLE.get(s["key"])
    if not plan_:
        return
    company = D.row(con, "SELECT * FROM companies WHERE id = ?", (cid,))
    user = D.row(con, "SELECT id, name FROM users WHERE id = ?", (user_id,))
    dirs = {d["full_name"]: d["id"] for d in D.rows(con, "SELECT id, full_name FROM company_directors WHERE company_id = ?", (cid,))}

    def task(oid, key):
        if key:
            return D.row(con, "SELECT * FROM compliance_tasks WHERE company_id = ? AND legal_obligation_id = ? AND period_key = ?", (cid, oid, key))
        return D.row(con, "SELECT * FROM compliance_tasks WHERE company_id = ? AND legal_obligation_id = ? AND status NOT IN ('completed','not_required') "
                          "ORDER BY statutory_due_date LIMIT 1", (cid, oid))

    def add_doc(t, cat, title):
        if db_path:
            from . import evidence as EV
            EV.upload(con, db_path, user, company, t["id"], _sample_pdf(company["company_name"], title),
                      f"SAMPLE-{cat.replace('_', '-')}.pdf", cat, "Sample document (fictional)", sample=True)

    for oid, key, on, cat in plan_["complete"]:
        t = task(oid, key)
        if not t or t["status"] in ("completed", "not_required") or on > today.isoformat():
            continue
        con.execute("UPDATE compliance_tasks SET status = 'completed', completed_on = ?, completed_at = ?, completed_by = ?, completion_source = 'sample', "
                    "is_simulated = 1, updated_at = ? WHERE id = ?", (on, D.now(), user_id, D.now(), t["id"]))
        T.history(con, cid, t["id"], user_id, "task.completed", t["status"], on, "Simulated completion (sample data)")
        con.execute("INSERT INTO compliance_records(id, company_id, legal_obligation_id, cycle_key, completed_on, source, notes, created_by, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(company_id, legal_obligation_id, cycle_key) DO NOTHING",
                    (D.new_id(), cid, oid, t["period_key"][:20], on, "sample", "Sample data: fictional completion, not an MCA filing.", user_id, D.now(), D.now()))
        if cat:
            add_doc(t, cat, f"{T.EVIDENCE_LABEL[cat]} - {t['task_title']}")
        T.sync(con, kb, cid, user_id, as_of=today, reason="Recalculated after a simulated completion (sample data)")
    for oid, key, cat in plan_["evidence_on_done"]:
        t = task(oid, key)
        if t and t["status"] == "completed":
            add_doc(t, cat, f"{T.EVIDENCE_LABEL[cat]} - {t['task_title']}")
    for oid, key, name in plan_["assign"]:
        t = task(oid, key)
        if t and name in dirs:
            con.execute("UPDATE compliance_tasks SET assigned_user_id = NULL, assigned_director_id = ?, updated_at = ? WHERE id = ?", (dirs[name], D.now(), t["id"]))
            T.history(con, cid, t["id"], user_id, "task.assigned", t["assigned_user_id"], dirs[name], "Sample data")
    for oid, key, status, note in plan_["status"]:
        t = task(oid, key)
        if t and t["status"] not in ("completed", "not_required"):
            con.execute("UPDATE compliance_tasks SET status = ?, updated_at = ? WHERE id = ?", (status, D.now(), t["id"]))
            T.history(con, cid, t["id"], user_id, "task.status", t["status"], status, "Sample data")
            con.execute("INSERT INTO task_notes(id, company_id, task_id, user_id, note, created_at) VALUES (?,?,?,?,?,?)",
                        (D.new_id(), cid, t["id"], user_id, note, D.now()))
