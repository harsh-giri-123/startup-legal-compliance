/* =====================================================================================
   Compliance Calendar: Month, Year, List and Timeline views (account mode). Attached by site/phase3.js.
   Every view reads the same generated task records from the server (server/calendar_svc.py) with the same filters:
   nothing here works out a due date, a status or a colour. The timeline is read-only. It draws a bar only where the
   server's stored deadline calculation has a statutory window (trigger date → due date); every other task is a
   due-date milestone. No duration, planned date or dependency is invented.
   ===================================================================================== */
(() => {
let X = null, L = null, K = null;   // app context, phase2 library, phase3 helpers
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const COL = {red: 'Overdue', orange: 'Due soon', blue: 'Upcoming', green: 'Completed', grey: 'Not required'};
const WD = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const CELL_MAX = 3;                  // cards per day cell before "+N more"
const UP_MAX = 8;                    // entries in the Coming up panel
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) {} return null; };
const CAL = {view: 'month', y: null, m: null, sel: null, side: store('lot.calside') !== '0', sort: {k: 'due', dir: 1}, idx: {},
 tl: {zoom: 'months', anchor: null, ppd: null, group: store('lot.tlgroup') || '', scroll: null, jump: 'today'}};

window.CALV = {attach(ctx, lib, helpers){ X = ctx; L = lib; K = helpers; X.V.calendar = view; }};

