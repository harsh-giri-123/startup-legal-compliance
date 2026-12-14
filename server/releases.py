"""Release management: the release catalogue (versions, categorised notes, corrections) and the deployment registry.

Who may do what is decided before these functions run (api_releases.py): every signed-in user may read published
releases; platform administrators read everything; only platform_super_admin writes. Organisation roles play no part.

Rules (docs/releases/README.md):
  * versions are MAJOR.MINOR.PATCH, unique, and only go up: a new release must be higher than every published one;
  * the suggested version is the highest published release bumped by the chosen type (MAJOR resets MINOR and PATCH;
    MINOR resets PATCH); a different number needs a reason, must still go up, and must match the chosen type;
  * one draft at a time, so two people cannot prepare the same number;
  * publishing freezes the release and its notes (database triggers); later corrections are appended as amendments;
  * deployment records are never deleted; corrections need a reason and are kept as history.
"""
from __future__ import annotations

import datetime as dt
import re

from . import db as D
from . import security as S
from . import version as V
from .store import NotFound

CATEGORIES = [("feature", "New features"), ("improvement", "Improvements"), ("bug_fix", "Bug fixes"), ("security", "Security fixes"),
              ("breaking", "Breaking changes"), ("migration", "Database migration notes"), ("known_issue", "Known issues")]
CATEGORY_IDS = [c for c, _ in CATEGORIES]
TYPE_LABEL = {"major": "Major", "minor": "Minor", "patch": "Patch"}
DEPLOY_STATUS = {"in_progress": "In progress", "active": "Active", "superseded": "Superseded", "rolled_back": "Rolled back", "failed": "Failed"}
MAX_NOTES = 60
# a deployment target is a name people recognise, not an address: refuse IPs, URLs and user@host
_ADDRESSY = re.compile(r"(\d{1,3}[.\-]\d{1,3}[.\-]\d{1,3}[.\-]\d{1,3})|://|@|\[[0-9a-f:]+\]|([0-9a-f]{1,4}:){2,}", re.I)


class Conflict(S.ValidationError):
    pass


def _today():
    return dt.date.today()


# ---------------------------------------------------------------- reading
def _notes(con, rid):
    out = {c: [] for c in CATEGORY_IDS}
    for n in D.rows(con, "SELECT category, text FROM app_release_notes WHERE release_id = ? ORDER BY category, position", (rid,)):
        out[n["category"]].append(n["text"])
    return out


def _out(con, r, full=True):
    o = {"id": r["id"], "version": r["version"], "type": r["release_type"], "type_label": TYPE_LABEL[r["release_type"]],
         "name": r["release_name"], "date": r["release_date"], "summary": r["summary"], "status": r["status"],
         "published_at": r["published_at"]}
    if full:
        o["notes"] = _notes(con, r["id"])
        o["amendments"] = D.rows(con, "SELECT note, reason, created_by_name AS by, created_at AS at FROM app_release_amendments "
                                      "WHERE release_id = ? ORDER BY created_at", (r["id"],))
    return o


def _admin_extra(o, r):
    o.update({"version_source": r["version_source"], "manual_reason": r["manual_reason"], "created_by": r["created_by_name"],
              "created_at": r["created_at"], "updated_at": r["updated_at"], "published_by": r["published_by_name"]})
    return o


def _ordered(con, where="", args=()):
    return D.rows(con, f"SELECT * FROM app_releases {where} ORDER BY major DESC, minor DESC, patch DESC", args)


def latest_published(con):
    r = _ordered(con, "WHERE status = 'published'")
    return r[0] if r else None


def public_history(con):
    """Published releases only, newest first, with their notes. What every signed-in user may see."""
    return [_out(con, r) for r in _ordered(con, "WHERE status = 'published'")]


def about(con):
    """This server: the running version (from release.json and deployment facts) and its release notes, if published."""
    info = dict(V.CURRENT)
    info["display"] = V.display(info)
    r = D.row(con, "SELECT * FROM app_releases WHERE version = ? AND status = 'published'", (info["version"],))
    info["release"] = _out(con, r) if r else None
    info["categories"] = [{"value": c, "label": l} for c, l in CATEGORIES]
    return info


def suggestions(con):
    cur = latest_published(con)
    base = cur["version"] if cur else "0.0.0"
    return {"current": cur["version"] if cur else None, "next": {k: V.bump(base, k) for k in V.TYPES}}


