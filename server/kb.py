"""Read-only access to the Phase 1 legal knowledge base (src/legal_data.py) - the single source of truth.

Nothing here changes legal content. It adds:
  * a version hash, recorded on every assessment;
  * static dependency analysis of each decision tree (which facts / events / thresholds it reads);
  * presentation helpers (plain-language event names, report categories, founder copy from site/copy.js).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import legal_data as L  # noqa: E402
from engine.applicability import Engine, ThresholdRegistry  # noqa: E402
from engine.deadlines import first_fy_end  # noqa: E402

ENGINE_VERSION = "phase1-applicability-1.0"

# Inputs read inside the engine's derived tests (src/engine/applicability.py). Kept in sync by
# tests/phase2/test_kb.py, which proves each listed fact is actually read.
DERIVED_DEPS = {
    "is_small_company": {"facts": ["entity_type", "is_holding_company", "is_subsidiary_company", "is_section8",
                                   "is_special_act_company", "paid_up_capital", "turnover_prev_fy"],
                         "thresholds": ["TH-SMALL-PUC", "TH-SMALL-TO"], "derived": []},
    "demat_mandatory": {"facts": ["entity_type", "is_government_company"], "thresholds": [], "derived": ["is_small_company"]},
    "caro_exempt": {"facts": ["entity_type", "is_holding_or_subsidiary_of_public", "paid_up_plus_reserves",
                              "max_bank_borrowings_curr_fy", "total_revenue_curr_fy"],
                    "thresholds": ["TH-CARO-PUCRES", "TH-CARO-BORR", "TH-CARO-REV"], "derived": []},
}

# Plain-language names for trigger events (presentation only).
EVENT_LABELS = {
    "INCORPORATION_PLANNED": "you are preparing to incorporate",
    "INCORPORATED": "your company is incorporated",
    "DIRECTOR_APPOINTED": "a new director is appointed",
    "DIRECTOR_RESIGNED": "a director resigns",
    "SBO_DECLARATION_RECEIVED": "someone declares significant control over the company",
    "MEETING_HELD": "a board or shareholder meeting is held",
    "FIRST_AGM": "your first annual general meeting is due",
    "AUDITOR_TERM_ENDING": "your auditor's term ends",
    "RELATED_PARTY_CONTRACT": "the company contracts with a related party",
    "LOAN_OR_INVESTMENT_MADE": "the company gives a loan or guarantee, or makes an investment",
    "RO_CHANGE_SAME_CITY": "the registered office moves within the same city",
    "RO_CHANGE_DIFF_CITY_SAME_ROC": "the registered office moves to another city under the same Registrar",
    "RO_CHANGE_DIFF_ROC_SAME_STATE": "the registered office moves to another Registrar's area in the same state",
    "RO_CHANGE_OTHER_STATE": "the registered office moves to another state",
    "ALLOTMENT_PRIVATE_PLACEMENT": "new shares are issued to investors (private placement)",
    "ALLOTMENT_RIGHTS": "new shares are offered to existing shareholders (rights issue)",
    "ESOP_SCHEME_OR_EXERCISE": "an employee stock option plan is set up or exercised",
    "SHARE_TRANSFER": "shares are transferred",
    "AUTHORISED_CAPITAL_INCREASE": "authorised capital is increased",
    "BOARD_RESOLUTION_179_3": "the board passes a resolution on matters such as borrowing or investing funds",
    "SPECIAL_RESOLUTION": "shareholders pass a special resolution",
    "NAME_CHANGE": "the company changes its name",
    "CONVERSION_PRIVATE_TO_PUBLIC": "the company converts into a public company",
    "AOA_ALTERATION": "the articles of association are changed",
    "AUDITOR_RESIGNED": "the auditor resigns",
    "AUDITOR_VACANCY_OTHER": "the auditor's post falls vacant for another reason",
    "AUDITOR_REMOVAL": "the auditor is removed before the end of the term",
    "MONEY_RECEIVED_NON_EQUITY": "the company receives money other than share capital (loan, advance, convertible note)",
    "MERGER_OR_ACQUISITION": "a merger, amalgamation or acquisition is planned",
    "WINDING_UP_OR_STRIKE_OFF": "the company is wound up or struck off",
    "INSOLVENCY": "insolvency proceedings begin",
    "PUBLIC_ISSUE": "securities are offered to the public",
    "CHARGE_CREATED": "a charge is created on company assets (secured borrowing)",
    "BUYBACK": "the company buys back its shares",
    "CAPITAL_REDUCTION": "share capital is reduced",
    "FOREIGN_INVESTMENT": "the company receives investment from outside India",
}

REPORT_CATEGORIES = ["Incorporation", "Initial compliance", "Annual compliance", "Corporate governance",
                     "Financial compliance", "Event-based compliance"]
# Presentation grouping only (does not change Phase 1 categories).
FINANCIAL = {"OB-ANN-004", "OB-ANN-005", "OB-ANN-006", "OB-ANN-012", "OB-ANN-013", "OB-ANN-014", "OB-ANN-015",
             "OB-GOV-006", "OB-GOV-007", "OB-EVT-016"}
_CAT = {"Incorporation": "Incorporation", "Post-Incorporation": "Initial compliance", "Annual": "Annual compliance",
        "Governance": "Corporate governance", "Event-based": "Event-based compliance", "Out of Scope": "Event-based compliance"}


def report_category(o) -> str:
    return "Financial compliance" if o["obligation_id"] in FINANCIAL else _CAT[o["category"]]


def _load_founder_copy():
    path = os.path.join(ROOT, "site", "copy.js")
    try:
        txt = open(path, encoding="utf-8").read()
        m = re.search(r"window\.FOUNDER_COPY\s*=\s*(\{.*?\n\});", txt, re.S)
        return json.loads(m.group(1)) if m else {}
    except (OSError, ValueError):
        return {}


def _walk(e, acc):
    if isinstance(e, dict):
        if "fact" in e:
            acc["facts"].add(e["fact"])
        if "event" in e:
            acc["events"].add(e["event"])
        if "derived" in e:
            acc["derived"].add(e["derived"])
        for k, v in e.items():
            if isinstance(v, dict) and "threshold" in v:
                acc["thresholds"].add(v["threshold"])
            if k in ("all", "any", "not", "if"):
                _walk(v, acc)
    elif isinstance(e, list):
        for x in e:
            _walk(x, acc)


class KB:
    def __init__(self):
        self.obligations = L.OBLIGATIONS
        self.thresholds = L.THRESHOLDS
        self.sources = {s["source_id"]: s for s in L.SOURCES}
        self.penalties = {p["penalty_id"]: p for p in L.PENALTIES}
        self.rules = {r["rule_id"]: r for r in L.RULES}
        self.deadline_rules = {}
        for d in L.DEADLINE_RULES:
            self.deadline_rules.setdefault(d["deadline_rule_id"], []).append(d)
        self.by_id = {o["obligation_id"]: o for o in self.obligations}
        blob = json.dumps({"o": L.OBLIGATIONS, "t": L.THRESHOLDS, "d": L.DEADLINE_RULES}, sort_keys=True, default=str)
        self.version = hashlib.sha256(blob.encode()).hexdigest()[:16]
        self.copy = _load_founder_copy()
        self.deps = {o["obligation_id"]: self._deps(o) for o in self.obligations}

    def engine(self) -> Engine:
        """A fresh engine per assessment: Engine keeps per-call state and is not thread-safe."""
        return Engine(self.obligations, self.thresholds)

    def threshold_registry(self) -> ThresholdRegistry:
        return ThresholdRegistry(self.thresholds)

    def _deps(self, o):
        acc = {"facts": set(), "events": set(), "derived": set(), "thresholds": set()}
        for n in o["decision_tree"]:
            if "if" in n:
                _walk(n["if"], acc)
        todo = list(acc["derived"])
        while todo:
            d = todo.pop()
            dd = DERIVED_DEPS[d]
            acc["facts"] |= set(dd["facts"])
            acc["thresholds"] |= set(dd["thresholds"])
            for x in dd["derived"]:
                if x not in acc["derived"]:
                    acc["derived"].add(x)
                    todo.append(x)
        if "INCORPORATED" in acc["events"]:
            acc["facts"].add("incorporation_date")
        return {k: sorted(v) for k, v in acc.items()}

    def all_tree_facts(self):
        s = set()
        for d in self.deps.values():
            s |= set(d["facts"])
        return s

    def all_tree_events(self):
        s = set()
        for d in self.deps.values():
            s |= set(d["events"])
        return s

    def title(self, oid):
        return (self.copy.get(oid) or [self.by_id[oid]["obligation_name"]])[0]

    def founder_copy(self, oid):
        o = self.by_id[oid]
        c = self.copy.get(oid)
        return {"title": c[0] if c else o["obligation_name"], "why": c[1] if c else o["plain_summary"],
                "next": c[2] if c else ""}


KB_INSTANCE = None


def get_kb() -> KB:
    global KB_INSTANCE
    if KB_INSTANCE is None:
        KB_INSTANCE = KB()
    return KB_INSTANCE
