"""Phase 4 fixtures: the Phase 3 database fixture plus helpers for governance records."""
from __future__ import annotations

import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "phase3"))

from helpers3 import KB, PDF, PNG, DBCase, LiveServer, UploadClient  # noqa: E402,F401

from server import corporate_events as CE  # noqa: E402,F401
from server import db as D  # noqa: E402,F401
from server import directors as DIR  # noqa: E402,F401
from server import doc_templates as TPL  # noqa: E402,F401
from server import documents as DOC  # noqa: E402,F401
from server import meetings as MT  # noqa: E402,F401
from server import security as S  # noqa: E402,F401
from server import shares as SH  # noqa: E402,F401
from server import store as ST  # noqa: E402,F401
from server import tasks as T  # noqa: E402,F401

TODAY = dt.date.today()


def days(n):
    return (TODAY + dt.timedelta(days=n)).isoformat()


class GovCase(DBCase):
    """A company incorporated this financial year with two directors and a confirmed share register (5,000 + 5,000)."""

    def setUp(self):
        super().setUp()
        inc = days(-200)
        self.cid = self.company(inc=inc, directors=[
            {"full_name": "Asha", "din": "99100001", "appointment_date": inc, "is_resident_director": True},
            {"full_name": "Ravi", "din": "99100002", "appointment_date": inc, "is_resident_director": True}], as_of=TODAY)
        self.c = self.co(self.cid)
        sh = D.rows(self.con, "SELECT id, shareholder_name FROM company_shareholders WHERE company_id = ? ORDER BY shareholder_name", (self.cid,))
        self.asha, self.ravi = sh[0]["id"], sh[1]["id"]
        self.con.execute("UPDATE company_shareholders SET number_of_shares = 5000, holder_category = 'founder' WHERE company_id = ?", (self.cid,))
        SH.confirm_opening(self.con, KB, self.user, self.c, {})

    def holder(self, name, cat="investor"):
        return SH.add_holder(self.con, self.user, self.c, {"shareholder_name": name, "holder_category": cat})

    def allot(self, sid, qty, status="effective", date=None, method="private_placement", **kw):
        return SH.record(self.con, KB, self.user, self.c, {"transaction_type": "allotment", "transaction_date": date or days(-5), "status": status,
                                                           "issue_method": method, "parties": [{"shareholder_id": sid, "role": "allottee", "quantity": qty}], **kw})

    def transfer(self, frm, to, qty, status="effective", date=None):
        return SH.record(self.con, KB, self.user, self.c, {"transaction_type": "transfer", "transaction_date": date or days(-3), "status": status,
                                                           "parties": [{"shareholder_id": frm, "role": "transferor", "quantity": qty},
                                                                       {"shareholder_id": to, "role": "transferee", "quantity": qty}]})

    def held_board_meeting(self, date=None, title="Board meeting"):
        mid = MT.create(self.con, KB, self.user, self.c, {"meeting_type": "board", "title": title, "meeting_date": date or days(-2),
                                                          "agenda": [{"title": "Item one"}, {"title": "Item two"}]})
        det = MT.detail(self.con, KB, self.user, self.c, mid)
        MT.attendance(self.con, KB, self.user, self.c, mid, {"attendees": [{"id": a["id"], "status": "present", "mode": "physical"} for a in det["attendees"]]})
        MT.set_status(self.con, KB, self.user, self.c, mid, "held", {})
        return mid

    def open_tasks(self, oid):
        return [t for t in self.tasks(self.cid) if t["legal_obligation_id"] == oid and t["status"] not in ("completed", "not_required")]

    def history_actions(self):
        return [r["action"] for r in D.rows(self.con, "SELECT action FROM compliance_history WHERE company_id = ?", (self.cid,))]

    def audit_actions(self):
        return [r["action"] for r in D.rows(self.con, "SELECT action FROM audit_log WHERE company_id = ?", (self.cid,))]
