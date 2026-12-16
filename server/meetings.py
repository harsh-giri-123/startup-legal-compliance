"""Meetings, agenda, attendance, minutes and resolutions (Phase 4, Part 4).

Nothing here decides a legal question on its own: quorum and notice periods come from governance_rules (statutory rules
with sources; "Manual review required" unless the company has confirmed what its Articles say), and the system records
what the company reports (notice prepared / sent, attendance, approval). It never claims a notice was legally served or a
resolution legally filed.
"""
from __future__ import annotations

import datetime as dt

from . import access as AC
from . import corporate_events as CE
from . import db as D
from . import governance_rules as GR
from . import security as S
from . import store as ST
from . import tasks as T

MEETING_STATUS = {"scheduled": "Scheduled", "held": "Held", "cancelled": "Cancelled"}
MODES = {"physical": "In person", "video": "Video conference", "hybrid": "Hybrid"}
ATTENDANCE = {"not_recorded": "Not recorded", "present": "Present", "absent": "Absent", "leave": "Leave of absence", "not_applicable": "Not applicable"}
NOTICE_STATUS = {"not_prepared": "Not prepared", "prepared": "Prepared (not yet sent)", "sent": "Sent (as recorded by you)"}
NOTICE_METHODS = {"email": "Email", "hand": "By hand", "post": "Post / courier", "other": "Other"}
MINUTES_STATUS = {"draft": "Draft", "in_review": "In review", "approved": "Approved", "signed": "Signed copy on file"}
RES_STATUS = {"draft": "Draft", "awaiting_approval": "Awaiting approval", "approved": "Approved", "rejected": "Rejected",
              "withdrawn": "Withdrawn", "executed": "Signed / executed"}
DRAFT_HEADER = "DRAFT – SUBJECT TO REVIEW"
# What a founder sees. The stored status is unchanged; "Awaiting review" is a draft with a review request.
RES_STAGE = {"draft": "Draft", "review": "Awaiting review", "awaiting_approval": "Ready for approval", "approved": "Approved",
             "executed": "Completed", "rejected": "Rejected", "withdrawn": "Withdrawn"}


def res_stage(r):
    return "review" if r["status"] == "draft" and r["review_requested_at"] else r["status"]
TIME_RE = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


def _today():
    return dt.date.today()


def _meeting(con, company, mid):
    m = D.row(con, "SELECT * FROM meetings WHERE id = ? AND company_id = ?", (mid if isinstance(mid, str) else "", company["id"]))
    if not m:
        raise ST.NotFound()
    return m


def _resolution(con, company, rid):
    r = D.row(con, "SELECT * FROM resolutions WHERE id = ? AND company_id = ?", (rid if isinstance(rid, str) else "", company["id"]))
    if not r:
        raise ST.NotFound()
    return r


def _active_directors(con, cid, on=None):
    on = on or _today().isoformat()
    return [d for d in D.rows(con, "SELECT * FROM company_directors WHERE company_id = ? AND status != 'removed' ORDER BY appointment_date, created_at", (cid,))
            if (d["appointment_date"] or "0000") <= on and (d["status"] == "active" or (d["cessation_date"] and d["cessation_date"] > on))]


def governance(con, cid):
    return D.row(con, "SELECT * FROM company_governance WHERE company_id = ?", (cid,)) or {}


def save_governance(con, user, company, data, ip=None):
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = {}
    for k in ("board", "member"):
        f[f"articles_{k}_quorum"] = S.clean_enum(data.get(f"articles_{k}_quorum") or "unknown", f"articles_{k}_quorum", e, ["statutory", "higher", "unknown"])
        f[f"articles_{k}_quorum_min"] = S.clean_int(data.get(f"articles_{k}_quorum_min"), f"articles_{k}_quorum_min", e, min_v=2, max_v=1000) \
            if f[f"articles_{k}_quorum"] == "higher" else None
        if f[f"articles_{k}_quorum"] == "higher" and not f[f"articles_{k}_quorum_min"]:
            e[f"articles_{k}_quorum_min"] = "Enter the number your Articles require."
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        con.execute("INSERT INTO company_governance(company_id, articles_board_quorum, articles_board_quorum_min, articles_member_quorum, "
                    "articles_member_quorum_min, updated_by, updated_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(company_id) DO UPDATE SET "
                    "articles_board_quorum = excluded.articles_board_quorum, articles_board_quorum_min = excluded.articles_board_quorum_min, "
                    "articles_member_quorum = excluded.articles_member_quorum, articles_member_quorum_min = excluded.articles_member_quorum_min, "
                    "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                    (company["id"], f["articles_board_quorum"], f["articles_board_quorum_min"], f["articles_member_quorum"],
                     f["articles_member_quorum_min"], user["id"], D.now()))
        D.audit(con, user["id"], company["id"], "governance.settings", "company", company["id"], f, ip)
    return governance_view(con, company)


def governance_view(con, company):
    g = governance(con, company["id"])
    return {"settings": {k: g.get(k) for k in ("articles_board_quorum", "articles_board_quorum_min", "articles_member_quorum", "articles_member_quorum_min")},
            "quorum_rules": GR.QUORUM_RULES, "notice_rules": {k: GR.NOTICE_RULES[k] for k in ("board", "agm")}}


# ---------------------------------------------------------------- read models
def _mrow(m, names=None):
    return {"id": m["id"], "type": m["meeting_type"], "type_label": GR.MEETING_TYPES[m["meeting_type"]], "title": m["title"], "date": m["meeting_date"],
            "start_time": m["start_time"], "end_time": m["end_time"], "venue": m["venue"], "mode": m["mode"], "mode_label": MODES[m["mode"]],
            "chair_id": m["chair_director_id"], "chair": (names or {}).get(m["chair_director_id"]), "status": m["status"],
            "status_label": MEETING_STATUS[m["status"]], "financial_year": m["financial_year"], "notice_status": m["notice_status"],
            "notice_label": NOTICE_STATUS[m["notice_status"]], "notice_sent_on": m["notice_sent_on"], "notice_method": m["notice_method"],
            "sample": bool(m["is_sample"])}


def _minutes_state(con, mid):
    m = D.row(con, "SELECT version, review_status FROM meeting_minutes WHERE meeting_id = ? ORDER BY version DESC LIMIT 1", (mid,))
    return m


