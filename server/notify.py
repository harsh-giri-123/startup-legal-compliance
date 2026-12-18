"""NotificationService: in-app notifications (always) plus pluggable delivery channels (e-mail when configured).

* Every notification has a dedupe key, unique per user, so a reminder is never stored or sent twice.
* Reminders and overdue notices are created by the background worker (server/worker.py), not by the browser.
* Delivery is tracked per channel in notification_deliveries. New channels implement `send(user, notification)`.
"""
from __future__ import annotations

import datetime as dt
import os
import smtplib
import ssl
from email.message import EmailMessage

from . import access as AC
from . import db as D
from . import security as S

DEFAULTS = {"deadline_reminders": 1, "reminder_days": "30,15,7,3,1", "overdue_reminders": 1, "task_assignment": 1,
            "task_updates": 1, "legal_changes": 1, "corporate_events": 1, "email_enabled": 0, "due_soon_days": 30}
TYPE_PREF = {"deadline_reminder": "deadline_reminders", "overdue": "overdue_reminders", "task_assigned": "task_assignment",
             "task_generated": "task_updates", "task_status": "task_updates", "task_completed": "task_updates",
             "legal_change": "legal_changes", "corporate_event": "corporate_events"}
OPEN = ("not_started", "in_progress", "waiting_for_documents", "ready_for_review")


# ---------------------------------------------------------------- preferences
def prefs(con, user_id):
    r = D.row(con, "SELECT * FROM notification_preferences WHERE user_id = ?", (user_id,))
    p = dict(DEFAULTS)
    if r:
        p.update({k: r[k] for k in DEFAULTS})
    p["reminder_days_list"] = sorted({int(x) for x in str(p["reminder_days"]).split(",") if x.strip().isdigit()}, reverse=True)
    return p


def save_prefs(con, user, data):
    e, out = {}, {}
    for k in ("deadline_reminders", "overdue_reminders", "task_assignment", "task_updates", "legal_changes", "corporate_events", "email_enabled"):
        if k in data:
            v = S.clean_bool(data.get(k), k, e)
            out[k] = 1 if v else 0
    if "reminder_days" in data:
        raw = data.get("reminder_days")
        vals = raw if isinstance(raw, list) else str(raw or "").split(",")
        try:
            days = sorted({int(str(x).strip()) for x in vals if str(x).strip()}, reverse=True)
        except ValueError:
            days = None
        if days is None or any(d < 1 or d > 180 for d in days) or len(days) > 8:
            e["reminder_days"] = "Use up to 8 whole numbers between 1 and 180."
        else:
            out["reminder_days"] = ",".join(str(d) for d in days)
    if "due_soon_days" in data:
        out["due_soon_days"] = S.clean_int(data.get("due_soon_days"), "due_soon_days", e, required=True, min_v=1, max_v=180)
    if e:
        raise S.ValidationError(e)
    cur = prefs(con, user["id"])
    cur.update(out)
    with D.transaction(con):
        con.execute("INSERT INTO notification_preferences(user_id, deadline_reminders, reminder_days, overdue_reminders, task_assignment, "
                    "task_updates, legal_changes, corporate_events, email_enabled, due_soon_days, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET deadline_reminders=excluded.deadline_reminders, reminder_days=excluded.reminder_days, "
                    "overdue_reminders=excluded.overdue_reminders, task_assignment=excluded.task_assignment, task_updates=excluded.task_updates, "
                    "legal_changes=excluded.legal_changes, corporate_events=excluded.corporate_events, email_enabled=excluded.email_enabled, due_soon_days=excluded.due_soon_days, "
                    "updated_at=excluded.updated_at",
                    (user["id"], cur["deadline_reminders"], cur["reminder_days"], cur["overdue_reminders"], cur["task_assignment"],
                     cur["task_updates"], cur["legal_changes"], cur["corporate_events"], cur["email_enabled"], cur["due_soon_days"], D.now()))
        D.audit(con, user["id"], None, "notifications.preferences", "user", user["id"], out)
    return {**prefs(con, user["id"]), "email_available": email_channel().configured}