/* ---------------- small date helpers (display arithmetic only; due dates come from the server) ---------------- */
const esc = v => X.esc(v);
const pad = n => String(n).padStart(2, '0');
const isoOf = (y, m, d) => `${y}-${pad(m)}-${pad(d)}`;
const addD = (iso, n) => { const d = X.pd(iso); d.setDate(d.getDate() + n); return X.iso(d); };
const addM = (iso, n) => { const d = X.pd(iso); return isoOf(new Date(d.getFullYear(), d.getMonth() + n, 1).getFullYear(), new Date(d.getFullYear(), d.getMonth() + n, 1).getMonth() + 1, 1); };
const diff = (a, b) => Math.round((X.pd(b) - X.pd(a)) / 864e5);
const fyStart = iso => { const d = X.pd(iso); const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1; return isoOf(y, 4, 1); };
const fyLabel = iso => { const y = +fyStart(iso).slice(0, 4); return `FY ${y}-${String(y + 1).slice(2)}`; };
const longDate = iso => X.pd(iso).toLocaleDateString('en-IN', {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'});
const mon = (iso, y) => X.pd(iso).toLocaleDateString('en-IN', y ? {month: 'short', year: 'numeric'} : {month: 'short'});
const today = () => X.iso(X.TODAY);

/* ---------------- shared pieces ---------------- */
const metaLine = e => `${e.priority_label} priority · ${e.status_label}`;
const card = e => `<a class="chipev evc c-${esc(e.colour)}" href="#task/${esc(e.id)}" data-tip="${esc(e.id)}"><span class="et">${esc(e.title)}</span><span class="em">${esc(metaLine(e))}</span></a>`;
const evRow = e => `<li><a class="evr" href="#task/${esc(e.id)}" data-tip="${esc(e.id)}"><i class="cd ${esc(e.colour)}" aria-hidden="true"></i><span class="evt">${esc(e.title)}</span><small>${esc(K.dS(e.due_date))}</small></a></li>`;
const dayList = arr => arr.length ? `<ul class="dayl">${arr.map(e => `<li><a class="evr" href="#task/${esc(e.id)}"><i class="cd ${esc(e.colour)}" aria-hidden="true"></i>
 <span class="evt">${esc(e.title)}<small>${esc([e.period_label, e.category_label, e.assignee || 'Unassigned'].filter(Boolean).join(' · '))}</small></span>
 <span class="evs">${K.statusPill(e)}</span></a></li>`).join('')}</ul>` : '<p class="empty">No obligations are due on this date.</p>';
const index = arr => { for (const e of arr || []) CAL.idx[e.id] = e; return arr; };

function filters(o){
 const f = K.F.cal, S = X.getS(), n = Object.values(f).filter(Boolean).length;
 const sel = (name, label, options, all = 'All') => { const v = f[name] ?? '';
  return `<label class="${v ? 'on' : ''}"><span>${esc(label)}</span><select data-p3f="${name}"><option value="">${esc(all)}</option>${options.map(x => `<option value="${esc(x.value)}" ${String(v) === String(x.value) ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label>`; };
 const fy = (o?.financial_years || []).map(v => ({value: v, label: `FY ${v}`}));
 return `<div class="calf" data-scope="cal" role="group" aria-label="Filters">
  ${S.companies.length > 1 ? `<label><span>Company</span><select data-p3co>${S.companies.map(c => `<option value="${esc(c.id)}" ${c.id === S.current ? 'selected' : ''}>${esc(c.name)}${c.sample ? ' (sample)' : ''}</option>`).join('')}</select></label>` : ''}
  ${sel('financial_year', 'Financial year', fy, 'All years')}${sel('category', 'Category', o?.categories || [])}
  ${sel('status', 'Status', o?.statuses || [])}${sel('priority', 'Priority', o?.priorities || [])}
  ${o?.assignees ? sel('assignee', 'Assignee', o.assignees, 'Anyone') : ''}
  ${n ? `<button class="btn sm ghost" data-p3="reset" data-scope="cal">Reset filters <span class="fc">${n}</span></button>` : ''}</div>`;
}

/* ---------------- page ---------------- */
function view(){
 const c = X.CUR(), d = K.cur(), o = K.opts(c);
 if (!CAL.y){ CAL.y = X.TODAY.getFullYear(); CAL.m = X.TODAY.getMonth() + 1; }
 CAL.idx = {};
 const f = K.qs(K.F.cal), base = `/api/companies/${c.id}/calendar`, ex = k => `${base}/export.${k}${f}`;
 const v = CAL.view, side = v === 'month' || v === 'year';
 let data, body, title;
 if (v === 'timeline'){
  const r = tlRange();
  data = K.need(d.cal, 't', `${r.start}|${r.end}${f}`, `${base}/timeline${K.qs({...K.F.cal, start: r.start, end: r.end})}`);
  title = r.label;
 } else {
  data = v === 'month' ? K.need(d.cal, 'm', `${CAL.y}-${CAL.m}${f}`, `${base}/month${K.qs({...K.F.cal, year: CAL.y, month: CAL.m})}`)
   : K.need(d.cal, 'y', `${CAL.y}${f}`, `${base}/year${K.qs({...K.F.cal, year: CAL.y})}`);
  title = v === 'month' ? `${MONTHS[CAL.m - 1]} ${CAL.y}` : `${CAL.y}`;
 }
 if (data === undefined) body = K.loading;
 else if (!data) body = '<p class="empty">Could not load the calendar.</p>';
 else body = v === 'month' ? monthGrid(data) : v === 'year' ? yearGrid(data) : v === 'list' ? listView(data) : timeline(data);
 const up = side ? K.need(d.cal, 'u', f, `${base}/upcoming${f}`, r => r.groups) : null;
 const views = [['month', 'Month'], ['year', 'Year'], ['list', 'List'], ['timeline', 'Timeline']];
 const step = {month: 'month', year: 'year', list: 'year', timeline: 'period'}[v];
 return `<div class="calpg">
 <header class="calhd"><div><h1>Compliance Calendar</h1><p class="lede">Manage statutory obligations, deadlines and compliance activities.</p></div>
  <div class="exports" role="group" aria-label="Export"><a class="btn sm" href="${esc(ex('pdf'))}">Export PDF</a><a class="btn sm" href="${esc(ex('csv'))}">Export CSV</a><a class="btn sm" href="${esc(ex('ics'))}" title="Add to Google Calendar, Outlook or Apple Calendar">Calendar file (ICS)</a></div></header>
 <div class="caltb">
  <span class="seg" role="group" aria-label="Calendar view">${views.map(([k, l]) => `<button type="button" data-cal="view" data-v="${k}" aria-pressed="${v === k}">${l}</button>`).join('')}</span>
  <span class="calnav"><button class="btn sm nb" data-cal="move" data-d="-1" aria-label="Previous ${step}">‹</button><b aria-live="polite">${esc(title)}</b><button class="btn sm nb" data-cal="move" data-d="1" aria-label="Next ${step}">›</button><button class="btn sm" data-cal="today">Today</button></span>
  ${side && !CAL.side ? '<button class="btn sm ghost sidebtn" data-cal="side" aria-expanded="false">Show coming up</button>' : '<span class="sidebtn"></span>'}</div>
 ${filters(o)}
 <div class="legend calleg" aria-label="Status colours">${Object.entries(COL).map(([k, l]) => `<span><i class="cd ${k}"></i>${l}</span>`).join('')}${v === 'timeline' ? '<span class="lgx"><i class="lgbar"></i>Statutory window</span><span><i class="lgms"></i>Due date</span>' : ''}</div>
 <div class="calgrid ${side && CAL.side ? '' : 'full'}"><section class="calmain" aria-label="${esc(v)} view">${body}</section>
 ${side && CAL.side ? sidePanel(up) : ''}</div>
 <p class="note">Only tasks with a fixed date appear here. Ongoing duties and tasks waiting for an event date are in <a href="#compliance">My Compliance</a>. Exports use the filters above.</p></div>`;
}

/* ---------------- Coming up panel ---------------- */
function sidePanel(up){
 let sel = '';
 if (CAL.sel){
  const arr = Object.values(CAL.idx).filter(e => e.due_date === CAL.sel);
  sel = `<div class="sday"><div class="sdh"><h3>${esc(longDate(CAL.sel))}</h3><button class="btn sm ghost" data-cal="unsel" aria-label="Clear selected date">×</button></div>${dayList(arr)}</div>`;
 }
 let list;
 if (up === undefined) list = K.loading;
 else if (!up?.length) list = '<p class="empty">Nothing in the next few months.</p>';
 else {
  let left = UP_MAX; const total = up.reduce((n, g) => n + g.items.length, 0);
  list = up.map(g => { if (left <= 0) return ''; const items = g.items.slice(0, left); left -= items.length; index(items);
   const [y, m] = g.month.split('-'); return `<h3>${esc(MONTHS[+m - 1])} ${esc(y)}</h3><ul class="upl">${items.map(evRow).join('')}</ul>`; }).join('')
   + (total > UP_MAX ? `<button class="btn sm ghost viewall" data-cal="view" data-v="list">View all ${total}</button>` : '');
 }
 return `<aside class="calside" aria-label="Coming up"><div class="sh"><h2>Coming up</h2><button class="btn sm ghost" data-cal="side" aria-expanded="true" title="Hide this panel and widen the calendar">Hide</button></div>${sel}${list}</aside>`;
}

/* ---------------- Month ---------------- */
function monthGrid(m){
 const by = {};
 for (const e of index(m.events)) (by[e.due_date] ||= []).push(e);
 const t = today(), first = isoOf(m.year, m.month, 1), lead = m.first_weekday, total = Math.ceil((lead + m.days) / 7) * 7;
 const cells = [];
 for (let i = 0; i < total; i++){
  const iso = addD(first, i - lead), inMonth = i >= lead && i < lead + m.days, ev = by[iso] || [], dn = +iso.slice(8);
  const shown = ev.length > CELL_MAX ? ev.slice(0, CELL_MAX - 1) : ev;
  cells.push(`<div class="cell${inMonth ? '' : ' out'}${iso === t ? ' today' : ''}${iso === CAL.sel ? ' sel' : ''}" role="gridcell" tabindex="0" aria-selected="${iso === CAL.sel}" data-cal="day" data-date="${iso}" aria-label="${esc(longDate(iso))}${ev.length ? `, ${ev.length} due` : ''}">
   <div class="ch"><span class="dn">${dn === 1 && !inMonth ? esc(mon(iso)) + ' ' : ''}${dn}</span>${iso === t ? '<span class="tdy">Today</span>' : ''}</div>
   ${shown.map(card).join('')}${ev.length > shown.length ? `<button type="button" class="more" data-cal="more" data-date="${iso}">+${ev.length - shown.length} more</button>` : ''}</div>`);
 }
 const rows = [];
 for (let i = 0; i < cells.length; i += 7) rows.push(`<div class="wk" role="row">${cells.slice(i, i + 7).join('')}</div>`);
 return `<div class="month" role="grid" aria-label="${esc(MONTHS[m.month - 1])} ${m.year}"><div class="wk wdh" role="row">${WD.map(x => `<div class="wd" role="columnheader">${x}</div>`).join('')}</div>${rows.join('')}</div>
 <div class="monthlist">${m.events.length ? `<ul class="upl">${m.events.map(evRow).join('')}</ul>` : '<p class="empty">No deadlines this month.</p>'}</div>`;
}

/* ---------------- Year ---------------- */
function yearGrid(y){
 const max = Math.max(1, ...y.months.map(m => m.count)), cm = X.TODAY.getFullYear() === y.year ? X.TODAY.getMonth() + 1 : 0;
 return `<div class="year">${y.months.map(m => { index(m.events); const busy = m.count >= 3 && m.count >= max * 0.75;
  return `<div class="ym${busy ? ' busy' : ''}${m.month === cm ? ' now' : ''}"><div class="ymt"><button class="ymh" data-cal="month" data-m="${m.month}" title="Open ${esc(MONTHS[m.month - 1])} in Month view">${esc(MONTHS[m.month - 1])}</button>
   <span class="ymn">${m.count ? `${m.count} due` : 'Nothing due'}${busy ? ' · <b>Busy month</b>' : ''}</span></div>
   <div class="ymbar" style="--w:${(m.count / max) * 100}%" aria-hidden="true">${Object.keys(COL).filter(k => m.counts[k]).map(k => `<i class="${k}" style="flex:${m.counts[k]}"></i>`).join('')}</div>
   ${m.events.length ? `<ul class="upl">${m.events.slice(0, 4).map(evRow).join('')}</ul>${m.events.length > 4 ? `<button class="btn sm ghost" data-cal="month" data-m="${m.month}">+${m.events.length - 4} more</button>` : ''}` : ''}</div>`; }).join('')}</div>`;
}

/* ---------------- List ---------------- */
const SORT = {title: e => e.title.toLowerCase(), due: e => e.due_date, category: e => e.category_label, assignee: e => (e.assignee || '~').toLowerCase(),
 priority: e => ({high: 0, medium: 1, low: 2})[e.priority], status: e => Object.keys(COL).indexOf(e.colour)};
function listView(y){
 const rows = index(y.months.flatMap(m => m.events));
 if (!rows.length) return `<p class="empty">No deadlines in ${y.year}.</p>`;
 const {k, dir} = CAL.sort, key = SORT[k] || SORT.due;
 rows.sort((a, b) => { const x = key(a), z = key(b); return (x < z ? -1 : x > z ? 1 : a.due_date.localeCompare(b.due_date)) * dir; });
 const th = (id, label) => `<th aria-sort="${k === id ? (dir > 0 ? 'ascending' : 'descending') : 'none'}"><button type="button" data-cal="sort" data-k="${id}">${label}<i aria-hidden="true">${k === id ? (dir > 0 ? '▲' : '▼') : ''}</i></button></th>`;
 return `<div class="scroll caltabw"><table class="stack caltab"><thead><tr>${th('title', 'Obligation')}${th('due', 'Due date')}${th('category', 'Category')}${th('assignee', 'Assignee')}${th('priority', 'Priority')}${th('status', 'Status')}</tr></thead><tbody>
 ${rows.map(e => `<tr data-tip="${esc(e.id)}"><td data-l="Obligation"><div class="obn"><i class="cd ${esc(e.colour)}" aria-hidden="true"></i><span><a href="#task/${esc(e.id)}">${esc(e.title)}</a>${e.period_label ? `<small>${esc(e.period_label)}</small>` : ''}</span></div></td>
  <td data-l="Due date" class="nowrap">${esc(K.dS(e.due_date))}</td><td data-l="Category">${esc(e.category_label)}</td>
  <td data-l="Assignee">${e.assignee ? esc(e.assignee) : '<span class="mute">Unassigned</span>'}</td><td data-l="Priority">${K.priPill(e)}</td><td data-l="Status">${K.statusPill(e)}</td></tr>`).join('')}</tbody></table></div>
 <p class="sm mute caltabn">${rows.length} obligation${rows.length === 1 ? '' : 's'} due in ${y.year}.</p>`;
}

/* ---------------- Timeline ---------------- */
const ZOOM = {days: {ppd: 30, label: 'Days'}, weeks: {ppd: 7, label: 'Weeks'}, months: {ppd: 3.4, label: 'Months'}, quarters: {ppd: 1.15, label: 'Quarters'}};
const lw = s => s?.querySelector('.tlhl')?.offsetWidth || 440;   // px width of the fixed task-information columns (calendar.css --lw)
function tlRange(){
 const tl = CAL.tl, a = tl.anchor || today();
 let start, end, label;
 if (tl.zoom === 'days'){ const d = X.pd(a); start = addD(a, -((d.getDay() + 6) % 7)); end = addD(start, 41); label = `${K.dS(start)} – ${K.dS(end)}`; }
 else if (tl.zoom === 'weeks'){ start = a.slice(0, 8) + '01'; end = addD(addM(start, 6), -1); label = `${mon(start, 1)} – ${mon(end, 1)}`; }
 else if (tl.zoom === 'months'){ start = fyStart(a); end = addD(addM(start, 12), -1); label = `${fyLabel(start)} · ${mon(start, 1)} – ${mon(end, 1)}`; }
 else { start = fyStart(a); end = addD(addM(start, 36), -1); label = `${fyLabel(start)} – ${fyLabel(end)}`; }
 return {start, end, label};
}
function tlUnits(zoom, start, end){
 const out = [];
 if (zoom === 'days') for (let d = start; d <= end; d = addD(d, 1)){ const w = X.pd(d).getDay(); out.push({s: d, e: addD(d, 1), label: String(+d.slice(8)), sub: WD[(w + 6) % 7][0], we: w === 0 || w === 6}); }
 else if (zoom === 'weeks') for (let d = addD(start, -((X.pd(start).getDay() + 6) % 7)); d <= end; d = addD(d, 7)) out.push({s: d < start ? start : d, e: addD(d, 7) > addD(end, 1) ? addD(end, 1) : addD(d, 7), label: String(+d.slice(8))});
 else if (zoom === 'months') for (let d = start; d <= end; d = addM(d, 1)) out.push({s: d, e: addM(d, 1), label: mon(d)});
 else for (let d = start; d <= end; d = addM(d, 3)) out.push({s: d, e: addM(d, 3), label: `Q${Math.floor(((X.pd(d).getMonth() + 9) % 12) / 3) + 1}`});
 return out;
}
function tlBands(zoom, start, end){       // the upper header row: months (days/weeks) or financial years (months/quarters)
 const out = [];
 if (zoom === 'days' || zoom === 'weeks') for (let d = start.slice(0, 8) + '01'; d <= end; d = addM(d, 1)) out.push({s: d < start ? start : d, e: addM(d, 1) > addD(end, 1) ? addD(end, 1) : addM(d, 1), label: mon(d, 1)});
 else for (let d = fyStart(start); d <= end; d = addM(d, 12)) out.push({s: d, e: addM(d, 12) > addD(end, 1) ? addD(end, 1) : addM(d, 12), label: fyLabel(d)});
 return out;
}
const GROUPS = {'': 'No grouping', assignee: 'Assignee', category: 'Category', colour: 'Status'};
function timeline(t){
 const tl = CAL.tl, {start, end} = t, ppd = tl.ppd || ZOOM[tl.zoom].ppd, days = diff(start, end) + 1, W = Math.round(days * ppd);
 const x = iso => Math.round(diff(start, iso) * ppd), clampX = iso => Math.max(0, Math.min(W, x(iso)));
 const units = tlUnits(tl.zoom, start, end), bands = tlBands(tl.zoom, start, end), ev = index(t.events), td = t.today || today();
 const ro = window.P2?.platformView?.() ? 'Platform view · read-only' : 'Read-only';
 const bar = (u, cls, inner = '') => `<div class="${cls}" style="left:${clampX(u.s)}px;width:${clampX(u.e) - clampX(u.s)}px">${inner}</div>`;
 // workload: deadlines per column, with clusters marked (three or more, or two high-priority, in one period)
 const load = units.map(u => { const inU = ev.filter(e => e.due_date >= u.s && e.due_date < u.e && e.colour !== 'grey' && e.colour !== 'green'), hi = inU.filter(e => e.priority === 'high').length;
  const people = {}; for (const e of inU) if (e.assignee) people[e.assignee] = (people[e.assignee] || 0) + 1;
  const busy = Object.entries(people).filter(([, n]) => n >= 2).map(([p, n]) => `${p} has ${n}`);
  const cl = inU.length >= 3 || hi >= 2;
  return inU.length ? bar(u, `ld${cl ? ' cl' : ''}`, `<span title="${esc(`${inU.length} open deadline${inU.length === 1 ? '' : 's'}${hi ? `, ${hi} high priority` : ''}${busy.length ? `. ${busy.join('; ')}.` : ''}`)}">${inU.length}${hi ? '<b>!</b>' : ''}</span>`) : ''; }).join('');
 // rows, optionally grouped
 const g = tl.group, gk = e => g === 'assignee' ? (e.assignee || 'Unassigned') : g === 'category' ? e.category_label : g === 'colour' ? COL[e.colour] : '';
 const groups = {};
 for (const e of ev) (groups[gk(e)] ||= []).push(e);
 const order = g === 'colour' ? Object.values(COL) : Object.keys(groups).sort((a, b) => (a === 'Unassigned') - (b === 'Unassigned') || a.localeCompare(b));
 const row = e => {
  const w = e.window, due = x(e.due_date), inR = e.due_date <= end;
  let r = '';
  if (w){
   const l = clampX(w.start), rr = clampX(e.due_date), wide = rr - l > 90;
   r += `<a class="tlbar c-${esc(e.colour)}${w.start < start ? ' cutl' : ''}${!inR ? ' cutr' : ''}" href="#task/${esc(e.id)}" data-tip="${esc(e.id)}" style="left:${l}px;width:${Math.max(4, rr - l)}px" aria-label="${esc(`${e.title}: statutory window ${K.dS(w.start)} to ${K.dS(e.due_date)}, ${e.status_label}`)}">${wide ? `<span>${esc(e.title)}</span>` : ''}</a>`;
   if (!wide && inR) r += due > W - 240 ? `<span class="tlml lft" style="left:${l}px">${esc(e.title)}</span>` : `<span class="tlml" style="left:${due}px">${esc(e.title)}</span>`;
  } else if (inR) r += `<span class="tlml${due > W - 240 ? ' lft' : ''}" style="left:${due}px">${esc(e.title)}</span>`;
  if (inR) r += `<a class="tlms c-${esc(e.colour)}" href="#task/${esc(e.id)}" data-tip="${esc(e.id)}" style="left:${due}px" aria-label="${esc(`${e.title}: due ${K.dS(e.due_date)}, ${e.status_label}`)}"></a>`;
  return `<div class="tlrow"><div class="tll"><a class="tln" href="#task/${esc(e.id)}" data-tip="${esc(e.id)}"><i class="cd ${esc(e.colour)}" aria-hidden="true"></i><span>${esc(e.title)}${e.period_label ? `<small>${esc(e.period_label)}</small>` : ''}</span></a>
   <span class="tla">${e.assignee ? esc(e.assignee) : '<span class="mute">Unassigned</span>'}</span><span class="tls">${K.statusPill(e)}</span></div><div class="tlr">${r}</div></div>`;
 };
 const body = !ev.length ? `<div class="tlrow"><div class="tll"><span class="mute">No dated obligations in this period.</span></div><div class="tlr"></div></div>`
  : order.filter(k => groups[k]).map(k => (g ? `<div class="tlrow tlg"><div class="tll"><b>${esc(k)}</b><span class="mute">${groups[k].length}</span></div><div class="tlr"></div></div>` : '') + groups[k].map(row).join('')).join('');
 const grid = units.map(u => `<i class="gl${u.we ? ' we' : ''}" style="left:${clampX(u.s)}px;width:${clampX(u.e) - clampX(u.s)}px"></i>`).join('');
 const now = td >= start && td <= end ? `<i class="tnow" style="left:${x(td)}px" title="Today, ${esc(K.dS(td))}"></i>` : '';
 tl.last = {start, ppd};
 queueMicrotask(tlRestore);
 return `<div class="tlbar0"><span class="seg" role="group" aria-label="Zoom">${Object.entries(ZOOM).map(([k, z]) => `<button type="button" data-cal="zoom" data-v="${k}" aria-pressed="${tl.zoom === k && !tl.ppd}">${z.label}</button>`).join('')}</span>
  <button class="btn sm" data-cal="fit" aria-pressed="${!!tl.ppd}" title="Fit the whole period into the visible width">Fit to screen</button>
  <span class="tlfy"><button class="btn sm nb" data-cal="fy" data-d="-1" aria-label="Previous financial year">‹</button><b>${esc(fyLabel(start))}</b><button class="btn sm nb" data-cal="fy" data-d="1" aria-label="Next financial year">›</button></span>
  <label class="tlgrp"><span>Group by</span><select data-cal-group>${Object.entries(GROUPS).map(([k, l]) => `<option value="${k}" ${g === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
  <span class="rotag" title="Statutory due dates are set by the deadline rules and cannot be moved here. Planned execution dates are not supported yet, so the timeline cannot be edited.">${ro}</span></div>
 <div class="tlw" style="--tw:${W}px"><div class="tlscroll" id="tlscroll" tabindex="0" aria-label="Timeline, scroll sideways for other dates">
  <div class="tlin">
   <div class="tlhead"><div class="tll tlhl"><span>Obligation</span><span>Assignee</span><span>Status</span></div>
    <div class="tlr"><div class="tband">${bands.map(b => bar(b, 'bd', `<span>${esc(b.label)}</span>`)).join('')}</div>
     <div class="tunit">${units.map(u => bar(u, `un${u.we ? ' we' : ''}`, `<span>${esc(u.label)}${u.sub ? `<small>${esc(u.sub)}</small>` : ''}</span>`)).join('')}</div></div></div>
   <div class="tlrow tlload"><div class="tll"><span>Open deadlines per ${esc(tl.zoom.replace(/s$/, ''))}</span></div><div class="tlr">${load}</div></div>
   <div class="tlbody"><div class="tlgrid" aria-hidden="true">${grid}${now}</div>${body}</div>
  </div></div></div>
 <p class="sm mute tlnote">Bars show the statutory window from the event or period the rule counts from to the due date. Obligations without such a window are shown as due-date milestones (◆). Highlighted counts mark periods with three or more open deadlines, or two or more high-priority ones; hover a count to see who has several. No durations, planned dates or dependencies are invented.</p>`;
}
function tlRestore(){
 const s = document.getElementById('tlscroll'); if (!s) return;
 const tl = CAL.tl;
 const at = iso => Math.max(0, diff(tl.last.start, iso) * tl.last.ppd - (s.clientWidth - lw(s)) * 0.3);
 if (tl.jump === 'today') s.scrollLeft = at(today());
 else if (tl.jump === 'start') s.scrollLeft = 0;
 else if (tl.jump) s.scrollLeft = at(tl.jump);
 else if (tl.scroll) { s.scrollLeft = tl.scroll.left; s.scrollTop = tl.scroll.top; }
 tl.jump = null;
 s.onscroll = () => { tl.scroll = {left: s.scrollLeft, top: s.scrollTop}; hideTip(); };
}

/* ---------------- hover preview ---------------- */
let tipEl = null, tipFor = null;
function showTip(el){
 const e = CAL.idx[el.dataset.tip]; if (!e) return;
 if (!tipEl){ tipEl = document.createElement('div'); tipEl.id = 'caltip'; tipEl.setAttribute('role', 'tooltip'); document.body.append(tipEl); }
 tipFor = el;
 const w = e.window;
 tipEl.innerHTML = `<b>${esc(e.title)}</b>${e.period_label ? `<span class="mute">${esc(e.period_label)}</span>` : ''}
  <dl><dt>Due</dt><dd>${esc(K.dL(e.due_date))}</dd>${w ? `<dt>Window</dt><dd>${esc(K.dS(w.start))} – ${esc(K.dS(e.due_date))}<small>From ${esc(w.anchor_label)}${w.basis ? ` · ${esc(w.basis)}` : ''}</small></dd>` : ''}
  <dt>Status</dt><dd><i class="cd ${esc(e.colour)}"></i> ${esc(e.status_label)}</dd><dt>Priority</dt><dd>${esc(e.priority_label)}</dd>
  <dt>Category</dt><dd>${esc(e.category_label)}</dd><dt>Assignee</dt><dd>${esc(e.assignee || 'Unassigned')}</dd></dl>`;
 const r = el.getBoundingClientRect(), tw = tipEl.offsetWidth, th = tipEl.offsetHeight;
 let left = Math.min(Math.max(8, r.left), innerWidth - tw - 8), top = r.bottom + 6;
 if (top + th > innerHeight - 8) top = Math.max(8, r.top - th - 6);
 tipEl.style.left = left + 'px'; tipEl.style.top = top + 'px'; tipEl.classList.add('on');
}
function hideTip(){ tipFor = null; tipEl?.classList.remove('on'); }
document.addEventListener('mouseover', e => {
 if (!X || location.hash.slice(1).split('/')[0] !== 'calendar') return;
 const el = e.target.closest?.('[data-tip]'); if (el === tipFor) return;
 if (el && el.closest('.calpg')) showTip(el); else hideTip();
});
document.addEventListener('focusin', e => { const el = e.target.closest?.('.calpg [data-tip]'); if (el) showTip(el); else hideTip(); });
window.addEventListener('hashchange', hideTip);

/* ---------------- interactions ---------------- */
function dayDialog(iso){
 const arr = Object.values(CAL.idx).filter(e => e.due_date === iso);
 L.dlg(esc(longDate(iso)), `<p class="sm mute">${arr.length} obligation${arr.length === 1 ? '' : 's'} due on this date.</p>${dayList(arr)}`);
}
document.addEventListener('click', e => {
 if (!X || !window.P2?.on) return;
 const t = e.target.closest('[data-cal]'); if (!t) return;
 const a = t.dataset.cal, tl = CAL.tl;
 if (a === 'day'){
  if (e.target.closest('a,button')) return;          // a card or "+N more" inside the cell
  CAL.sel = CAL.sel === t.dataset.date ? null : t.dataset.date;
  if (CAL.sel && !CAL.side) { X.render(); dayDialog(CAL.sel); return; }
 }
 else if (a === 'more'){ e.preventDefault(); CAL.sel = t.dataset.date; dayDialog(t.dataset.date); }
 else if (a === 'unsel') CAL.sel = null;
 else if (a === 'view'){ CAL.view = t.dataset.v; if (CAL.view === 'timeline') tl.jump = 'today'; }
 else if (a === 'move'){
  const dl = +t.dataset.d;
  if (CAL.view === 'month'){ CAL.m += dl; if (CAL.m < 1){ CAL.m = 12; CAL.y--; } if (CAL.m > 12){ CAL.m = 1; CAL.y++; } CAL.sel = null; }
  else if (CAL.view === 'timeline'){ const r = tlRange(); tl.anchor = tl.zoom === 'days' ? addD(r.start, 42 * dl) : addM(r.start, {weeks: 6, months: 12, quarters: 36}[tl.zoom] * dl); tl.jump = 'start'; }
  else CAL.y += dl;
 }
 else if (a === 'today'){ CAL.y = X.TODAY.getFullYear(); CAL.m = X.TODAY.getMonth() + 1; CAL.sel = null; tl.anchor = today(); tl.jump = 'today'; }
 else if (a === 'month'){ CAL.m = +t.dataset.m; CAL.view = 'month'; CAL.sel = null; }
 else if (a === 'side'){ CAL.side = !CAL.side; store('lot.calside', CAL.side ? '1' : '0'); }
 else if (a === 'sort'){ CAL.sort = {k: t.dataset.k, dir: CAL.sort.k === t.dataset.k ? -CAL.sort.dir : 1}; }
 else if (a === 'zoom'){   // keep the date in the middle of the view in view
  const r = tlRange(), s = document.getElementById('tlscroll');
  const mid = s ? addD(r.start, Math.round((s.scrollLeft + (s.clientWidth - lw(s)) * 0.3) / (tl.ppd || ZOOM[tl.zoom].ppd))) : null;   // the same 30% focus point tlRestore scrolls to
  tl.zoom = t.dataset.v; tl.ppd = null;
  if (mid && mid >= r.start && mid <= r.end){ tl.anchor = mid; tl.jump = mid; } else tl.jump = 'today';
  if (tl.zoom === 'weeks') tl.anchor = addM((tl.anchor || today()).slice(0, 8) + '01', -2); }
 else if (a === 'fit'){ if (tl.ppd) tl.ppd = null; else { const s = document.getElementById('tlscroll'), r = tlRange(); tl.ppd = Math.max(0.3, ((s?.clientWidth || 900) - lw(s) - 2) / (diff(r.start, r.end) + 1)); } tl.jump = 'start'; }
 else if (a === 'fy'){ tl.anchor = addM(fyStart(tlRange().start), 12 * +t.dataset.d); if (tl.zoom === 'days' || tl.zoom === 'weeks') tl.anchor = fyStart(tl.anchor); tl.jump = 'start'; }
 else return;
 hideTip(); X.render();
});
document.addEventListener('change', e => {
 const t = e.target; if (!X || !window.P2?.on) return;
 if (t.matches('[data-cal-group]')){ CAL.tl.group = t.value; store('lot.tlgroup', t.value); X.render(); }
 else if (t.matches('.calf [data-p3f="financial_year"]') && t.value){   // a chosen financial year also moves the timeline and calendar to it
  const y = +t.value.slice(0, 4); if (y){ CAL.tl.anchor = isoOf(y, 4, 1); CAL.tl.jump = 'start'; if (CAL.view === 'month'){ CAL.y = y; CAL.m = 4; } else if (CAL.view !== 'timeline') CAL.y = y; X.render(); }
 }
});
document.addEventListener('keydown', e => {
 const c = e.target.closest?.('.calpg .cell[data-cal=day]');
 if (c && (e.key === 'Enter' || e.key === ' ') && e.target === c){ e.preventDefault(); c.click(); }
});
})();
