/* =====================================================================================
   Organisations (tenants): organisation switcher, first run (create an organisation or accept an invitation),
   invitation links, and Organisation settings (details, people & invitations, companies, roles, audit log, security).
   Every decision is made by the server; buttons are hidden when the server says the role lacks the permission, but
   hiding is only a convenience: each API call is authorised again on the server.
   ===================================================================================== */
(() => {
const TN = window.TN = {};
let X = null, L = null;
const esc = v => X.esc(v);
const IKEY = 'lot.invite';
const D = {};                       // loaded data per key; undefined = not requested, null = loading
const UI = {inviteScope: 'all'};

TN.attach = (x, lib) => {
 X = x; L = lib;
 Object.assign(X.V, VIEWS);
 captureInvite();
 window.addEventListener('hashchange', captureInvite);
 const nav0 = P2.nav;
 P2.nav = () => {   // one item beside Settings; the navigation groups stay as they are
  const n = nav0(), g = n.find(([, items]) => items.some(i => i[0] === 'settings')) || n[n.length - 1];
  g[1].splice(g[1].findIndex(i => i[0] === 'settings'), 0, ['org', 'Organisation settings', 'users']);
  return n;
 };
};
function captureInvite(){
 const m = location.hash.match(/^#invite=([A-Za-z0-9_-]{20,100})$/);
 if (m){ try { sessionStorage.setItem(IKEY, m[1]); } catch (e) {} }
}
const inviteToken = () => { try { return sessionStorage.getItem(IKEY); } catch (e) { return null; } };
const clearInvite = () => { try { sessionStorage.removeItem(IKEY); } catch (e) {} };

/* Called by P2.gate for signed-in users: invitation first, then "no organisation yet". */
TN.gate = r => {
 if (inviteToken()) return 'invite';
 if (!P2.tenants.length) return r === 'invite' ? 'invite' : 'org-start';
 if (r === 'org-start' || r === 'invite') return r;
 if (P2.tenants.length > 1 && !P2.tidChosen) return 'org-select';   // several organisations: choose one first
 if (r === 'org') return r;
 return null;
};

/* Organisation switcher above the company selector. Switching reloads the page so no data of the previous
   organisation (or its companies) stays in memory or on screen. */
TN.drawSwitcher = () => {
 const co = document.querySelector('.side .co');
 if (!co) return;
 let box = document.getElementById('orgbox');
 if (!box){ box = document.createElement('div'); box.id = 'orgbox'; box.className = 'co'; co.parentNode.insertBefore(box, co); }
 const ts = P2.user ? P2.tenants : [];
 box.hidden = !ts.length;
 box.innerHTML = ts.length > 1
  ? `<label for="orgsel">Organisation</label><select id="orgsel" aria-label="Organisation">${ts.map(t => `<option value="${esc(t.id)}" ${t.id === P2.tid ? 'selected' : ''}>${esc(t.name)}</option>`).join('')}<option value="__new">+ New organisation</option></select>`
  : ts.length ? `<label>Organisation</label><div class="sm"><b>${esc(ts[0].name)}</b> · <a href="#org">settings</a></div>` : '';
 const s = document.getElementById('orgsel');
 if (s) s.onchange = e => { if (e.target.value === '__new'){ location.hash = 'org-start'; return; } P2.switchTenant(e.target.value); };
};

/* ---------------- data ---------------- */
function need(key, path, map = x => x){
 if (D[key] === undefined){
  D[key] = null;
  L.api('GET', path).then(r => { D[key] = map(r); X.render(); }).catch(e => { D[key] = {error: e.message, status: e.status}; X.render(); });
 }
 return D[key];
}
const drop = (...keys) => keys.forEach(k => delete D[k]);
const loading = '<p class="mute">Loading…</p>';
const failed = d => d?.error ? (d.status === 403 ? denied(d.error) : `<p class="err">${esc(d.error)}</p>`) : '';
const denied = msg => `<section class="card" role="alert"><h2>Access denied</h2><p class="mute">${esc(msg || 'Your role does not allow this.')}</p><p class="sm mute">Ask an owner or administrator of your organisation if you need access.</p></section>`;
const tbase = () => `/api/tenants/${encodeURIComponent(P2.tid)}`;
const when = s => s ? esc(String(s).replace('T', ' ').slice(0, 16)) : '—';
const pill = (txt, cls = '') => `<span class="pill ${cls}">${esc(txt)}</span>`;

/* ---------------- views ---------------- */
const VIEWS = {};
VIEWS.denied = () => denied();

VIEWS['org-start'] = () => {
 const inv = P2.invitations || [];
 return `<div class="wiz"><h1>${P2.tenants.length ? 'Create another organisation' : `Welcome, ${esc(P2.user.name)}`}</h1>
 <p class="lede">An organisation holds your companies and the people who work on them. Everything in it is private to its members.</p>
 ${inv.length ? `<section class="card"><h2>Invitations waiting for you</h2>${invitationList(inv)}</section>` : ''}
 ${!P2.user.email_verified ? '<div class="banner">Your email address is not verified yet. Invitations appear here once you have clicked the link in the verification email.</div>' : ''}
 <section class="card sec"><h2>Create an organisation</h2><p class="mute">For example your startup, or your practice if you manage several client companies. You will be its owner.</p>
  <form data-tnform="create-org">${L.inp('name', 'Organisation name', '', 'required maxlength="120" autocomplete="organization"')}<div class="ferr"></div><button class="btn pri">Create organisation</button></form></section>
 ${P2.tenants.length ? '<p><a href="#home">Back to the app</a></p>' : ''}</div>`;
};
const invitationList = inv => `<ul class="list">${inv.map(i => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><b>${esc(i.organisation_name)}</b><div class="sm mute">as ${esc(roleLabel(i.role_id))}${i.invited_by_name ? ` · invited by ${esc(i.invited_by_name)}` : ''} · expires ${when(i.expires_at)}</div></div>
 <span class="acts"><button class="btn sm pri" data-tn="inv-accept" data-id="${esc(i.id)}">Accept</button><button class="btn sm ghost" data-tn="inv-decline" data-id="${esc(i.id)}">Decline</button></span></li>`).join('')}</ul>`;
const ROLE_LABELS = {tenant_owner: 'Owner', tenant_admin: 'Administrator', compliance_manager: 'Compliance manager', legal_professional: 'Legal professional',
 company_director: 'Director', compliance_employee: 'Compliance employee', auditor: 'Auditor', viewer: 'Viewer'};
const roleLabel = r => ROLE_LABELS[r] || r;

VIEWS.invite = () => {
 const tok = inviteToken();
 return `<div class="wiz"><h1>Join an organisation</h1>
 <p class="lede">You opened an invitation link. Accepting it gives you access with the role the inviter chose. It only works for the email address the invitation was sent to (${esc(P2.user.email)} is signed in).</p>
 ${!P2.user.email_verified ? '<div class="banner">Verify your email address first: use the link in the verification email, then sign in again.</div>' : ''}
 <section class="card"><div class="toolbar">${tok ? '<button class="btn pri" data-tn="inv-token">Accept invitation</button>' : ''}<button class="btn ghost" data-tn="inv-forget">Not now</button></div><div class="ferr" id="inverr"></div></section>
 ${(P2.invitations || []).length ? `<section class="card sec"><h2>All invitations for ${esc(P2.user.email)}</h2>${invitationList(P2.invitations)}</section>` : ''}</div>`;
};

/* ---- Organisation settings ---- */
const TABS = [['details', 'Overview', null], ['users', 'People', 'tenant.users.read'], ['companies', 'Companies', null], ['roles', 'Roles & permissions', 'tenant.users.read'],
 ['audit', 'Audit log', 'audit'], ['security', 'Security', null]];
const tabAllowed = perm => !perm || (perm === 'audit' ? P2.tcan('audit_logs.read') || P2.tcan('audit_logs.read_company') : P2.tcan(perm));
VIEWS.org = () => {
 const t = P2.tenant();
 if (!t) return VIEWS['org-start']();
 const tab = TABS.some(x => x[0] === X.arg()) ? X.arg() : 'details';
 const perm = TABS.find(x => x[0] === tab)[2];
 return `<h1>${esc(t.name)}</h1><p class="lede">Organisation settings · you are <b>${esc(t.my_role_label)}</b>${t.company_scope === 'all' ? ' with access to every company' : ' with access to the companies assigned to you'}.</p>
 <nav class="toolbar" aria-label="Organisation settings">${TABS.filter(x => tabAllowed(x[2])).map(([id, l]) => `<a class="btn sm ${id === tab ? 'pri' : 'ghost'}" href="#org/${id}" ${id === tab ? 'aria-current="page"' : ''}>${esc(l)}</a>`).join('')}</nav>
 ${tabAllowed(perm) ? TAB[tab](t) : denied()}`;
};
const TAB = {};
TAB.details = t => {
 const d = need('org', tbase());
 if (!d) return loading;
 if (d.error) return failed(d);
 const s = d.settings || {}, edit = P2.tcan('tenant.update');
 const f = (k, l, attrs = '') => L.inp(k, l, s[k] || '', `${attrs} ${edit ? '' : 'disabled'}`);
 return `<section class="card sec"><div class="sech"><h2>Details</h2></div>
  <form data-tnform="org-details" class="fgrid">${L.inp('name', 'Organisation name', d.name, `required maxlength="120" ${edit ? '' : 'disabled'}`)}${f('legal_name', 'Legal name', 'maxlength="200"')}${f('contact_email', 'Contact email', 'type="email" maxlength="254"')}
  ${f('phone', 'Phone', 'maxlength="30"')}${f('website', 'Website', 'maxlength="200"')}${f('address', 'Address', 'maxlength="500"')}
  ${edit ? '<div class="fld"><div class="ferr"></div><button class="btn pri">Save</button></div>' : ''}</form></section>
 <section class="card sec"><div class="sech"><h2>At a glance</h2></div><ul class="list sm">
  <li>${d.counts.members} member${d.counts.members === 1 ? '' : 's'} · ${d.counts.companies} compan${d.counts.companies === 1 ? 'y' : 'ies'} · ${d.counts.invitations} pending invitation${d.counts.invitations === 1 ? '' : 's'}</li>
  <li>Organisation ID <code>${esc(d.slug)}</code> · created ${when(d.created_at)}</li>
  <li>Subscription: ${esc(d.subscription.plan)} (${esc(d.subscription.status)})</li></ul></section>
 <section class="card sec"><div class="sech"><h2>Leave</h2></div><p class="sm mute">Leaving removes your access to this organisation and its companies. The last owner cannot leave.</p><button class="btn ghost" data-tn="leave">Leave ${esc(d.name)}</button></section>`;
};
TAB.users = () => {
 const d = need('users', tbase() + '/users');
 if (!d) return loading;
 if (d.error) return failed(d);
 const manage = P2.tcan('tenant.users.manage'), invite = P2.tcan('tenant.users.invite'), assign = P2.tcan('company.members.manage');
 const isOwner = P2.tenant().my_role === 'tenant_owner';
 const roleOpts = d.roles.filter(r => isOwner || r.value !== 'tenant_owner');
 const compCell = m => m.company_scope === 'all' || ['tenant_owner', 'tenant_admin'].includes(m.access_role) ? 'All companies'
  : m.companies.length ? m.companies.map(c => esc(c.company_name) + (c.role_label ? ` <span class="sm mute">(${esc(c.role_label)})</span>` : '')).join(', ') : '<span class="mute">None</span>';
 const canTouch = m => manage && !m.is_me && (isOwner || m.access_role !== 'tenant_owner');
 return `<section class="card sec"><div class="sech"><h2>Members</h2></div><div class="scroll"><table class="stack"><thead><tr><th>Name</th><th>Role</th><th>Companies</th><th>Status</th><th>Last sign-in</th><th><span class="vh">Actions</span></th></tr></thead><tbody>
 ${d.members.map(m => `<tr><td data-l="Name"><b>${esc(m.name)}</b>${m.is_me ? ' <span class="pill">You</span>' : ''}<div class="sm mute">${esc(m.email)}</div></td>
  <td data-l="Role">${canTouch(m) ? `<select data-tn="role" data-id="${esc(m.id)}" aria-label="Role of ${esc(m.name)}">${roleOpts.map(r => `<option value="${esc(r.value)}" ${r.value === m.access_role ? 'selected' : ''}>${esc(r.label)}</option>`).join('')}</select>` : esc(m.role_label)}</td>
  <td data-l="Companies" class="sm">${compCell(m)}${assign && !['tenant_owner', 'tenant_admin'].includes(m.access_role) && !m.is_me ? ` <button class="btn sm ghost" data-tn="companies" data-id="${esc(m.id)}">Change</button>` : ''}</td>
  <td data-l="Status">${m.status === 'active' ? pill('Active', 'gr') : pill('Suspended', 'or')}${m.account_status !== 'active' ? ' ' + pill('Account ' + m.account_status, 'red') : ''}</td>
  <td data-l="Last sign-in" class="sm">${when(m.last_login_at)}</td>
  <td>${canTouch(m) ? `<span class="acts"><button class="btn sm ghost" data-tn="status" data-id="${esc(m.id)}" data-to="${m.status === 'active' ? 'suspended' : 'active'}">${m.status === 'active' ? 'Suspend' : 'Reactivate'}</button><button class="btn sm ghost" data-tn="remove" data-id="${esc(m.id)}" data-name="${esc(m.name)}">Remove</button></span>` : ''}</td></tr>`).join('')}
 </tbody></table></div></section>
 <section class="card sec"><div class="sech"><h2>Invitations</h2></div>
 ${d.invitations.length ? `<div class="scroll"><table class="stack"><thead><tr><th>Email</th><th>Role</th><th>Companies</th><th>Status</th><th>Sent</th><th><span class="vh">Actions</span></th></tr></thead><tbody>
 ${d.invitations.map(i => `<tr><td data-l="Email">${esc(i.email)}</td><td data-l="Role">${esc(i.role_label)}</td><td data-l="Companies" class="sm">${i.company_scope === 'all' ? 'All companies' : i.companies.map(c => esc(c.company_name)).join(', ')}</td>
  <td data-l="Status">${i.status === 'expired' ? pill('Expired', 'red') : pill('Waiting', 'or')}<div class="sm mute">until ${when(i.expires_at)}</div></td><td data-l="Sent" class="sm">${when(i.last_sent_at)} (${i.send_count}×)${i.invited_by_name ? `<div class="mute">by ${esc(i.invited_by_name)}</div>` : ''}</td>
  <td>${invite ? `<span class="acts"><button class="btn sm ghost" data-tn="resend" data-id="${esc(i.id)}">Resend</button><button class="btn sm ghost" data-tn="cancel" data-id="${esc(i.id)}">Cancel</button></span>` : ''}</td></tr>`).join('')}</tbody></table></div>` : '<p class="mute">No invitations waiting.</p>'}
 ${invite ? inviteForm(d, roleOpts) : ''}</section>
 <details class="card sec sm"><summary>What each role can do</summary><ul class="mute">${d.roles.map(r => `<li><b>${esc(r.label)}</b>: ${esc(r.description)}</li>`).join('')}</ul><p class="mute">Details per action are under <a href="#org/roles">Roles &amp; permissions</a>.</p></details>`;
};
const companyChecks = (companies, chosen = {}) => companies.length ? `<fieldset class="fld"><legend>Companies</legend>${companies.map(c => `<label class="chk"><input type="checkbox" name="co" value="${esc(c.id)}" ${chosen[c.id] !== undefined ? 'checked' : ''}> <span>${esc(c.company_name)}</span></label>
 <label class="fld sm" style="margin-left:2em"><span class="vh">Role in ${esc(c.company_name)}</span><select name="corole-${esc(c.id)}"><option value="">Same as organisation role</option>${Object.entries(ROLE_LABELS).filter(([k]) => !['tenant_owner', 'tenant_admin'].includes(k)).map(([k, l]) => `<option value="${k}" ${chosen[c.id] === k ? 'selected' : ''}>${esc(l)} here</option>`).join('')}</select></label>`).join('')}</fieldset>` : '<p class="sm mute">This organisation has no companies yet.</p>';
const inviteForm = (d, roleOpts) => `<form data-tnform="invite" class="sec"><h3>Invite someone</h3>
 <div class="fgrid">${L.inp('email', 'Email address', '', 'type="email" required maxlength="254" autocomplete="off"')}
 ${L.sel('role', 'Role', roleOpts.map(r => [r.value, r.label]), 'viewer')}</div>
 <fieldset class="fld"><legend>Company access</legend><div class="chips"><label class="chip"><input type="radio" name="company_scope" value="all" ${UI.inviteScope === 'all' ? 'checked' : ''} data-tn="scope"> All companies, including future ones</label>
 <label class="chip"><input type="radio" name="company_scope" value="assigned" ${UI.inviteScope === 'assigned' ? 'checked' : ''} data-tn="scope"> Only the companies I choose</label></div></fieldset>
 ${UI.inviteScope === 'assigned' ? companyChecks(d.companies) : ''}
 <p class="sm mute">They must sign in with this exact email address, verified, to accept. The link expires in 7 days. Owners and administrators always see every company.</p>
 <div class="ferr"></div><button class="btn pri">Send invitation</button></form>`;
TAB.companies = () => {
 const d = need('companies', tbase() + '/companies');
 if (!d) return loading;
 if (d.error) return failed(d);
 return `<section class="card sec"><div class="sech"><h2>Companies you can access</h2>${d.can_create ? '<a class="btn pri" href="#onboard">Add a company</a>' : ''}</div>
 ${d.companies.length ? `<div class="scroll"><table class="stack"><thead><tr><th>Company</th><th>Your role</th>${d.companies[0].people !== undefined ? '<th>People</th>' : ''}<th><span class="vh">Actions</span></th></tr></thead><tbody>
 ${d.companies.map(c => `<tr><td data-l="Company"><b>${esc(c.company_name)}</b>${c.is_sample ? ' ' + pill('Sample') : ''}<div class="sm mute">${esc(c.cin || 'No CIN yet')}</div></td><td data-l="Your role">${esc(c.my_role_label)}</td>
  ${c.people !== undefined ? `<td data-l="People"><button class="btn sm ghost" data-tn="people" data-id="${esc(c.id)}">${c.people} ${c.people === 1 ? 'person' : 'people'}</button></td>` : ''}
  <td><span class="acts"><button class="btn sm ghost" data-tn="open-co" data-id="${esc(c.id)}">Open</button>${(c.permissions || []).includes('company.delete') ? `<button class="btn sm ghost" data-tn="archive" data-id="${esc(c.id)}" data-name="${esc(c.company_name)}">Archive</button>` : ''}</span></td></tr>`).join('')}</tbody></table></div>`
 : '<p class="mute">No companies yet.</p>'}</section>`;
};
TAB.roles = () => {
 const d = need('roles', tbase() + '/roles');
 if (!d) return loading;
 if (d.error) return failed(d);
 const mods = [...new Set(d.permissions.map(p => p.module))];
 return `<section class="card sec"><div class="sech"><h2>Roles &amp; permissions</h2></div>
 <p class="sm mute">${d.can_edit ? 'Tick or untick a box to change what a role may do in this organisation. Owner and administrator permissions, and permissions marked with a lock, cannot be changed.' : 'What each role may do in this organisation.'} "Assigned" permissions apply only to tasks assigned to that person.</p>
 <div class="scroll"><table class="stack perm"><thead><tr><th>Permission</th>${d.roles.map(r => `<th title="${esc(r.description)}">${esc(r.label)}</th>`).join('')}</tr></thead><tbody>
 ${mods.map(m => `<tr><th colspan="${d.roles.length + 1}" class="sm">${esc(m)}</th></tr>` + d.permissions.filter(p => p.module === m).map(p => `<tr><td data-l="Permission">${esc(p.label)}${p.configurable ? '' : ' <span class="sm mute" title="Fixed by the platform">🔒</span>'}</td>
  ${d.roles.map(r => { const on = r.permissions.includes(p.id), changed = on !== r.defaults.includes(p.id), ed = d.can_edit && r.editable && p.configurable;
   return `<td data-l="${esc(r.label)}"><input type="checkbox" ${on ? 'checked' : ''} ${ed ? `data-tn="perm" data-role="${esc(r.role)}" data-perm="${esc(p.id)}"` : 'disabled'} aria-label="${esc(r.label)}: ${esc(p.label)}">${changed ? ' <span class="sm" title="Changed for this organisation">*</span>' : ''}</td>`; }).join('')}</tr>`).join('')).join('')}
 </tbody></table></div></section>`;
};
TAB.audit = () => {
 const q = UI.audit || {};
 const d = need('audit:' + JSON.stringify(q), tbase() + '/audit?limit=300' + (q.company ? '&company=' + encodeURIComponent(q.company) : '') + (q.action ? '&action=' + encodeURIComponent(q.action) : ''));
 if (!d) return loading;
 if (d.error) return failed(d);
 const cs = X.getS().companies;
 return `<section class="card sec"><div class="sech"><h2>Audit log</h2>${pill(d.scope === 'organisation' ? 'Whole organisation' : 'Your companies only')}</div>
 <form data-tnform="audit-filter" class="toolbar"><label>Company <select name="company"><option value="">All</option>${cs.map(c => `<option value="${esc(c.id)}" ${q.company === c.id ? 'selected' : ''}>${esc(c.name)}</option>`).join('')}</select></label>
 <label>Action starts with <input name="action" value="${esc(q.action || '')}" maxlength="60" placeholder="e.g. member, company, task"></label><button class="btn sm">Filter</button></form>
 <p class="sm mute">Entries cannot be edited or deleted. Passwords and tokens are never recorded.</p>
 <div class="scroll"><table class="stack"><thead><tr><th>When (UTC)</th><th>Who</th><th>Action</th><th>Company</th><th>Resource</th><th>Detail</th><th>IP</th></tr></thead><tbody>
 ${d.events.map(e => `<tr><td data-l="When" class="sm">${when(e.at)}</td><td data-l="Who" class="sm">${esc(e.user_name || 'system')}</td><td data-l="Action"><code>${esc(e.action)}</code></td><td data-l="Company" class="sm">${esc(e.company_name || '')}</td>
  <td data-l="Resource" class="sm">${esc(e.resource_type || '')}</td><td data-l="Detail" class="sm">${esc(e.detail ? JSON.stringify(e.detail).slice(0, 160) : '')}</td><td data-l="IP" class="sm">${esc(e.ip || '')}</td></tr>`).join('') || '<tr><td colspan="7" class="mute">Nothing recorded yet.</td></tr>'}
 </tbody></table></div></section>`;
};
TAB.security = () => `<section class="card sec"><div class="sech"><h2>Your sign-in</h2></div>
 <p>Signed in as <b>${esc(P2.user.email)}</b>${P2.user.email_verified ? ' ' + pill('verified', 'gr') : ' ' + pill('not verified', 'or')}.</p>
 <p class="sm mute">Passwords, two-step verification (an authenticator app) and your active sessions are managed by the identity service, not by this application. We recommend two-step verification for every owner and administrator.</p>
 ${P2.accountUrl ? `<div class="toolbar"><a class="btn pri" href="${esc(P2.accountUrl)}#/account-security/signing-in" target="_blank" rel="noopener">Set up two-step verification</a><a class="btn" href="${esc(P2.accountUrl)}#/account-security/device-activity" target="_blank" rel="noopener">Devices &amp; sessions</a></div>` : ''}</section>
 <section class="card sec"><div class="sech"><h2>How access works here</h2></div><ul class="sm mute">
 <li>Everything in this organisation is visible only to its members. Other organisations on the platform cannot see it.</li>
 <li>Suspending or removing a member takes effect on their very next request.</li>
 <li>Members who are not owners or administrators can be limited to specific companies.</li>
 <li>Sessions end after 30 minutes without activity at the identity service, and after at most 10 hours.</li></ul></section>`;

/* ---------------- dialogs ---------------- */
function companiesDialog(uid){
 const d = D.users, m = d.members.find(x => x.id === uid);
 const chosen = Object.fromEntries(m.companies.map(c => [c.company_id, c.role || '']));
 L.dlg(`Company access · ${esc(m.name)}`, `<form data-tnform="member-companies" data-id="${esc(uid)}">
  <fieldset class="fld"><legend>Access</legend><div class="chips"><label class="chip"><input type="radio" name="company_scope" value="all" ${m.company_scope === 'all' ? 'checked' : ''}> All companies</label><label class="chip"><input type="radio" name="company_scope" value="assigned" ${m.company_scope === 'assigned' ? 'checked' : ''}> Only these companies</label></div></fieldset>
  ${companyChecks(d.companies, chosen)}<p class="sm mute">With "All companies" the ticks are ignored, except for company-specific roles.</p><div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn pri">Save</button></div></form>`);
}
async function peopleDialog(cid){
 L.dlg('People with access', loading);
 try {
  const r = await L.api('GET', `${tbase()}/companies/${cid}/people`);
  X.$('#dlg .db').innerHTML = `<h3>${esc(r.company.company_name)}</h3><ul class="list">${r.people.map(p => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div>${esc(p.name)}<div class="sm mute">${esc(p.email)}</div></div><span class="sm">${esc(p.role_label)}${p.via === 'assignment' ? '' : ' · all companies'}</span></li>`).join('')}</ul>`;
 } catch (e) { X.$('#dlg .db').innerHTML = `<p class="err">${esc(e.message)}</p>`; }
}
function linkDialog(r, email){
 L.dlg('Invitation created', r.email_sent ? `<p>We emailed the invitation to <b>${esc(email)}</b>.</p>`
  : `<p>Email is not set up on this server, so send this link to <b>${esc(email)}</b> yourself:</p><p><input class="fld" readonly value="${esc(r.link.startsWith('/') ? location.origin + r.link : r.link)}" style="width:100%" onfocus="this.select()"></p><p class="sm mute">The link only works for that email address, after they sign in with it. It expires in 7 days.</p>`);
}
const confirmDo = (msg, fn) => { L.dlg('Are you sure?', `<p>${msg}</p><div class="wnav"><button class="btn ghost" data-close>Cancel</button><button class="btn pri" id="tnyes">Yes, continue</button></div>`); X.$('#tnyes').onclick = async () => { try { await fn(); X.$('#dlg').close(); } catch (e) { X.toast(e.message, 'err'); } }; };

async function afterInvitation(orgId){
 clearInvite();
 await P2.refreshMe();
 X.toast('You joined the organisation.', 'ok');
 P2.switchTenant(orgId);
}

/* ---------------- events ---------------- */
document.addEventListener('submit', async e => {
 const form = e.target.closest('form[data-tnform]'); if (!form) return;
 e.preventDefault();
 const kind = form.dataset.tnform, f = L.formData(form), err = form.querySelector('.ferr');
 const btn = form.querySelector('button.pri, button:not([type=button])'); if (btn) btn.disabled = true;
 const picked = () => [...form.querySelectorAll('input[name=co]:checked')].map(i => ({company_id: i.value, role: form.querySelector(`[name="corole-${i.value}"]`)?.value || null}));
 try {
  if (kind === 'create-org'){
   const t = await L.api('POST', '/api/tenants', {name: f.name});
   await P2.refreshMe(); P2.switchTenant(t.id); return;
  }
  if (kind === 'org-details'){
   await L.api('PUT', tbase(), f); drop('org'); await P2.refreshMe(); X.toast('Saved.', 'ok'); X.render(); return;
  }
  if (kind === 'invite'){
   const body = {email: f.email, role: f.role, company_scope: f.company_scope || 'all', companies: picked()};
   const r = await L.api('POST', tbase() + '/invitations', body);
   drop('users'); form.reset(); linkDialog(r, f.email); X.render(); return;
  }
  if (kind === 'member-companies'){
   const uid = form.dataset.id;
   await L.api('PUT', `${tbase()}/users/${uid}`, {company_scope: f.company_scope});
   await L.api('PUT', `${tbase()}/users/${uid}/companies`, {companies: picked()});
   X.$('#dlg').close(); drop('users', 'companies'); X.toast('Company access updated.', 'ok'); X.render(); return;
  }
  if (kind === 'audit-filter'){ UI.audit = {company: f.company || '', action: f.action || ''}; X.render(); return; }
 } catch (x) { if (err) err.innerHTML = L.errList(x); else X.toast(x.message, 'err'); }
 finally { if (btn && document.contains(btn)) btn.disabled = false; }
});
document.addEventListener('change', async e => {
 const t = e.target;
 if (t.matches('[data-tn="scope"]')){ UI.inviteScope = t.value; X.render(); return; }
 try {
  if (t.matches('select[data-tn="role"]')){
   await L.api('PUT', `${tbase()}/users/${t.dataset.id}`, {role: t.value}); drop('users'); X.toast('Role changed.', 'ok'); X.render();
  } else if (t.matches('input[data-tn="perm"]')){
   await L.api('PUT', `${tbase()}/roles/${t.dataset.role}`, {permissions: {[t.dataset.perm]: t.checked}}); drop('roles'); X.toast('Permission updated for this organisation.', 'ok'); X.render();
  }
 } catch (x) { X.toast(x.message, 'err'); drop('users', 'roles'); X.render(); }
});
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-tn]'); if (!t || t.tagName === 'SELECT' || t.type === 'checkbox' || t.type === 'radio') return;
 const a = t.dataset.tn, id = t.dataset.id;
 try {
  if (a === 'inv-accept'){ const r = await L.api('POST', `/api/invitations/${id}/accept`); await afterInvitation(r.organisation_id); }
  else if (a === 'inv-decline'){ await L.api('POST', `/api/invitations/${id}/decline`); await P2.refreshMe(); X.render(); }
  else if (a === 'inv-token'){
   try { const r = await L.api('POST', '/api/invitations/accept', {token: inviteToken()}); await afterInvitation(r.organisation_id); }
   catch (x) { X.$('#inverr').innerHTML = `<p class="err">${esc(x.status === 404 ? 'This invitation has expired, was cancelled or was already used. Ask for a new one.' : x.message)}</p>`; }
  }
  else if (a === 'inv-forget'){ clearInvite(); location.hash = 'home'; X.render(); }
  else if (a === 'companies') companiesDialog(id);
  else if (a === 'people') peopleDialog(id);
  else if (a === 'open-co'){ const S = X.getS(); S.current = id; P2.saveLocal(S); location.hash = 'company'; }
  else if (a === 'status'){ await L.api('PUT', `${tbase()}/users/${id}`, {status: t.dataset.to}); drop('users'); X.toast(t.dataset.to === 'suspended' ? 'Suspended: they lost access immediately.' : 'Reactivated.', 'ok'); X.render(); }
  else if (a === 'remove') confirmDo(`Remove <b>${esc(t.dataset.name)}</b> from the organisation? They lose access to all its companies immediately. Their open tasks become unassigned.`, async () => { await L.api('DELETE', `${tbase()}/users/${id}`); drop('users', 'companies'); X.render(); });
  else if (a === 'resend'){ const r = await L.api('POST', `${tbase()}/invitations/${id}/resend`); drop('users'); linkDialog(r, D.users?.invitations.find(i => i.id === id)?.email || ''); X.render(); }
  else if (a === 'cancel'){ await L.api('DELETE', `${tbase()}/invitations/${id}`); drop('users'); X.toast('Invitation cancelled.', 'ok'); X.render(); }
  else if (a === 'archive') confirmDo(`Archive <b>${esc(t.dataset.name)}</b>? It disappears for everyone in the organisation. Its records are kept on the server.`, async () => { await L.api('DELETE', `/api/companies/${id}`); drop('companies'); await L.reload(null); X.render(); });
  else if (a === 'leave'){ const me = P2.user.id; confirmDo('Leave this organisation? You will lose access to all of its companies.', async () => { await L.api('DELETE', `${tbase()}/users/${me}`); try { localStorage.removeItem('lot.tenant'); } catch (x) {} location.hash = 'home'; location.reload(); }); }
 } catch (x) { X.toast(x.message, 'err'); }
});
})();