def admin_list(con):
    rels = [_admin_extra(_out(con, r, full=False), r) for r in _ordered(con)]
    draft = next((r for r in rels if r["status"] == "draft"), None)
    running = about(con)
    return {"releases": rels, "draft": draft, **suggestions(con), "running": {k: running[k] for k in
            ("version", "display", "environment", "environment_label", "build_number", "commit_hash", "build_time")},
            "running_published": bool(running["release"]), "categories": running["categories"], "types": [{"value": k, "label": v} for k, v in TYPE_LABEL.items()]}


def admin_get(con, rid):
    r = D.row(con, "SELECT * FROM app_releases WHERE id = ?", (rid,))
    if not r:
        raise NotFound()
    o = _admin_extra(_out(con, r), r)
    o["deployments"] = D.rows(con, "SELECT ref, target, environment, status, deployed_at FROM app_deployments WHERE release_id = ? "
                                   "ORDER BY deployed_at DESC", (rid,))
    o["categories"] = [{"value": c, "label": l} for c, l in CATEGORIES]
    return o


# ---------------------------------------------------------------- writing releases
def _clean_notes(data, e):
    raw = data.get("notes") or {}
    if not isinstance(raw, dict):
        e["notes"] = "Send the notes grouped by category."
        return {}
    out, total = {}, 0
    for cat in CATEGORY_IDS:
        v = raw.get(cat) or []
        items = v.splitlines() if isinstance(v, str) else v if isinstance(v, list) else None
        if items is None:
            e[f"notes.{cat}"] = "Send a list of lines."
            continue
        clean = []
        for i, line in enumerate(items):
            t = S.clean_text(re.sub(r"^\s*[-*•]\s*", "", line) if isinstance(line, str) else line, f"notes.{cat}", e, max_len=500)
            if t and t.lower() not in ("none", "none.", "n/a", "-"):
                clean.append(t)
        total += len(clean)
        out[cat] = clean
    if total > MAX_NOTES:
        e["notes"] = f"At most {MAX_NOTES} notes per release."
    unknown = set(raw) - set(CATEGORY_IDS)
    if unknown:
        e["notes"] = "Unknown note categories: " + ", ".join(sorted(unknown))
    return out


def _clean_release(con, data, e, current_id=None):
    kind = S.clean_enum(data.get("release_type"), "release_type", e, list(V.TYPES), required=True)
    name = S.clean_text(data.get("release_name"), "release_name", e, required=True, max_len=120)
    date = S.clean_date(data.get("release_date"), "release_date", e, required=True, not_before="2020-01-01",
                        not_after=_today() + dt.timedelta(days=366))
    summary = S.clean_text(data.get("summary"), "summary", e, max_len=1000, multiline=True)
    notes = _clean_notes(data, e)
    reason = S.clean_text(data.get("manual_reason"), "manual_reason", e, max_len=300)
    if e or not kind:
        return None
    cur = latest_published(con)
    suggested = V.bump(cur["version"] if cur else "0.0.0", kind)
    wanted = (data.get("version") or "").strip().lstrip("vV") or suggested
    try:
        ver = V.fmt(V.parse(wanted))
    except ValueError as x:
        e["version"] = str(x)
        return None
    source = "suggested" if ver == suggested else "manual"
    if source == "manual":
        if cur and V.parse(ver) <= V.parse(cur["version"]):
            e["version"] = f"Versions only go up. The current release is {cur['version']}; the next {kind} release is {suggested}."
        elif V.kind_of_step(cur["version"] if cur else "0.0.0", ver) != kind:
            e["version"] = (f"{ver} is not a {kind} step from {cur['version'] if cur else '0.0.0'}. "
                            f"A {kind} release would be {suggested}" + (" (or a higher patch number)." if kind == "patch" else "."))
        elif not reason:
            e["manual_reason"] = "Say why this release does not use the suggested number."
    if D.row(con, "SELECT 1 FROM app_releases WHERE version = ? AND id IS NOT ?", (ver, current_id)):
        e["version"] = f"Version {ver} already exists. Version numbers are never reused."
    if e:
        return None
    return {"version": ver, "release_type": kind, "release_name": name, "release_date": date, "summary": summary, "notes": notes,
            "version_source": source, "manual_reason": reason if source == "manual" else None}


