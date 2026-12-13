"""Applicability questionnaire.

Every question exists because a Phase 1 decision tree reads the fact or event it feeds, or because it records the
company's own compliance status (category D). tests/phase2/test_questionnaire.py proves that every fact and event
referenced by the trees is supplied by the company profile, a question or a documented derivation.

Answer encoding
  yes_no_unsure : "yes" | "no" | "unknown"
  choice        : one option value | "unknown"
  multi         : list of option values (["none"] for none of them) | "unknown"
"Not sure" is always stored as unknown. It is never read as "no".
"""
from __future__ import annotations

import datetime as dt

CATEGORIES = {"A": "Company structure", "B": "Share capital", "C": "Financial information",
              "D": "Corporate activities", "E": "Employment and other information"}

YNU = [("yes", "Yes"), ("no", "No"), ("unknown", "Not sure")]


def fy_start(as_of: dt.date) -> dt.date:
    return dt.date(as_of.year if as_of.month >= 4 else as_of.year - 1, 4, 1)


def _inc(ctx):
    return bool(ctx.get("inc_date"))


def _ans(ctx, qid):
    return ctx["answers"].get(qid)


def _window(ctx):
    d = ctx["fy_start"]
    return f"since {d.day} {d.strftime('%B %Y')}, or planned in the next three months"


