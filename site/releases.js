/* =====================================================================================
   Version information and release management (account mode). Attached through P4.ext.
   Settings → About: the running version, environment, build, and the version history (every signed-in user, read-only).
   #admin-releases (Releases · Deployment registry) and #admin-release/<id|new>: platform administrators.
   The server decides everything (version sequencing, immutability, who may write); this file shows it and sends what was chosen.
   ===================================================================================== */
(() => {
let X, L, H;
const C = {};                                         // responses by path
const UI = {tab: 'releases'};
const ENV_TONE = {production: 'gr', staging: 'or', development: 'blu', test: 'blu'};
const DEP_TONE = {active: 'gr', in_progress: 'blu', superseded: '', rolled_back: 'or', failed: 'red'};

window.P4.ext.push((x, l, h) => {
 X = x; L = l; H = h;
 Object.assign(X.V, {'admin-releases': adminReleases, 'admin-release': adminRelease});
 const P2 = window.P2, settings = X.V.settings, nav = P2.nav, navOf = P2.navOf;
 X.V.settings = () => settings() + aboutSection();
 P2.ADMIN_VIEWS.push('admin-releases', 'admin-release');
 P2.navOf = r => r === 'admin-release' ? 'admin-releases' : navOf(r);
 P2.nav = () => nav().map(([g, items]) => g === 'Administration' && platRole() ? [g, [...items, ['admin-releases', 'Release management', 'box']]] : [g, items]);
});
const roles = () => new Set(window.P2.user?.platform_roles || []);
const platRole = () => ['platform_super_admin', 'platform_support'].some(r => roles().has(r));
const canWrite = () => roles().has('platform_super_admin');

/* ---------------- helpers ---------------- */
const esc = v => X.esc(v);
function get(path){
 if (path in C) return C[path];
 if (C['~' + path]) return undefined;
 C['~' + path] = 1;
 L.api('GET', path).then(r => { C[path] = r; }).catch(e => { C[path] = null; if (e.status !== 401) X.toast(e.message, 'err'); })
  .finally(() => { delete C['~' + path]; X.render(); });
 return undefined;
}
const reset = () => { for (const k of Object.keys(C)) delete C[k]; };
const long = s => { if (!s) return '—'; const d = new Date(String(s).slice(0, 10) + 'T00:00:00'); return isNaN(d) ? esc(s) : d.toLocaleDateString('en-GB', {day: 'numeric', month: 'long', year: 'numeric'}); };
const when = s => s ? esc(String(s).replace('T', ' ').slice(0, 16)) : '—';
const envPill = (e, label) => H.pill(label || e, ENV_TONE[e] ?? '');
const dlg = (title, body) => { const d = X.$('#dlg'); d.innerHTML = `<div class="dh"><div><h2 id="dlgt">${title}</h2></div><button class="btn sm ghost" data-close>Close</button></div><div class="db">${body}</div>`; if (!d.open) d.showModal(); };
const close = () => { if (X.$('#dlg').open) X.$('#dlg').close(); };
const errHtml = x => x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`;

function notesHtml(r, cats){
 const n = r.notes || {};
 const parts = cats.filter(c => n[c.value]?.length || c.value === 'breaking').map(c => `<h3 class="relh">${esc(c.label)}</h3>${n[c.value]?.length
  ? `<ul>${n[c.value].map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '<p class="mute">None.</p>'}`);
 const am = (r.amendments || []).length ? `<h3 class="relh">Corrections after publication</h3><ul>${r.amendments.map(a => `<li>${esc(a.note)} <span class="sm mute">(${esc(H.dS(a.at))}${a.reason ? ' · ' + esc(a.reason) : ''})</span></li>`).join('')}</ul>` : '';
 return `${r.summary ? `<p>${esc(r.summary)}</p>` : ''}${parts.join('')}${am}`;
}
const CATS = () => C['/api/version']?.categories || [];
function showRelease(r){
 dlg(`Version ${esc(r.version)}`, `<p class="sm mute">${esc(r.name)} · ${esc(r.type_label)} release · ${long(r.date)}</p>${notesHtml(r, CATS())}`);
}

/* ---------------- Settings → About (every signed-in user) ---------------- */
function aboutSection(){
 const a = get('/api/version'), h = get('/api/releases');
 if (a === undefined) return `<section class="sec card" id="about"><div class="sech"><h2>About</h2></div>${H.loading}</section>`;
 if (!a) return '';
 const rows = [['Application', esc(a.application)], ['Version', `<b>v${esc(a.version)}</b>`], ['Release', esc(a.release_name || a.release?.name || '—')],
  ['Environment', envPill(a.environment, a.environment_label)], ['Released', long(a.release_date || a.release?.date)]];
 if (a.build_number) rows.push(['Build', esc(a.build_number) + (a.build_time ? ` <span class="sm mute">${when(a.build_time)}</span>` : '')]);
 if (a.commit_hash) rows.push(['Commit', `<code>${esc(a.commit_hash.slice(0, 12))}</code>`]);
 const list = h?.releases || [];
 const hist = list.length ? H.tbl(['Version', 'Release name', 'Type', 'Date'], list.slice(0, UI.all ? list.length : 6).map(r =>
  `<tr>${H.td('Version', `<button class="linkbtn" data-rel="show" data-v="${esc(r.version)}"><b>${esc(r.version)}</b></button>${r.version === a.version ? ' ' + H.pill('Running', 'gr') : ''}`)}
   ${H.td('Release name', esc(r.name))}${H.td('Type', esc(r.type_label))}${H.td('Date', esc(H.dS(r.date)))}</tr>`), '')
  + (list.length > 6 ? `<p class="sm"><button class="linkbtn" data-rel="all">${UI.all ? 'Show fewer' : `Show all ${list.length} releases`}</button></p>` : '') : (h === undefined ? H.loading : '');
 return `<section class="sec card" id="about"><div class="sech"><h2>About</h2>${platRole() ? '<a class="btn sm" href="#admin-releases">Release management</a>' : ''}</div>
  <dl class="reldl">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>
  ${a.release ? `<p class="sm"><button class="linkbtn" data-rel="show" data-v="${esc(a.version)}">What's new in v${esc(a.version)}</button></p>` : ''}
  <h3 class="relh">Version history</h3>${hist}</section>`;
}

/* ---------------- Release management (platform administrators) ---------------- */
function adminReleases(){
 const head = `<div class="banner">Administration. Releases and deployments are platform records, shared by every organisation. ${canWrite() ? '' : 'Your role can read them but not change them.'}</div><h1>Release management</h1>`;
 const d = get('/api/admin/releases');
 if (d === undefined) return head + H.loading;
 if (!d) return head;
 const run = d.running;
 const tabs = `<div class="chips">${[['releases', 'Releases'], ['deployments', 'Deployment registry']].map(([k, l]) => `<button class="chip ${UI.tab === k ? 'on' : ''}" data-rel="tab" data-v="${k}">${l}</button>`).join('')}</div>`;
 const server = `<section class="card"><div class="sech"><h2>This server</h2>${envPill(run.environment, run.environment_label)}</div>
  <p><b>${esc(run.display)}</b>${run.commit_hash ? ` · commit <code>${esc(run.commit_hash.slice(0, 12))}</code>` : ''}${run.build_time ? ` · built ${when(run.build_time)}` : ''}</p>
  ${d.running_published ? '' : `<p class="err">v${esc(run.version)} is not a published release in the catalogue. Publish it, or deploy a published version.</p>`}</section>`;
 return head + server + tabs + (UI.tab === 'deployments' ? deploymentsTab() : releasesTab(d));
}
function releasesTab(d){
 const top = canWrite() ? (d.draft ? `<a class="btn pri" href="#admin-release/${esc(d.draft.id)}">Continue draft ${esc(d.draft.version)}</a>` : '<a class="btn pri" href="#admin-release/new">New release</a>') : '';
 return `<section class="sec card"><div class="sech"><h2>Releases</h2><span>${top}</span></div>
  <p class="sm mute">Current published version: <b>${esc(d.current || 'none')}</b>. Next: patch ${esc(d.next.patch)} · minor ${esc(d.next.minor)} · major ${esc(d.next.major)}.</p>
  ${H.tbl(['Version', 'Release name', 'Type', 'Release date', 'Status', 'Published by'], d.releases.map(r => `<tr>${H.td('Version', `<a href="#admin-release/${esc(r.id)}"><b>${esc(r.version)}</b></a>${r.version === d.running.version ? ' ' + H.pill('This server', 'gr') : ''}`)}
   ${H.td('Release name', esc(r.name))}${H.td('Type', esc(r.type_label))}${H.td('Release date', esc(H.dS(r.date)))}
   ${H.td('Status', r.status === 'published' ? H.pill('Published', 'gr') : H.pill('Draft', 'or'))}${H.td('Published by', r.published_by ? `${esc(r.published_by)}<div class="sm mute">${esc(H.dS(r.published_at))}</div>` : '—')}</tr>`), 'No releases yet.')}</section>`;
}

function adminRelease(){
 const id = X.arg();
 const list = get('/api/admin/releases');
 if (id === 'new'){
  if (list === undefined) return H.loading;
  if (!list) return '';
  if (!canWrite()) return '<p class="empty">Only platform administrators can create releases.</p>';
  if (list.draft) return `<p>Version ${esc(list.draft.version)} is still a draft. <a href="#admin-release/${esc(list.draft.id)}">Continue it</a> or discard it first.</p>`;
  return back() + `<h1>New release</h1>` + releaseForm(null, list);
 }
 const r = get(`/api/admin/releases/${id}`);
 if (r === undefined || list === undefined) return H.loading;
 if (!r) return back() + '<p class="empty">Release not found.</p>';
 const meta = `<p class="sm mute">${esc(r.type_label)} release · ${long(r.date)} · created by ${esc(r.created_by || '—')} on ${esc(H.dS(r.created_at))}${r.version_source === 'manual' ? ` · version entered manually: ${esc(r.manual_reason)}` : ''}${r.version_source === 'imported' ? ' · imported from the git history' : ''}</p>`;
 if (r.status === 'draft' && canWrite()){
  return back() + `<h1>Draft ${esc(r.version)} <span class="mute">${esc(r.name)}</span></h1>${meta}
   <div class="toolbar"><button class="btn pri" data-rel="publish" data-id="${esc(r.id)}" data-v="${esc(r.version)}">Publish ${esc(r.version)}</button><button class="btn" data-rel="discard" data-id="${esc(r.id)}">Discard draft</button></div>
   ${releaseForm(r, list)}`;
 }
 const deps = r.deployments?.length ? `<section class="sec card"><div class="sech"><h2>Deployed to</h2></div>${H.tbl(['Deployment', 'Server / environment', 'Status', 'Date'],
  r.deployments.map(x => `<tr>${H.td('Deployment', esc(x.ref))}${H.td('Server / environment', `${esc(x.target)} ${envPill(x.environment)}`)}${H.td('Status', H.pill(x.status, DEP_TONE[x.status] ?? ''))}${H.td('Date', when(x.deployed_at))}</tr>`), '')}</section>` : '';
 return back() + `<h1>Version ${esc(r.version)} <span class="mute">${esc(r.name)}</span></h1>${meta}
  <p>${r.status === 'published' ? `${H.pill('Published', 'gr')} <span class="sm mute">by ${esc(r.published_by || '—')} on ${esc(H.dS(r.published_at))}. Published releases cannot be changed; corrections are added below and the original stays.</span>` : H.pill('Draft', 'or')}</p>
  <section class="sec card">${notesHtml(r, r.categories)}</section>${deps}
  ${r.status === 'published' && canWrite() ? `<section class="sec card"><div class="sech"><h2>Add a correction</h2></div><form data-relform="amend" data-id="${esc(r.id)}">
   ${H.ta('note', 'Correction *', '', 'rows="3" required maxlength="1000"')}${H.field('reason', 'Reason *', '<input name="reason" required maxlength="300">')}
   <div class="ferr"></div><button class="btn pri">Add correction</button></form></section>` : ''}`;
}
const back = () => '<p class="sm"><a href="#admin-releases">← Release management</a></p>';

function releaseForm(r, list){
 const cats = r?.categories || list.categories, kind = r?.type || 'patch';
 const notes = r?.notes || {};
 const types = list.types.map(t => `<label class="chk"><input type="radio" name="release_type" value="${t.value}" ${kind === t.value ? 'checked' : ''} data-rel="type" data-next="${esc(list.next[t.value])}"> ${esc(t.label)} <span class="sm mute">→ ${esc(list.next[t.value])}</span></label>`).join(' ');
 return `<form class="sec card" data-relform="${r ? 'edit' : 'new'}" data-id="${esc(r?.id || '')}">
  <p class="sm mute">Current published version: <b>${esc(list.current || 'none')}</b>. Choose the type of change; the version is worked out from it.</p>
  ${H.field('release_type', 'Release type *', `<div>${types}</div>`, 'Major: breaking or architectural change. Minor: a new module or feature. Patch: fixes, small improvements, security fixes.')}
  ${H.field('version', 'Version', `<input name="version" value="${esc(r?.version || list.next[kind])}" pattern="\\d+\\.\\d+\\.\\d+">`, 'Leave the suggested number unless you have a reason. Versions only go up and are never reused.')}
  ${H.field('manual_reason', 'Reason for a different number', `<input name="manual_reason" maxlength="300" value="${esc(r?.manual_reason || '')}">`, 'Only needed when you change the suggested version.')}
  ${H.field('release_name', 'Release name *', `<input name="release_name" required maxlength="120" value="${esc(r?.name || '')}">`)}
  ${H.field('release_date', 'Release date *', `<input type="date" name="release_date" required value="${esc(r?.date || H.today())}">`)}
  ${H.ta('summary', 'Summary', r?.summary || '', 'rows="2" maxlength="1000"')}
  <p class="sm mute">Release notes: one item per line. Leave a category empty when it does not apply.</p>
  ${cats.map(c => H.ta('n_' + c.value, esc(c.label), (notes[c.value] || []).join('\n'), 'rows="3"')).join('')}
  <div class="ferr"></div><button class="btn pri">${r ? 'Save draft' : 'Create draft'}</button></form>`;
}

/* ---------------- deployment registry ---------------- */
function deploymentsTab(){
 const d = get('/api/admin/deployments');
 if (d === undefined) return H.loading;
 if (!d) return '';
 return `<section class="sec card"><div class="sech"><h2>Currently deployed</h2>${canWrite() ? '<button class="btn pri" data-rel="dep-new">Record deployment</button>' : ''}</div>
  ${H.tbl(['Server / environment', 'Environment', 'Version', 'Since', 'Deployment'], d.current.map(x => `<tr>${H.td('Server / environment', `<b>${esc(x.target)}</b>`)}${H.td('Environment', envPill(x.environment, x.environment_label))}
   ${H.td('Version', `<b>${esc(x.version)}</b>${x.release_name ? `<div class="sm mute">${esc(x.release_name)}</div>` : ''}`)}${H.td('Since', when(x.deployed_at))}${H.td('Deployment', `<button class="linkbtn" data-rel="dep" data-id="${esc(x.id)}">${esc(x.ref)}</button>`)}</tr>`), 'No active deployments recorded.')}
  <p class="sm mute">Servers are recorded by name only. Addresses, logins and other infrastructure details are not stored here.</p></section>
  <section class="sec card"><div class="sech"><h2>All deployments</h2></div>
  ${H.tbl(['Deployment', 'Server / environment', 'Version', 'Previous', 'Date', 'Status', 'Recorded'], d.deployments.map(x => `<tr>${H.td('Deployment', `<button class="linkbtn" data-rel="dep" data-id="${esc(x.id)}"><b>${esc(x.ref)}</b></button>`)}
   ${H.td('Server / environment', `${esc(x.target)} ${envPill(x.environment, x.environment_label)}`)}${H.td('Version', esc(x.version))}${H.td('Previous', esc(x.previous_version || '—'))}
   ${H.td('Date', when(x.deployed_at))}${H.td('Status', H.pill(x.status_label, DEP_TONE[x.status] ?? ''))}${H.td('Recorded', `${esc(x.recorded_by_name || '—')}${x.source === 'api' ? ' ' + H.pill('API') : ''}`)}</tr>`), 'No deployments recorded yet.')}</section>`;
}
function depFields(d, x = {}){
 const opt = (arr, v) => H.opt(arr, v);
 return `${H.field('target', 'Server or environment name *', `<input name="target" required maxlength="80" value="${esc(x.target || '')}" placeholder="Server Alpha">`, 'A name, not an address.')}
  ${H.field('environment', 'Environment *', `<select name="environment" required>${opt(d.environments, x.environment || 'production')}</select>`)}
  ${H.field('version', 'Version *', `<select name="version" required>${opt(d.versions, x.version || d.versions.find(v => v.status === 'published')?.value)}</select>`, 'Drafts can be deployed to staging, development or test, never to production.')}
  ${H.field('deployed_at', 'Deployed at *', `<input type="datetime-local" name="deployed_at" required value="${esc((x.deployed_at || new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString()).slice(0, 16))}">`)}
  ${H.field('status', 'Status *', `<select name="status">${opt(d.statuses, x.status || 'active')}</select>`)}
  ${H.field('previous_version', 'Previous version', `<input name="previous_version" value="${esc(x.previous_version || '')}" placeholder="worked out from the registry">`)}
  ${H.field('build_number', 'Build number', `<input name="build_number" maxlength="40" value="${esc(x.build_number || '')}">`)}
  ${H.field('commit_hash', 'Git commit', `<input name="commit_hash" maxlength="40" value="${esc(x.commit_hash || '')}">`)}
  ${H.ta('notes', 'Notes', x.notes || '', 'rows="2" maxlength="2000"')}`;
}
function depDetail(id){
 L.api('GET', `/api/admin/deployments/${id}`).then(x => {
  const d = C['/api/admin/deployments'];
  const hist = x.history.length ? `<h3 class="relh">Changes</h3><ul>${x.history.map(h => `<li>${when(h.at)} · ${esc(h.by || '—')}: ${Object.entries(h.changes).map(([k, [a, b]]) => `${esc(k)} ${esc(a ?? '—')} → ${esc(b ?? '—')}`).join(', ')} <span class="sm mute">(${esc(h.reason)})</span></li>`).join('')}</ul>` : '';
  const facts = [['Server / environment', `${esc(x.target)} ${envPill(x.environment, x.environment_label)}`], ['Version', `${esc(x.version)}${x.release_name ? ` – ${esc(x.release_name)}` : ''}`],
   ['Previous version', esc(x.previous_version || '—')], ['Deployed', when(x.deployed_at)], ['Status', H.pill(x.status_label, DEP_TONE[x.status] ?? '')],
   ['Build', esc(x.build_number || '—')], ['Commit', x.commit_hash ? `<code>${esc(x.commit_hash)}</code>` : '—'], ['Recorded', `${esc(x.recorded_by_name || '—')} · ${when(x.recorded_at)} · ${x.source === 'api' ? 'API' : 'manual'}`]];
  dlg(`Deployment ${esc(x.ref)}`, `<dl class="reldl">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>${x.notes ? `<p>${esc(x.notes)}</p>` : ''}${hist}
   ${canWrite() && d ? `<details><summary class="btn sm">Correct this record</summary><form data-relform="dep-fix" data-id="${esc(x.id)}">${depFields(d, x)}
    ${H.field('reason', 'Reason for the correction *', '<input name="reason" required maxlength="300">')}<div class="ferr"></div><button class="btn pri">Save correction</button></form></details>` : ''}`);
 }).catch(e => X.toast(e.message, 'err'));
}

/* ---------------- events ---------------- */
document.addEventListener('click', async e => {
 const b = e.target.closest('[data-rel]'); if (!b || !window.P2?.on) return;
 const k = b.dataset.rel;
 if (k === 'type'){ const f = b.closest('form'), v = f.querySelector('[name=version]'); if (f.dataset.relform === 'new' || !f.querySelector('[name=manual_reason]').value) v.value = b.dataset.next; return; }
 e.preventDefault();
 try {
  if (k === 'tab'){ UI.tab = b.dataset.v; X.render(); }
  else if (k === 'all'){ UI.all = !UI.all; X.render(); }
  else if (k === 'show'){ const r = (C['/api/releases']?.releases || []).find(x => x.version === b.dataset.v) || (C['/api/version']?.release?.version === b.dataset.v ? C['/api/version'].release : null); if (r) showRelease(r); }
  else if (k === 'publish') dlg(`Publish ${esc(b.dataset.v)}?`, `<p>Publishing makes this release part of the permanent version history for every user. It cannot be edited or deleted afterwards; later corrections are added as notes beside it.</p>
   <form data-relform="publish" data-id="${esc(b.dataset.id)}"><label class="chk"><input type="checkbox" name="confirm" value="1" required> I have checked the version, date and release notes.</label><div class="ferr"></div>
   <div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Publish</button></div></form>`);
  else if (k === 'discard'){ if (!confirm('Discard this draft? Published releases are not affected.')) return; await L.api('DELETE', `/api/admin/releases/${b.dataset.id}`); reset(); X.toast('Draft discarded.', 'ok'); location.hash = 'admin-releases'; }
  else if (k === 'dep-new'){ const d = C['/api/admin/deployments']; if (d) dlg('Record a deployment', `<form data-relform="dep-new">${depFields(d)}<div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Record deployment</button></div></form>`); }
  else if (k === 'dep') depDetail(b.dataset.id);
 } catch (x) { X.toast(x.message, 'err'); }
});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-relform]'); if (!f || !window.P2?.on) return;
 e.preventDefault();
 const k = f.dataset.relform, id = f.dataset.id, d = L.formData(f), err = f.querySelector('.ferr');
 const btn = f.querySelector('button.pri'); if (btn) btn.disabled = true;
 const rel = () => ({release_type: d.release_type, version: d.version, manual_reason: d.manual_reason, release_name: d.release_name, release_date: d.release_date,
  summary: d.summary, notes: Object.fromEntries(Object.entries(d).filter(([n]) => n.startsWith('n_')).map(([n, v]) => [n.slice(2), v]))});
 const dep = () => Object.fromEntries(['target', 'environment', 'version', 'deployed_at', 'status', 'previous_version', 'build_number', 'commit_hash', 'notes', 'reason']
  .filter(n => n in d).map(n => [n, d[n] === '' ? null : d[n]]));
 try {
  if (k === 'new'){ const r = await L.api('POST', '/api/admin/releases', rel()); reset(); X.toast(`Draft ${r.version} created.`, 'ok'); location.hash = `admin-release/${r.id}`; }
  else if (k === 'edit'){ await L.api('PUT', `/api/admin/releases/${id}`, rel()); reset(); X.toast('Draft saved.', 'ok'); X.render(); }
  else if (k === 'publish'){ await L.api('POST', `/api/admin/releases/${id}/publish`, {confirm: true}); close(); reset(); X.toast('Release published.', 'ok'); X.render(); }
  else if (k === 'amend'){ await L.api('POST', `/api/admin/releases/${id}/amendments`, {note: d.note, reason: d.reason}); reset(); X.toast('Correction added.', 'ok'); X.render(); }
  else if (k === 'dep-new'){ const r = await L.api('POST', '/api/admin/deployments', dep()); close(); reset(); X.toast(`${r.ref} recorded.`, 'ok'); X.render(); }
  else if (k === 'dep-fix'){
   const cur = await L.api('GET', `/api/admin/deployments/${id}`), p = dep();
   for (const n of Object.keys(p)) if (n !== 'reason' && (p[n] ?? null) === (n === 'deployed_at' ? (cur[n] || '').slice(0, 16) : cur[n] ?? null)) delete p[n];
   await L.api('PUT', `/api/admin/deployments/${id}`, p); close(); reset(); X.toast('Correction saved.', 'ok'); X.render();
  }
 } catch (x) { if (err) err.innerHTML = errHtml(x); else X.toast(x.message, 'err'); }
 finally { if (btn && document.body.contains(btn)) btn.disabled = false; }
});
})();