def _write_notes(con, rid, notes):
    con.execute("DELETE FROM app_release_notes WHERE release_id = ?", (rid,))
    for cat in CATEGORY_IDS:
        for i, t in enumerate(notes.get(cat, [])):
            con.execute("INSERT INTO app_release_notes(id, release_id, category, position, text) VALUES (?,?,?,?,?)", (D.new_id(), rid, cat, i, t))


def create(con, user, data, ip=None):
    e = {}
    with D.transaction(con):
        d = D.row(con, "SELECT version FROM app_releases WHERE status = 'draft'")
        if d:
            raise S.ValidationError({"release": f"Version {d['version']} is still a draft. Publish or discard it before starting another release."})
        c = _clean_release(con, data, e)
        if e:
            raise S.ValidationError(e)
        rid, ts = D.new_id(), D.now()
        ma, mi, pa = V.parse(c["version"])
        con.execute("INSERT INTO app_releases(id, version, major, minor, patch, release_type, release_name, release_date, summary, status, "
                    "version_source, manual_reason, created_by, created_by_name, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,'draft',?,?,?,?,?,?)",
                    (rid, c["version"], ma, mi, pa, c["release_type"], c["release_name"], c["release_date"], c["summary"], c["version_source"],
                     c["manual_reason"], user["id"], user["name"], ts, ts))
        _write_notes(con, rid, c["notes"])
        D.audit(con, user["id"], None, "release.create", "release", rid, {"version": c["version"], "type": c["release_type"],
                                                                         "version_source": c["version_source"]}, ip)
    return admin_get(con, rid)


def _draft(con, rid):
    r = D.row(con, "SELECT * FROM app_releases WHERE id = ?", (rid,))
    if not r:
        raise NotFound()
    if r["status"] != "draft":
        raise Conflict({"release": "This release is published and cannot be changed. Add a correction instead; the original stays as it was."})
    return r


def update(con, user, rid, data, ip=None):
    e = {}
    with D.transaction(con):
        r = _draft(con, rid)
        c = _clean_release(con, data, e, current_id=rid)
        if e:
            raise S.ValidationError(e)
        ma, mi, pa = V.parse(c["version"])
        con.execute("UPDATE app_releases SET version = ?, major = ?, minor = ?, patch = ?, release_type = ?, release_name = ?, release_date = ?, "
                    "summary = ?, version_source = ?, manual_reason = ?, updated_at = ? WHERE id = ?",
                    (c["version"], ma, mi, pa, c["release_type"], c["release_name"], c["release_date"], c["summary"], c["version_source"],
                     c["manual_reason"], D.now(), rid))
        _write_notes(con, rid, c["notes"])
        D.audit(con, user["id"], None, "release.update", "release", rid, {"version": [r["version"], c["version"]]}, ip)
    return admin_get(con, rid)


def publish(con, user, rid, data, ip=None):
    if data.get("confirm") is not True:
        raise S.ValidationError({"confirm": "Confirm that this release is final. Published releases cannot be changed."})
    with D.transaction(con):
        r = _draft(con, rid)
        cur = latest_published(con)
        if cur and V.parse(r["version"]) <= V.parse(cur["version"]):
            raise Conflict({"version": f"{cur['version']} was published in the meantime. Change this draft to a higher version first."})
        if cur and V.kind_of_step(cur["version"], r["version"]) != r["release_type"]:
            raise Conflict({"version": f"{r['version']} is no longer a {r['release_type']} step from {cur['version']}. Edit the draft first."})
        if r["release_date"] > _today().isoformat():
            raise S.ValidationError({"release_date": "A release can only be published on or after its release date."})
        notes = _notes(con, rid)
        if not r["summary"] and not any(notes.values()):
            raise S.ValidationError({"notes": "Add a summary or at least one release note before publishing."})
        con.execute("UPDATE app_releases SET status = 'published', published_by = ?, published_by_name = ?, published_at = ?, updated_at = ? WHERE id = ?",
                    (user["id"], user["name"], D.now(), D.now(), rid))
        D.audit(con, user["id"], None, "release.publish", "release", rid, {"version": r["version"]}, ip)
    return admin_get(con, rid)