# ---------------------------------------------------------------- creation
def create(con, user_id, company_id, task_id, ntype, title, message, dedupe_key, scheduled_at=None, sample=False):
    """Insert once per (user, dedupe_key). Returns the id, or None when it already existed or the user opted out."""
    p = prefs(con, user_id)
    if not p[TYPE_PREF[ntype]]:
        return None
    nid, ts = D.new_id(), D.now()
    cur = con.execute("INSERT INTO notifications(id, company_id, user_id, task_id, notification_type, title, message, dedupe_key, "
                      "scheduled_at, sent_at, delivery_status, is_sample, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
                      "ON CONFLICT(user_id, dedupe_key) DO NOTHING",
                      (nid, company_id, user_id, task_id, ntype, title[:200], message[:1000], dedupe_key[:200],
                       scheduled_at or ts, ts, "delivered", 1 if sample else 0, ts))
    if not cur.rowcount:
        return None
    if p["email_enabled"] and not sample:
        con.execute("INSERT INTO notification_deliveries(id, notification_id, channel, status, created_at) VALUES (?,?,?,?,?)",
                    (D.new_id(), nid, "email", "pending", ts))
    return nid


def _members(con, company, roles=None):
    """Active members who can currently access this company (suspended, removed and unassigned people get nothing)."""
    ms = AC.company_members(con, company)
    return [m for m in ms if roles is None or m["access_role"] in roles]


def _responsible(con, company, task):
    """The assignee (if they can still access the company), otherwise the people who manage its compliance."""
    if task.get("assigned_user_id") and AC.has_company_access(con, task["assigned_user_id"], company):
        return [task["assigned_user_id"]]
    return [m["id"] for m in AC.company_members(con, company, "compliance.update")]


def after_sync(con, kb, company, stats, actor_id):
    sample = bool(company["is_sample"])
    if stats.get("new_ids"):
        n = len(stats["new_ids"])
        key = "gen:" + company["id"] + ":" + min(stats["new_ids"]) + ":" + str(n)
        for m in _members(con, company):
            create(con, m["id"], company["id"], None, "task_generated", f"{n} new compliance task{'s' if n != 1 else ''}",
                   f"{company['company_name']}: {n} task{'s were' if n != 1 else ' was'} added from your applicability assessment.",
                   key, sample=sample)
    for tid in stats.get("legal_changes", []):
        t = D.row(con, "SELECT * FROM compliance_tasks WHERE id = ?", (tid,))
        for uid in _responsible(con, company, t):
            create(con, uid, company["id"], tid, "legal_change", "A legal update changed a deadline",
                   f"{t['task_title']} ({company['company_name']}): the deadline was recalculated after a legal rule update. "
                   f"New due date: {t['statutory_due_date'] or 'to be confirmed'}.", f"legal:{tid}:{kb.version}", sample=sample)


def task_event(con, company, task, actor, ntype, message):
    targets = set(_responsible(con, company, task)) | {m["id"] for m in _members(con, company, {"tenant_owner", "tenant_admin"})}
    targets.discard(actor["id"])
    for uid in targets:
        create(con, uid, company["id"], task["id"], ntype, f"{task['task_title']}", f"{company['company_name']}: {message} by {actor['name']}.",
               f"{ntype}:{task['id']}:{D.now()}:{D.new_id()[:6]}", sample=bool(company["is_sample"]))


def assigned(con, company, task, actor, user_id):
    create(con, user_id, company["id"], task["id"], "task_assigned", "A task was assigned to you",
           f"{task['task_title']} ({company['company_name']}) was assigned to you by {actor['name']}.",
           f"assigned:{task['id']}:{user_id}:{D.now()}", sample=bool(company["is_sample"]))


