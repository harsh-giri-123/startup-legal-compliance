/* Organisation switcher of platform administrators in the browser (see run_orgswitch_test.sh): three organisations
   with a director whose name exists in only one of them; a platform administrator switches between them through the
   top-bar menu (search, keyboard, click), refreshes, tries to change data, and loses an organisation. Ordinary users
   never see the menu. */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('[data-auth=sso]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(300); };
const text = () => q('#main').innerText;
const reloaded = async () => { const nw = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a') && fw; }, 12000); if (nw){ w = nw; d = w.document; await sleep(400); } return !!nw; };
async function api(method, path, body){
 const me = await (await w.fetch('/api/auth/me')).json();
 const r = await w.fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf}, body: body ? JSON.stringify(body) : undefined});
 return {status: r.status, body: await r.json().catch(() => ({}))};
}
async function pickNexora(){
 const cs = await until(() => qa('#cosel option').length && q('#cosel'));
 const o = qa('#cosel option').find(x => x.textContent.includes('Nexora'));
 if (o && cs.value !== o.value){ cs.value = o.value; cs.dispatchEvent(new Event('change', {bubbles: true})); await sleep(400); }
}
async function openMenu(){
 q('#orgswb').click();
 return until(() => q('#orgswp .orgsw-o'));
}
async function switchTo(name){
 await openMenu();
 const li = qa('#orgswp .orgsw-o').find(x => x.querySelector('.n').textContent === name);
 if (!li) return false;
 w.__stale = true; li.click();
 return reloaded();
}
async function directorsText(){
 await pickNexora();
 await go('directors');
 await until(() => /Directors/.test(text()) && !/Loading/.test(text()), 8000);
 await sleep(300);
 return text();
}
(async () => { try {
 const ts = Date.now(), K = ['A', 'B', 'C'], name = k => `Switch Test ${k} ${ts}`, marker = k => `Director Only${k}${k}${k}`;
 await boot('home');
 // ---- three organisations, each with a director that exists only there
 for (const k of K){
  ok(await signIn(`owner${k.toLowerCase()}${ts}@example.com`, `Owner ${k}`, 'home'), `owner ${k} signed in`);
  await createOrganisation(name(k));
  const tid = (await (await w.fetch('/api/auth/me')).json()).tenants[0].id;
  const s = await api('POST', `/api/sample-data/load?tenant=${tid}`);
  const nex = s.body.ids?.nexora;
  const r = await api('POST', `/api/companies/${nex}/board`, {full_name: marker(k), appointment_date: new Date().toISOString().slice(0, 10)});
  ok(s.status === 200 && [200, 201].includes(r.status), `organisation ${k} with sample data and its own director`);
  if (k === 'A'){
   await w.location.reload(); w.__stale = true; await reloaded();
   ok(await until(() => q('#orgswn')?.textContent === name('A')) && !q('.pvflag'), 'an ordinary owner sees their own organisation in the top bar, no platform view');
   q('#orgswb').click();
   ok(await until(() => qa('#orgswlist [role=option]').length === 1) && !/Read-only view/.test(q('#orgswlist').innerText), 'their menu lists only their own organisation');
   q('#orgsws').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
   ok((await w.fetch('/api/admin/organisations')).status === 404, 'an ordinary owner cannot list organisations');
  }
  ok(await signOut(), `owner ${k} signed out`);
 }

 // ---- platform administrator: no organisation of their own, so nothing loads until one is chosen
 ok(await signIn(`platform-admin${ts}@example.com`, 'Platform Admin', 'home'), 'platform administrator signed in');
 ok(await until(() => /Choose an organisation/.test(text()) && q('#orgswb')), 'selection state shown first, with the switcher in the top bar');
 ok(/Choose an organisation/.test(q('#orgswb').innerText) && !qa('#cosel option').some(o => o.value && o.value !== '__new'), 'no organisation and no company loaded before choosing');
 q('#orgpickgo').click();
 ok(await until(() => q('#orgswp .orgsw-o')), 'menu opens from the selection page');
 ok(K.every(k => qa('#orgswp .orgsw-o .n').some(n => n.textContent === name(k))), 'all three organisations listed');
 ok(q('#orgswb').getAttribute('aria-expanded') === 'true' && d.activeElement === q('#orgsws'), 'search field focused, menu marked expanded');
 const s = q('#orgsws'); s.value = `Test B ${ts}`; s.dispatchEvent(new Event('input', {bubbles: true}));
 ok(qa('#orgswp .orgsw-o').length === 1 && q('#orgswp .orgsw-o .n').textContent === name('B'), 'search narrows the list');
 s.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', bubbles: true}));
 w.__stale = true;
 s.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
 ok(await reloaded(), 'keyboard selection switches without signing in again');
 ok(q('#orgswn').textContent === name('B') && /Platform view · read-only/.test(q('#topbar').innerText), 'top bar shows Tenant B, read-only');
 {
  const r = [...q('#topbar .tright').children].map(e => e.id || e.className);
  ok(r[0] === 'pvflag' && r[1] === 'orgsw' && r.indexOf('tbell') > 1 && r[r.length - 1] === 'tacct', 'top bar order: platform view, organisation, …, bell, account last: ' + r.join(' '));
  ok(/Platform admin/.test(q('#tacctb').textContent) && !q('.tdoc'), 'account shows the platform role; no Documentation button while no address is set');
  q('#tacctb').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', bubbles: true}));
  ok(!q('#tacctm').hidden && q('#tacctb').getAttribute('aria-expanded') === 'true' && d.activeElement === q('#tacctm [role=menuitem]'), 'account menu opens from the keyboard, first item focused');
  ok(!!q('#tacctm [data-p2=logout]') && !!q('#tacctm a[href="#settings"]'), 'account menu offers Settings and Sign out');
  q('#tacctm').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  ok(q('#tacctm').hidden && d.activeElement === q('#tacctb'), 'Escape closes the account menu and returns focus');
  q('meta[name="lot-docs-url"]').content = 'https://docs.example.com/'; w.TN.drawSwitcher();
  ok(q('.tdoc')?.getAttribute('href') === 'https://docs.example.com/' && q('.tdoc').target === '_blank' && q('.tdoc').nextElementSibling?.id === 'tbell', 'Documentation opens the configured address in a new tab, just before the bell');
  ok(!!q('#tbell #bell'), 'the bell survives a redraw of the bar');
 }
 // ---- compliance workspace in platform view: obligations can be opened, never changed
 await pickNexora(); await go('home');
 ok(await until(() => qa('#attn tbody tr .rmb').length > 0, 15000), 'compliance workspace lists obligations in platform view');
 ok(/Platform view · read-only/.test(q('.phead')?.innerText || '') && q('#tcrumb [aria-current]')?.textContent === 'Home', 'page header says read-only; top bar shows where you are');
 let editable = 0, explained = 0;
 for (const b of qa('#attn tbody tr .rmb')){ b.click(); await sleep(20); if (q('.rmenu [data-p3=status]')) editable++; if (/read-only/.test(q('.rmenu .rmn')?.textContent || '')) explained++; b.click(); await sleep(20); }
 ok(editable === 0 && explained > 0, `no status action in any row menu (${explained} explain why)`);
 q('#attn tbody tr td.cat').click();
 ok(await until(() => text().includes('Activity History')), 'an obligation opens in platform view');
 ok(!q('[data-p3=complete]') && !q('[data-p3=status-inline]') && !q('form[data-p3form=upload]') && /read-only/.test(q('.tside').innerText), 'task page: no editing controls, read-only explained');

 // ---- isolation across the three organisations
 const seen = {};
 for (const k of ['B', 'C', 'A']){
  if (k !== 'B') ok(await switchTo(name(k)), `switched to ${k}`);
  ok(q('#orgswn').textContent === name(k), `top bar names organisation ${k}`);
  const t = await directorsText();
  seen[k] = t;
  ok(t.includes(marker(k)), `organisation ${k}: its own director is shown`);
  ok(K.filter(o => o !== k).every(o => !t.includes(marker(o))), `organisation ${k}: no director of another organisation`);
  ok(!qa('#main button').some(b => /Add a director|Add director/.test(b.textContent)), `organisation ${k}: no editing controls in read-only view`);
  await openMenu();
  ok(q('#orgswp .orgsw-o.cur .n')?.textContent === name(k) && q('#orgswp .orgsw-o.cur [aria-label="Current organisation"]'), `current organisation ${k} marked in the menu`);
  q('#orgsws').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  ok(!q('#orgswp') && d.activeElement === q('#orgswb'), 'Escape closes the menu and returns focus');
 }

 // ---- refresh keeps the organisation (checked again by the server)
 w.__stale = true; w.location.reload(); ok(await reloaded(), 'page refreshed');
 ok(q('#orgswn').textContent === name('A') && (await directorsText()).includes(marker('A')), 'refresh keeps organisation A');

 // ---- read-only is enforced by the server, not only hidden in the page
 const cid = qa('#cosel option').find(x => x.textContent.includes('Nexora')).value;
 const wr = await api('POST', `/api/companies/${cid}/board`, {full_name: 'Intruder', appointment_date: new Date().toISOString().slice(0, 10)});
 ok(wr.status === 403 && wr.body.reason === 'platform_view_read_only', 'a write in a viewed organisation is refused by the server');
 ok(!(await directorsText()).includes('Intruder'), 'nothing was changed');

 // ---- the dropdown fits a phone screen
 f.style.width = '390px'; await sleep(300);
 await openMenu();
 const rc = q('#orgswp').getBoundingClientRect();
 ok(rc.left >= 0 && rc.right <= 390 + 1, `menu fits a 390px screen (${Math.round(rc.left)}–${Math.round(rc.right)})`);
 q('#main').dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
 ok(!q('#orgswp'), 'clicking outside closes the menu');
 f.style.width = '1280px'; await sleep(200);

 // ---- an organisation that is no longer available: choose again, nothing loaded silently
 w.localStorage.setItem('lot.tenant', '0'.repeat(32)); w.__stale = true; w.location.reload(); await reloaded();
 ok(await until(() => /no longer available/.test(text()) && /Choose an organisation/.test(q('#orgswb').innerText)), 'unavailable organisation: selection state with an explanation');
 ok(!qa('#cosel option').some(o => o.value && o.value !== '__new'), 'no company of any organisation loaded meanwhile');

 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('FAIL exception ' + e + '\n' + e.stack); log('RESULT: FAILED'); } })();