def discard(con, user, rid, ip=None):
    """Drafts only. Published releases are history and stay."""
    with D.transaction(con):
        r = _draft(con, rid)
        if D.row(con, "SELECT 1 FROM app_deployments WHERE release_id = ?", (rid,)):
            raise Conflict({"release": "This draft is referenced by a deployment record and cannot be discarded."})
        con.execute("DELETE FROM app_release_notes WHERE release_id = ?", (rid,))
        con.execute("DELETE FROM app_releases WHERE id = ?", (rid,))
        D.audit(con, user["id"], None, "release.discard", "release", rid, {"version": r["version"]}, ip)
    return {"ok": True}


def amend(con, user, rid, data, ip=None):
    e = {}
    note = S.clean_text(data.get("note"), "note", e, required=True, max_len=1000, multiline=True)
    reason = S.clean_text(data.get("reason"), "reason", e, required=True, max_len=300)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        r = D.row(con, "SELECT * FROM app_releases WHERE id = ?", (rid,))
        if not r:
            raise NotFound()
        if r["status"] != "published":
            raise Conflict({"release": "This release is still a draft: edit it directly."})
        aid = D.new_id()
        con.execute("INSERT INTO app_release_amendments(id, release_id, note, reason, created_by, created_by_name, created_at) VALUES (?,?,?,?,?,?,?)",
                    (aid, rid, note, reason, user["id"], user["name"], D.now()))
        D.audit(con, user["id"], None, "release.amend", "release", rid, {"version": r["version"], "reason": reason}, ip)
    return admin_get(con, rid)


# ---------------------------------------------------------------- deployment registry
def _dep_out(d):
    return {**{k: d[k] for k in ("id", "ref", "application", "target", "environment", "version", "previous_version", "deployed_at", "status",
                                 "build_number", "commit_hash", "build_time", "notes", "source", "recorded_by_name", "recorded_at", "updated_at")},
            "environment_label": V.ENVIRONMENTS[d["environment"]], "status_label": DEPLOY_STATUS[d["status"]],
            "release_name": d.get("release_name")}


def deployments(con):
    rows = D.rows(con, "SELECT d.*, r.release_name FROM app_deployments d LEFT JOIN app_releases r ON r.id = d.release_id "
                       "ORDER BY d.deployed_at DESC, d.recorded_at DESC")
    out = [_dep_out(d) for d in rows]
    current = {}
    for d in out:   # newest first: the first active record per target+environment is what runs there now
        key = (d["target"], d["environment"])
        if d["status"] == "active" and key not in current:
            current[key] = d
    return {"deployments": out, "current": sorted(current.values(), key=lambda d: (d["environment"] != "production", d["target"].lower())),
            "environments": [{"value": k, "label": v} for k, v in V.ENVIRONMENTS.items()],
            "statuses": [{"value": k, "label": v} for k, v in DEPLOY_STATUS.items()],
            "versions": [{"value": r["version"], "label": f"{r['version']} – {r['release_name']}" + (" (draft)" if r["status"] == "draft" else ""),
                          "status": r["status"]} for r in _ordered(con)]}


def deployment_detail(con, did):
    d = D.row(con, "SELECT d.*, r.release_name FROM app_deployments d LEFT JOIN app_releases r ON r.id = d.release_id WHERE d.id = ?", (did,))
    if not d:
        raise NotFound()
    o = _dep_out(d)
    o["history"] = [{**h, "changes": D.jload(h.pop("changes_json"))} for h in
                    D.rows(con, "SELECT changes_json, reason, changed_by_name AS by, changed_at AS at FROM app_deployment_changes "
                                "WHERE deployment_id = ? ORDER BY changed_at", (did,))]
    return o


def _when(v, field, e, required=True):
    if v in (None, ""):
        if required:
            e[field] = "This field is required."
        return None
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(?::\d{2})?)?", s)
    try:
        when = dt.datetime.fromisoformat(f"{m.group(1)}T{m.group(2) or '00:00'}") if m else None
    except ValueError:
        when = None
    if not when:
        e[field] = "Use a date (YYYY-MM-DD) or date and time (YYYY-MM-DDTHH:MM)."
        return None
    if when > dt.datetime.now() + dt.timedelta(days=1):
        e[field] = "A deployment cannot be in the future."
        return None
    return when.isoformat(timespec="minutes")


