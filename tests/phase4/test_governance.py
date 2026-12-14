"""Phase 4 Part 12: directors, shareholders, meetings and resolutions (service level)."""
from __future__ import annotations

import unittest

from helpers4 import CE, D, DIR, GovCase, KB, MT, S, SH, ST, days


class Directors(GovCase):
    def test_existing_directors_are_reused(self):
        d = DIR.dashboard(self.con, KB, self.user, self.c)
        self.assertEqual(sorted(x["name"] for x in d["directors"]), ["Asha", "Ravi"])
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM company_directors WHERE company_id = ?", (self.cid,))["n"], 2)
        self.assertEqual(d["counts"]["active"], 2)
        self.assertEqual(d["min_directors"], 2)   # from the verified KB threshold TH-MIN-DIR, not hard-coded

    def test_add_director_records_event_and_tasks(self):
        r = DIR.add(self.con, KB, self.user, self.c, {"full_name": "Neha", "din": "99100003", "appointment_date": days(-3), "designation": "Additional Director"})
        self.assertTrue(r["event"]["reassessed"])
        self.assertGreaterEqual(r["event"]["tasks_created"], 1)
        self.assertTrue(self.open_tasks("OB-EVT-001"))                      # DIR-12 for the appointment
        ev = D.row(self.con, "SELECT * FROM director_events WHERE id = ?", (r["event_id"],))
        self.assertEqual((ev["event_type"], ev["status"], ev["director_id"]), ("appointment", "effective", r["director_id"]))
        self.assertEqual([e["type"] for e in CE.listing(self.con, self.c, "director_event", r["event_id"])], ["director_appointed"])

    def test_update_director_details(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][0]["id"]
        p = DIR.update(self.con, KB, self.user, self.c, did, {"email": "asha@example.com", "phone": "+91 98450 00000", "director_category": "promoter",
                                                              "din_status": "pending_verification", "kyc_updated_on": days(-30)})
        self.assertEqual(p["director"]["email"], "asha@example.com")
        self.assertEqual(p["director"]["din_status_label"], "Pending verification")
        with self.assertRaises(S.ValidationError):
            DIR.update(self.con, KB, self.user, self.c, did, {"email": "not-an-email"})
        with self.assertRaises(S.ValidationError):
            DIR.update(self.con, KB, self.user, self.c, did, {"kyc_updated_on": days(5)})

    def test_proposed_appointment_does_not_change_the_board(self):
        r = DIR.add(self.con, KB, self.user, self.c, {"mode": "proposed", "full_name": "Vik", "appointment_date": days(10)})
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM company_directors WHERE company_id = ?", (self.cid,))["n"], 2)
        DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "approve", {})
        with self.assertRaises(S.ValidationError):           # cannot be effective in the future
            DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "effective", {})
        DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "effective", {"effective_date": days(-1)})
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM company_directors WHERE company_id = ? AND status = 'active'", (self.cid,))["n"], 3)
        ev = DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "file", {"filing_reference": "SRN-TEST-1"})
        self.assertEqual(ev["status"], "filed")
        with self.assertRaises(S.ValidationError):
            DIR.advance(self.con, KB, self.user, self.c, r["event_id"], "withdraw", {})

    def test_resignation_preserves_history(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][1]["id"]
        r = DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-5), "effective_date": days(-2), "reason": "Personal", "confirm": True})
        self.assertTrue(r["event"]["reassessed"])
        d = D.row(self.con, "SELECT * FROM company_directors WHERE id = ?", (did,))
        self.assertEqual((d["status"], d["cessation_date"]), ("resigned", days(-2)))   # kept, never deleted
        self.assertTrue(self.open_tasks("OB-EVT-002"))                                   # DIR-12 for the resignation
        p = DIR.profile(self.con, KB, self.user, self.c, did)
        self.assertEqual([h["what"] for h in p["history"]], ["Appointment – recorded in the company profile", "Resignation – Legally effective"])
        with self.assertRaises(S.ValidationError):
            DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-1), "effective_date": days(-1)})

    def test_future_resignation_waits(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][1]["id"]
        r = DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-1), "effective_date": days(20), "confirm": True})
        self.assertIsNone(r["event"])
        self.assertEqual(D.row(self.con, "SELECT status FROM company_directors WHERE id = ?", (did,))["status"], "active")
        with self.assertRaises(S.ValidationError):
            DIR.resign(self.con, KB, self.user, self.c, did, {"submission_date": days(-1), "effective_date": days(20)})   # already pending

    def test_din_verified_needs_evidence(self):
        did = DIR.dashboard(self.con, KB, self.user, self.c)["directors"][0]["id"]
        with self.assertRaises(S.ValidationError) as e:
            DIR.update(self.con, KB, self.user, self.c, did, {"din_status": "verified"})
        self.assertIn("din_status", e.exception.errors)
        from server import evidence as EV
        EV.store(self.con, self.path, self.user["id"], self.c, b"%PDF-1.4\n%%EOF\n", "pdf", "din.pdf", "din_kyc", None,
                 repo_category="director", links=[("director", did)])
        p = DIR.update(self.con, KB, self.user, self.c, did, {"din_status": "verified", "kyc_status": "verified"})
        self.assertEqual(p["director"]["din_status"], "verified")

    def test_kyc_task_shown_from_compliance_rules(self):
        d = DIR.dashboard(self.con, KB, self.user, self.c)
        kyc_rule = [t for t in d["tasks"] if t["key"] == DIR.KYC_OBLIGATION]
        for t in kyc_rule:   # dates only from the task engine; no date where the rule is unverified
            self.assertTrue(t["due_date"] is None or t["authority"] == "authoritative")


