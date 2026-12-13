"""Company profile + questionnaire answers -> Phase 1 engine facts, with provenance for every value.

Rules (see docs/phase2/05_rule_evaluation_methodology.md):
  * Nothing is guessed. An unanswered question, a "Not sure" answer or a missing figure leaves the fact unknown (None).
    The engine then reports the obligation as needing information. It never treats unknown as "No".
  * Financial facts are read from the financial year their name refers to: *_prev_fy = the latest completed financial
    year; *_curr_fy = the financial year containing the assessment date.
  * Companies whose first financial year (s.2(41)) has not closed have no preceding financial year. Prior-year figures
    are then nil. This follows the Phase 1 test profile FRESH and is recorded as an assumption on the assessment.
  * Event window: an event counts if it happened in the current financial year or is planned in the next three months,
    or if the company's own records show it in that period.
"""
from __future__ import annotations

import datetime as dt

from .kb import first_fy_end
from .questionnaire import BY_ID, fy_start


def fy_label(d: dt.date) -> str:
    s = d.year if d.month >= 4 else d.year - 1
    return f"{s}-{(s + 1) % 100:02d}"


def _d(s):
    return dt.date.fromisoformat(s) if s else None


class FactBuilder:
    def __init__(self, company, directors, shareholders, financials, answers, as_of: dt.date, record_events=None):
        self.c, self.as_of = company, as_of
        self.record_events = record_events or []     # Phase 4: effective corporate records (allotments, transfers, resolutions)
        self.dirs = [d for d in directors if d["status"] != "removed"]
        self.active = [d for d in self.dirs if d["status"] == "active"]
        self.sh = [s for s in shareholders if s["status"] == "active"]
        self.fin = {f["financial_year"]: f for f in financials}
        self.ans = answers                           # qid -> {"value", "state"}
        self.facts, self.prov, self.assumptions = {}, {}, []
        self.events, self.unknown_events, self.event_prov = set(), set(), {}
        self.inc = _d(company.get("incorporation_date"))
        self.curr_fy = fy_label(as_of)
        self.prev_fy = fy_label(fy_start(as_of) - dt.timedelta(days=1))
        self.no_preceding_fy = self.inc is None or as_of <= first_fy_end(self.inc)

    # ---------------------------------------------------------------- helpers
    def put(self, name, value, source, note=None, provide=None):
        self.facts[name] = value
        self.prov[name] = {"value": value, "source": source, "note": note, "provide": provide}

    def answer(self, qid):
        a = self.ans.get(qid)
        return (a["value"], a["state"]) if a else (None, None)

    def yn(self, qid):
        v, st = self.answer(qid)
        return True if v == "yes" else False if v == "no" else None

    def from_q(self, fact, qid):
        v, st = self.answer(qid)
        val = self.yn(qid)
        why = None if val is not None else ("answered 'Not sure'" if st == "unknown" else "not answered yet")
        self.put(fact, val, f"question:{qid}", why, {"kind": "question", "id": qid})

    def ownership_complete(self):
        pct = [s["shareholding_percentage"] for s in self.sh]
        if not self.sh or any(p is None for p in pct):
            shares = [s["number_of_shares"] for s in self.sh]
            return False if not self.sh or any(x is None for x in shares) else None   # shares only: completeness unknown
        return abs(sum(pct) - 100.0) <= 0.01

    def fin_val(self, fy, field):
        r = self.fin.get(fy)
        if r is None:
            return None, f"no financial information for FY {fy}"
        if r["data_status"] == "unavailable":
            return None, f"FY {fy} figures marked unavailable"
        v = r.get(field)
        if v is None and r["data_status"] == "no_revenue" and field in ("turnover", "other_income"):
            return 0, None
        return v, (None if v is not None else f"FY {fy}: '{field.replace('_', ' ')}' not entered")

    def prior(self, fact, field, label):
        if self.no_preceding_fy:
            self.put(fact, 0, "derived:no-preceding-fy",
                     "No financial year has closed yet, so prior-year figures are nil (Phase 1 convention, profile FRESH).")
            if "no-preceding-fy" not in [a["id"] for a in self.assumptions]:
                self.assumptions.append({"id": "no-preceding-fy", "text": "Your company's first financial year has not "
                                         "closed yet, so prior-year figures (turnover, profit, net worth, borrowings) "
                                         "are treated as nil. A professional should confirm this for your situation.",
                                         "pending_review": True})
            return
        v, why = self.fin_val(self.prev_fy, field)
        self.put(fact, v, f"financials:{self.prev_fy}:{field}", why,
                 {"kind": "financials", "fy": self.prev_fy, "field": field, "label": label})

    # ---------------------------------------------------------------- events
    def ev(self, code, state, source):
        if state is True:
            self.events.add(code)
            self.unknown_events.discard(code)
            self.event_prov[code] = {"value": True, "source": source}
        elif state is None and code not in self.events:
            self.unknown_events.add(code)
            self.event_prov[code] = {"value": None, "source": source}
        elif code not in self.events and code not in self.unknown_events:
            self.event_prov[code] = {"value": False, "source": source}

    def events_from_question(self, qid, visible_ids):
        q = BY_ID[qid]
        codes = q["feeds"]["events"]
        if qid not in visible_ids:
            for c in codes:
                self.ev(c, False, f"question:{qid} (not asked: not relevant)")
            return
        v, st = self.answer(qid)
        src = f"question:{qid}"
        if v is None or st == "unknown":
            for c in codes:
                self.ev(c, None, src + (" (not sure)" if st == "unknown" else " (not answered)"))
        elif q["type"] == "yes_no_unsure":
            self.ev(codes[0], v == "yes", src)
        elif q["type"] == "choice":
            for c in codes:
                self.ev(c, v == c, src)
        else:
            for c in codes:
                self.ev(c, c in v, src)

    # ---------------------------------------------------------------- build
    def build(self, visible_ids):
        c = self.c
        if c["company_type"] != "PRIVATE_LIMITED":
            raise ValueError("Only Private Limited Companies are supported by the Phase 1 rules.")
        self.put("entity_type", "PRIVATE_LIMITED", "profile:company_type")
        self.put("is_opc", False, "profile:company_type")
        self.put("incorporation_date", c.get("incorporation_date"), "profile:incorporation_date",
                 None if c.get("incorporation_date") else "not incorporated yet")
        if self.inc:
            self.put("first_fy_completed", self.as_of > first_fy_end(self.inc), "derived:s.2(41)",
                     f"first financial year ends {first_fy_end(self.inc).isoformat()}")
        else:
            self.put("first_fy_completed", None, "derived:s.2(41)", "not incorporated yet",
                     {"kind": "profile", "field": "incorporation_date"})

        puc = c.get("paid_up_share_capital")
        if puc is None:
            v, _ = self.fin_val(self.curr_fy, "paid_up_capital")
            puc = v
        self.put("paid_up_capital", puc, "profile:paid_up_share_capital", None if puc is not None else "not entered",
                 {"kind": "profile", "field": "paid_up_share_capital"})
        self.put("has_share_capital", True if (puc or 0) > 0 else None, "derived:paid_up_capital",
                 None if (puc or 0) > 0 else "paid-up capital not entered", {"kind": "profile", "field": "paid_up_share_capital"})

        # structure
        self.from_q("is_holding_company", "A_HOLDING")
        self.from_q("is_subsidiary_company", "A_SUBSIDIARY")
        if self.yn("A_HOLDING") is False and self.yn("A_SUBSIDIARY") is False:
            self.put("is_holding_or_subsidiary_of_public", False, "derived:no-holding-or-subsidiary",
                     "neither a holding nor a subsidiary company")
        else:
            self.from_q("is_holding_or_subsidiary_of_public", "A_PUBLIC_LINK")
        v, st = self.answer("A_SPECIAL_TYPE")
        for fact, opt in (("is_section8", "section8"), ("is_government_company", "government"), ("is_special_act_company", "special_act")):
            val = None if v in (None, "unknown") else (v == opt)
            self.put(fact, val, "question:A_SPECIAL_TYPE", None if val is not None else "not answered / not sure",
                     {"kind": "question", "id": "A_SPECIAL_TYPE"})
        self.from_q("is_dpiit_startup", "A_DPIIT")
        if self.inc:
            self.from_q("ro_address_in_spice", "A_RO_IN_SPICE")
        oc = self.ownership_complete()
        if oc:
            self.put("has_corporate_shareholder", any(s["shareholder_type"] != "individual" for s in self.sh),
                     "records:shareholders", "from your shareholder list (100% recorded)")
        else:
            self.from_q("has_corporate_shareholder", "A_CORP_SHAREHOLDER")
        self.from_q("books_electronic", "E_BOOKS_ELECTRONIC")

        # directors
        if self.active:
            dins = [d for d in self.active if d.get("din")]
            self.put("has_din", True if dins else None, "records:directors",
                     None if dins else "no DIN entered for any director", {"kind": "profile", "field": "directors"})
            self.put("director_count", len(self.active), "records:directors")
            self.put("director_count_after_event", len(self.active), "records:directors", "active directors after any resignation")
            res = [d["is_resident_director"] for d in self.active]
            hr = True if any(r == 1 for r in res) else (False if all(r == 0 for r in res) else None)
            self.put("has_resident_director", hr, "records:directors",
                     None if hr is not None else "residency not entered for every director", {"kind": "profile", "field": "directors"})
        else:
            for f in ("has_din", "director_count", "director_count_after_event", "has_resident_director"):
                self.put(f, None, "records:directors", "no directors added yet", {"kind": "profile", "field": "directors"})

        # financial year facts
        self.prior("turnover_prev_fy", "turnover", "Turnover")
        self.prior("net_worth_prev_fy", "net_worth", "Net worth")
        self.prior("net_profit_prev_fy", "net_profit", "Net profit")
        self.prior("max_bank_borrowings_prev_fy", "max_bank_borrowings", "Highest bank borrowings")
        if self.no_preceding_fy:
            self.prior("public_borrowings", "bank_borrowings", "Bank borrowings")
        else:
            b, wb = self.fin_val(self.prev_fy, "bank_borrowings")
            dp, wd = self.fin_val(self.prev_fy, "deposits")
            val = None if b is None or dp is None else b + dp
            self.put("public_borrowings", val, f"financials:{self.prev_fy}:bank_borrowings+deposits", wb or wd,
                     {"kind": "financials", "fy": self.prev_fy, "field": "bank_borrowings", "label": "Bank borrowings and deposits"})
        cur = self.curr_fy
        r_puc, _ = self.fin_val(cur, "paid_up_capital")
        res_, wres = self.fin_val(cur, "reserves_and_surplus")
        base = r_puc if r_puc is not None else puc
        self.put("paid_up_plus_reserves", None if base is None or res_ is None else base + res_,
                 f"financials:{cur}:paid_up_capital+reserves_and_surplus", wres,
                 {"kind": "financials", "fy": cur, "field": "reserves_and_surplus", "label": "Reserves and surplus"})
        t, wt = self.fin_val(cur, "turnover")
        oi, wo = self.fin_val(cur, "other_income")
        self.put("total_revenue_curr_fy", None if t is None or oi is None else t + oi,
                 f"financials:{cur}:turnover+other_income", wt or wo,
                 {"kind": "financials", "fy": cur, "field": "turnover", "label": "Revenue this year"})
        mb, wm = self.fin_val(cur, "max_bank_borrowings")
        self.put("max_bank_borrowings_curr_fy", mb, f"financials:{cur}:max_bank_borrowings", wm,
                 {"kind": "financials", "fy": cur, "field": "max_bank_borrowings", "label": "Highest bank borrowings"})

        # financial questions
        if self.inc:
            self.from_q("has_outstanding_loans_or_receipts", "C_OTHER_MONEY")
            self.from_q("has_mse_dues_over_45_days", "C_MSME_DUES")
        else:
            self.put("has_outstanding_loans_or_receipts", False, "derived:not-incorporated", "no company yet")
            self.put("has_mse_dues_over_45_days", False, "derived:not-incorporated", "no company yet")

        # events
        if not self.inc:
            self.ev("INCORPORATION_PLANNED", True, "profile:incorporation_date (not incorporated yet)")
        else:
            self.ev("INCORPORATION_PLANNED", False, "profile:incorporation_date")
        for qid, q in BY_ID.items():
            if "events" in q["feeds"] and qid != "D_FIRST_AGM_HELD":
                self.events_from_question(qid, visible_ids)
        if self.inc:
            v, st = self.answer("D_FIRST_AGM_HELD")
            self.ev("FIRST_AGM", True if v == "no" else False if v == "yes" else None,
                    "question:D_FIRST_AGM_HELD" + ("" if v in ("yes", "no") else " (not sure / not answered)"))
        else:
            self.ev("FIRST_AGM", False, "profile:incorporation_date (not incorporated yet)")
        fs = fy_start(self.as_of)
        for d in self.dirs:
            ap, ce = _d(d.get("appointment_date")), _d(d.get("cessation_date"))
            if d["status"] == "active" and ap and self.inc and ap > self.inc and ap >= fs:
                self.ev("DIRECTOR_APPOINTED", True, f"records:director appointed {ap.isoformat()}")
            if d["status"] == "resigned" and ce and ce >= fs:
                self.ev("DIRECTOR_RESIGNED", True, f"records:director resigned {ce.isoformat()}")
        for r in self.record_events:   # same event codes as the questionnaire; the decision trees are unchanged
            self.ev(r["code"], True, r["source"])
        self.facts["events"] = sorted(self.events)
        return self


def build_facts(company, directors, shareholders, financials, answers, as_of, visible_ids, record_events=None):
    return FactBuilder(company, directors, shareholders, financials, answers, as_of, record_events).build(visible_ids)
