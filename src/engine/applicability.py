"""
Applicability decision-tree engine.

Each obligation carries an ordered decision tree:  [ {if: <expr>, then: <OUTCOME>, ...}, ..., {else: <OUTCOME>} ]
Nodes are evaluated top to bottom; the first node whose condition is TRUE wins.

Three-valued logic: a condition is TRUE, FALSE or UNKNOWN (a needed fact is missing).
If a node's condition is UNKNOWN the engine stops and returns REVIEW_REQUIRED naming the
missing facts. It never guesses.

Expression grammar
    {"fact": name, <op>: value}        op in eq, ne, lt, lte, gt, gte ; value may be {"threshold": TH-ID}
    {"derived": name}                  is_small_company | demat_mandatory | caro_exempt
    {"event": CODE}                    CODE in profile["events"]  (INCORPORATED is implied by incorporation_date)
    {"threshold": TH-ID}               resolves to the version valid on the as-of date
    {"all": [...]}, {"any": [...]}, {"not": expr}

Outcomes: APPLIES | APPLIES_MODIFIED | NOT_APPLICABLE | NOT_TRIGGERED | OUT_OF_SCOPE | REVIEW_REQUIRED
"""
from __future__ import annotations
import datetime as dt
from typing import Any

UNKNOWN = None  # third truth value


class Unknown(Exception):
    pass


def _date(v):
    if v is None or isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(v)


class ThresholdRegistry:
    """Resolves a threshold id to the version in force on a given date."""

    def __init__(self, thresholds: list[dict]):
        self.by_id: dict[str, list[dict]] = {}
        for t in thresholds:
            self.by_id.setdefault(t["threshold_id"], []).append(t)

    def resolve(self, tid: str, on: dt.date) -> dict:
        for t in self.by_id.get(tid, []):
            start = _date(t["valid_from"])
            end = _date(t["valid_to"]) if t["valid_to"] else dt.date.max
            if start <= on <= end:
                if t["verification_status"] == "Needs-Verification":
                    raise Unknown(f"threshold {tid} v{t['version']} is not verified")
                return t
        raise Unknown(f"no version of {tid} in force on {on}")


class Engine:
    def __init__(self, obligations, thresholds):
        self.obligations = obligations
        self.th = ThresholdRegistry(thresholds)

    # ---------------- derived facts ----------------
    def _fact(self, p, name):
        if name not in p or p[name] is None:
            raise Unknown(f"missing fact '{name}'")
        return p[name]

    def is_small_company(self, p, on):
        """s.2(85) read with Rule 2(1)(t). Excluded: holding/subsidiary, s.8 company, special-Act company."""
        if self._fact(p, "entity_type") != "PRIVATE_LIMITED":
            return False
        for excl in ("is_holding_company", "is_subsidiary_company", "is_section8", "is_special_act_company"):
            if self._fact(p, excl):
                return False
        puc = self.th.resolve("TH-SMALL-PUC", on)
        to = self.th.resolve("TH-SMALL-TO", on)
        return (self._fact(p, "paid_up_capital") <= puc["value"]
                and self._fact(p, "turnover_prev_fy") <= to["value"])

    def demat_mandatory(self, p, on):
        """Rule 9B: private companies other than small and government companies."""
        if self._fact(p, "entity_type") != "PRIVATE_LIMITED":
            return False
        if p.get("is_government_company"):
            return False
        return not self.is_small_company(p, on)

    def caro_exempt(self, p, on):
        """CARO 2020 para 1(2)(v): all conditions must hold."""
        if self._fact(p, "entity_type") != "PRIVATE_LIMITED":
            return False
        if self._fact(p, "is_holding_or_subsidiary_of_public"):
            return False
        return (self._fact(p, "paid_up_plus_reserves") <= self.th.resolve("TH-CARO-PUCRES", on)["value"]
                and self._fact(p, "max_bank_borrowings_curr_fy") <= self.th.resolve("TH-CARO-BORR", on)["value"]
                and self._fact(p, "total_revenue_curr_fy") <= self.th.resolve("TH-CARO-REV", on)["value"])

    # ---------------- expression evaluation ----------------
    def _val(self, v, on, used):
        if isinstance(v, dict) and "threshold" in v:
            t = self.th.resolve(v["threshold"], on)
            used.append(f"{t['threshold_id']} v{t['version']} ({t['operator']} {t['value']:,} {t['unit']}; "
                        f"s.{t['section_ref']}; from {t['valid_from']}; {t['verification_status']})")
            return t["value"]
        return v

    def eval(self, e, p, on, used):
        if "all" in e:
            res = [self._safe(x, p, on, used) for x in e["all"]]
            if any(r is False for r in res):
                return False
            if any(r is UNKNOWN for r in res):
                raise Unknown(" & ".join(self._missing))
            return True
        if "any" in e:
            res = [self._safe(x, p, on, used) for x in e["any"]]
            if any(r is True for r in res):
                return True
            if any(r is UNKNOWN for r in res):
                raise Unknown(" & ".join(self._missing))
            return False
        if "not" in e:
            return not self.eval(e["not"], p, on, used)
        if "event" in e:
            if e["event"] == "INCORPORATED" and p.get("incorporation_date"):
                return True
            return e["event"] in p.get("events", [])
        if "derived" in e:
            fn = getattr(self, e["derived"])
            r = fn(p, on)
            used.append(f"derived {e['derived']} = {r}")
            return r
        if "fact" in e:
            name = e["fact"]
            actual = self._fact(p, name)
            for op in ("eq", "ne", "lt", "lte", "gt", "gte"):
                if op in e:
                    target = self._val(e[op], on, used)
                    if name.endswith("_date") or name == "incorporation_date":
                        actual, target = _date(actual), _date(target)
                    return {"eq": actual == target, "ne": actual != target, "lt": actual < target,
                            "lte": actual <= target, "gt": actual > target, "gte": actual >= target}[op]
        raise ValueError(f"bad expression {e}")

    def _safe(self, x, p, on, used):
        try:
            return self.eval(x, p, on, used)
        except Unknown as u:
            self._missing.append(str(u))
            return UNKNOWN

    # ---------------- public API ----------------
    def evaluate(self, obligation, profile, as_of=None):
        on = _date(as_of) or dt.date.today()
        trail, used = [], []
        self._missing = []
        for i, node in enumerate(obligation["decision_tree"]):
            if "else" in node:
                trail.append(f"node {i}: ELSE")
                return self._result(obligation, node["else"], node, trail, used)
            try:
                ok = self.eval(node["if"], profile, on, used)
            except Unknown as u:
                trail.append(f"node {i}: UNKNOWN ({u})")
                return self._result(obligation, "REVIEW_REQUIRED", {"variant": f"Cannot decide: {u}"}, trail, used)
            trail.append(f"node {i}: {'TRUE' if ok else 'FALSE'}")
            if ok:
                return self._result(obligation, node["then"], node, trail, used)
        return self._result(obligation, "NOT_TRIGGERED", {}, trail, used)

    def _result(self, ob, outcome, node, trail, used):
        return {"obligation_id": ob["obligation_id"], "obligation_name": ob["obligation_name"],
                "outcome": outcome, "variant": node.get("variant") or node.get("reason") or "",
                "legal_ref": node.get("ref", ", ".join("s." + s for s in ob["sections"][:3])),
                "trail": trail, "thresholds_used": used, "legal_review_status": ob["legal_review_status"],
                "deadline_rule_ids": ob["deadline_rule_ids"], "source_ids": ob["source_ids"]}

    def evaluate_all(self, profile, as_of=None):
        return [self.evaluate(o, profile, as_of) for o in self.obligations]