class Shareholders(GovCase):
    def reg(self, as_of=None):
        r = SH.register(self.con, self.cid, as_of)
        return {x["name"]: (x["shares"], x["percentage"]) for x in r["rows"]}, r["total_shares"]

    def test_opening_balance_and_percentages(self):
        rows, total = self.reg()
        self.assertEqual(total, 10000)
        self.assertEqual(rows, {"Asha": (5000, 50.0), "Ravi": (5000, 50.0)})
        with self.assertRaises(S.ValidationError):   # only once
            SH.confirm_opening(self.con, KB, self.user, self.c, {})

    def test_add_shareholder_without_shares(self):
        sid = self.holder("Seed Fund")
        self.assertEqual(D.row(self.con, "SELECT number_of_shares FROM company_shareholders WHERE id = ?", (sid,))["number_of_shares"], 0)
        SH.update_holder(self.con, self.user, self.c, sid, {"email": "fund@example.com"})
        self.assertNotIn("Seed Fund", self.reg()[0])

    def test_allotment_proposed_then_effective(self):
        sid = self.holder("Investor")
        tx = self.allot(sid, 2500, status="proposed")
        self.assertEqual(self.reg()[1], 10000)                       # proposed: nothing changes
        SH.transition(self.con, KB, self.user, self.c, tx["id"], "approve", {})
        self.assertEqual(self.reg()[1], 10000)
        SH.transition(self.con, KB, self.user, self.c, tx["id"], "effective", {})
        rows, total = self.reg()
        self.assertEqual(total, 12500)
        self.assertEqual(rows["Investor"], (2500, 20.0))
        self.assertEqual(rows["Asha"], (5000, 40.0))
        cache = D.row(self.con, "SELECT number_of_shares, shareholding_percentage FROM company_shareholders WHERE id = ?", (sid,))
        self.assertEqual((cache["number_of_shares"], cache["shareholding_percentage"]), (2500, 20.0))   # Phase 2 columns kept in step
        with self.assertRaises(S.ValidationError):
            SH.transition(self.con, KB, self.user, self.c, tx["id"], "withdraw", {})

    def test_transfer_and_balance_validation(self):
        sid = self.holder("Buyer")
        self.transfer(self.ravi, sid, 1500)
        rows, total = self.reg()
        self.assertEqual(total, 10000)                                # a transfer never changes the total
        self.assertEqual((rows["Ravi"][0], rows["Buyer"][0]), (3500, 1500))
        with self.assertRaises(S.ValidationError):
            self.transfer(sid, self.asha, 2000)                       # more than the transferor holds
        with self.assertRaises(S.ValidationError):
            self.transfer(self.asha, self.asha, 10)                   # to themselves
        with self.assertRaises(S.ValidationError):                    # transferee quantities must match
            SH.record(self.con, KB, self.user, self.c, {"transaction_type": "transfer", "transaction_date": days(-1), "status": "effective",
                                                        "parties": [{"shareholder_id": self.asha, "role": "transferor", "quantity": 10},
                                                                    {"shareholder_id": sid, "role": "transferee", "quantity": 9}]})

    def test_balance_checked_over_time(self):
        sid = self.holder("Early")
        # a transfer dated before the holder received the shares is refused, even if it would balance today
        self.allot(sid, 100, date=days(-5))
        with self.assertRaises(S.ValidationError):
            self.transfer(sid, self.asha, 100, date=days(-10))
        # a proposed transfer becoming effective later is checked against everything effective by then
        # shares in a pending transfer are reserved: a second transfer of the same shares is refused
        p = self.transfer(sid, self.asha, 100, status="proposed", date=days(-1))
        with self.assertRaises(S.ValidationError) as cm:
            self.transfer(sid, self.ravi, 100, date=days(-2))
        self.assertIn("pending", cm.exception.errors["parties"])
        # and a pending transfer is re-checked against the whole ledger when it takes effect
        SH.transition(self.con, KB, self.user, self.c, p["id"], "cancel", {})
        p2 = self.transfer(sid, self.asha, 100, status="proposed", date=days(-1))
        self.con.execute("UPDATE share_transaction_parties SET quantity = 150 WHERE transaction_id = ?", (p2["id"],))
        with self.assertRaises(S.ValidationError):
            SH.transition(self.con, KB, self.user, self.c, p2["id"], "effective", {})

    def test_ownership_history(self):
        sid = self.holder("Investor")
        self.allot(sid, 2500, date=days(-10))
        self.transfer(self.asha, sid, 500, date=days(-4))
        h = SH.history(self.con, self.cid)
        self.assertEqual([x["total_shares"] for x in h], [10000, 12500, 12500])
        before, _ = self.reg(days(-6))
        self.assertEqual(before["Asha"][0], 5000)
        self.assertEqual(self.reg()[0]["Asha"][0], 4500)
        self.assertEqual({o["name"]: o["shares"] for o in h[1]["ownership"]}, {"Asha": 5000, "Ravi": 5000, "Investor": 2500})

    def test_multiple_share_classes(self):
        pref = SH.save_class(self.con, self.user, self.c, {"class_name": "Series A CCPS", "class_type": "preference", "face_value": 100})
        sid = self.holder("VC")
        self.allot(sid, 300, share_class_id=pref)
        r = SH.register(self.con, self.cid)
        vc = next(x for x in r["rows"] if x["name"] == "VC")
        self.assertEqual(vc["by_class"], {"Series A CCPS": 300})
        self.assertEqual(r["total_shares"], 10300)
        with self.assertRaises(S.ValidationError):   # face value of an issued class cannot change
            SH.save_class(self.con, self.user, self.c, {"class_name": "Series A CCPS", "class_type": "preference", "face_value": 10}, pref)
        with self.assertRaises(S.ValidationError):   # duplicate name
            SH.save_class(self.con, self.user, self.c, {"class_name": "Series A CCPS"})

    def test_no_direct_edits_once_ledger_exists(self):
        with self.assertRaises(S.ValidationError):
            ST.save_shareholder(self.con, KB, self.user, self.cid, {"shareholder_name": "Asha", "number_of_shares": 9999}, self.asha)
        ST.save_shareholder(self.con, KB, self.user, self.cid, {"shareholder_name": "Asha K", "number_of_shares": 5000}, self.asha)   # name only
        self.assertEqual(self.reg()[0]["Asha K"], (5000, 50.0))
        with self.assertRaises(S.ValidationError):
            ST.remove_shareholder(self.con, KB, self.user, self.cid, self.asha)

    def test_inconsistent_records_rejected(self):
        bad = [{"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights", "parties": []},
               {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights",
                "parties": [{"shareholder_id": "f" * 32, "role": "allottee", "quantity": 5}]},
               {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights",
                "parties": [{"shareholder_id": self.asha, "role": "transferee", "quantity": 5}]},
               {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights",
                "parties": [{"shareholder_id": self.asha, "role": "allottee", "quantity": 0}]},
               {"transaction_type": "allotment", "transaction_date": days(-1), "parties": [{"shareholder_id": self.asha, "role": "allottee", "quantity": 5}]},
               {"transaction_type": "correction", "transaction_date": days(-1), "parties": [{"shareholder_id": self.asha, "role": "increase", "quantity": 5}]},
               {"transaction_type": "allotment", "transaction_date": days(5), "status": "effective", "issue_method": "rights",
                "parties": [{"shareholder_id": self.asha, "role": "allottee", "quantity": 5}]}]
        for b in bad:
            with self.assertRaises(S.ValidationError, msg=str(b)):
                SH.record(self.con, KB, self.user, self.c, b)
        self.assertEqual(D.row(self.con, "SELECT COUNT(*) n FROM share_transactions WHERE company_id = ?", (self.cid,))["n"], 1)

    def test_correction_requires_reason_and_is_audited(self):
        with self.assertRaises(S.ValidationError):
            SH.record(self.con, KB, self.user, self.c, {"transaction_type": "correction", "transaction_date": days(-1),
                                                        "parties": [{"shareholder_id": self.ravi, "role": "increase", "quantity": 100}]})
        r = SH.record(self.con, KB, self.user, self.c, {"transaction_type": "correction", "transaction_date": days(-1), "notes": "Typo in the opening register",
                                                        "status": "effective",
                                                        "parties": [{"shareholder_id": self.asha, "role": "decrease", "quantity": 100},
                                                                    {"shareholder_id": self.ravi, "role": "increase", "quantity": 100}]})
        self.assertEqual(self.reg()[0]["Ravi"][0], 5000)                 # an adjustment never takes effect without approval
        with self.assertRaises(S.ValidationError):
            SH.transition(self.con, KB, self.user, self.c, r["id"], "effective", {})
        SH.transition(self.con, KB, self.user, self.c, r["id"], "approve", {})
        SH.transition(self.con, KB, self.user, self.c, r["id"], "effective", {})
        self.assertEqual(self.reg()[0]["Ravi"][0], 5100)
        self.assertIn("corporate.shareholding_corrected", self.history_actions())

    def test_legacy_register_must_be_confirmed_first(self):
        cid = self.company(name="Legacy Co Private Limited")
        c = self.co(cid)
        self.con.execute("UPDATE company_shareholders SET number_of_shares = 10 WHERE company_id = ?", (cid,))
        sid = SH.add_holder(self.con, self.user, c, {"shareholder_name": "New"})
        with self.assertRaises(S.ValidationError):
            SH.record(self.con, KB, self.user, c, {"transaction_type": "allotment", "transaction_date": days(-1), "issue_method": "rights",
                                                   "parties": [{"shareholder_id": sid, "role": "allottee", "quantity": 5}]})
        self.assertFalse(SH.has_ledger(self.con, cid))
        self.assertTrue(SH.dashboard(self.con, KB, self.user, c)["legacy"]["ready"])


