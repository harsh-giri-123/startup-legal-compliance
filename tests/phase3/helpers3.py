"""Phase 3 fixtures: a temporary database with companies built through the real store, assessed and synced at a fixed date."""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase2"))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from helpers import ALL_NO, Client, LiveServer, db_user  # noqa: E402,F401

from server import assessment as A  # noqa: E402
from server import db as D  # noqa: E402
from server import store as ST  # noqa: E402
from server import tasks as T  # noqa: E402
from server.kb import get_kb  # noqa: E402

KB = get_kb()
AS_OF = dt.date(2026, 12, 13)


class DBCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "t.db")
        D.migrate(self.path, KB)
        self.con = D.connect(self.path)
        self.user = db_user(self.con, "owner@example.com", "Owner")
        self.org = D.row(self.con, "SELECT organisation_id FROM organisation_members WHERE user_id = ?", (self.user["id"],))["organisation_id"]

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def company(self, inc="2023-04-10", answers=None, directors=None, puc=1_000_000, fins=None, name="Test Co Private Limited",
                as_of=AS_OF, assess=True):
        data = {"company_name": name, "company_type": "PRIVATE_LIMITED", "incorporation_date": inc,
                "paid_up_share_capital": puc, "authorised_share_capital": max(puc, 1_500_000),
                "directors": directors if directors is not None else [
                    {"full_name": "Asha", "din": "99100001", "appointment_date": inc, "is_resident_director": True},
                    {"full_name": "Ravi", "din": "99100002", "appointment_date": inc, "is_resident_director": True}],
                "shareholders": [{"shareholder_name": "Asha", "shareholder_type": "individual", "shareholding_percentage": 50},
                                 {"shareholder_name": "Ravi", "shareholder_type": "individual", "shareholding_percentage": 50}],
                "financials": fins if fins is not None else self.fins(inc)}
        prof = ST.create_company(self.con, KB, self.user, data)
        cid = prof["company"]["id"]
        a = dict(ALL_NO)
        a.update(answers or {})
        ctx_vis = ST.questionnaire(self.con, self.user, cid)
        vis = {q["id"] for q in ctx_vis["questions"]}
        for _ in range(3):
            ST.save_answers(self.con, KB, self.user, cid, {k: v for k, v in a.items() if k in vis})
            vis2 = {q["id"] for q in ST.questionnaire(self.con, self.user, cid)["questions"]}
            if vis2 == vis:
                break
            vis = vis2
        if assess:
            self.assess(cid, as_of)
        return cid

    @staticmethod
    def fins(inc):
        y = int(inc[:4]) if int(inc[5:7]) >= 4 else int(inc[:4]) - 1
        out = []
        for s in range(max(y, 2024), 2027):
            out.append({"financial_year": f"{s}-{(s + 1) % 100:02d}", "data_status": "actual", "turnover": 2_000_000, "other_income": 0,
                        "paid_up_capital": 1_000_000, "reserves_and_surplus": 100_000, "net_worth": 1_100_000, "net_profit": 50_000,
                        "outstanding_borrowings": 0, "bank_borrowings": 0, "max_bank_borrowings": 0, "deposits": 0})
        return out

    def assess(self, cid, as_of=AS_OF, kb=KB):
        with D.transaction(self.con):
            A.ensure_draft(self.con, cid, self.user["id"])
            A.run(self.con, kb, cid, self.user["id"], "questionnaire", "test", as_of=as_of, force=True)
            return T.sync(self.con, kb, cid, self.user["id"], as_of=as_of)

    def sync(self, cid, as_of=AS_OF):
        with D.transaction(self.con):
            return T.sync(self.con, KB, cid, self.user["id"], as_of=as_of)

    def co(self, cid):
        return ST.company_for(self.con, self.user, cid)

    def tasks(self, cid):
        return D.rows(self.con, "SELECT * FROM compliance_tasks WHERE company_id = ?", (cid,))

    def task(self, cid, oid, key=None):
        rows = [t for t in self.tasks(cid) if t["legal_obligation_id"] == oid and (key is None or t["period_key"] == key)]
        return rows[0] if len(rows) == 1 else rows if rows else None

    def status(self, cid, oid):
        a = A.latest_completed(self.con, cid)
        return D.row(self.con, "SELECT applicability_status FROM company_obligations WHERE assessment_id = ? AND legal_obligation_id = ?",
                     (a["id"], oid))["applicability_status"]


class UploadClient(Client):
    def upload(self, path, data: bytes, ctype="application/octet-stream", csrf=True):
        h = {"Content-Type": ctype}
        if csrf and self.csrf:
            h["X-CSRF-Token"] = self.csrf
        r = urllib.request.Request(self.base + path, data=data, method="POST", headers=h)
        try:
            with self.opener.open(r) as resp:
                import json
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            import json
            body = e.read()
            e.close()
            try:
                return e.code, json.loads(body)
            except ValueError:
                return e.code, body


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
