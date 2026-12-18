/* =====================================================================================
   Phase 3 – compliance management (account mode only). Loaded before app.js; attached by phase2.js.
   Every task, deadline, status, colour and count shown here comes from the server (server/tasks.py,
   server/calendar_svc.py). The browser never works out a legal deadline or decides applicability.
   ===================================================================================== */
(() => {
const plainRef = v => String(v).replace(/\s*\b(?:TH|DL|OB|PEN)-[A-Z0-9-]+(?:\s*\/\s*(?:TH|DL|OB|PEN)-[A-Z0-9-]+)*/g, '').trim();   // internal rule codes are not shown
const P3 = window.P3 = {};
let X = null, L = null;
const C = {};                                   // company id -> {dash, dashKey, list, listKey, opts, task: {}, hist, docs, members, cal: {}}
const F = {dash: {}, list: {status: 'open'}, cal: {}, hist: ''};
const N = {unread: 0, items: null, prefs: null, timer: null};
let JOBS = null, JOBTASKS = null;
const MAX_BYTES = 10 * 1024 * 1024;
const EXT = ['pdf', 'docx', 'xlsx', 'jpg', 'jpeg', 'png'];

/* ---------------- attach & hooks ---------------- */
P3.attach = (ctx, lib) => {
 X = ctx; L = lib;
 const settings = X.V.settings;                 // Phase 2 settings view, extended below
 Object.assign(X.V, VIEWS);
 window.CALV?.attach(X, L, {need, cur, opts, qs, F, dS, dL, statusPill, priPill, loading});   // site/calendar.js
 X.V.settings = () => settings() + settingsExtra();
 const P2 = window.P2;
 P2.badge = id => id === 'compliance' ? (cur()?.dash?.counts.action_required || 0) : 0;
 P2.navOf = r => ({task: 'compliance'}[r] || r);
 P2.afterNav = drawBell;
 poll();
};
const ALIAS = {obligations: 'compliance', deadlines: 'calendar', completed: 'compliance', documents: 'my-documents', records: 'my-documents'};
P3.alias = r => {
 if (!ALIAS[r]) return r;
 if (r === 'completed') F.list = {status: 'completed'};
 history.replaceState(null, '', '#' + ALIAS[r]);
 return ALIAS[r];
};
function poll(){
 const tick = () => { if (window.P2.user && document.visibilityState !== 'hidden') loadUnread(); };
 clearInterval(N.timer); N.timer = setInterval(tick, 60000);
 document.addEventListener('visibilitychange', tick);
 setTimeout(tick, 400);
}
async function loadUnread(){
 try { const r = await L.api('GET', '/api/notifications?limit=1'); if (r.unread !== N.unread){ N.unread = r.unread; drawBell(); } } catch (e) {}
}
function drawBell(){
 if (!window.P2.user) return;
 let b = document.getElementById('bell');
 if (!b){ b = document.createElement('a'); b.id = 'bell'; b.href = '#notifications'; b.className = 'bell'; (document.getElementById('tbell') || document.querySelector('.co'))?.append(b); }   // top bar (site/orgswitch.js) when present
 b.innerHTML = `${X.ic('bell')}<span>Notifications</span>${N.unread ? `<span class="n" aria-label="${N.unread} unread">${N.unread}</span>` : ''}`;
 b.title = N.unread ? `Notifications: ${N.unread} unread` : 'Notifications';
 b.classList.toggle('on', location.hash === '#notifications');
}

/* ---------------- data ---------------- */
const cur = () => { const c = X.CUR(); return c ? (C[c.id] ||= {task: {}, cal: {}}) : null; };
const qs = o => { const p = Object.entries(o).filter(([, v]) => v !== '' && v != null); return p.length ? '?' + p.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&') : ''; };
const loading = '<p class="mute">Loading…</p>';
/* Fetch once per key; re-render when it arrives. Returns the cached value (or undefined while loading). */
function need(d, slot, key, path, pick = x => x){
 if (d[slot + 'Key'] === key && d[slot] !== undefined) return d[slot];
 if (d[slot + 'Loading'] === key) return d[slot + 'Key'] === key ? d[slot] : undefined;
 d[slot + 'Loading'] = key;
 L.api('GET', path).then(r => { d[slot] = pick(r); d[slot + 'Key'] = key; }).catch(e => { d[slot] = null; d[slot + 'Key'] = key; d[slot + 'Err'] = e; if (e.status !== 401) X.toast(e.message, 'err'); })
  .finally(() => { d[slot + 'Loading'] = null; X.render(); });
 return undefined;
}
P3.invalidate = cid => invalidate(cid);
function invalidate(cid){ const d = C[cid]; if (!d) return; for (const k of Object.keys(d)) if (!['task', 'cal'].includes(k)) delete d[k]; d.task = {}; d.cal = {}; }
async function after(cid, msg){ invalidate(cid); if (msg) X.toast(msg, 'ok'); await loadUnread(); X.render(); }
function opts(c){
 const d = cur();
 return need(d, 'opts', 'o', `/api/companies/${c.id}/tasks?status=__none`, r => ({...r.filters, role: r.role}));
}

/* ---------------- formatting ---------------- */
const esc = v => X.esc(v);
const dS = s => { if (!s) return '—'; s = String(s); if (s.length > 10 && s.includes('T')) { const d = new Date(s); if (!isNaN(d)) s = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; } return X.fmtS(X.pd(s.slice(0, 10))); };   // timestamps are UTC: show the local date
const dL = s => s ? X.fmt(X.pd(s.slice(0, 10))) : '—';
const ago = s => { if (!s) return ''; if (s.length <= 10) return dS(s); const t = new Date(s); return isNaN(t) ? dS(s) : `${X.fmtS(t)} ${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`; };
const daysTo = s => Math.round((X.pd(s) - X.TODAY) / 864e5);
const PILL = {overdue: 'red', confirm: '', completed: 'gr', not_required: '', waiting_for_documents: 'or', ready_for_review: 'or', in_progress: 'blu', not_started: ''};
const PRI = {high: 'red', medium: 'or', low: ''};
const MANUAL = [['not_started', 'Not started'], ['in_progress', 'In progress'], ['waiting_for_documents', 'Waiting for documents'], ['ready_for_review', 'Ready for review']];
const dot = (r, win = 30) => r.status === 'completed' ? 'done' : r.status === 'not_required' ? 'later' : r.display_status === 'overdue' ? 'over'
 : r.display_status === 'confirm' ? 'confirm' : r.authority !== 'authoritative' ? 'review' : r.due_date && daysTo(r.due_date) <= win ? 'soon' : 'later';
function dueText(r){
 if (r.status === 'completed') return `Done ${dS(r.completed_on)}${r.is_simulated ? ' (simulated)' : ''}`;
 if (r.status === 'not_required') return 'Not required';
 if (r.authority === 'information_required') return 'Information needed';
 if (r.authority === 'professional_review') return 'Ask a professional';
 if (r.due_date){
  const n = daysTo(r.due_date);
  if (r.display_status === 'confirm') return `Confirm done · was due ${dS(r.due_date)}`;
  return n < 0 ? `Overdue · ${dS(r.due_date)}` : n === 0 ? 'Due today' : n <= 30 ? `${dS(r.due_date)} · ${n} day${n === 1 ? '' : 's'}` : dS(r.due_date);
 }
 return {needs_event_date: 'Date needed from you', no_fixed_date: 'Ongoing', review_required: 'Date to be confirmed'}[r.deadline_state] || '—';
}
const statusPill = r => `<span class="pill ${PILL[r.display_status] ?? ''}">${esc(r.status_label)}</span>`;
const priPill = r => `<span class="pill ${PRI[r.priority] ?? ''}">${esc(r.priority_label)}</span>`;
const sub = r => [r.period_label, r.assignee ? `Assigned to ${r.assignee}` : null].filter(Boolean).join(' · ');
const taskRow = (r, opt = {}) => `<li class="row"><span class="dot ${dot(r)}"></span><div><div class="t"><a href="#task/${esc(r.id)}" class="tl">${esc(r.title)}</a>${r.is_simulated ? ' <span class="pill">Simulated</span>' : ''}</div><div class="s">${esc(sub(r) || r.category_label)}</div></div>
 <span class="due ${dot(r)}">${esc(dueText(r))}</span><span class="acts"><a class="btn sm" href="#task/${esc(r.id)}">View Details</a>${opt.update && r.status !== 'completed' && r.status !== 'not_required' && r.authority === 'authoritative' ? ` <button class="btn sm" data-p3="status" data-id="${esc(r.id)}" data-st="${esc(r.status)}">Update Status</button>` : ''}</span></li>`;
const taskList = P3.taskList = (arr, empty, opt) => arr?.length ? `<ul class="list">${arr.map(r => taskRow(r, opt)).join('')}</ul>` : `<p class="empty">${esc(empty)}</p>`;
const fsel = (name, label, options, val, all = 'All') => `<label>${esc(label)}<select data-p3f="${name}"><option value="">${esc(all)}</option>${options.map(o => `<option value="${esc(o.value)}" ${String(val ?? '') === String(o.value) ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select></label>`;
function filterBar(scope, o, withCompany){
 const f = F[scope], S = X.getS();
 const fy = (o?.financial_years || []).map(v => ({value: v, label: `FY ${v}`}));
 return `<div class="toolbar filters" data-scope="${scope}">
  ${withCompany ? `<label>Company<select data-p3co>${S.companies.map(c => `<option value="${esc(c.id)}" ${c.id === S.current ? 'selected' : ''}>${esc(c.name)}${c.sample ? ' (sample)' : ''}</option>`).join('')}</select></label>` : ''}
  ${fsel('financial_year', 'Financial year', fy, f.financial_year)}${fsel('category', 'Category', o?.categories || [], f.category)}
  ${fsel('status', 'Status', o?.statuses || [], f.status)}${fsel('priority', 'Priority', o?.priorities || [], f.priority)}
  ${Object.values(f).some(Boolean) ? `<button class="btn sm ghost" data-p3="reset" data-scope="${scope}">Clear filters</button>` : ''}</div>`;
}
const demoNote = c => c.sample ? '<p class="sm mute">Sample company: completions marked “Simulated” are fictional and no filing was made with the MCA.</p>' : '';
const NOT_FILING = 'We help you track what needs doing. We do not file anything with the Ministry of Corporate Affairs (MCA) or any other authority for you. Filing is done by your company, usually through your CA or CS, on the MCA portal.';

/* ---------------- views ---------------- */
const VIEWS = {};

/* ---- Compliance workspace (VIEWS.home) ----
   Presentation only. Counts, progress and the "needs attention" ranking come from GET /dashboard; the obligations table
   is GET /tasks with the same server filters, so the summary and the table always agree. Search, the assignee filter and
   column sorting only narrow or reorder rows the server returned: they never change a count. */
const WS_SORT = 'status';                       // default: what needs doing first (overdue … completed), then by due date
const WS = {q: '', assignee: '', sort: WS_SORT, dir: 'asc', view: 'all', byId: {}};
const PRI_RANK = {high: 0, medium: 1, low: 2};
const ST_RANK = {overdue: 0, confirm: 1, waiting_for_documents: 2, ready_for_review: 3, in_progress: 4, not_started: 5, completed: 6, not_required: 7};
const canUpd = r => r.status !== 'completed' && r.status !== 'not_required' && r.authority === 'authoritative';
/* The same rule the server enforces (access.can_update_task), read from the permissions the server sent for this company. */
const canEdit = r => canUpd(r) && (window.P2.can('compliance.update')
 || (window.P2.can('compliance.update_assigned') && !!r.assigned_user_id && r.assigned_user_id === window.P2.user?.id));
const readOnly = () => !!window.P2.platformView?.();
const DOTS = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>';
const initials = n => String(n).split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('');

VIEWS.home = () => {
 const c = X.CUR(); if (!c) return window.P2.homeEmpty();
 closeMenu();
 const d = cur(), o = opts(c), fk = JSON.stringify(F.dash);
 const dash = need(d, 'dash', fk, `/api/companies/${c.id}/dashboard${qs(F.dash)}`);
 const list = need(d, 'wsl', fk, `/api/companies/${c.id}/tasks${qs(F.dash)}`, r => r.tasks);
 const docs = need(d, 'docs', 'd', `/api/companies/${c.id}/evidence`);
 const fy = F.dash.financial_year ? `FY ${F.dash.financial_year}` : 'All financial years';
 const P2 = window.P2, ro = readOnly(), viewOnly = !P2.can('compliance.update') && !P2.can('compliance.update_assigned');
 const ex = k => `/api/companies/${esc(c.id)}/calendar/export.${k}${esc(qs(F.dash))}`;
 const head = `<header class="phead">
  <div class="pmain"><div class="ptitle"><h1>Compliance</h1>${ro ? '<span class="rotag" title="You are viewing this organisation as a platform administrator. Nothing can be changed here.">Platform view · read-only</span>' : viewOnly ? '<span class="rotag" title="Your role can view compliance obligations but not change them.">View only</span>' : ''}</div>
   <dl class="pctx"><div><dt>Company</dt><dd>${esc(c.name)}${c.sample ? ' <span class="pill">Sample</span>' : ''}</dd></div><div><dt>Financial year</dt><dd>${esc(fy)}</dd></div></dl></div>
  <div class="pacts"><details class="xmenu"><summary class="btn sm">Export</summary><div class="xm" role="menu" aria-label="Export obligations">
    <a role="menuitem" href="${ex('csv')}">Spreadsheet (CSV)</a><a role="menuitem" href="${ex('pdf')}">Report (PDF)</a><span class="xmn">Uses the filters below.</span></div></details>
   <a class="btn sm pri" href="#compliance">View all obligations</a></div></header>`;
 if (!dash) return `<div class="dash">${head}${dash === null ? '<p class="empty">Could not load the compliance summary.</p>' : loading}</div>`;
 const k = dash.counts, p = dash.progress, w = dash.due_soon_days;
 const met = (cls, label, n, hint, href, attrs = '') => `<a class="met ${cls}${n ? '' : ' zero'}" href="${href}" ${attrs} title="${esc(hint)}"><b>${n}</b><span>${esc(label)}</span></a>`;
 const summary = `<section class="band" aria-label="Compliance summary">
  <div class="mets">${met('m-ne', 'Total obligations', dash.total, 'Every task for the selected filters, including ones no longer required', '#compliance', 'data-p3="goto-list" data-status=""')}
   ${met('m-or', 'Need action', k.action_required, 'Overdue, due soon, to confirm or needing input', '#compliance')}
   ${met('m-amb', 'Due soon', k.due_soon, `Due in the next ${w} days`, '#calendar')}
   ${met('m-red', 'Overdue', k.overdue, 'Past the due date, not yet done', '#compliance', 'data-p3="goto-list" data-status="overdue"')}
   ${met('m-gr', 'Completed', k.completed, 'Marked done by your team', '#compliance', 'data-p3="goto-list" data-status="completed"')}</div>
  <div class="prog2"><div class="ph"><h2>Compliance progress</h2><b>${p.percent}% complete</b></div>
   <div class="bar" role="progressbar" aria-valuenow="${p.percent}" aria-valuemin="0" aria-valuemax="100" aria-label="Compliance progress"><i style="width:${p.percent}%"></i></div>
   <p class="pcnt">${p.completed} of ${p.relevant} obligations completed for this financial year</p>
   <details><summary>How we calculate this</summary><p class="mute">${esc(p.method)} Completion is what your team reports; it is not a verification or a government filing confirmation.</p></details></div></section>`;
 return `<div class="dash">${head}${summary}
 ${workspace(c, o, dash, list)}
 <div class="mini3">
  <section class="card"><div class="sech"><h2>Upcoming deadlines</h2><a class="sm" href="#calendar">Calendar</a></div>${miniList(dash.upcoming, 'No dated deadlines ahead.')}</section>
  <section class="card"><div class="sech"><h2>Recently completed</h2><a class="sm" href="#history">History</a></div>${miniList(dash.recently_completed, 'Nothing completed yet.')}</section>
  <section class="card"><div class="sech"><h2>Recent documents</h2><a class="sm" href="#my-documents">All documents</a></div>
   ${docs === undefined ? loading : docs?.documents.length ? `<ul class="list">${docs.documents.slice(0, 5).map(docRow).join('')}</ul>` : '<p class="empty">No documents uploaded yet. Add them from a task.</p>'}</section>
 </div>
 <div class="wnav"><a class="sm" href="#learn">Learn about company law</a></div>
 ${demoNote(c)}<p class="note">${esc(NOT_FILING)} Guidance comes from the Companies Act, 2013 as researched on 4 December 2026, awaiting review by a Company Secretary. It is not legal advice.</p></div>`;
};
const miniList = (arr, empty) => arr?.length ? `<ul class="mlist">${arr.map(r => `<li><a href="#task/${esc(r.id)}" class="tl">${esc(r.title)}</a>${r.is_simulated ? ' <span class="pill">Simulated</span>' : ''}<span class="due ${dot(r)}">${esc(dueText(r))}</span></li>`).join('')}</ul>` : `<p class="empty">${esc(empty)}</p>`;

function workspace(c, o, dash, list){
 const k = dash.counts, attn = WS.view === 'attn';
 const base = attn ? dash.attention : list;
 const names = [...new Set((list || []).map(r => r.assignee).filter(Boolean))].sort((a, b) => a.localeCompare(b));
 if (WS.assignee && WS.assignee !== '__none' && !names.includes(WS.assignee)) WS.assignee = '';
 const rows = base ? sortRows(base.filter(match)) : base;
 WS.byId = Object.fromEntries((rows || []).map(r => [r.id, r]));
 const f = F.dash, fyo = (o?.financial_years || []).map(v => ({value: v, label: `FY ${v}`}));
 const tsel = (name, label, options, all) => `<label class="tf${f[name] ? ' on' : ''}"><span class="vh">${esc(label)}</span><select data-p3f="${name}" title="${esc(label)}"><option value="">${esc(all)}</option>${options.map(x => `<option value="${esc(x.value)}" ${String(f[name] ?? '') === String(x.value) ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label>`;
 const any = Object.values(f).some(Boolean) || WS.q || WS.assignee;
 const tool = `<div class="wstool filters" data-scope="dash" role="search" aria-label="Filter obligations">
  <label class="tq"><span class="vh">Search obligations</span><input type="search" id="wsq" data-p3q placeholder="Search obligations" value="${esc(WS.q)}" maxlength="100" autocomplete="off"></label>
  ${tsel('financial_year', 'Financial year', fyo, 'All financial years')}${tsel('category', 'Category', o?.categories || [], 'All categories')}
  ${tsel('status', 'Status', o?.statuses || [], 'All statuses')}${tsel('priority', 'Priority', o?.priorities || [], 'All priorities')}
  <label class="tf${WS.assignee ? ' on' : ''}"><span class="vh">Assignee</span><select data-p3a title="Assignee"><option value="">All assignees</option><option value="__none" ${WS.assignee === '__none' ? 'selected' : ''}>Unassigned</option>${names.map(n => `<option ${WS.assignee === n ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></label>
  ${any ? '<button type="button" class="btn sm ghost" data-p3="reset" data-scope="dash">Clear filters</button>' : ''}</div>`;
 const seg = `<span class="seg" role="group" aria-label="Show">${[['all', 'All obligations'], ['attn', 'Needs attention']].map(([v, l]) => `<button type="button" data-p3="wsview" data-v="${v}" aria-pressed="${WS.view === v}">${l}</button>`).join('')}</span>`;
 const shown = rows ? rows.length : 0, of = base ? base.length : 0;
 return `<section class="ws card" id="attn" aria-labelledby="wsh">
  <div class="wsh"><div><h2 id="wsh">Compliance obligations</h2><p class="wsc">${dash.total} obligation${dash.total === 1 ? '' : 's'} · <span class="${k.overdue ? 'cr' : ''}">${k.overdue} overdue</span> · <span class="${k.due_soon ? 'ca' : ''}">${k.due_soon} due soon</span> (next ${dash.due_soon_days} days)</p></div>${seg}</div>
  ${tool}
  ${rows === undefined ? `<div class="wsbody">${loading}</div>` : rows === null ? '<p class="empty">Could not load the obligations.</p>' : rows.length ? obTable(rows) : `<p class="empty">${attn && !base.length ? 'Nothing needs your attention right now.' : 'No obligations match these filters.'}${any && !(attn && !base.length) ? ' <button type="button" class="btn sm ghost" data-p3="reset" data-scope="dash">Clear filters</button>' : ''}</p>`}
  <div class="wsfoot"><span>${rows ? attn ? `The ${of} most urgent of ${k.action_required} needing action, ranked by due date and priority${shown !== of ? ` · ${shown} match your search` : ''}` : `Showing ${shown} of ${of}` : ''}</span><a href="#compliance">Open My Compliance</a></div></section>`;
}
function match(r){
 if (WS.assignee === '__none' ? !!r.assignee : WS.assignee && r.assignee !== WS.assignee) return false;
 const q = WS.q.trim().toLowerCase(); if (!q) return true;
 return [r.title, r.category_label, r.period_label, r.assignee, r.status_label, r.priority_label].some(v => v && String(v).toLowerCase().includes(q));
}
function sortRows(arr){
 const m = WS.dir === 'desc' ? -1 : 1;
 const key = {title: r => r.title.toLowerCase(), due: r => r.due_date || '9999-99-99', priority: r => PRI_RANK[r.priority] ?? 9, status: r => ST_RANK[r.display_status] ?? 9}[WS.sort];
 return arr.map((r, i) => [r, i]).sort(([a, i], [b, j]) => { const x = key(a), y = key(b); return x < y ? -m : x > y ? m : i - j; }).map(([r]) => r);
}
/* Obligations table. Clicking a row or its name opens the existing task page; the ⋯ menu holds the row's other actions. */
const SORTABLE = {title: 1, due: 1, priority: 1, status: 1};
const th = (k, l, cls = '') => {
 if (!SORTABLE[k]) return `<th class="${cls}">${l}</th>`;
 const on = WS.sort === k, dir = on ? WS.dir : '';
 return `<th class="${cls}" aria-sort="${on ? (dir === 'asc' ? 'ascending' : 'descending') : 'none'}"><button type="button" class="sorth${on ? ' on' : ''}" data-p3="sort" data-k="${k}">${l}<i class="sa ${dir}" aria-hidden="true"></i></button></th>`;
};
const prio = r => `<span class="prio p-${esc(r.priority)}"><i aria-hidden="true"></i>${esc(r.priority_label)}</span>`;
const dueCell = r => {
 if (!r.due_date || r.status === 'completed' || r.status === 'not_required' || r.authority !== 'authoritative') return `<span class="due ${dot(r)}">${esc(dueText(r))}</span>`;
 const n = daysTo(r.due_date);
 const rel = r.display_status === 'confirm' ? 'Confirm done' : n < 0 ? `${-n} day${n === -1 ? '' : 's'} overdue` : n === 0 ? 'Due today' : `in ${n} day${n === 1 ? '' : 's'}`;
 return `<span class="due ${dot(r)}">${esc(dS(r.due_date))}</span><small class="${dot(r)}">${esc(rel)}</small>`;
};
const obTable = rows => `<div class="scroll"><table class="stack obt"><thead><tr>${th('title', 'Obligation', 'obn')}${th('category', 'Category')}${th('due', 'Due date')}${th('assignee', 'Assignee')}${th('priority', 'Priority')}${th('status', 'Status')}<th class="rmc"><span class="vh">Actions</span></th></tr></thead><tbody>
 ${rows.map(r => `<tr class="wr ${dot(r)}" data-href="#task/${esc(r.id)}"><td data-l="Obligation" class="obn"><a href="#task/${esc(r.id)}" class="tl" title="${esc(r.title)}">${esc(r.title)}</a>${r.is_simulated || r.period_label || r.hold_reason ? `<small>${esc([r.is_simulated ? 'Simulated' : '', r.period_label, r.hold_reason ? 'On hold' : ''].filter(Boolean).join(' · '))}</small>` : ''}</td>
  <td data-l="Category" class="cat">${esc(r.category_label)}</td><td data-l="Due date" class="dd">${dueCell(r)}</td>
  <td data-l="Assignee">${r.assignee ? `<span class="who"><i aria-hidden="true">${esc(initials(r.assignee))}</i><span>${esc(r.assignee)}</span></span>` : '<span class="mute">Unassigned</span>'}</td>
  <td data-l="Priority">${prio(r)}</td><td data-l="Status">${statusPill(r)}</td>
  <td class="rmc"><button type="button" class="rmb" data-p3="rowmenu" data-id="${esc(r.id)}" aria-haspopup="menu" aria-expanded="false" aria-label="Actions for ${esc(r.title)}">${DOTS}</button></td></tr>`).join('')}</tbody></table></div>`;

/* Row action menu: one floating element in <body>, so the table's scroll container cannot clip it. */
let MENU = null;
function closeMenu(focus){
 if (!MENU) return;
 const b = MENU.btn; MENU.el.remove(); MENU = null;
 if (b?.isConnected){ b.setAttribute('aria-expanded', 'false'); if (focus) b.focus(); }
}
function openMenu(btn){
 const r = WS.byId[btn.dataset.id]; if (!r) return;
 if (MENU?.btn === btn){ closeMenu(true); return; }
 closeMenu();
 const el = document.createElement('div');
 el.className = 'rmenu'; el.setAttribute('role', 'menu'); el.setAttribute('aria-label', `Actions for ${r.title}`);
 el.innerHTML = `<a role="menuitem" href="#task/${esc(r.id)}">Open details</a>
  ${canEdit(r) ? `<button role="menuitem" type="button" data-p3="status" data-id="${esc(r.id)}" data-st="${esc(r.status)}">Update status…</button>` : ''}
  ${canUpd(r) && !canEdit(r) ? `<p class="rmn">${readOnly() ? 'Platform view is read-only: status cannot be changed here.' : 'Only the assignee, a compliance manager or an administrator can change this.'}</p>` : ''}`;
 document.body.append(el);
 const b = btn.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight;
 const top = b.bottom + 4 + h > innerHeight - 8 ? b.top - h - 4 : b.bottom + 4;
 el.style.top = `${Math.max(8, top)}px`; el.style.left = `${Math.max(8, Math.min(b.right - w, innerWidth - w - 8))}px`;
 btn.setAttribute('aria-expanded', 'true');
 MENU = {el, btn};
 el.querySelector('[role=menuitem]')?.focus();
 el.addEventListener('keydown', e => {
  const items = [...el.querySelectorAll('[role=menuitem]')], i = items.indexOf(document.activeElement);
  if (e.key === 'Escape'){ e.preventDefault(); closeMenu(true); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp'){ e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus(); }
  else if (e.key === 'Tab') closeMenu(true);
 });
}
addEventListener('resize', () => closeMenu());
addEventListener('scroll', e => { if (MENU && !MENU.el.contains(e.target)) closeMenu(); }, true);
addEventListener('hashchange', () => closeMenu());
document.addEventListener('click', e => {
 if (MENU && !MENU.el.contains(e.target) && !MENU.btn.contains(e.target)) closeMenu();
 else if (MENU && e.target.closest('.rmenu [role=menuitem]')) setTimeout(() => closeMenu(), 0);
 for (const x of document.querySelectorAll('details.xmenu[open]')) if (!x.contains(e.target)) x.open = false;
 const tr = e.target.closest?.('tr[data-href]');
 if (tr && window.P2?.on && !e.target.closest('a,button,input,select,label,summary') && !String(getSelection()).trim()) location.hash = tr.dataset.href.slice(1);
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') for (const x of document.querySelectorAll('details.xmenu[open]')){ x.open = false; x.querySelector('summary').focus(); } });
document.addEventListener('input', e => {
 const t = e.target; if (!t.matches?.('[data-p3q]') || !window.P2?.on || !X) return;
 WS.q = t.value; const pos = t.selectionStart;
 X.render();
 const n = X.$('#wsq'); if (n){ n.focus(); try { n.setSelectionRange(pos, pos); } catch (x) {} }
});
const docRow = e => `<li class="row docr"><span class="ft">${esc(e.file_type.toUpperCase())}</span><div><div class="t">${esc(e.file_name)}${e.is_sample ? ' <span class="pill">Sample</span>' : ''}</div><div class="s">${esc(e.category_label || '')}${e.task_title ? ' · ' + esc(e.task_title) : ''}</div></div>
 <span class="sm mute">${esc(dS(e.uploaded_at))}</span><span class="acts">${['pdf', 'png', 'jpg'].includes(e.file_type) ? `<a class="btn sm" href="/api/companies/${esc(X.CUR().id)}/evidence/${esc(e.id)}/preview" target="_blank" rel="noopener">Preview</a> ` : ''}<a class="btn sm" href="/api/companies/${esc(X.CUR().id)}/evidence/${esc(e.id)}/download">Download</a></span></li>`;

VIEWS.compliance = () => {
 const c = X.CUR(), d = cur(), o = opts(c);
 const list = need(d, 'list', JSON.stringify(F.list), `/api/companies/${c.id}/tasks${qs(F.list)}`, r => r.tasks);
 const canSync = !!window.P2?.can('compliance.update');
 return `<h1>My Compliance</h1><p class="lede">Every task your company needs to do, worked out from your <a href="#assessment">applicability assessment</a>.</p>
 ${filterBar('list', o)}
 <section class="card">${list === undefined ? loading : list?.length ? `<div class="scroll"><table class="stack tasks"><thead><tr><th>Task</th><th>Category</th><th>Due</th><th>Priority</th><th>Status</th><th><span class="vh">Action</span></th></tr></thead><tbody>
 ${list.map(r => `<tr><td data-l="Task"><a href="#task/${esc(r.id)}" class="tl">${esc(r.title)}</a>${r.is_simulated ? ' <span class="pill">Simulated</span>' : ''}${r.period_label ? `<div class="sm mute">${esc(r.period_label)}</div>` : ''}${r.hold_reason ? `<div class="sm mute">On hold: ${esc(r.hold_reason)}</div>` : ''}</td>
  <td data-l="Category">${esc(r.category_label)}</td><td data-l="Due" class="due ${dot(r)}">${esc(dueText(r))}</td><td data-l="Priority">${priPill(r)}</td><td data-l="Status">${statusPill(r)}</td>
  <td><a class="btn sm" href="#task/${esc(r.id)}">${r.status === 'completed' || r.status === 'not_required' ? 'View' : 'Open'}</a></td></tr>`).join('')}</tbody></table></div>
  <p class="sm mute" style="margin-top:10px">${list.length} task${list.length === 1 ? '' : 's'} shown.</p>` : '<p class="empty">No tasks match these filters.</p>'}</section>
 <div class="wnav"><span class="sm mute">Tasks are created and updated automatically when your company information changes.</span>${canSync ? '<button class="btn sm" data-p3="sync">Check for new tasks now</button>' : ''}</div>
 ${demoNote(c)}`;
};

/* ---- task detail ---- */
VIEWS.task = () => {
 const c = X.CUR(), d = cur(), id = X.arg();
 if (!id) return VIEWS.compliance();
 const t = need(d.task, id, 'x', `/api/companies/${c.id}/tasks/${encodeURIComponent(id)}`);
 if (!window.P3.CATS && !window.P3.catsLoading){ window.P3.catsLoading = true; allCats().then(() => X.render()).catch(() => {}).finally(() => { window.P3.catsLoading = false; }); }
 if (t === undefined) return loading;
 if (!t) return `<h1>Task not found</h1><p class="lede">This task does not belong to the selected company, or it no longer exists.</p><a class="btn" href="#compliance">Back to My Compliance</a>`;
 const r = t.task, pm = t.permissions, open = !['completed', 'not_required'].includes(r.status), auth = r.authority === 'authoritative';
 const comp = t.completion, verified = comp.verification_status === 'professionally_verified';
 const anchors = t.deadline.enterable_anchors || [];
 const anchorLabel = a => t.deadline.steps.find(s => s.anchor === a)?.anchor_label || 'the event date';
 const ev = t.evidence.filter(e => !e.deleted_at && !e.superseded_at), req = t.evidence_requirement;
 const kd = (l, v) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`;
 return `<div class="tdet"><nav class="crumb" aria-label="Breadcrumb"><a href="#home">Compliance</a><span aria-hidden="true">/</span><a href="#compliance">My Compliance</a><span aria-hidden="true">/</span><span aria-current="page">${esc(r.title)}</span></nav>
 <header class="thead"><h1>${esc(r.title)}</h1>
  <div class="pills">${statusPill(r)} ${priPill(r)} <span class="pill">${esc(r.category_label)}</span>${r.is_simulated ? ' <span class="pill">Simulated (sample data)</span>' : ''}${window.P2.platformView?.() ? ' <span class="rotag">Platform view · read-only</span>' : ''}</div></header>
 ${r.hold_reason ? `<div class="banner">On hold: ${esc(r.hold_reason)}</div>` : ''}
 ${!auth ? `<div class="banner">${r.authority === 'information_required' ? 'We need more information before we can tell whether, and when, this applies. ' : 'This depends on an interpretation a professional (CA or CS) should confirm. '}It is listed so it is not forgotten; it has no deadline yet and cannot be marked complete. ${(t.legal.missing_information || []).map(m => `${esc(m.label)} (${L.fixLink(m.provide)})`).join('; ')}</div>` : ''}
 ${r.status === 'not_required' ? `<div class="banner sec0">Not required${r.status_reason ? ': ' + esc(r.status_reason) : ''}.</div>` : ''}

 <div class="tgrid"><div class="tmain card">
 ${t.description ? `<section class="tsec"><h2>Description</h2><p>${esc(t.description)}</p></section>` : ''}

 ${open && auth && anchors.length ? `<section class="tsec"><h2>Dates we need from you</h2><p class="sm mute">The deadline is counted from these dates. Enter them when the event happens.</p>
  <form data-p3form="event" data-id="${esc(r.id)}" class="evf">${anchors.map(a => `<label class="fld"><span>${esc(cap(anchorLabel(a)))}</span><input type="date" name="${esc(a)}" value="${esc(t.deadline.anchors?.[a] || '')}" max="${X.iso(new Date(X.TODAY.getFullYear() + 2, 11, 31))}" required></label>`).join('')}
  <div class="ferr"></div><button class="btn" ${pm.can_update ? '' : 'disabled'}>Save date</button></form></section>` : ''}

 <section class="tsec"><h2>What You Need to Do</h2>
  ${t.instructions.length ? `<ol class="steps">${t.instructions.map(s => `<li>${esc(s)}</li>`).join('')}</ol>` : ''}
  ${t.consequence ? `<p class="sm"><b>If it is missed:</b> ${esc(t.consequence)}</p>` : ''}
  <p class="sm mute">${esc(NOT_FILING)}</p></section>

 <section class="tsec"><div class="sech"><h2>Documents</h2>${pm.can_manage && auth && open ? `<button class="btn sm ghost" data-p3="policy" data-id="${esc(r.id)}" data-policy="${req.policy === 'required' ? 'optional' : 'required'}">${req.policy === 'required' ? 'Make evidence optional' : 'Require evidence'}</button>` : ''}</div>
  ${t.required_documents.length ? `<h3>Checklist</h3><ul class="checklist">${t.required_documents.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
  <h3 style="margin-top:14px">Evidence of completion</h3>
  <p class="sm ${req.policy === 'required' && req.missing.length && open ? '' : 'mute'}">${req.policy === 'required' ? `Before marking this complete, upload one of: ${esc(req.categories.map(x => x.label).join('; '))}.` : 'Uploading evidence is optional for this task, but recommended.'}
   ${req.policy === 'required' && open && req.missing.length === req.categories.length ? '<span class="pill or">Not uploaded yet</span>' : ''}</p>
  ${ev.length ? `<div class="scroll"><table class="stack"><thead><tr><th>File</th><th>Type</th><th>Description</th><th>Uploaded</th><th></th></tr></thead><tbody>${ev.map(e => `<tr>
   <td data-l="File">${esc(e.file_name)}${e.is_sample ? ' <span class="pill">Sample</span>' : ''}<div class="sm mute">${esc(size(e.file_size))}${e.verification_status === 'verified' ? ' · verified' : e.verification_status === 'rejected' ? ' · rejected' : ''}</div></td>
   <td data-l="Type">${esc(e.category_label)}</td><td data-l="Description" class="sm">${esc(e.description || '—')}</td><td data-l="Uploaded" class="sm">${esc(dS(e.uploaded_at))}<div class="mute">${esc(e.uploader || '')}</div></td>
   <td class="acts">${['pdf', 'png', 'jpg'].includes(e.file_type) ? `<a class="btn sm" href="/api/companies/${esc(c.id)}/evidence/${esc(e.id)}/preview" target="_blank" rel="noopener">Preview</a>` : ''}
    <a class="btn sm" href="/api/companies/${esc(c.id)}/evidence/${esc(e.id)}/download">Download</a>
    ${pm.can_update || pm.can_manage ? `<button class="btn sm ghost" data-p3="ev-edit" data-id="${esc(e.id)}">Edit</button><button class="btn sm ghost" data-p3="ev-replace" data-id="${esc(e.id)}" data-cat="${esc(e.category)}">Replace</button><button class="btn sm ghost" data-p3="ev-del" data-id="${esc(e.id)}">Delete</button>` : ''}</td></tr>`).join('')}</tbody></table></div>` : '<p class="empty">No documents uploaded for this task.</p>'}
  ${pm.can_upload && r.status !== 'not_required' ? uploadForm(r.id, req) : ''}
  ${t.evidence.some(e => e.deleted_at || e.superseded_at) ? `<p class="sm mute">${t.evidence.filter(e => e.deleted_at || e.superseded_at).length} deleted or replaced file${t.evidence.filter(e => e.deleted_at || e.superseded_at).length === 1 ? '' : 's'} kept in the history.</p>` : ''}</section>

 <section class="tsec"><details><summary><h2>Legal Details</h2></summary>${legal(t)}</details></section>

 <section class="tsec"><h2>Activity History</h2>
  ${t.notes.length ? `<h3>Notes</h3><ul class="list notes">${t.notes.map(n => `<li><div class="sm mute">${esc(n.author || 'Someone')} · ${esc(ago(n.created_at))}</div><div class="pre">${esc(n.note)}</div></li>`).join('')}</ul>` : ''}
  <h3 style="margin-top:12px">Changes</h3>${histTable(t.history, false)}</section>
 </div>
 <aside class="tside">
  <section class="card"><h2>Task details</h2><dl class="kvl">
   ${kd('Status', statusPill(r))}${kd('Priority', priPill(r))}
   ${kd('Due date', r.due_date ? `${esc(dL(r.due_date))}${open && r.display_status === 'overdue' ? ` <span class="pill red">${-daysTo(r.due_date)} days overdue</span>` : ''}` : esc(dueText(r)))}
   ${kd('Assigned to', esc(r.assignee || 'Nobody yet'))}${kd('Responsible under the law', esc(t.responsible_person || '—'))}
   ${kd('Company', esc(c.name))}${kd('Financial year', esc(r.financial_year ? `FY ${r.financial_year}` : '—'))}
   ${kd('Category', esc(r.category_label))}${kd('Type', esc(r.type_label))}${kd('Period', esc(r.period_label || '—'))}
   ${r.status === 'completed' ? kd('Completed on', esc(dL(comp.completed_on))) + kd('Completion', esc(comp.simulated ? 'Simulated (sample data)' : comp.source === 'user' ? 'Reported by your team' : comp.source === 'questionnaire' ? 'Reported in your questionnaire answers' : 'Recorded')) +
    kd('Verification', verified ? `Professionally verified${comp.verified_by ? ' by ' + esc(comp.verified_by) : ''} ${esc(dS(comp.verified_at))}` : 'Not verified') + kd('Filing reference', esc(t.filing_reference || '—')) : ''}</dl>
   ${r.status === 'completed' ? '<p class="sm mute">Marked complete by your team. This is not a government filing confirmation; keep the MCA acknowledgement (SRN/challan) as evidence.</p>' : ''}</section>
  <section class="card"><h2>Actions</h2><div class="tactions">
   ${open && auth && pm.can_update ? `<label class="inl">Status <select data-p3="status-inline" data-id="${esc(r.id)}">${MANUAL.map(([v, l]) => `<option value="${v}" ${r.status === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <button class="btn pri" data-p3="complete" data-id="${esc(r.id)}">Mark as completed</button>` : ''}
   ${r.status === 'completed' && pm.can_update ? `<button class="btn" data-p3="reopen" data-id="${esc(r.id)}">Reopen</button>` : ''}
   ${r.status === 'completed' && pm.can_verify && !verified && !comp.simulated ? `<button class="btn" data-p3="verify" data-id="${esc(r.id)}">Record professional verification</button>` : ''}
   ${pm.can_manage && r.status !== 'not_required' ? `<button class="btn" data-p3="assign" data-id="${esc(r.id)}">${r.assignee ? 'Reassign' : 'Assign'}</button>` : ''}
   ${pm.can_note ? `<button class="btn ghost" data-p3="note" data-id="${esc(r.id)}">Add a note</button>` : ''}
  </div>
  ${window.P2.platformView?.() ? '<p class="sm mute">Platform view is read-only: nothing can be changed here.</p>' : !pm.can_update && open && auth ? '<p class="sm mute">Only administrators, compliance managers and the person this task is assigned to can update it.</p>' : ''}</section>
 </aside></div>
 ${demoNote(c)}</div>`;
};
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
const size = n => n == null ? '' : n < 1024 ? `${n} bytes` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;
function uploadForm(tid, req, replaces, cat){
 const cats = window.P3.CATS || [];
 const allowed = req?.categories?.map(x => x.value) || [];
 const list = cats.length ? cats : req?.categories || [];
 return `<form data-p3form="upload" data-id="${esc(tid)}" data-replaces="${esc(replaces || '')}" class="upf"><h3>${replaces ? 'Replace this file' : 'Upload a document'}</h3>
  <div class="fgrid"><label class="fld"><span>File</span><input type="file" name="file" required accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png"><small>PDF, Word (.docx), Excel (.xlsx), JPG or PNG, up to 10 MB.</small></label>
  <label class="fld"><span>What is it?</span><select name="category" required>${list.map(x => `<option value="${esc(x.value)}" ${(cat || allowed[0]) === x.value ? 'selected' : ''}>${esc(x.label)}${allowed.includes(x.value) ? ' (accepted as evidence)' : ''}</option>`).join('')}</select></label></div>
  <label class="fld"><span>Description (optional)</span><input name="description" maxlength="500"></label>
  <div class="ferr"></div><button class="btn">${X.ic('upload')}${replaces ? 'Upload replacement' : 'Upload'}</button></form>`;
}
function legal(t){
 const g = t.legal, row = (l, v) => v ? `<div><b>${esc(l)}</b>${v}</div>` : '';
 const steps = t.deadline.steps || [];
 return `<div class="lg">${row('Law', esc(g.act))}${row('Sections', esc(g.sections.map(s => 's.' + s).join(', ')))}${row('Rules', esc(g.rules.join('; ')))}
  ${row('Forms', esc(g.forms.join(', ')))}${row('Time limit in the law', esc(g.deadline_text))}${row('Who it applies to', esc(g.applicability))}
  ${row('When it is triggered', esc(g.trigger_condition))}${g.threshold && g.threshold !== 'None' ? row('Threshold', esc(plainRef(g.threshold))) : ''}</div>
  <div class="qa"><b>Why it applies to your company</b>${esc(g.applicability_reason || '—')}</div>
  ${steps.length ? `<div class="qa"><b>How the date was worked out</b><ul class="steps2">${steps.map(s => `<li>${esc(cap(s.display_text || ''))}${s.trigger_date ? `. Counted from ${esc(s.anchor_label)} (${esc(dL(s.trigger_date))})` : s.anchor_label ? `. Counted from ${esc(s.anchor_label)}, which we do not have yet` : ''}${s.due_date ? `: due ${esc(dL(s.due_date))}` : ''}.
   ${s.basis ? `<span class="mute">Basis: ${esc(s.basis)}.</span>` : ''}${s.verification_status === 'Needs-Verification' ? ' <span class="pill or">Not yet verified – no date shown</span>' : ''}${s.warning ? `<div class="sm mute">${esc(s.warning)}</div>` : ''}${s.note ? `<div class="sm mute">${esc(s.note)}</div>` : ''}</li>`).join('')}</ul>
   <p class="sm mute">Dates are not moved for weekends or holidays unless the law says so.</p></div>` : ''}
  ${g.penalties.length ? `<div class="qa"><b>Penalties</b><ul class="steps2">${g.penalties.map(p => `<li>s.${esc(p.section)}: ${esc(p.summary)}${p.quantum_status === 'Needs-Verification' ? ' <span class="pill or">Amount to be confirmed</span>' : ''}</li>`).join('')}</ul></div>` : ''}
  ${g.good_practice ? `<div class="qa"><b>Good practice</b>${esc(g.good_practice)}</div>` : ''}
  ${g.sources.length ? `<div class="qa"><b>Sources</b>${g.sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>`).join(' · ')}</div>` : ''}
  <p class="sm mute">Research status: ${esc(g.research_status)}. Legal review by a Company Secretary: ${esc(g.legal_review_status)}. This is guidance, not legal advice. <a href="#requirements">Browse all legal requirements</a></p>`;
}
function histTable(h, withTask){
 if (!h?.length) return '<p class="empty">No activity recorded yet.</p>';
 return `<div class="scroll"><table class="stack"><thead><tr><th>When</th>${withTask ? '<th>Task</th>' : ''}<th>What happened</th><th>Change</th><th>By</th><th>Reason</th></tr></thead><tbody>
 ${h.map(x => `<tr><td data-l="When" class="sm nowrap">${esc(ago(x.at))}</td>${withTask ? `<td data-l="Task">${x.task_id ? `<a href="#task/${esc(x.task_id)}">${esc(x.task_title || '')}</a>` : esc(x.task_title || '—')}${x.period_label ? `<div class="sm mute">${esc(x.period_label)}</div>` : ''}</td>` : ''}
  <td data-l="What happened">${esc(x.action_label)}</td><td data-l="Change" class="sm">${x.previous || x.new ? `${esc(fmtVal(x.previous))} → ${esc(fmtVal(x.new))}` : '—'}</td>
  <td data-l="By" class="sm">${esc(x.user || 'System')}</td><td data-l="Reason" class="sm">${esc(x.reason || '—')}</td></tr>`).join('')}</tbody></table></div>`;
}
const fmtVal = v => v == null || v === '' ? '—' : /^\d{4}-\d{2}-\d{2}$/.test(v) ? dS(v) : v;

/* ---- calendar: site/calendar.js (Month, Year, List and Timeline views over the same task records) ---- */
/* ---- history ---- */
VIEWS.history = () => {
 const c = X.CUR(), d = cur();
 const h = need(d, 'hist', F.hist, `/api/companies/${c.id}/compliance-history${qs({action: F.hist})}`);
 return `<h1>Compliance History</h1><p class="lede">Everything that happened to your compliance tasks: who did what, when, and why.</p>
 <div class="toolbar">${fsel('hist', 'Show', h?.actions || [], F.hist, 'All activity')}</div>
 <section class="card">${h === undefined ? loading : histTable(h?.history, true)}</section>
 <p class="note">History is kept permanently. Completions are what your team reported; they are not verified filings.</p>`;
};

/* ---- documents ---- */
VIEWS['my-documents'] = () => {
 const c = X.CUR(), d = cur();
 const docs = need(d, 'docs', 'd', `/api/companies/${c.id}/evidence`);
 if (docs) window.P3.CATS = docs.categories;
 const cat = F.doccat || '';
 const list = docs ? docs.documents.filter(x => !cat || x.document_category === cat) : [];
 return `<h1>My Documents</h1><p class="lede">Documents your team uploaded as evidence for compliance tasks. Files are private to your workspace.</p>
 <div class="toolbar">${docs ? fsel('doccat', 'Type', docs.categories, cat, 'All types') : ''}</div>
 <section class="card">${docs === undefined ? loading : list.length ? `<ul class="list">${list.map(docRow).join('')}</ul>` : '<p class="empty">No documents yet. Open a task in My Compliance to upload one.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>Templates</h2><a class="btn sm" href="#templates">Browse templates</a></div><p class="sm mute">Starting points for board resolutions, notices and registers. Have them checked by your CA or CS before use.</p></section>`;
};

/* ---- notifications (notification centre) ----
   The server filters and pages (GET /api/notifications?category=&unread=&org=&before=); this view groups by day and picks
   one action per row. Showing a row never marks it read: opening it, or the row menu, does. */
const NC = {tab: 'all', org: '', pages: null, key: null, loading: false, more: false};
const NC_TABS = [['all', 'All'], ['unread', 'Unread'], ['compliance', 'Compliance'], ['company', 'Company updates']];
const ncQuery = (before) => qs({limit: 30, unread: NC.tab === 'unread' ? 1 : '', category: ['compliance', 'company'].includes(NC.tab) ? NC.tab : '', org: NC.org, before});
function ncLoad(append){
 const key = ncQuery();
 if (!append && NC.key === key && NC.pages) return;
 if (NC.loading) return;
 NC.loading = true; NC.more = !!append;
 const before = append ? NC.pages.next : '';
 L.api('GET', '/api/notifications' + ncQuery(before)).then(r => {
  if (append && NC.key === key) r.items = [...NC.pages.items, ...r.items];
  NC.pages = r; NC.key = key; N.unread = r.unread; drawBell();
 }).catch(e => { X.toast(e.message, 'err'); if (/organisation/.test(e.message)){ NC.org = ''; } }).finally(() => { NC.loading = false; NC.more = false; X.render(); });
}
const ncReset = () => { NC.key = null; NC.pages = null; };
function ncKind(n){
 const done = ['completed', 'not_required'].includes(n.task_status);
 if (n.task_id && done && ['overdue', 'deadline_reminder'].includes(n.notification_type)) return ['Completed since', 'gr'];
 return ({overdue: [n.follow_up ? 'Still overdue' : 'Action required', 'red'], deadline_reminder: ['Upcoming deadline', 'amb'], task_generated: ['New tasks', 'blu'],
  task_assigned: ['Assigned to you', 'blu'], task_status: ['Task update', ''], task_completed: ['Completed', 'gr'], legal_change: ['Legal update', 'blu'],
  corporate_event: /needs attention/i.test(n.title) ? ['Action required', 'amb'] : ['Company update', 'blu']})[n.notification_type] || ['Update', ''];
}
const ncTitle = n => (['overdue', 'deadline_reminder', 'task_status', 'task_completed', 'task_assigned'].includes(n.notification_type) && n.task_title) ? n.task_title
 : n.title.replace(/^(Still overdue|Overdue|Due (today|in \d+ days?)):\s*/, '');
function ncDetail(n){
 const open = n.task_id && n.due_date && !['completed', 'not_required'].includes(n.task_status);
 if (['overdue', 'deadline_reminder'].includes(n.notification_type) && n.task_id){
  if (!open) return n.task_status ? 'Marked as done. No action needed.' : '';
  const d = daysTo(n.due_date);
  return d < 0 ? `Was due ${dS(n.due_date)} · Overdue by ${-d} day${d === -1 ? '' : 's'}` : d === 0 ? `Due today · ${dS(n.due_date)}` : `Due ${dS(n.due_date)} · In ${d} day${d === 1 ? '' : 's'}`;
 }
 const m = n.company_name && n.message.startsWith(n.company_name + ': ') ? n.message.slice(n.company_name.length + 2) : n.message;
 return m.charAt(0).toUpperCase() + m.slice(1);
}
function ncAction(n){
 if (n.task_id) return ['View obligation', `task/${n.task_id}`];
 if (n.event_id) return ['View event', `event/${n.event_id}`];
 if (n.notification_type === 'task_generated') return ['View compliance', 'compliance'];
 return ['View company', 'company'];
}
const ncWhen = s => { const t = new Date(s); if (isNaN(t)) return dS(s); const mins = Math.round((Date.now() - t) / 6e4);
 if (mins < 1) return 'Just now'; if (mins < 60) return `${mins} min ago`; if (mins < 24 * 60 && t.toDateString() === new Date().toDateString()) return `${Math.round(mins / 60)} h ago`;
 return `${X.fmtS(t)} · ${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`; };
function ncGroup(s){
 const t = new Date(s), now = new Date(), day = d => new Date(d.getFullYear(), d.getMonth(), d.getDate());
 const diff = Math.round((day(now) - day(t)) / 864e5), monday = (now.getDay() + 6) % 7;
 return diff <= 0 ? 'Today' : diff === 1 ? 'Yesterday' : diff <= monday ? 'Earlier this week' : 'Earlier';
}
function ncRow(n, multiOrg){
 const [label, tone] = ncKind(n), [act, href] = ncAction(n), unread = !n.read_at, detail = ncDetail(n);
 return `<li class="nc-item ${unread ? 'unread' : ''}" data-id="${esc(n.id)}">
  <span class="nc-dot" ${unread ? 'aria-label="Unread"' : 'aria-hidden="true"'}></span>
  <a class="nc-main" href="#${esc(href)}" data-p3="nc-open" data-id="${esc(n.id)}" data-href="${esc(href)}" data-co="${esc(n.company_id || '')}" data-org="${esc(n.organisation_id || '')}">
   <span class="nc-top"><span class="nc-label ${tone}">${esc(label)}</span>${n.is_sample ? '<span class="pill">Sample</span>' : ''}</span>
   <b class="nc-title">${esc(ncTitle(n))}</b>
   ${detail ? `<span class="nc-detail">${esc(detail)}</span>` : ''}
   <span class="nc-meta">${n.company_name ? `<span>${esc(n.company_name)}${multiOrg && n.organisation_name ? ` <span class="mute">· ${esc(n.organisation_name)}</span>` : ''}</span>` : ''}<span class="mute">${esc(ncWhen(n.created_at))}</span></span></a>
  <span class="nc-acts"><a class="btn sm" href="#${esc(href)}" data-p3="nc-open" data-id="${esc(n.id)}" data-href="${esc(href)}" data-co="${esc(n.company_id || '')}" data-org="${esc(n.organisation_id || '')}">${esc(act)}</a>
   <details class="xmenu nc-menu"><summary class="btn sm ghost" aria-label="More actions for this notification"><span class="vh">More</span></summary><div class="xm" role="menu">
    ${unread ? `<button type="button" role="menuitem" data-p3="nc-read" data-id="${esc(n.id)}">Mark as read</button>` : `<button type="button" role="menuitem" data-p3="nc-unread" data-id="${esc(n.id)}">Mark as unread</button>`}</div></details></span></li>`;
}
const ncScopeUnread = r => {   // unread under the current filters: what "Mark all as read" would change
 const cat = ['compliance', 'company'].includes(NC.tab) ? NC.tab : null, org = NC.org && (r.organisations || []).find(o => o.id === NC.org);
 if (cat && org) return r.items.some(n => !n.read_at) || !!r.next;
 return org ? org.unread : cat ? (r.unread_by_category || {})[cat] : r.unread;
};
VIEWS.notifications = () => {
 ncLoad();
 const r = NC.pages, head = `<div class="nc-head"><div><h1>Notifications</h1><p class="lede">Important updates and reminders from your companies, all in one place.</p></div>
  <div class="nc-hacts">${r && ncScopeUnread(r) ? '<button class="btn sm" data-p3="readall">Mark all as read</button>' : ''}<a class="btn sm ghost" href="#settings" data-p3="nc-prefs">${X.ic('gear')} Notification settings</a></div></div>`;
 if (!r) return `<div class="notif">${head}${loading}</div>`;
 const orgs = r.organisations || [], multi = orgs.length > 1, cat = r.unread_by_category || {};
 const badge = k => { const v = k === 'unread' ? r.unread : cat[k]; return v ? `<span class="nc-n">${v}</span>` : ''; };
 const summary = r.unread ? `${r.unread} unread${multi ? ` across ${orgs.filter(o => o.unread).length} organisation${orgs.filter(o => o.unread).length === 1 ? '' : 's'}` : ''}` : 'No unread notifications';
 const tabs = `<div class="nc-bar"><div class="tabs nc-tabs" role="tablist" aria-label="Notification categories">${NC_TABS.map(([k, l]) => `<button type="button" role="tab" aria-selected="${NC.tab === k}" class="${NC.tab === k ? 'on' : ''}" data-p3="nc-tab" data-k="${k}">${esc(l)}${badge(k)}</button>`).join('')}</div>
  ${multi ? `<label class="nc-org"><span>Organisation</span><select data-ncf="org"><option value="">All organisations</option>${orgs.map(o => `<option value="${esc(o.id)}" ${NC.org === o.id ? 'selected' : ''}>${esc(o.name)}${o.unread ? ` (${o.unread})` : ''}</option>`).join('')}</select></label>` : ''}</div>`;
 const items = r.items;
 let body;
 if (!items.length){
  const [t, s2] = NC.org && NC.tab === 'all' ? ['No notifications are available for this organisation.', ''] : NC.tab === 'unread' ? ['You\'re up to date.', 'Nothing unread.'] : NC.tab === 'all' ? ['You\'re all caught up.', 'There are no new updates at the moment.'] : ['Nothing to show here right now.', ''];
  body = `<div class="nc-empty"><b>${esc(t)}</b>${s2 ? `<span>${esc(s2)}</span>` : ''}</div>`;
 } else {
  const groups = [];
  for (const n of items){ const g = ncGroup(n.created_at); if (!groups.length || groups[groups.length - 1][0] !== g) groups.push([g, []]); groups[groups.length - 1][1].push(n); }
  body = groups.map(([g, list]) => `<h2 class="nc-group">${esc(g)}</h2><ul class="nc-list">${list.map(n => ncRow(n, multi)).join('')}</ul>`).join('')
   + (r.next ? `<div class="nc-more"><button class="btn" data-p3="nc-more" ${NC.loading ? 'disabled' : ''}>${NC.more ? 'Loading…' : 'Show older notifications'}</button></div>` : '');
 }
 return `<div class="notif">${head}<p class="nc-sum sm mute" role="status">${esc(summary)}</p>${tabs}<section class="card nc" aria-busy="${NC.loading}">${body}</section></div>`;
};
async function ncOpen(t){
 const id = t.dataset.id, href = t.dataset.href, org = t.dataset.org, co = t.dataset.co;
 await L.api('POST', '/api/notifications/read', {ids: [id]}).catch(() => {});
 ncReset();
 if (org && window.P2.tid && org !== window.P2.tid && window.P2.tenants.some(x => x.id === org)) return window.P2.switchTenant(org, href, co || null);   // other organisation: full switch
 const S = X.getS(); if (co && S.companies.some(x => x.id === co)){ S.current = co; window.P2.saveLocal(S); }
 await loadUnread(); location.hash = href;
}
document.addEventListener('change', e => {
 const t = e.target; if (t.dataset?.ncf !== 'org') return;
 NC.org = t.value; ncReset(); X.render();
});

/* ---- settings additions ---- */
function settingsExtra(){
 if (!window.P2.user) return '';
 if (!N.prefs && !N.prefsLoading){ N.prefsLoading = true; L.api('GET', '/api/notifications/preferences').then(r => { N.prefs = r; }).catch(() => {}).finally(() => { N.prefsLoading = false; X.render(); }); }
 const p = N.prefs, c = X.CUR(), d = cur();
 const m = c ? need(d, 'members', 'm', `/api/companies/${c.id}/members`) : null;
 const box = (k, l, h) => `<label class="chk"><input type="checkbox" name="${k}" value="1" ${p?.[k] ? 'checked' : ''}> <span>${esc(l)}${h ? `<small class="mute"> ${esc(h)}</small>` : ''}</span></label>`;
 return `<section class="sec card" id="notif-settings"><div class="sech"><h2>Notifications</h2></div>
  ${p ? `<form data-p3form="prefs">${box('deadline_reminders', 'Deadline reminders')}${L.inp('reminder_days', 'Remind me this many days before a deadline', p.reminder_days_list.join(', '), 'maxlength="40"', 'Comma-separated, for example 30, 15, 7, 3, 1. You get one reminder per threshold.')}
   ${L.inp('due_soon_days', '“Due soon” means within this many days', p.due_soon_days, 'type="number" min="1" max="180"')}
   ${box('overdue_reminders', 'Overdue alerts', '(once when a task becomes overdue, and once more after 30 days)')}${box('task_assignment', 'When a task is assigned to me')}${box('task_updates', 'When a task I am responsible for changes')}${box('legal_changes', 'When a change in the law or my company changes my tasks')}${box('corporate_events', 'Corporate events (director changes, share allotments and transfers, meetings, resolutions)')}
   <label class="chk"><input type="checkbox" name="email_enabled" value="1" ${p.email_enabled ? 'checked' : ''} ${p.email_available ? '' : 'disabled'}> <span>Also send these by email${p.email_available ? '' : '<small class="mute"> (email delivery is not set up on this server yet; notifications appear here in the app)</small>'}</span></label>
   <div class="ferr"></div><button class="btn pri">Save notification settings</button></form>` : loading}</section>
 ${c ? `<section class="sec card"><div class="sech"><h2>Team access · ${esc(c.name)}</h2></div>
  ${m === undefined ? loading : m ? `<p class="sm mute">People who can open this company. Invitations, roles and company access are managed in <a href="#org/users">Organisation settings</a>.</p>
   <div class="scroll"><table class="stack"><thead><tr><th>Name</th><th>Email</th><th>Role here</th></tr></thead><tbody>${m.members.map(u => `<tr><td data-l="Name">${esc(u.name)}</td><td data-l="Email" class="sm">${esc(u.email)}</td>
    <td data-l="Role">${esc(u.role_label || u.access_role)}</td></tr>`).join('')}</tbody></table></div>
   ${m.can_manage ? '<a class="btn" href="#org/users">Invite or manage people</a>' : ''}` : ''}</section>` : ''}`;
}

/* ---- people view section (Directors & shareholders) ---- */
P3.peopleTasks = (c, ids) => {
 const d = C[c.id] ||= {task: {}, cal: {}};
 const all = need(d, 'all', 'a', `/api/companies/${c.id}/tasks?status=open`, r => r.tasks);
 const rel = (all || []).filter(r => ids.includes(r.key));
 return rel.length ? `<section class="sec card"><div class="sech"><h2>What directors and shareholders need to do</h2><a class="sm" href="#compliance">All tasks</a></div>${taskList(rel, '')}</section>` : '';
};
/* "View legal details" on the assessment report: open the company's task for that requirement, or the library entry. */
P3.openObligation = async key => {
 const c = X.CUR();
 try {
  const r = await L.api('GET', `/api/companies/${c.id}/tasks`);
  const ts = r.tasks.filter(t => t.key === key);
  const t = ts.find(x => !['completed', 'not_required'].includes(x.status)) || ts[0];
  if (t){ location.hash = `task/${t.id}`; return; }
 } catch (e) {}
 const KB = X.KB(), o = KB.obligations.find(x => x.obligation_id === key); if (!o) return;
 const i = c.server?.[key];
 X.openDetail({o, r: {out: i?.raw_outcome || 'NOT_TRIGGERED', v: i?.variant || '', p2: i}, title: o.obligation_name, why: o.plain_summary, next: '', kind: 'na', status: 'na', preview: true});
};

/* ---- administration: jobs and task debugging ---- */
VIEWS['admin-jobs'] = () => {
 if (!JOBS){ JOBS = 'loading'; L.api('GET', '/api/admin/jobs').then(r => { JOBS = r; }).catch(e => { JOBS = null; X.toast(e.message, 'err'); }).finally(() => X.render()); }
 const j = JOBS && JOBS !== 'loading' ? JOBS : null, S = X.getS();
 return `<div class="banner">Administration. Technical details are shown here only.</div><h1>Background jobs &amp; tasks</h1>
 <p class="lede">The worker refreshes applicability, reconciles tasks and sends reminders for every company, independently of any browser.</p>
 <section class="card"><div class="sech"><h2>Job runs</h2><span><label class="chk" style="display:inline-flex"><input type="checkbox" id="jforce"> Force task sync</label> <button class="btn sm" data-p3="jobrun">Run now</button></span></div>
 ${j ? `<p class="sm">Email channel: ${j.email_configured ? 'configured' : 'not configured (in-app only)'} · Deliveries: ${j.deliveries.map(x => `${esc(x.channel)} ${esc(x.status)} ${x.n}`).join(', ') || 'none'}${j.lock ? ` · Lease held until ${esc(j.lock.expires_at || '')}` : ''}</p>
  <div class="scroll"><table class="stack"><thead><tr><th>Started</th><th>Finished</th><th>Status</th><th>Summary</th></tr></thead><tbody>${j.runs.map(r => `<tr><td data-l="Started" class="sm">${esc(r.started_at)}</td><td data-l="Finished" class="sm">${esc(r.finished_at || '')}</td><td data-l="Status">${esc(r.status)}</td><td data-l="Summary" class="sm"><code>${esc(r.job)} ${esc(r.detail_json || '')}</code></td></tr>`).join('') || '<tr><td colspan="4" class="mute">No runs yet.</td></tr>'}</tbody></table></div>` : loading}</section>
 <section class="card sec"><div class="sech"><h2>Task debugging</h2><span class="sm mute">Rule ids, period keys and deadline calculations</span></div>
  <div class="toolbar"><label>Company<select id="jtco">${S.companies.map(c => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select></label><button class="btn sm" data-p3="jtasks">Load tasks</button></div>
  ${JOBTASKS ? `<div class="scroll"><table class="stack"><thead><tr><th>Obligation</th><th>Period</th><th>Type</th><th>Authority</th><th>Due</th><th>Deadline</th><th>Status</th><th>Source</th></tr></thead><tbody>${JOBTASKS.map(t => `<tr><td data-l="Obligation"><b class="id">${esc(t.legal_obligation_id)}</b></td><td data-l="Period"><code>${esc(t.period_key)}</code></td><td data-l="Type">${esc(t.task_type)}</td><td data-l="Authority">${esc(t.authority)}</td><td data-l="Due">${esc(t.statutory_due_date || '')}</td><td data-l="Deadline" class="sm">${esc(t.deadline_state)} ${esc(t.deadline_rule_id || '')}${t.deadline_rule_version ? ' v' + esc(t.deadline_rule_version) : ''}<details><summary>steps</summary><pre>${esc(JSON.stringify(t.deadline, null, 1))}</pre></details></td><td data-l="Status">${esc(t.status)}${t.hold_reason ? `<div class="sm mute">${esc(t.hold_reason)}</div>` : ''}</td><td data-l="Source" class="sm">${esc(t.completion_source || '')}${t.is_simulated ? ' (sim)' : ''} kb ${esc(t.kb_version || '')}</td></tr>`).join('')}</tbody></table></div>` : ''}</section>`;
};

/* ---------------- dialogs ---------------- */
function statusDlg(id, st){
 L.dlg('Update status', `<form data-p3form="status" data-id="${esc(id)}">${L.sel('status', 'New status', MANUAL, st)}
  <label class="fld"><span>Note (optional)</span><textarea name="reason" maxlength="500" rows="2"></textarea></label>
  <p class="sm mute">To mark it as completed, open the task: you will be asked for the date and any evidence.</p>
  <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><span><a class="btn" href="#task/${esc(id)}" data-close>Open task</a> <button class="btn pri">Save</button></span></div></form>`);
}
function completeDlg(t){
 const req = t.evidence_requirement, missing = req.policy === 'required' && req.missing.length === req.categories.length;
 L.dlg('Mark as completed', `<form data-p3form="complete" data-id="${esc(t.task.id)}">
  <p>This records that your team has done this task. It is <b>not</b> a confirmation from the MCA, and the platform does not check it.</p>
  ${missing ? `<div class="banner">Upload one of these first: ${esc(req.categories.map(x => x.label).join('; '))}. You can do that in the Documents section of this task.</div>` : ''}
  ${L.inp('completed_on', 'Date it was done', X.iso(X.TODAY), `type="date" required max="${X.iso(X.TODAY)}"`)}
  ${L.inp('filing_reference', 'Filing reference (optional)', '', 'maxlength="60"', 'For example the SRN shown on the MCA payment challan. We record it as you enter it; we do not check it with the MCA.')}
  <label class="fld"><span>Note (optional)</span><textarea name="note" maxlength="1000" rows="2"></textarea></label>
  <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri" ${missing ? 'disabled' : ''}>Mark as completed</button></div></form>`);
}
function reasonDlg(title, kind, id, label, help, btn){
 L.dlg(title, `<form data-p3form="${kind}" data-id="${esc(id)}"><p class="sm mute">${esc(help)}</p><label class="fld"><span>${esc(label)}</span><textarea name="reason" maxlength="${kind === 'note' ? 2000 : 500}" rows="3" required></textarea></label>
  <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">${esc(btn)}</button></div></form>`);
}
function assignDlg(t){
 const a = t.assignees, curv = t.task.assigned_user_id ? 'user:' + t.task.assigned_user_id : t.task.assigned_director_id ? 'director:' + t.task.assigned_director_id : '';
 L.dlg('Assign this task', `<form data-p3form="assign" data-id="${esc(t.task.id)}"><label class="fld"><span>Assign to</span><select name="who"><option value="">Nobody</option>
  ${a.map(x => `<option value="${esc(x.kind + ':' + x.id)}" ${curv === x.kind + ':' + x.id ? 'selected' : ''}>${esc(x.name)} · ${esc(x.role)}</option>`).join('')}</select>
  <small>Workspace members get a notification. Directors without an account are recorded as responsible but are not notified.</small></label>
  <label class="fld"><span>Note (optional)</span><input name="reason" maxlength="300"></label>
  <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save</button></div></form>`);
}
function evEditDlg(e, cats){
 L.dlg('Edit document details', `<form data-p3form="ev-edit" data-id="${esc(e.id)}">${L.sel('category', 'What is it?', cats.map(x => [x.value, x.label]), e.category)}
  <label class="fld"><span>Description</span><input name="description" maxlength="500" value="${esc(e.description || '')}"></label>
  <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save</button></div></form>`);
}
const taskOf = id => cur()?.task?.[id];
const allCats = async () => { if (window.P3.CATS) return window.P3.CATS; const r = await L.api('GET', `/api/companies/${X.CUR().id}/evidence`); return (window.P3.CATS = r.categories); };

/* ---------------- events ---------------- */
document.addEventListener('change', e => {
 const t = e.target; if (!window.P2?.on || !X) return;
 if (t.matches('[data-p3f]')){
  const scope = t.closest('[data-scope]')?.dataset.scope, k = t.dataset.p3f;
  if (k === 'hist'){ F.hist = t.value; } else if (k === 'doccat'){ F.doccat = t.value; } else if (scope){ F[scope] = {...F[scope], [k]: t.value}; if (!t.value) delete F[scope][k]; }
  X.render(); return;
 }
 if (t.matches('[data-p3a]')){ WS.assignee = t.value; X.render(); return; }
 if (t.matches('[data-p3co]')){ X.getS().current = t.value; window.P2.saveLocal(X.getS()); X.render(); return; }
 if (t.dataset.p3 === 'status-inline') act('status-set', t, e);
 if (t.dataset.p3 === 'role') act('role', t, e);
});
document.addEventListener('click', e => {
 const t = e.target.closest('[data-p3]'); if (!t || !window.P2?.on || !X || t.tagName === 'SELECT') return;
 act(t.dataset.p3, t, e);
});
async function act(a, t, e){
 const c = X.CUR(), base = c ? `/api/companies/${c.id}` : '', id = t.dataset.id;
 const confirm = (msg, fn) => { L.dlg('Are you sure?', `<p>${esc(msg)}</p><div class="wnav"><button class="btn ghost" data-close>Cancel</button><button class="btn pri" id="p3yes">Yes, continue</button></div>`); X.$('#p3yes').onclick = async () => { try { await fn(); X.$('#dlg').close(); } catch (x) { X.toast(x.message, 'err'); } }; };
 try {
  if (a === 'status'){ e.preventDefault(); statusDlg(id, t.dataset.st); }
  else if (a === 'status-set'){ await L.api('PUT', `${base}/tasks/${id}/status`, {status: t.value}); await after(c.id, 'Status updated.'); }
  else if (a === 'complete'){ completeDlg(taskOf(id)); }
  else if (a === 'reopen') reasonDlg('Reopen this task', 'reopen', id, 'Why are you reopening it?', 'The completion is kept in the history. Reopening removes the completed date so the task is tracked again.', 'Reopen task');
  else if (a === 'note') reasonDlg('Add a note', 'note', id, 'Note', 'Visible to everyone in your workspace.', 'Add note');
  else if (a === 'assign') assignDlg(taskOf(id));
  else if (a === 'verify') confirm('Record that a qualified professional (CA or CS) has checked this completion and its evidence? This is recorded against your name. It does not confirm a government filing.', async () => { await L.api('POST', `${base}/tasks/${id}/verify`, {}); await after(c.id, 'Verification recorded.'); });
  else if (a === 'policy'){ await L.api('PUT', `${base}/tasks/${id}/evidence-policy`, {policy: t.dataset.policy}); await after(c.id, 'Evidence requirement updated.'); }
  else if (a === 'ev-del') confirm('Delete this document? It will no longer be available to download. The deletion is recorded in the history.', async () => { await L.api('DELETE', `${base}/evidence/${id}?reason=${encodeURIComponent('Deleted by user')}`); await after(c.id, 'Document deleted.'); });
  else if (a === 'ev-edit'){ const tk = taskOf(X.arg()); evEditDlg(tk.evidence.find(x => x.id === id), await allCats()); }
  else if (a === 'ev-replace'){ await allCats(); const tk = taskOf(X.arg()); L.dlg('Replace document', uploadForm(tk.task.id, tk.evidence_requirement, id, t.dataset.cat)); }
  else if (a === 'reset'){ F[t.dataset.scope] = {}; if (t.dataset.scope === 'dash'){ WS.q = ''; WS.assignee = ''; } X.render(); }
  else if (a === 'rowmenu') openMenu(t);
  else if (a === 'sort'){ const k = t.dataset.k; if (WS.sort !== k){ WS.sort = k; WS.dir = 'asc'; } else if (WS.dir === 'asc') WS.dir = 'desc'; else { WS.sort = WS_SORT; WS.dir = 'asc'; } X.render(); X.$(`[data-p3=sort][data-k=${k}]`)?.focus(); }
  else if (a === 'wsview'){ WS.view = t.dataset.v; X.render(); X.$(`[data-p3=wsview][data-v=${WS.view}]`)?.focus(); }
  else if (a === 'goto-list'){ e.preventDefault(); F.list = {status: t.dataset.status}; location.hash = 'compliance'; }
  else if (a === 'sync'){ t.disabled = true; const r = await L.api('POST', `${base}/tasks/sync`, {}); await after(c.id, `Tasks checked: ${r.created || 0} new, ${r.updated || 0} updated.`); }
  else if (a === 'readall'){ const r = await L.api('POST', '/api/notifications/read', {category: ['compliance', 'company'].includes(NC.tab) ? NC.tab : undefined, org: NC.org || undefined}); N.unread = r.unread ?? 0; ncReset(); drawBell(); X.toast('Marked as read.', 'ok'); X.render(); }
  else if (a === 'nc-read' || a === 'nc-unread'){ const r = await L.api('POST', `/api/notifications/${a === 'nc-read' ? 'read' : 'unread'}`, {ids: [id]}); N.unread = r.unread ?? N.unread; ncReset(); drawBell(); X.render(); }
  else if (a === 'nc-open'){ e.preventDefault(); await ncOpen(t); }
  else if (a === 'nc-tab'){ NC.tab = t.dataset.k; ncReset(); X.render(); X.$(`[data-p3=nc-tab][data-k=${NC.tab}]`)?.focus(); }
  else if (a === 'nc-more'){ ncLoad(true); X.render(); }
  else if (a === 'nc-prefs'){ e.preventDefault(); location.hash = 'settings'; for (let i = 0; i < 40; i++){ const el = X.$('#notif-settings'); if (el){ el.scrollIntoView({behavior: 'smooth', block: 'start'}); el.querySelector('input')?.focus({preventScroll: true}); break; } await new Promise(r => setTimeout(r, 100)); } }
  else if (a === 'role'){ await L.api('PUT', `${base}/members/${id}`, {access_role: t.value}); delete cur().members; X.toast('Role updated.', 'ok'); X.render(); }
  else if (a === 'mrem') confirm('Remove this person from the workspace? Tasks assigned to them become unassigned.', async () => { await L.api('DELETE', `${base}/members/${id}`); await after(c.id, 'Removed.'); });
  else if (a === 'jobrun'){ t.disabled = true; const r = await L.api('POST', '/api/admin/jobs/run', {force: X.$('#jforce')?.checked}); JOBS = null; X.toast(r.skipped ? 'Another run is in progress.' : 'Jobs finished.', 'ok'); X.render(); }
  else if (a === 'jtasks'){ const r = await L.api('GET', `/api/admin/companies/${X.$('#jtco').value}/tasks`); JOBTASKS = r.tasks; X.render(); }
 } catch (x) { X.toast(x.message, 'err'); if (t.tagName === 'SELECT' || t.disabled) X.render(); }
}
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-p3form]'); if (!f || !window.P2?.on) return;
 e.preventDefault();
 const k = f.dataset.p3form, c = X.CUR(), base = c ? `/api/companies/${c.id}` : '', id = f.dataset.id, d = L.formData(f), err = f.querySelector('.ferr');
 const btn = f.querySelector('button.pri, button:not([type=button])'); if (btn) btn.disabled = true;
 const close = () => { if (X.$('#dlg').open) X.$('#dlg').close(); };
 try {
  if (k === 'status'){ await L.api('PUT', `${base}/tasks/${id}/status`, {status: d.status, reason: d.reason || null}); close(); await after(c.id, 'Status updated.'); }
  else if (k === 'complete'){ await L.api('POST', `${base}/tasks/${id}/complete`, {completed_on: d.completed_on, filing_reference: d.filing_reference || null, note: d.note || null}); close(); await after(c.id, 'Marked as completed.'); }
  else if (k === 'reopen'){ await L.api('POST', `${base}/tasks/${id}/reopen`, {reason: d.reason}); close(); await after(c.id, 'Task reopened.'); }
  else if (k === 'note'){ await L.api('POST', `${base}/tasks/${id}/notes`, {note: d.reason}); close(); await after(c.id, 'Note added.'); }
  else if (k === 'assign'){ const [kind, aid] = (d.who || '').split(':'); await L.api('PUT', `${base}/tasks/${id}/assignee`, {kind: kind || 'none', id: aid || null, reason: d.reason || null}); close(); await after(c.id, 'Assignment saved.'); }
  else if (k === 'event'){ for (const [a, v] of Object.entries(d)) if (v) await L.api('PUT', `${base}/tasks/${id}/event-date`, {anchor: a, date: v}); await after(c.id, 'Date saved. The deadline has been worked out.'); }
  else if (k === 'ev-edit'){ await L.api('PUT', `${base}/evidence/${id}`, {category: d.category, description: d.description}); close(); await after(c.id, 'Saved.'); }
  else if (k === 'upload'){
   const file = f.querySelector('input[type=file]').files[0];
   if (!file) throw new Error('Choose a file.');
   const ext = file.name.split('.').pop().toLowerCase();
   if (!EXT.includes(ext)) throw new Error('Use a PDF, Word (.docx), Excel (.xlsx), JPG or PNG file.');
   if (file.size > MAX_BYTES) throw new Error(`This file is ${size(file.size)}. The limit is 10 MB.`);
   if (!file.size) throw new Error('This file is empty.');
   await L.upload(`${base}/tasks/${id}/evidence${qs({name: file.name, category: d.category, description: d.description, replaces: f.dataset.replaces})}`, file);
   close(); await after(c.id, f.dataset.replaces ? 'Document replaced.' : 'Document uploaded.');
  }
  else if (k === 'prefs'){
   const body = {reminder_days: d.reminder_days, due_soon_days: d.due_soon_days};
   for (const b of ['deadline_reminders', 'overdue_reminders', 'task_assignment', 'task_updates', 'legal_changes', 'corporate_events', 'email_enabled']) body[b] = (d[b] || []).length > 0;
   if (!N.prefs.email_available) delete body.email_enabled;
   N.prefs = {...N.prefs, ...await L.api('PUT', '/api/notifications/preferences', body)};
   for (const cid of Object.keys(C)) invalidate(cid);
   X.toast('Notification settings saved.', 'ok'); X.render();
  }
  else if (k === 'member'){ await L.api('POST', `${base}/members`, {email: d.email, access_role: d.access_role}); delete cur().members; X.toast('Added to the workspace.', 'ok'); X.render(); }
 } catch (x) { if (err) err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`; else X.toast(x.message, 'err'); }
 finally { if (btn && document.body.contains(btn)) btn.disabled = false; }
});
})();