def _clean_deployment(con, data, e, partial=False):
    out = {}
    if not partial or "target" in data:
        t = S.clean_text(data.get("target"), "target", e, required=True, max_len=80, pattern=r"[A-Za-z0-9][A-Za-z0-9 ._()&'-]{1,79}",
                         pattern_msg="Use a short name such as Server Alpha or Customer X production (letters, digits, spaces, . _ - ( ) &).")
        if t and _ADDRESSY.search(t):
            e["target"] = "Use a name, not an address. IP addresses, URLs and logins are not stored in the registry."
        out["target"] = t
    if not partial or "environment" in data:
        out["environment"] = S.clean_enum(data.get("environment"), "environment", e, list(V.ENVIRONMENTS), required=True)
    if not partial or "version" in data:
        try:
            out["version"] = V.fmt(V.parse(data.get("version")))
        except ValueError as x:
            e["version"] = str(x)
    if not partial or "deployed_at" in data:
        out["deployed_at"] = _when(data.get("deployed_at"), "deployed_at", e)
    if not partial or "status" in data:
        out["status"] = S.clean_enum(data.get("status") or ("active" if not partial else None), "status", e, list(DEPLOY_STATUS), required=True)
    for k, n, pat, msg in (("build_number", 40, r"[A-Za-z0-9._-]+", "Letters, digits, dot, dash and underscore."),
                           ("commit_hash", 40, r"[0-9a-fA-F]{7,40}", "A git commit hash: 7 to 40 hexadecimal characters."),
                           ("build_time", 40, r"[0-9T:+\-. Z]+", "An ISO date and time.")):
        if not partial or k in data:
            out[k] = S.clean_text(data.get(k), k, e, max_len=n, pattern=pat, pattern_msg=msg)
            if k == "commit_hash" and out[k]:
                out[k] = out[k].lower()
    if not partial or "notes" in data:
        n = S.clean_text(data.get("notes"), "notes", e, max_len=2000, multiline=True)
        if n and _ADDRESSY.search(n):
            e["notes"] = "Leave addresses, URLs and logins out of the notes. Ordinary users never see them, but they do not belong here."
        out["notes"] = n
    if not partial or "previous_version" in data:
        pv = data.get("previous_version")
        if pv:
            try:
                out["previous_version"] = V.fmt(V.parse(pv))
            except ValueError as x:
                e["previous_version"] = str(x)
        else:
            out["previous_version"] = None
    if out.get("version") and out.get("environment") and not e.get("version"):
        r = D.row(con, "SELECT id, status FROM app_releases WHERE version = ?", (out["version"],))
        if not r:
            e["version"] = f"{out['version']} is not in the release catalogue. Create the release first."
        elif r["status"] != "published" and out["environment"] == "production":
            e["version"] = f"{out['version']} is still a draft. Only published releases go to production."
        else:
            out["release_id"] = r["id"]
    return out


def _supersede(con, user, keep_id, target, environment, ref):
    for o in D.rows(con, "SELECT id, ref FROM app_deployments WHERE target = ? AND environment = ? AND status = 'active' AND id != ?",
                    (target, environment, keep_id)):
        con.execute("UPDATE app_deployments SET status = 'superseded', updated_at = ? WHERE id = ?", (D.now(), o["id"]))
        con.execute("INSERT INTO app_deployment_changes(id, deployment_id, changes_json, reason, changed_by, changed_by_name, changed_at) "
                    "VALUES (?,?,?,?,?,?,?)", (D.new_id(), o["id"], D.jdump({"status": ["active", "superseded"]}), f"Superseded by {ref}",
                                               user["id"], user["name"], D.now()))


def record_deployment(con, user, data, ip=None, source="manual"):
    e = {}
    c = _clean_deployment(con, data, e)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        if c["previous_version"] is None:
            prev = D.row(con, "SELECT version FROM app_deployments WHERE target = ? AND environment = ? AND status IN ('active','superseded') "
                              "AND deployed_at <= ? ORDER BY deployed_at DESC, recorded_at DESC LIMIT 1", (c["target"], c["environment"], c["deployed_at"]))
            c["previous_version"] = prev["version"] if prev else None
        n = D.row(con, "SELECT COUNT(*) AS n FROM app_deployments")["n"] + 1
        did, ref, ts = D.new_id(), f"DEP-{n:03d}", D.now()
        con.execute("INSERT INTO app_deployments(id, ref, application, target, environment, version, release_id, previous_version, deployed_at, status, "
                    "build_number, commit_hash, build_time, notes, source, recorded_by, recorded_by_name, recorded_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (did, ref, V.CURRENT["application"], c["target"], c["environment"], c["version"], c["release_id"], c["previous_version"],
                     c["deployed_at"], c["status"], c["build_number"], c["commit_hash"], c["build_time"], c["notes"], source, user["id"], user["name"], ts, ts))
        if c["status"] == "active":
            _supersede(con, user, did, c["target"], c["environment"], ref)
        D.audit(con, user["id"], None, "deployment.record", "deployment", did,
                {"ref": ref, "version": c["version"], "environment": c["environment"], "status": c["status"], "source": source}, ip)
    return deployment_detail(con, did)


