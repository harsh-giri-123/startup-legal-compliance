/* =====================================================================================
   Organisation switcher for platform administrators (realm role platform_super_admin), in a compact bar above the
   page. Loaded after tenancy.js; it extends the existing organisation context (P2.tid, stored in 'lot.tenant') rather
   than adding a second one.
   - The list comes from GET /api/admin/organisations (names, statuses and counts only).
   - Choosing an organisation calls POST /api/admin/organisations/{id}/view (checked and audited by the server), then
     P2.switchTenant(): a full reload, so no data, cache or pending request of the previous organisation survives.
   - Organisations the administrator is not a member of open read-only ("platform view"). The server enforces it;
     the bar only says so.
   Everyone else keeps the existing sidebar selector and never sees this bar.
   ===================================================================================== */
(() => {
const TN = window.TN, P2 = window.P2;
let X = null, L = null;
const ST = {open: false, q: '', list: null, loading: false, busy: false, act: -1, shown: []};
const MAX_SHOWN = 200;
const esc = v => X.esc(v);
const isPA = () => !!(P2.on && P2.user && P2.isPlatformAdmin());
const CHEV = '<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const CHECK = '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

/* ---------------- hooks into the existing organisation code (site/tenancy.js) ---------------- */
const attach0 = TN.attach;
TN.attach = (x, lib) => { attach0(x, lib); X = x; L = lib; X.V['org-pick'] = pickView; };
const draw0 = TN.drawSwitcher;
TN.drawSwitcher = () => {
 if (isPA()){ const b = document.getElementById('orgbox'); if (b) b.hidden = true; drawTop(); return; }
 draw0(); removeTop();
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
function removeTop(){ const b = document.getElementById('topbar'); if (b) b.remove(); }
function drawTop(){
 let bar = document.getElementById('topbar');
 if (!bar){
  bar = document.createElement('div'); bar.id = 'topbar'; bar.setAttribute('role', 'region'); bar.setAttribute('aria-label', 'Organisation');
  document.querySelector('.app')?.insertBefore(bar, document.getElementById('main'));
 }
 const t = P2.tenant();
 bar.innerHTML = `<p class="tcrumb" id="tcrumb" aria-label="Current page"></p><div class="tright">${t?.platform_view ? '<span class="pvflag" title="You are not a member of this organisation. Nothing can be changed here.">Platform view · read-only</span>'
   : t ? `<span class="pvrole sm mute">${esc(t.my_role_label)}</span>` : ''}
  <div class="orgsw"><span class="orgsw-l" id="orgswl">Organisation</span>
   <button type="button" class="orgsw-b" id="orgswb" aria-haspopup="listbox" aria-expanded="false" aria-controls="orgswp" aria-labelledby="orgswl orgswn">
    <span class="orgsw-n" id="orgswn">${t ? esc(t.name) : 'Choose an organisation'}</span>${CHEV}</button></div></div>`;
 crumb();
 const b = document.getElementById('orgswb');
 b.onclick = () => ST.open ? close() : open();
 b.onkeydown = e => { if (e.key === 'ArrowDown' && !ST.open){ e.preventDefault(); open(); } };
}
async function open(){
 const host = document.querySelector('#topbar .orgsw'); if (!host) return;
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
 ST.busy = true;
 try {
  await L.api('POST', `/api/admin/organisations/${encodeURIComponent(o.id)}/view`, {});   // checked and audited by the server
  P2.switchTenant(o.id);                                                                  // reloads: nothing of the previous organisation remains
 } catch (e) { ST.busy = false; ST.list = null; X.toast(e.message, 'err'); close(); }
}
document.addEventListener('mousedown', e => { if (ST.open && !e.target.closest('#topbar .orgsw')) close(false); });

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