def _rrow(r, meetings=None):
    subj = GR.RESOLUTION_SUBJECTS.get(r["subject"], {})
    return {"id": r["id"], "type": r["resolution_type"], "type_label": GR.RESOLUTION_TYPES[r["resolution_type"]], "subject": r["subject"],
            "subject_label": subj.get("label", r["subject"]), "subject_note": subj.get("note"), "title": r["title"], "content": r["content"],
            "status": r["status"], "status_label": RES_STATUS[r["status"]], "approval_date": r["approval_date"], "votes_for": r["votes_for"],
            "votes_against": r["votes_against"], "votes_abstain": r["votes_abstain"], "reference": r["reference"], "meeting_id": r["meeting_id"],
            "meeting": (meetings or {}).get(r["meeting_id"]), "sample": bool(r["is_sample"]),
            "stage": res_stage(r), "stage_label": RES_STAGE[res_stage(r)], "review_requested_at": r["review_requested_at"],
            "decision_id": r["decision_id"], "template_id": r["template_id"], "template_version": r["template_version"], "created_at": r["created_at"],
            "creates_filing_events": bool(subj.get("events")) or r["resolution_type"] == "special"}


def dashboard(con, kb, user, company):
    cid = company["id"]
    names = {d["id"]: d["full_name"] for d in D.rows(con, "SELECT id, full_name FROM company_directors WHERE company_id = ?", (cid,))}
    ms = D.rows(con, "SELECT * FROM meetings WHERE company_id = ? ORDER BY meeting_date DESC, start_time DESC", (cid,))
    today = _today().isoformat()
    rows = []
    for m in ms:
        r = _mrow(m, names)
        mm = _minutes_state(con, m["id"])
        r["minutes"] = MINUTES_STATUS[mm["review_status"]] if mm else ("Not started" if m["status"] == "held" else None)
        r["minutes_status"] = mm["review_status"] if mm else None
        r["agenda_count"] = D.row(con, "SELECT COUNT(*) AS n FROM meeting_agenda_items WHERE meeting_id = ?", (m["id"],))["n"]
        rows.append(r)
    mtitles = {m["id"]: m["title"] for m in ms}
    res = [_rrow(r, mtitles) for r in D.rows(con, "SELECT * FROM resolutions WHERE company_id = ? ORDER BY COALESCE(approval_date, created_at) DESC", (cid,))]
    upcoming = sorted([r for r in rows if r["status"] == "scheduled" and r["date"] >= today], key=lambda r: (r["date"], r["start_time"] or ""))
    return {"counts": {"upcoming": len(upcoming), "held": sum(1 for r in rows if r["status"] == "held"),
                       "awaiting_minutes": sum(1 for r in rows if r["status"] == "held" and r["minutes_status"] not in ("approved", "signed")),
                       "draft_resolutions": sum(1 for r in res if r["status"] in ("draft", "awaiting_approval"))},
            "upcoming": upcoming, "meetings": rows,
            "overdue_to_close": [r for r in rows if r["status"] == "scheduled" and r["date"] < today],
            "resolutions": res,
            "activity": [e for e in CE.listing(con, company, limit=40) if e["type"] in ("meeting_held", "resolution_approved", "minutes_finalised")][:10],
            "can_manage": AC.can(con, user, company, "governance.manage"), "options": options(con, cid)}


def options(con=None, cid=None):
    out = {"types": GR.MEETING_TYPES, "modes": MODES, "attendance": ATTENDANCE, "notice_methods": NOTICE_METHODS,
           "resolution_types": GR.RESOLUTION_TYPES, "resolution_status": RES_STATUS,
           "subjects": {k: {"label": v["label"], "types": v["types"], "note": v.get("note")} for k, v in GR.RESOLUTION_SUBJECTS.items()}}
    if con:
        out["directors"] = [{"id": d["id"], "name": d["full_name"]} for d in _active_directors(con, cid)]
    return out


def detail(con, kb, user, company, mid):
    m = _meeting(con, company, mid)
    cid = company["id"]
    names = {d["id"]: d["full_name"] for d in D.rows(con, "SELECT id, full_name FROM company_directors WHERE company_id = ?", (cid,))}
    agenda = D.rows(con, "SELECT * FROM meeting_agenda_items WHERE meeting_id = ? ORDER BY position", (mid,))
    att = D.rows(con, "SELECT * FROM meeting_attendees WHERE meeting_id = ? ORDER BY CASE participant_type WHEN 'director' THEN 0 WHEN 'member' THEN 1 ELSE 2 END, name", (mid,))
    q = GR.quorum(m, att, _active_directors(con, cid, m["meeting_date"]), governance(con, cid), agenda)
    minutes = D.rows(con, "SELECT mm.*, u.name AS author FROM meeting_minutes mm LEFT JOIN users u ON u.id = mm.created_by WHERE meeting_id = ? ORDER BY version DESC", (mid,))
    res = [_rrow(r, {mid: m["title"]}) for r in D.rows(con, "SELECT * FROM resolutions WHERE meeting_id = ? ORDER BY created_at", (mid,))]
    from . import documents as DOC
    return {"meeting": _mrow(m, names),
            "agenda": [{k: a[k] for k in ("id", "position", "title", "description", "discussion", "decision", "voting_outcome", "responsible",
                                          "follow_up", "resolution_id")} | {"interested_directors": bool(a["interested_directors"])} for a in agenda],
            "attendees": [{"id": a["id"], "type": a["participant_type"], "name": a["name"], "designation": a["designation"],
                           "status": a["attendance_status"], "status_label": ATTENDANCE[a["attendance_status"]], "mode": a["attendance_mode"],
                           "joined_at": a["joined_at"], "left_at": a["left_at"], "director_id": a["director_id"]} for a in att],
            "quorum": q, "notice": GR.notice_check(m),
            "minutes": [{"id": x["id"], "version": x["version"], "status": x["review_status"], "status_label": MINUTES_STATUS[x["review_status"]],
                         "content": x["content"], "change_note": x["change_note"], "author": x["author"], "created_at": x["created_at"],
                         "approved_at": x["approved_at"], "signed_document_id": x["signed_document_id"]} for x in minutes],
            "resolutions": res, "documents": DOC.for_records(con, company, [("meeting", mid)] + [("resolution", r["id"]) for r in res]),
            "events": CE.listing(con, company, "meeting", mid),
            "can_manage": AC.can(con, user, company, "governance.manage"), "can_approve_minutes": AC.can(con, user, company, "minutes.approve"),
            "options": options(con, cid)}