def correct_deployment(con, user, did, data, ip=None):
    e = {}
    reason = S.clean_text(data.get("reason"), "reason", e, required=True, max_len=300)
    fields = {k: v for k, v in data.items() if k != "reason"}
    if not fields:
        e["deployment"] = "Nothing to change."
    c = _clean_deployment(con, fields, e, partial=True)
    if e:
        raise S.ValidationError(e)
    with D.transaction(con):
        d = D.row(con, "SELECT * FROM app_deployments WHERE id = ?", (did,))
        if not d:
            raise NotFound()
        if "version" in c and "environment" not in c:     # a version on its own is checked against the record's environment
            c2 = _clean_deployment(con, {"version": c["version"], "environment": d["environment"]}, e, partial=True)
            if e:
                raise S.ValidationError(e)
            c["release_id"] = c2["release_id"]
        changes = {k: [d[k], v] for k, v in c.items() if k in d and d[k] != v}
        if not changes:
            raise S.ValidationError({"deployment": "These values are already recorded."})
        sets = ", ".join(f"{k} = ?" for k in changes)
        con.execute(f"UPDATE app_deployments SET {sets}, updated_at = ? WHERE id = ?", (*[v[1] for v in changes.values()], D.now(), did))
        con.execute("INSERT INTO app_deployment_changes(id, deployment_id, changes_json, reason, changed_by, changed_by_name, changed_at) "
                    "VALUES (?,?,?,?,?,?,?)", (D.new_id(), did, D.jdump({k: v for k, v in changes.items() if k != "release_id"}), reason,
                                               user["id"], user["name"], D.now()))
        new = D.row(con, "SELECT * FROM app_deployments WHERE id = ?", (did,))
        if new["status"] == "active" and ("status" in changes or "target" in changes or "environment" in changes):
            _supersede(con, user, did, new["target"], new["environment"], new["ref"])
        D.audit(con, user["id"], None, "deployment.correct", "deployment", did, {"ref": d["ref"], "fields": sorted(changes), "reason": reason}, ip)
    return deployment_detail(con, did)