# ---------------------------------------------------------------- scheduled reminders (worker)
def run_reminders(con, today=None):
    """Creates due reminders and overdue notices. Safe to run any number of times a day (dedupe keys)."""
    today = today or dt.date.today()
    made = 0
    tasks = D.rows(con, "SELECT t.*, c.company_name, c.organisation_id, c.is_sample FROM compliance_tasks t JOIN companies c ON c.id = t.company_id "
                        "WHERE c.company_status = 'active' AND t.authority = 'authoritative' AND t.hold_reason IS NULL "
                        "AND t.statutory_due_date IS NOT NULL AND t.status IN (?,?,?,?)", OPEN)
    for t in tasks:
        company = {"id": t["company_id"], "organisation_id": t["organisation_id"], "company_name": t["company_name"], "is_sample": t["is_sample"]}
        due = dt.date.fromisoformat(t["statutory_due_date"])
        left = (due - today).days
        for uid in _responsible(con, company, t):
            p = prefs(con, uid)
            if left < 0:
                if not p["overdue_reminders"]:
                    continue
                if create(con, uid, t["company_id"], t["id"], "overdue", f"Overdue: {t['task_title']}",
                          f"{t['company_name']}: this was due on {t['statutory_due_date']} and is not marked complete.",
                          f"overdue:{t['id']}:{t['statutory_due_date']}", scheduled_at=today.isoformat(), sample=bool(t["is_sample"])):
                    made += 1
                # the follow-up comes 30 days after the first notice, never in the same run: a task first seen when it is
                # already 30+ days overdue used to get "Overdue" and "Still overdue" together
                first = D.row(con, "SELECT scheduled_at FROM notifications WHERE user_id = ? AND dedupe_key = ?",
                              (uid, f"overdue:{t['id']}:{t['statutory_due_date']}"))
                if left <= -30 and first and dt.date.fromisoformat(first["scheduled_at"][:10]) <= today - dt.timedelta(days=30) \
                        and create(con, uid, t["company_id"], t["id"], "overdue", f"Still overdue: {t['task_title']}",
                                   f"{t['company_name']}: due on {t['statutory_due_date']}, now {-left} days overdue.",
                                   f"overdue30:{t['id']}:{t['statutory_due_date']}", scheduled_at=today.isoformat(), sample=bool(t["is_sample"])):
                    made += 1
                continue
            if not p["deadline_reminders"]:
                continue
            # only the tightest threshold crossed: a late-created task gets one reminder, not five
            hits = [d for d in p["reminder_days_list"] if left <= d]
            if not hits:
                continue
            d = min(hits)
            when = "today" if left == 0 else f"in {left} day{'s' if left != 1 else ''}"
            if create(con, uid, t["company_id"], t["id"], "deadline_reminder", f"Due {when}: {t['task_title']}",
                      f"{t['company_name']}: due on {t['statutory_due_date']}.",
                      f"remind:{t['id']}:{t['statutory_due_date']}:{d}", scheduled_at=(due - dt.timedelta(days=d)).isoformat(),
                      sample=bool(t["is_sample"])):
                made += 1
    return made


# ---------------------------------------------------------------- reading
CATEGORIES = {"compliance": ("deadline_reminder", "overdue", "task_generated", "task_assigned", "task_status", "task_completed", "legal_change"),
              "company": ("corporate_event",)}
CATEGORY_OF = {t: k for k, ts in CATEGORIES.items() for t in ts}
# Before the reminder fix, a task first seen 30+ days overdue got "Overdue" and "Still overdue" in the same run. Those records
# are kept (history is never deleted) but the follow-up is not listed separately: the first notice stands for both.
PAIRED = ("(n.dedupe_key LIKE 'overdue30:%' AND EXISTS (SELECT 1 FROM notifications o WHERE o.user_id = n.user_id "
          "AND o.dedupe_key = 'overdue:' || substr(n.dedupe_key, 11) AND substr(o.created_at, 1, 10) = substr(n.created_at, 1, 10)))")
VISIBLE = "n.user_id = ? AND (c.id IS NULL OR " + AC.COMPANY_ACCESS_SQL + ") AND NOT " + PAIRED


def _my_orgs(con, user):
    return D.rows(con, "SELECT o.id, o.name FROM organisation_members m JOIN organisations o ON o.id = m.organisation_id "
                       "WHERE m.user_id = ? AND m.status = 'active' AND o.status = 'active' ORDER BY o.name COLLATE NOCASE", (user["id"],))


