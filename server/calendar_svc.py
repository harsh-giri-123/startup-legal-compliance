"""ComplianceCalendarService: calendar views and exports built only from generated task records."""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import io

from . import db as D
from . import pdf
from .tasks import OPEN, list_tasks, due_soon_days

COLOUR = {"overdue": "red", "due_soon": "orange", "upcoming": "blue", "completed": "green", "not_required": "grey"}
COLOUR_LABEL = {"red": "Overdue", "orange": "Due soon", "blue": "Upcoming", "green": "Completed", "grey": "Not currently required"}


def colour(r, today, window):
    if r["status"] == "completed":
        return "green"
    if r["status"] == "not_required":
        return "grey"
    if r["display_status"] in ("overdue", "confirm"):
        return "red"
    if r["due_date"] and r["due_date"] <= (today + dt.timedelta(days=window)).isoformat():
        return "orange"
    return "blue"


def events(con, kb, user, company, filters=None, today=None, start=None, end=None):
    today = today or dt.date.today()
    window = due_soon_days(con, user)
    rows = [r for r in list_tasks(con, kb, user, company, filters, today) if r["due_date"]]
    if start:
        rows = [r for r in rows if r["due_date"] >= start]
    if end:
        rows = [r for r in rows if r["due_date"] <= end]
    return [{**r, "colour": colour(r, today, window)} for r in rows]


def month(con, kb, user, company, year, mon, filters=None, today=None):
    first = dt.date(year, mon, 1)
    last = dt.date(year, mon, calendar.monthrange(year, mon)[1])
    ev = events(con, kb, user, company, filters, today, first.isoformat(), last.isoformat())
    return {"year": year, "month": mon, "first_weekday": first.weekday(), "days": last.day, "events": ev,
            "legend": [{"colour": k, "label": v} for k, v in COLOUR_LABEL.items()]}


def year_view(con, kb, user, company, year, filters=None, today=None):
    ev = events(con, kb, user, company, filters, today, f"{year}-01-01", f"{year}-12-31")
    months = []
    for m in range(1, 13):
        items = [e for e in ev if int(e["due_date"][5:7]) == m]
        counts = {}
        for e in items:
            counts[e["colour"]] = counts.get(e["colour"], 0) + 1
        months.append({"month": m, "count": len(items), "counts": counts, "events": items})
    return {"year": year, "months": months, "legend": [{"colour": k, "label": v} for k, v in COLOUR_LABEL.items()]}


def upcoming(con, kb, user, company, today=None, months=4, filters=None):
    today = today or dt.date.today()
    end = today + dt.timedelta(days=31 * months)
    ev = [e for e in events(con, kb, user, company, filters, today, None, end.isoformat())
          if e["status"] in OPEN and (e["due_date"] >= today.isoformat() or e["colour"] == "red")]
    groups = {}
    for e in ev:
        groups.setdefault(e["due_date"][:7], []).append(e)
    return [{"month": k, "items": v} for k, v in sorted(groups.items())]


def statutory_window(deadline_json, due):
    """The statutory window behind a computed due date, read from the deadline engine's stored calculation.

    The window runs from the step's trigger (the event or period start the rule counts from, e.g. the start of the
    half-year or the allotment date) to the due date. Nothing is calculated here: when the stored calculation has no
    trigger before the due date, there is no window and the timeline shows the deadline as a milestone only."""
    j = D.jload(deadline_json) if deadline_json else None
    if not j or not due:
        return None
    steps = [s for s in j.get("steps") or [] if s.get("due_date") == due and s.get("engine_status") == "COMPUTED"]
    s = steps[-1] if steps else None
    start = s and s.get("trigger_date")
    if not start or not isinstance(start, str) or len(start) != 10 or start >= due:
        return None
    return {"start": start, "anchor_label": s.get("anchor_label") or "", "basis": s.get("basis") or "",
            "rule_type": s.get("type") or ""}


def timeline(con, kb, user, company, start, end, filters=None, today=None):
    """Timeline rows: every dated task whose due date, or statutory window, falls inside [start, end].
    Same task records, filters and colours as the calendar; the only addition is the read-only statutory window."""
    raw = {r["id"]: r["deadline_json"] for r in D.rows(con, "SELECT id, deadline_json FROM compliance_tasks WHERE company_id = ?",
                                                       (company["id"],))}
    out = []
    for e in events(con, kb, user, company, filters, today):
        w = statutory_window(raw.get(e["id"]), e["due_date"])
        first = w["start"] if w else e["due_date"]
        if e["due_date"] >= start and first <= end:
            out.append({**e, "window": w})
    out.sort(key=lambda e: ((e["window"] or {}).get("start") or e["due_date"], e["due_date"], e["title"]))
    return {"start": start, "end": end, "today": (today or dt.date.today()).isoformat(), "events": out,
            "legend": [{"colour": k, "label": v} for k, v in COLOUR_LABEL.items()]}