# ---------------------------------------------------------------- history before release management (from git)
IMPORTED_BY = "Imported from the git history"
HISTORY = [
    ("0.1.0", "minor", "Legal knowledge base and founder dashboard", "2026-12-04",
     "First version: the legal foundation for Indian private company compliance and a founder-friendly dashboard.",
     {"feature": ["Legal obligation knowledge base for private limited companies (Companies Act 2013 and rules), with sources and review status.",
                  "Founder dashboard and advanced legal workspace.", "Settings: sample data management."],
      "known_issue": ["Legal content is pending professional review."]}),
    ("0.1.1", "patch", "Theme switch and dashboard refinements", "2026-12-13", "Smaller improvements to the founder dashboard.",
     {"feature": ["Light, dark and system theme switch."], "improvement": ["Closed remaining gaps in the founder dashboard redesign."]}),
    ("0.2.0", "minor", "Company onboarding and applicability engine", "2026-12-13",
     "Companies can be onboarded and their obligations are worked out by an applicability engine.",
     {"feature": ["Company onboarding: profile, directors, shareholders and financials.", "Applicability questionnaire and assessment engine with history and reports."],
      "migration": ["Database schema v1."]}),
    ("0.2.1", "patch", "Form styling and safe script loading", "2026-12-13", None,
     {"improvement": ["Consistent styling of text inputs in account forms."],
      "bug_fix": ["Script links are versioned so a browser never mixes a new page with stale scripts."]}),
    ("0.3.0", "minor", "Compliance management", "2026-12-14", "Tasks, calendar, evidence and notifications for every applicable obligation.",
     {"feature": ["Compliance tasks with statutory due dates, status workflow and history.", "Compliance calendar with CSV, ICS and PDF export.",
                  "Evidence uploads and notifications."],
      "migration": ["Database schema v2."]}),
    ("0.4.0", "minor", "Corporate governance and document management", "2026-12-14", "Directors, meetings, resolutions and a document repository.",
     {"feature": ["Board register with appointments and resignations.", "Meetings, minutes and resolutions.", "Document repository and templates."],
      "migration": ["Database schema v3."]}),
    ("0.5.0", "minor", "Share transaction ledger and cap table", "2026-12-14", "A share ledger with a dynamic cap table.",
     {"feature": ["Share transactions: allotments, transfers, corrections and reversals.", "Dynamic cap table, snapshots and reports."],
      "migration": ["Database schema v4."]}),
    ("0.6.0", "minor", "Organisations and single sign-on", "2026-12-14",
     "Multi-tenant organisations with Keycloak sign-in, roles and company-level access.",
     {"feature": ["Organisations with users, invitations, roles and company access.", "Sign-in through Keycloak (OpenID Connect with PKCE).",
                  "New sign-in page."],
      "security": ["Tenant isolation enforced on every request; passwords are never stored by the application."],
      "breaking": ["Sign-in moved to Keycloak: existing accounts are linked to a Keycloak identity."],
      "migration": ["Database schema v5 (organisations, memberships, roles and permissions). Existing data was kept."]}),
    ("0.7.0", "minor", "Document generation engine", "2026-12-14", "Template-driven document generation with a review workflow.",
     {"feature": ["Template library with versions and a controlled review.", "Generated documents with review, signing and filing steps."],
      "migration": ["Database schema v6."], "known_issue": ["Templates still need approval by a qualified professional."]}),
    ("0.7.1", "patch", "Brand identity", "2026-12-14", None,
     {"improvement": ["New logo, favicon set and brand integration across the application."]}),
    ("0.7.2", "patch", "Security fix: request framing", "2026-12-14", None,
     {"security": ["A request body that was not read could be taken as the next request on a shared connection behind the proxy. "
                   "Such connections are now closed, and chunked request bodies are refused."]}),
    ("0.8.0", "minor", "Release management", "2026-12-14", "Versioning, release notes and a registry of deployments.",
     {"feature": ["About section with the running version, environment and build.", "Version history with release notes for every user.",
                  "Release management and deployment registry for platform administrators."],
      "improvement": ["Sign-in page layout refined."],
      "migration": ["Database schema v7: releases, release notes, corrections and deployments. Existing data is not changed."]}),    ("0.9.0", "minor", "Corporate events engine", "2026-12-14",
     "A central engine that turns corporate events into compliance tasks, documents, notifications and history.",
     {"feature": ["Corporate events: every director, meeting, resolution, share and document change is recorded as an event and "
                  "processed for compliance, documents, notifications, governance and history, with retries and an audit trail.",
                  "Corporate Events pages for each company and an events console for administrators.",
                  "Organisation switcher for platform administrators (read-only view of any organisation, audited)."],
      "improvement": ["Company dashboard redesigned as a Compliance Overview: filter toolbar, summary indicators, compliance progress "
                      "and an obligations table; works on desktop, tablet and mobile."],
      "migration": ["Database schema v8: corporate events gain a lifecycle, processing and history tables. Existing events are kept."]}),
]


def seed_history(con):
    """Once, into an empty catalogue: the releases that happened before release management existed (from git).
    Inserted as published, so the triggers protect them like any other release."""
    if D.row(con, "SELECT 1 FROM app_releases LIMIT 1"):
        return
    for ver, kind, name, date, summary, notes in HISTORY:
        rid = D.new_id()
        ma, mi, pa = V.parse(ver)
        con.execute("INSERT INTO app_releases(id, version, major, minor, patch, release_type, release_name, release_date, summary, status, version_source, "
                    "created_by_name, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,'draft','imported',?,?,?)",
                    (rid, ver, ma, mi, pa, kind, name, date, summary, IMPORTED_BY, D.now(), D.now()))
        _write_notes(con, rid, {c: notes.get(c, []) for c in CATEGORY_IDS})
        con.execute("UPDATE app_releases SET status = 'published', published_by_name = ?, published_at = ? WHERE id = ?", (IMPORTED_BY, f"{date}T00:00:00+00:00", rid))
