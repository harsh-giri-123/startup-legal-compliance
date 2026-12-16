/* =====================================================================================
   Top bar of the signed-in workspace, left to right: where you are (breadcrumb) | platform-view flag | organisation
   selector | Documentation | notification bell | account menu. Loaded after tenancy.js; it extends the existing
   organisation context (P2.tid, stored in 'lot.tenant') rather than adding a second one. Presentation only: every
   action below calls code that already existed (P2.switchTenant, the audited platform-view endpoint, data-p2=logout,
   the #notifications page), and the server still decides every permission.
   Organisation selector:
   - Platform administrators (realm role platform_super_admin): the list comes from GET /api/admin/organisations
     (names, statuses and counts only). Choosing one calls POST /api/admin/organisations/{id}/view (checked and audited
     by the server), then P2.switchTenant(). Organisations they are not a member of open read-only ("platform view");
     the server enforces it, the bar only says so.
   - Everyone else: their own memberships (P2.tenants, from /api/auth/me), switched with P2.switchTenant() exactly as
     the former sidebar <select> did, plus "New organisation" and "Organisation settings".
   P2.switchTenant() is a full reload, so no data, cache or pending request of the previous organisation survives.
   ===================================================================================== */
(() => {
const TN = window.TN, P2 = window.P2;
let X = null, L = null;
const ST = {open: false, q: '', list: null, loading: false, busy: false, act: -1, shown: []};
const MAX_SHOWN = 200;
const esc = v => X.esc(v);
const isPA = () => !!(P2.on && P2.user && P2.isPlatformAdmin());
const signedIn = () => !!(P2.on && P2.user);
const svg = (d, w = 14, sw = 2) => `<svg width="${w}" height="${w}" viewBox="0 0 24 24" aria-hidden="true"><path d="${d}" fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const CHEV = svg('M6 9l6 6 6-6');
const CHECK = svg('M5 12.5l4.5 4.5L19 7.5', 16, 2.2);
const EXT = svg('M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5', 13);
const EYE = svg('M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z', 13);
/* Documentation: the address is set in site/index.html (<meta name="lot-docs-url">); the button is hidden while it is empty. */
const docsUrl = () => document.querySelector('meta[name="lot-docs-url"]')?.content.trim() || '';

/* ---------------- hooks into the existing organisation code (site/tenancy.js) ---------------- */
const attach0 = TN.attach;
TN.attach = (x, lib) => { attach0(x, lib); X = x; L = lib; X.V['org-pick'] = pickView; };
const draw0 = TN.drawSwitcher;
TN.drawSwitcher = () => {
 if (!signedIn()){ draw0(); removeTop(); return; }
 const b = document.getElementById('orgbox'); if (b) b.hidden = true;   // the top bar holds the organisation selector
 drawTop();
};
const gate0 = TN.gate;
TN.gate = r => {
 const t = gate0(r);
 if (!isPA()) return r === 'org-pick' && !t ? 'home' : t;
 if (t === 'invite' || r === 'org-start') return t;
 if (!P2.tid || P2.lostTenant || (!P2.tidChosen && P2.tenants.length > 1)) return 'org-pick';   // a defined context first
 return t === 'org-start' || t === 'org-select' ? 'org-pick' : (r === 'org-pick' ? 'home' : t);
};

/* ---------------- the bar ---------------- */
/* Left side of the bar: where you are – the sidebar group and the active item, from the same list the sidebar draws. */
function crumb(){
 const el = document.getElementById('tcrumb'), on = document.querySelector('#nav a.on'); if (!el) return;
 const id = on?.getAttribute('href')?.slice(1), g = id ? (P2.nav?.() || []).find(([, items]) => items.some(([i]) => i === id)) : null;
 const parts = [g?.[0], on?.querySelector('span')?.textContent].filter(Boolean);
 el.innerHTML = parts.map((x, i) => i === parts.length - 1 ? `<span aria-current="page">${esc(x)}</span>` : `<span>${esc(x)}</span><span class="sep" aria-hidden="true">/</span>`).join('');
}
const navObs = new MutationObserver(() => crumb());
addEventListener('DOMContentLoaded', () => { const n = document.getElementById('nav'); if (n) navObs.observe(n, {childList: true}); });
function removeTop(){ closeAcct(false); const b = document.getElementById('topbar'); if (b) b.remove(); }
const initials = n => (String(n || '').trim().split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('') || '?').toUpperCase();
/* Role shown beside the name: the role in the open organisation; a platform administrator viewing read-only is shown as such. */
const roleShort = t => t?.platform_view ? 'Platform admin' : t?.my_role_label || (P2.isPlatformAdmin() ? 'Platform admin' : '');
function drawTop(){
 let bar = document.getElementById('topbar');
 if (!bar){
  bar = document.createElement('div'); bar.id = 'topbar'; bar.setAttribute('role', 'region'); bar.setAttribute('aria-label', 'Workspace');
  document.querySelector('.app')?.insertBefore(bar, document.getElementById('main'));
 }
 closeAcct(false);
 const bell = document.getElementById('bell');                 // owned by site/phase3.js: kept, only moved into the bar
 const t = P2.tenant(), u = P2.user, pa = isPA(), docs = docsUrl(), role = roleShort(t);
 const showOrg = pa || P2.tenants.length > 0;
 bar.innerHTML = `<p class="tcrumb" id="tcrumb" aria-label="Current page"></p><div class="tright">
  ${t?.platform_view ? `<span class="pvflag" title="You are not a member of this organisation. Nothing can be changed here.">${EYE}<span>Platform view · read-only</span></span>` : ''}
  ${showOrg ? `<div class="orgsw"><span class="orgsw-l" id="orgswl">Organisation</span>
   <button type="button" class="orgsw-b" id="orgswb" aria-haspopup="listbox" aria-expanded="false" aria-controls="orgswp" aria-labelledby="orgswl orgswn" title="${t ? esc(t.name) : ''}">
    <span class="orgsw-n" id="orgswn">${t ? esc(t.name) : 'Choose an organisation'}</span>${CHEV}</button></div>` : ''}
  ${docs ? `<a class="tdoc" href="${esc(docs)}" target="_blank" rel="noopener" aria-label="Documentation (opens in a new tab)" title="Documentation"><span class="tdoc-t">Documentation</span>${EXT}</a>` : ''}
  <div class="tbell" id="tbell"></div>
  <span class="tsep" aria-hidden="true"></span>
  <div class="tacct" id="tacct">
   <button type="button" class="tacct-b" id="tacctb" aria-haspopup="menu" aria-expanded="false" aria-controls="tacctm" aria-label="Account: ${esc(u.name)}${role ? ', ' + esc(role) : ''}">
    <span class="av" aria-hidden="true">${esc(initials(u.name || u.email))}</span><span class="tacct-t"><span class="tacct-n">${esc(u.name)}</span>${role ? `<span class="tacct-r"> · ${esc(role)}</span>` : ''}</span>${CHEV}</button>
   <div class="tacct-m" id="tacctm" role="menu" aria-label="Account" hidden>
    <div class="tacct-h"><span class="av" aria-hidden="true">${esc(initials(u.name || u.email))}</span><div><b>${esc(u.name)}</b><span>${esc(u.email || '')}</span>
     ${t ? `<span>${esc(t.my_role_label)} · ${esc(t.name)}</span>` : ''}${P2.isAdmin() ? '<span>Platform admin</span>' : ''}</div></div>
    ${P2.accountUrl ? `<a role="menuitem" href="${esc(P2.accountUrl)}" target="_blank" rel="noopener">My account${EXT}</a>` : ''}
    <a role="menuitem" href="#settings">Settings</a>
    <div class="tacct-d" role="separator"></div>
    <button type="button" role="menuitem" data-p2="logout">Sign out</button>
   </div></div></div>`;
 if (bell) document.getElementById('tbell').append(bell);
 crumb();
 const b = document.getElementById('orgswb');
 if (b){
  b.onclick = () => ST.open ? close() : open();
  b.onkeydown = e => { if (e.key === 'ArrowDown' && !ST.open){ e.preventDefault(); open(); } };
 }
 const ab = document.getElementById('tacctb');
 ab.onclick = () => ab.getAttribute('aria-expanded') === 'true' ? closeAcct() : openAcct();
 ab.onkeydown = e => { if (['ArrowDown', 'Enter', ' '].includes(e.key) && ab.getAttribute('aria-expanded') !== 'true'){ e.preventDefault(); openAcct(true); } };
 document.getElementById('tacctm').onkeydown = acctKeys;
}

/* ---------------- account menu (same items as the former sidebar account box, plus Settings) ---------------- */
const acctItems = () => [...document.querySelectorAll('#tacctm [role=menuitem]')];
function openAcct(focusFirst = false){
 if (ST.open) close(false);
 const m = document.getElementById('tacctm'), b = document.getElementById('tacctb'); if (!m) return;
 m.hidden = false; b.setAttribute('aria-expanded', 'true');
 if (focusFirst) acctItems()[0]?.focus();
}
function closeAcct(focus = true){
 const m = document.getElementById('tacctm'), b = document.getElementById('tacctb');
 if (!m || m.hidden) return;
 m.hidden = true; b.setAttribute('aria-expanded', 'false'); if (focus) b.focus();
}
function acctKeys(e){
 const it = acctItems(), i = it.indexOf(document.activeElement);
 if (e.key === 'Escape'){ e.preventDefault(); closeAcct(); }
 else if (e.key === 'ArrowDown'){ e.preventDefault(); it[(i + 1) % it.length]?.focus(); }
 else if (e.key === 'ArrowUp'){ e.preventDefault(); it[(i - 1 + it.length) % it.length]?.focus(); }
 else if (e.key === 'Home'){ e.preventDefault(); it[0]?.focus(); }
 else if (e.key === 'End'){ e.preventDefault(); it[it.length - 1]?.focus(); }
 else if (e.key === 'Tab') closeAcct(false);
}
document.addEventListener('click', e => { if (e.target.closest('#tacctm [role=menuitem]')) closeAcct(false); });
addEventListener('hashchange', () => { const b = document.getElementById('bell'); if (b) b.classList.toggle('on', location.hash === '#notifications'); });

/* ---------------- organisation menu ---------------- */
/* Members choose among their own organisations (already in P2.tenants); platform administrators get every organisation from the server. */
const memberList = () => P2.tenants.map(t => ({id: t.id, name: t.name, status: 'active', can_open: true, member: true, my_role_label: t.my_role_label, mine: true}));
async function open(){
 const host = document.querySelector('#topbar .orgsw'); if (!host) return;
 closeAcct(false);
 ST.open = true; ST.q = ''; ST.act = -1;
 document.getElementById('orgswb').setAttribute('aria-expanded', 'true');
 const p = document.createElement('div');
 p.className = 'orgsw-p'; p.id = 'orgswp';
 p.innerHTML = `<input type="search" id="orgsws" placeholder="Search organisations" aria-label="Search organisations" autocomplete="off" maxlength="100"
   role="combobox" aria-expanded="true" aria-controls="orgswlist" aria-autocomplete="list">
  <ul role="listbox" id="orgswlist" aria-label="Organisations"><li class="orgsw-e">Loading…</li></ul><p class="orgsw-f sm mute" id="orgswf"></p>`;
 host.appendChild(p);
 const inp = document.getElementById('orgsws');
 inp.oninput = () => { ST.q = inp.value; ST.act = -1; list(); };
 inp.onkeydown = keys;
 inp.focus();
 if (!isPA()){ ST.list = memberList(); list(); return; }
 if (!ST.list && !ST.loading){
  ST.loading = true;
  try { ST.list = (await L.api('GET', '/api/admin/organisations')).organisations; }
  catch (e) { ST.list = null; X.toast(e.message, 'err'); }
  finally { ST.loading = false; }
 }
 list();
}
function close(focus = true){
 ST.open = false;
 document.getElementById('orgswp')?.remove();
 const b = document.getElementById('orgswb');
 if (b){ b.setAttribute('aria-expanded', 'false'); if (focus) b.focus(); }
}
function meta(o){
 if (o.mine) return esc(o.my_role_label || '');
 if (o.status !== 'active') return esc(o.status_label || o.status);
 const parts = [o.member ? `Member · ${esc(o.my_role_label || '')}` : 'Read-only view'];
 parts.push(`${o.companies} compan${o.companies === 1 ? 'y' : 'ies'}`);
 return parts.join(' · ');
}
function list(){
 const ul = document.getElementById('orgswlist'), foot = document.getElementById('orgswf');
 if (!ul) return;
 if (!ST.list){ ul.innerHTML = `<li class="orgsw-e">${ST.loading ? 'Loading…' : 'The list could not be loaded.'}</li>`; return; }
 const q = ST.q.trim().toLowerCase();
 const all = ST.list.filter(o => !q || o.name.toLowerCase().includes(q));
 ST.shown = all.slice(0, MAX_SHOWN);
 ul.innerHTML = ST.shown.length ? ST.shown.map((o, i) => {
  const cur = o.id === P2.tid, dis = !o.can_open;
  return `<li role="option" id="orgopt-${i}" data-i="${i}" class="orgsw-o${cur ? ' cur' : ''}${i === ST.act ? ' act' : ''}" aria-selected="${cur}" ${dis ? 'aria-disabled="true"' : ''}>
   <span class="n">${esc(o.name)}</span>${cur ? `<span class="ck" aria-label="Current organisation">${CHECK}</span>` : o.status !== 'active' ? `<span class="pill red st">${esc(o.status_label)}</span>` : ''}<span class="m">${meta(o)}</span></li>`;
 }).join('') : '<li class="orgsw-e">No organisation matches.</li>';
 ul.querySelectorAll('.orgsw-o').forEach(li => { li.onclick = () => choose(ST.shown[+li.dataset.i]); });
 document.getElementById('orgsws')?.setAttribute('aria-activedescendant', ST.act >= 0 ? `orgopt-${ST.act}` : '');
 if (foot && !isPA()){ foot.innerHTML = `<a href="#org">Organisation settings</a><a href="#org-start">+ New organisation</a>`; foot.classList.add('orgsw-fl'); return; }
 if (foot) foot.innerHTML = `${all.length > MAX_SHOWN ? `Showing ${MAX_SHOWN} of ${all.length}: refine the search. ` : `${all.length} of ${ST.list.length} organisation${ST.list.length === 1 ? '' : 's'}. `}Organisations you are not a member of open read-only.`;
}
function keys(e){
 const n = ST.shown.length;
 if (e.key === 'Escape'){ e.preventDefault(); close(); }
 else if (e.key === 'ArrowDown' && n){ e.preventDefault(); ST.act = (ST.act + 1) % n; list(); scrollAct(); }
 else if (e.key === 'ArrowUp' && n){ e.preventDefault(); ST.act = (ST.act - 1 + n) % n; list(); scrollAct(); }
 else if (e.key === 'Enter' && n){ e.preventDefault(); choose(ST.shown[ST.act >= 0 ? ST.act : 0]); }
 else if (e.key === 'Tab') close(false);
}
const scrollAct = () => document.getElementById(`orgopt-${ST.act}`)?.scrollIntoView({block: 'nearest'});
async function choose(o){
 if (!o || ST.busy) return;
 if (!o.can_open){ X.toast(`${o.name} is ${o.status_label.toLowerCase()}, so it cannot be opened.`, 'err'); return; }
 if (o.id === P2.tid){ close(); return; }
 if (!isPA()){ P2.switchTenant(o.id); return; }                                          // members: as the former sidebar <select>
 ST.busy = true;
 try {
  await L.api('POST', `/api/admin/organisations/${encodeURIComponent(o.id)}/view`, {});   // checked and audited by the server
  P2.switchTenant(o.id);                                                                  // reloads: nothing of the previous organisation remains
 } catch (e) { ST.busy = false; ST.list = null; X.toast(e.message, 'err'); close(); }
}
document.addEventListener('mousedown', e => {
 if (ST.open && !e.target.closest('#topbar .orgsw')) close(false);
 if (!e.target.closest('#tacct')) closeAcct(false);
});
document.addEventListener('click', e => { if (ST.open && e.target.closest('#orgswf a')) close(false); });

/* ---------------- no organisation chosen yet ---------------- */
function pickView(){
 return `<h1>Choose an organisation</h1>
 ${P2.lostTenant ? '<div class="banner" role="alert">The organisation you had open is no longer available. It may have been suspended or removed, or your access changed. Choose another organisation.</div>' : ''}
 <p class="lede">As a platform administrator you can open any active organisation from the <b>Organisation</b> menu at the top of the page. Organisations you are not a member of open read-only, and each switch is recorded in that organisation's audit log.</p>
 <p><button type="button" class="btn pri" id="orgpickgo">Choose an organisation</button>${P2.tenants.some(t => !t.platform_view) ? '' : ' <a class="btn ghost" href="#org-start">Create your own organisation</a>'}</p>
 <p class="sm mute">Nothing from any organisation is shown until you choose one.</p>`;
}
document.addEventListener('click', e => { if (e.target.id === 'orgpickgo'){ e.preventDefault(); if (!ST.open) open(); } });
})();