# ---------------------------------------------------------------- exports
CSV_COLS = ["Task", "Period", "Category", "Due date", "Status", "Priority", "Assigned to", "Completed on", "Completion basis"]


def export_csv(con, kb, user, company, filters=None, today=None) -> bytes:
    rows = list_tasks(con, kb, user, company, filters, today)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLS)
    for r in rows:
        w.writerow([_safe(r["title"]), _safe(r["period_label"] or ""), r["category_label"], r["due_date"] or "No fixed date",
                    r["status_label"], r["priority_label"], _safe(r["assignee"] or ""), r["completed_on"] or "",
                    {"user": "Self-reported", "questionnaire": "Reported in questionnaire", "sample": "Simulated (sample data)"}.get(r["completion_source"] or "", "")])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _safe(v):
    """Neutralise spreadsheet formula injection in exported text."""
    v = str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _ics_text(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def export_ics(con, kb, user, company, host, filters=None, today=None) -> bytes:
    ev = [e for e in events(con, kb, user, company, filters, today) if e["status"] != "not_required"]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Legally on Track//Compliance calendar//EN", "CALSCALE:GREGORIAN",
           f"X-WR-CALNAME:{_ics_text(company['company_name'] + ' compliance')}"]
    for e in ev:
        d = dt.date.fromisoformat(e["due_date"])
        title = ("[Done] " if e["status"] == "completed" else "") + e["title"]
        out += ["BEGIN:VEVENT", f"UID:{e['id']}@{host or 'legally-on-track'}", f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(d + dt.timedelta(days=1)).strftime('%Y%m%d')}",
                f"SUMMARY:{_ics_text(title)}",
                f"DESCRIPTION:{_ics_text((e['period_label'] or '') + ' - statutory due date. Status: ' + e['status_label'])}", "END:VEVENT"]
    out.append("END:VCALENDAR")
    folded = []
    for line in out:
        b = line.encode("utf-8")
        while len(b) > 74:
            cut = 74
            while (b[cut] & 0xC0) == 0x80:
                cut -= 1
            folded.append(b[:cut].decode("utf-8"))
            b = b" " + b[cut:]
        folded.append(b.decode("utf-8"))
    return ("\r\n".join(folded) + "\r\n").encode("utf-8")


def export_pdf(con, kb, user, company, filters=None, today=None) -> bytes:
    today = today or dt.date.today()
    rows = [r for r in list_tasks(con, kb, user, company, filters, today) if r["status"] != "not_required"]
    lines = [(f"Compliance calendar - {company['company_name']}", 15, True),
             (f"Generated on {today.isoformat()}. Statutory due dates from the platform's legal rules; not legal advice.", 9, False), ("", 6, False)]
    if company.get("is_sample"):
        lines.append(("SAMPLE DATA - fictional company for demonstration only.", 10, True))
    dated = sorted([r for r in rows if r["due_date"]], key=lambda r: r["due_date"])
    cur = None
    for r in dated:
        m = r["due_date"][:7]
        if m != cur:
            cur = m
            y, mm = int(m[:4]), int(m[5:])
            lines += [("", 6, False), (f"{calendar.month_name[mm]} {y}", 12, True)]
        txt = f"{r['due_date']}  {r['title']}" + (f" ({r['period_label']})" if r["period_label"] else "")
        for i, part in enumerate(pdf.wrap(txt, 90)):
            lines.append(("   " + part if i else part, 10, False))
        lines.append((f"      {r['status_label']} - priority {r['priority_label']}" + (f" - {r['assignee']}" if r["assignee"] else ""), 8, False))
    undated = [r for r in rows if not r["due_date"] and r["status"] in OPEN]
    if undated:
        lines += [("", 6, False), ("Without a fixed date", 12, True)]
        for r in undated:
            reason = {"needs_event_date": "needs the event date", "review_required": "deadline rule awaiting professional review",
                      "no_fixed_date": "ongoing or before an event", "not_applicable": "needs review"}.get(r["deadline_state"], "")
            lines.append((f"{r['title']} - {reason}", 10, False))
    return pdf.render(lines)