# ---------------------------------------------------------------- meetings
def _meeting_fields(con, company, data, e, partial=False, current=None):
    f = {}

    def has(k):
        return not partial or k in data
    if has("meeting_type"):
        f["meeting_type"] = S.clean_enum(data.get("meeting_type"), "meeting_type", e, list(GR.MEETING_TYPES), required=True)
    if has("title"):
        f["title"] = S.clean_text(data.get("title"), "title", e, required=True, max_len=150)
    if has("meeting_date"):
        f["meeting_date"] = S.clean_date(data.get("meeting_date"), "meeting_date", e, required=True, not_after=_today() + dt.timedelta(days=730))
        if company["incorporation_date"] and f["meeting_date"] and f["meeting_date"] < company["incorporation_date"]:
            e["meeting_date"] = "Cannot be before the date of incorporation."
    for k in ("start_time", "end_time"):
        if has(k):
            f[k] = S.clean_text(data.get(k), k, e, max_len=5, pattern=TIME_RE, pattern_msg="Use a 24-hour time like 10:30.")
    st, en = f.get("start_time", (current or {}).get("start_time")), f.get("end_time", (current or {}).get("end_time"))
    if st and en and en <= st:
        e["end_time"] = "Must be after the start time."
    if has("venue"):
        f["venue"] = S.clean_text(data.get("venue"), "venue", e, max_len=300)
    if has("mode"):
        f["mode"] = S.clean_enum(data.get("mode") or "physical", "mode", e, list(MODES))
    if has("chair_director_id"):
        ch = data.get("chair_director_id") or None
        if ch and not D.row(con, "SELECT 1 FROM company_directors WHERE id = ? AND company_id = ?", (ch, company["id"])):
            e["chair_director_id"] = "Choose a director."
        f["chair_director_id"] = ch
    if has("financial_year"):
        f["financial_year"] = S.check_fy(data.get("financial_year"), "financial_year", e) if data.get("financial_year") else None
    mtype = f.get("meeting_type") or (current or {}).get("meeting_type")
    if mtype != "agm":
        f.pop("financial_year", None)
    return f


