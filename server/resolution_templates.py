"""Resolution templates for guided drafting (docs/phase4/11_decisions_resolutions.md).

A template is a starting point for the wording of a resolution: a title, the fields it needs, the kinds of resolution it
suits and plain-language checks against the company's records. It maps onto an existing resolution subject
(governance_rules.RESOLUTION_SUBJECTS), so approval still raises the same corporate events and compliance tasks.

These templates have NOT been reviewed by a qualified professional. Every draft says so. Filling in a template does not
make a resolution legally valid or sufficient, and nothing here decides which approval the law requires.
Changing the wording of a template means a new VERSION; resolutions keep the template id and version they came from.
"""
from __future__ import annotations

import re

from . import db as D
from . import governance_rules as GR
from . import security as S

VERSION = "1"
REVIEW_STATUS = "not_reviewed"
REVIEW_NOTE = ("Drafted from a standard template that has not been reviewed by a qualified professional. Check the wording with your "
               "Company Secretary or lawyer before it is approved. A completed template is not proof that the resolution is valid or "
               "that it is the right kind of approval.")

CATEGORIES = [("management", "Company management"), ("finance", "Finance and banking"), ("shareholding", "Shareholding"),
              ("governance", "Governance"), ("operations", "Business operations"), ("general", "General")]
CATEGORY_LABEL = dict(CATEGORIES)

# "What would you like to record?" Each kind narrows the resolution types offered.
KINDS = {
    "board": {"label": "Board meeting decision", "types": ["board"], "meeting": "board",
              "help": "Something the directors decided, or will decide, at a board meeting. It becomes a board resolution linked to that meeting."},
    "shareholder": {"label": "Shareholder meeting decision", "types": ["ordinary", "special"], "meeting": "general",
                    "help": "Something the shareholders approve at a general meeting (AGM or EGM). Some matters need a special resolution."},
    "circular": {"label": "Circular resolution", "types": ["circular"], "meeting": None,
                 "help": "A board decision agreed in writing by the directors without holding a meeting. Some matters can't be decided this way."},
    "general": {"label": "General company decision", "types": [], "meeting": None, "decision": True,
                "help": "Record something the founders agreed. Not every decision needs a formal resolution; you can turn it into one later."},
    "custom": {"label": "Custom resolution", "types": ["board", "circular", "ordinary", "special"], "meeting": None,
               "help": "Write your own resolution from a blank page when no template fits."},
}
TYPE_HELP = {"board": "Passed by the directors at a board meeting.",
             "circular": "Passed by the directors in writing, without a meeting.",
             "ordinary": "Passed by the shareholders by a simple majority of votes.",
             "special": "Passed by the shareholders by at least three-quarters of the votes. The law or your Articles say when one is needed."}

FURTHER = ("RESOLVED FURTHER THAT {authorised} be and is hereby authorised to sign such documents, file such forms and do all such acts "
           "and things as may be necessary to give effect to this resolution.")

