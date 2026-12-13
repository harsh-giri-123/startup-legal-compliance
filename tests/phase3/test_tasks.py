"""Part 16: task generation, deadlines, task management. Every expected date is derived from the Phase 1 deadline rules."""
from __future__ import annotations

import copy
import datetime as dt
import unittest

from helpers3 import AS_OF, DBCase, KB, PDF

from server import access as AC  # noqa: F401
from server import db as D
from server import deadline_service as DS
from server import evidence as EV
from server import security as S
from server import store as ST
from server import tasks as T

NEW = {"D_COMMENCEMENT": "no", "D_FIRST_AGM_HELD": "no", "A_DPIIT": "no"}


class Generation(DBCase):
    def test_1_applicable_obligation_generates_task_with_engine_deadline(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        self.assertEqual(self.status(cid, "OB-POST-003"), "APPLICABLE")
        t = self.task(cid, "OB-POST-003", "once")
        self.assertEqual(t["statutory_due_date"], "2026-12-12")          # DL-INC20A: incorporation + 180 days
        self.assertEqual((t["authority"], t["deadline_rule_id"], t["deadline_rule_version"]), ("authoritative", "DL-INC20A", 1))
        self.assertEqual(t["applicability_assessment_id"], ST.A.latest_completed(self.con, cid)["id"])

    def test_2_not_applicable_generates_nothing(self):
        cid = self.company()
        na = [oid for oid in KB.by_id if self.status(cid, oid) == "NOT_APPLICABLE"]
        self.assertTrue(na)
        have = {t["legal_obligation_id"] for t in self.tasks(cid)}
        self.assertFalse(set(na) & have, "a NOT_APPLICABLE obligation produced a task")

    def test_3_conditional_generates_no_premature_task(self):
        cid = self.company()
        cond = [oid for oid in KB.by_id if self.status(cid, oid) == "CONDITIONAL"]
        self.assertIn("OB-EVT-001", cond)
        have = {t["legal_obligation_id"] for t in self.tasks(cid)}
        self.assertFalse(set(cond) & have)

    def test_4_information_required_is_a_review_item_only(self):
        cid = self.company(answers={"C_CHARGE": "unknown"})
        self.assertEqual(self.status(cid, "OB-OOS-005"), "INFORMATION_REQUIRED")
        t = self.task(cid, "OB-OOS-005")
        self.assertEqual((t["task_type"], t["authority"], t["statutory_due_date"]), ("review", "information_required", None))
        d = T.dashboard(self.con, KB, self.user, self.co(cid), AS_OF)
        self.assertNotIn(t["id"], [r["id"] for r in d["overdue"]])
        with self.assertRaises(S.ValidationError):
            T.complete(self.con, KB, self.user, self.co(cid), t["id"], {"completed_on": "2026-12-01"})

    def test_5_unverified_threshold_gives_no_authoritative_task(self):
        kb2 = copy.copy(KB)
        kb2.thresholds = copy.deepcopy(KB.thresholds)
        for th in kb2.thresholds:
            if th["threshold_id"] in ("TH-SMALL-PUC", "TH-SMALL-TO"):
                th["verification_status"] = "Needs-Verification"
        cid = self.company(assess=False)
        self.assess(cid, kb=kb2)
        st = self.status(cid, "OB-ANN-001")
        self.assertEqual(st, "PROFESSIONAL_REVIEW_REQUIRED")
        rows = [t for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-001"]
        self.assertTrue(rows and all(t["authority"] == "professional_review" and t["statutory_due_date"] is None for t in rows))

    def test_5b_unverified_deadline_rule_blocks_the_date(self):
        rules = copy.deepcopy(DS.service().rules_list)
        for r in rules:
            if r["deadline_rule_id"] == "DL-INC20A":
                r["verification_status"] = "Needs-Verification"
        old = DS._SERVICE
        DS._SERVICE = DS.DeadlineService(rules)
        try:
            cid = self.company(inc="2026-06-15", answers=NEW)
            t = self.task(cid, "OB-POST-003", "once")
            self.assertEqual((t["statutory_due_date"], t["deadline_state"]), (None, "review_required"))
            self.assertIn("not yet verified", D.jload(t["deadline_json"])["steps"][0]["explanation"])
        finally:
            DS._SERVICE = old

    def test_6_repeated_generation_creates_no_duplicates(self):
        cid = self.company()
        n1 = len(self.tasks(cid))
        h1 = D.row(self.con, "SELECT COUNT(*) n FROM compliance_history WHERE company_id = ?", (cid,))["n"]
        for _ in range(3):
            st = self.sync(cid)
            self.assertEqual((st["created"], st["closed"]), (0, 0))
        self.assertEqual(len(self.tasks(cid)), n1)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM compliance_history WHERE company_id = ?", (cid,))["n"], h1)
        with self.assertRaises(Exception):   # the database refuses a duplicate period outright
            t = self.tasks(cid)[0]
            self.con.execute("INSERT INTO compliance_tasks(id, company_id, legal_obligation_id, applicability_status, period_key, task_title, "
                             "task_category, task_type, authority, deadline_state, kb_version, generated_at, created_at, updated_at) "
                             "VALUES ('x', ?, ?, 'APPLICABLE', ?, 't', 'annual', 'recurring', 'authoritative', 'computed', 'v', 'n', 'n', 'n')",
                             (cid, t["legal_obligation_id"], t["period_key"]))

    def test_7_recurring_tasks_follow_financial_years(self):
        cid = self.company()
        agm = {t["period_key"]: t["statutory_due_date"] for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-002"}
        self.assertEqual(agm, {"2025-26": "2026-09-30", "2026-27": "2027-09-30"})   # DL-AGM: FY end + 6 months
        self.sync(cid, dt.date(2027, 4, 2))                                          # a new financial year begins
        agm2 = {t["period_key"]: t["status"] for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-002"}
        self.assertIn("2027-28", agm2)
        self.assertEqual(agm2["2025-26"], "not_started", "an older open period is still due and must not disappear")
        self.sync(cid, dt.date(2027, 4, 2))
        self.assertEqual(len([t for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-002"]), 3)

    def test_8_event_task_only_after_the_event(self):
        cid = self.company()
        self.assertIsNone(self.task(cid, "OB-EVT-001"))
        ST.save_director(self.con, KB, self.user, cid, {"full_name": "Neha", "din": "99100003", "appointment_date": "2026-11-20",
                                                        "is_resident_director": True})
        self.assess(cid)
        t = self.task(cid, "OB-EVT-001")
        self.assertEqual(t["trigger_event"], "DIRECTOR_APPOINTED")
        self.assertEqual(t["statutory_due_date"], "2026-12-20")                       # DL-DIR12: change + 30 days


class Deadlines(DBCase):
    def test_incorporation_based(self):
        cid = self.company(inc="2026-06-15", answers={**NEW, "D_FIRST_BOARD_MEETING": "no", "D_FIRST_AUDITOR": "no"})
        self.assertEqual(self.task(cid, "OB-POST-001", "once")["statutory_due_date"], "2026-07-15")
        self.assertEqual(self.task(cid, "OB-POST-004", "once")["statutory_due_date"], "2026-08-15")   # 2 calendar months

    def test_first_financial_year_and_month_end_clamp(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        self.assertEqual(self.task(cid, "OB-ANN-002", "first")["statutory_due_date"], "2027-12-31")   # first FY end + 9 months
        self.assertEqual(self.task(cid, "OB-ANN-007", "first")["statutory_due_date"], "2028-02-29")   # AGM + 60 days (leap year)

    def test_boundary_incorporation_on_1_january(self):
        cid = self.company(inc="2026-01-01", answers=NEW, fins=[])
        self.assertEqual(self.task(cid, "OB-ANN-002", "first")["statutory_due_date"], "2027-12-31")   # s.2(41) proviso

    def test_fixed_annual_and_after_agm_chain(self):
        cid = self.company(answers={"C_OTHER_MONEY": "yes"})
        dpt = {t["period_key"]: t["statutory_due_date"] for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-012"}
        self.assertEqual(dpt.get("2025-26"), "2026-06-30")
        aoc = self.task(cid, "OB-ANN-006", "2025-26")
        self.assertEqual(aoc["statutory_due_date"], "2026-10-30")                 # from the last permissible AGM date
        agm = self.task(cid, "OB-ANN-002", "2025-26")
        EV.upload(self.con, self.path, self.user, self.co(cid), agm["id"], PDF, "minutes.pdf", "board_minutes", None)
        T.complete(self.con, KB, self.user, self.co(cid), agm["id"], {"completed_on": "2026-08-20"})
        aoc = self.task(cid, "OB-ANN-006", "2025-26")
        self.assertEqual(aoc["statutory_due_date"], "2026-09-19")                 # actual AGM + 30 days
        ch = [h for h in T.task_history(self.con, self.co(cid), aoc["id"]) if h["action"] == "deadline.changed"]
        self.assertTrue(ch and ch[0]["previous"] == "2026-10-30" and ch[0]["new"] == "2026-09-19")

    def test_event_date_entered_by_user(self):
        cid = self.company(answers={"B_NEW_SHARES": ["ALLOTMENT_RIGHTS"]})
        t = self.task(cid, "OB-EVT-006")
        self.assertEqual(t["deadline_state"], "needs_event_date")
        d = T.task_detail(self.con, KB, self.user, self.co(cid), t["id"])
        self.assertIn("allotment_date", d["deadline"]["enterable_anchors"])
        T.set_event_date(self.con, KB, self.user, self.co(cid), t["id"], "allotment_date", "2026-12-01")
        self.assertEqual(self.task(cid, "OB-EVT-006")["statutory_due_date"], "2026-12-31")   # DL-PAS3: allotment + 30 days
        with self.assertRaises(S.ValidationError):
            T.set_event_date(self.con, KB, self.user, self.co(cid), t["id"], "incorporation_date", "2026-12-01")

    def test_recurring_board_meetings_standard_company(self):
        cid = self.company(puc=200_000_000, fins=[])           # not small: 120-day gap rule (s.173(1))
        self.assertEqual(self.status(cid, "OB-ANN-001"), "APPLICABLE")
        t = self.task(cid, "OB-ANN-001", "next")              # a questionnaire "yes" says a meeting happened, not when
        self.assertEqual(t["deadline_state"], "needs_event_date")
        T.set_event_date(self.con, KB, self.user, self.co(cid), t["id"], "previous_board_meeting_date", "2026-10-01")
        t = self.task(cid, "OB-ANN-001", "next")
        self.assertEqual(t["statutory_due_date"], "2027-01-29")                    # last meeting + 120 days
        EV.upload(self.con, self.path, self.user, self.co(cid), t["id"], PDF, "m.pdf", "board_minutes", None)
        T.complete(self.con, KB, self.user, self.co(cid), t["id"], {"completed_on": "2026-12-01"})
        nxt = self.task(cid, "OB-ANN-001", "after-2026-12-01")                     # recurrence: next period from the real date
        self.assertEqual(nxt["statutory_due_date"], "2027-03-31")
        self.sync(cid)
        self.assertEqual(len([x for x in self.tasks(cid) if x["legal_obligation_id"] == "OB-ANN-001"]), 2)

    def test_small_company_exemption_uses_half_years(self):
        cid = self.company()
        self.assertEqual(ST.A.latest_completed(self.con, cid) is not None, True)
        bm = {t["period_key"]: t["statutory_due_date"] for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-001"}
        self.assertEqual(bm, {"2026-H1": "2026-06-30", "2026-H2": "2026-12-31"})   # s.173(5): one per calendar half

    def test_unverified_kyc_rule_never_dated(self):
        cid = self.company()
        for t in self.tasks(cid):
            if t["legal_obligation_id"] == "OB-ANN-008":
                self.assertIsNone(t["statutory_due_date"])

    def test_reassessment_after_profile_change_and_frozen_completed_dates(self):
        cid = self.company(inc="2026-06-15", answers={**NEW, "D_FIRST_BOARD_MEETING": "no", "D_FIRST_AUDITOR": "no"})
        bm = self.task(cid, "OB-POST-001", "once")
        EV.upload(self.con, self.path, self.user, self.co(cid), bm["id"], PDF, "m.pdf", "board_minutes", None)
        T.complete(self.con, KB, self.user, self.co(cid), bm["id"], {"completed_on": "2026-07-01"})
        ST.update_company(self.con, KB, self.user, cid, {"incorporation_date": "2026-06-01"})
        self.assertEqual(self.task(cid, "OB-POST-003", "once")["statutory_due_date"], "2026-11-28")   # moved with the date
        self.assertEqual(self.task(cid, "OB-POST-001", "once")["statutory_due_date"], "2026-07-15")   # completed: frozen
        ch = [h for h in T.task_history(self.con, self.co(cid), self.task(cid, "OB-POST-003", "once")["id"]) if h["action"] == "deadline.changed"]
        self.assertEqual((ch[0]["previous"], ch[0]["new"]), ("2026-12-12", "2026-11-28"))

    def test_legal_rule_change_recalculates_open_tasks_and_records_it(self):
        cid = self.company(inc="2026-06-15", answers=NEW)
        rules = copy.deepcopy(DS.service().rules_list)
        for r in rules:
            if r["deadline_rule_id"] == "DL-INC20A":
                r["offset"] = {"days": 200}      # hypothetical amendment, in memory only
        old, old_v = DS._SERVICE, KB.version
        DS._SERVICE = DS.DeadlineService(rules)
        KB.version = "test-amended"
        try:
            st = self.sync(cid)
            t = self.task(cid, "OB-POST-003", "once")
            self.assertEqual(t["statutory_due_date"], "2027-01-01")
            self.assertEqual(st["legal_changes"], [t["id"]])
            h = [x for x in T.task_history(self.con, self.co(cid), t["id"]) if x["action"] == "deadline.changed"][0]
            self.assertIn("Legal rule update", h["reason"])
            n = D.rows(self.con, "SELECT * FROM notifications WHERE task_id = ? AND notification_type = 'legal_change'", (t["id"],))
            self.assertEqual(len(n), 1)
        finally:
            DS._SERVICE, KB.version = old, old_v


class Management(DBCase):
    def setUp(self):
        super().setUp()
        self.cid = self.company(inc="2026-06-15", answers={**NEW, "D_FIRST_BOARD_MEETING": "no"})
        self.c = self.co(self.cid)
        self.t = self.task(self.cid, "OB-POST-001", "once")

    def test_status_changes_are_recorded(self):
        T.set_status(self.con, KB, self.user, self.c, self.t["id"], "in_progress", "Drafting the agenda")
        T.set_status(self.con, KB, self.user, self.c, self.t["id"], "waiting_for_documents")
        h = [x for x in T.task_history(self.con, self.c, self.t["id"]) if x["action"] == "task.status"]
        self.assertEqual([(x["previous"], x["new"]) for x in reversed(h)], [("Not started", "In progress"), ("In progress", "Waiting for documents")])
        with self.assertRaises(S.ValidationError):
            T.set_status(self.con, KB, self.user, self.c, self.t["id"], "completed")      # completion only via complete()
        with self.assertRaises(S.ValidationError):
            T.set_status(self.con, KB, self.user, self.c, self.t["id"], "overdue")        # overdue is computed, never stored

    def test_overdue_is_computed_and_completed_never_overdue(self):
        cid = self.company(inc="2026-06-15", answers=NEW, name="Two")
        t = self.task(cid, "OB-POST-003", "once")
        self.assertEqual(T.display_status(t, AS_OF), "overdue")
        EV.upload(self.con, self.path, self.user, self.co(cid), t["id"], PDF, "ack.pdf", "filing_acknowledgement", None)
        T.complete(self.con, KB, self.user, self.co(cid), t["id"], {"completed_on": "2026-12-10", "filing_reference": "SRN-TEST-1"})
        t = self.task(cid, "OB-POST-003", "once")
        self.assertEqual(T.display_status(t, dt.date(2030, 1, 1)), "completed")
        self.assertEqual((t["verification_status"], t["completion_source"]), ("self_reported", "user"))

    def test_assignment_and_history(self):
        d = self.con.execute("SELECT id FROM company_directors WHERE company_id = ? LIMIT 1", (self.cid,)).fetchone()[0]
        T.assign(self.con, KB, self.user, self.c, self.t["id"], {"kind": "director", "id": d})
        self.assertEqual(self.task(self.cid, "OB-POST-001", "once")["assigned_director_id"], d)
        with self.assertRaises(S.ValidationError):
            T.assign(self.con, KB, self.user, self.c, self.t["id"], {"kind": "user", "id": "f" * 32})
        h = [x for x in T.task_history(self.con, self.c, self.t["id"]) if x["action"] == "task.assigned"]
        self.assertEqual(h[0]["new"], "Asha")

    def test_evidence_requirement_blocks_completion_until_uploaded(self):
        self.assertEqual(self.t["evidence_policy"], "required")
        with self.assertRaises(S.ValidationError) as cm:
            T.complete(self.con, KB, self.user, self.c, self.t["id"], {"completed_on": "2026-07-10"})
        self.assertIn("minutes", cm.exception.errors["evidence"])
        EV.upload(self.con, self.path, self.user, self.c, self.t["id"], PDF, "other.pdf", "other", None)
        with self.assertRaises(S.ValidationError):
            T.complete(self.con, KB, self.user, self.c, self.t["id"], {"completed_on": "2026-07-10"})
        EV.upload(self.con, self.path, self.user, self.c, self.t["id"], PDF, "minutes.pdf", "board_minutes", "Signed")
        d = T.complete(self.con, KB, self.user, self.c, self.t["id"], {"completed_on": "2026-07-10"})
        self.assertEqual(d["task"]["status"], "completed")
        rec = D.row(self.con, "SELECT * FROM compliance_records WHERE company_id = ? AND legal_obligation_id = 'OB-POST-001'", (self.cid,))
        self.assertEqual(rec["completed_on"], "2026-07-10")

    def test_optional_evidence_policy(self):
        T.set_evidence_policy(self.con, KB, self.user, self.c, self.t["id"], "optional")
        T.complete(self.con, KB, self.user, self.c, self.t["id"], {"completed_on": "2026-07-10"})
        self.assertEqual(self.task(self.cid, "OB-POST-001", "once")["status"], "completed")

    def test_reopen_keeps_history_and_requires_reason(self):
        T.set_evidence_policy(self.con, KB, self.user, self.c, self.t["id"], "optional")
        T.complete(self.con, KB, self.user, self.c, self.t["id"], {"completed_on": "2026-07-10", "filing_reference": "X1"})
        with self.assertRaises(S.ValidationError):
            T.reopen(self.con, KB, self.user, self.c, self.t["id"], "")
        T.reopen(self.con, KB, self.user, self.c, self.t["id"], "Minutes were not signed")
        t = self.task(self.cid, "OB-POST-001", "once")
        self.assertEqual((t["status"], t["statutory_due_date"]), ("in_progress", "2026-07-15"))
        acts = [h["action"] for h in T.task_history(self.con, self.c, t["id"])]
        self.assertIn("task.completed", acts)
        self.assertIn("task.reopened", acts)
        self.assertIsNone(D.row(self.con, "SELECT 1 FROM compliance_records WHERE company_id = ? AND legal_obligation_id = 'OB-POST-001'", (self.cid,)))

    def test_not_applicable_change_closes_open_task_but_keeps_completed(self):
        cid = self.company(answers={"C_MSME_DUES": "yes"}, name="Three")
        rows = {t["period_key"]: t for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-013"}
        self.assertEqual({k: v["statutory_due_date"] for k, v in rows.items()}, {"2026-27-H1": "2026-10-31", "2026-27-H2": "2027-04-30"})
        done = rows["2026-27-H1"]
        EV.upload(self.con, self.path, self.user, self.co(cid), done["id"], PDF, "ack.pdf", "filing_acknowledgement", None)
        T.complete(self.con, KB, self.user, self.co(cid), done["id"], {"completed_on": "2026-10-20"})
        ST.save_answers(self.con, KB, self.user, cid, {"C_MSME_DUES": "no"})
        self.assertEqual(self.status(cid, "OB-ANN-013"), "NOT_APPLICABLE")
        after = {t["period_key"]: t for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-013"}
        self.assertEqual(after["2026-27-H1"]["status"], "completed")
        self.assertEqual(after["2026-27-H2"]["status"], "not_required")
        self.assertTrue(after["2026-27-H2"]["status_reason"])

    def test_information_required_puts_open_tasks_on_hold(self):
        cid = self.company(answers={"C_OTHER_MONEY": "yes"}, name="Four")
        ST.save_answers(self.con, KB, self.user, cid, {"C_OTHER_MONEY": "no"})
        st = self.status(cid, "OB-ANN-012")
        rows = [t for t in self.tasks(cid) if t["legal_obligation_id"] == "OB-ANN-012" and t["task_type"] != "review"]
        if st in ("INFORMATION_REQUIRED", "PROFESSIONAL_REVIEW_REQUIRED"):
            self.assertTrue(all(t["hold_reason"] and t["status"] == "not_started" for t in rows))
            self.assertIsNotNone(self.task(cid, "OB-ANN-012", "review"))
        else:
            self.assertTrue(all(t["status"] == "not_required" for t in rows))

    def test_dashboard_counts_and_progress_method(self):
        d = T.dashboard(self.con, KB, self.user, self.c, AS_OF)
        rows = T.list_tasks(self.con, KB, self.user, self.c, today=AS_OF)
        self.assertEqual(d["counts"]["overdue"], len([r for r in rows if r["display_status"] == "overdue"]))
        self.assertEqual(d["counts"]["completed"], len([r for r in rows if r["status"] == "completed"]))
        self.assertLessEqual(len(d["attention"]), 5)
        self.assertGreater(d["progress"]["relevant"], 0)
        self.assertIn("÷", d["progress"]["method"])


if __name__ == "__main__":
    unittest.main()