QUESTIONS = [
    # ------------------------------------------------------------------ A. Company structure
    {"id": "A_HOLDING", "cat": "A", "type": "yes_no_unsure",
     "text": "Does your company own more than half of another company?",
     "why": "Companies that control another company are not 'small companies', so lighter rules stop applying.",
     "feeds": {"facts": ["is_holding_company"]}},
    {"id": "A_SUBSIDIARY", "cat": "A", "type": "yes_no_unsure",
     "text": "Does another company own more than half of your company?",
     "why": "A subsidiary is never a 'small company', even if its figures are small.",
     "feeds": {"facts": ["is_subsidiary_company"]}},
    {"id": "A_PUBLIC_LINK", "cat": "A", "type": "yes_no_unsure",
     "text": "Is that parent or subsidiary a public company?",
     "why": "Links to a public company change whether the auditor must report under CARO 2020.",
     "show": lambda c: _ans(c, "A_HOLDING") in ("yes", "unknown") or _ans(c, "A_SUBSIDIARY") in ("yes", "unknown"),
     "feeds": {"facts": ["is_holding_or_subsidiary_of_public"]}},
    {"id": "A_SPECIAL_TYPE", "cat": "A", "type": "choice",
     "text": "Is your company any of these?",
     "why": "Non-profit (Section 8), government and special-Act companies follow different rules.",
     "options": [("none", "None of these"), ("section8", "Section 8 (non-profit) company"),
                 ("government", "Government company"), ("special_act", "Formed under a special Act"), ("unknown", "Not sure")],
     "feeds": {"facts": ["is_section8", "is_government_company", "is_special_act_company"]}},
    {"id": "A_CORP_SHAREHOLDER", "cat": "A", "type": "yes_no_unsure",
     "text": "Is any shareholder a company, LLP, fund or trust (not a person)?",
     "why": "Shareholders that are entities trigger extra records about who ultimately controls the company.",
     "show": lambda c: not c.get("ownership_complete"),
     "feeds": {"facts": ["has_corporate_shareholder"]}},
    {"id": "A_RO_IN_SPICE", "cat": "A", "type": "yes_no_unsure",
     "text": "When you incorporated, did you give your office address in the incorporation form (SPICe+)?",
     "why": "If you did, you don't need a separate filing to verify your registered office.",
     "show": _inc, "feeds": {"facts": ["ro_address_in_spice"]}},
    {"id": "A_DPIIT", "cat": "A", "type": "yes_no_unsure",
     "text": "Is your company recognised as a start-up by DPIIT (Startup India)?",
     "why": "Recognised start-ups get some company-law concessions.",
     "feeds": {"facts": ["is_dpiit_startup"]}},
    # ------------------------------------------------------------------ B. Share capital
    {"id": "B_NEW_SHARES", "cat": "B", "type": "multi",
     "text": "Has the company issued, or does it plan to issue, new shares in any of these ways?",
     "why": "Each way of issuing shares has its own approvals and filings.", "window": True, "show": _inc,
     "options": [("ALLOTMENT_PRIVATE_PLACEMENT", "To investors (private placement)"),
                 ("ALLOTMENT_RIGHTS", "To existing shareholders (rights issue)"),
                 ("ESOP_SCHEME_OR_EXERCISE", "Employee stock options (ESOP) set up or exercised"),
                 ("none", "None of these"), ("unknown", "Not sure")],
     "feeds": {"events": ["ALLOTMENT_PRIVATE_PLACEMENT", "ALLOTMENT_RIGHTS", "ESOP_SCHEME_OR_EXERCISE"]}},
    {"id": "B_TRANSFER", "cat": "B", "type": "yes_no_unsure",
     "text": "Has any shareholder transferred shares to someone else?",
     "why": "Transfers need a stamped transfer form and updated records.", "window": True, "show": _inc,
     "feeds": {"events": ["SHARE_TRANSFER"]}},
    {"id": "B_AUTH_CAPITAL", "cat": "B", "type": "yes_no_unsure",
     "text": "Has the company increased its authorised capital (the maximum it may issue)?",
     "why": "An increase must be approved and filed within 30 days.", "window": True, "show": _inc,
     "feeds": {"events": ["AUTHORISED_CAPITAL_INCREASE"]}},
    {"id": "B_REDUCE", "cat": "B", "type": "multi",
     "text": "Is the company buying back shares or reducing its share capital?",
     "why": "These are complex restructurings that need professional help.", "window": True, "show": _inc,
     "options": [("BUYBACK", "Buying back shares"), ("CAPITAL_REDUCTION", "Reducing share capital"),
                 ("none", "Neither"), ("unknown", "Not sure")],
     "feeds": {"events": ["BUYBACK", "CAPITAL_REDUCTION"]}},
    {"id": "B_FOREIGN", "cat": "B", "type": "yes_no_unsure",
     "text": "Has the company received investment from outside India?",
     "why": "Foreign investment has separate reporting under FEMA, which needs professional help.", "window": True,
     "show": _inc, "feeds": {"events": ["FOREIGN_INVESTMENT"]}},
    # ------------------------------------------------------------------ C. Financial information
    {"id": "C_OTHER_MONEY", "cat": "C", "type": "yes_no_unsure",
     "text": "On the last 31 March, did the company owe any money that isn't share capital, such as loans from directors, advances or convertible notes?",
     "why": "Such amounts are reported to the Registrar every year by 30 June.", "show": _inc,
     "feeds": {"facts": ["has_outstanding_loans_or_receipts"]}},
    {"id": "C_MSME_DUES", "cat": "C", "type": "yes_no_unsure",
     "text": "Does the company owe a micro or small supplier money for more than 45 days?",
     "why": "Late payments to small suppliers must be reported twice a year.", "show": _inc,
     "feeds": {"facts": ["has_mse_dues_over_45_days"]}},
    {"id": "C_MONEY_RECEIVED", "cat": "C", "type": "yes_no_unsure",
     "text": "Has the company received, or is it about to receive, a loan, advance or convertible note?",
     "why": "Some kinds of money count as 'deposits', which private companies may not accept.", "window": True,
     "feeds": {"events": ["MONEY_RECEIVED_NON_EQUITY"]}},
    {"id": "C_LOAN_GIVEN", "cat": "C", "type": "yes_no_unsure",
     "text": "Has the company given a loan or guarantee, or invested in another company?",
     "why": "Loans and investments by the company must be recorded in a register.", "window": True, "show": _inc,
     "feeds": {"events": ["LOAN_OR_INVESTMENT_MADE"]}},
    {"id": "C_CHARGE", "cat": "C", "type": "yes_no_unsure",
     "text": "Has the company taken a secured loan, with a charge over its assets?",
     "why": "Charges are registered with the Registrar. This area needs professional help.", "window": True, "show": _inc,
     "feeds": {"events": ["CHARGE_CREATED"]}},
    # ------------------------------------------------------------------ D. Corporate activities
    {"id": "D_FIRST_BOARD_MEETING", "cat": "D", "type": "yes_no_unsure",
     "text": "Has the company held its first board meeting?",
     "why": "This records your progress. It doesn't change which rules apply.", "show": _inc,
     "feeds": {"compliance": [["OB-POST-001", "once"]]}},
    {"id": "D_FIRST_AUDITOR", "cat": "D", "type": "yes_no_unsure",
     "text": "Has the board appointed the company's first auditor?",
     "why": "This records your progress. It doesn't change which rules apply.", "show": _inc,
     "feeds": {"compliance": [["OB-POST-002", "once"]]}},
    {"id": "D_COMMENCEMENT", "cat": "D", "type": "yes_no_unsure",
     "text": "Have you filed the declaration that your business has started (form INC-20A)?",
     "why": "This records your progress. It doesn't change which rules apply.",
     "show": lambda c: _inc(c) and c["inc_date"] >= "2018-11-02",
     "feeds": {"compliance": [["OB-POST-003", "once"]]}},
    {"id": "D_FIRST_AGM_HELD", "cat": "D", "type": "yes_no_unsure",
     "text": "Has the company held its first annual general meeting (AGM)?",
     "why": "Some steps, such as appointing the auditor for five years, happen at the first AGM.", "show": _inc,
     "feeds": {"events": ["FIRST_AGM"], "compliance": [["OB-ANN-002", "first"]]}},
    {"id": "D_AUDITOR_TERM_ENDING", "cat": "D", "type": "yes_no_unsure",
     "text": "Does your auditor's current term end at the next AGM?",
     "why": "A new appointment (or reappointment) is then needed.",
     "show": lambda c: _inc(c) and _ans(c, "D_FIRST_AGM_HELD") == "yes",
     "feeds": {"events": ["AUDITOR_TERM_ENDING"]}},
    {"id": "D_MEETINGS", "cat": "D", "type": "yes_no_unsure",
     "text": "Has the company held any board or shareholder meetings?",
     "why": "Every meeting needs minutes, written within 30 days.", "window": True, "show": _inc,
     "feeds": {"events": ["MEETING_HELD"]}},
    {"id": "D_RO_CHANGE", "cat": "D", "type": "choice",
     "text": "Has the company moved, or is it planning to move, its registered office?",
     "why": "The filings depend on how far the office moves.", "window": True, "show": _inc,
     "options": [("none", "No"), ("RO_CHANGE_SAME_CITY", "Yes, within the same city"),
                 ("RO_CHANGE_DIFF_CITY_SAME_ROC", "Yes, to another city under the same Registrar"),
                 ("RO_CHANGE_DIFF_ROC_SAME_STATE", "Yes, to another Registrar's area in the same state"),
                 ("RO_CHANGE_OTHER_STATE", "Yes, to another state"), ("unknown", "Not sure")],
     "feeds": {"events": ["RO_CHANGE_SAME_CITY", "RO_CHANGE_DIFF_CITY_SAME_ROC", "RO_CHANGE_DIFF_ROC_SAME_STATE",
                          "RO_CHANGE_OTHER_STATE"]}},
    {"id": "D_DIRECTOR_APPOINTED", "cat": "D", "type": "yes_no_unsure",
     "text": "Has a new director been appointed, or will one be soon?",
     "why": "New directors must be reported within 30 days. Directors you add to your profile count too.",
     "window": True, "show": _inc, "feeds": {"events": ["DIRECTOR_APPOINTED"]}},
    {"id": "D_DIRECTOR_RESIGNED", "cat": "D", "type": "yes_no_unsure",
     "text": "Has a director resigned, or is one about to?",
     "why": "Resignations must be reported, and you must keep at least two directors.",
     "window": True, "show": _inc, "feeds": {"events": ["DIRECTOR_RESIGNED"]}},
    {"id": "D_AUDITOR_CHANGE", "cat": "D", "type": "choice",
     "text": "Has anything changed with your auditor?",
     "why": "A vacancy must be filled quickly, and some changes need shareholder approval.", "window": True, "show": _inc,
     "options": [("none", "No change"), ("AUDITOR_RESIGNED", "The auditor resigned"),
                 ("AUDITOR_VACANCY_OTHER", "The post fell vacant for another reason"),
                 ("AUDITOR_REMOVAL", "We want to remove the auditor before the term ends"), ("unknown", "Not sure")],
     "feeds": {"events": ["AUDITOR_RESIGNED", "AUDITOR_VACANCY_OTHER", "AUDITOR_REMOVAL"]}},
    {"id": "D_RESOLUTIONS", "cat": "D", "type": "multi",
     "text": "Have shareholders or the board passed any of these resolutions?",
     "why": "Some resolutions must be filed with the Registrar within 30 days.", "window": True, "show": _inc,
     "options": [("SPECIAL_RESOLUTION", "A special resolution by shareholders"),
                 ("BOARD_RESOLUTION_179_3", "A board resolution on borrowing, investing or approving accounts"),
                 ("NAME_CHANGE", "Changing the company name"), ("AOA_ALTERATION", "Changing the articles (company rulebook)"),
                 ("none", "None of these"), ("unknown", "Not sure")],
     "feeds": {"events": ["SPECIAL_RESOLUTION", "BOARD_RESOLUTION_179_3", "NAME_CHANGE", "AOA_ALTERATION"]}},
    {"id": "D_RELATED_PARTY", "cat": "D", "type": "yes_no_unsure",
     "text": "Has the company signed a contract with a director, a director's relative or a related company?",
     "why": "Related-party contracts need approval and must be recorded.", "window": True, "show": _inc,
     "feeds": {"events": ["RELATED_PARTY_CONTRACT"]}},
    {"id": "D_SBO", "cat": "D", "type": "yes_no_unsure",
     "text": "Has anyone given the company a declaration that they control 10% or more of it?",
     "why": "The company must file such declarations within 30 days.", "window": True, "show": _inc,
     "feeds": {"events": ["SBO_DECLARATION_RECEIVED"]}},
    {"id": "D_MAJOR_EVENTS", "cat": "D", "type": "multi",
     "text": "Is the company going through any of these?",
     "why": "These are outside what we cover. We'll flag them so you can get professional help.", "window": True,
     "show": _inc,
     "options": [("MERGER_OR_ACQUISITION", "A merger, amalgamation or acquisition"),
                 ("WINDING_UP_OR_STRIKE_OFF", "Winding up or strike-off"), ("INSOLVENCY", "Insolvency proceedings"),
                 ("PUBLIC_ISSUE", "Offering securities to the public"),
                 ("CONVERSION_PRIVATE_TO_PUBLIC", "Converting into a public company"),
                 ("none", "None of these"), ("unknown", "Not sure")],
     "feeds": {"events": ["MERGER_OR_ACQUISITION", "WINDING_UP_OR_STRIKE_OFF", "INSOLVENCY", "PUBLIC_ISSUE",
                          "CONVERSION_PRIVATE_TO_PUBLIC"]}},
    # ------------------------------------------------------------------ E. Employment and other information
    {"id": "E_BOOKS_ELECTRONIC", "cat": "E", "type": "yes_no_unsure",
     "text": "Does the company keep its accounts in accounting software?",
     "why": "Electronic books must have an edit log (audit trail) that cannot be switched off.",
     "feeds": {"facts": ["books_electronic"]}},
]
BY_ID = {q["id"]: q for q in QUESTIONS}