def _where(con, user, unread_only=False, category=None, org=None):
    """The rows this user may see, narrowed by the filters. The organisation is checked against the user's own memberships;
    the company access check above still applies to every row."""
    e = {}
    if category and category not in CATEGORIES:
        e["category"] = "Unknown category."
    if org and org not in {o["id"] for o in _my_orgs(con, user)}:
        e["org"] = "You are not a member of that organisation."
    if e:
        raise S.ValidationError(e)
    w, args = [VISIBLE], [user["id"], user["id"]]
    if unread_only:
        w.append("n.read_at IS NULL")
    if category:
        w.append(f"n.notification_type IN ({','.join('?' * len(CATEGORIES[category]))})")
        args += CATEGORIES[category]
    if org:
        w.append("c.organisation_id = ?")
        args.append(org)
    return " AND ".join(w), args


FROM = "FROM notifications n LEFT JOIN companies c ON c.id = n.company_id "


def listing(con, user, limit=50, unread_only=False, category=None, org=None, before=None):
    """Newest first, one page at a time (before = the cursor of the last row seen). Filtering happens here, not in the browser."""
    where, args = _where(con, user, unread_only, category, org)
    if before:
        at, _, bid = str(before).partition("|")
        where += " AND (n.created_at < ? OR (n.created_at = ? AND n.id < ?))"
        args += [at, at, bid]
    limit = max(1, min(int(limit), 200))
    rows = D.rows(con, "SELECT n.id, n.company_id, n.task_id, n.notification_type, n.title, n.message, n.created_at, n.read_at, n.is_sample, "
                       "n.dedupe_key, c.company_name, c.organisation_id, og.name AS organisation_name, t.task_title, t.status AS task_status, "
                       "t.statutory_due_date AS due_date " + FROM +
                       "LEFT JOIN organisations og ON og.id = c.organisation_id LEFT JOIN compliance_tasks t ON t.id = n.task_id "
                       "WHERE " + where + " ORDER BY n.created_at DESC, n.id DESC LIMIT ?", (*args, limit + 1))
    more = len(rows) > limit
    items = []
    for r in rows[:limit]:
        k = r.pop("dedupe_key")
        r["category"] = CATEGORY_OF.get(r["notification_type"], "compliance")
        r["event_id"] = k.split(":")[1] if k.startswith(("ce:", "cefail:")) else None
        r["follow_up"] = k.startswith("overdue30:")
        items.append(r)
    vw, va = _where(con, user, True)
    by = D.rows(con, "SELECT n.notification_type AS t, c.organisation_id AS o, COUNT(*) AS n " + FROM + "WHERE " + vw + " GROUP BY 1, 2", va)
    cats, orgs = {k: 0 for k in CATEGORIES}, {}
    for b in by:
        cats[CATEGORY_OF.get(b["t"], "compliance")] += b["n"]
        orgs[b["o"]] = orgs.get(b["o"], 0) + b["n"]
    return {"items": items, "unread": sum(b["n"] for b in by), "unread_by_category": cats,
            "organisations": [{**o, "unread": orgs.get(o["id"], 0)} for o in _my_orgs(con, user)],
            "next": f"{items[-1]['created_at']}|{items[-1]['id']}" if more and items else None}


def mark_read(con, user, ids=None, category=None, org=None):
    """Only the user's own notifications. Without ids: everything visible under the given filters (all of it without filters)."""
    ts = D.now()
    with D.transaction(con):
        if ids:
            ids = [i for i in ids if isinstance(i, str)][:200]
            if ids:
                con.execute(f"UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL AND id IN ({','.join('?' * len(ids))})",
                            (ts, user["id"], *ids))
        else:
            where, args = _where(con, user, True, category, org)
            con.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND id IN (SELECT n.id " + FROM + "WHERE " + where + ")",
                        (ts, user["id"], *args))
        # a follow-up listed together with its first notice is read with it
        con.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL AND id IN (SELECT n.id FROM notifications n "
                    "WHERE n.user_id = ? AND " + PAIRED + " AND EXISTS (SELECT 1 FROM notifications o WHERE o.user_id = n.user_id "
                    "AND o.dedupe_key = 'overdue:' || substr(n.dedupe_key, 11) AND o.read_at IS NOT NULL))", (ts, user["id"], user["id"]))
    return listing(con, user, limit=1)


