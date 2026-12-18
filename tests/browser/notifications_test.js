/* End-to-end test of the Notification Centre through the real UI and server (see run_notifications_test.sh).
   One user, two organisations with sample data (the sample loader runs the reminder job, so real notifications exist). */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const go = async h => { w.location.hash = h; await sleep(300); };
const text = () => q('#main').innerText;
const api = async (method, path, body) => {
 const me = await (await w.fetch('/api/auth/me')).json();
 const r = await w.fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf}, body: body ? JSON.stringify(body) : undefined});
 return [r.status, await r.json().catch(() => null)];
};
const rows = () => qa('.nc-item');
const unreadApi = async () => (await api('GET', '/api/notifications?limit=1'))[1].unread;   // the bell count: every organisation
const orgUnread = async o => (await api('GET', '/api/notifications?limit=1'))[1].organisations.find(x => x.id === o).unread;
const tab = async k => { q(`[data-p3=nc-tab][data-k=${k}]`).click(); await until(() => q(`[data-p3=nc-tab][data-k=${k}].on`) && !q('.nc[aria-busy=true]')); await sleep(150); };
const reloadApp = async () => { w.__stale = true; w.location.reload(); w = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a') && fw; }, 15000) || f.contentWindow; d = w.document; await sleep(300); };

(async () => { try {
 f.src = 'index.html';
 await until(() => f.contentWindow.document.querySelector('#nav a, [data-auth=sso]'));
 ok(await signIn(`nc${Date.now()}@example.com`, 'Centre Test', 'home'), 'signed in');
 await createOrganisation('Alpha Org');
 const alpha = w.P2.tid;
 let [s1] = await api('POST', `/api/sample-data/load?tenant=${alpha}`, {});
 ok(s1 === 200, 'sample data loaded in the first organisation');
 const [s2, t2] = await api('POST', '/api/tenants', {name: 'Beta Org'});
 const beta = t2?.id || t2?.tenant?.id;
 ok(s2 === 201 && beta, 'second organisation created');
 [s1] = await api('POST', `/api/sample-data/load?tenant=${beta}`, {});
 ok(s1 === 200, 'sample data loaded in the second organisation');
 await reloadApp();

 // ---- header, tabs, organisation filter
 const before = await unreadApi();
 await go('notifications');
 ok(await until(() => rows().length), 'notification centre lists notifications');
 ok(q('#main h1').textContent === 'Notifications' && text().includes('Important updates and reminders from your companies, all in one place.'), 'heading and supporting text');
 ok(!!q('[data-p3=readall]') && /Mark all as read/.test(q('[data-p3=readall]').textContent), 'mark all as read offered');
 ok(!!q('[data-p3=nc-prefs]') && /Notification settings/.test(q('[data-p3=nc-prefs]').textContent), 'notification settings offered');
 const tabs = qa('[data-p3=nc-tab]').map(b => b.dataset.k);
 ok(tabs.join() === 'all,unread,compliance,company', 'tabs are All, Unread, Compliance, Company updates (no Account tab without account notifications): ' + tabs);
 const sel = q('select[data-ncf=org]');
 ok(sel && sel.options[0].textContent === 'All organisations' && sel.options.length === 3 && [...sel.options].some(o => o.textContent.startsWith('Alpha Org')) && [...sel.options].some(o => o.textContent.startsWith('Beta Org')), 'organisation filter lists only my organisations');
 ok(rows().some(r => /Alpha Org/.test(r.innerText)) && rows().some(r => /Beta Org/.test(r.innerText)), 'rows name their organisation (multi-organisation user)');
 ok(qa('.nc-group').length >= 1 && qa('.nc-group').every(h => ['Today', 'Yesterday', 'Earlier this week', 'Earlier'].includes(h.textContent)), 'grouped by date');
 ok(rows().every(r => r.querySelector('.nc-label') && r.querySelector('.nc-title') && r.querySelector('.nc-acts .btn')), 'each row has a label, a title and one action');
 ok(rows().every(r => !/^(Overdue|Still overdue|Due (today|in))/.test(r.querySelector('.nc-title').textContent)), 'titles are plain (no frozen "Due in N days" prefixes)');
 ok(rows().some(r => /Overdue by \d+ day|Due .* · In \d+ day|Due today/.test(r.innerText)), 'deadline rows show live due information');
 ok(rows().filter(r => r.querySelector('.nc-acts .btn').textContent === 'View obligation').every(r => /^#task\//.test(r.querySelector('.nc-acts .btn').getAttribute('href'))), 'obligation rows link to the obligation');
 const u0 = rows().find(r => r.classList.contains('unread'));
 ok(u0 && getComputedStyle(u0.querySelector('.nc-dot')).backgroundColor !== 'rgba(0, 0, 0, 0)' && getComputedStyle(u0).backgroundColor !== getComputedStyle(q('.card.nc')).backgroundColor, 'unread rows have a dot and a tint, not just bold text');
 await sleep(500);
 ok(await unreadApi() === before && before > 0, 'viewing the list does not mark anything read (' + before + ' unread)');

 // ---- paging: no gaps, no repeats
 if (q('[data-p3=nc-more]')){
  const n1 = rows().length; q('[data-p3=nc-more]').click();
  ok(await until(() => rows().length > n1), 'older notifications load');
  const ids = rows().map(r => r.dataset.id);
  ok(new Set(ids).size === ids.length, 'no notification repeats across pages');
 } else ok(true, 'single page (no paging needed)');

 // ---- categories
 await tab('compliance');
 ok(rows().length && rows().every(r => !/Company update/.test(r.querySelector('.nc-label').textContent)), 'compliance tab shows compliance notifications');
 await tab('company');
 ok(rows().length || /Nothing to show here right now\./.test(text()), 'company updates tab (or its empty state)');
 await tab('unread');
 ok(rows().length && rows().every(r => r.classList.contains('unread')), 'unread tab shows only unread');

 // ---- mark read / unread from the row menu
 await tab('all');
 const r0 = rows().find(r => r.classList.contains('unread')), id0 = r0.dataset.id, n0 = await unreadApi();
 r0.querySelector('details').open = true; r0.querySelector('[data-p3=nc-read]').click();
 ok(await until(() => q(`.nc-item[data-id="${id0}"]`) && !q(`.nc-item[data-id="${id0}"]`).classList.contains('unread')), 'mark as read');
 ok(await unreadApi() === n0 - 1, 'unread count drops by one');
 const r1 = q(`.nc-item[data-id="${id0}"]`); r1.querySelector('details').open = true; r1.querySelector('[data-p3=nc-unread]').click();
 ok(await until(() => q(`.nc-item[data-id="${id0}"].unread`)), 'mark as unread');
 ok(await unreadApi() === n0, 'unread count restored');

 // ---- organisation filter and filtered mark-all
 const ua = await orgUnread(alpha), ub = await orgUnread(beta);
 ok(ua > 0 && ub > 0, `both organisations have unread notifications (${ua}, ${ub})`);
 q('select[data-ncf=org]').value = beta; q('select[data-ncf=org]').dispatchEvent(new w.Event('change', {bubbles: true}));
 ok(await until(() => rows().length && rows().every(r => /Beta Org/.test(r.innerText))), 'organisation filter shows only that organisation');
 q('[data-p3=readall]').click();
 ok(await until(() => !q('[data-p3=readall]')), 'mark all as read (filtered) completes');
 ok(await orgUnread(beta) === 0 && await orgUnread(alpha) === ua && await unreadApi() === ua, 'mark all as read only touched the filtered organisation');

 // ---- security: unknown organisation and category are refused
 let [st] = await api('GET', '/api/notifications?org=00000000000000000000000000000000');
 ok(st === 422, 'unknown organisation filter refused (' + st + ')');
 [st] = await api('GET', '/api/notifications?category=account');
 ok(st === 422, 'unsupported category refused (' + st + ')');
 [st] = await api('POST', '/api/notifications/read', {org: '00000000000000000000000000000000'});
 ok(st === 422, 'mark-all with a foreign organisation refused (' + st + ')');
 [st] = await api('POST', '/api/notifications/unread', {ids: []});
 ok(st === 422, 'mark unread needs ids (' + st + ')');

 // ---- opening a notification from another organisation switches organisation and lands on it
 q('select[data-ncf=org]').value = alpha; q('select[data-ncf=org]').dispatchEvent(new w.Event('change', {bubbles: true}));
 await until(() => rows().length && rows().every(r => /Alpha Org/.test(r.innerText)));
 const cur = w.P2.tid, other = cur === alpha ? null : alpha;
 const target = rows().find(r => r.classList.contains('unread') && /^#task\//.test(r.querySelector('.nc-acts .btn').getAttribute('href')));
 const tid0 = target.dataset.id, href = target.querySelector('.nc-acts .btn').getAttribute('href');
 if (other){ w.__stale = true; }
 target.querySelector('.nc-acts .btn').click();
 if (other){ w = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a') && fw; }, 15000) || f.contentWindow; d = w.document; }
 ok(await until(() => w.location.hash === href && q('.tdet, #main h1')), 'opening goes to the obligation: ' + w.location.hash);
 ok(w.P2.tid === alpha, 'the obligation opens in its own organisation');
 const [, after] = await api('GET', `/api/notifications?limit=100&org=${alpha}`);
 ok(after.items.find(n => n.id === tid0)?.read_at, 'opening marks it read');

 // ---- settings link uses the existing preferences
 await go('notifications'); await until(() => q('[data-p3=nc-prefs]'));
 q('[data-p3=nc-prefs]').click();
 ok(await until(() => w.location.hash === '#settings' && q('#notif-settings form[data-p3form=prefs]')), 'notification settings opens the existing preferences');

 // ---- mark everything read: empty states
 await go('notifications'); await until(() => q('[data-p3=readall]') || rows().length);
 q('select[data-ncf=org]').value = ''; q('select[data-ncf=org]').dispatchEvent(new w.Event('change', {bubbles: true})); await sleep(400);
 if (q('[data-p3=readall]')){ q('[data-p3=readall]').click(); await until(() => !q('[data-p3=readall]')); }
 ok(await unreadApi() === 0, 'everything read');
 ok(await until(() => !q('#topbar #bell .n')), 'bell count cleared');
 ok(rows().length > 0, 'history is kept after reading');
 await tab('unread');
 ok(/You're up to date\./.test(text()), 'unread empty state');
 await tab('all');
 ok(/No unread notifications/.test(text()), 'summary says nothing unread');

 // ---- mobile width
 f.style.width = '390px'; await sleep(400);
 ok(d.documentElement.scrollWidth <= 392, 'no horizontal scroll at 390px (' + d.documentElement.scrollWidth + ')');
 f.style.width = '1280px';
} catch (e) { ok(false, 'exception: ' + (e.stack || e)); }
 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
})();