# Field types: text, textarea, date, number, money, director (an existing director, or a new name), shareholder, select.
# "from" names the record value used to pre-fill a field when one is chosen, so the user isn't asked again.
TEMPLATES = [
    {"id": "director_appointment", "category": "management", "subject": "director_appointment", "types": ["board", "circular", "ordinary"],
     "name": "Appointment of a director", "summary": "Appoint a new director, or regularise an additional director.",
     "title": "Appointment of {person} as {designation}",
     "fields": [{"key": "person", "label": "Who is being appointed?", "type": "director", "required": True},
                {"key": "din", "label": "Their DIN", "type": "text", "from": "din", "help": "Director Identification Number. Leave blank if they don't have one yet."},
                {"key": "designation", "label": "Appointed as", "type": "select", "options": ["Additional Director", "Director", "Managing Director", "Whole-time Director"], "default": "Additional Director"},
                {"key": "effective_date", "label": "Appointed from", "type": "date", "from": "appointment_date", "required": True}],
     "wording": ["RESOLVED THAT pursuant to the applicable provisions of the Companies Act, 2013 and the Articles of Association of the Company, "
                 "{person} (DIN: {din}), who has consented to act, be and is hereby appointed as {designation} of the Company with effect from {effective_date}.",
                 FURTHER],
     "checks": ["incorporated", "person_din"], "next": "Record the appointment under Directors too. That is what creates the DIR-12 filing task."},
    {"id": "director_resignation", "category": "management", "subject": "general", "types": ["board", "circular"],
     "name": "Resignation of a director", "summary": "Note a director's resignation and authorise the follow-up.",
     "title": "Resignation of {person}",
     "fields": [{"key": "person", "label": "Who is resigning?", "type": "director", "required": True, "existing_only": True},
                {"key": "din", "label": "Their DIN", "type": "text", "from": "din"},
                {"key": "letter_date", "label": "Date of the resignation letter", "type": "date"},
                {"key": "effective_date", "label": "Resignation takes effect from", "type": "date", "from": "cessation_date", "required": True}],
     "wording": ["RESOLVED THAT the resignation of {person} (DIN: {din}) from the office of Director of the Company, tendered by letter dated "
                 "{letter_date}, be and is hereby noted with effect from {effective_date}, and the Board places on record its appreciation "
                 "of the services rendered during their tenure.", FURTHER],
     "checks": ["incorporated"], "next": "Record the resignation under Directors. That is what creates the DIR-12 filing task."},
    {"id": "director_responsibilities", "category": "management", "subject": "general", "types": ["board", "circular"],
     "name": "Change in a director's responsibilities", "summary": "Assign or change what a director is responsible for.",
     "title": "Responsibilities of {person}",
     "fields": [{"key": "person", "label": "Which director?", "type": "director", "required": True, "existing_only": True},
                {"key": "responsibilities", "label": "Their responsibilities", "type": "textarea", "required": True, "help": "In plain words, for example \"day-to-day operations and hiring\"."},
                {"key": "effective_date", "label": "From", "type": "date", "required": True}],
     "wording": ["RESOLVED THAT with effect from {effective_date}, {person}, Director of the Company, be and is hereby entrusted with the "
                 "following responsibilities: {responsibilities}."],
     "checks": ["incorporated"]},
    {"id": "authorised_representative", "category": "management", "subject": "general", "types": ["board", "circular"],
     "name": "Authorise a company representative", "summary": "Let someone act or sign for the company for a stated purpose.",
     "title": "Authorisation of {person}",
     "fields": [{"key": "person", "label": "Who is being authorised?", "type": "director", "required": True, "help": "Pick a director or type another person's name."},
                {"key": "designation_text", "label": "Their role", "type": "text", "default": "authorised representative"},
                {"key": "purpose", "label": "What may they do?", "type": "textarea", "required": True, "help": "For example \"sign the lease agreement for the Bengaluru office\"."},
                {"key": "valid_until", "label": "Valid until (optional)", "type": "date"}],
     "wording": ["RESOLVED THAT {person}, {designation_text}, be and is hereby authorised on behalf of the Company to {purpose}{until}."],
     "checks": ["incorporated"]},
    {"id": "bank_account", "category": "finance", "subject": "bank_account", "types": ["board", "circular"],
     "name": "Open a bank account", "summary": "Open a company bank account and name who can operate it.",
     "title": "Opening of a bank account with {bank}",
     "fields": [{"key": "bank", "label": "Bank", "type": "text", "required": True},
                {"key": "branch", "label": "Branch", "type": "text"},
                {"key": "account_type", "label": "Account type", "type": "select", "options": ["current account", "savings account"], "default": "current account"},
                {"key": "signatories", "label": "Who can operate it?", "type": "directors", "required": True, "help": "Directors are listed; you can type other names."},
                {"key": "operation", "label": "How?", "type": "select", "options": ["singly", "jointly", "any two jointly"], "default": "singly"}],
     "wording": ["RESOLVED THAT a {account_type} be opened in the name of the Company with {bank}, {branch} branch (the \"Bank\"), and that the "
                 "Bank be and is hereby authorised to honour cheques, instructions and other instruments signed {operation} by {signatories}.",
                 "RESOLVED FURTHER THAT a copy of this resolution certified by a Director be furnished to the Bank."],
     "checks": ["incorporated", "directors"]},
    {"id": "bank_signatories", "category": "finance", "subject": "bank_account", "types": ["board", "circular"],
     "name": "Change bank signatories", "summary": "Add or replace the people who can operate a bank account.",
     "title": "Change in authorised signatories for the account with {bank}",
     "fields": [{"key": "bank", "label": "Bank", "type": "text", "required": True},
                {"key": "account", "label": "Account (last 4 digits)", "type": "text", "help": "Optional. Don't enter the full account number."},
                {"key": "signatories", "label": "New signatories", "type": "directors", "required": True},
                {"key": "operation", "label": "How?", "type": "select", "options": ["singly", "jointly", "any two jointly"], "default": "singly"},
                {"key": "effective_date", "label": "From", "type": "date", "required": True}],
     "wording": ["RESOLVED THAT with effect from {effective_date}, the account of the Company with {bank}{acct} be operated {operation} by "
                 "{signatories}, in place of the existing authorised signatories, and that the bank be informed accordingly."],
     "checks": ["incorporated", "directors"]},
    {"id": "financial_arrangement", "category": "finance", "subject": "board_179_3", "types": ["board"],
     "name": "Approve borrowing or a financial arrangement", "summary": "Approve a loan, credit facility or similar arrangement.",
     "title": "Approval of {nature} with {counterparty}",
     "fields": [{"key": "nature", "label": "What is it?", "type": "text", "required": True, "default": "a borrowing", "help": "For example \"a working capital loan\"."},
                {"key": "counterparty", "label": "With whom?", "type": "text", "required": True},
                {"key": "amount", "label": "Amount (₹)", "type": "money"},
                {"key": "terms", "label": "Key terms", "type": "textarea", "help": "Interest, tenure, security. Optional."}],
     "wording": ["RESOLVED THAT the consent of the Board be and is hereby accorded to the Company entering into {nature} with {counterparty} "
                 "for an amount not exceeding {amount}{terms_text}.", FURTHER],
     "checks": ["incorporated"], "notice": "Some Board powers can only be exercised at a meeting, not by circulation."},
    {"id": "share_allotment", "category": "shareholding", "subject": "share_allotment", "types": ["board", "circular", "special"],
     "name": "Approve an allotment of shares", "summary": "Allot new shares to investors or other persons.",
     "title": "Allotment of {number} equity shares",
     "fields": [{"key": "allottees", "label": "To whom, and how many each?", "type": "textarea", "required": True, "help": "One line per person, for example \"Seed Fund LLP – 2,000 shares\"."},
                {"key": "number", "label": "Total number of shares", "type": "number", "required": True},
                {"key": "face_value", "label": "Face value per share (₹)", "type": "money", "from_company": "face_value"},
                {"key": "issue_price", "label": "Issue price per share (₹)", "type": "money", "required": True},
                {"key": "effective_date", "label": "Allotment date", "type": "date", "required": True}],
     "wording": ["RESOLVED THAT pursuant to the applicable provisions of the Companies Act, 2013 and the Articles of Association of the Company, "
                 "{number} equity shares of face value {face_value} each be and are hereby allotted at an issue price of {issue_price} per share, "
                 "on {effective_date}, to the following persons: {allottees}.",
                 "RESOLVED FURTHER THAT share certificates be issued to the allottees and {authorised} be authorised to file the return of allotment and do all things necessary to give effect to this resolution."],
     "checks": ["incorporated", "authorised_known"], "next": "Record the allotment under Shareholders. That updates the cap table and creates the filing tasks."},
    {"id": "share_transfer", "category": "shareholding", "subject": "share_transfer", "types": ["board", "circular"],
     "name": "Approve a share transfer", "summary": "Approve and register a transfer of shares between holders.",
     "title": "Transfer of {number} shares from {transferor} to {transferee}",
     "fields": [{"key": "transferor", "label": "From (current shareholder)", "type": "shareholder", "required": True},
                {"key": "transferee", "label": "To", "type": "text", "required": True},
                {"key": "number", "label": "Number of shares", "type": "number", "required": True},
                {"key": "deed_date", "label": "Transfer deed (SH-4) dated", "type": "date"}],
     "wording": ["RESOLVED THAT the transfer of {number} equity shares of the Company from {transferor} to {transferee}, under the instrument of "
                 "transfer dated {deed_date}, be and is hereby approved and registered, and the name of the transferee be entered in the register of members."],
     "checks": ["incorporated", "ledger_started"], "next": "Record the transfer under Shareholders so the cap table changes."},
    {"id": "increase_authorised_capital", "category": "shareholding", "subject": "increase_authorised_capital", "types": ["ordinary", "special"],
     "name": "Increase authorised share capital", "summary": "Raise the maximum share capital the company may issue.",
     "title": "Increase in authorised share capital to {new_capital}",
     "fields": [{"key": "current_capital", "label": "Current authorised capital (₹)", "type": "money", "from_company": "authorised_share_capital", "required": True},
                {"key": "new_capital", "label": "New authorised capital (₹)", "type": "money", "required": True},
                {"key": "face_value", "label": "Face value per share (₹)", "type": "money", "from_company": "face_value"}],
     "wording": ["RESOLVED THAT pursuant to the applicable provisions of the Companies Act, 2013, the authorised share capital of the Company be "
                 "and is hereby increased from {current_capital} to {new_capital}, divided into equity shares of {face_value} each, and that the "
                 "capital clause of the Memorandum of Association be altered accordingly.", FURTHER],
     "checks": ["incorporated", "authorised_known"]},
    {"id": "financial_statements", "category": "governance", "subject": "board_179_3", "types": ["board"],
     "name": "Approve the financial statements", "summary": "The Board approves the year's accounts and the Board's report.",
     "title": "Approval of the financial statements for {financial_year}",
     "fields": [{"key": "financial_year", "label": "Financial year", "type": "text", "required": True, "from_company": "last_fy"},
                {"key": "signatories", "label": "Who signs them?", "type": "directors", "required": True}],
     "wording": ["RESOLVED THAT the audited financial statements of the Company for the financial year {financial_year}, together with the "
                 "auditor's report and the Board's report, be and are hereby approved, and that {signatories} be authorised to sign them on behalf of the Board."],
     "checks": ["incorporated", "directors"], "notice": "Approving accounts is a Board power that is exercised at a meeting."},
    {"id": "auditor_appointment", "category": "governance", "subject": "auditor_appointment", "types": ["board", "ordinary"],
     "name": "Appoint an auditor", "summary": "Appoint the first auditor (Board) or an auditor at the AGM (shareholders).",
     "title": "Appointment of {auditor} as statutory auditor",
     "fields": [{"key": "auditor", "label": "Audit firm", "type": "text", "required": True},
                {"key": "frn", "label": "Firm registration number", "type": "text"},
                {"key": "term", "label": "Term", "type": "text", "required": True, "help": "For example \"until the conclusion of the first annual general meeting\"."},
                {"key": "remuneration", "label": "Remuneration", "type": "text", "default": "as may be mutually agreed"}],
     "wording": ["RESOLVED THAT pursuant to the applicable provisions of the Companies Act, 2013, {auditor}, Chartered Accountants (Firm Registration "
                 "No. {frn}), be and are hereby appointed as the statutory auditors of the Company to hold office {term}, at a remuneration {remuneration}."],
     "checks": ["incorporated"]},
    {"id": "annual_accounts_adoption", "category": "governance", "subject": "general", "types": ["ordinary"],
     "name": "Adopt the accounts at the AGM", "summary": "The shareholders adopt the financial statements at the annual general meeting.",
     "title": "Adoption of the financial statements for {financial_year}",
     "fields": [{"key": "financial_year", "label": "Financial year", "type": "text", "required": True, "from_company": "last_fy"}],
     "wording": ["RESOLVED THAT the audited financial statements of the Company for the financial year {financial_year}, together with the "
                 "reports of the Board of Directors and the auditors thereon, be and are hereby received, considered and adopted."],
     "checks": ["incorporated"]},
    {"id": "significant_agreement", "category": "operations", "subject": "general", "types": ["board", "circular"],
     "name": "Approve a significant agreement", "summary": "Approve an important contract and who signs it.",
     "title": "Approval of the {agreement} with {counterparty}",
     "fields": [{"key": "agreement", "label": "Which agreement?", "type": "text", "required": True, "help": "For example \"services agreement\"."},
                {"key": "counterparty", "label": "With whom?", "type": "text", "required": True},
                {"key": "value", "label": "Value (₹, optional)", "type": "money"},
                {"key": "signatory", "label": "Who signs it?", "type": "director", "required": True}],
     "wording": ["RESOLVED THAT the Company be and is hereby authorised to enter into the {agreement} with {counterparty}{value_text}, on the terms "
                 "placed before the Board, and that {signatory} be authorised to sign and execute it on behalf of the Company."],
     "checks": ["incorporated"], "related": "If the other party is related to a director, use \"Contract with a related party\" instead."},
    {"id": "business_transaction", "category": "operations", "subject": "general", "types": ["board", "circular"],
     "name": "Authorise a business transaction", "summary": "Approve a purchase, sale or other transaction.",
     "title": "Approval of {description}",
     "fields": [{"key": "description", "label": "What is being approved?", "type": "text", "required": True},
                {"key": "value", "label": "Value (₹, optional)", "type": "money"},
                {"key": "authorised", "label": "Who carries it out?", "type": "director", "required": True}],
     "wording": ["RESOLVED THAT the consent of the Board be and is hereby accorded for {description}{value_text}, and that {authorised} be "
                 "authorised to do all acts and sign all documents necessary for it."],
     "checks": ["incorporated"]},
    {"id": "related_party", "category": "operations", "subject": "related_party", "types": ["board", "ordinary"],
     "name": "Contract with a related party", "summary": "Approve a contract with a director, relative or connected company.",
     "title": "Approval of a contract with {party}",
     "fields": [{"key": "party", "label": "Related party", "type": "text", "required": True},
                {"key": "relationship", "label": "How are they related?", "type": "text", "required": True},
                {"key": "nature", "label": "Nature of the contract", "type": "text", "required": True},
                {"key": "value", "label": "Value (₹, optional)", "type": "money"}],
     "wording": ["RESOLVED THAT pursuant to the applicable provisions of the Companies Act, 2013, the consent of the {approver} be and is hereby "
                 "accorded to the Company entering into a contract for {nature} with {party} ({relationship}){value_text}.", FURTHER],
     "checks": ["incorporated"], "notice": "Interested directors usually may not take part. Check the conditions with your Company Secretary."},
    {"id": "custom", "category": "general", "subject": "general", "types": ["board", "circular", "ordinary", "special"],
     "name": "Custom resolution", "summary": "Write your own wording.", "choose_subject": True,
     "title": "{title}",
     "fields": [{"key": "title", "label": "Title", "type": "text", "required": True},
                {"key": "text", "label": "Wording", "type": "textarea", "required": True, "help": "Resolutions usually start with \"RESOLVED THAT …\"."}],
     "wording": ["{text}"], "checks": []},
    {"id": "general_decision", "category": "general", "subject": "general", "types": [], "decision_only": True,
     "name": "General company decision", "summary": "Record a decision. Turn it into a resolution later if one is needed.",
     "title": "{title}", "fields": [], "wording": [], "checks": []},
]
BY_ID = {t["id"]: t for t in TEMPLATES}