def mark_unread(con, user, ids):
    ids = [i for i in (ids or []) if isinstance(i, str)][:200]
    if not ids:
        raise S.ValidationError({"ids": "Choose at least one notification."})
    with D.transaction(con):
        con.execute(f"UPDATE notifications SET read_at = NULL WHERE user_id = ? AND id IN ({','.join('?' * len(ids))})", (user["id"], *ids))
    return listing(con, user, limit=1)


# ---------------------------------------------------------------- delivery channels
class EmailChannel:
    """SMTP via the standard library. Configured with LOT_SMTP_HOST / _PORT / _USER / _PASSWORD / _FROM / _TLS."""
    name = "email"

    def __init__(self, env=None):
        env = env if env is not None else os.environ
        self.host = env.get("LOT_SMTP_HOST")
        self.port = int(env.get("LOT_SMTP_PORT") or 587)
        self.user = env.get("LOT_SMTP_USER")
        self.password = env.get("LOT_SMTP_PASSWORD")
        self.sender = env.get("LOT_SMTP_FROM") or (self.user or "")
        self.tls = (env.get("LOT_SMTP_TLS") or "starttls").lower()
        self.app_url = env.get("LOT_APP_URL") or ""

    @property
    def configured(self):
        return bool(self.host and self.sender)

    def send(self, to_addr, n):
        msg = EmailMessage()
        msg["Subject"] = n["title"]
        msg["From"] = self.sender
        msg["To"] = to_addr
        body = n["message"] + "\n\n"
        if self.app_url:
            body += f"Open Legally on Track: {self.app_url}\n\n"
        body += ("You are receiving this because e-mail notifications are switched on in your settings.\n"
                 "This platform tracks compliance tasks; it does not file anything with the government.\n")
        msg.set_content(body)
        if self.tls == "ssl":
            with smtplib.SMTP_SSL(self.host, self.port, context=ssl.create_default_context(), timeout=20) as s:
                self._auth(s)
                s.send_message(msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=20) as s:
                if self.tls == "starttls":
                    s.starttls(context=ssl.create_default_context())
                self._auth(s)
                s.send_message(msg)

    def send_text(self, to_addr, subject, body):
        """A plain message that is not a notification (organisation invitations)."""
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, self.sender, to_addr
        msg.set_content(body)
        if self.tls == "ssl":
            with smtplib.SMTP_SSL(self.host, self.port, context=ssl.create_default_context(), timeout=20) as s:
                self._auth(s)
                s.send_message(msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=20) as s:
                if self.tls == "starttls":
                    s.starttls(context=ssl.create_default_context())
                self._auth(s)
                s.send_message(msg)

    def _auth(self, s):
        if self.user and self.password:
            s.login(self.user, self.password)


_CHANNEL = None


def email_channel():
    global _CHANNEL
    if _CHANNEL is None:
        _CHANNEL = EmailChannel()
    return _CHANNEL


def set_email_channel(ch):
    global _CHANNEL
    _CHANNEL = ch


def deliver_pending(con, channel=None, max_items=100):
    ch = channel or email_channel()
    pend = D.rows(con, "SELECT d.*, n.title, n.message, u.email FROM notification_deliveries d JOIN notifications n ON n.id = d.notification_id "
                       "JOIN users u ON u.id = n.user_id WHERE d.channel = ? AND d.status = 'pending' ORDER BY d.created_at LIMIT ?",
                  (ch.name, max_items))
    sent = 0
    for d in pend:
        if not ch.configured:
            status, err = "skipped", "E-mail is not configured on this server."
        else:
            try:
                ch.send(d["email"], d)
                status, err = "sent", None
                sent += 1
            except Exception as ex:   # noqa: BLE001 - delivery errors are recorded, never raised into the worker
                status = "failed" if d["attempts"] + 1 >= 5 else "pending"
                err = f"{type(ex).__name__}: {ex}"[:300]
        with D.transaction(con):
            con.execute("UPDATE notification_deliveries SET status = ?, attempts = attempts + 1, last_error = ?, sent_at = ? WHERE id = ?",
                        (status, err, D.now() if status == "sent" else None, d["id"]))
    return sent