def context(company: dict, answers: dict, ownership_complete: bool, as_of: dt.date) -> dict:
    return {"inc_date": company.get("incorporation_date"), "answers": answers,
            "ownership_complete": ownership_complete, "fy_start": fy_start(as_of)}


def visible(ctx) -> list[dict]:
    return [q for q in QUESTIONS if q.get("show", lambda c: True)(ctx)]


def option_values(q):
    if q["type"] == "yes_no_unsure":
        return [v for v, _ in YNU]
    return [v for v, _ in q["options"]]


def validate(q, value):
    """Returns (stored_value, state) or raises ValueError with a message."""
    if q["type"] in ("yes_no_unsure", "choice"):
        if value not in option_values(q):
            raise ValueError("Choose one of the options.")
        return value, ("unknown" if value == "unknown" else "answered")
    if q["type"] == "multi":
        if value == "unknown" or value == ["unknown"]:
            return "unknown", "unknown"
        if not isinstance(value, list) or not value or len(value) > 10:
            raise ValueError("Choose at least one option.")
        allowed = set(option_values(q)) - {"unknown"}
        if any(v not in allowed for v in value) or len(set(value)) != len(value):
            raise ValueError("Unknown option.")
        if "none" in value and len(value) > 1:
            raise ValueError("'None' cannot be combined with other options.")
        return sorted(value), "answered"
    raise ValueError("Unsupported question type.")


def present(q, ctx, answer_row=None):
    """Founder-facing representation (no internal fact names)."""
    out = {"id": q["id"], "category": q["cat"], "category_label": CATEGORIES[q["cat"]], "type": q["type"],
           "text": q["text"], "why": q["why"],
           "window": _window(ctx) if q.get("window") else None,
           "options": [{"value": v, "label": l} for v, l in (YNU if q["type"] == "yes_no_unsure" else q["options"])]}
    if answer_row:
        out.update(answer=answer_row["value"], state=answer_row["state"], answered_at=answer_row["answered_at"])
    else:
        out.update(answer=None, state=None, answered_at=None)
    return out