class Meetings(GovCase):
    def test_schedule_agenda_attendance(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "Q3 board", "meeting_date": days(10), "start_time": "10:00",
                                                          "end_time": "11:00", "venue": "Office", "mode": "hybrid", "agenda": [{"title": "A"}, {"title": "B"}]})
        d = MT.detail(self.con, KB, self.user, self.c, mid)
        self.assertEqual([a["name"] for a in d["attendees"]], ["Asha", "Ravi"])          # directors added automatically
        self.assertEqual([a["title"] for a in d["agenda"]], ["A", "B"])
        MT.agenda(self.con, KB, self.user, self.c, mid, "add", {"title": "C", "interested_directors": True})
        d = MT.detail(self.con, KB, self.user, self.c, mid)
        ids = [a["id"] for a in d["agenda"]]
        d = MT.agenda(self.con, KB, self.user, self.c, mid, "reorder", {"order": [ids[2], ids[0], ids[1]]})
        self.assertEqual([a["title"] for a in d["agenda"]], ["C", "A", "B"])
        d = MT.agenda(self.con, KB, self.user, self.c, mid, "edit", {"item_id": ids[0], "title": "A (edited)"})
        d = MT.agenda(self.con, KB, self.user, self.c, mid, "delete", {"item_id": ids[1]})
        self.assertEqual([a["title"] for a in d["agenda"]], ["C", "A (edited)"])
        d = MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": d["attendees"][0]["id"], "status": "present", "mode": "video", "joined_at": "10:00", "left_at": "10:50"},
                                                                               {"id": d["attendees"][1]["id"], "status": "leave"}], "add": {"name": "CS Iyer", "designation": "Company Secretary"}})
        self.assertEqual([a["status"] for a in d["attendees"]], ["present", "leave", "not_recorded"])
        with self.assertRaises(S.ValidationError):
            MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": d["attendees"][0]["id"], "status": "present", "joined_at": "11:00", "left_at": "10:00"}]})
        with self.assertRaises(S.ValidationError):   # future meeting cannot be marked held
            MT.set_status(self.con, KB, self.user, self.c, mid, "held", {})
        with self.assertRaises(S.ValidationError):
            MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "x", "meeting_date": days(1), "start_time": "11:00", "end_time": "10:00"})

    def test_quorum_rules(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "Q", "meeting_date": days(-1)})
        d = MT.detail(self.con, KB, self.user, self.c, mid)
        self.assertEqual(d["quorum"]["status"], "not_recorded")
        a = d["attendees"]
        d = MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": a[0]["id"], "status": "present"}, {"id": a[1]["id"], "status": "absent"}]})
        self.assertEqual(d["quorum"]["status"], "manual_review")            # Articles not confirmed
        self.assertEqual((d["quorum"]["required"], d["quorum"]["rule"]["id"]), (2, "GR-QUORUM-BOARD"))
        MT.save_governance(self.con, self.user, self.c, {"articles_board_quorum": "statutory"})
        self.assertEqual(MT.detail(self.con, KB, self.user, self.c, mid)["quorum"]["status"], "not_met")
        d = MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": a[1]["id"], "status": "present", "mode": "video"}]})
        self.assertEqual(d["quorum"]["status"], "met")                       # video participation counts for board meetings
        MT.save_governance(self.con, self.user, self.c, {"articles_board_quorum": "higher", "articles_board_quorum_min": 3})
        self.assertEqual(MT.detail(self.con, KB, self.user, self.c, mid)["quorum"]["status"], "not_met")
        with self.assertRaises(S.ValidationError):
            MT.save_governance(self.con, self.user, self.c, {"articles_board_quorum": "higher"})
        MT.save_governance(self.con, self.user, self.c, {"articles_board_quorum": "statutory"})
        MT.agenda(self.con, KB, self.user, self.c, mid, "add", {"title": "Loan to a director's firm", "interested_directors": True})
        self.assertEqual(MT.detail(self.con, KB, self.user, self.c, mid)["quorum"]["status"], "manual_review")

    def test_member_quorum_counts_only_present_members(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "egm", "title": "EGM", "meeting_date": days(-1)})
        MT.save_governance(self.con, self.user, self.c, {"articles_member_quorum": "statutory"})
        d = MT.detail(self.con, KB, self.user, self.c, mid)
        members = [a for a in d["attendees"] if a["type"] == "member"]
        self.assertEqual(len(members), 2)
        d = MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": members[0]["id"], "status": "present", "mode": "physical"},
                                                                               {"id": members[1]["id"], "status": "present", "mode": "physical"}]})
        self.assertEqual((d["quorum"]["status"], d["quorum"]["rule"]["id"]), ("met", "GR-QUORUM-MEMBERS-PVT"))

    def test_notice_check_is_information_only(self):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": "N", "meeting_date": days(-1)})
        d = MT.set_status(self.con, KB, self.user, self.c, mid, "notice_sent", {"notice_sent_on": days(-4), "notice_method": "email"})
        self.assertEqual((d["notice"]["status"], d["notice"]["days_given"]), ("short", 3))
        self.assertEqual(d["meeting"]["notice_status"], "sent")

    def test_decisions_minutes_and_signed_copy(self):
        mid = self.held_board_meeting()
        d = MT.detail(self.con, KB, self.user, self.c, mid)
        MT.agenda(self.con, KB, self.user, self.c, mid, "outcome", {"item_id": d["agenda"][0]["id"], "discussion": "Discussed", "decision": "Approved",
                                                                     "voting_outcome": "Unanimous", "responsible": "Asha", "follow_up": "Open account"})
        d = MT.minutes(self.con, KB, self.user, self.c, mid, "generate", {})
        m = d["minutes"][0]
        self.assertTrue(m["content"].startswith(MT.DRAFT_HEADER))
        self.assertIn("Decision: Approved", m["content"])
        self.assertIn("[Record whether the quorum was present", m["content"])   # quorum not confirmable -> not asserted
        d = MT.minutes(self.con, KB, self.user, self.c, mid, "save", {"content": "Edited minutes", "change_note": "Typo"})
        self.assertEqual(d["minutes"][0]["version"], 2)
        self.assertTrue(d["minutes"][0]["content"].startswith(MT.DRAFT_HEADER))
        MT.minutes(self.con, KB, self.user, self.c, mid, "submit", {})
        with self.assertRaises(S.ValidationError):
            MT.minutes(self.con, KB, self.user, self.c, mid, "signed", {"document_id": "x"})
        d = MT.minutes(self.con, KB, self.user, self.c, mid, "approve", {})
        self.assertEqual(d["minutes"][0]["status"], "approved")
        from server import evidence as EV
        doc = EV.store(self.con, self.path, self.user["id"], self.c, b"%PDF-1.4\n%%EOF\n", "pdf", "signed.pdf", "board_minutes", None, repo_category="meeting")
        d = MT.minutes(self.con, KB, self.user, self.c, mid, "signed", {"document_id": doc})
        self.assertEqual(d["minutes"][0]["status"], "signed")
        self.assertIn(doc, [x["id"] for x in d["documents"]])
        self.assertEqual(len(d["minutes"]), 2)                                     # versions kept
        with self.assertRaises(S.ValidationError):                                 # reopening needs explicit consent
            MT.minutes(self.con, KB, self.user, self.c, mid, "generate", {})

    def test_resolutions(self):
        mid = self.held_board_meeting()
        with self.assertRaises(S.ValidationError):   # a special resolution is not a board resolution
            MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "change_name", "title": "x"})
        with self.assertRaises(S.ValidationError):   # board resolution at a general meeting
            egm = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "egm", "title": "EGM", "meeting_date": days(-1)})
            MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "general", "title": "x", "meeting_id": egm})
        rid = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "board", "subject": "bank_account", "title": "Open account",
                                                                     "content": "RESOLVED THAT...", "meeting_id": mid})
        MT.update_resolution(self.con, KB, self.user, self.c, rid, {"title": "Open a bank account"})
        MT.resolution_action(self.con, KB, self.user, self.c, rid, "submit", {})
        with self.assertRaises(S.ValidationError):   # meeting resolution carries the meeting date
            MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-1)})
        d = MT.resolution_action(self.con, KB, self.user, self.c, rid, "approve", {"approval_date": days(-2), "votes_for": 2})
        self.assertEqual(d["resolution"]["status"], "approved")
        self.assertEqual(d["tasks"], [])                                     # no filing expected for this subject
        with self.assertRaises(S.ValidationError):
            MT.update_resolution(self.con, KB, self.user, self.c, rid, {"title": "changed"})
        d = MT.resolution_action(self.con, KB, self.user, self.c, rid, "execute", {})
        self.assertEqual(d["resolution"]["status"], "executed")
        r2 = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "circular", "subject": "general", "title": "x"})
        self.assertEqual(MT.resolution_action(self.con, KB, self.user, self.c, r2, "withdraw", {})["resolution"]["status"], "withdrawn")
        r3 = MT.create_resolution(self.con, KB, self.user, self.c, {"resolution_type": "circular", "subject": "general", "title": "y"})
        self.assertEqual(MT.resolution_action(self.con, KB, self.user, self.c, r3, "reject", {})["resolution"]["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