CHECKS = {
    "incorporated": ("The company's incorporation date is recorded", "Add the incorporation date in Company profile.", "#company"),
    "directors": ("Directors are recorded", "Add your directors under Directors so they can be picked here.", "#directors"),
    "person_din": ("The person has a DIN on record", "A director needs a DIN before appointment. You can add it later.", None),
    "authorised_known": ("Authorised capital is recorded", "Add the authorised capital in Company profile so it can be filled in.", "#company"),
    "ledger_started": ("The shareholding is recorded", "Set up the shareholding under Shareholders first.", "#shareholders"),
}


def _fy(company):
    import datetime as dt
    t = dt.date.today()
    y = t.year if t.month > 3 else t.year - 1
    return f"{y - 1}-{str(y)[-2:]}"


def context(con, company):
    cid = company["id"]
    from . import meetings as MT
    directors = [{"id": d["id"], "name": d["full_name"], "din": d["din"], "designation": d["designation"], "appointment_date": d["appointment_date"],
                  "cessation_date": d["cessation_date"], "status": d["status"]}
                 for d in D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? AND status != 'removed' ORDER BY full_name", (cid,))]
    holders = [{"id": h["id"], "name": h["shareholder_name"], "shares": h["number_of_shares"]}
               for h in D.rows(con, "SELECT id, shareholder_name, number_of_shares FROM company_shareholders WHERE company_id = ? AND status = 'active' ORDER BY shareholder_name", (cid,))]
    meetings = [{"id": m["id"], "title": m["title"], "type": m["meeting_type"], "date": m["meeting_date"], "status": m["status"], "venue": m["venue"]}
                for m in D.rows(con, "SELECT * FROM meetings WHERE company_id = ? AND status != 'cancelled' ORDER BY meeting_date DESC", (cid,))]
    fv = D.row(con, "SELECT face_value FROM share_classes WHERE company_id = ? AND face_value IS NOT NULL ORDER BY created_at LIMIT 1", (cid,))
    started = bool(D.row(con, "SELECT 1 FROM share_transactions WHERE company_id = ? AND status = 'effective' LIMIT 1", (cid,)))
    return {"company": {"name": company["company_name"], "cin": company["cin"], "office": MT.registered_office(company),
                        "incorporation_date": company["incorporation_date"], "authorised_share_capital": company["authorised_share_capital"],
                        "face_value": fv["face_value"] if fv else None, "last_fy": _fy(company)},
            "directors": directors, "shareholders": holders, "meetings": meetings, "ledger_started": started}


def _check(key, ctx, values):
    label, fix, link = CHECKS[key]
    c = ctx["company"]
    ok = {"incorporated": bool(c["incorporation_date"]),
          "directors": any(d["status"] == "active" for d in ctx["directors"]),
          "person_din": None,
          "authorised_known": c["authorised_share_capital"] is not None,
          "ledger_started": ctx["ledger_started"]}[key]
    if key == "person_din":
        if not values.get("person"):
            return None
        ok = bool(values.get("din"))
    return {"key": key, "ok": ok, "label": label, "fix": None if ok else fix, "link": None if ok else link}


def checks(tpl, ctx, values=None):
    return [c for c in (_check(k, ctx, values or {}) for k in tpl["checks"]) if c]


def _prefill(f, ctx):
    """What the company record already knows becomes the field's default, so the form asks only for what is missing."""
    v = ctx["company"].get(f["from_company"]) if ctx and f.get("from_company") else None
    if v in (None, ""):
        return f
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return {**f, "default": v, "prefilled": "the company record"}


def card(t, ctx=None):
    subj = GR.RESOLUTION_SUBJECTS[t["subject"]]
    return {"id": t["id"], "version": VERSION, "name": t["name"], "summary": t["summary"], "category": t["category"],
            "category_label": CATEGORY_LABEL[t["category"]], "types": t["types"], "decision_only": bool(t.get("decision_only")),
            "type_labels": [GR.RESOLUTION_TYPES[x] for x in t["types"]], "fields": [_prefill(f, ctx) for f in t["fields"]],
            "filing_note": subj.get("note"), "may_create_filing": bool(subj.get("events")) or "special" in t["types"],
            "notice": t.get("notice"), "next": t.get("next"), "related": t.get("related"), "review_status": REVIEW_STATUS,
            "choose_subject": bool(t.get("choose_subject")),
            "checks": checks(t, ctx) if ctx else []}


def catalogue(con, company):
    ctx = context(con, company)
    return {"kinds": KINDS, "type_help": TYPE_HELP, "types": GR.RESOLUTION_TYPES, "categories": CATEGORIES, "review_note": REVIEW_NOTE,
            "subjects": {k: {"label": v["label"], "types": v["types"]} for k, v in GR.RESOLUTION_SUBJECTS.items()},
            "templates": [card(t, ctx) for t in TEMPLATES], "context": ctx}


# ---------------------------------------------------------------- drafting
def _money(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    whole, frac = f"{abs(f):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:              # Indian grouping: 25,00,000
        groups.insert(0, head[-2:])
        head = head[:-2]
    out = ",".join(([head] if head else []) + groups + [tail])
    return f"₹{'-' if f < 0 else ''}{out}" + (f".{frac}" if frac != "00" else "")


def _date(v):
    import datetime as dt
    try:
        return dt.date.fromisoformat(v).strftime("%-d %B %Y")
    except (TypeError, ValueError):
        return None


def _meeting_line(m, rtype):
    if rtype == "circular":
        return "Resolution by circulation of the Board of Directors"
    if not m:
        return ("Proposed resolution of the Board of Directors" if rtype == "board" else "Proposed resolution of the members") + " – meeting not yet linked"
    held = "held" if m["status"] == "held" else "to be held"
    who = "the Board of Directors" if m["type"] == "board" else {"agm": "the annual general meeting of the members", "egm": "the extraordinary general meeting of the members"}[m["type"]]
    return f"Meeting of {who} {held} on {_date(m['date'])}" + (f" at {m['venue']}" if m.get("venue") else "")


def draft(con, company, data):
    """Fills a template from the company's records and the answers given. Returns the title, wording, the identification
    block and every placeholder still open. Writes nothing."""
    e = {}
    tpl = BY_ID.get(data.get("template_id") or "")
    if not tpl or tpl.get("decision_only"):
        raise S.ValidationError({"template_id": "Choose a resolution template."})
    ctx = context(con, company)
    rtype = data.get("resolution_type") or tpl["types"][0]
    if rtype not in tpl["types"]:
        e["resolution_type"] = "This template is used for: " + ", ".join(GR.RESOLUTION_TYPES[t] for t in tpl["types"]) + "."
    meeting = None
    if data.get("meeting_id"):
        meeting = next((m for m in ctx["meetings"] if m["id"] == data["meeting_id"]), None)
        if not meeting:
            e["meeting_id"] = "Choose a meeting of this company."
    subject = tpl["subject"]
    if tpl.get("choose_subject"):     # a custom resolution says what it is about: that decides any filing that follows approval
        want = data.get("subject") or ("other_special" if rtype == "special" else "general")
        if want not in GR.RESOLUTION_SUBJECTS:
            e["subject"] = "Choose what the resolution is about."
        elif rtype and rtype not in GR.RESOLUTION_SUBJECTS[want]["types"]:
            e["subject"] = "This kind of resolution isn't used for that matter. Choose another kind or another matter."
        else:
            subject = want
    raw = data.get("values") if isinstance(data.get("values"), dict) else {}
    dirs = {d["id"]: d for d in ctx["directors"]}
    holders = {h["id"]: h for h in ctx["shareholders"]}
    vals, shown, open_ = {}, {}, []
    for f in tpl["fields"]:
        k, v = f["key"], raw.get(f["key"])
        v = v.strip()[:2000] if isinstance(v, str) else v
        if f["type"] == "director":
            rec = dirs.get(raw.get(k + "_id") or "")
            if f.get("existing_only") and v and not rec:
                rec = next((d for d in ctx["directors"] if d["name"].lower() == str(v).lower()), None)
            if rec:
                v = rec["name"]
                for g in tpl["fields"]:       # pre-fill what the record already knows, unless the user typed something
                    if g.get("from") and not (raw.get(g["key"]) or "").strip() and rec.get(g["from"]):
                        raw[g["key"]] = rec[g["from"]]
            elif f.get("existing_only") and v:
                e[f"values.{k}"] = "Choose one of the company's directors."
        elif f["type"] == "shareholder":
            rec = holders.get(raw.get(k + "_id") or "")
            if rec:
                v = rec["name"]
        elif f["type"] == "directors":
            ids = raw.get(k + "_ids") if isinstance(raw.get(k + "_ids"), list) else []
            names = [dirs[i]["name"] for i in ids if i in dirs]
            extra = [x.strip() for x in re.split(r"[,\n]", v or "") if x.strip()] if isinstance(v, str) else []
            v = ", ".join(names + [x for x in extra if x not in names]) or None
        if (v in (None, "")) and f.get("from_company"):
            v = ctx["company"].get(f["from_company"])
        if (v in (None, "")) and f.get("default"):
            v = f["default"]
        vals[k] = v
    for f in tpl["fields"]:
        k, v = f["key"], vals[f["key"]]
        if v in (None, "") and k in raw and raw[k] not in (None, ""):
            v = vals[k] = raw[k]
        txt = None
        if v not in (None, ""):
            txt = _money(v) if f["type"] == "money" else _date(v) if f["type"] == "date" else str(v)
            if f["type"] == "number":
                try:
                    txt = f"{int(str(v).replace(',', '')):,}"
                except ValueError:
                    e[f"values.{k}"] = "Enter a whole number."
            if txt is None:
                e[f"values.{k}"] = "Enter a valid " + ("date." if f["type"] == "date" else "amount.")
        if txt is None:
            txt = f"[{f['label'].rstrip('?')}]"
            open_.append({"key": k, "label": f["label"], "required": bool(f.get("required"))})
        shown[k] = txt
    approver = "Board" if rtype in ("board", "circular") else "members of the Company"
    extra = {"authorised": "any Director of the Company", "approver": approver,
             "until": f", until {shown['valid_until']}" if vals.get("valid_until") else "",
             "acct": f" (account ending {vals['account']})" if vals.get("account") else "",
             "value_text": f", for a value of {shown['value']}" if vals.get("value") else "",
             "terms_text": f", on the following terms: {vals['terms']}" if vals.get("terms") else ""}
    fill = {**extra, **shown}
    title = re.sub(r"\{(\w+)\}", lambda m: fill.get(m.group(1), m.group(0)), tpl["title"])[:200]
    wording = "\n\n".join(re.sub(r"\{(\w+)\}", lambda m: fill.get(m.group(1), m.group(0)), p) for p in tpl["wording"])
    if rtype in ("ordinary", "special"):
        wording = wording.replace("consent of the Board", "consent of the members")
    if rtype == "special":
        wording = wording.replace("RESOLVED THAT", "RESOLVED THAT, by way of special resolution,", 1)
    c = ctx["company"]
    ident = {"company": c["name"], "cin": c["cin"] or "[CIN]", "office": c["office"] or "[Registered office]",
             "meeting": _meeting_line(meeting, rtype), "type_label": GR.RESOLUTION_TYPES.get(rtype, rtype)}
    return {"template": card(tpl), "template_id": tpl["id"], "template_version": VERSION, "subject": subject, "resolution_type": rtype,
            "meeting_id": meeting["id"] if meeting else None, "title": title, "content": wording, "identification": ident,
            "placeholders": open_, "values": vals, "checks": checks(tpl, ctx, vals), "review_note": REVIEW_NOTE, "errors": e, "ok": not e}
