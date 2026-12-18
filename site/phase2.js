/* =====================================================================================
   Phase 2 – account mode. Active only when the backend answers GET /api/health.
   Every applicability result shown here comes from the server's rules engine; the browser
   never evaluates or submits legal results. Static deployments keep the Phase 1 local mode.
   ===================================================================================== */
(() => {
const P2 = window.P2 = {on: false, user: null, tenants: [], invitations: [], tid: null, authConfigured: true, ended: false};
let X = null;                     // context handed over by app.js (functions and views)
let csrf = null, META = null;
const CO = {};                    // company id -> {row, profile, view, records, history}
let W2 = null;                    // onboarding wizard state
let Q = null;                     // questionnaire state {cid, data, cat}
let ADM = {cid: null, version: null};

/* ---------------- API ---------------- */
class ApiError extends Error { constructor(status, body){ super(body?.error || `HTTP ${status}`); this.status = status; this.fields = body?.fields || {}; } }
async function api(method, path, body){
 const h = {Accept: 'application/json'};
 if (body !== undefined) h['Content-Type'] = 'application/json';
 if (method !== 'GET' && csrf) h['X-CSRF-Token'] = csrf;
 const r = await fetch(path, {method, headers: h, body: body === undefined ? undefined : JSON.stringify(body), credentials: 'same-origin', cache: 'no-store'});
 let j = null; try { j = await r.json(); } catch (e) {}
 if (r.status === 401 && P2.user && !path.startsWith('/api/auth/')){ P2.user = null; P2.ended = true; drawAccount(); X.render(); }   // session ended (expired, signed out elsewhere, disabled)
 if (!r.ok) throw new ApiError(r.status, j);
 return j;
}
P2.detect = async () => {
 try { const r = await fetch('/api/health', {cache: 'no-store'}); if (!r.ok) return false; const j = await r.json(); return j && j.mode === 'account'; }
 catch (e) { return false; }
};

/* ---------------- boot ---------------- */
const LKEY = 'lot.account';
const local = () => { try { return JSON.parse(localStorage.getItem(LKEY)) || {}; } catch (e) { return {}; } };
P2.saveLocal = S => { try { localStorage.setItem(LKEY, JSON.stringify({current: S.current, admin: !!S.admin})); } catch (e) {} };

P2.attach = async ctx => {
 X = ctx; P2.on = true;
 const S = X.getS();
 Object.assign(S, {companies: [], directors: [], shareholders: [], meetings: [], documents: [], done: {}});
 const l = local(); S.current = l.current || null; S.admin = !!l.admin;
 Object.assign(X.V, VIEWS);
 if (window.P3) P3.attach(X, LIB);   // Phase 3 compliance management views (site/phase3.js)
 if (window.P4) P4.attach(X, LIB);   // Phase 4 governance and documents (site/phase4.js)
 if (window.AUTH) AUTH.attach(X);    // sign-in page and its frame (site/auth.js)
 if (window.TN) TN.attach(X, LIB);   // organisations, users, invitations, roles, audit (site/tenancy.js)
 const me = await loadMe().catch(e => ({user: null, error: e}));
 P2.authConfigured = me.configured !== false;
 if (me.user){ P2.user = me.user; csrf = me.csrf; setTenants(me); await afterLogin(); }
 drawAccount();
};
/* Organisation (tenant) context. The server decides what the user may see; this only remembers which organisation is open. */
const TKEY = 'lot.tenant';
const TUKEY = 'lot.tenant.user';                  // who chose it: a choice never carries over to another account on this browser
const storedTid = () => { try { return localStorage.getItem(TKEY); } catch (e) { return null; } };
const storedTidUser = () => { try { return localStorage.getItem(TUKEY); } catch (e) { return null; } };
/* A platform administrator's read-only view of an organisation they are not a member of is returned by /api/auth/me
   only when asked for (?tenant=). We ask only for the organisation this same administrator chose; the server checks
   the role and the organisation again, and returns nothing for anyone else or an organisation no longer active. */
async function loadMe(){
 const me = await api('GET', '/api/auth/me');
 const t = storedTid(), u = me.user;
 if (u && u.platform_roles?.includes('platform_super_admin') && t && /^[A-Za-z0-9_-]{1,64}$/.test(t) && storedTidUser() === u.id
     && !(me.tenants || []).some(x => x.id === t))
  return api('GET', `/api/auth/me?tenant=${encodeURIComponent(t)}`);
 return me;
}
function setTenants(me){
 P2.tenants = me.tenants || []; P2.invitations = me.invitations || []; P2.accountUrl = me.account_url;
 let t = storedTid();
 if (P2.isPlatformAdmin() && t && storedTidUser() !== P2.user.id) t = null;   // chosen by someone else on this browser
 P2.tidChosen = P2.tenants.some(x => x.id === t);
 P2.lostTenant = !!t && !P2.tidChosen;          // the organisation opened last time is no longer available
 P2.tid = P2.tidChosen ? t : (P2.tenants[0]?.id || null);
 if (P2.lostTenant && P2.isPlatformAdmin()) P2.tid = null;   // platform administrators choose again: nothing is loaded silently
}
P2.tenant = () => P2.tenants.find(t => t.id === P2.tid) || null;
P2.tcan = perm => !!P2.tenant()?.permissions.includes(perm);          // organisation-level permission (users, companies, audit)
P2.can = (perm, c) => !!(c || X.CUR())?.row?.permissions?.includes(perm);   // permission for one company
P2.switchTenant = (tid, hash = 'home', company = null) => {   // full reload: nothing from the previous organisation stays in memory or on screen
 try { localStorage.setItem(TKEY, tid); localStorage.setItem(TUKEY, P2.user?.id || ''); } catch (e) {}
 const S = X.getS(); S.current = company; P2.saveLocal(S); location.hash = hash; location.reload();
};
P2.refreshMe = async () => { const me = await loadMe(); if (me.user){ P2.user = me.user; csrf = me.csrf; setTenants(me); } return me; };
P2.signIn = (register) => { const ret = '/' + (location.hash || '#home'); location.href = `/api/auth/login?return_to=${encodeURIComponent(ret)}${register ? '&register=1' : ''}`; };
async function afterLogin(){
 META = await api('GET', '/api/meta/onboarding');
 await loadCompanies();
}
async function loadCompanies(){
 const S = X.getS();
 const {companies} = P2.tid ? await api('GET', `/api/companies?tenant=${encodeURIComponent(P2.tid)}`) : {companies: []};
 const keep = {};
 S.companies = companies.map(row => { const c = toCompany(row, CO[row.id]); keep[row.id] = CO[row.id]; return c; });
 for (const k of Object.keys(CO)) if (!keep[k]) delete CO[k];
 if (!S.current || !S.companies.some(c => c.id === S.current)) S.current = S.companies[0]?.id ?? null;
 P2.saveLocal(S);
}
function toCompany(row, cache){
 const c = {id: row.id, account: true, name: row.company_name, type: 'pvt', inc: row.incorporation_date, sample: !!row.is_sample,
  cin: row.cin, industry: row.industry, row, assessed: !!row.assessment, server: null, doneMap: {}, loaded: false};
 if (cache?.view && cache.records){ applyView(c, cache); }
 return c;
}
function applyView(c, d){
 c.server = d.view ? Object.fromEntries(d.view.items.map(i => [i.key, i])) : null;
 c.small = d.view?.assessment.summary.classification?.is_small_company ?? null;
 c.doneMap = Object.fromEntries((d.records || []).map(r => [`${r.obligation_id}|${r.cycle_key}`, r.completed_on]));
 c.firstAgmDone = !!c.doneMap['OB-ANN-002|first'];
 c.loaded = true;
}
async function loadCompany(id, force){
 const S = X.getS(), c = S.companies.find(x => x.id === id); if (!c) return;
 const d = CO[id] ||= {};
 if (force || !d.profile){
  const [profile, recs] = await Promise.all([api('GET', `/api/companies/${id}`), api('GET', `/api/companies/${id}/compliance`)]);
  d.profile = profile; d.records = recs.records;
  d.view = profile.assessment ? await api('GET', `/api/companies/${id}/assessments/current`) : null;
  d.history = null;
 }
 /* keep what only the company list carries (the server's permissions and role for this user): P2.can() reads them */
 Object.assign(c, {name: d.profile.company.company_name, inc: d.profile.company.incorporation_date, row: {...c.row, ...d.profile.company}});
 applyView(c, d);
}
P2.ensure = c => {
 if (!c || c.loaded || c.loading) return false;
 c.loading = true;
 loadCompany(c.id).catch(e => X.toast(e.message, 'err')).finally(() => { c.loading = false; X.render(); });
 return true;
};
async function refresh(id, msg){
 await loadCompanies();
 if (id) await loadCompany(id, true);
 if (msg) X.toast(msg, 'ok');
 X.render();
}
function reassessMsg(ra, base){
 if (!ra) return base;
 if (!ra.created) return base + ' Your obligations did not change.';
 const n = ra.changes.length;
 return `${base} Your assessment was updated (version ${ra.version}): ${n ? `${n} requirement${n === 1 ? '' : 's'} changed` : 'no status changed'}.`;
}

/* ---------------- hooks used by app.js ---------------- */
P2.isAdmin = () => !!P2.user?.platform_roles?.length;
P2.isPlatformAdmin = () => !!P2.user?.platform_roles?.includes('platform_super_admin');   // organisation switcher
P2.platformView = () => !!P2.tenant()?.platform_view;   // viewing an organisation read-only as a platform administrator
P2.ADMIN_VIEWS = ['admin-companies', 'admin-company', 'admin-review'];
P2.NEEDS_ASSESSMENT = ['home', 'compliance', 'calendar', 'task', 'obligations', 'deadlines', 'completed', 'documents'];
/* Phase 3 navigation (Part 14). Applicability assessment, templates and the legal library stay reachable from the pages
   that use them (My Compliance, My Documents, task legal details) rather than as top-level items. */
P2.nav = () => {
 const n = [
  ['', [['home','Home','home']]],
  ['My company', [['company','Company profile','building'], ['people','Directors & shareholders','users']]],
  ['Compliance', [['compliance','My Compliance','list'], ['calendar','Compliance Calendar','cal'], ['history','Compliance History','clock']]],
  ['Documents', [['my-documents','My Documents','folder']]],
  ['', [['settings','Settings','gear']]]];
 if (P2.isAdmin()) n.push(['Administration', [['admin-companies','Company assessments','db'], ['admin-review','Rule execution & review','tree'], ['admin-jobs','Background jobs & tasks','clock']]]);
 return n;
};
P2.ADMIN_VIEWS.push('admin-jobs');
P2.gate = r => {
 if (!P2.user) return 'login';
 if (window.TN){ const t = TN.gate(r); if (t) return t; }
 if (window.P3) r = P3.alias(r);
 const c = X.CUR();
 if (r === 'setup') return 'onboard';
 if (c && !c.loaded){ P2.ensure(c); return 'p2-loading'; }
 if (P2.NEEDS_ASSESSMENT.includes(r) && c && !c.server) return 'p2-pending';
 return r;
};
P2.result = (c, o) => { const i = c.server[o.obligation_id]; return {out: i.raw_outcome, v: i.variant || '', p2: i}; };
P2.kind = (c, o, r) => {
 const id = o.obligation_id, s = r.p2.status;
 if (s === 'APPLICABLE') return null;
 if (s === 'NOT_APPLICABLE') return {kind: 'na', key: `${id}|na`};
 if (s === 'CONDITIONAL') return !c.inc && o.category !== 'Event-based' ? {kind: 'after', key: `${id}|after`} : {kind: 'cond', key: `${id}|cond`, reviewText: r.p2.reason};
 if (s === 'INFORMATION_REQUIRED') return {kind: 'info', key: `${id}|info`, reviewText: r.p2.reason};
 return r.out === 'OUT_OF_SCOPE' ? {kind: 'oos', key: `${id}|oos`} : {kind: 'review', key: `${id}|review`, reviewText: r.p2.reason};
};
P2.setDone = async (c, key, on) => {
 const [oid, cycle] = key.split('|');
 try {
  if (on) await api('PUT', `/api/companies/${c.id}/compliance`, {obligation_id: oid, cycle_key: cycle, completed_on: X.iso(X.TODAY)});
  else await api('DELETE', `/api/companies/${c.id}/compliance/${encodeURIComponent(oid)}/${encodeURIComponent(cycle)}`);
  const recs = await api('GET', `/api/companies/${c.id}/compliance`);
  CO[c.id].records = recs.records; applyView(c, CO[c.id]);
  if (X.$('#dlg').open) X.$('#dlg').close();
  X.render();
 } catch (e) { X.toast(e.message, 'err'); }
};
P2.sampleStatus = () => ({loaded: X.getS().companies.some(c => c.sample)});
P2.confirmSample = kind => confirmSample(kind);
P2.detailExtra = a => {
 const p = a.r?.p2; if (!p) return '';
 const miss = (p.missing_information || []).map(m => `<li>${esc(m.label)} ${fixLink(m.provide)}</li>`).join('');
 return `<div class="qa"><b>Applicability for your company</b><span class="pill ${PILL[p.status]}">${esc(p.status_label)}</span> ${esc(p.reason)}
  ${miss ? `<ul style="margin:6px 0 0;padding-left:18px">${miss}</ul>` : ''}</div>`;
};

/* ---------------- small helpers ---------------- */
const esc = v => X.esc(v);
const PILL = {APPLICABLE: 'or', NOT_APPLICABLE: '', CONDITIONAL: '', INFORMATION_REQUIRED: 'or', PROFESSIONAL_REVIEW_REQUIRED: 'red'};
const STATUS_ORDER = ['APPLICABLE', 'INFORMATION_REQUIRED', 'PROFESSIONAL_REVIEW_REQUIRED', 'CONDITIONAL', 'NOT_APPLICABLE'];
const STATUS_HELP = {APPLICABLE: 'Apply to your company now', NOT_APPLICABLE: 'Do not apply to your company', CONDITIONAL: 'Apply only if a specific event happens',
 INFORMATION_REQUIRED: 'Need more information from you', PROFESSIONAL_REVIEW_REQUIRED: 'Need a professional\'s interpretation'};
const STATUS_LABEL = {APPLICABLE: 'Applicable', NOT_APPLICABLE: 'Not applicable', CONDITIONAL: 'Conditional', INFORMATION_REQUIRED: 'Information required', PROFESSIONAL_REVIEW_REQUIRED: 'Professional review required'};
const CATS = ['Incorporation', 'Initial compliance', 'Annual compliance', 'Corporate governance', 'Financial compliance', 'Event-based compliance'];
const money = v => v == null || v === '' ? '—' : X.inr(+v);
const dateS = s => s ? X.fmtS(X.pd(s.slice(0, 10))) : '—';
const ynu = v => v == null ? 'Not sure' : v ? 'Yes' : 'No';
const DS = {no_revenue: 'No revenue yet', actual: 'Revenue generated (final)', estimate: 'Revenue generated (estimate)', unavailable: 'Financial information unavailable'};
const fyOf = d => { const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1; return `${y}-${String((y + 1) % 100).padStart(2, '0')}`; };
function fixLink(p){
 if (!p) return '';
 if (p.kind === 'question') return `<a href="#questionnaire" data-p2="q-goto" data-q="${esc(p.id)}">Answer the question</a>`;
 if (p.kind === 'financials') return `<a href="#company" data-p2="fin-edit" data-fy="${esc(p.fy)}">Add FY ${esc(p.fy)} figures</a>`;
 if (p.field === 'directors') return `<a href="#people">Update directors</a>`;
 return `<a href="#company">Update the profile</a>`;
}
function errList(e){
 const f = Object.entries(e.fields || {});
 return f.length ? `<ul class="errs">${f.map(([k, v]) => `<li><b>${esc(LABELS[k.replace(/\[\d+\]\./, '.').split('.').pop()] || k)}</b>: ${esc(v)}</li>`).join('')}</ul>` : `<p class="err">${esc(e.message)}</p>`;
}
const LABELS = {company_name: 'Company name', company_type: 'Company type', cin: 'CIN', incorporation_date: 'Date of incorporation', pin_code: 'PIN code',
 registered_state: 'State', paid_up_share_capital: 'Paid-up capital', authorised_share_capital: 'Authorised capital', full_name: 'Name', din: 'DIN',
 appointment_date: 'Appointment date', cessation_date: 'Date stepped down', shareholder_name: 'Shareholder name', shareholding_percentage: 'Ownership %',
 number_of_shares: 'Number of shares', financial_year: 'Financial year', data_status: 'Financial information', shareholders: 'Shareholders', email: 'Email',
 password: 'Password', name: 'Your name', turnover: 'Turnover'};
const inp = (name, label, val, attrs = '', help = '') => `<label class="fld"><span>${label}</span><input name="${name}" value="${esc(val ?? '')}" ${attrs}>${help ? `<small>${help}</small>` : ''}</label>`;
const sel = (name, label, opts, val, help = '') => `<label class="fld"><span>${label}</span><select name="${name}"><option value="">—</option>${opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(v)}" ${String(val ?? '') === String(v) ? 'selected' : ''}>${esc(l)}</option>`; }).join('')}</select>${help ? `<small>${help}</small>` : ''}</label>`;
const tri = (name, label, val) => `<fieldset class="fld"><legend>${label}</legend><div class="chips">${[['true', 'Yes'], ['false', 'No'], ['', 'Not sure']].map(([v, l]) => `<label class="chip"><input type="radio" name="${name}" value="${v}" ${String(val ?? '') === v || (val == null && v === '') ? 'checked' : ''}> ${l}</label>`).join('')}</div></fieldset>`;
function formData(form){
 const o = {};
 for (const el of form.elements){
  if (!el.name || el.disabled) continue;
  if (el.type === 'radio'){ if (el.checked) o[el.name] = el.value; continue; }
  if (el.type === 'checkbox'){ (o[el.name] ||= []); if (el.checked) o[el.name].push(el.value); continue; }
  o[el.name] = el.value.trim();
 }
 return o;
}
const num = v => v === '' || v == null ? null : Number(v);
const bool = v => v === 'true' ? true : v === 'false' ? false : null;
const dlg = (title, body) => { const d = X.$('#dlg'); d.innerHTML = `<div class="dh"><div><h2 id="dlgt">${title}</h2></div><button class="btn sm ghost" data-close>Close</button></div><div class="db">${body}</div>`; if (!d.open) d.showModal(); };

/* ---------------- account box ---------------- */
function drawAccount(){
 if (P2.user && window.TN){ document.getElementById('acctbox')?.remove(); TN.drawSwitcher(); return; }   // account menu in the top bar (site/orgswitch.js)
 let b = document.getElementById('acctbox');
 if (!b){ b = document.createElement('div'); b.id = 'acctbox'; document.querySelector('.adm')?.prepend(b); }
 const t = P2.tenant();
 b.innerHTML = P2.user ? `<span class="sm">Signed in as <b>${esc(P2.user.name)}</b>${t ? ` · ${esc(t.my_role_label)}` : ''}${P2.isAdmin() ? ' · platform admin' : ''}</span>
  <span class="acts">${P2.accountUrl ? `<a class="btn sm ghost" href="${esc(P2.accountUrl)}" target="_blank" rel="noopener">My account</a>` : ''}<button class="btn sm ghost" data-p2="logout">Sign out</button></span>` : '';
 if (window.TN) TN.drawSwitcher();
}

/* ---------------- views ---------------- */
const VIEWS = {};
/* VIEWS.login: the sign-in page lives in site/auth.js (full-screen, outside the workspace). */
VIEWS['p2-loading'] = () => `<p class="mute">Loading your company…</p>`;
VIEWS['p2-pending'] = () => {
 const c = X.CUR();
 return `<h1>${esc(c.name)}</h1><p class="lede">Your company profile is saved. Answer a few questions so we can work out which legal requirements apply.</p>
 <div class="card"><h2>Next: the applicability questionnaire</h2><p class="mute">About 30 short questions in five groups. Answer "Not sure" whenever you don't know: we will never treat it as "No". You can save and come back.</p>
 <a class="btn pri" href="#questionnaire">Continue the questionnaire</a></div>`;
};

/* ---- home when there is no company yet ---- */
const homeEmpty = () => `<h1>Your Company, Legally on Track</h1><p class="lede">Understand your company's legal responsibilities and stay on top of important deadlines.</p>
 <div class="card"><h2>Let's set up your company</h2><p class="mute">Six short steps: basic details, directors, shareholders, financial information, business information and a final review.</p>
 <div style="display:flex;gap:10px;flex-wrap:wrap"><a class="btn pri" href="#onboard">Add your company</a><a class="btn" href="#settings">Explore with sample data</a></div></div>`;

/* ---- 6-step onboarding ---- */
const STEP_T = ['Basic information', 'Directors', 'Shareholders', 'Financial information', 'Business information', 'Review and confirm'];
function newW2(){ return {i: 0, err: null, d: {company_type: 'PRIVATE_LIMITED'}, dirs: [], shs: [], fins: {}, ans: {}, edit: null}; }
VIEWS.onboard = () => {
 if (!W2) W2 = newW2();
 const s = W2.i, d = W2.d;
 const head = `<div class="wiz wide"><p class="sm mute">Step ${s + 1} of 6 · ${esc(STEP_T[s])}</p><div class="prog"><i style="width:${(s / 6) * 100}%"></i></div>`;
 const nav = (next = 'Continue') => `<div class="ferr">${W2.err ? errList(W2.err) : ''}</div><div class="wnav"><button type="button" class="btn ghost" data-p2="w-back" ${s === 0 ? 'disabled' : ''}>Back</button><span style="display:flex;gap:10px"><a class="btn ghost" href="#home" data-p2="w-cancel">Cancel</a><button class="btn pri">${next}</button></span></div>`;
 if (s === 0) return `${head}<h1>Tell us about your company</h1><div class="help">Your incorporation date drives most deadlines. You can find it and the CIN on your Certificate of Incorporation.</div>
  <form data-p2form="w0">${inp('company_name', 'Company name', d.company_name, 'required maxlength="150"')}
  <fieldset class="fld"><legend>Company type</legend><div class="opts">${META.company_types.map(t => `<label class="opt ${t.available ? '' : 'off'}"><input type="radio" name="company_type" value="${t.value}" ${t.available ? '' : 'disabled'} ${d.company_type === t.value ? 'checked' : ''}><span>${esc(t.label)}${t.available ? '' : ` <span class="pill">Not available yet</span>`}<small>${esc(t.note || 'Companies Act, 2013 rules for private companies.')}</small></span></label>`).join('')}</div></fieldset>
  <div class="fgrid">${inp('cin', 'CIN (optional)', d.cin, 'maxlength="21" pattern="[LUlu][0-9]{5}[A-Za-z]{2}[0-9]{4}(PTC|OPC|ptc|opc)[0-9]{6}" placeholder="U62011KA2026PTC123456"')}
  ${inp('incorporation_date', 'Date of incorporation', d.incorporation_date, `type="date" max="${X.iso(X.TODAY)}"`, 'Leave blank if the company is not incorporated yet.')}</div>
  ${inp('registered_address', 'Registered office address', d.registered_address, 'maxlength="300"')}
  <div class="fgrid">${inp('registered_city', 'City', d.registered_city, 'maxlength="80"')}${sel('registered_state', 'State / Union Territory', META.states, d.registered_state)}${inp('pin_code', 'PIN code', d.pin_code, 'inputmode="numeric" pattern="[1-9][0-9]{5}" maxlength="6"')}</div>
  <div class="fgrid">${sel('industry', 'Industry (for your records)', META.industries, d.industry)}${inp('nature_of_business', 'What the company does (for your records)', d.nature_of_business, 'maxlength="300"')}</div>
  ${nav()}</form></div>`;
 if (s === 1) return `${head}<h1>Who are the directors?</h1><div class="help">A private company needs at least two directors, and at least one must live in India for 182 days or more a year. Add everyone currently on the board.</div>
  ${peopleList(W2.dirs, x => `${esc(x.full_name)}<div class="s">${esc(x.designation || 'Director')}${x.din ? ' · DIN ' + esc(x.din) : ''}${x.appointment_date ? ' · appointed ' + dateS(x.appointment_date) : ''} · lives in India: ${ynu(x.is_resident_director)}</div>`, 'dir')}
  <form data-p2form="w-dir" class="card sub"><h3>${W2.edit?.kind === 'dir' ? 'Edit director' : 'Add a director'}</h3>${dirFields(W2.edit?.kind === 'dir' ? W2.dirs[W2.edit.i] : {appointment_date: d.incorporation_date})}<button class="btn">${W2.edit?.kind === 'dir' ? 'Save director' : 'Add director'}</button></form>
  <form data-p2form="w-next">${W2.dirs.length < 2 ? '<p class="sm mute">You can continue with fewer than two directors. We will flag it as something to fix.</p>' : ''}${nav()}</form></div>`;
 if (s === 2){
  const own = ownership(W2.shs);
  return `${head}<h1>Who owns the shares?</h1><div class="help">List the shareholders and their ownership. Incomplete information is fine: we will ask about anything we need later.</div>
  ${ownBar(own)}
  ${peopleList(W2.shs, x => `${esc(x.shareholder_name)}<div class="s">${esc(cap(x.shareholder_type))}${x.number_of_shares != null ? ' · ' + Number(x.number_of_shares).toLocaleString('en-IN') + ' shares' : ''}${x.shareholding_percentage != null ? ' · ' + x.shareholding_percentage + '%' : ''}</div>`, 'sh')}
  <form data-p2form="w-sh" class="card sub"><h3>${W2.edit?.kind === 'sh' ? 'Edit shareholder' : 'Add a shareholder'}</h3>${shFields(W2.edit?.kind === 'sh' ? W2.shs[W2.edit.i] : {})}<button class="btn">${W2.edit?.kind === 'sh' ? 'Save shareholder' : 'Add shareholder'}</button></form>
  <form data-p2form="w-next">${nav()}</form></div>`;
 }
 if (s === 3) return `${head}<h1>Capital and financial information</h1><div class="help">Last financial year's figures decide the size tests (small company, internal audit, CSR). This year's figures are used for the audit-report (CARO) test. Leave anything you don't know blank: we will mark the affected items as needing information instead of guessing.</div>
  <form data-p2form="w3"><div class="fgrid">${inp('paid_up_share_capital', 'Paid-up share capital (₹)', d.paid_up_share_capital, 'type="number" min="0" step="1"', 'The value of shares actually issued.')}${inp('authorised_share_capital', 'Authorised share capital (₹)', d.authorised_share_capital, 'type="number" min="0" step="1"', 'The maximum in your MOA.')}</div>
  ${wizardYears().map(fy => finBlock(fy, W2.fins[fy] || {}, fy === fyOf(X.TODAY) ? 'This financial year (so far)' : 'Last financial year')).join('')}
  ${nav()}</form></div>`;
 if (s === 4) return `${head}<h1>Business information</h1><div class="help">Only questions that change which legal requirements apply. Choose "Not sure" if you don't know: it will never be treated as "No".</div>
  <form data-p2form="w4">${META.onboarding_questions.map(q => qBlock(q, W2.ans[q.id])).join('')}${nav()}</form></div>`;
 const own = ownership(W2.shs);
 const kv = (k, v) => `<div class="kv"><span>${esc(k)}</span><b>${esc(v ?? '—')}</b></div>`;
 return `${head}<h1>Review and confirm</h1><p class="lede">Check the details. You can change any of them later.</p>
  <section class="card"><div class="sech"><h2>Company</h2><button class="btn sm" data-p2="w-go" data-i="0">Edit</button></div><div class="grid3">${kv('Name', d.company_name)}${kv('Type', 'Private Limited Company')}${kv('Incorporated', d.incorporation_date ? dateS(d.incorporation_date) : 'Not yet')}${kv('CIN', d.cin)}${kv('State', d.registered_state)}${kv('PIN code', d.pin_code)}</div></section>
  <section class="card sec"><div class="sech"><h2>Directors (${W2.dirs.length})</h2><button class="btn sm" data-p2="w-go" data-i="1">Edit</button></div>${W2.dirs.map(x => `<div>${esc(x.full_name)} <span class="mute sm">${esc(x.designation || '')}</span></div>`).join('') || '<p class="mute">None added.</p>'}</section>
  <section class="card sec"><div class="sech"><h2>Shareholders (${W2.shs.length})</h2><button class="btn sm" data-p2="w-go" data-i="2">Edit</button></div>${ownBar(own)}</section>
  <section class="card sec"><div class="sech"><h2>Financial information</h2><button class="btn sm" data-p2="w-go" data-i="3">Edit</button></div><div class="grid3">${kv('Paid-up capital', money(d.paid_up_share_capital))}${kv('Authorised capital', money(d.authorised_share_capital))}${wizardYears().map(fy => kv('FY ' + fy, DS[W2.fins[fy]?.data_status] || 'Not provided')).join('')}</div></section>
  <section class="card sec"><div class="sech"><h2>Business information</h2><button class="btn sm" data-p2="w-go" data-i="4">Edit</button></div>${META.onboarding_questions.map(q => `<div class="sm">${esc(q.text)} <b>${esc(optLabel(q, W2.ans[q.id]))}</b></div>`).join('')}</section>
  <form data-p2form="w-create">${nav('Create Company Profile')}</form></div>`;
};
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
const optLabel = (q, v) => v == null ? 'Not answered' : [].concat(v).map(x => (q.options.find(o => o.value === x) || {label: x}).label).join(', ');
function wizardYears(){
 const cur = fyOf(X.TODAY), d = W2.d.incorporation_date;
 if (!d) return [];
 const fyStart = X.pd(cur.slice(0, 4) + '-04-01');
 return X.pd(d) < fyStart ? [fyOf(new Date(fyStart.getFullYear() - 1, 5, 1)), cur] : [cur];
}
function finBlock(fy, f, title){
 const st = f.data_status || '';
 const m = (k, l, help = '', neg = false) => inp(`${fy}.${k}`, l, f[k], `type="number" step="1" ${neg ? '' : 'min="0"'}`, help);
 return `<fieldset class="card sub fin" data-fy="${fy}"><legend>FY ${fy} · ${title}</legend>
  <div class="opts">${[['no_revenue', 'No revenue yet'], ['actual', 'Revenue generated'], ['unavailable', 'Financial information unavailable']].map(([v, l]) => `<label class="opt"><input type="radio" name="${fy}.data_status" value="${v}" ${st === v || (v === 'actual' && st === 'estimate') ? 'checked' : ''}><span>${l}</span></label>`).join('')}</div>
  <div class="fgrid finf">${m('turnover', 'Turnover (revenue from operations, ₹)')}${m('other_income', 'Other income (₹)')}${m('net_profit', 'Net profit (₹)', 'Negative for a loss.', true)}${m('net_worth', 'Net worth (₹)', '', true)}${m('reserves_and_surplus', 'Reserves and surplus (₹)', 'Negative if losses exceed reserves.', true)}${m('bank_borrowings', 'Owed to banks / financial institutions at year end (₹)')}${m('max_bank_borrowings', 'Highest amount owed to banks during the year (₹)')}${m('deposits', 'Deposits accepted (₹)')}</div></fieldset>`;
}
function qBlock(q, val){
 const multi = q.type === 'multi';
 const v = val ?? (multi ? [] : null);
 return `<fieldset class="q card sub" data-qid="${esc(q.id)}"><legend class="vh">${esc(q.text)}</legend><div class="qt">${esc(q.text)}</div>${q.window ? `<div class="sm mute">Counting ${esc(q.window)}.</div>` : ''}
  <div class="${multi ? 'opts' : 'chips'}">${q.options.map(o => multi ? `<label class="opt"><input type="checkbox" name="${esc(q.id)}" value="${esc(o.value)}" ${[].concat(v).includes(o.value) ? 'checked' : ''}><span>${esc(o.label)}</span></label>`
   : `<label class="chip"><input type="radio" name="${esc(q.id)}" value="${esc(o.value)}" ${v === o.value ? 'checked' : ''}> ${esc(o.label)}</label>`).join('')}</div>
  <details class="why"><summary class="sm">Why we ask</summary><p class="sm mute">${esc(q.why)}</p></details>
  ${q.answered_at ? `<div class="sm mute">Last updated ${esc(dateS(q.answered_at))}${q.state === 'unknown' ? ' · marked Not sure' : ''}</div>` : ''}</fieldset>`;
}
function readAnswers(form){
 const out = {};
 form.querySelectorAll('fieldset.q').forEach(fs => {
  const id = fs.dataset.qid, boxes = [...fs.querySelectorAll('input')];
  if (boxes[0]?.type === 'checkbox'){ const v = boxes.filter(b => b.checked).map(b => b.value); if (v.length) out[id] = v.includes('unknown') ? 'unknown' : v; }
  else { const c = boxes.find(b => b.checked); if (c) out[id] = c.value; }
 });
 return out;
}
const dirFields = x => `<div class="fgrid">${inp('full_name', 'Full name', x.full_name, 'required maxlength="120"')}${inp('din', 'DIN', x.din, 'inputmode="numeric" pattern="[0-9]{8}" maxlength="8"', '8 digits. Leave blank if not allotted yet.')}
 ${sel('designation', 'Designation', META.designations, x.designation || 'Director')}${inp('appointment_date', 'Date of appointment', x.appointment_date, 'type="date"')}${inp('email', 'Email (optional)', x.email, 'type="email" maxlength="254"')}</div>
 ${tri('is_resident_director', 'Lives in India for 182 days or more a year?', x.is_resident_director == null ? null : !!x.is_resident_director)}`;
const shFields = x => `<div class="fgrid">${inp('shareholder_name', 'Name', x.shareholder_name, 'required maxlength="150"')}${sel('shareholder_type', 'Type', META.shareholder_types.map(t => [t, cap(t)]), x.shareholder_type || 'individual')}
 ${inp('number_of_shares', 'Number of shares', x.number_of_shares, 'type="number" min="0" step="1"')}${inp('shareholding_percentage', 'Ownership %', x.shareholding_percentage, 'type="number" min="0" max="100" step="0.01"')}
 ${inp('date_of_acquisition', 'Holding since', x.date_of_acquisition, `type="date" max="${X.iso(X.TODAY)}"`)}</div>`;
const peopleList = (arr, label, kind) => arr.length ? `<ul class="list card">${arr.map((x, i) => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto auto"><div>${label(x)}</div><button class="btn sm" data-p2="w-edit" data-kind="${kind}" data-i="${i}">Edit</button><button class="btn sm ghost" data-p2="w-del" data-kind="${kind}" data-i="${i}">Remove</button></li>`).join('')}</ul>` : '';
function ownership(shs){
 const act = shs.filter(s => (s.status || 'active') === 'active');
 const tot = act.reduce((n, s) => n + (+s.number_of_shares || 0), 0);
 const rows = act.map(s => ({name: s.shareholder_name, pct: s.shareholding_percentage != null && s.shareholding_percentage !== '' ? +s.shareholding_percentage : (tot && act.every(x => x.number_of_shares != null) ? Math.round(10000 * s.number_of_shares / tot) / 100 : null)}));
 const total = Math.round(rows.reduce((n, r) => n + (r.pct || 0), 0) * 100) / 100;
 return {rows, total, complete: rows.length > 0 && rows.every(r => r.pct != null) && Math.abs(total - 100) <= 0.01};
}
function ownBar(own){
 if (!own.rows.length) return '<p class="mute">No shareholders added yet.</p>';
 return `<div class="own" role="img" aria-label="Ownership split">${own.rows.map((r, i) => `<i style="width:${r.pct || 0}%" class="s${i % 4}"></i>`).join('')}</div>
  <div class="ownl">${own.rows.map((r, i) => `<span><i class="s${i % 4}"></i>${esc(r.name)} · ${r.pct == null ? '?' : r.pct + '%'}</span>`).join('')}</div>
  <p class="sm ${own.total > 100.01 ? 'err' : 'mute'}">${own.total > 100.01 ? `Ownership adds up to ${own.total}%. It cannot exceed 100%.` : own.complete ? 'Ownership adds up to 100%.' : `Ownership recorded so far adds up to ${own.total}%. You can complete it later.`}</p>`;
}
async function wizardSubmit(kind, form){
 const S = X.getS(), f = formData(form);
 W2.err = null;
 if (kind === 'w0'){
  Object.assign(W2.d, {company_name: f.company_name, company_type: f.company_type || 'PRIVATE_LIMITED', cin: f.cin.toUpperCase() || null, incorporation_date: f.incorporation_date || null,
   registered_address: f.registered_address || null, registered_city: f.registered_city || null, registered_state: f.registered_state || null, pin_code: f.pin_code || null,
   industry: f.industry || null, nature_of_business: f.nature_of_business || null});
  if (!W2.d.company_name){ W2.err = {fields: {company_name: 'This field is required.'}}; return X.render(); }
  W2.i = 1;
 } else if (kind === 'w-dir' || kind === 'w-sh'){
  const arr = kind === 'w-dir' ? W2.dirs : W2.shs;
  const rec = kind === 'w-dir' ? {full_name: f.full_name, din: f.din || null, designation: f.designation || 'Director', appointment_date: f.appointment_date || null, email: f.email || null, is_resident_director: bool(f.is_resident_director)}
   : {shareholder_name: f.shareholder_name, shareholder_type: f.shareholder_type || 'individual', number_of_shares: num(f.number_of_shares), shareholding_percentage: num(f.shareholding_percentage), date_of_acquisition: f.date_of_acquisition || null};
  const ed = W2.edit && W2.edit.kind === (kind === 'w-dir' ? 'dir' : 'sh') ? W2.edit.i : null;
  const next = arr.slice(); if (ed != null) next[ed] = rec; else next.push(rec);
  if (kind === 'w-sh' && ownership(next).total > 100.01){ X.toast('Ownership cannot add up to more than 100%.', 'err'); return; }
  if (kind === 'w-dir') W2.dirs = next; else W2.shs = next;
  W2.edit = null;
 } else if (kind === 'w-next'){ W2.edit = null; W2.i++; }
 else if (kind === 'w3'){
  W2.d.paid_up_share_capital = num(f.paid_up_share_capital); W2.d.authorised_share_capital = num(f.authorised_share_capital);
  for (const fy of wizardYears()){
   const g = k => f[`${fy}.${k}`];
   const st = g('data_status');
   if (!st){ delete W2.fins[fy]; continue; }
   const rec = {financial_year: fy, data_status: st};
   if (st !== 'unavailable') for (const k of ['turnover', 'other_income', 'net_profit', 'net_worth', 'reserves_and_surplus', 'bank_borrowings', 'max_bank_borrowings', 'deposits']) rec[k] = num(g(k));
   if (st === 'no_revenue'){ rec.turnover = 0; rec.other_income ??= null; }
   rec.paid_up_capital = W2.d.paid_up_share_capital;
   W2.fins[fy] = rec;
  }
  W2.i = 4;
 } else if (kind === 'w4'){ W2.ans = readAnswers(form); W2.i = 5; }
 else if (kind === 'w-create'){
  const body = {...W2.d, directors: W2.dirs, shareholders: W2.shs, financials: Object.values(W2.fins)};
  try {
   const prof = await api('POST', '/api/companies', {...body, tenant_id: P2.tid});
   const cid = prof.company.id;
   if (Object.keys(W2.ans).length) await api('PUT', `/api/companies/${cid}/questionnaire`, {answers: W2.ans});
   W2 = null; S.current = cid; P2.saveLocal(S);
   await loadCompanies();
   Q = null; location.hash = 'questionnaire'; X.toast('Company profile created. Next, a few questions about your company.', 'ok');
   return;
  } catch (e) { W2.err = e; }
 }
 X.render();
}

/* ---- questionnaire ---- */
VIEWS.questionnaire = () => {
 const c = X.CUR();
 if (!c) return homeEmpty();
 if (!Q || Q.cid !== c.id){ Q = {cid: c.id, data: null, cat: 0}; loadQ(); return '<p class="mute">Loading questions…</p>'; }
 if (!Q.data) return '<p class="mute">Loading questions…</p>';
 const cats = [...new Set(Q.data.questions.map(q => q.category))];
 Q.cat = Math.min(Q.cat, cats.length - 1);
 const cat = cats[Q.cat], qs = Q.data.questions.filter(q => q.category === cat);
 const last = Q.cat === cats.length - 1;
 return `<div class="wiz wide"><p class="sm mute">Group ${Q.cat + 1} of ${cats.length} · ${Q.data.answered} of ${Q.data.total} answered (${Q.data.percent}%)${Q.data.last_updated ? ` · last saved ${esc(dateS(Q.data.last_updated))}` : ''}</p>
 <div class="prog"><i style="width:${Q.data.percent}%"></i></div>
 <h1>${esc(qs[0]?.category_label || '')}</h1><div class="help">Answer what you can. "Not sure" is always fine: the requirements it affects will show as needing information, never as "not applicable".</div>
 <div class="chips" style="margin-bottom:12px">${cats.map((k, i) => `<button type="button" class="chip ${i === Q.cat ? 'on' : ''}" data-p2="q-cat" data-i="${i}">${esc(Q.data.questions.find(q => q.category === k).category_label)}</button>`).join('')}</div>
 <form data-p2form="q">${qs.map(q => qBlock(q, q.answer)).join('')}
 <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-p2="q-prev" ${Q.cat === 0 ? 'disabled' : ''}>Back</button>
 <span style="display:flex;gap:10px"><button type="submit" class="btn" name="act" value="save">Save progress</button><button type="submit" class="btn pri" name="act" value="${last ? 'finish' : 'next'}">${last ? (Q.data.assessment_completed ? 'Save and view my assessment' : 'See my assessment') : 'Save and continue'}</button></span></div></form></div>`;
};
async function loadQ(){
 try { Q.data = await api('GET', `/api/companies/${Q.cid}/questionnaire`); } catch (e) { X.toast(e.message, 'err'); }
 if (Q.goto){ const q = Q.data.questions.find(x => x.id === Q.goto); if (q){ const cats = [...new Set(Q.data.questions.map(x => x.category))]; Q.cat = cats.indexOf(q.category); } Q.goto = null; }
 X.render();
}
async function submitQ(form, act){
 const answers = readAnswers(form);
 try {
  let msg = 'Answers saved.';
  if (Object.keys(answers).length){ const r = await api('PUT', `/api/companies/${Q.cid}/questionnaire`, {answers}); Q.data = r.questionnaire; msg = reassessMsg(r.reassessment, msg); }
  if (act === 'finish'){
   const r = await api('POST', `/api/companies/${Q.cid}/assessments`);
   await refresh(Q.cid, r.created ? `Assessment complete (version ${r.version}).` : 'Your assessment is up to date.');
   location.hash = 'assessment'; return;
  }
  if (act === 'next') Q.cat++;
  if (msg.includes('updated')) await refresh(Q.cid, msg); else { X.toast(msg, 'ok'); X.render(); }
  window.scrollTo(0, 0);
 } catch (e) { form.querySelector('.ferr').innerHTML = errList(e); }
}

/* ---- assessment report ---- */
VIEWS.assessment = () => {
 const c = X.CUR(); if (!c) return homeEmpty();
 const d = CO[c.id];
 if (!d?.view) return VIEWS['p2-pending']();
 const v = d.view, a = v.assessment, cnt = a.summary.counts;
 if (!d.history){ d.history = 'loading'; api('GET', `/api/companies/${c.id}/history`).then(h => { d.history = h; X.render(); }).catch(() => { d.history = null; }); }
 const byCat = CATS.map(k => [k, v.items.filter(i => i.category === k)]);
 const item = i => `<li class="row"><span class="dot ${DOT[i.status]}"></span><div><div class="t">${esc(i.title)}</div><div class="s">${esc(i.reason)}</div>
  ${i.missing_information.length ? `<div class="s">Needed: ${i.missing_information.map(m => `${esc(m.label)} (${fixLink(m.provide)})`).join('; ')}</div>` : ''}</div>
  <span class="pill ${PILL[i.status]}">${esc(i.status_label)}</span><button class="btn sm" data-p2="ob" data-ob="${esc(i.key)}">View Legal Details</button></li>`;
 const h = d.history && d.history !== 'loading' ? d.history : null;
 return `<h1>Understanding Your Company's Legal Responsibilities</h1><p class="lede">We have evaluated your company information against the applicable Companies Act requirements.</p>
 <div class="card profile"><div class="kv"><span>Company</span><b>${esc(v.company.name)}</b></div><div class="kv"><span>Assessment</span><b>Version ${a.version}</b></div><div class="kv"><span>Completed</span><b>${esc(dateS(a.completed_at))}</b></div><div class="kv"><span>Assessed as of</span><b>${esc(dateS(a.as_of))}</b></div><div class="kv"><span>Requirements checked</span><b>${a.summary.total}</b></div></div>
 <div class="sum sum5">${STATUS_ORDER.map(s => `<a class="card stat" href="#st-${s}"><div><b>${cnt[s]}</b><span>${esc(STATUS_LABEL[s])}</span><small class="mute">${esc(STATUS_HELP[s])}</small></div></a>`).join('')}</div>
 ${(a.assumptions || []).map(x => `<div class="banner sec">${esc(x.text)}</div>`).join('')}
 ${cnt.INFORMATION_REQUIRED ? `<div class="banner sec">${cnt.INFORMATION_REQUIRED} requirement${cnt.INFORMATION_REQUIRED === 1 ? '' : 's'} need more information. <a href="#questionnaire">Review your answers</a> or <a href="#company">update your figures</a>.</div>` : ''}
 ${byCat.map(([k, items]) => items.length ? `<section class="sec card"><details ${items.some(i => ['APPLICABLE', 'INFORMATION_REQUIRED', 'PROFESSIONAL_REVIEW_REQUIRED'].includes(i.status)) ? 'open' : ''}><summary><h2 style="display:inline">${esc(k)}</h2> ${STATUS_ORDER.filter(s => items.some(i => i.status === s)).map(s => `<span class="pill ${PILL[s]}">${items.filter(i => i.status === s).length} ${esc(STATUS_LABEL[s].toLowerCase())}</span>`).join(' ')}</summary>
  <ul class="list">${items.slice().sort((x, y) => STATUS_ORDER.indexOf(x.status) - STATUS_ORDER.indexOf(y.status)).map(item).join('')}</ul></details></section>` : '').join('')}
 <p class="disclaimer card sec">This assessment is based on the information provided by your company and the legal rules currently available in the system. Requirements requiring additional information or professional interpretation have been identified separately. This assessment is not a substitute for professional legal advice.</p>
 <div class="wnav"><span style="display:flex;gap:10px;flex-wrap:wrap"><a class="btn pri" href="/api/companies/${esc(c.id)}/assessments/current/report.html" download>Download Assessment</a><a class="btn" href="#questionnaire">Review My Information</a><a class="btn" href="#home">Go to Dashboard</a></span></div>
 <section class="sec card"><h2>Assessment history</h2><p class="sm mute">Every change to your information that affects a requirement creates a new version. Earlier versions are kept.</p>
 ${h ? `<div class="scroll"><table class="stack"><thead><tr><th>Version</th><th>Date</th><th>Why</th><th>Applicable</th><th>Needs info</th><th>Review</th></tr></thead><tbody>${h.versions.map(x => `<tr><td data-l="Version">${x.version}</td><td data-l="Date">${esc(dateS(x.completed_at))}</td><td data-l="Why">${esc(x.reason || '')}</td><td data-l="Applicable">${x.counts?.APPLICABLE ?? ''}</td><td data-l="Needs info">${x.counts?.INFORMATION_REQUIRED ?? ''}</td><td data-l="Review">${x.counts?.PROFESSIONAL_REVIEW_REQUIRED ?? ''}</td></tr>`).join('')}</tbody></table></div>
  ${h.changes.length ? `<h3 style="margin-top:16px">What changed</h3><ul class="list">${h.changes.slice(0, 40).map(x => `<li class="row" style="grid-template-columns:5em minmax(0,1fr) auto"><span class="sm mute">v${x.version}</span><div><div class="t">${esc(x.title)}</div><div class="s">${esc(STATUS_LABEL[x.from])} → ${esc(STATUS_LABEL[x.to])} · ${esc(x.reason)}${x.note ? ' · ' + esc(x.note) : ''}</div></div><span class="sm mute">${esc(dateS(x.at))}</span></li>`).join('')}</ul>` : '<p class="sm mute">No requirement has changed status since the first assessment.</p>'}` : '<p class="mute">Loading…</p>'}</section>`;
};
const DOT = {APPLICABLE: 'soon', NOT_APPLICABLE: 'later', CONDITIONAL: 'confirm', INFORMATION_REQUIRED: 'review', PROFESSIONAL_REVIEW_REQUIRED: 'over'};

/* ---- company overview (founder-first) ----
   What to ask comes from the latest assessment: missing_information lists the exact figures, questions and profile fields
   the rules engine could not decide without. Nothing here decides applicability; every save goes through the existing APIs. */
const FIN_ALL = ['turnover', 'other_income', 'paid_up_capital', 'outstanding_borrowings', 'bank_borrowings', 'max_bank_borrowings', 'deposits', 'employee_count', 'reserves_and_surplus', 'net_worth', 'net_profit'];
const FIN_HELP = {
 turnover: ['Turnover', 'Money from selling your products or services during the year, before any expenses.'],
 other_income: ['Other income', 'Money from anything else, such as interest on a bank deposit. Enter 0 if none.'],
 net_profit: ['Net profit or loss', 'What is left after all expenses and tax. Enter a loss as a negative number, for example -250000.', true],
 net_worth: ['Net worth', 'What the company owns minus what it owes. Usually your share capital plus profits kept in the business, minus losses.', true],
 reserves_and_surplus: ['Reserves and surplus', 'Profits kept in the business so far. Negative if past losses are larger.', true],
 max_bank_borrowings: ['Highest bank borrowing', 'The most the company owed to banks or financial institutions at any point in the year. Enter 0 if it never borrowed.'],
 bank_borrowings: ['Owed to banks at year end', 'Bank or financial-institution loans still unpaid on the last day of the year. Enter 0 if none.'],
 deposits: ['Deposits accepted', 'Money the company accepted as deposits from its members or the public. Enter 0 if none.'],
};
const FIN_STEP1 = ['turnover', 'other_income', 'net_profit', 'net_worth', 'reserves_and_surplus'], FIN_STEP2 = ['max_bank_borrowings', 'bank_borrowings', 'deposits'];
let FW = null;   // guided financial form: {cid, fy, step, data_status, vals, puc}
function needsOf(c){
 const d = CO[c.id], v = d?.view, p = d?.profile, out = {fin: {}, questions: [], profile: new Set(), assessed: !!v};
 if (!v || !p) return out;
 for (const i of v.items) for (const m of i.missing_information || []){
  const pr = m.provide || {};
  if (pr.kind === 'financials' && pr.fy){
   const rec = p.financials.find(f => f.financial_year === pr.fy), have = k => rec && rec.data_status !== 'unavailable' && rec[k] != null;
   const want = [pr.field, ...(pr.field === 'turnover' && pr.fy === fyOf(X.TODAY) ? ['other_income'] : []), ...(pr.field === 'bank_borrowings' ? ['deposits'] : [])];
   for (const k of want) if (FIN_HELP[k] && !have(k) && !(k === 'turnover' && rec?.data_status === 'no_revenue')) (out.fin[pr.fy] ||= new Set()).add(k);
  } else if (pr.kind === 'question' && pr.id && !out.questions.includes(pr.id)) out.questions.push(pr.id);
  else if (pr.kind === 'profile' && pr.field) out.profile.add(pr.field);
 }
 return out;
}
function profileGaps(k, all){   // mandatory details; with all, also the optional ones shown on the card
 const g = [];
 if (k.incorporation_date && !k.cin) g.push('CIN');
 if (!k.registered_address || !k.registered_state) g.push('registered office');
 if (k.paid_up_share_capital == null) g.push('paid-up capital');
 if (all && !k.industry) g.push('industry (optional)');
 return g;
}
function overviewStatus(c, n, gaps){
 if (!n.assessed) return ['red', 'Action required', 'Finish the questions about your company so we can work out what applies.'];
 const finN = Object.keys(n.fin).length, other = n.questions.length + [...n.profile].filter(f => f !== 'paid_up_share_capital').length;
 if (finN || other || gaps.length) return ['or', 'Information required', 'A few details are missing. Until they are added, some requirements can\'t be confirmed.'];
 return ['gr', 'Profile looks good', 'We have what we need to work out your requirements. Keep it up to date as things change.'];
}
const fyLabel = fy => `FY ${fy.slice(0, 4)}–${fy.slice(5)}`;
VIEWS.company = () => {
 const c = X.CUR(); if (!c) return homeEmpty();
 const d = CO[c.id], p = d?.profile; if (!p) return '<p class="mute">Loading…</p>';
 const k = p.company, n = needsOf(c), gaps = profileGaps(k), canEdit = P2.can('company.update', c) || !c.row?.permissions, canDel = P2.can('company.delete', c);
 if (d.docs === undefined){ d.docs = null; api('GET', `/api/companies/${c.id}/documents`).then(r => { d.docs = r.documents.length; X.render(); }).catch(() => { d.docs = false; }); }
 const [tone, label, why] = overviewStatus(c, n, gaps);
 const office = [k.registered_city, k.registered_state].filter(Boolean).join(', ');
 const idf = (l, v, cls = '') => `<div class="cov-f ${cls}"><span>${esc(l)}</span><b>${v}</b></div>`;
 const missing = t => `<span class="cov-miss">${esc(t)}</span>`;
 const finYears = Object.keys(n.fin).sort();
 const act = (icon, title, text, meta, btn) => `<li class="cov-need"><span class="ic">${X.ic(icon)}</span><div><b>${esc(title)}</b><p>${esc(text)}</p>${meta ? `<p class="sm mute">${meta}</p>` : ''}</div>${btn}</li>`;
 const needs = [
  ...(!n.assessed ? [act('list', 'Answer the questions about your company', 'A few short questions about how your company works. We use them to work out which requirements apply.', '', '<a class="btn pri" href="#questionnaire">Start</a>')] : []),
  ...(finYears.length ? [act('file', 'Add your financial information', 'This helps us identify the requirements that apply to your company.',
    finYears.map(fy => `${esc(fyLabel(fy))}${fy === fyOf(X.TODAY) ? ' (this year, so far)' : ''}: ${n.fin[fy].size} figure${n.fin[fy].size === 1 ? '' : 's'} needed`).join(' · '),
    canEdit ? `<button class="btn pri" data-p2="fw-start" data-fy="${esc(finYears[0])}">Add information</button>` : '')] : []),
  ...(n.profile.has('paid_up_share_capital') && !finYears.length ? [act('building', 'Add your paid-up capital', 'The amount shareholders have paid for their shares. Several rules depend on it.', '', canEdit ? '<button class="btn pri" data-p2="co-edit">Add information</button>' : '')] : []),
  ...(n.questions.length ? [act('list', `Answer ${n.questions.length} question${n.questions.length === 1 ? '' : 's'} about your company`, 'Short yes-or-no questions about how your company works. Each one tells us whether a requirement applies.', '', `<a class="btn" href="#questionnaire" data-p2="q-goto" data-q="${esc(n.questions[0])}">Answer questions</a>`)] : []),
  ...(n.profile.has('directors') ? [act('users', 'Complete your directors\' details', 'We need each director\'s DIN and whether they live in India.', '', '<a class="btn" href="#directors">Open directors</a>')] : []),
  ...(n.profile.has('incorporation_date') ? [act('cal', 'Add your incorporation date', 'Most deadlines are counted from the date the company was registered.', '', canEdit ? '<button class="btn" data-p2="co-edit">Add date</button>' : '')] : [])];
 const dirs = p.directors.filter(x => x.status === 'active').length, shs = p.shareholders.length;
 const finAdded = p.financials.some(f => f.data_status !== 'unavailable');
 const row = (icon, t, sub, st, stTone, href, attrs = '') => `<li><a class="cov-row" href="${href}" ${attrs}><span class="ic">${X.ic(icon)}</span><span class="cov-rt"><b>${esc(t)}</b><span>${sub}</span></span><span class="cov-st ${stTone}">${esc(st)}</span><span class="cov-go" aria-hidden="true">›</span></a></li>`;
 const setup = [
  row('building', 'Company details', profileGaps(k, true).length ? `Missing: ${esc(profileGaps(k, true).join(', '))}` : 'Name, registration and registered office', gaps.length ? 'Needed' : 'Added', gaps.length ? 'or' : 'gr', '#company', canEdit ? 'data-p2="co-edit"' : 'data-p2="co-more"'),
  row('users', 'Directors and shareholders', `${dirs} director${dirs === 1 ? '' : 's'} · ${shs} shareholder${shs === 1 ? '' : 's'}`, !dirs || !shs || n.profile.has('directors') ? 'Needed' : 'Review when needed', !dirs || !shs || n.profile.has('directors') ? 'or' : '', !dirs || n.profile.has('directors') ? '#directors' : '#shareholders'),
  row('file', 'Financial information', finYears.length ? `${finYears.map(fyLabel).join(', ')} needed` : finAdded ? 'Figures added' : 'We\'ll ask when your requirements depend on it', finYears.length ? 'Needed' : finAdded ? 'Added' : 'Not needed yet', finYears.length ? 'or' : finAdded ? 'gr' : '', '#company', finYears.length && canEdit ? `data-p2="fw-start" data-fy="${esc(finYears[0])}"` : 'data-p2="co-more"'),
  row('list', 'Questions about your company', !n.assessed ? 'Not finished yet' : n.questions.length ? `${n.questions.length} to answer` : 'Answered', !n.assessed || n.questions.length ? 'Needed' : 'Added', !n.assessed || n.questions.length ? 'or' : 'gr', '#questionnaire'),
  row('folder', 'Company documents', d.docs ? `${d.docs} document${d.docs === 1 ? '' : 's'} on file` : 'Certificate of incorporation, MOA, AOA and others', 'Optional', '', '#repository')];
 const years = [...new Set([...p.financials.map(f => f.financial_year), ...(k.incorporation_date ? companyYears(k.incorporation_date) : [])])].sort().reverse();
 const kv = (l, v) => `<div class="kv"><span>${esc(l)}</span><b>${esc(v ?? '—')}</b></div>`;
 return `<div class="cov-head"><div><h1>Company Overview</h1><p class="lede">Your company details and the information we use to manage compliance.</p></div>
 ${canEdit ? '<button class="btn" data-p2="co-edit">Edit company details</button>' : ''}</div>
 <section class="card cov-id"><div class="cov-idh"><div><h2>${esc(k.company_name)}</h2>${c.sample ? '<span class="sm mute">Sample company with fictional data</span>' : ''}</div>
  <div class="cov-status ${tone}" role="status"><span class="dot"></span><div><b>${esc(label)}</b><span>${esc(why)}</span></div></div></div>
  <div class="cov-fields">${idf('Company type', 'Private Limited Company')}${idf('Incorporated', k.incorporation_date ? esc(X.fmt(X.pd(k.incorporation_date))) : 'Not yet')}
   ${idf('Industry', k.industry ? esc(k.industry) : missing('Not added'))}${idf('Registered office', office ? esc(office) : missing('Not added'), 'wide')}${idf('Financial year ends', '31 March')}</div></section>
 ${needs.length ? `<section class="card sec cov-needs"><div class="sech"><h2>A little information needed</h2><span class="sm mute">${needs.length} item${needs.length === 1 ? '' : 's'}</span></div>
  <ul>${needs.join('')}</ul>${canEdit ? '' : '<p class="sm mute">Someone who can edit this company\'s details can add this information.</p>'}</section>` : ''}
 <section class="card sec"><div class="sech"><h2>Your company setup</h2></div><ul class="cov-rows">${setup.join('')}</ul></section>
 <details class="card sec cov-more" id="covmore" ${FW?.openMore ? 'open' : ''}><summary><h2>View all company details</h2><span class="sm mute">CIN, capital, classification and figures by year</span></summary>
  <h3>Registration and capital</h3>
  <div class="cogrid">${kv('CIN', k.cin)}${kv('Paid-up capital', money(k.paid_up_share_capital))}${kv('Authorised capital', money(k.authorised_share_capital))}${kv('Industry', k.industry)}
   <div class="kv wide"><span>Registered office</span><b>${esc([k.registered_address, k.registered_city, k.registered_state, k.pin_code].filter(Boolean).join(', ') || '—')}</b></div>${kv('Last updated', dateS(k.updated_at))}</div>
  <h3>Company classification</h3><p>${c.small == null ? 'We need more information to tell whether this is a small company.' : c.small ? 'This is a small company under s.2(85) of the Companies Act: lighter rules apply for board meetings, the annual return and the directors\' report.' : 'This is not a small company, so the standard rules apply.'} <span class="sm mute">Worked out automatically from your figures.</span></p>
  <h3>Financial information by year</h3><p class="sm mute">Last financial year's figures decide most size tests. This year's figures are used for the audit-report test.</p>
  <div class="scroll"><table class="stack"><thead><tr><th>Financial year</th><th>Status</th><th>Turnover</th><th>Net profit</th><th>Net worth</th><th>Highest bank borrowing</th><th></th></tr></thead><tbody>
  ${years.map(fy => { const f = p.financials.find(x => x.financial_year === fy); return `<tr><td data-l="Financial year">FY ${esc(fy)}</td><td data-l="Status">${f ? esc(DS[f.data_status]) : '<span class="pill">Not provided</span>'}</td><td data-l="Turnover">${money(f?.turnover)}</td><td data-l="Net profit">${money(f?.net_profit)}</td><td data-l="Net worth">${money(f?.net_worth)}</td><td data-l="Highest bank borrowing">${money(f?.max_bank_borrowings)}</td><td>${canEdit ? `<button class="btn sm" data-p2="fin-edit" data-fy="${esc(fy)}">${f ? 'Edit' : 'Add'}</button>${f ? ` <button class="btn sm ghost" data-p2="fin-del" data-fy="${esc(fy)}">Remove</button>` : ''}` : ''}</td></tr>`; }).join('') || '<tr><td colspan="7" class="mute">Add your incorporation date to see the financial years we need.</td></tr>'}</tbody></table></div>
  <div class="toolbar"><a class="btn" href="#questionnaire">Review questionnaire answers</a><a class="btn" href="#assessment">View applicability assessment</a></div>
  ${canDel && !c.sample ? `<div class="cov-danger"><div><b>Remove this company</b><p class="sm mute">Hides the company for everyone in your organisation. Its records are kept on the server. Organisation owners can also do this from Organisation settings.</p></div><button class="btn ghost" data-p2="co-archive">Remove company</button></div>` : ''}
 </details>`;
};
/* guided financial information: only the figures the assessment is missing for that year */
function fwFields(){
 const c = X.CUR(), n = needsOf(c), want = n.fin[FW.fy] || new Set(FW.asked || []);
 FW.asked ||= [...want];
 const ask = new Set(FW.asked), noRev = FW.data_status === 'no_revenue';
 return {s1: FIN_STEP1.filter(f => ask.has(f) && !(noRev && ['turnover', 'other_income'].includes(f))), s2: FIN_STEP2.filter(f => ask.has(f)),
  puc: CO[c.id].profile.company.paid_up_share_capital == null};
}
function fwSteps(){
 if (FW.data_status === 'unavailable') return ['status', 'review'];
 const f = fwFields();
 return ['status', ...(f.s1.length ? ['s1'] : []), ...(f.s2.length || f.puc ? ['s2'] : []), 'review'];
}
const FW_TITLE = {status: 'This year', s1: 'Financial details', s2: 'Capital and borrowing', review: 'Review'};
function fwMoney(k, help){
 const [label, text, signed] = FIN_HELP[k] || ['Paid-up capital', help];
 const v = k === 'paid_up_share_capital' ? FW.puc : FW.vals[k];
 return `<label class="fld cov-money"><span>${esc(label)}</span><span class="cov-inr"><i aria-hidden="true">₹</i><input name="${k}" type="number" step="1" ${signed ? '' : 'min="0"'} inputmode="numeric" value="${esc(v ?? '')}" aria-describedby="fwh-${k}"></span>
  <small id="fwh-${k}">${esc(text)}</small><small class="cov-words" data-words="${k}">${v != null && v !== '' ? esc(X.inr(+v)) : ''}</small></label>`;
}
function fwRender(){
 const c = X.CUR(), steps = fwSteps(); FW.step = Math.min(FW.step, steps.length - 1);
 const st = steps[FW.step], f = fwFields(), fy = FW.fy, cur = fy === fyOf(X.TODAY);
 const bar = `<ol class="rs-wsteps cov-steps">${steps.map((s, i) => `<li ${i === FW.step ? 'aria-current="step"' : ''} class="${i < FW.step ? 'done' : ''}"><span>${i + 1}</span>${esc(FW_TITLE[s])}</li>`).join('')}</ol>`;
 let body = '';
 if (st === 'status') body = `<p>${cur ? `This is the financial year in progress (1 April ${fy.slice(0, 4)} to today). Figures so far are fine; you can update them later.` : `The financial year from 1 April ${fy.slice(0, 4)} to 31 March 20${fy.slice(5)}.`}</p>
  <fieldset class="fld"><legend>Did the company earn any revenue in ${esc(fyLabel(fy))}?</legend><div class="opts">${[['no_revenue', 'No revenue yet', 'We will record turnover as ₹0.'], ['actual', 'Yes, it earned revenue', 'You will enter the amounts next.'], ['unavailable', 'I don\'t have the figures yet', 'Nothing is saved for this year; we will ask again later.']].map(([v, l, h]) => `<label class="opt"><input type="radio" name="data_status" value="${v}" ${FW.data_status === v ? 'checked' : ''} required><span><b>${l}</b><small class="mute"> ${h}</small></span></label>`).join('')}</div></fieldset>`;
 else if (st === 's1') body = `<p class="sm mute">Your accountant or your accounting software has these figures. Enter whole rupees.</p><div class="fgrid">${f.s1.map(k => fwMoney(k)).join('')}</div>`;
 else if (st === 's2') body = `<p class="sm mute">Enter 0 where something doesn't apply to your company.</p><div class="fgrid">${f.puc ? fwMoney('paid_up_share_capital', 'The total amount shareholders have paid for their shares. Saved to your company details.') : ''}${f.s2.map(k => fwMoney(k)).join('')}</div>`;
 else {
  const rows = FW.data_status === 'unavailable' ? [] : [...(f.puc && FW.puc !== '' && FW.puc != null ? [['Paid-up capital', FW.puc, 's2']] : []), ...[...f.s1, ...f.s2].map(k => [FIN_HELP[k][0], FW.vals[k], f.s1.includes(k) ? 's1' : 's2'])];
  body = `<dl class="cov-review"><div><dt>${esc(fyLabel(fy))}</dt><dd>${esc(DS[FW.data_status] || '')} <button type="button" class="btn sm ghost" data-p2="fw-go" data-s="status">Change</button></dd></div>
   ${rows.map(([l, v, s]) => `<div><dt>${esc(l)}</dt><dd>${v === '' || v == null ? '<span class="cov-miss">Left blank</span>' : esc(X.inr(+v))} <button type="button" class="btn sm ghost" data-p2="fw-go" data-s="${s}">Edit</button></dd></div>`).join('')}</dl>
   ${FW.data_status === 'unavailable' ? '<p class="note">Nothing will be recorded for this year. Requirements that depend on these figures stay marked as needing information.</p>' : rows.some(r => r[1] === '' || r[1] == null) ? '<p class="note">Figures left blank stay marked as needed. You can add them later.</p>' : ''}
   <p class="sm mute">When you save, we re-check which requirements apply. Figures you entered earlier for this year are kept.</p>`;
 }
 const last = st === 'review';
 dlg(`Financial information · ${esc(fyLabel(fy))}`, `${bar}<form data-p2form="fw" novalidate>${body}<div class="ferr"></div>
  <div class="wnav">${FW.step ? '<button type="button" class="btn ghost" data-p2="fw-back">Back</button>' : '<button type="button" class="btn ghost" data-close>Cancel</button>'}<button class="btn pri">${last ? 'Save information' : 'Continue'}</button></div></form>`);
}
function fwRead(form){
 const e = {};
 for (const el of form.querySelectorAll('input[type=number]')){
  const raw = el.value.trim();
  if (raw === ''){ if (el.name === 'paid_up_share_capital') FW.puc = ''; else FW.vals[el.name] = ''; continue; }
  const v = Number(raw), signed = FIN_HELP[el.name]?.[2];
  if (!Number.isFinite(v) || !Number.isInteger(v)) e[el.name] = 'Enter a whole number of rupees, without commas or decimals.';
  else if (!signed && v < 0) e[el.name] = 'This can\'t be negative.';
  else if (Math.abs(v) > 1e14) e[el.name] = 'This amount is too large.';
  if (el.name === 'paid_up_share_capital') FW.puc = raw; else FW.vals[el.name] = raw;
 }
 if (form.querySelector('input[name=data_status]')) FW.data_status = form.querySelector('input[name=data_status]:checked')?.value || null;
 return e;
}
async function fwSubmit(form){
 const err = form.querySelector('.ferr'), steps = fwSteps(), st = steps[FW.step];
 const e = fwRead(form);
 if (st === 'status' && !FW.data_status){ err.innerHTML = '<p class="err">Choose one of the options.</p>'; return; }
 if (Object.keys(e).length){ err.innerHTML = `<ul class="errs">${Object.entries(e).map(([k, v]) => `<li><b>${esc((FIN_HELP[k] || ['Paid-up capital'])[0])}</b>: ${esc(v)}</li>`).join('')}</ul>`; return; }
 if (st !== 'review'){ FW.step++; fwRender(); return; }
 const c = X.CUR(), old = CO[c.id].profile.financials.find(x => x.financial_year === FW.fy) || {};
 const body = {data_status: FW.data_status};
 if (FW.data_status !== 'unavailable'){
  for (const k of FIN_ALL) body[k] = old.data_status === 'unavailable' ? null : (old[k] ?? null);   // keep what was entered before
  for (const [k, v] of Object.entries(FW.vals)) if (v !== '' && v != null) body[k] = Number(v);
  if (FW.data_status === 'no_revenue') body.turnover = 0;
  if (FW.data_status === 'actual' && old.data_status === 'estimate') body.data_status = 'estimate';   // keep figures marked as estimates
 }
 let r;
 if (FW.puc !== '' && FW.puc != null && CO[c.id].profile.company.paid_up_share_capital == null) await api('PUT', `/api/companies/${c.id}`, {paid_up_share_capital: Number(FW.puc)});
 r = await api('PUT', `/api/companies/${c.id}/financials/${FW.fy}`, body);
 FW = null; X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Financial information saved.'));
}
function companyYears(inc){
 const cur = fyOf(X.TODAY), out = [cur], start = X.pd(cur.slice(0, 4) + '-04-01');
 if (X.pd(inc) < start) out.push(fyOf(new Date(start.getFullYear() - 1, 5, 1)));
 return out;
}
function editCompany(){
 const k = CO[X.CUR().id].profile.company;
 dlg('Edit company details', `<form data-p2form="co">${inp('company_name', 'Company name', k.company_name, 'required maxlength="150"')}
 <div class="fgrid">${inp('cin', 'CIN', k.cin, 'maxlength="21"')}${inp('incorporation_date', 'Date of incorporation', k.incorporation_date, `type="date" max="${X.iso(X.TODAY)}"`)}
 ${inp('paid_up_share_capital', 'Paid-up capital (₹)', k.paid_up_share_capital, 'type="number" min="0" step="1"')}${inp('authorised_share_capital', 'Authorised capital (₹)', k.authorised_share_capital, 'type="number" min="0" step="1"')}</div>
 ${inp('registered_address', 'Registered office address', k.registered_address, 'maxlength="300"')}
 <div class="fgrid">${inp('registered_city', 'City', k.registered_city, 'maxlength="80"')}${sel('registered_state', 'State / UT', META.states, k.registered_state)}${inp('pin_code', 'PIN code', k.pin_code, 'maxlength="6"')}${sel('industry', 'Industry (for your records)', META.industries, k.industry)}</div>
 <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save changes</button></div></form>`);
}
function editFin(fy){
 const c = X.CUR(), f = CO[c.id].profile.financials.find(x => x.financial_year === fy) || {};
 dlg(`Financial information · FY ${esc(fy)}`, `<form data-p2form="fin" data-fy="${esc(fy)}">${finBlock(fy, f, fy === fyOf(X.TODAY) ? 'This financial year (so far)' : 'Completed financial year')}
 <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save</button></div></form>`);
}

/* ---- directors & shareholders ---- */
VIEWS.people = () => {
 const c = X.CUR(); if (!c) return homeEmpty();
 const p = CO[c.id]?.profile; if (!p) return '<p class="mute">Loading…</p>';
 const act = p.directors.filter(d => d.status === 'active'), past = p.directors.filter(d => d.status === 'resigned');
 const gov = c.server?.['OB-GOV-001'];
 const ids = ['OB-INC-003', 'OB-ANN-008', 'OB-ANN-009', 'OB-ANN-010', 'OB-GOV-001', 'OB-POST-006', 'OB-POST-007', 'OB-POST-005', 'OB-POST-004', 'OB-EVT-001', 'OB-EVT-002'];
 const own = p.ownership;
 return `<h1>Directors &amp; shareholders</h1><p class="lede">Who runs the company and who owns it. Changes are re-checked against the rules automatically.</p>
 ${gov && /^NON-COMPLIANT/.test(gov.variant || '') ? `<div class="banner">${esc(gov.variant.replace(/^NON-COMPLIANT:\s*/, 'Action needed: '))}</div>` : ''}
 <section class="card"><div class="sech"><h2>Board of directors (${act.length})</h2><button class="btn" data-p2="dir-add">Add director</button></div>
 <div class="scroll"><table class="stack"><thead><tr><th>Name</th><th>DIN</th><th>Designation</th><th>Appointed</th><th>Lives in India</th><th></th></tr></thead><tbody>
 ${act.map(d => `<tr><td data-l="Name">${esc(d.full_name)}</td><td data-l="DIN">${esc(d.din || '—')}</td><td data-l="Designation">${esc(d.designation || 'Director')}</td><td data-l="Appointed">${esc(dateS(d.appointment_date))}</td><td data-l="Lives in India">${esc(ynu(d.is_resident_director == null ? null : !!d.is_resident_director))}</td><td><button class="btn sm" data-p2="dir-edit" data-id="${esc(d.id)}">Edit</button> <button class="btn sm ghost" data-p2="dir-resign" data-id="${esc(d.id)}">Stepped down</button> <button class="btn sm ghost" data-p2="dir-del" data-id="${esc(d.id)}">Remove</button></td></tr>`).join('') || '<tr><td colspan="6" class="mute">No directors added yet.</td></tr>'}</tbody></table></div>
 ${past.length ? `<h3 style="margin-top:16px">Former directors</h3><ul class="list">${past.map(d => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div>${esc(d.full_name)}<div class="s">Stepped down ${esc(dateS(d.cessation_date))}</div></div><button class="btn sm ghost" data-p2="dir-edit" data-id="${esc(d.id)}">Edit</button></li>`).join('')}</ul>` : ''}
 <p class="sm mute" style="margin-top:8px">"Stepped down" keeps the record and triggers the resignation steps. "Remove" deletes a record entered by mistake.</p></section>
 <section class="card sec"><div class="sech"><h2>Shareholders and ownership</h2><button class="btn" data-p2="sh-add">Add shareholder</button></div>
 ${ownBar({rows: own.rows.map(r => ({name: r.name, pct: r.percentage})), total: own.total, complete: own.complete})}
 <div class="scroll"><table class="stack"><thead><tr><th>Name</th><th>Type</th><th>Shares</th><th>Ownership</th><th>Since</th><th></th></tr></thead><tbody>
 ${p.shareholders.map(s => `<tr><td data-l="Name">${esc(s.shareholder_name)}</td><td data-l="Type">${esc(cap(s.shareholder_type))}</td><td data-l="Shares">${s.number_of_shares == null ? '—' : Number(s.number_of_shares).toLocaleString('en-IN')}</td><td data-l="Ownership">${s.shareholding_percentage == null ? '—' : s.shareholding_percentage + '%'}</td><td data-l="Since">${esc(dateS(s.date_of_acquisition))}</td><td><button class="btn sm" data-p2="sh-edit" data-id="${esc(s.id)}">Edit</button> <button class="btn sm ghost" data-p2="sh-del" data-id="${esc(s.id)}">Remove</button></td></tr>`).join('') || '<tr><td colspan="6" class="mute">No shareholders added yet.</td></tr>'}</tbody></table></div></section>
 ${window.P3 ? P3.peopleTasks(c, ids) : ''}`;
};
function editDirector(id, resign){
 const c = X.CUR(), d = id ? CO[c.id].profile.directors.find(x => x.id === id) : {appointment_date: X.iso(X.TODAY)};
 dlg(resign ? `${esc(d.full_name)} stepped down` : id ? 'Edit director' : 'Add a director', `<form data-p2form="dir" data-id="${esc(id || '')}">${resign ? `<input type="hidden" name="full_name" value="${esc(d.full_name)}">${inp('cessation_date', 'Date they stepped down', X.iso(X.TODAY), `type="date" required max="${X.iso(new Date(X.TODAY.getFullYear() + 1, 0, 1))}"`)}<input type="hidden" name="status" value="resigned"><p class="sm mute">We keep their record and add the resignation steps (DIR-12 within 30 days).</p>` : dirFields(d) + (d.status === 'resigned' ? `<input type="hidden" name="status" value="resigned">${inp('cessation_date', 'Date they stepped down', d.cessation_date, 'type="date"')}` : '')}
 <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save</button></div></form>`);
}
function editShareholder(id){
 const c = X.CUR(), s = id ? CO[c.id].profile.shareholders.find(x => x.id === id) : {};
 dlg(id ? 'Edit shareholder' : 'Add a shareholder', `<form data-p2form="sh" data-id="${esc(id || '')}">${shFields(s)}<div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save</button></div></form>`);
}

/* ---- settings ---- */
VIEWS.settings = () => {
 const S = X.getS(), samples = S.companies.filter(c => c.sample);
 return `<h1>Settings</h1><p class="lede">Account and workspace options.</p>
 <section class="card"><div class="sech"><h2>Account</h2></div><p>${esc(P2.user.name)} · ${esc(P2.user.email)}${P2.isAdmin() ? ' · platform administrator' : ''}</p>
  <p class="sm mute">Your password, two-step verification (authenticator app) and active sessions are managed in your account at the identity service.</p>
  <div class="toolbar">${P2.accountUrl ? `<a class="btn" href="${esc(P2.accountUrl)}" target="_blank" rel="noopener">Password &amp; security</a>` : ''}<a class="btn" href="#org">Organisation settings</a><button class="btn" data-p2="logout">Sign out</button></div></section>
 <section class="sec card"><div class="sech"><h2>Sample Data Management</h2>${samples.length ? '<span class="pill or">Loaded</span>' : '<span class="pill">Not loaded</span>'}</div>
  <p class="mute">Add two fictional companies to explore the application. Their obligations are worked out by the same rules engine as your own companies: nothing is pre-set.</p>
  <ul class="sm"><li><b>Nexora Technologies Private Limited</b>: incorporated 15 June 2026, 2 directors, 2 shareholders, paid-up capital ₹1 lakh, no revenue yet, 3 employees.</li>
  <li><b>Alpha Innovations Private Limited</b>: incorporated 10 April 2023, 3 directors, 4 shareholders, paid-up capital ₹10 lakh, turnover ₹75 lakh, bank borrowings ₹5 lakh, 18 employees, external investment.</li></ul>
  ${!P2.tcan('company.create') ? '<p class="sm mute">Only owners and administrators of the organisation can add or remove sample companies.</p>' : ''}
  <div style="display:flex;gap:10px;flex-wrap:wrap" ${P2.tcan('company.create') ? '' : 'hidden'}><button class="btn pri" data-p2="sample" data-kind="load" ${samples.length >= 2 ? 'disabled title="Sample data is already loaded"' : ''}>Load Sample Data</button><button class="btn" data-p2="sample" data-kind="remove" ${samples.length ? '' : 'disabled title="No sample data to remove"'}>Remove Sample Data</button></div>
  <p class="sm mute" style="margin-top:12px">Sample companies are tagged as sample data. Removing them deletes only those companies and their history. Your own companies are never changed. No MCA filing confirmations are created.</p></section>
 <section class="sec card"><div class="sech"><h2>Appearance</h2></div><p class="mute">Choose light or dark, or follow your device setting.</p><span class="seg" role="group" aria-label="Theme">${X.themeSeg(true)}</span></section>`;
};
function confirmSample(kind){
 const load = kind === 'load';
 dlg(load ? 'Load sample data?' : 'Remove sample data?', `<p>${load ? 'This adds two fictional companies, Nexora Technologies and Alpha Innovations, to your account, and runs the applicability assessment for each. Your own companies are not changed.' : 'This deletes only the two fictional sample companies and their assessments. Your own companies are kept.'}</p>
 <div class="wnav"><button class="btn ghost" data-close>Cancel</button><button class="btn pri" data-p2="sample-go" data-kind="${kind}">${load ? 'Load Sample Data' : 'Remove Sample Data'}</button></div>`);
}

/* ---- administration (role admin; the server checks the role on every call) ---- */
VIEWS['admin-companies'] = () => {
 if (!ADM.list){ ADM.list = 'loading'; api('GET', '/api/admin/companies').then(r => { ADM.list = r.companies; X.render(); }).catch(e => { ADM.list = null; X.toast(e.message, 'err'); }); }
 const l = Array.isArray(ADM.list) ? ADM.list : [];
 return `<div class="banner">Administration. Every view here is recorded in the audit log.</div><h1>Company assessments</h1><p class="lede">All companies on this server and their latest assessment.</p>
 <section class="card"><div class="scroll"><table class="stack"><thead><tr><th>Company</th><th>Owner</th><th>Version</th><th>Applicable</th><th>Needs info</th><th>Review</th><th></th></tr></thead><tbody>
 ${l.map(c => `<tr><td data-l="Company">${esc(c.company_name)}${c.is_sample ? ' <span class="pill">sample</span>' : ''}${c.company_status !== 'active' ? ' <span class="pill">archived</span>' : ''}</td><td data-l="Owner" class="sm">${esc(c.owner)}</td><td data-l="Version">${c.assessment?.version ?? '—'}</td><td data-l="Applicable">${c.assessment?.counts.APPLICABLE ?? ''}</td><td data-l="Needs info">${c.assessment?.counts.INFORMATION_REQUIRED ?? ''}</td><td data-l="Review">${c.assessment?.counts.PROFESSIONAL_REVIEW_REQUIRED ?? ''}</td><td><button class="btn sm" data-p2="adm-open" data-id="${esc(c.id)}">Inspect</button></td></tr>`).join('') || `<tr><td colspan="7" class="mute">${ADM.list === 'loading' ? 'Loading…' : 'No companies yet.'}</td></tr>`}</tbody></table></div></section>`;
};
VIEWS['admin-company'] = () => {
 if (!ADM.cid) return VIEWS['admin-companies']();
 if (!ADM.data || ADM.data.company.id !== ADM.cid){ if (ADM.loading !== ADM.cid){ ADM.loading = ADM.cid; api('GET', `/api/admin/companies/${ADM.cid}${ADM.version ? '?version=' + ADM.version : ''}`).then(r => { ADM.data = r; ADM.loading = null; X.render(); }).catch(e => X.toast(e.message, 'err')); } return '<p class="mute">Loading…</p>'; }
 const d = ADM.data, v = d.view, prov = d.provenance || {};
 const facts = Object.entries(prov.facts || {});
 return `<div class="banner">Administration · company-specific debugging. Recorded in the audit log.</div><h1>${esc(d.company.company_name)}</h1>
 <p class="lede">Company input → rule condition → exemption check → final result, for every requirement.</p>
 <div class="toolbar"><label>Version<select data-p2="adm-version">${d.versions.filter(x => x.assessment_status === 'completed').map(x => `<option value="${x.assessment_version}" ${v && v.assessment.version === x.assessment_version ? 'selected' : ''}>v${x.assessment_version} · ${esc(x.trigger)} · ${esc(dateS(x.completed_at))}</option>`).join('')}</select></label><button class="btn" data-p2="adm-back">All companies</button></div>
 ${v ? `<div class="grid3">${STATUS_ORDER.map(s => `<div class="card"><b>${v.assessment.summary.counts[s]}</b> <span class="mute sm">${esc(STATUS_LABEL[s])}</span></div>`).join('')}</div>
 <p class="sm mute">As of ${esc(v.assessment.as_of)} · legal rules ${esc(v.assessment.kb_version)} · FY now ${esc(prov.curr_fy)}, last completed FY ${esc(prov.prev_fy)}${prov.no_preceding_fy ? ' (no completed FY yet)' : ''} · trigger: ${esc(v.assessment.trigger_reason || '')}</p>
 ${Object.keys(v.assessment.changed_inputs || {}).length ? `<details class="card sec"><summary>Inputs changed in this version</summary><pre>${esc(JSON.stringify(v.assessment.changed_inputs, null, 1))}</pre></details>` : ''}` : '<p class="mute">No completed assessment yet.</p>'}
 <section class="card sec"><details><summary><h2 style="display:inline">Company input (engine facts)</h2> <span class="pill">${facts.length}</span></summary><div class="scroll"><table class="stack"><thead><tr><th>Fact</th><th>Value</th><th>Source</th><th>Note</th></tr></thead><tbody>
 ${facts.map(([k, x]) => `<tr><td class="id" data-l="Fact">${esc(k)}</td><td data-l="Value">${x.value == null ? '<span class="pill or">unknown</span>' : esc(JSON.stringify(x.value))}</td><td data-l="Source" class="sm">${esc(x.source)}</td><td data-l="Note" class="sm">${esc(x.note || '')}</td></tr>`).join('')}
 ${Object.entries(prov.events || {}).map(([k, x]) => `<tr><td class="id" data-l="Event">event ${esc(k)}</td><td data-l="Value">${x.value == null ? '<span class="pill or">unknown</span>' : x.value ? 'present' : 'absent'}</td><td data-l="Source" class="sm">${esc(x.source)}</td><td></td></tr>`).join('')}</tbody></table></div></details></section>
 ${v ? `<section class="card sec"><h2>Rule results</h2><div class="scroll"><table class="stack"><thead><tr><th>Rule</th><th>Status</th><th>Engine outcome</th><th>Missing</th><th></th></tr></thead><tbody>
 ${v.items.map(i => `<tr><td data-l="Rule"><b class="id">${esc(i.obligation_id)}</b><div class="sm">${esc(i.title)}</div></td><td data-l="Status"><span class="pill ${PILL[i.status]}">${esc(i.status_label)}</span></td><td data-l="Engine" class="sm">${esc(i.raw_outcome)}${i.variant ? ': ' + esc(i.variant) : ''}</td><td data-l="Missing" class="sm">${esc(i.missing_information.map(m => m.fact || m.event).join(', '))}</td><td><button class="btn sm" data-p2="adm-trace" data-ob="${esc(i.obligation_id)}">Trace</button></td></tr>`).join('')}</tbody></table></div></section>` : ''}
 <section class="card sec"><details><summary><h2 style="display:inline">Questionnaire responses</h2></summary><ul class="list">${Object.entries(d.responses || {}).map(([k, r]) => `<li class="row" style="grid-template-columns:14em minmax(0,1fr)"><b class="id">${esc(k)}</b><div>${esc(JSON.stringify(r.value))} <span class="sm mute">${esc(r.state)} · ${esc(dateS(r.answered_at))}</span></div></li>`).join('')}</ul></details></section>
 <section class="card sec"><button class="btn" data-p2="adm-audit">Show audit log for this company</button><div id="admaudit"></div></section>`;
};
async function showTrace(oid){
 try {
  const t = await api('GET', `/api/admin/companies/${ADM.cid}/trace/${oid}${ADM.data?.view ? '?version=' + ADM.data.view.assessment.version : ''}`);
  const n = t.trace.nodes;
  const body = `<p class="sm mute">${esc(t.obligation.id)} · version ${t.version} · ${t.evaluations} evaluation${t.evaluations === 1 ? '' : 's'} · ${t.duration_us} µs · legal review: ${esc(t.obligation.legal_review_status)}</p>
  <p><b>Final result:</b> <span class="pill ${PILL[t.result.applicability_status]}">${esc(STATUS_LABEL[t.result.applicability_status])}</span> ${esc(t.result.applicability_reason)}</p>
  ${t.trace.unknown_events?.length ? `<div class="flag">Unknown events evaluated both ways: ${esc(t.trace.unknown_events.join(', '))}. Results: ${esc(t.trace.combinations.map(c => `[${c.assumed_present.join('+') || 'none'}] → ${c.status}`).join('; '))}</div>` : ''}
  <ol class="trace">${n.map(x => `<li class="${x.result === 'TRUE' || x.result === 'ELSE' ? 'hit' : x.result === 'not reached' ? 'skip' : ''}"><div><span class="pill">${esc(x.role)}</span> <code>${esc(x.condition)}</code> → <b>${esc(x.result)}</b>${x.then ? ` <span class="mute sm">then ${esc(x.then)}</span>` : ''}${x.note ? `<div class="sm mute">${esc(x.note)}</div>` : ''}</div>
   ${x.inputs.length || x.events.length ? `<div class="sm">Company input: ${[...x.inputs.map(i => `${esc(i.fact)} = <b>${i.value == null ? 'unknown' : esc(JSON.stringify(i.value))}</b> <span class="mute">(${esc(i.source || '')})</span>`), ...x.events.map(e => `event ${esc(e.event)} = <b>${e.value == null ? 'unknown' : e.value ? 'present' : 'absent'}</b>`)].join('; ')}</div>` : ''}
   ${x.thresholds.length ? `<div class="sm">Thresholds: ${x.thresholds.map(h => h.error ? `${esc(h.id)}: <b>${esc(h.error)}</b>` : `${esc(h.id)} v${h.version} = ${esc(h.value.toLocaleString('en-IN'))} ${esc(h.unit)} (${esc(h.verification)}, from ${esc(h.valid_from)})`).join('; ')}</div>` : ''}</li>`).join('')}</ol>
  <details><summary class="sm">Engine trail</summary><pre>${esc(t.trace.engine_trail.join('\n'))}\n${esc((t.trace.thresholds_used || []).join('\n'))}</pre></details>`;
  dlg(esc(t.obligation.title), body);
 } catch (e) { X.toast(e.message, 'err'); }
}
VIEWS['admin-review'] = () => {
 if (!ADM.queue){ ADM.queue = 'loading'; Promise.all([api('GET', '/api/admin/review-queue'), api('GET', '/api/admin/rule-logs')]).then(([q, l]) => { ADM.queue = q; ADM.logs = l.logs; X.render(); }).catch(e => { ADM.queue = null; X.toast(e.message, 'err'); }); }
 const q = ADM.queue && ADM.queue !== 'loading' ? ADM.queue : {items: [], unverified_thresholds: []};
 const kb = X.KB();
 return `<div class="banner">Administration. Rule testing runs the real engine on facts you type; nothing is stored except the audit entry.</div><h1>Rule execution &amp; review</h1>
 <section class="card"><h2>Missing information and review items (latest assessments)</h2><div class="scroll"><table class="stack"><thead><tr><th>Rule</th><th>Status</th><th>Companies</th><th>Most common gaps</th></tr></thead><tbody>
 ${q.items.map(i => `<tr><td data-l="Rule"><b class="id">${esc(i.obligation_id)}</b><div class="sm">${esc(i.title)}</div></td><td data-l="Status"><span class="pill ${PILL[i.status]}">${esc(STATUS_LABEL[i.status])}</span></td><td data-l="Companies">${i.companies}</td><td data-l="Gaps" class="sm">${esc(Object.entries(i.missing).map(([k, n]) => `${k} (${n})`).join(', ') || i.reason)}</td></tr>`).join('') || '<tr><td colspan="4" class="mute">Nothing outstanding.</td></tr>'}</tbody></table></div></section>
 <section class="card sec"><h2>Unverified conditions</h2><p class="sm mute">Thresholds marked Needs-Verification in the Phase 1 register. Any rule that reaches one returns "Professional review required".</p><ul class="list">${q.unverified_thresholds.map(t => `<li class="row" style="grid-template-columns:12em minmax(0,1fr)"><b class="id">${esc(t.id)} v${t.version}</b><div>${esc(Number(t.value).toLocaleString('en-IN'))} ${esc(t.unit || '')} · ${esc(t.status)}</div></li>`).join('')}</ul></section>
 <section class="card sec"><h2>Rule testing</h2><form data-p2form="ruletest"><div class="toolbar"><label>Rule<select name="obligation_id">${kb.obligations.map(o => `<option value="${esc(o.obligation_id)}">${esc(o.obligation_id)} · ${esc(o.obligation_name)}</option>`).join('')}</select></label><label>As of<input type="date" name="as_of" value="${X.iso(X.TODAY)}"></label></div>
 <label class="fld"><span>Facts (JSON)</span><textarea name="facts" rows="5">{"entity_type": "PRIVATE_LIMITED", "incorporation_date": "2023-04-10", "paid_up_capital": 1000000, "turnover_prev_fy": 0}</textarea></label>
 <label class="fld"><span>Events (comma separated)</span><input name="events" placeholder="e.g. DIRECTOR_RESIGNED"></label><button class="btn pri">Run rule</button><div class="ferr"></div></form><div id="rtout"></div></section>
 <section class="card sec"><h2>Rule execution log</h2><div class="scroll"><table class="stack"><thead><tr><th>When</th><th>Company</th><th>Rule</th><th>Status</th><th>Evaluations</th><th>µs</th></tr></thead><tbody>
 ${(ADM.logs || []).slice(0, 100).map(l => `<tr><td data-l="When" class="sm">${esc(l.created_at.replace('T', ' ').slice(0, 16))}</td><td data-l="Company" class="sm">${esc(l.company_name)} v${l.assessment_version}</td><td data-l="Rule" class="id">${esc(l.legal_obligation_id)}</td><td data-l="Status"><span class="pill ${PILL[l.applicability_status]}">${esc(STATUS_LABEL[l.applicability_status])}</span></td><td data-l="Evaluations">${l.evaluations}</td><td data-l="µs">${l.duration_us}</td></tr>`).join('')}</tbody></table></div></section>`;
};

/* ---------------- events ---------------- */
document.addEventListener('submit', async e => {
 const form = e.target.closest('form[data-p2form]'); if (!form) return;
 e.preventDefault();
 const kind = form.dataset.p2form, f = formData(form), c = X.CUR(), err = form.querySelector('.ferr');
 const btn = form.querySelector('button.pri, button:not([type=button])'); if (btn) btn.disabled = true;
 try {
  if (kind.startsWith('w')) return await wizardSubmit(kind, form);
  if (kind === 'q') return await submitQ(form, e.submitter?.value || 'save');
  if (kind === 'fw') return await fwSubmit(form);
  if (kind === 'co'){
   const body = {company_name: f.company_name, cin: f.cin.toUpperCase() || null, incorporation_date: f.incorporation_date || null, paid_up_share_capital: num(f.paid_up_share_capital),
    authorised_share_capital: num(f.authorised_share_capital), registered_address: f.registered_address || null, registered_city: f.registered_city || null,
    registered_state: f.registered_state || null, pin_code: f.pin_code || null, industry: f.industry || null};
   const r = await api('PUT', `/api/companies/${c.id}`, body);
   X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Company details saved.'));
  } else if (kind === 'fin'){
   const fy = form.dataset.fy, g = k => f[`${fy}.${k}`], st = g('data_status');
   if (!st){ err.innerHTML = '<p class="err">Choose one of the three options.</p>'; return; }
   const old = CO[c.id].profile.financials.find(x => x.financial_year === fy) || {}, body = {data_status: st};
   if (st !== 'unavailable') for (const k of ['paid_up_capital', 'outstanding_borrowings', 'employee_count']) body[k] = old.data_status === 'unavailable' ? null : (old[k] ?? null);   // not on this form: keep them
   if (st !== 'unavailable') for (const k of ['turnover', 'other_income', 'net_profit', 'net_worth', 'reserves_and_surplus', 'bank_borrowings', 'max_bank_borrowings', 'deposits']) body[k] = num(g(k));
   if (st === 'no_revenue') body.turnover = 0;
   const r = await api('PUT', `/api/companies/${c.id}/financials/${fy}`, body);
   X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, `FY ${fy} saved.`));
  } else if (kind === 'dir'){
   const id = form.dataset.id, old = id ? CO[c.id].profile.directors.find(x => x.id === id) : {};
   const body = f.status === 'resigned' && !('din' in f) ? {...old, is_resident_director: old.is_resident_director == null ? null : !!old.is_resident_director, status: 'resigned', cessation_date: f.cessation_date}
    : {full_name: f.full_name, din: f.din || null, designation: f.designation || 'Director', appointment_date: f.appointment_date || null, email: f.email || null,
       is_resident_director: bool(f.is_resident_director), status: f.status || 'active', cessation_date: f.cessation_date || null};
   const r = await api(id ? 'PUT' : 'POST', `/api/companies/${c.id}/directors${id ? '/' + id : ''}`, body);
   X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Director saved.'));
  } else if (kind === 'sh'){
   const id = form.dataset.id;
   const body = {shareholder_name: f.shareholder_name, shareholder_type: f.shareholder_type || 'individual', number_of_shares: num(f.number_of_shares), shareholding_percentage: num(f.shareholding_percentage), date_of_acquisition: f.date_of_acquisition || null};
   const r = await api(id ? 'PUT' : 'POST', `/api/companies/${c.id}/shareholders${id ? '/' + id : ''}`, body);
   X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Shareholder saved.'));
  } else if (kind === 'ruletest'){
   let facts; try { facts = JSON.parse(f.facts || '{}'); } catch (x) { err.innerHTML = `<p class="err">Facts are not valid JSON: ${esc(x.message)}</p>`; return; }
   const r = await api('POST', '/api/admin/rule-test', {obligation_id: f.obligation_id, as_of: f.as_of, facts, events: (f.events || '').split(',').map(s => s.trim()).filter(Boolean)});
   err.innerHTML = '';
   X.$('#rtout').innerHTML = `<p><b>${esc(STATUS_LABEL[r.phase2_status])}</b> · engine ${esc(r.engine.outcome)}${r.engine.variant ? ': ' + esc(r.engine.variant) : ''}</p><p class="sm">${esc(r.reason)}</p><pre>${esc(r.engine.trail.join('\n'))}\n${esc(r.engine.thresholds_used.join('\n'))}</pre>
    <details><summary class="sm">Decision tree and inputs it reads</summary><pre>${esc(r.tree.map(n => `${n.index}. [${n.role}] ${n.condition} → ${n.then}${n.note ? '  (' + n.note + ')' : ''}`).join('\n'))}\nfacts: ${esc(r.facts_referenced.join(', '))}\nevents: ${esc(r.events_referenced.join(', '))}</pre></details>`;
  }
 } catch (x) { if (err) err.innerHTML = errList(x); else X.toast(x.message, 'err'); }
 finally { if (btn && document.contains(btn)) btn.disabled = false; }
});
document.addEventListener('input', e => {
 const t = e.target; if (!t.closest?.('.cov-money')) return;
 const w = t.closest('form')?.querySelector(`[data-words="${t.name}"]`); if (w) w.textContent = t.value === '' || !Number.isFinite(+t.value) ? '' : X.inr(+t.value);
});
document.addEventListener('change', e => {
 const t = e.target;
 if (t.matches('[data-p2="adm-version"]')){ ADM.version = t.value; ADM.data = null; X.render(); }
 if (t.type === 'checkbox' && t.closest('fieldset.q')){   // "None" and "Not sure" exclude the other options
  const boxes = [...t.closest('fieldset.q').querySelectorAll('input')];
  if (t.checked && ['none', 'unknown'].includes(t.value)) boxes.forEach(b => { if (b !== t) b.checked = false; });
  else if (t.checked) boxes.forEach(b => { if (['none', 'unknown'].includes(b.value)) b.checked = false; });
 }
});
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-p2]'); if (!t || !P2.on || t.tagName === 'SELECT') return;
 const a = t.dataset.p2, c = X.CUR();
 const confirmDel = (msg, fn) => { dlg('Are you sure?', `<p>${esc(msg)}</p><div class="wnav"><button class="btn ghost" data-close>Cancel</button><button class="btn pri" id="p2yes">Yes, continue</button></div>`); X.$('#p2yes').onclick = fn; };
 try {
  if (a === 'logout'){ e.preventDefault(); const r = await api('POST', '/api/auth/logout', {}).catch(() => null); location.href = r?.logout_url || '/'; }
  else if (a === 'signin' || a === 'register'){ e.preventDefault(); P2.signIn(a === 'register'); }
  else if (a === 'w-back'){ W2.i = Math.max(0, W2.i - 1); W2.edit = null; W2.err = null; X.render(); }
  else if (a === 'w-cancel'){ W2 = null; }
  else if (a === 'w-go'){ W2.i = +t.dataset.i; X.render(); }
  else if (a === 'w-edit'){ W2.edit = {kind: t.dataset.kind, i: +t.dataset.i}; X.render(); }
  else if (a === 'w-del'){ (t.dataset.kind === 'dir' ? W2.dirs : W2.shs).splice(+t.dataset.i, 1); W2.edit = null; X.render(); }
  else if (a === 'q-cat'){ Q.cat = +t.dataset.i; X.render(); }
  else if (a === 'q-prev'){ Q.cat = Math.max(0, Q.cat - 1); X.render(); }
  else if (a === 'q-goto'){ e.preventDefault(); if (X.$('#dlg').open) X.$('#dlg').close(); Q = {cid: c.id, data: null, cat: 0, goto: t.dataset.q}; location.hash = 'questionnaire'; loadQ(); }
  else if (a === 'ob'){ e.stopImmediatePropagation(); if (window.P3) P3.openObligation(t.dataset.ob); }
  else if (a === 'co-edit'){ e.preventDefault(); editCompany(); }
  else if (a === 'co-more'){ e.preventDefault(); const m = X.$('#covmore'); if (m){ m.open = true; m.scrollIntoView({behavior: 'smooth', block: 'start'}); } }
  else if (a === 'fw-start'){ e.preventDefault(); const old = CO[c.id].profile.financials.find(x => x.financial_year === t.dataset.fy);
   if (!FW || FW.cid !== c.id || FW.fy !== t.dataset.fy) FW = {cid: c.id, fy: t.dataset.fy, step: 0, data_status: old && old.data_status !== 'unavailable' ? (old.data_status === 'estimate' ? 'actual' : old.data_status) : null, vals: {}, puc: null};
   fwRender(); }
  else if (a === 'fw-back'){ fwRead(t.closest('#dlg').querySelector('form')); FW.step = Math.max(0, FW.step - 1); fwRender(); }
  else if (a === 'fw-go'){ FW.step = Math.max(0, fwSteps().indexOf(t.dataset.s)); fwRender(); }
  else if (a === 'co-archive') confirmDel(`Remove ${c.name} from your account? Its records are kept on the server but it will no longer be shown.`, async () => { await api('DELETE', `/api/companies/${c.id}`); X.$('#dlg').close(); X.getS().current = null; await refresh(null, 'Company removed.'); location.hash = 'home'; });
  else if (a === 'fin-edit'){ e.preventDefault(); if (location.hash !== '#company') location.hash = 'company'; editFin(t.dataset.fy); }
  else if (a === 'fin-del') confirmDel(`Remove the FY ${t.dataset.fy} figures? Requirements that depend on them will need information again.`, async () => { const r = await api('DELETE', `/api/companies/${c.id}/financials/${t.dataset.fy}`); X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Figures removed.')); });
  else if (a === 'dir-add') editDirector(null);
  else if (a === 'dir-edit') editDirector(t.dataset.id);
  else if (a === 'dir-resign') editDirector(t.dataset.id, true);
  else if (a === 'dir-del') confirmDel('Remove this director record? Use this only for a record entered by mistake. If the director stepped down, use "Stepped down" instead.', async () => { const r = await api('DELETE', `/api/companies/${c.id}/directors/${t.dataset.id}`); X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Director removed.')); });
  else if (a === 'sh-add') editShareholder(null);
  else if (a === 'sh-edit') editShareholder(t.dataset.id);
  else if (a === 'sh-del') confirmDel('Remove this shareholder?', async () => { const r = await api('DELETE', `/api/companies/${c.id}/shareholders/${t.dataset.id}`); X.$('#dlg').close(); await refresh(c.id, reassessMsg(r.reassessment, 'Shareholder removed.')); });
  else if (a === 'sample') confirmSample(t.dataset.kind);
  else if (a === 'sample-go'){
   t.disabled = true;
   const r = await api('POST', `/api/sample-data/${t.dataset.kind}`, {tenant_id: P2.tid});
   X.$('#dlg').close();
   if (t.dataset.kind === 'load'){ if (r.created.length) X.getS().current = r.created[0].id; await refresh(r.created[0]?.id, r.created.length ? `Added ${r.created.map(x => x.name).join(' and ')}.` : 'Sample data is already loaded.'); location.hash = 'home'; }
   else { await refresh(null, `Removed ${r.removed} sample compan${r.removed === 1 ? 'y' : 'ies'}.`); }
  }
  else if (a === 'adm-open'){ ADM.cid = t.dataset.id; ADM.version = null; ADM.data = null; location.hash = 'admin-company'; }
  else if (a === 'adm-back'){ ADM.list = null; location.hash = 'admin-companies'; }
  else if (a === 'adm-trace') showTrace(t.dataset.ob);
  else if (a === 'adm-audit'){ const r = await api('GET', `/api/admin/audit?company=${ADM.cid}`); X.$('#admaudit').innerHTML = `<div class="scroll"><table class="stack"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Detail</th></tr></thead><tbody>${r.audit.map(x => `<tr><td data-l="When" class="sm">${esc(x.at.replace('T', ' ').slice(0, 19))}</td><td data-l="Who" class="sm">${esc(x.email || 'system')}</td><td data-l="Action">${esc(x.action)}</td><td data-l="Detail" class="sm">${esc(x.detail_json || '')}</td></tr>`).join('')}</tbody></table></div>`; }
 } catch (x) { X.toast(x.message, 'err'); }
});
P2.homeEmpty = homeEmpty;
/* Shared helpers for site/phase3.js. upload() sends a file as a raw body (no multipart parsing on the server). */
async function upload(path, blob){
 const r = await fetch(path, {method: 'POST', headers: {Accept: 'application/json', 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': csrf || ''},
  body: blob, credentials: 'same-origin', cache: 'no-store'});
 let j = null; try { j = await r.json(); } catch (e) {}
 if (!r.ok) throw new ApiError(r.status, j || {error: r.status === 413 ? 'The file is too large.' : `HTTP ${r.status}`});
 return j;
}
const LIB = {api, upload, dlg, inp, sel, formData, errList, CO, refresh, dateS, money, fixLink, reload: id => refresh(id)};
})();