def create(con, kb, user, company, data, ip=None, sample=False):
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = _meeting_fields(con, company, data, e)
    if e:
        raise S.ValidationError(e)
    cid = company["id"]
    with D.transaction(con):
        mid = D.new_id()
        cols = {"id": mid, "company_id": cid, **f, "status": "scheduled", "is_sample": 1 if sample else 0, "created_by": user["id"] if user else None,
                "created_at": D.now(), "updated_at": D.now()}
        con.execute(f"INSERT INTO meetings({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
        if f["meeting_type"] == "board":
            for d in _active_directors(con, cid, f["meeting_date"]):
                _add_attendee(con, mid, "director", d["full_name"], d["designation"], director_id=d["id"])
        else:
            for s in D.rows(con, "SELECT * FROM company_shareholders WHERE company_id = ? AND status = 'active' AND COALESCE(number_of_shares, 0) > 0 "
                                 "ORDER BY shareholder_name", (cid,)):
                _add_attendee(con, mid, "member", s["shareholder_name"], None, shareholder_id=s["id"])
            for d in _active_directors(con, cid, f["meeting_date"]):
                _add_attendee(con, mid, "invitee", d["full_name"], d["designation"], director_id=d["id"])
        for i, item in enumerate((data.get("agenda") or [])[:50]):
            if isinstance(item, dict) and str(item.get("title") or "").strip():
                ae = {}
                t = S.clean_text(item.get("title"), "title", ae, required=True, max_len=200)
                desc = S.clean_text(item.get("description"), "description", ae, max_len=2000, multiline=True)
                if ae:
                    raise S.ValidationError({f"agenda[{i}].{k}": v for k, v in ae.items()})
                _insert_item(con, mid, t, desc)
        T.history(con, cid, None, user["id"] if user else None, "meeting.scheduled", None, f["meeting_date"], f"{f['title']} scheduled", {"meeting": mid})
        CE.process(con, kb, user, company, "meeting_scheduled", "meeting", mid, f["meeting_date"],
                   f"{f['title']} scheduled for {f['meeting_date']}", payload={"type": f["meeting_type"]}, ip=ip, sample=sample)
        if not sample:
            D.audit(con, user["id"], cid, "meeting.created", "meeting", mid, {"type": f["meeting_type"]}, ip)
    return mid


def _add_attendee(con, mid, ptype, name, designation=None, director_id=None, shareholder_id=None):
    aid = D.new_id()
    con.execute("INSERT INTO meeting_attendees(id, meeting_id, participant_type, director_id, shareholder_id, name, designation, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (aid, mid, ptype, director_id, shareholder_id, name, designation, D.now(), D.now()))
    return aid


def _insert_item(con, mid, title, desc, interested=False):
    pos = D.row(con, "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM meeting_agenda_items WHERE meeting_id = ?", (mid,))["p"]
    iid = D.new_id()
    con.execute("INSERT INTO meeting_agenda_items(id, meeting_id, position, title, description, interested_directors, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)", (iid, mid, pos, title, desc, 1 if interested else 0, D.now(), D.now()))
    return iid


def update(con, kb, user, company, mid, data, ip=None):
    AC.require(con, user, company, "governance.manage")
    m = _meeting(con, company, mid)
    if m["status"] == "cancelled":
        raise S.ValidationError({"status": "This meeting was cancelled."})
    e = {}
    f = _meeting_fields(con, company, data, e, partial=True, current=m)
    if m["status"] == "held":
        for k in ("meeting_type", "meeting_date"):
            if k in f and f[k] != m[k]:
                e[k] = "The meeting has been held; its type and date can no longer be changed."
    elif "meeting_type" in f and f["meeting_type"] != m["meeting_type"]:
        e["meeting_type"] = "Create a new meeting to change its type."
    if e:
        raise S.ValidationError(e)
    changed = {k: v for k, v in f.items() if m[k] != v}
    if changed:
        with D.transaction(con):
            con.execute(f"UPDATE meetings SET {', '.join(k + ' = ?' for k in changed)}, updated_at = ? WHERE id = ?", (*changed.values(), D.now(), mid))
            D.audit(con, user["id"], company["id"], "meeting.updated", "meeting", mid, {"fields": sorted(changed)}, ip)
    return detail(con, kb, user, company, mid)


def agenda(con, kb, user, company, mid, action, data, ip=None):
    """add | edit | delete | reorder | outcome"""
    AC.require(con, user, company, "governance.manage")
    m = _meeting(con, company, mid)
    if m["status"] == "cancelled":
        raise S.ValidationError({"status": "This meeting was cancelled."})
    e = {}
    with D.transaction(con):
        if action == "add":
            t = S.clean_text(data.get("title"), "title", e, required=True, max_len=200)
            desc = S.clean_text(data.get("description"), "description", e, max_len=2000, multiline=True)
            intr = S.clean_bool(data.get("interested_directors"), "interested_directors", e)
            if e:
                raise S.ValidationError(e)
            _insert_item(con, mid, t, desc, bool(intr))
        elif action in ("edit", "outcome", "delete"):
            it = D.row(con, "SELECT * FROM meeting_agenda_items WHERE id = ? AND meeting_id = ?", (data.get("item_id") or "", mid))
            if not it:
                raise ST.NotFound()
            if action == "delete":
                if m["status"] == "held" and (it["decision"] or it["resolution_id"]):
                    raise S.ValidationError({"item": "This item has a recorded decision and can't be removed."})
                con.execute("DELETE FROM meeting_agenda_items WHERE id = ?", (it["id"],))
                _renumber(con, mid)
            else:
                f = {}
                keys = ("title", "description", "interested_directors") if action == "edit" else \
                    ("discussion", "decision", "voting_outcome", "responsible", "follow_up", "resolution_id")
                for k in keys:
                    if k not in data:
                        continue
                    if k == "interested_directors":
                        v = S.clean_bool(data.get(k), k, e)
                        f[k] = 1 if v else 0
                    elif k == "resolution_id":
                        rid = data.get(k) or None
                        if rid and not D.row(con, "SELECT 1 FROM resolutions WHERE id = ? AND company_id = ?", (rid, company["id"])):
                            e[k] = "Choose a resolution of this company."
                        f[k] = rid
                    else:
                        f[k] = S.clean_text(data.get(k), k, e, required=k == "title", max_len=200 if k in ("title", "responsible") else 4000,
                                            multiline=k not in ("title", "responsible"))
                if e:
                    raise S.ValidationError(e)
                if f:
                    con.execute(f"UPDATE meeting_agenda_items SET {', '.join(k + ' = ?' for k in f)}, updated_at = ? WHERE id = ?", (*f.values(), D.now(), it["id"]))
        elif action == "reorder":
            order = data.get("order") if isinstance(data.get("order"), list) else []
            ids = [r["id"] for r in D.rows(con, "SELECT id FROM meeting_agenda_items WHERE meeting_id = ?", (mid,))]
            if sorted(order) != sorted(ids):
                raise S.ValidationError({"order": "The agenda changed while you were editing. Reload and try again."})
            for i, iid in enumerate(order, 1):
                con.execute("UPDATE meeting_agenda_items SET position = ?, updated_at = ? WHERE id = ?", (i, D.now(), iid))
        else:
            raise S.ValidationError({"action": "Unknown action."})
        D.audit(con, user["id"], company["id"], f"agenda.{action}", "meeting", mid, None, ip)
    return detail(con, kb, user, company, mid)


def _renumber(con, mid):
    for i, r in enumerate(D.rows(con, "SELECT id FROM meeting_agenda_items WHERE meeting_id = ? ORDER BY position", (mid,)), 1):
        con.execute("UPDATE meeting_agenda_items SET position = ? WHERE id = ?", (i, r["id"]))


def attendance(con, kb, user, company, mid, data, ip=None):
    """data: {"attendees": [{id, status, mode, joined_at, left_at}], "add": {name, designation, type}, "remove": id}"""
    AC.require(con, user, company, "governance.manage")
    m = _meeting(con, company, mid)
    if m["status"] == "cancelled":
        raise S.ValidationError({"status": "This meeting was cancelled."})
    e = {}
    with D.transaction(con):
        existing = {a["id"]: a for a in D.rows(con, "SELECT * FROM meeting_attendees WHERE meeting_id = ?", (mid,))}
        for i, a in enumerate((data.get("attendees") or [])[:300]):
            if not isinstance(a, dict) or a.get("id") not in existing:
                continue
            ae = {}
            st = S.clean_enum(a.get("status") or "not_recorded", "status", ae, list(ATTENDANCE))
            mode = S.clean_enum(a.get("mode"), "mode", ae, ["physical", "video"])
            j = S.clean_text(a.get("joined_at"), "joined_at", ae, max_len=5, pattern=TIME_RE, pattern_msg="Use a 24-hour time like 10:30.")
            lv = S.clean_text(a.get("left_at"), "left_at", ae, max_len=5, pattern=TIME_RE, pattern_msg="Use a 24-hour time like 10:30.")
            if j and lv and lv <= j:
                ae["left_at"] = "Must be after the joining time."
            if st != "present":
                mode, j, lv = None, None, None
            for k, v in ae.items():
                e[f"attendees[{i}].{k}"] = v
            if not ae:
                con.execute("UPDATE meeting_attendees SET attendance_status = ?, attendance_mode = ?, joined_at = ?, left_at = ?, updated_at = ? WHERE id = ?",
                            (st, mode, j, lv, D.now(), a["id"]))
        add = data.get("add") if isinstance(data.get("add"), dict) else None
        if add:
            name = S.clean_text(add.get("name"), "add.name", e, required=True, max_len=120)
            des = S.clean_text(add.get("designation"), "add.designation", e, max_len=120)
            if not e:
                _add_attendee(con, mid, "invitee", name, des)
        rem = data.get("remove")
        if rem:
            a = existing.get(rem)
            if not a or a["participant_type"] != "invitee":
                e["remove"] = "Only invitees can be removed. Mark directors or members as absent instead."
            else:
                con.execute("DELETE FROM meeting_attendees WHERE id = ?", (rem,))
        if e:
            raise S.ValidationError(e)
        D.audit(con, user["id"], company["id"], "meeting.attendance", "meeting", mid, None, ip)
    return detail(con, kb, user, company, mid)


def set_status(con, kb, user, company, mid, action, data, ip=None, sample=False):
    """held | cancel | notice_prepared | notice_sent"""
    AC.require(con, user, company, "governance.manage")
    m = _meeting(con, company, mid)
    e = {}
    with D.transaction(con):
        if action == "held":
            if m["status"] != "scheduled":
                raise S.ValidationError({"status": "Only a scheduled meeting can be marked as held."})
            if m["meeting_date"] > _today().isoformat():
                raise S.ValidationError({"meeting_date": "This meeting is in the future. Change its date if it was held earlier."})
            if not D.row(con, "SELECT 1 FROM meeting_attendees WHERE meeting_id = ? AND attendance_status = 'present'", (mid,)):
                raise S.ValidationError({"attendees": "Record who attended before marking the meeting as held."})
            con.execute("UPDATE meetings SET status = 'held', updated_at = ? WHERE id = ?", (D.now(), mid))
            CE.process(con, kb, user, company, "meeting_held", "meeting", mid, m["meeting_date"], f"{m['title']} held on {m['meeting_date']}",
                       payload={"type": m["meeting_type"]}, ip=ip, sample=sample)
        elif action == "cancel":
            if m["status"] != "scheduled":
                raise S.ValidationError({"status": "Only a scheduled meeting can be cancelled."})
            con.execute("UPDATE meetings SET status = 'cancelled', updated_at = ? WHERE id = ?", (D.now(), mid))
            T.history(con, company["id"], None, user["id"], "meeting.cancelled", "scheduled", "cancelled", f"{m['title']} cancelled", {"meeting": mid})
            why = S.clean_text(data.get("reason"), "reason", {}, max_len=300)
            sched = CE.event_for(con, company["id"], "meeting", mid, "meeting_scheduled", CE.ACTIVE)
            CE.process(con, kb, user, company, "meeting_cancelled", "meeting", mid, _today().isoformat(),
                       f"{m['title']} ({m['meeting_date']}) cancelled" + (f": {why}" if why else ""), ip=ip, sample=bool(m["is_sample"]),
                       links=[("corporate_event", sched["id"], "cancels", CE.ref_of(sched["ref_no"]))] if sched else ())
            if sched:
                CE.cancel_for_record(con, user, company, "meeting", mid, "Meeting cancelled in the Meetings module", "meeting_scheduled", ip)
        elif action == "notice_prepared":
            con.execute("UPDATE meetings SET notice_status = CASE WHEN notice_status = 'sent' THEN 'sent' ELSE 'prepared' END, updated_at = ? WHERE id = ?",
                        (D.now(), mid))
        elif action == "notice_sent":
            on = S.clean_date(data.get("notice_sent_on"), "notice_sent_on", e, required=True, not_after=_today())
            method = S.clean_enum(data.get("notice_method"), "notice_method", e, list(NOTICE_METHODS), required=True)
            if on and on > m["meeting_date"]:
                e["notice_sent_on"] = "Cannot be after the meeting date."
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE meetings SET notice_status = 'sent', notice_sent_on = ?, notice_method = ?, updated_at = ? WHERE id = ?",
                        (on, method, D.now(), mid))
            T.history(con, company["id"], None, user["id"] if user else None, "meeting.notice_sent", None, on,
                      f"Notice for {m['title']} recorded as sent ({NOTICE_METHODS[method]}) – as reported by you", {"meeting": mid})
        else:
            raise S.ValidationError({"action": "Unknown action."})
        if not sample:
            D.audit(con, user["id"], company["id"], f"meeting.{action}", "meeting", mid, None, ip)
    return detail(con, kb, user, company, mid)


# ---------------------------------------------------------------- minutes
def registered_office(c):
    parts = [c["registered_address"], c["registered_city"], c["registered_state"], c["pin_code"]]
    return ", ".join(p for p in parts if p) or None


def draft_minutes_text(con, company, mid):
    m = _meeting(con, company, mid)
    c = company
    agenda = D.rows(con, "SELECT * FROM meeting_agenda_items WHERE meeting_id = ? ORDER BY position", (mid,))
    att = D.rows(con, "SELECT * FROM meeting_attendees WHERE meeting_id = ? ORDER BY name", (mid,))
    chair = D.row(con, "SELECT full_name FROM company_directors WHERE id = ?", (m["chair_director_id"],)) if m["chair_director_id"] else None
    q = GR.quorum(m, att, _active_directors(con, c["id"], m["meeting_date"]), governance(con, c["id"]), agenda)
    rs = {r["id"]: r for r in D.rows(con, "SELECT * FROM resolutions WHERE meeting_id = ? OR id IN (SELECT resolution_id FROM meeting_agenda_items WHERE meeting_id = ?)",
                                     (mid, mid))}

    def who(status, types):
        return [f"{a['name']}{', ' + a['designation'] if a['designation'] else ''}{' (by video conference)' if a['attendance_mode'] == 'video' else ''}"
                for a in att if a["attendance_status"] == status and a["participant_type"] in types]
    L = [DRAFT_HEADER, "", c["company_name"].upper()]
    if c["cin"]:
        L.append(f"CIN: {c['cin']}")
    addr = registered_office(c)
    if addr:
        L.append(f"Registered office: {addr}")
    when = m["meeting_date"] + (f", {m['start_time']}" + (f" to {m['end_time']}" if m["end_time"] else "") if m["start_time"] else "")
    L += ["", f"MINUTES OF THE {GR.MEETING_TYPES[m['meeting_type']].upper()}: {m['title']}", f"Held on {when}",
          f"Venue / mode: {m['venue'] or '[venue]'} ({MODES[m['mode']]})", ""]
    main = ("director",) if m["meeting_type"] == "board" else ("member",)
    L.append("PRESENT")
    L += [f"  {x}" for x in who("present", main)] or ["  [to be completed]"]
    inv = who("present", ("invitee",) if m["meeting_type"] == "board" else ("invitee", "director"))
    if inv:
        L += ["", "IN ATTENDANCE"] + [f"  {x}" for x in inv]
    lv = who("leave", ("director", "member"))
    if lv:
        L += ["", "LEAVE OF ABSENCE"] + [f"  {x}" for x in lv]
    L += ["", "CHAIRPERSON", f"  {chair['full_name'] if chair else '[to be completed]'} chaired the meeting.", "", "QUORUM"]
    if q["status"] == "met":
        L.append(f"  The quorum required ({q['required']}) was present ({q['present']} present). [Confirm before approval]")
    else:
        L.append("  [Record whether the quorum was present – this system could not confirm it: "
                 + ("; ".join(q.get("reasons") or ["quorum not met on the attendance recorded"])) + "]")
    for i, a in enumerate(agenda, 1):
        L += ["", f"ITEM {i}: {a['title'].upper()}"]
        if a["description"]:
            L.append(f"  {a['description']}")
        if a["discussion"]:
            L.append(f"  Discussion: {a['discussion']}")
        r = rs.get(a["resolution_id"])
        if r and r["content"]:
            L += ["  The following resolution was passed:", f"  {r['content']}"]
        if a["decision"]:
            L.append(f"  Decision: {a['decision']}")
        if a["voting_outcome"]:
            L.append(f"  Voting: {a['voting_outcome']}")
        if a["responsible"] or a["follow_up"]:
            L.append(f"  Action: {a['follow_up'] or ''}{' – ' + a['responsible'] if a['responsible'] else ''}")
        if not (a["discussion"] or a["decision"] or (r and r["content"])):
            L.append("  [Record the discussion and decision]")
    L += ["", "There being no other business, the meeting concluded" + (f" at {m['end_time']}." if m["end_time"] else "."), "",
          "Chairperson: ____________________", "Date of signing: ____________________", "Place: ____________________"]
    return "\n".join(L)


def minutes(con, kb, user, company, mid, action, data, ip=None, sample=False):
    """generate | save | submit | approve | signed"""
    m = _meeting(con, company, mid)
    perm = "minutes.approve" if action == "approve" else "governance.manage"
    AC.require(con, user, company, perm)
    cur = D.row(con, "SELECT * FROM meeting_minutes WHERE meeting_id = ? ORDER BY version DESC LIMIT 1", (mid,))
    e = {}
    uid = user["id"] if user else None
    with D.transaction(con):
        if action in ("generate", "save"):
            if m["status"] != "held":
                raise S.ValidationError({"status": "Mark the meeting as held before preparing minutes."})
            if cur and cur["review_status"] in ("approved", "signed") and not data.get("reopen"):
                raise S.ValidationError({"status": "These minutes are approved. Saving a new version will need approval again.", "reopen": True})
            if action == "generate":
                content = draft_minutes_text(con, company, mid)
                note = "Draft generated from the meeting record"
            else:
                content = S.clean_text(data.get("content"), "content", e, required=True, max_len=100000, multiline=True)
                note = S.clean_text(data.get("change_note"), "change_note", e, max_len=300) or "Edited"
                if e:
                    raise S.ValidationError(e)
                if not content.lstrip().startswith(DRAFT_HEADER):
                    content = DRAFT_HEADER + "\n\n" + content
            ver = (cur["version"] + 1) if cur else 1
            con.execute("INSERT INTO meeting_minutes(id, meeting_id, version, content, review_status, change_note, created_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                        (D.new_id(), mid, ver, content, "draft", note, uid, D.now()))
        elif action == "submit":
            if not cur or cur["review_status"] != "draft":
                raise S.ValidationError({"status": "Only a draft can be sent for review."})
            con.execute("UPDATE meeting_minutes SET review_status = 'in_review' WHERE id = ?", (cur["id"],))
        elif action == "approve":
            if not cur or cur["review_status"] not in ("draft", "in_review"):
                raise S.ValidationError({"status": "There is no draft to approve."})
            con.execute("UPDATE meeting_minutes SET review_status = 'approved', approved_by = ?, approved_at = ? WHERE id = ?", (uid, D.now(), cur["id"]))
            CE.process(con, kb, user, company, "minutes_finalised", "meeting", mid, _today().isoformat(),
                       f"Minutes of {m['title']} approved (version {cur['version']})", dedupe_key=f"minutes:{cur['id']}", ip=ip, sample=sample)
        elif action == "signed":
            doc = data.get("document_id")
            if not cur or cur["review_status"] not in ("approved", "signed"):
                raise S.ValidationError({"status": "Approve the minutes before attaching the signed copy."})
            if not doc or not D.row(con, "SELECT 1 FROM evidence WHERE id = ? AND company_id = ? AND deleted_at IS NULL", (doc, company["id"])):
                raise S.ValidationError({"document_id": "Upload the signed minutes first."})
            con.execute("UPDATE meeting_minutes SET review_status = 'signed', signed_document_id = ? WHERE id = ?", (doc, cur["id"]))
            con.execute("INSERT OR IGNORE INTO document_links(id, company_id, document_id, record_type, record_id, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                        (D.new_id(), company["id"], doc, "meeting", mid, uid, D.now()))
        else:
            raise S.ValidationError({"action": "Unknown action."})
        T.history(con, company["id"], None, uid, f"minutes.{action}", None, None, f"Minutes of {m['title']}: {action}", {"meeting": mid})
        if not sample:
            D.audit(con, uid, company["id"], f"minutes.{action}", "meeting", mid, None, ip)
    return detail(con, kb, user, company, mid)


# ---------------------------------------------------------------- resolutions
def _res_fields(con, company, data, e, partial=False):
    f = {}

    def has(k):
        return not partial or k in data
    if has("resolution_type"):
        f["resolution_type"] = S.clean_enum(data.get("resolution_type"), "resolution_type", e, list(GR.RESOLUTION_TYPES), required=True)
    if has("subject"):
        f["subject"] = S.clean_enum(data.get("subject") or "general", "subject", e, list(GR.RESOLUTION_SUBJECTS))
    if has("title"):
        f["title"] = S.clean_text(data.get("title"), "title", e, required=True, max_len=200)
    if has("content"):
        f["content"] = S.clean_text(data.get("content"), "content", e, max_len=20000, multiline=True)
    if has("reference"):
        f["reference"] = S.clean_text(data.get("reference"), "reference", e, max_len=80)
    if has("decision_id") and data.get("decision_id"):
        if not D.row(con, "SELECT 1 FROM company_decisions WHERE id = ? AND company_id = ?", (str(data["decision_id"]), company["id"])):
            e["decision_id"] = "That decision is not on this company's record."
        f["decision_id"] = str(data["decision_id"])
    if has("template_id") and data.get("template_id"):
        from . import resolution_templates as RT
        if data["template_id"] not in RT.BY_ID:
            e["template_id"] = "Unknown template."
        f["template_id"], f["template_version"] = data["template_id"], RT.VERSION
    if has("meeting_id"):
        mid = data.get("meeting_id") or None
        if mid and not D.row(con, "SELECT 1 FROM meetings WHERE id = ? AND company_id = ?", (mid, company["id"])):
            e["meeting_id"] = "Choose a meeting of this company."
        f["meeting_id"] = mid
    return f


def _check_type(con, f, cur, e):
    rtype = f.get("resolution_type") or (cur or {}).get("resolution_type")
    subj = f.get("subject") or (cur or {}).get("subject")
    if rtype and subj and rtype not in GR.RESOLUTION_SUBJECTS[subj]["types"]:
        e["resolution_type"] = "This kind of resolution isn't used for that subject. Choose: " + \
            ", ".join(GR.RESOLUTION_TYPES[t] for t in GR.RESOLUTION_SUBJECTS[subj]["types"]) + "."
    mid = f.get("meeting_id", (cur or {}).get("meeting_id"))
    if mid and rtype:
        mt = D.row(con, "SELECT meeting_type FROM meetings WHERE id = ?", (mid,))["meeting_type"]
        if (rtype == "board") != (mt == "board") or rtype == "circular":
            e["meeting_id"] = "A board resolution belongs to a board meeting, a shareholders' resolution to a general meeting, and a circular resolution to no meeting."


def create_resolution(con, kb, user, company, data, ip=None, sample=False):
    AC.require(con, user, company, "governance.manage")
    e = {}
    f = _res_fields(con, company, data, e)
    _check_type(con, f, None, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        rid = D.new_id()
        cols = {"id": rid, "company_id": company["id"], **f, "status": "draft", "is_sample": 1 if sample else 0,
                "review_requested_at": D.now() if data.get("request_review") and not sample else None,
                "review_requested_by": user["id"] if user and data.get("request_review") and not sample else None,
                "created_by": user["id"] if user else None, "created_at": D.now(), "updated_at": D.now()}
        con.execute(f"INSERT INTO resolutions({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
        if data.get("agenda_item_id") and f.get("meeting_id"):
            con.execute("UPDATE meeting_agenda_items SET resolution_id = ? WHERE id = ? AND meeting_id = ?", (rid, data["agenda_item_id"], f["meeting_id"]))
        if not sample:
            D.audit(con, user["id"], company["id"], "resolution.created", "resolution", rid,
                    {"type": f["resolution_type"], "template": f.get("template_id"), "decision": f.get("decision_id")}, ip)
    return rid


def record_tasks(con, kb, user, company, record_id):
    """Compliance tasks created for one corporate record (allotment, transfer, resolution, director)."""
    ids = {x["id"] for x in D.rows(con, "SELECT id FROM compliance_tasks WHERE company_id = ? AND trigger_event_id = ?", (company["id"], record_id))}
    return [t for t in T.list_tasks(con, kb, user, company) if t["id"] in ids] if ids else []


def resolution_detail(con, kb, user, company, rid):
    r = _resolution(con, company, rid)
    mt = D.row(con, "SELECT title FROM meetings WHERE id = ?", (r["meeting_id"],)) if r["meeting_id"] else None
    from . import documents as DOC
    out = _rrow(r, {r["meeting_id"]: mt["title"]} if mt else {})
    tasks = []
    if r["status"] in ("approved", "executed"):
        tasks = record_tasks(con, kb, user, company, rid)
    return {"resolution": out, "documents": DOC.for_records(con, company, [("resolution", rid)]), "tasks": tasks,
            "events": CE.listing(con, company, "resolution", rid), "can_manage": AC.can(con, user, company, "governance.manage"),
            "options": options(con, company["id"]), "process": _res_process(con, r, tasks), "people": _res_people(con, r),
            "decision": _res_decision(con, r), "template": _res_template(r)}


def _name(con, uid):
    u = D.row(con, "SELECT name, email FROM users WHERE id = ?", (uid,)) if uid else None
    return (u["name"] or u["email"]) if u else None


def _res_people(con, r):
    """Who created, edited, asked for review and recorded each step (from the record and the audit trail)."""
    acts = {a["action"]: a for a in D.rows(con, "SELECT action, user_id, at FROM audit_log WHERE entity = 'resolution' AND entity_id = ? ORDER BY at", (r["id"],))}
    pick = lambda k: {"by": _name(con, acts[k]["user_id"]), "at": acts[k]["at"]} if k in acts else None
    return {"created": {"by": _name(con, r["created_by"]), "at": r["created_at"]},
            "edited": {"by": _name(con, r["updated_by"]), "at": r["updated_at"]} if r["updated_by"] else None,
            "review_requested": {"by": _name(con, r["review_requested_by"]), "at": r["review_requested_at"]} if r["review_requested_at"] else None,
            "sent_for_approval": pick("resolution.submit"), "approval_recorded": pick("resolution.approve"), "executed": pick("resolution.execute")}


def _res_process(con, r, tasks):
    """The legal process in separate steps. Approval never marks filing done; filing follows the compliance tasks."""
    st = r["status"]
    passed = st in ("approved", "executed")
    open_tasks = [t for t in tasks if t.get("status") not in ("completed", "not_required")]
    stop = st in ("rejected", "withdrawn")
    steps = [("drafting", "Drafting", "done" if st != "draft" or r["review_requested_at"] else "current"),
             ("review", "Internal review", "done" if st != "draft" else ("current" if r["review_requested_at"] else "todo")),
             ("approval", "Corporate approval", "done" if passed else ("stopped" if stop else ("current" if st == "awaiting_approval" else "todo"))),
             ("execution", "Signed / executed", "done" if st == "executed" else ("current" if st == "approved" else "todo")),
             ("filing", "Filing", ("none" if not tasks else "done" if not open_tasks else "current") if passed else "todo"),
             ("complete", "Complete", "done" if st == "executed" and not open_tasks else "todo")]
    return {"steps": [{"key": k, "label": l, "state": "stopped" if stop and s == "todo" else s} for k, l, s in steps],
            "open_filing_tasks": len(open_tasks),
            "note": "Approval records your company's internal decision. Any filing with the Registrar is tracked separately as a compliance task, "
                    "and is only created where the compliance rules say it applies."}


def _res_decision(con, r):
    d = D.row(con, "SELECT id, ref_no, title, status FROM company_decisions WHERE id = ?", (r["decision_id"],)) if r["decision_id"] else None
    return {"id": d["id"], "ref": f"DEC-{d['ref_no']:03d}", "title": d["title"], "status": d["status"]} if d else None


def _res_template(r):
    if not r["template_id"]:
        return None
    from . import resolution_templates as RT
    t = RT.BY_ID.get(r["template_id"])
    return {"id": r["template_id"], "version": r["template_version"], "name": t["name"] if t else r["template_id"],
            "review_status": RT.REVIEW_STATUS, "review_note": RT.REVIEW_NOTE}


def update_resolution(con, kb, user, company, rid, data, ip=None):
    AC.require(con, user, company, "governance.manage")
    r = _resolution(con, company, rid)
    if r["status"] not in ("draft", "awaiting_approval"):
        raise S.ValidationError({"status": "Only a draft or a resolution awaiting approval can be edited."})
    e = {}
    f = _res_fields(con, company, data, e, partial=True)
    _check_type(con, f, r, e)
    if e:
        raise S.ValidationError(e)
    changed = {k: v for k, v in f.items() if r[k] != v}
    if changed:
        with D.transaction(con):
            con.execute(f"UPDATE resolutions SET {', '.join(k + ' = ?' for k in changed)}, updated_by = ?, updated_at = ? WHERE id = ?",
                        (*changed.values(), user["id"], D.now(), rid))
            D.audit(con, user["id"], company["id"], "resolution.updated", "resolution", rid, {"fields": sorted(changed)}, ip)
    return resolution_detail(con, kb, user, company, rid)


RES_FLOW = {"review": ({"draft"}, "draft"), "submit": ({"draft"}, "awaiting_approval"), "approve": ({"draft", "awaiting_approval"}, "approved"),
            "reject": ({"draft", "awaiting_approval"}, "rejected"), "withdraw": ({"draft", "awaiting_approval"}, "withdrawn"),
            "execute": ({"approved"}, "executed")}


RES_EVENT = {"submit": "resolution_proposed", "reject": "resolution_rejected", "withdraw": "resolution_withdrawn", "execute": "resolution_executed"}


def resolution_action(con, kb, user, company, rid, action, data, ip=None, sample=False):
    AC.require(con, user, company, "governance.manage")
    r = _resolution(con, company, rid)
    if action not in RES_FLOW:
        raise S.ValidationError({"action": "Unknown action."})
    allowed, new = RES_FLOW[action]
    if action == "review":
        if r["review_requested_at"]:
            raise S.ValidationError({"status": "A review has already been requested."})
        with D.transaction(con):
            con.execute("UPDATE resolutions SET review_requested_at = ?, review_requested_by = ?, updated_at = ? WHERE id = ?",
                        (D.now(), user["id"], D.now(), rid))
            T.history(con, company["id"], None, user["id"], "resolution.review", "draft", "draft", f"{r['title']}: review requested", {"resolution": rid})
            D.audit(con, user["id"], company["id"], "resolution.review_requested", "resolution", rid, None, ip)
        return resolution_detail(con, kb, user, company, rid)
    if r["status"] not in allowed:
        raise S.ValidationError({"status": f"This can't be done while the resolution is '{RES_STATUS[r['status']]}'."})
    e = {}
    uid = user["id"] if user else None
    with D.transaction(con):
        if action == "approve":
            date = S.clean_date(data.get("approval_date"), "approval_date", e, required=True, not_after=_today())
            votes = {k: S.clean_int(data.get(k), k, e, max_v=10 ** 9) for k in ("votes_for", "votes_against", "votes_abstain")}
            if r["meeting_id"]:
                md = D.row(con, "SELECT meeting_date, status FROM meetings WHERE id = ?", (r["meeting_id"],))
                if md["status"] != "held":
                    e["approval_date"] = "Mark the meeting as held first; the resolution is passed at the meeting."
                elif date and date != md["meeting_date"]:
                    e["approval_date"] = f"A resolution passed at a meeting carries the meeting date ({md['meeting_date']})."
            if company["incorporation_date"] and date and date < company["incorporation_date"]:
                e["approval_date"] = "Cannot be before the date of incorporation."
            if e:
                raise S.ValidationError(e)
            con.execute("UPDATE resolutions SET status = 'approved', approval_date = ?, votes_for = ?, votes_against = ?, votes_abstain = ?, updated_at = ? "
                        "WHERE id = ?", (date, votes["votes_for"], votes["votes_against"], votes["votes_abstain"], D.now(), rid))
            CE.process(con, kb, user, company, "resolution_approved", "resolution", rid, date, f"{r['title']} approved on {date}",
                       payload={"type": r["resolution_type"], "subject": r["subject"]}, ip=ip, sample=sample)
        else:
            con.execute("UPDATE resolutions SET status = ?, updated_at = ? WHERE id = ?", (new, D.now(), rid))
            T.history(con, company["id"], None, uid, f"resolution.{action}", r["status"], new, f"{r['title']}: {RES_STATUS[new]}", {"resolution": rid})
            CE.process(con, kb, user, company, RES_EVENT[action], "resolution", rid, _today().isoformat(), f"{r['title']}: {RES_STATUS[new].lower()}",
                       payload={"type": r["resolution_type"], "from": r["status"]}, ip=ip, sample=sample or bool(r["is_sample"]))
        if not sample:
            D.audit(con, uid, company["id"], f"resolution.{action}", "resolution", rid, None, ip)
    return resolution_detail(con, kb, user, company, rid)
