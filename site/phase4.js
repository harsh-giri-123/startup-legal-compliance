/* =====================================================================================
   Phase 4 – corporate governance and documents (account mode only). Loaded before app.js; attached by phase2.js.
   Directors, the share register, meetings, resolutions, the document repository and the document generator.
   Every rule, status, quorum result, template and warning shown here comes from the server (server/directors.py,
   shares.py, meetings.py, documents.py, doc_templates.py, governance_rules.py). The browser decides nothing legal.
   ===================================================================================== */
(() => {
const P4 = window.P4 = {};
let X = null, L = null;
const C = {};                                    // company id -> {path: response}
const UI = {shtab: 'current', mtab: 'overview', repo: {}, asOf: ''};
let ADMIN_TPL = null;
const MAX_BYTES = 10 * 1024 * 1024;
const EXT = ['pdf', 'docx', 'xlsx', 'jpg', 'jpeg', 'png'];

/* ---------------- attach ---------------- */
P4.attach = (ctx, lib) => {
 X = ctx; L = lib;
 Object.assign(X.V, VIEWS);
 const P2 = window.P2, settings = X.V.settings;
 X.V.settings = () => settings() + governanceSettings();
 P2.nav = () => {
  const n = [
   ['', [['home', 'Home', 'home']]],
   ['My company', [['company', 'Company Overview', 'building'], ['directors', 'Directors', 'users'], ['shareholders', 'Shareholders', 'scale']]],
   ['Governance', [['meetings', 'Meetings', 'meet'], ['resolutions', 'Resolutions', 'gavel']]],
   ['Documents', [['repository', 'Document Repository', 'folder'], ['generator', 'Document Generator', 'tmpl']]],
   ['Compliance', [['compliance', 'My Compliance', 'list'], ['calendar', 'Compliance Calendar', 'cal'], ['history', 'Compliance History', 'clock']]],
   ['', [['settings', 'Settings', 'gear']]]];
  if (P2.isAdmin()) n.push(['Administration', [['admin-companies', 'Company assessments', 'db'], ['admin-review', 'Rule execution & review', 'tree'],
   ['admin-jobs', 'Background jobs & tasks', 'clock'], ['admin-templates', 'Template review', 'review']]]);
  return n;
 };
 P2.ADMIN_VIEWS.push('admin-templates');
 const navOf = P2.navOf;
 P2.navOf = r => ({director: 'directors', shareholder: 'shareholders', meeting: 'meetings', resolution: 'resolutions', generate: 'generator'}[r] || navOf(r));
 const alias = window.P3.alias;
 window.P3.alias = r => {
  const m = {people: 'directors', 'my-documents': 'repository', documents: 'repository', records: 'repository', templates: 'generator', governance: 'meetings'}[r];
  if (m){ history.replaceState(null, '', '#' + m); return m; }
  return alias(r);
 };
};
P4.NEEDS_CO = ['directors', 'director', 'shareholders', 'shareholder', 'meetings', 'meeting', 'resolutions', 'resolution', 'repository', 'generator', 'generate'];

/* ---------------- data ---------------- */
const cur = () => { const c = X.CUR(); return c ? (C[c.id] ||= {}) : {}; };
const base = () => `/api/companies/${X.CUR().id}`;
const loading = '<p class="mute">Loading…</p>';
function get(path){
 const d = cur();
 if (path in d) return d[path];
 if (d['~' + path]) return undefined;
 d['~' + path] = 1;
 L.api('GET', base() + path).then(r => { d[path] = r; }).catch(e => { d[path] = null; if (e.status !== 401) X.toast(e.message, 'err'); })
  .finally(() => { delete d['~' + path]; X.render(); });
 return undefined;
}
async function done(msg, ev){
 const c = X.CUR(); C[c.id] = {};
 if (window.P3?.invalidate) window.P3.invalidate(c.id);
 if (ev?.reassessed || ev?.tasks_created || ev?.tasks_closed) await L.reload(c.id).catch(() => {});
 X.toast(msg + outcome(ev), 'ok'); X.render();
}
const outcome = ev => {
 if (!ev) return '';
 const p = [];
 if (ev.tasks_created) p.push(`${ev.tasks_created} new compliance task${ev.tasks_created === 1 ? '' : 's'}`);
 if (ev.tasks_closed) p.push(`${ev.tasks_closed} task${ev.tasks_closed === 1 ? '' : 's'} no longer needed`);
 if (ev.applicability_changes) p.push('requirements re-checked');
 return p.length ? ` ${p.join(', ')}.` : '';
};
const qs = o => { const p = Object.entries(o).filter(([, v]) => v !== '' && v != null); return p.length ? '?' + p.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&') : ''; };

/* ---------------- formatting ---------------- */
const esc = v => X.esc(v);
const dS = s => { if (!s) return '—'; s = String(s); if (s.length > 10 && s.includes('T')) { const d = new Date(s); if (!isNaN(d)) s = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; } return X.fmtS(X.pd(s.slice(0, 10))); };   // timestamps are UTC: show the local date
const n0 = v => v == null ? '—' : Number(v).toLocaleString('en-IN');
const rs = v => v == null ? '—' : '₹' + Number(v).toLocaleString('en-IN', {maximumFractionDigits: 2});
const pill = (t, cls = '') => `<span class="pill ${cls}">${esc(t)}</span>`;
const TONE = {active: 'gr', resigned: '', proposed: 'blu', approved: 'or', effective: 'gr', filed: 'gr', withdrawn: '', scheduled: 'blu', held: 'gr', cancelled: '',
 draft: '', awaiting_approval: 'or', rejected: 'red', executed: 'gr', in_review: 'or', signed: 'gr', met: 'gr', not_met: 'red', manual_review: 'or', not_recorded: '',
 verified: 'gr', pending_verification: 'or', kyc_required: 'red', review_required: 'or', under_review: 'or', deprecated: 'red', prepared: 'blu', sent: 'gr', not_prepared: ''};
const st = (key, label) => pill(label, TONE[key] ?? '');
const card = (icon, n, label, href, cls = '') => `<a class="card stat ${cls}" ${href ? `href="${href}"` : ''}><span class="ic">${X.ic(icon)}</span><div><b>${n}</b><span>${esc(label)}</span></div></a>`;
const can = d => d && d.can_manage;
const taskList = (arr, empty) => window.P3?.taskList ? window.P3.taskList(arr, empty) : '';
const today = () => X.iso(X.TODAY);
const tbl = (heads, rows, empty) => `<div class="scroll"><table class="stack"><thead><tr>${heads.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.length ? rows.join('') : `<tr><td colspan="${heads.length}" class="mute">${esc(empty)}</td></tr>`}</tbody></table></div>`;
const td = (l, v, cls = '') => `<td data-l="${esc(l)}" ${cls ? `class="${cls}"` : ''}>${v}</td>`;
const opt = (arr, val) => arr.map(o => { const [v, l] = Array.isArray(o) ? o : [o.value, o.label]; return `<option value="${esc(v)}" ${String(val ?? '') === String(v) ? 'selected' : ''}>${esc(l)}</option>`; }).join('');
const pairs = obj => Object.entries(obj || {});
const field = (name, label, inner, help = '') => `<label class="fld"><span>${label}</span>${inner}${help ? `<small>${help}</small>` : ''}</label>`;
const ta = (name, label, val = '', attrs = '', help = '') => field(name, label, `<textarea name="${name}" ${attrs}>${esc(val ?? '')}</textarea>`, help);
const btns = (label = 'Save', extra = '') => `<div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><span>${extra}<button class="btn pri">${esc(label)}</button></span></div>`;
const docLink = (id, label = 'Download') => `<a class="btn sm" href="${base()}/evidence/${esc(id)}/download">${esc(label)}</a>`;
const EV_NOTE = '<p class="sm mute">Recorded by your team. This platform does not file anything with the MCA and does not confirm filings.</p>';
function eventsList(evs){
 return evs?.length ? `<ul class="list">${evs.map(e => `<li class="row" style="grid-template-columns:auto minmax(0,1fr) auto"><span class="dot ${e.sample ? 'later' : 'done'}"></span><div><div class="t">${esc(e.label)}${e.sample ? ' ' + pill('Sample') : ''}</div><div class="s">${esc(e.summary)}</div></div><span class="sm mute">${esc(dS(e.date))}</span></li>`).join('')}</ul>` : '<p class="empty">Nothing recorded yet.</p>';
}
function docsList(docs, link){
 const up = link ? `<button class="btn sm" data-p4="upload" data-lt="${esc(link[0])}" data-lid="${esc(link[1])}" data-dt="${esc(link[2] || '')}">${X.ic('upload')} Upload</button>` : '';
 return `<div class="sech"><h2>Documents</h2>${up}</div>` + (docs?.length ? `<ul class="list">${docs.map(d => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="#repository" data-p4="doc" data-id="${esc(d.id)}">${esc(d.name)}</a>${d.sample ? ' ' + pill('Sample') : ''}${d.source === 'generated' ? ' ' + pill('Generated draft', 'or') : ''}</div><div class="s">${esc(d.doc_type_label)} · ${esc(dS(d.uploaded_at))}${d.version > 1 ? ` · version ${d.version}` : ''}</div></div><span class="acts">${d.previewable ? `<a class="btn sm ghost" href="${base()}/evidence/${esc(d.id)}/preview" target="_blank" rel="noopener">Preview</a> ` : ''}${docLink(d.id)}</span></li>`).join('')}</ul>` : '<p class="empty">No documents yet.</p>');
}
const bar = rows => `<div class="own" role="img" aria-label="Ownership: ${esc(rows.map(r => `${r.name} ${r.percentage}%`).join(', '))}">${rows.map((r, i) => `<i style="width:${Math.max(0, r.percentage)}%" class="s${i % 4}"></i>`).join('')}</div>
 <div class="ownl">${rows.map((r, i) => `<span><i class="s${i % 4}"></i>${esc(r.name)} <b>${r.percentage}%</b></span>`).join('')}</div>`;

/* ---------------- views ---------------- */
const VIEWS = {};

/* ---- directors ---- */
VIEWS.directors = () => {
 const d = get('/directors');
 const head = `<h1>Directors</h1><p class="lede">Who is on your board, every appointment and resignation, and what each change requires.</p>`;
 if (d === undefined) return head + loading;
 if (!d) return head;
 const k = d.counts, act = d.directors.filter(x => x.status === 'active'), past = d.directors.filter(x => x.status !== 'active');
 const row = x => `<tr>${td('Director', `<a href="#director/${esc(x.id)}"><b>${esc(x.name)}</b></a>${x.attention.length ? `<div class="sm" style="color:var(--or,#b45309)">${esc(x.attention.join(' · '))}</div>` : ''}`)}
  ${td('DIN', esc(x.din || '—'))}${td('Designation', esc(x.designation))}${td(x.status === 'active' ? 'Appointed' : 'Left', esc(dS(x.status === 'active' ? x.appointment_date : x.cessation_date)))}
  ${td('Status', st(x.status, x.status_label))}${td('DIN / KYC', `${st(x.din_status, x.din_status_label)}`)}${td('', `<a class="btn sm" href="#director/${esc(x.id)}">View</a>`)}</tr>`;
 return head + `
 <div class="sum sum4">${card('users', k.total, 'directors on record')}${card('check', k.active, 'active', '', 't-gr')}${card('clock', k.resigned, 'resigned')}
  ${card('alert', k.attention, 'need attention', '', k.attention ? 't-or' : '')}</div>
 ${d.min_directors && act.length < d.min_directors ? `<div class="banner">A private company needs at least ${d.min_directors} directors (Companies Act, s.149(1)). You have ${act.length}.</div>` : ''}
 <section class="card sec"><div class="sech"><h2>Board of directors</h2><span>${can(d) ? '<button class="btn pri" data-p4="dir-add">Add Director</button> ' : ''}<a class="btn" href="#directors" data-p4="scroll" data-to="dirhist">View History</a></span></div>
  ${tbl(['Director', 'DIN', 'Designation', 'Appointment date', 'Status', 'DIN / KYC', ''], act.map(row), 'No active directors recorded.')}</section>
 ${d.pending.length ? `<section class="card sec"><div class="sech"><h2>Changes in progress</h2></div>${pendingEvents(d.pending, can(d))}<p class="sm mute">A proposed or approved change does not change your board. It takes effect only when you record it as legally effective.</p></section>` : ''}
 <section class="card sec"><div class="sech"><h2>Upcoming director deadlines</h2><a class="sm" href="#compliance">All tasks</a></div>${taskList(d.tasks, 'No open director tasks.')}
  <p class="sm mute">KYC deadlines come from your compliance tasks, which follow the verified rules. Where a rule is still being verified, no date is shown.</p></section>
 ${past.length ? `<section class="card sec"><div class="sech"><h2>Former directors</h2></div>${tbl(['Director', 'DIN', 'Designation', 'Left on', 'Status', 'DIN / KYC', ''], past.map(row), '')}</section>` : ''}
 <section class="card sec" id="dirhist"><div class="sech"><h2>Change history</h2></div>${dirHistory()}</section>`;
};
function dirHistory(){
 const all = get('/corporate-events');
 if (all === undefined) return loading;
 const evs = (all?.events || []).filter(e => e.type.startsWith('director_'));
 return eventsList(evs);
}
function pendingEvents(evs, manage){
 return `<ul class="list">${evs.map(e => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(e.type_label)}: ${esc(e.name || '')} ${st(e.status, e.status_label)}${e.sample ? ' ' + pill('Sample') : ''}</div>
  <div class="s">${e.type === 'appointment' ? `As ${esc(e.designation || 'Director')} · from ${esc(dS(e.effective_date))}` : `Letter received ${esc(dS(e.submission_date))} · effective ${esc(dS(e.effective_date))}`}${e.reason ? ' · ' + esc(e.reason) : ''}</div></div>
  <span class="acts">${manage ? evActions(e) : ''}</span></li>`).join('')}</ul>`;
}
const evActions = e => [
 e.status === 'proposed' ? `<button class="btn sm" data-p4="dev" data-a="approve" data-id="${esc(e.id)}">Approve internally</button>` : '',
 ['proposed', 'approved'].includes(e.status) ? `<button class="btn sm pri" data-p4="dev" data-a="effective" data-id="${esc(e.id)}" data-date="${esc(e.effective_date || '')}">Record as effective</button>` : '',
 e.status === 'effective' ? `<button class="btn sm" data-p4="dev" data-a="file" data-id="${esc(e.id)}">Record filing</button>` : '',
 ['proposed', 'approved'].includes(e.status) ? `<button class="btn sm ghost" data-p4="dev" data-a="withdraw" data-id="${esc(e.id)}">Withdraw</button>` : ''].join(' ');

VIEWS.director = () => {
 const id = X.arg(), d = get(`/directors/${id}`);
 if (d === undefined) return loading;
 if (!d) return '<p class="empty">Director not found.</p>';
 const x = d.director, m = can(d);
 const kv = (l, v) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`;
 return `<p class="sm"><a href="#directors">← Directors</a></p><h1>${esc(x.name)}</h1>
 <p class="lede">${esc(x.designation)} · ${st(x.status, x.status_label)}${x.attention.length ? ` · <span class="sm">${esc(x.attention.join(' · '))}</span>` : ''}</p>
 <section class="card"><div class="sech"><h2>Details</h2><span>${m ? `<button class="btn sm" data-p4="dir-edit" data-id="${esc(x.id)}">Edit details</button>` : ''} ${m && x.status === 'active' ? `<button class="btn sm ghost" data-p4="dir-resign" data-id="${esc(x.id)}">Record resignation</button>` : ''}</span></div>
  <dl class="p4kv">${kv('DIN', esc(x.din || 'Not recorded'))}${kv('DIN status', st(x.din_status, x.din_status_label))}${kv('KYC status', st(x.kyc_status, x.kyc_status_label))}${kv('KYC last updated', esc(dS(x.kyc_updated_on)))}
   ${kv('Appointed', esc(dS(x.appointment_date)))}${x.cessation_date ? kv('Left the board', esc(dS(x.cessation_date))) : ''}${kv('Category', esc(x.category_label || 'Not set'))}${kv('Executive', esc(x.executive_label || 'Not set'))}
   ${kv('Nominee', x.is_nominee == null ? 'Not set' : x.is_nominee ? `Yes${x.nominee_of ? ' – ' + esc(x.nominee_of) : ''}` : 'No')}${kv('Resident in India', x.is_resident_director == null ? 'Not recorded' : x.is_resident_director ? 'Yes' : 'No')}
   ${kv('Email', esc(x.email || '—'))}${kv('Phone', esc(x.phone || '—'))}</dl>
  <p class="sm mute">"Verified" DIN or KYC status needs a DIN / KYC document attached below. Status is what your team records; it is not checked with the MCA.</p></section>
 ${d.events.some(e => ['proposed', 'approved', 'effective'].includes(e.status)) ? `<section class="card sec"><div class="sech"><h2>Appointment and resignation</h2></div>${pendingEvents(d.events.filter(e => e.status !== 'withdrawn'), m)}${EV_NOTE}</section>` : ''}
 <section class="card sec"><div class="sech"><h2>Related compliance tasks</h2></div>${taskList(d.tasks, 'No open tasks for this director.')}</section>
 <section class="card sec">${docsList(d.documents, m ? ['director', x.id, 'din_kyc'] : null)}</section>
 <section class="card sec"><div class="sech"><h2>History</h2></div><ul class="list">${d.history.map(h => `<li class="row" style="grid-template-columns:auto minmax(0,1fr) auto"><span class="dot done"></span><div><div class="t">${esc(h.what)}</div><div class="s">${esc(h.detail)}</div></div><span class="sm mute">${esc(dS(h.date))}</span></li>`).join('') || '<li class="empty">No history yet.</li>'}</ul></section>`;
};

function dirForm(x, o, mode){
 const add = !x.id;
 return `${add ? `<fieldset class="fld"><legend>What are you recording?</legend><div class="chips"><label class="chip"><input type="radio" name="mode" value="existing" ${mode !== 'proposed' ? 'checked' : ''}> Someone who is already a director</label><label class="chip"><input type="radio" name="mode" value="proposed" ${mode === 'proposed' ? 'checked' : ''}> A proposed appointment</label></div><small>A proposed appointment does not change your board until you record it as effective.</small></fieldset>` : ''}
 <div class="fgrid">${L.inp('full_name', 'Full name', x.name, 'required maxlength="120"')}${L.inp('din', 'DIN', x.din, 'inputmode="numeric" maxlength="8" pattern="[0-9]{8}"', '8 digits')}
 ${L.inp('email', 'Email', x.email, 'type="email" maxlength="254"')}${L.inp('phone', 'Phone', x.phone, 'maxlength="20"')}
 ${add ? L.inp('appointment_date', 'Appointment date', today(), 'type="date" required') : ''}${L.sel('designation', 'Designation', o.designations, x.designation || 'Director')}
 ${L.sel('director_category', 'Category', o.categories.map(c => [c.value, c.label]), x.category)}${L.sel('executive_status', 'Executive / non-executive', o.executive.map(c => [c.value, c.label]), x.executive_status)}
 ${L.sel('is_nominee', 'Nominee director?', [['true', 'Yes'], ['false', 'No']], x.is_nominee == null ? '' : String(!!x.is_nominee))}${L.inp('nominee_of', 'Nominee of (if nominee)', x.nominee_of, 'maxlength="150"')}
 ${L.sel('is_resident_director', 'Stayed in India 182+ days this year?', [['true', 'Yes'], ['false', 'No']], x.is_resident_director == null ? '' : String(!!x.is_resident_director))}
 ${L.sel('din_status', 'DIN status', o.din_status.map(c => [c.value, c.label]), x.din_status)}${L.sel('kyc_status', 'KYC status', o.kyc_status.map(c => [c.value, c.label]), x.kyc_status)}
 ${L.inp('kyc_updated_on', 'KYC last updated', x.kyc_updated_on, `type="date" max="${today()}"`)}</div>
 <p class="sm mute">We only ask for what compliance tracking needs. Date of birth, address and identity numbers are not stored.</p>`;
}

/* ---- shareholders ---- */
VIEWS.shareholders = () => {
 const s = get('/shareholders' + (UI.asOf ? `?as_of=${UI.asOf}` : ''));
 const head = `<h1>Shareholders</h1><p class="lede">Who owns the company. Holdings are worked out from allotments and transfers, never typed in directly.</p>`;
 if (s === undefined) return head + loading;
 if (!s) return head;
 const r = s.register, m = can(s), cat = r.by_category;
 const tabs = [['current', 'Current ownership'], ['history', 'Ownership history'], ['transactions', 'Transactions'], ['classes', 'Share classes']];
 return head + `
 <div class="sum sum4">${card('users', r.rows.length, 'shareholders with shares')}${card('scale', n0(r.total_shares), 'shares issued')}
  ${card('building', (cat.founder?.percentage ?? 0) + '%', 'held by founders')}${card('check', (cat.investor?.percentage ?? 0) + '%', 'held by investors')}</div>
 ${!s.ledger ? ledgerStart(s, m) : ''}
 ${s.pending.length ? `<section class="card sec"><div class="sech"><h2>Not yet effective</h2></div>${txTable(s.pending, m)}<p class="sm mute">A proposed or approved allotment or transfer does not change anyone's holding until you record it as effective.</p></section>` : ''}
 <section class="card sec"><div class="sech"><div class="seg" role="group" aria-label="Shareholder views">${tabs.map(([k, l]) => `<button type="button" data-p4="shtab" data-t="${k}" aria-pressed="${UI.shtab === k}">${esc(l)}</button>`).join('')}</div>
  ${m ? `<span><button class="btn sm" data-p4="sh-add">Add Shareholder</button> ${s.ledger || !s.legacy?.rows.length ? `<button class="btn sm" data-p4="tx" data-t="allotment">Record allotment</button> ` : ''}${s.ledger ? `<button class="btn sm" data-p4="tx" data-t="transfer">Record transfer</button> <button class="btn sm ghost" data-p4="tx" data-t="correction">Correction</button>` : ''}</span>` : ''}</div>
  ${UI.shtab === 'current' ? shCurrent(s) : UI.shtab === 'history' ? shHistory() : UI.shtab === 'transactions' ? txTable(s.transactions, m) : shClasses(s, m)}</section>
 <section class="card sec"><div class="sech"><h2>Share-related compliance tasks</h2><a class="sm" href="#compliance">All tasks</a></div>${taskList(s.tasks, 'No open share-related tasks.')}</section>`;
};
function ledgerStart(s, m){
 const g = s.legacy;
 return `<section class="card sec"><div class="sech"><h2>Start your share register</h2></div>
 <p>The figures below come from your company profile. To keep an accurate register, confirm them once as your opening shareholding. After that, holdings change only through allotments and transfers.</p>
 ${tbl(['Shareholder', 'Shares', 'Ownership'], g.rows.map(x => `<tr>${td('Shareholder', esc(x.name))}${td('Shares', n0(x.shares))}${td('Ownership', x.percentage == null ? '—' : x.percentage + '%')}</tr>`), 'No shareholders in your profile yet.')}
 ${m && g.ready ? `<button class="btn pri" data-p4="opening">Confirm as opening shareholding</button>` : g.rows.length ? `<p class="sm mute">Add the number of shares each shareholder holds (Company Overview → shareholders) to start the register.</p>` : '<p class="sm mute">No shareholders yet. Add them, then record the subscribers\' shares as an allotment.</p>'}</section>`;
}
function shCurrent(s){
 const r = s.as_of?.register || s.register, cap = s.capital;
 const holders = new Set(r.rows.map(x => x.id)), others = s.contacts.filter(x => !holders.has(x.id));
 return `<div class="toolbar"><label>View ownership on<input type="date" data-p4f="asof" value="${esc(UI.asOf)}" max="${today()}"></label>${UI.asOf ? '<button class="btn sm ghost" data-p4="asof-clear">Today</button>' : ''}</div>
 ${r.rows.length ? bar(r.rows) : ''}
 ${tbl(['Shareholder', 'Category', 'Class', 'Shares', 'Ownership'], r.rows.map(x => `<tr>${td('Shareholder', `<a href="#shareholder/${esc(x.id)}">${esc(x.name)}</a>${x.sample ? ' ' + pill('Sample') : ''}`)}${td('Category', esc(x.category_label))}
  ${td('Class', esc(Object.keys(x.by_class).join(', ')))}${td('Shares', n0(x.shares), 'num')}${td('Ownership', `<b>${x.percentage}%</b>`, 'num')}</tr>`).concat(r.rows.length ? [`<tr class="tot">${td('', '<b>Total</b>')}${td('', '')}${td('', '')}${td('Shares', `<b>${n0(r.total_shares)}</b>`, 'num')}${td('', '<b>100%</b>', 'num')}</tr>`] : []), 'No shares recorded in the register yet.')}
 <dl class="p4kv sec">${[['Authorised capital', rs(cap.authorised)], ['Issued capital (nominal)', cap.issued_nominal == null ? 'Add the face value of each class' : rs(cap.issued_nominal)], ['Room to issue more', cap.headroom == null ? '—' : rs(cap.headroom)], ['Paid-up capital (profile)', rs(cap.paid_up)]].map(([l, v]) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`).join('')}</dl>
 ${others.length ? `<h3>Other shareholder records</h3><p class="sm mute">People and entities recorded without shares (for example before an allotment, or after transferring all their shares).</p><ul class="list">${others.map(x => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><a href="#shareholder/${esc(x.id)}">${esc(x.name)}</a><div class="s">${esc(x.category_label)}</div></div><span></span></li>`).join('')}</ul>` : ''}`;
}
function shHistory(){
 const h = get('/shareholders/history');
 if (h === undefined) return loading;
 const list = (h?.history || []).slice().reverse();
 return list.length ? list.map(x => `<div class="hist"><h3>${esc(dS(x.date))} · ${esc(x.type || '')}</h3><p class="sm">${esc(x.change || '')}</p>
  ${tbl(['Shareholder', 'Class', 'Shares', 'Ownership'], x.ownership.map(o => `<tr>${td('Shareholder', esc(o.name))}${td('Class', esc(o.class))}${td('Shares', n0(o.shares), 'num')}${td('Ownership', o.percentage + '%', 'num')}</tr>`), '')}
  <p class="sm mute">Total ${n0(x.total_shares)} shares after this change.</p></div>`).join('') : '<p class="empty">No ownership history yet.</p>';
}
function txTable(txs, m){
 return tbl(['Date', 'Type', 'Details', 'Status', ''], txs.map(t => `<tr>${td('Date', esc(dS(t.date)))}${td('Type', esc(t.type_label) + (t.issue_method_label ? `<div class="sm mute">${esc(t.issue_method_label)}</div>` : ''))}
  ${td('Details', esc(t.summary) + `<div class="sm mute">${esc(t.class || '')}${t.issue_price != null ? ' · issue price ' + rs(t.issue_price) : ''}${t.premium ? ' (premium ' + rs(t.premium) + ')' : ''}${t.consideration_amount != null ? ' · consideration ' + rs(t.consideration_amount) : ''}${t.notes ? ' · ' + esc(t.notes) : ''}</div>`)}
  ${td('Status', st(t.status, t.status_label) + (t.sample ? ' ' + pill('Sample') : ''))}
  ${td('', m ? [t.status === 'proposed' ? `<button class="btn sm" data-p4="txa" data-a="approve" data-id="${esc(t.id)}">Approve</button>` : '', ['proposed', 'approved'].includes(t.status) ? `<button class="btn sm pri" data-p4="txa" data-a="effective" data-id="${esc(t.id)}" data-date="${esc(t.date)}">Make effective</button> <button class="btn sm ghost" data-p4="txa" data-a="withdraw" data-id="${esc(t.id)}">Withdraw</button>` : ''].join(' ') : '')}</tr>`), 'No transactions recorded.');
}
function shClasses(s, m){
 return `${tbl(['Class', 'Type', 'Face value', 'Voting rights', 'Dividend rights', ''], s.classes.map(c => `<tr>${td('Class', esc(c.name) + (c.default ? ' ' + pill('Default') : ''))}${td('Type', esc(c.type === 'preference' ? 'Preference' : 'Equity'))}${td('Face value', c.face_value == null ? 'Not recorded' : rs(c.face_value))}
  ${td('Voting rights', esc(c.voting_rights || '—'))}${td('Dividend rights', esc(c.dividend_rights || '—'))}${td('', m ? `<button class="btn sm" data-p4="cls" data-id="${esc(c.id)}">Edit</button>` : '')}</tr>`), 'The default class "Equity shares" is created with your first transaction.')}
 ${m ? '<button class="btn sm sec" data-p4="cls">Add share class</button>' : ''}`;
}
VIEWS.shareholder = () => {
 const id = X.arg(), d = get(`/shareholders/${id}`);
 if (d === undefined) return loading;
 if (!d) return '<p class="empty">Shareholder not found.</p>';
 const h = d.holder, sd = cur()['/shareholders'];
 return `<p class="sm"><a href="#shareholders">← Shareholders</a></p><h1>${esc(h.name)}</h1><p class="lede">${esc(h.category_label)} · ${n0(d.shares)} shares</p>
 <section class="card"><div class="sech"><h2>Contact details</h2>${can(sd) ? `<button class="btn sm" data-p4="sh-edit" data-id="${esc(h.id)}">Edit</button>` : ''}</div>
  <dl class="p4kv">${[['Type', h.type], ['Email', h.email || '—'], ['Phone', h.phone || '—'], ['Address', h.address || '—']].map(([l, v]) => `<div><dt>${esc(l)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
  <p class="sm mute">Changing contact details does not change the share history.</p></section>
 <section class="card sec"><div class="sech"><h2>Transactions</h2></div>${txTable(d.transactions, false)}</section>
 <section class="card sec">${docsList(d.documents, can(sd) ? ['shareholder', h.id, 'share_certificate'] : null)}</section>`;
};

/* ---- meetings ---- */
VIEWS.meetings = () => {
 const d = get('/meetings');
 const head = `<h1>Meetings</h1><p class="lede">Board meetings and general meetings: agenda, notice, attendance, quorum, decisions and minutes.</p>`;
 if (d === undefined) return head + loading;
 if (!d) return head;
 const k = d.counts;
 const mrow = x => `<tr>${td('Meeting', `<a href="#meeting/${esc(x.id)}"><b>${esc(x.title)}</b></a>${x.sample ? ' ' + pill('Sample') : ''}<div class="sm mute">${esc(x.type_label)}</div>`)}${td('Date', esc(dS(x.date)) + (x.start_time ? ` <span class="sm mute">${esc(x.start_time)}</span>` : ''))}
  ${td('Status', st(x.status, x.status_label))}${td('Notice', st(x.notice_status, x.notice_label))}${td('Minutes', x.minutes ? st(x.minutes_status || 'draft', x.minutes) : '—')}${td('', `<a class="btn sm" href="#meeting/${esc(x.id)}">Open</a>`)}</tr>`;
 return head + `
 <div class="sum sum4">${card('meet', k.upcoming, 'upcoming', '', 't-ne')}${card('check', k.held, 'held', '', 't-gr')}${card('file', k.awaiting_minutes, 'awaiting minutes', '', k.awaiting_minutes ? 't-or' : '')}${card('gavel', k.draft_resolutions, 'draft resolutions', '#resolutions')}</div>
 ${d.overdue_to_close.length ? `<div class="banner">${d.overdue_to_close.length} meeting${d.overdue_to_close.length === 1 ? '' : 's'} dated in the past ${d.overdue_to_close.length === 1 ? 'is' : 'are'} still "scheduled". Open ${d.overdue_to_close.length === 1 ? 'it' : 'them'} to record attendance and mark as held, or cancel.</div>` : ''}
 <section class="card sec"><div class="sech"><h2>Upcoming meetings</h2>${can(d) ? '<button class="btn pri" data-p4="mt-add">Schedule meeting</button>' : ''}</div>
  ${d.upcoming.length ? tbl(['Meeting', 'Date', 'Status', 'Notice', 'Minutes', ''], d.upcoming.map(mrow), '') : '<p class="empty">No meetings scheduled.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>All meetings</h2></div>${tbl(['Meeting', 'Date', 'Status', 'Notice', 'Minutes', ''], d.meetings.map(mrow), 'No meetings yet.')}</section>
 <section class="card sec"><div class="sech"><h2>Recent governance activity</h2></div>${eventsList(d.activity)}</section>`;
};
VIEWS.meeting = () => {
 const id = X.arg(), d = get(`/meetings/${id}`);
 if (d === undefined) return loading;
 if (!d) return '<p class="empty">Meeting not found.</p>';
 const mt = d.meeting, m = can(d), q = d.quorum, held = mt.status === 'held', open = mt.status !== 'cancelled';
 const notice = d.notice;
 const mins = d.minutes[0];
 const genLink = tpl => `<a class="btn sm" href="#generate/${tpl}" data-p4="gen-for" data-tpl="${tpl}" data-rec="${esc(mt.id)}">`;
 return `<p class="sm"><a href="#meetings">← Meetings</a></p><h1>${esc(mt.title)}</h1>
 <p class="lede">${esc(mt.type_label)} · ${esc(dS(mt.date))}${mt.start_time ? ' at ' + esc(mt.start_time) : ''} · ${esc(mt.mode_label)} · ${st(mt.status, mt.status_label)}${mt.sample ? ' ' + pill('Sample') : ''}</p>
 ${m && open ? `<div class="toolbar">${mt.status === 'scheduled' ? `<button class="btn sm" data-p4="mt-edit">Edit details</button> <button class="btn sm pri" data-p4="mt-held" data-id="${esc(mt.id)}">Mark as held</button> <button class="btn sm ghost" data-p4="mt-cancel" data-id="${esc(mt.id)}">Cancel meeting</button>` : `<button class="btn sm" data-p4="mt-edit">Edit details</button>`}</div>` : ''}
 <div class="grid2 sec">
  <section class="card"><div class="sech"><h2>Notice</h2>${st(mt.notice_status, mt.notice_label)}</div>
   <p class="sm">${esc(notice.rule.text)} <span class="mute">(s.${esc(notice.rule.section)}, legal review: ${esc(notice.rule.legal_review_status.toLowerCase())})</span></p>
   ${notice.status === 'ok' ? `<p>Sent ${esc(dS(mt.notice_sent_on))} – ${notice.days_given} day${notice.days_given === 1 ? '' : 's'} before the meeting.</p>` : notice.status === 'short' ? `<div class="banner">The notice was recorded as sent ${notice.days_given} day${notice.days_given === 1 ? '' : 's'} before the meeting, fewer than ${notice.rule.days}. Check with your Company Secretary whether the shorter-notice conditions were met.</div>` : ''}
   ${m && open ? `<div class="toolbar">${mt.type === 'board' ? genLink('TPL-BOARD-NOTICE') + 'Prepare notice</a> ' : ''}${genLink('TPL-AGENDA')}Prepare agenda</a> ${mt.notice_status !== 'sent' ? `<button class="btn sm" data-p4="mt-notice" data-id="${esc(mt.id)}">Record notice as sent</button>` : ''}</div>` : ''}
   <p class="sm mute">Preparing a notice is not the same as serving it. We record what you tell us about sending it.</p></section>
  <section class="card"><div class="sech"><h2>Quorum</h2>${st(q.status, {met: 'Quorum met', not_met: 'Quorum not met', manual_review: 'Manual review required', not_recorded: 'Attendance not recorded'}[q.status])}</div>
   <p>${q.present} present · ${q.required} required${q.required !== q.statutory_minimum ? ` (statutory minimum ${q.statutory_minimum})` : ''}</p>
   ${q.reasons.length ? `<ul class="sm">${q.reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
   <details class="sm"><summary>The rule we use</summary><p class="mute">${esc(q.rule.text)} Companies Act s.${esc(q.rule.section)}. Research: ${esc(q.rule.research_status)}; legal review: ${esc(q.rule.legal_review_status)}.</p></details></section>
 </div>
 <section class="card sec"><div class="sech"><h2>Agenda</h2>${m && open ? '<button class="btn sm" data-p4="ag-add">Add item</button>' : ''}</div>
  ${d.agenda.length ? `<ol class="p4agenda">${d.agenda.map((a, i) => `<li><div class="sech"><div><b>${esc(a.title)}</b>${a.interested_directors ? ' ' + pill('Interested directors', 'or') : ''}${a.description ? `<div class="sm mute">${esc(a.description)}</div>` : ''}</div>
   ${m && open ? `<span class="acts">${i ? `<button class="btn sm ghost" data-p4="ag-move" data-id="${esc(a.id)}" data-d="-1" aria-label="Move up">↑</button>` : ''}${i < d.agenda.length - 1 ? `<button class="btn sm ghost" data-p4="ag-move" data-id="${esc(a.id)}" data-d="1" aria-label="Move down">↓</button>` : ''} <button class="btn sm ghost" data-p4="ag-edit" data-id="${esc(a.id)}">Edit</button>${held ? ` <button class="btn sm" data-p4="ag-out" data-id="${esc(a.id)}">Record outcome</button>` : ` <button class="btn sm ghost" data-p4="ag-del" data-id="${esc(a.id)}">Remove</button>`}</span>` : ''}</div>
   ${a.discussion || a.decision ? `<div class="sm">${a.discussion ? `<p><b>Discussion:</b> ${esc(a.discussion)}</p>` : ''}${a.decision ? `<p><b>Decision:</b> ${esc(a.decision)}${a.voting_outcome ? ` (${esc(a.voting_outcome)})` : ''}</p>` : ''}${a.follow_up ? `<p><b>Follow-up:</b> ${esc(a.follow_up)}${a.responsible ? ' – ' + esc(a.responsible) : ''}</p>` : ''}</div>` : ''}</li>`).join('')}</ol>` : '<p class="empty">No agenda items yet.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>Attendance</h2></div>
  <form data-p4form="attendance" data-id="${esc(mt.id)}">${tbl(['Name', 'Attending as', 'Attendance', 'Mode', 'Joined', 'Left'], d.attendees.map(a => `<tr data-aid="${esc(a.id)}">${td('Name', esc(a.name) + (a.designation ? `<div class="sm mute">${esc(a.designation)}</div>` : ''))}${td('Attending as', esc({director: 'Director', member: 'Member', invitee: 'Invitee'}[a.type]))}
   ${td('Attendance', m && open ? `<select name="status" aria-label="Attendance of ${esc(a.name)}">${opt(pairs(d.options.attendance), a.status)}</select>` : esc(a.status_label))}
   ${td('Mode', m && open ? `<select name="mode" aria-label="Mode"><option value="">—</option>${opt([['physical', 'In person'], ['video', 'Video conference']], a.mode)}</select>` : esc(a.mode || '—'))}
   ${td('Joined', m && open ? `<input name="joined_at" type="time" value="${esc(a.joined_at || '')}" aria-label="Joined at">` : esc(a.joined_at || '—'))}${td('Left', m && open ? `<input name="left_at" type="time" value="${esc(a.left_at || '')}" aria-label="Left at">` : esc(a.left_at || '—'))}</tr>`), 'No attendees.')}
  ${m && open ? `<div class="ferr"></div><div class="toolbar"><button class="btn pri">Save attendance</button> <button type="button" class="btn sm ghost" data-p4="att-add">Add invitee</button></div>` : ''}</form></section>
 <section class="card sec"><div class="sech"><h2>Resolutions</h2>${m && open ? `<button class="btn sm" data-p4="res-add" data-meeting="${esc(mt.id)}">Draft resolution</button>` : ''}</div>${resTable(d.resolutions)}</section>
 <section class="card sec"><div class="sech"><h2>Minutes</h2>${mins ? st(mins.status, mins.status_label) : ''}</div>
  ${!held ? '<p class="empty">Minutes can be prepared once the meeting is marked as held.</p>' : mins ? `<pre class="minutes">${esc(mins.content)}</pre>
   <p class="sm mute">Version ${mins.version} · ${esc(mins.change_note || '')} · ${esc(mins.author || '')} ${esc(dS(mins.created_at))}${mins.approved_at ? ' · approved ' + esc(dS(mins.approved_at)) : ''}</p>` : '<p class="empty">No minutes yet.</p>'}
  ${held && m ? `<div class="toolbar">${!mins ? '<button class="btn pri sm" data-p4="min" data-a="generate">Generate draft minutes</button>' : ''}
   ${mins ? `<button class="btn sm" data-p4="min-edit">Edit (new version)</button>` : ''}${mins?.status === 'draft' ? ' <button class="btn sm" data-p4="min" data-a="submit">Send for review</button>' : ''}
   ${mins && ['draft', 'in_review'].includes(mins.status) && d.can_approve_minutes ? ' <button class="btn sm pri" data-p4="min" data-a="approve">Approve minutes</button>' : ''}
   ${mins && ['approved', 'signed'].includes(mins.status) ? ` <button class="btn sm" data-p4="min-signed">${mins.status === 'signed' ? 'Replace signed copy' : 'Upload signed copy'}</button> ${genLink('TPL-MINUTES')}Download as Word / PDF</a>` : ''}</div>` : ''}
  ${d.minutes.length > 1 ? `<details class="sm"><summary>Version history (${d.minutes.length})</summary><ul>${d.minutes.map(v => `<li>Version ${v.version} – ${esc(v.status_label)} – ${esc(v.change_note || '')} (${esc(v.author || '')}, ${esc(dS(v.created_at))})</li>`).join('')}</ul></details>` : ''}
  <p class="sm mute">Generated minutes are marked "DRAFT – SUBJECT TO REVIEW" until approved. Approval here records your team's approval; the signed copy is the legal record.</p></section>
 <section class="card sec">${docsList(d.documents, m ? ['meeting', mt.id, 'board_minutes'] : null)}</section>`;
};
function resTable(res){
 return tbl(['Resolution', 'Type', 'Status', 'Approved', ''], res.map(r => `<tr>${td('Resolution', `<a href="#resolution/${esc(r.id)}"><b>${esc(r.title)}</b></a>${r.sample ? ' ' + pill('Sample') : ''}<div class="sm mute">${esc(r.subject_label)}${r.meeting ? ' · ' + esc(r.meeting) : ''}</div>`)}
  ${td('Type', esc(r.type_label))}${td('Status', st(r.status, r.status_label))}${td('Approved', esc(dS(r.approval_date)))}${td('', `<a class="btn sm" href="#resolution/${esc(r.id)}">Open</a>`)}</tr>`), 'No resolutions yet.');
}

/* ---- resolutions ---- */
VIEWS.resolutions = () => {
 const d = get('/meetings');
 const head = `<h1>Resolutions</h1><p class="lede">Board and shareholder resolutions: drafts, approvals and what each one requires you to file.</p>`;
 if (d === undefined) return head + loading;
 if (!d) return head;
 return head + `<section class="card"><div class="sech"><h2>All resolutions</h2>${can(d) ? '<button class="btn pri" data-p4="res-add">Draft resolution</button>' : ''}</div>${resTable(d.resolutions)}
  <p class="sm mute">Approving a resolution here records your company's internal approval. Any filing with the Registrar is a separate compliance task.</p></section>`;
};
VIEWS.resolution = () => {
 const id = X.arg(), d = get(`/resolutions/${id}`);
 if (d === undefined) return loading;
 if (!d) return '<p class="empty">Resolution not found.</p>';
 const r = d.resolution, m = can(d), tpl = ['board', 'circular'].includes(r.type) ? 'TPL-BOARD-RES' : 'TPL-SH-RES';
 return `<p class="sm"><a href="#resolutions">← Resolutions</a></p><h1>${esc(r.title)}</h1>
 <p class="lede">${esc(r.type_label)} · ${esc(r.subject_label)} · ${st(r.status, r.status_label)}${r.sample ? ' ' + pill('Sample') : ''}</p>
 ${r.subject_note ? `<p class="note">${esc(r.subject_note)}</p>` : ''}
 <section class="card"><div class="sech"><h2>Text of the resolution</h2>${m && ['draft', 'awaiting_approval'].includes(r.status) ? '<button class="btn sm" data-p4="res-edit">Edit</button>' : ''}</div>
  ${r.content ? `<pre class="minutes">${esc(r.content)}</pre>` : '<p class="empty">No text yet. Your Company Secretary or lawyer should draft or check the wording.</p>'}
  <dl class="p4kv">${[['Meeting', r.meeting ? `<a href="#meeting/${esc(r.meeting_id)}">${esc(r.meeting)}</a>` : (r.type === 'circular' ? 'Passed by circulation' : 'None')], ['Approved on', esc(dS(r.approval_date))],
   ['Votes', r.votes_for == null ? '—' : `${r.votes_for} for, ${r.votes_against ?? 0} against, ${r.votes_abstain ?? 0} abstained`], ['Reference', esc(r.reference || '—')]].map(([l, v]) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`).join('')}</dl>
  ${m ? `<div class="toolbar">${r.status === 'draft' ? '<button class="btn sm" data-p4="ra" data-a="submit">Send for approval</button> ' : ''}${['draft', 'awaiting_approval'].includes(r.status) ? '<button class="btn sm pri" data-p4="res-approve">Record approval</button> <button class="btn sm ghost" data-p4="ra" data-a="reject">Rejected</button> <button class="btn sm ghost" data-p4="ra" data-a="withdraw">Withdraw</button> ' : ''}${r.status === 'approved' ? '<button class="btn sm" data-p4="ra" data-a="execute">Mark as signed / executed</button> ' : ''}
   <a class="btn sm" href="#generate/${tpl}" data-p4="gen-for" data-tpl="${tpl}" data-rec="${esc(r.id)}">${['approved', 'executed'].includes(r.status) ? 'Certified copy' : 'Draft document'} (Word / PDF)</a></div>` : ''}
  ${r.creates_filing_events ? '<p class="sm mute">Approving this kind of resolution can create a filing task (for example with the Registrar). The task appears below and in My Compliance once approved.</p>' : ''}</section>
 <section class="card sec"><div class="sech"><h2>Compliance tasks from this resolution</h2></div>${taskList(d.tasks, ['approved', 'executed'].includes(r.status) ? 'No filing task results from this resolution.' : 'Tasks appear when the resolution is approved.')}</section>
 <section class="card sec">${docsList(d.documents, m ? ['resolution', r.id, 'board_resolution'] : null)}</section>
 <section class="card sec"><div class="sech"><h2>History</h2></div>${eventsList(d.events)}</section>`;
};

/* ---- document repository ---- */
VIEWS.repository = () => {
 const f = UI.repo, d = get('/documents' + qs(f));
 const head = `<h1>Document Repository</h1><p class="lede">All your company documents in one place: incorporation, directors, shareholders, meetings, accounts and compliance.</p>`;
 if (d === undefined) return head + loading;
 if (!d) return head;
 return head + `
 <div class="chips catchips">${[{value: '', label: 'All', count: d.categories.reduce((a, c) => a + c.count, 0)}, ...d.categories].map(c => `<button class="chip ${String(f.category || '') === c.value ? 'on' : ''}" data-p4="repo-cat" data-v="${esc(c.value)}">${esc(c.label)} <b>${c.count}</b></button>`).join('')}</div>
 <div class="toolbar filters"><label>Search<input type="search" data-p4f="search" value="${esc(f.search || '')}" placeholder="Name or description" maxlength="100"></label>
  <label>Type<select data-p4f="doc_type"><option value="">All types</option>${opt(d.doc_types.filter(t => !f.category || t.category === f.category), f.doc_type)}</select></label>
  <label>From<input type="date" data-p4f="date_from" value="${esc(f.date_from || '')}"></label><label>To<input type="date" data-p4f="date_to" value="${esc(f.date_to || '')}"></label>
  <label>Sort<select data-p4f="sort">${opt([['newest', 'Newest first'], ['oldest', 'Oldest first'], ['name', 'Name']], f.sort || 'newest')}</select></label>
  ${Object.values(f).some(Boolean) ? '<button class="btn sm ghost" data-p4="repo-reset">Clear</button>' : ''}${d.can_manage ? ` <button class="btn pri" data-p4="upload">${X.ic('upload')} Upload document</button>` : ''}</div>
 <section class="card">${tbl(['Document', 'Category', 'Related to', 'Uploaded', 'By', 'Status', ''], d.documents.map(x => `<tr>${td('Document', `<a href="#repository" data-p4="doc" data-id="${esc(x.id)}"><b>${esc(x.name)}</b></a><div class="sm mute">${esc(x.doc_type_label)}</div>`)}
  ${td('Category', esc(x.category_label))}${td('Related to', x.links.map(l => esc(l.name)).join('<br>') || '<span class="mute">—</span>')}${td('Uploaded', esc(dS(x.uploaded_at)))}${td('By', esc(x.uploader || '—'))}
  ${td('Status', [x.sample ? pill('Sample') : '', x.source === 'generated' ? pill('Generated draft', 'or') : '', x.version > 1 ? pill('v' + x.version) : '', x.verification_status === 'verified' ? pill('Verified', 'gr') : ''].join(' ') || pill('Uploaded'))}
  ${td('', `${x.previewable ? `<a class="btn sm ghost" href="${base()}/evidence/${esc(x.id)}/preview" target="_blank" rel="noopener">Preview</a> ` : ''}${docLink(x.id)}`)}</tr>`), Object.values(f).some(Boolean) ? 'No documents match these filters.' : 'No documents yet.')}</section>
 <p class="note">Files are private to your workspace and every download is recorded. Replacing a document keeps the earlier versions.</p>`;
};

/* ---- document generator ---- */
VIEWS.generator = () => {
 const d = get('/templates');
 const head = `<h1>Document Generator</h1><p class="lede">Prepare common corporate documents from your company records, as Word and PDF drafts.</p>`;
 if (d === undefined) return head + loading;
 if (!d) return head;
 const cats = {};
 d.templates.forEach(t => (cats[t.category_label] ||= []).push(t));
 const any = d.templates.some(t => !t.ready);
 return head + `${any ? '<div class="banner">Templates marked "Under legal review" have not yet been approved by a qualified reviewer. Documents made from them are drafts only and carry a "DRAFT – NOT LEGALLY REVIEWED" banner. Have them checked by your Company Secretary or lawyer before use.</div>' : ''}
 ${Object.entries(cats).map(([cat, ts]) => `<section class="card sec"><div class="sech"><h2>${esc(cat)}</h2></div><ul class="list">${ts.map(t => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(t.name)} ${st(t.status, t.status_label)}${t.complex ? ' ' + pill('Professional review advised', 'or') : ''}</div>
  <div class="s">${esc(t.provisions.map(p => p.reference).join(' · '))} · version ${t.version}</div></div><span class="acts"><a class="btn sm" href="#generate/${esc(t.id)}">Use template</a></span></li>`).join('')}</ul></section>`).join('')}
 <section class="card sec"><div class="sech"><h2>Documents you generated</h2></div>${tbl(['Document', 'Template status', 'Your review', 'Created', ''], d.generated.map(g => `<tr>${td('Document', esc(g.template) + (g.sample ? ' ' + pill('Sample') : ''))}${td('Template status', esc(g.template_status) + ` <span class="sm mute">v${g.version}</span>`)}
  ${td('Your review', can({can_manage: true}) ? `<select data-p4="gen-review" data-id="${esc(g.id)}" aria-label="Review status">${opt(pairs(d.review_statuses), g.review_status)}</select>` : esc(g.review_label))}${td('Created', esc(dS(g.created_at)) + `<div class="sm mute">${esc(g.author || '')}</div>`)}
  ${td('', `${g.docx ? docLink(g.docx, 'Word') : ''} ${g.pdf ? docLink(g.pdf, 'PDF') : ''}`)}</tr>`), 'Nothing generated yet.')}
  <p class="sm mute">"Your review" is what your team records about a document (for example that your CS checked it). It is not a check by this platform.</p></section>`;
};
VIEWS.generate = () => {
 const tid = X.arg(), rec = UI.genRec?.[tid] || '';
 const d = get(`/templates/${tid}${qs({record_id: rec})}`);
 if (d === undefined) return loading;
 if (!d) return '<p class="empty">Template not found.</p>';
 const t = d.template, needRec = !!t.record;
 return `<p class="sm"><a href="#generator">← Document Generator</a></p><h1>${esc(t.name)}</h1>
 <p class="lede">${st(t.status, t.status_label)} · version ${t.version} · effective ${esc(dS(t.effective_date))}</p>
 ${!t.ready ? '<div class="banner">This template is under legal review. The document will be a draft marked "DRAFT – NOT LEGALLY REVIEWED".</div>' : ''}
 ${t.complex ? '<p class="note">This kind of document should be reviewed by a Company Secretary or lawyer before it is used.</p>' : ''}${t.warning ? `<p class="note">${esc(t.warning)}</p>` : ''}
 <section class="card"><div class="sech"><h2>Legal basis</h2></div><ul class="sm">${t.provisions.map(p => `<li>${esc(p.reference)} <span class="mute">(source ${esc(p.source_id)})</span></li>`).join('')}</ul>
  <details class="sm"><summary>What this template can include</summary><ul class="mute">${t.sections.map(s => `<li>${esc(s)}</li>`).join('')}</ul></details></section>
 <section class="card sec"><form data-p4form="generate" data-id="${esc(tid)}">
  ${needRec ? field('record_id', `Choose the ${esc({meeting: 'meeting', resolution: 'resolution', director_event: 'director change', share_transaction: 'share transaction'}[t.record])}`, `<select name="record_id" data-p4="gen-rec" data-tpl="${esc(tid)}" required><option value="">—</option>${opt(d.records.map(r => [r.id, r.name]), rec)}</select>`, d.records.length ? '' : 'Nothing suitable recorded yet.') : ''}
  ${needRec && !rec ? '<p class="sm mute">Choose a record to fill in the details.</p>' : `<div class="fgrid">${d.fields.map(f => genField(f, d)).join('')}</div>
  <p class="sm mute">Fields are filled in from your company profile and records. Required information is never left out silently: generation stops until it is provided.</p>
  <div class="ferr"></div><button class="btn pri">Generate Word and PDF</button>`}</form></section>`;
};
function genField(f, d){
 const lab = esc(f.label) + (f.required ? ' *' : ''), req = f.required ? 'required' : '';
 if (f.type === 'textarea') return ta(f.key, lab, f.value, `rows="3" ${req}`, esc(f.help || ''));
 if (f.type === 'select') return field(f.key, lab, `<select name="${f.key}" ${req}><option value="">—</option>${opt(f.options, f.value)}</select>`, esc(f.help || ''));
 if (f.type === 'party'){ const r = d.records.find(x => x.id === d.record_id); return field(f.key, lab, `<select name="${f.key}" ${req}><option value="">—</option>${opt((r?.parties || []).map(p => [p.id, `${p.name} (${n0(p.quantity)} shares)`]), f.value)}</select>`); }
 return L.inp(f.key, lab, f.value, `type="${f.type === 'date' ? 'date' : f.type === 'number' ? 'number' : 'text'}" ${req} ${f.type === 'number' ? 'min="0" step="any"' : 'maxlength="300"'}`, esc(f.help || ''));
}

/* ---- administration: template review ---- */
VIEWS['admin-templates'] = () => {
 if (!ADMIN_TPL){ ADMIN_TPL = 'loading'; L.api('GET', '/api/admin/templates').then(r => { ADMIN_TPL = r; }).catch(e => { ADMIN_TPL = null; X.toast(e.message, 'err'); }).finally(() => X.render()); }
 const d = ADMIN_TPL && ADMIN_TPL !== 'loading' ? ADMIN_TPL : null;
 return `<div class="banner">Administration. Record the outcome of a qualified legal review for each template version.</div><h1>Template review</h1>
 <p class="lede">Only templates approved here are shown to companies as ready. Approval must name the reviewer (for example a practising Company Secretary).</p>
 ${d ? d.templates.map(t => `<section class="card sec"><div class="sech"><h2>${esc(t.name)} <span class="sm mute">${esc(t.id)} v${t.version}</span></h2>${st(t.status, t.status_label)}</div>
  <p class="sm">${esc(t.provisions.map(p => `${p.reference} [${p.source_id}]`).join(' · '))}</p>
  <form data-p4form="tpl-review" data-id="${esc(t.id)}" class="fgrid" style="align-items:end">${L.sel('status', 'Status', pairs(d.statuses), t.status)}${L.inp('reviewer_name', 'Reviewer (name and qualification)', '', 'maxlength="120"')}${L.inp('notes', 'Notes', '', 'maxlength="1000"')}<div class="fld"><div class="ferr"></div><button class="btn">Record</button></div></form>
  ${t.history.length ? `<details class="sm"><summary>Review history</summary><ul>${t.history.map(h => `<li>${esc(h.at)} – v${h.template_version} ${esc(h.review_status)} ${esc(h.reviewer_name || '')} ${esc(h.notes || '')}</li>`).join('')}</ul></details>` : ''}</section>`).join('') : loading}`;
};

/* ---- settings: governance ---- */
function governanceSettings(){
 const c = X.CUR(); if (!c || !window.P2.user) return '';
 const g = get('/governance');
 if (!g) return '';
 const s = g.settings;
 const q = (k, label) => `${L.sel(`articles_${k}_quorum`, label, [['unknown', 'Not checked yet'], ['statutory', 'No – the Act\'s minimum applies'], ['higher', 'Yes – a higher number']], s[`articles_${k}_quorum`] || 'unknown')}
  ${L.inp(`articles_${k}_quorum_min`, 'If higher, how many?', s[`articles_${k}_quorum_min`], 'type="number" min="2" max="1000"')}`;
 return `<section class="sec card" id="governance-settings"><div class="sech"><h2>Governance · ${esc(c.name)}</h2></div>
  <p class="sm mute">Quorum is checked against the Companies Act minimum. Your Articles of Association may require more. Until you confirm what they say, quorum shows "Manual review required".</p>
  <form data-p4form="gov" class="fgrid">${q('board', 'Do your Articles set a higher quorum for Board meetings?')}${q('member', 'Do your Articles set a higher quorum for general meetings?')}<div class="fld"><div class="ferr"></div><button class="btn">Save</button></div></form></section>`;
}

/* ---------------- dialogs ---------------- */
function txDlg(kind){
 const s = cur()['/shareholders' + (UI.asOf ? `?as_of=${UI.asOf}` : '')] || cur()['/shareholders'];
 const o = s.options, holders = s.contacts.map(h => [h.id, h.name]), cls = s.classes.map(c => [c.id, c.name]);
 const rows = (role, n) => Array.from({length: n}, (_, i) => `<div class="fgrid prow">${L.sel(`p${i}_holder`, i ? '' : 'Shareholder', holders, '')}${L.inp(`p${i}_qty`, i ? '' : 'Number of shares', '', 'type="number" min="1" step="1"')}${role === 'correction' ? L.sel(`p${i}_role`, i ? '' : 'Change', [['increase', 'Add shares'], ['decrease', 'Remove shares']], 'increase') : L.inp(`p${i}_cert`, i ? '' : 'Certificate no. (optional)', '', 'maxlength="60"')}</div>`).join('');
 const statusSel = L.sel('status', 'Stage', [['proposed', 'Proposed'], ['approved', 'Approved internally'], ['effective', 'Already legally effective']], 'proposed', 'Holdings change only when it is effective.');
 const clsSel = cls.length ? L.sel('share_class_id', 'Share class', cls, cls[0]?.[0]) : '';
 let body = '';
 if (kind === 'allotment') body = `<div class="fgrid">${L.inp('transaction_date', 'Allotment date', today(), 'type="date" required')}${clsSel}${L.sel('issue_method', 'How are the shares issued?', pairs(o.issue_methods), '', '')}
  ${L.inp('issue_price', 'Issue price per share (₹)', '', 'type="number" min="0" step="any"')}${L.sel('consideration_type', 'Consideration', pairs(o.consideration), 'cash')}${L.inp('consideration_amount', 'Total consideration (₹)', '', 'type="number" min="0" step="any"')}
  ${L.inp('application_money_received_on', 'Application money received on', '', `type="date" max="${today()}"`)}${statusSel}</div><h3>Allottees</h3>${rows('allottee', 4)}
  ${L.inp('approval_details', 'Approval (for example board meeting date)', '', 'maxlength="500"')}<p class="sm mute">Add new people first with "Add Shareholder". Filing tasks (for example the return of allotment) are created when the allotment is effective.</p>`;
 else if (kind === 'transfer') body = `<div class="fgrid">${L.inp('transaction_date', 'Date of transfer (registered)', today(), 'type="date" required')}${clsSel}
  ${L.sel('from', 'From (transferor)', holders, '')}${L.sel('to', 'To (transferee)', holders, '')}${L.inp('quantity', 'Number of shares', '', 'type="number" min="1" step="1" required')}${L.inp('certificate_reference', 'New certificate no. (optional)', '', 'maxlength="60"')}
  ${L.sel('consideration_type', 'Consideration', pairs(o.consideration), 'cash')}${L.inp('consideration_amount', 'Consideration (₹)', '', 'type="number" min="0" step="any"')}
  ${L.inp('instrument_executed_on', 'Transfer deed (SH-4) signed on', '', `type="date" max="${today()}"`)}${L.inp('instrument_received_on', 'Deed received by the company on', '', `type="date" max="${today()}"`)}${statusSel}</div>
  ${L.inp('approval_details', 'Approval (for example board meeting date)', '', 'maxlength="500"')}<p class="sm mute">We check that the transferor holds enough shares on that date. The total number of shares does not change.</p>`;
 else body = `<div class="fgrid">${L.inp('transaction_date', 'Correction date', today(), `type="date" required max="${today()}"`)}${clsSel}</div>${rows('correction', 3)}${ta('notes', 'Why is the register being corrected?', '', 'rows="2" required maxlength="1000"')}<p class="sm mute">Corrections take effect immediately and are kept in the history.</p>`;
 L.dlg({allotment: 'Record an allotment', transfer: 'Record a share transfer', correction: 'Correct the share register'}[kind], `<form data-p4form="tx" data-kind="${kind}">${body}${btns()}</form>`);
}
async function upDlg(lt, lid, dt){
 const d = cur()['/documents' + qs(UI.repo)] || cur()['/documents'];
 const types = d?.doc_types || [];
 const recs = lt ? null : (cur()['/documents/records'] ||= await L.api('GET', `${base()}/documents/records`));
 L.dlg('Upload a document', `<form data-p4form="upload" data-lt="${esc(lt || '')}" data-lid="${esc(lid || '')}"><div class="fgrid">
  ${field('file', 'File', '<input type="file" name="file" required accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'PDF, Word, Excel, JPG or PNG, up to 10 MB.')}
  ${L.inp('title', 'Title', '', 'maxlength="150"')}${types.length ? L.sel('doc_type', 'What is it?', types.map(t => [t.value, t.label]), dt || 'other') : `<input type="hidden" name="doc_type" value="${esc(dt || 'other')}">`}
  ${!lt && recs ? `${L.sel('link_type', 'Related to (optional)', pairs(recs.types), '')}${L.sel('link_id', 'Which one?', Object.entries(recs.records).flatMap(([k, v]) => v.map(r => [k + ':' + r.id, `${recs.types[k]}: ${r.name}`])), '')}` : ''}</div>
  ${L.inp('description', 'Description (optional)', '', 'maxlength="500"')}${btns('Upload')}</form>`);
}
async function docDlg(id){
 const d = await L.api('GET', `${base()}/documents/${id}`), x = d.document;
 L.dlg(esc(x.name), `<p class="sm mute">${esc(x.doc_type_label)} · ${esc(x.category_label)} · version ${x.version} · ${esc(x.source_label)}${x.sample ? ' · fictional sample' : ''}</p>
  ${x.description ? `<p>${esc(x.description)}</p>` : ''}${d.generated ? `<p class="note">Generated from template ${esc(d.generated.template_id)} v${d.generated.template_version} (${esc(d.generated.template_status.replace('_', ' '))}). Draft until reviewed.</p>` : ''}
  <div class="toolbar">${x.previewable ? `<a class="btn sm" href="${base()}/evidence/${esc(x.id)}/preview" target="_blank" rel="noopener">Preview</a> ` : ''}${docLink(x.id)}${d.can_manage ? ` <button class="btn sm" data-p4="doc-ver" data-id="${esc(x.id)}">Upload new version</button>` : ''}</div>
  <h3>Related records</h3>${x.links.length ? `<ul class="sm">${x.links.map(l => `<li>${esc(l.type_label)}: ${esc(l.name)}${d.can_manage && l.type !== 'task' ? ` <button class="btn sm ghost" data-p4="doc-unlink" data-id="${esc(x.id)}" data-t="${esc(l.type)}" data-r="${esc(l.id)}">Unlink</button>` : ''}</li>`).join('')}</ul>` : '<p class="sm mute">Not linked to any record.</p>'}
  ${d.can_manage ? `<form data-p4form="doc-link" data-id="${esc(x.id)}" class="fgrid" style="align-items:end"><div id="lnkopts">${loading}</div><div class="fld"><div class="ferr"></div><button class="btn sm">Link</button></div></form>` : ''}
  ${d.versions.length > 1 ? `<h3>Versions</h3><ul class="sm">${d.versions.map(v => `<li>Version ${v.version} – ${esc(v.file_name)} – ${esc(dS(v.uploaded_at))} ${esc(v.uploader || '')} ${docLink(v.id)}</li>`).join('')}</ul>` : ''}`);
 if (d.can_manage){
  const recs = await L.api('GET', `${base()}/documents/records`);
  const el = document.getElementById('lnkopts');
  if (el) el.innerHTML = L.sel('link', 'Link to another record', Object.entries(recs.records).flatMap(([k, v]) => v.map(r => [k + ':' + r.id, `${recs.types[k]}: ${r.name}`])), '');
 }
}

/* ---------------- events ---------------- */
document.addEventListener('change', e => {
 const t = e.target; if (!window.P2?.on || !X) return;
 if (t.matches('[data-p4f]')){
  const k = t.dataset.p4f;
  if (k === 'asof'){ UI.asOf = t.value; } else { UI.repo = {...UI.repo, [k]: t.value}; if (!t.value) delete UI.repo[k]; }
  X.render(); return;
 }
 if (t.dataset.p4 === 'gen-rec'){ (UI.genRec ||= {})[t.dataset.tpl] = t.value; X.render(); return; }
 if (t.dataset.p4 === 'gen-review') act('gen-review', t, e);
 if (t.name === 'link_type'){ const s = t.form.link_id; for (const o of s.options) o.hidden = o.value && !o.value.startsWith(t.value + ':'); s.value = ''; }
});
document.addEventListener('click', e => {
 const t = e.target.closest('[data-p4]'); if (!t || !window.P2?.on || !X || t.tagName === 'SELECT') return;
 act(t.dataset.p4, t, e);
});
const dialogYes = (title, html, label, fn) => { L.dlg(title, `${html}<div class="ferr"></div><div class="wnav"><button class="btn ghost" data-close>Cancel</button><button class="btn pri" id="p4yes">${esc(label)}</button></div>`);
 X.$('#p4yes').onclick = async () => { try { await fn(); if (X.$('#dlg').open) X.$('#dlg').close(); } catch (x) { X.$('#dlg .ferr').innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`; } }; };
async function act(a, t, e){
 const B = base(), id = t.dataset.id, D = cur();
 try {
  if (a === 'dir-add'){ const d = D['/directors']; L.dlg('Add a director', `<form data-p4form="dir-add">${dirForm({}, d.options)}${btns('Save')}</form>`); }
  else if (a === 'dir-edit'){ const d = D[`/directors/${id}`]; L.dlg('Edit director', `<form data-p4form="dir-edit" data-id="${esc(id)}">${dirForm(d.director, d.options)}${btns('Save')}</form>`); }
  else if (a === 'dir-resign'){ const x = D[`/directors/${id}`].director;
   L.dlg(`Resignation of ${esc(x.name)}`, `<form data-p4form="dir-resign" data-id="${esc(id)}"><div class="fgrid">${L.inp('submission_date', 'Resignation letter received on', today(), `type="date" required max="${today()}"`)}${L.inp('effective_date', 'Effective from', today(), 'type="date" required')}</div>
    ${ta('reason', 'Reason (optional)', '', 'rows="2" maxlength="500"')}<label class="chk"><input type="checkbox" name="confirm" value="1"> <span>The resignation has already taken effect (update the board now)</span></label>
    <p class="sm mute">The director's record and history are kept. When it takes effect we re-check your requirements and add the resignation tasks. Attach the letter and the board's acknowledgement under Documents.</p>${btns('Record resignation')}</form>`); }
  else if (a === 'dev'){
   const act2 = t.dataset.a;
   if (act2 === 'effective') L.dlg('Record as legally effective', `<form data-p4form="dev" data-a="effective" data-id="${esc(id)}">${L.inp('effective_date', 'Effective date', t.dataset.date && t.dataset.date <= today() ? t.dataset.date : today(), `type="date" required max="${today()}"`)}<p class="sm mute">This updates the register of directors, re-checks your requirements and creates any filing tasks.</p>${btns('Confirm')}</form>`);
   else if (act2 === 'file') L.dlg('Record the filing', `<form data-p4form="dev" data-a="file" data-id="${esc(id)}">${L.inp('filing_reference', 'Filing reference (optional)', '', 'maxlength="60"', 'For example the SRN. We record it as you enter it; we do not check it with the MCA.')}${btns('Save')}</form>`);
   else dialogYes(act2 === 'approve' ? 'Approve internally' : 'Withdraw this change', `<p>${act2 === 'approve' ? 'Record that the change has been approved internally (for example by the Board). The board does not change until it is legally effective.' : 'Withdraw this proposed change? It stays in the history.'}</p>`, 'Yes, continue', async () => { await L.api('POST', `${B}/director-events/${id}/${act2}`, {}); await done('Saved.'); });
  }
  else if (a === 'shtab'){ UI.shtab = t.dataset.t; X.render(); }
  else if (a === 'asof-clear'){ UI.asOf = ''; X.render(); }
  else if (a === 'sh-add' || a === 'sh-edit'){ const s = D['/shareholders'], h = id ? D[`/shareholders/${id}`].holder : {};
   L.dlg(id ? 'Edit contact details' : 'Add a shareholder', `<form data-p4form="${a}" data-id="${esc(id || '')}"><div class="fgrid">${L.inp('shareholder_name', 'Name', h.name, 'required maxlength="150"')}${L.sel('shareholder_type', 'Type', s.options.holder_types.map(x => [x, x[0].toUpperCase() + x.slice(1)]), h.type || 'individual')}
    ${L.sel('holder_category', 'Category', pairs(s.options.holder_categories), h.category)}${L.inp('email', 'Email', h.email, 'type="email" maxlength="254"')}${L.inp('phone', 'Phone', h.phone, 'maxlength="20"')}</div>${ta('address', 'Address (optional)', h.address, 'rows="2" maxlength="500"')}
    ${id ? '' : '<p class="sm mute">Shares are added by recording an allotment or a transfer.</p>'}${btns('Save')}</form>`); }
  else if (a === 'tx') txDlg(t.dataset.t);
  else if (a === 'txa'){
   const act2 = t.dataset.a;
   if (act2 === 'effective') L.dlg('Make effective', `<form data-p4form="txa" data-a="effective" data-id="${esc(id)}">${L.inp('transaction_date', 'Effective date', t.dataset.date <= today() ? t.dataset.date : today(), `type="date" required max="${today()}"`)}<p class="sm mute">Holdings and percentages are recalculated, your requirements are re-checked and filing tasks are created.</p>${btns('Confirm')}</form>`);
   else dialogYes(act2 === 'approve' ? 'Approve internally' : 'Withdraw', `<p>${act2 === 'approve' ? 'Record internal approval. Holdings do not change until it is effective.' : 'Withdraw this transaction? It stays in the history.'}</p>`, 'Yes, continue', async () => { await L.api('POST', `${B}/share-transactions/${id}/${act2}`, {}); await done('Saved.'); });
  }
  else if (a === 'opening') dialogYes('Confirm opening shareholding', '<p>Record the shareholding in your company profile as the starting point of your share register, dated your incorporation date. From then on, holdings change only through allotments and transfers.</p>', 'Confirm', async () => { const r = await L.api('POST', `${B}/share-transactions/opening`, {}); await done('Share register started.', r.event); });
  else if (a === 'cls'){ const c = id ? D['/shareholders'].classes.find(x => x.id === id) : {};
   L.dlg(id ? 'Edit share class' : 'Add a share class', `<form data-p4form="cls" data-id="${esc(id || '')}"><div class="fgrid">${L.inp('class_name', 'Name', c.name, 'required maxlength="80"')}${L.sel('class_type', 'Type', [['equity', 'Equity'], ['preference', 'Preference']], c.type || 'equity')}${L.inp('face_value', 'Face value per share (₹)', c.face_value, 'type="number" min="0" step="any"')}
    ${L.inp('voting_rights', 'Voting rights', c.voting_rights, 'maxlength="300"')}${L.inp('dividend_rights', 'Dividend rights', c.dividend_rights, 'maxlength="300"')}</div>${ta('other_terms', 'Other terms', c.other_terms, 'rows="2" maxlength="1000"')}${btns('Save')}</form>`); }
  else if (a === 'mt-add' || a === 'mt-edit'){
   const o = (D['/meetings'] || D[`/meetings/${X.arg()}`])?.options || (await L.api('GET', `${B}/meetings`)).options, mt = a === 'mt-edit' ? D[`/meetings/${X.arg()}`].meeting : {};
   L.dlg(a === 'mt-add' ? 'Schedule a meeting' : 'Edit meeting', `<form data-p4form="${a}" data-id="${esc(mt.id || '')}"><div class="fgrid">${a === 'mt-add' ? L.sel('meeting_type', 'Type of meeting', pairs(o.types), 'board') : ''}${L.inp('title', 'Title', mt.title || '', 'required maxlength="150"')}
    ${L.inp('meeting_date', 'Date', mt.date || '', 'type="date" required')}${L.inp('start_time', 'Start time', mt.start_time || '', 'type="time"')}${L.inp('end_time', 'End time', mt.end_time || '', 'type="time"')}
    ${L.inp('venue', 'Venue', mt.venue || '', 'maxlength="300"')}${L.sel('mode', 'Mode', pairs(o.modes), mt.mode || 'physical')}${L.sel('chair_director_id', 'Chairperson', o.directors.map(x => [x.id, x.name]), mt.chair_id)}
    ${L.inp('financial_year', 'Financial year (AGM only)', mt.financial_year || '', 'maxlength="7" placeholder="2025-26"')}</div>
    ${a === 'mt-add' ? ta('agenda', 'Agenda (one item per line)', '', 'rows="4" maxlength="5000"') + '<p class="sm mute">Directors are added as attendees for board meetings; shareholders for general meetings.</p>' : ''}${btns('Save')}</form>`); }
  else if (a === 'mt-held') dialogYes('Mark the meeting as held', '<p>Record that this meeting took place on its date. Make sure attendance is saved first. This re-checks your requirements (for example board meeting counts) and lets you prepare minutes.</p>', 'Mark as held', async () => { await L.api('POST', `${B}/meetings/${id}/status/held`, {}); await done('Meeting recorded as held.'); });
  else if (a === 'mt-cancel') dialogYes('Cancel the meeting', '<p>Cancel this meeting? It stays in the history.</p>', 'Cancel meeting', async () => { await L.api('POST', `${B}/meetings/${id}/status/cancel`, {}); await done('Meeting cancelled.'); });
  else if (a === 'mt-notice'){ const o = D[`/meetings/${id}`].options; L.dlg('Record notice as sent', `<form data-p4form="mt-notice" data-id="${esc(id)}"><div class="fgrid">${L.inp('notice_sent_on', 'Sent on', today(), `type="date" required max="${today()}"`)}${L.sel('notice_method', 'How', pairs(o.notice_methods), 'email')}</div><p class="sm mute">We record what you tell us. The platform does not send or serve notices.</p>${btns('Save')}</form>`); }
  else if (a === 'ag-add' || a === 'ag-edit'){ const it = a === 'ag-edit' ? D[`/meetings/${X.arg()}`].agenda.find(x => x.id === id) : {};
   L.dlg(a === 'ag-add' ? 'Add agenda item' : 'Edit agenda item', `<form data-p4form="${a}" data-id="${esc(id || '')}">${L.inp('title', 'Item', it.title || '', 'required maxlength="200"')}${ta('description', 'Notes on this item (optional)', it.description, 'rows="3" maxlength="2000"')}
    <label class="chk"><input type="checkbox" name="interested_directors" value="1" ${it.interested_directors ? 'checked' : ''}> <span>One or more directors are interested in this item</span></label>${btns('Save')}</form>`); }
  else if (a === 'ag-del') dialogYes('Remove agenda item', '<p>Remove this item from the agenda?</p>', 'Remove', async () => { await L.api('POST', `${B}/meetings/${X.arg()}/agenda/delete`, {item_id: id}); await done('Removed.'); });
  else if (a === 'ag-move'){ const ag = D[`/meetings/${X.arg()}`].agenda.map(x => x.id), i = ag.indexOf(id), j = i + +t.dataset.d; [ag[i], ag[j]] = [ag[j], ag[i]]; await L.api('POST', `${B}/meetings/${X.arg()}/agenda/reorder`, {order: ag}); await done('Agenda reordered.'); }
  else if (a === 'ag-out'){ const md = D[`/meetings/${X.arg()}`], it = md.agenda.find(x => x.id === id);
   L.dlg(`Outcome: ${esc(it.title)}`, `<form data-p4form="ag-out" data-id="${esc(id)}">${ta('discussion', 'Discussion', it.discussion, 'rows="3" maxlength="4000"')}${ta('decision', 'Decision', it.decision, 'rows="2" maxlength="4000"')}
    <div class="fgrid">${L.inp('voting_outcome', 'Voting outcome', it.voting_outcome || '', 'maxlength="200"')}${L.inp('responsible', 'Responsible person', it.responsible || '', 'maxlength="200"')}${L.sel('resolution_id', 'Resolution passed', md.resolutions.map(r => [r.id, r.title]), it.resolution_id)}</div>
    ${ta('follow_up', 'Follow-up actions', it.follow_up, 'rows="2" maxlength="4000"')}${btns('Save')}</form>`); }
  else if (a === 'att-add') L.dlg('Add an invitee', `<form data-p4form="att-add"><div class="fgrid">${L.inp('name', 'Name', '', 'required maxlength="120"')}${L.inp('designation', 'Role (for example Company Secretary, auditor)', '', 'maxlength="120"')}</div>${btns('Add')}</form>`);
  else if (a === 'min'){ const act2 = t.dataset.a, msg = {generate: 'Draft minutes generated.', submit: 'Sent for review.', approve: 'Minutes approved.'}[act2];
   const go = async () => { await L.api('POST', `${B}/meetings/${X.arg()}/minutes/${act2}`, {}); await done(msg); };
   if (act2 === 'approve') dialogYes('Approve minutes', '<p>Record that these minutes are approved. The chairperson should then sign them; upload the signed copy as the final record.</p>', 'Approve', go); else await go(); }
  else if (a === 'min-edit'){ const mm = D[`/meetings/${X.arg()}`].minutes[0];
   L.dlg('Edit minutes', `<form data-p4form="min-save">${ta('content', 'Minutes', mm.content, 'rows="18" required maxlength="100000" class="mono"')}${L.inp('change_note', 'What changed?', '', 'maxlength="300"')}${mm.status !== 'draft' ? '<p class="sm mute">Saving creates a new draft version that needs approval again.</p>' : ''}${btns('Save new version')}</form>`); }
  else if (a === 'min-signed') L.dlg('Upload signed minutes', `<form data-p4form="min-signed">${field('file', 'Signed copy', '<input type="file" name="file" required accept=".pdf,.jpg,.jpeg,.png">', 'PDF or a scan, up to 10 MB.')}${btns('Upload')}</form>`);
  else if (a === 'res-add' || a === 'res-edit'){
   const md = D['/meetings'] || await L.api('GET', `${B}/meetings`), o = md.options, r = a === 'res-edit' ? D[`/resolutions/${X.arg()}`].resolution : {meeting_id: t.dataset.meeting || ''};
   const ms = (md.meetings || []).filter(m => m.status !== 'cancelled');
   L.dlg(a === 'res-add' ? 'Draft a resolution' : 'Edit resolution', `<form data-p4form="${a}"><div class="fgrid">${L.sel('subject', 'What is it about?', Object.entries(o.subjects).map(([k, v]) => [k, v.label]), r.subject || 'general')}${L.sel('resolution_type', 'Kind of resolution', pairs(o.resolution_types), r.type || 'board')}
    ${L.sel('meeting_id', 'Meeting (not for circular resolutions)', ms.map(m => [m.id, `${m.title} (${dS(m.date)})`]), r.meeting_id)}${L.inp('reference', 'Reference (optional)', r.reference || '', 'maxlength="80"')}</div>
    ${L.inp('title', 'Title', r.title || '', 'required maxlength="200"')}${ta('content', 'Text of the resolution', r.content, 'rows="6" maxlength="20000"', 'Your Company Secretary or lawyer should draft or check the wording.')}${btns('Save')}</form>`); }
  else if (a === 'res-approve') L.dlg('Record approval', `<form data-p4form="res-approve"><div class="fgrid">${L.inp('approval_date', 'Date passed', D[`/resolutions/${X.arg()}`].resolution.meeting_id ? '' : today(), `type="date" required max="${today()}"`)}${L.inp('votes_for', 'Votes for', '', 'type="number" min="0"')}${L.inp('votes_against', 'Votes against', '', 'type="number" min="0"')}${L.inp('votes_abstain', 'Abstained', '', 'type="number" min="0"')}</div>
   <p class="sm mute">A resolution passed at a meeting carries the meeting's date. This records your internal approval; any filing is tracked separately as a compliance task.</p>${btns('Record approval')}</form>`);
  else if (a === 'ra'){ const act2 = t.dataset.a; dialogYes('Update resolution', `<p>${{submit: 'Send this draft for approval?', reject: 'Record that this resolution was not passed?', withdraw: 'Withdraw this resolution?', execute: 'Record that the resolution has been signed / executed?'}[act2]}</p>`, 'Yes, continue', async () => { await L.api('POST', `${B}/resolutions/${X.arg()}/${act2}`, {}); await done('Saved.'); }); }
  else if (a === 'upload'){ e.preventDefault(); if (!cur()['/documents']) await L.api('GET', `${B}/documents`).then(r => { cur()['/documents'] = r; }); await upDlg(t.dataset.lt, t.dataset.lid, t.dataset.dt); }
  else if (a === 'doc'){ e.preventDefault(); await docDlg(id); }
  else if (a === 'doc-ver'){ L.dlg('Upload a new version', `<form data-p4form="upload" data-replaces="${esc(id)}">${field('file', 'File', '<input type="file" name="file" required accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'The current version is kept in the history.')}${btns('Upload')}</form>`); }
  else if (a === 'doc-unlink'){ await L.api('POST', `${B}/documents/${id}/unlink`, {type: t.dataset.t, id: t.dataset.r}); C[X.CUR().id] = {}; await docDlg(id); X.render(); }
  else if (a === 'repo-cat'){ UI.repo = {...UI.repo, category: t.dataset.v}; if (!t.dataset.v) delete UI.repo.category; delete UI.repo.doc_type; X.render(); }
  else if (a === 'repo-reset'){ UI.repo = {}; X.render(); }
  else if (a === 'gen-for'){ (UI.genRec ||= {})[t.dataset.tpl] = t.dataset.rec; }
  else if (a === 'gen-review'){ await L.api('PUT', `${B}/generated/${id}`, {review_status: t.value}); await done('Saved.'); }
  else if (a === 'scroll'){ e.preventDefault(); document.getElementById(t.dataset.to)?.scrollIntoView({behavior: 'smooth'}); }
 } catch (x) { X.toast(x.message, 'err'); }
}
const yes = v => (v || []).length > 0;
const nul = v => v === '' || v == null ? null : v;
const tri = v => v === 'true' ? true : v === 'false' ? false : null;
async function uploadFile(f, params){
 const file = f.querySelector('input[type=file]').files[0];
 if (!file) throw new Error('Choose a file.');
 const ext = file.name.split('.').pop().toLowerCase();
 if (!EXT.includes(ext)) throw new Error('Use a PDF, Word (.docx), Excel (.xlsx), JPG or PNG file.');
 if (file.size > MAX_BYTES) throw new Error('The limit is 10 MB.');
 if (!file.size) throw new Error('This file is empty.');
 return L.upload(`${base()}/documents${qs({name: file.name, ...params})}`, file);
}
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-p4form]'); if (!f || !window.P2?.on) return;
 e.preventDefault();
 const k = f.dataset.p4form, B = base(), id = f.dataset.id, d = L.formData(f), err = f.querySelector('.ferr');
 const btn = f.querySelector('button.pri, button:not([type=button])'); if (btn) btn.disabled = true;
 const close = () => { if (X.$('#dlg').open) X.$('#dlg').close(); };
 const mid = X.arg();
 try {
  if (k === 'dir-add' || k === 'dir-edit'){
   const body = {full_name: d.full_name, din: nul(d.din), email: nul(d.email), phone: nul(d.phone), designation: d.designation || 'Director', director_category: nul(d.director_category),
    executive_status: nul(d.executive_status), is_nominee: tri(d.is_nominee), nominee_of: nul(d.nominee_of), is_resident_director: tri(d.is_resident_director),
    din_status: nul(d.din_status), kyc_status: nul(d.kyc_status), kyc_updated_on: nul(d.kyc_updated_on)};
   if (k === 'dir-add'){ const r = await L.api('POST', `${B}/board`, {...body, mode: d.mode, appointment_date: d.appointment_date}); close(); await done(d.mode === 'proposed' ? 'Proposed appointment recorded.' : 'Director added.', r.event); }
   else { await L.api('PUT', `${B}/board/${id}`, body); close(); await done('Saved.'); }
  }
  else if (k === 'dir-resign'){ const r = await L.api('POST', `${B}/board/${id}/resign`, {submission_date: d.submission_date, effective_date: d.effective_date, reason: nul(d.reason), confirm: yes(d.confirm)}); close(); await done(r.event ? 'Resignation recorded and effective.' : 'Resignation recorded. Record it as effective on its date.', r.event); }
  else if (k === 'dev'){ await L.api('POST', `${B}/director-events/${id}/${f.dataset.a}`, d); close(); await done('Saved.'); }
  else if (k === 'sh-add'){ await L.api('POST', `${B}/share-register/holders`, {...d, holder_category: nul(d.holder_category), email: nul(d.email), phone: nul(d.phone), address: nul(d.address)}); close(); await done('Shareholder added.'); }
  else if (k === 'sh-edit'){ await L.api('PUT', `${B}/share-register/holders/${id}`, {...d, holder_category: nul(d.holder_category), email: nul(d.email), phone: nul(d.phone), address: nul(d.address)}); close(); await done('Saved.'); }
  else if (k === 'tx'){
   const kind = f.dataset.kind, body = {transaction_type: kind, transaction_date: d.transaction_date, share_class_id: nul(d.share_class_id), status: d.status || 'effective'};
   if (kind === 'transfer'){
    Object.assign(body, {consideration_type: nul(d.consideration_type), consideration_amount: nul(d.consideration_amount), instrument_executed_on: nul(d.instrument_executed_on), instrument_received_on: nul(d.instrument_received_on), approval_details: nul(d.approval_details),
     parties: [{shareholder_id: d.from, role: 'transferor', quantity: +d.quantity || null}, {shareholder_id: d.to, role: 'transferee', quantity: +d.quantity || null, certificate_reference: nul(d.certificate_reference)}]});
   } else {
    body.parties = [0, 1, 2, 3].filter(i => d[`p${i}_holder`]).map(i => ({shareholder_id: d[`p${i}_holder`], role: kind === 'allotment' ? 'allottee' : d[`p${i}_role`], quantity: +d[`p${i}_qty`] || null, certificate_reference: nul(d[`p${i}_cert`])}));
    if (kind === 'allotment') Object.assign(body, {issue_method: nul(d.issue_method), issue_price: nul(d.issue_price), consideration_type: nul(d.consideration_type), consideration_amount: nul(d.consideration_amount), application_money_received_on: nul(d.application_money_received_on), approval_details: nul(d.approval_details)});
    else body.notes = d.notes;
   }
   const r = await L.api('POST', `${B}/share-transactions`, body); close(); await done(r.event ? 'Recorded and effective.' : 'Recorded. Holdings change when you make it effective.', r.event);
  }
  else if (k === 'txa'){ await L.api('POST', `${B}/share-transactions/${id}/${f.dataset.a}`, d); close(); await done('Transaction is now effective.'); }
  else if (k === 'cls'){ const body = {...d, face_value: nul(d.face_value)}; if (id) await L.api('PUT', `${B}/share-classes/${id}`, body); else await L.api('POST', `${B}/share-classes`, body); close(); await done('Saved.'); }
  else if (k === 'mt-add'){
   const r = await L.api('POST', `${B}/meetings`, {...d, financial_year: nul(d.financial_year), chair_director_id: nul(d.chair_director_id), start_time: nul(d.start_time), end_time: nul(d.end_time), agenda: (d.agenda || '').split('\n').map(x => x.trim()).filter(Boolean).map(title => ({title}))});
   close(); await done('Meeting scheduled.'); location.hash = `meeting/${r.meeting.id}`;
  }
  else if (k === 'mt-edit'){ await L.api('PUT', `${B}/meetings/${id}`, {...d, financial_year: nul(d.financial_year), chair_director_id: nul(d.chair_director_id), start_time: nul(d.start_time), end_time: nul(d.end_time)}); close(); await done('Saved.'); }
  else if (k === 'mt-notice'){ await L.api('POST', `${B}/meetings/${id}/status/notice_sent`, d); close(); await done('Notice recorded as sent.'); }
  else if (k === 'ag-add'){ await L.api('POST', `${B}/meetings/${mid}/agenda/add`, {title: d.title, description: nul(d.description), interested_directors: yes(d.interested_directors)}); close(); await done('Item added.'); }
  else if (k === 'ag-edit'){ await L.api('POST', `${B}/meetings/${mid}/agenda/edit`, {item_id: id, title: d.title, description: nul(d.description), interested_directors: yes(d.interested_directors)}); close(); await done('Saved.'); }
  else if (k === 'ag-out'){ await L.api('POST', `${B}/meetings/${mid}/agenda/outcome`, {item_id: id, ...Object.fromEntries(Object.entries(d).map(([a, v]) => [a, nul(v)]))}); close(); await done('Outcome recorded.'); }
  else if (k === 'attendance'){
   const rows = [...f.querySelectorAll('tr[data-aid]')].map(tr => ({id: tr.dataset.aid, status: tr.querySelector('[name=status]').value, mode: nul(tr.querySelector('[name=mode]').value), joined_at: nul(tr.querySelector('[name=joined_at]').value), left_at: nul(tr.querySelector('[name=left_at]').value)}));
   await L.api('PUT', `${B}/meetings/${id}/attendance`, {attendees: rows}); await done('Attendance saved.');
  }
  else if (k === 'att-add'){ await L.api('PUT', `${B}/meetings/${mid}/attendance`, {add: d}); close(); await done('Invitee added.'); }
  else if (k === 'min-save'){ await L.api('POST', `${B}/meetings/${mid}/minutes/save`, {content: d.content, change_note: nul(d.change_note), reopen: true}); close(); await done('New version saved.'); }
  else if (k === 'min-signed'){ const r = await uploadFile(f, {doc_type: 'board_minutes', title: 'Signed minutes', link_type: 'meeting', link_id: mid}); await L.api('POST', `${B}/meetings/${mid}/minutes/signed`, {document_id: r.document.id}); close(); await done('Signed minutes uploaded.'); }
  else if (k === 'res-add' || k === 'res-edit'){
   const body = {resolution_type: d.resolution_type, subject: d.subject || 'general', meeting_id: nul(d.meeting_id), title: d.title, content: nul(d.content), reference: nul(d.reference)};
   if (k === 'res-add'){ const r = await L.api('POST', `${B}/resolutions`, body); close(); await done('Draft saved.'); location.hash = `resolution/${r.resolution.id}`; }
   else { await L.api('PUT', `${B}/resolutions/${mid}`, body); close(); await done('Saved.'); }
  }
  else if (k === 'res-approve'){ const r = await L.api('POST', `${B}/resolutions/${mid}/approve`, {approval_date: d.approval_date, votes_for: nul(d.votes_for), votes_against: nul(d.votes_against), votes_abstain: nul(d.votes_abstain)}); close(); await done('Approval recorded.' + (r.tasks?.length ? ` ${r.tasks.length} compliance task${r.tasks.length === 1 ? '' : 's'} added.` : '')); }
  else if (k === 'upload'){
   let lt = f.dataset.lt || '', lid = f.dataset.lid || '';
   if (!lt && d.link_id){ [lt, lid] = d.link_id.split(':'); }
   await uploadFile(f, {doc_type: d.doc_type, title: d.title, description: d.description, link_type: lt, link_id: lid, replaces: f.dataset.replaces});
   close(); await done(f.dataset.replaces ? 'New version uploaded.' : 'Document uploaded.');
  }
  else if (k === 'doc-link'){ if (!d.link) throw new Error('Choose a record.'); const [type, rid] = d.link.split(':'); await L.api('POST', `${B}/documents/${id}/links`, {type, id: rid}); C[X.CUR().id] = {}; await docDlg(id); X.render(); }
  else if (k === 'generate'){
   const vals = {...d}; delete vals.record_id;
   const r = await L.api('POST', `${B}/templates/${id}/generate`, {record_id: nul(d.record_id), values: vals});
   C[X.CUR().id] = {};
   L.dlg('Your document is ready', `${r.warnings.length ? `<div class="banner"><ul>${r.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
    <p>${esc(r.title)} – template ${esc(r.template_status_label.toLowerCase())}. It is saved in your Document Repository as a draft.</p>
    <div class="toolbar">${r.documents.docx ? docLink(r.documents.docx, 'Download Word') : ''} ${r.documents.pdf ? docLink(r.documents.pdf, 'Download PDF') : ''}</div>
    <div class="wnav"><a class="btn ghost" href="#repository" data-close>Open repository</a><button class="btn pri" data-close>Done</button></div>`);
   X.render();
  }
  else if (k === 'tpl-review'){ await L.api('PUT', `/api/admin/templates/${id}`, {status: d.status, reviewer_name: nul(d.reviewer_name), notes: nul(d.notes)}); ADMIN_TPL = null; for (const c of Object.keys(C)) C[c] = {}; X.toast('Review recorded.', 'ok'); X.render(); }
  else if (k === 'gov'){ await L.api('PUT', `${B}/governance`, d); await done('Governance settings saved.'); }
 } catch (x) { if (err) err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`; else X.toast(x.message, 'err'); }
 finally { if (btn && document.body.contains(btn)) btn.disabled = false; }
});
})();
