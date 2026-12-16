/* End-to-end test of the guided shareholding setup, the redesigned overview and cap table (see run_shares_test.sh). */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('[data-auth=sso]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(250); };
const text = () => q('#main').innerText;
const dlgText = () => q('#dlg').innerText;
const toast = re => until(() => re.test(q('#toast').textContent), 10000);
const btn = (sel, re) => qa(sel).find(b => re.test(b.textContent));
const RAW = /\b[0-9a-f]{32}\b|\{"/;
const type = (el, v, ev = 'input') => { el.value = v; el.dispatchEvent(new Event(ev, {bubbles: true})); };
const field = (k, f) => q(`tr[data-k] [data-ssf=${f}]`) && qa('tr[data-k]')[k].querySelector(`[data-ssf=${f}]`);
const out = (k, f) => qa('tr[data-k]')[k].querySelector(`[data-out=${f}]`).textContent;
const api = async (method, path, body) => { const me = await (await w.fetch('/api/auth/me')).json();
 const r = await w.fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf}, body: body ? JSON.stringify(body) : undefined}); return [r.status, await r.json().catch(() => null)]; };
const iso = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const pick = name => { const cs = q('#cosel'), o = [...cs.options].find(x => x.textContent.includes(name)); cs.value = o.value; cs.dispatchEvent(new Event('change', {bubbles: true})); return o.value; };
const PDF = '%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n';
(async () => { try {
 await boot('home');
 ok(await signIn(`shares${Date.now()}@example.com`, 'Share Founder', 'home'), 'signed in'); await createOrganisation('Share Setup Org');
 let [s, c] = await api('POST', '/api/companies', {company_name: 'Founders Co Private Limited', company_type: 'PRIVATE_LIMITED', incorporation_date: iso(-10)});
 ok(s === 201, 'company created');
 [s] = await api('POST', '/api/companies', {company_name: 'Planning Co Private Limited', company_type: 'PRIVATE_LIMITED'});
 await boot('shareholders'); await until(() => qa('#cosel option').length >= 2);
 const cid = pick('Founders Co'); await sleep(300); await go('shareholders');

 // ---- onboarding
 ok(await until(() => text().includes("Set up your company's shareholding")), 'empty company shows onboarding');
 ok(['Company stage', 'Starting point', 'Who owns what', 'Review'].every(x => text().includes(x)), 'onboarding explains the four steps');
 ok(/Authorised capital/.test(text()) && /Issued capital/.test(text()) && /Paid-up capital/.test(text()), 'capital figures shown separately');
 btn('#main a', /^Set up shareholding$/).click();
 ok(await until(() => w.location.hash === '#shareholders/setup' && q('.ss-steps')), 'wizard opens');
 ok(q('input[data-ssf=stage][value=new]').checked, 'newly incorporated chosen by default (incorporation date known)');
 btn('#main button', /^Continue$/).click();

 // ---- step 2: templates
 ok(await until(() => qa('.ss-tpl').length === 6), 'six templates offered');
 ok(['Solo founder', 'Two co-founders', 'Three co-founders', 'Four co-founders', 'Founder and investor', 'Custom'].every(x => text().includes(x)), 'template names');
 ok(/not legal or financial advice/.test(text()), 'templates labelled as a starting point, not advice');
 ok(/Excel cap table \(.xlsx\) is read/.test(text()) && /not read automatically/.test(text()), 'document option says what is and is not read');
 q('.ss-tpl[data-id=three]').click();

 // ---- step 3: allocation, calculated by the server
 ok(await until(() => qa('tr[data-k]').length === 3 && /Fix before continuing/.test(q('#ss-out').innerText)), 'three rows from the template; missing names flagged');
 ok(q('#ss-next').disabled, 'Review disabled while there are errors');
 ok(out(0, 'shares') === '4,000' && out(1, 'shares') === '3,000' && out(2, 'shares') === '3,000', '40/30/30 of 10,000 = 4,000 / 3,000 / 3,000');
 type(field(0, 'name'), 'Asha Rao'); type(field(1, 'name'), 'Ravi Kumar'); type(field(2, 'name'), 'Meera Iyer');
 ok(await until(() => !q('#ss-next').disabled), 'Review enabled once valid');
 ok(/₹1,00,000|₹100,000/.test(q('#ss-out').innerText), 'issued capital (nominal) 10,000 × ₹10');
 ok(!!q('#ss-out .dn'), 'ownership donut previews the split');
 // rounding
 type(q('[data-ssf=total]'), '1000'); type(field(0, 'percent'), '33.33'); type(field(1, 'percent'), '33.33'); type(field(2, 'percent'), '33.34');
 ok(await until(() => /Rounded to whole shares/.test(q('#ss-out').innerText)), 'rounding is explained, not silent');
 ok(out(0, 'shares') === '333' && out(2, 'shares') === '334', '33.33/33.33/33.34 of 1,000 → 333 / 333 / 334');
 ok(/33\.33% of 1,000 shares is 333\.3 shares/.test(q('#ss-out').innerText), 'explanation names the exact figure');
 btn('#ss-out button', /Use 10,000 shares instead/).click();
 ok(await until(() => !/Rounded to whole shares/.test(q('#ss-out').innerText) && out(0, 'shares') === '3,333'), 'suggested total makes the split exact');
 // too much
 type(field(0, 'percent'), '50');
 ok(await until(() => /add up to 116\.67%/.test(q('#ss-out').innerText) && q('#ss-next').disabled), 'over 100% refused');
 type(field(0, 'percent'), '33.33');
 await until(() => !q('#ss-next').disabled);
 // share numbers mode keeps the split
 btn('#main .seg button', /Share numbers/).click();
 ok(await until(() => field(0, 'shares')?.value === '3333' && field(2, 'shares')?.value === '3334'), 'switching to share numbers keeps the exact split');
 ok(await until(() => out(0, 'percent') === '33.33%'), 'percentages worked out from share numbers');
 btn('#main .seg button', /Percentages/).click();
 await until(() => field(0, 'percent'));
 // add and remove a row
 btn('#main button', /\+ Add shareholder/).click();
 ok(await until(() => qa('tr[data-k]').length === 4 && /Enter the shareholder/.test(q('#ss-out').innerText)), 'row added');
 qa('tr[data-k]')[3].querySelector('[data-ss=del]').click();
 ok(await until(() => qa('tr[data-k]').length === 3 && !q('#ss-next').disabled), 'row removed');
 q('#ss-next').click();

 // ---- step 4: review and record
 ok(await until(() => /What will be recorded/.test(text())), 'review step');
 ok(/one initial allotment/.test(text()) && /3,333/.test(text()) && /3,334/.test(text()) && /10,000/.test(text()), 'review shows the transaction and the exact shares');
 ok(/Paid-up capital/.test(text()) && /does not change it/.test(text()), 'paid-up capital kept separate');
 ok(!RAW.test(text()), 'review shows no internal identifiers');
 let [, tx] = await api('GET', `/api/companies/${cid}/share-transactions`);
 ok(tx.transactions.length === 0, 'nothing recorded before confirmation');
 const fm = q('form[data-ssform=commit]');
 fm.querySelector('[name=confirm]').checked = true; fm.requestSubmit();
 ok(await toast(/Shareholding recorded as SH-001/), 'recorded: ' + q('#toast').textContent);
 ok(await until(() => w.location.hash === '#shareholders/overview' && /Current ownership/.test(text())), 'overview after setup');
 ok(!!q('#main .dn') && /10,000[\s\S]*shares issued/.test(text()) && /100\.00%[\s\S]*held by founders/.test(text()), 'overview: donut and summary cards');
 ok(/Recent activity/.test(text()) && /SH-001/.test(text()), 'recent activity lists SH-001');
 [, tx] = await api('GET', `/api/companies/${cid}/share-transactions`);
 ok(tx.transactions.length === 1 && tx.transactions[0].type === 'initial_allotment' && tx.transactions[0].status === 'effective', 'one effective initial allotment');
 let [, ct] = await api('GET', `/api/companies/${cid}/cap-table`);
 ok(JSON.stringify(ct.rows.map(r => r.shares).sort()) === '[3333,3333,3334]', 'cap table 3,333 / 3,333 / 3,334');

 // ---- cap table improvements
 await go('shareholders/cap-table');
 ok(await until(() => text().includes('Cap table today') && q('#main .dn')), 'cap table with donut');
 ok(['Status', 'Nominal value'].every(h => qa('#main th').some(th => th.textContent === h)), 'status and nominal columns');
 ok(/₹33,330|₹33,340/.test(text()), 'nominal value per shareholder');
 type(q('[data-ctf=ctq]'), 'meera');
 ok(await until(() => /showing 1 of 3/.test(text()) && /Meera Iyer/.test(qa('#main table')[0].innerText) && !/Asha Rao/.test(qa('#main table')[0].innerText)), 'search filters the table');
 type(q('[data-ctf=ctq]'), '');
 ok(await until(() => !/showing/.test(text())), 'search cleared');
 ok(!!btn('#main a', /Compare two dates/), 'historical comparison link');

 // ---- setup again is refused; actions go through transactions
 await go('shareholders/setup');
 ok(await until(() => /already recorded/.test(text())), 'setup explains the shareholding is already recorded');
 ok(q('input[data-ssf=stage][value=new]').disabled && q('input[data-ssf=stage][value=existing]').disabled, 'a second initial setup cannot be started');
 await go('shareholders/overview');
 await until(() => btn('#main button', /\+ Record Transaction/));
 btn('#main button', /\+ Record Transaction/).click();
 ok(await until(() => /What would you like to do\?/.test(dlgText())), 'transaction chooser');
 q('#dlg .ct-type[data-t=transfer]').click();
 let tf = await until(() => q('#dlg form[data-ctform=tx]'));
 const opt = n => [...tf.querySelector('[name=from]').options].find(o => o.text.includes(n)).value;
 type(tf.querySelector('[name=from]'), opt('Asha'), 'change'); type(tf.querySelector('[name=to]'), opt('Ravi'), 'change'); type(tf.querySelector('[name=quantity]'), '1000');
 tf.requestSubmit();
 ok(await until(() => /Before and after/.test(q('#dlg .ct-pv')?.innerText || '')), 'transfer preview');
 ok(/4,333/.test(q('#dlg .ct-pv').innerText) && /2,333/.test(q('#dlg .ct-pv').innerText), 'preview: 2,333 and 4,333 after the transfer');
 type(tf.querySelector('[name=quantity]'), '1001');
 ok(await until(() => /preview again/.test(q('#dlg .ct-pv').innerText) && /Preview the change/.test(tf.querySelector('button.pri').textContent)), 'changing the form asks for a new preview');
 q('#dlg [data-close]').click();
 [, tx] = await api('GET', `/api/companies/${cid}/share-transactions`);
 ok(tx.transactions.length === 1, 'previews record nothing');

 // ---- planning: a proposal never changes ownership
 pick('Planning Co'); await sleep(300); await go('shareholders');
 ok(await until(() => text().includes("Set up your company's shareholding")), 'planning company onboarding');
 await go('shareholders/setup');
 await until(() => q('input[data-ssf=stage]'));
 ok(q('input[data-ssf=stage][value=planning]').checked && q('input[data-ssf=stage][value=new]').disabled, 'without an incorporation date only planning is possible');
 btn('#main button', /^Continue$/).click();
 await until(() => qa('.ss-tpl').length);
 // a PDF is kept but not read
 const up = q('form[data-ssform=doc] input[type=file]');
 const dt = new w.DataTransfer(); dt.items.add(new w.File([PDF], 'moa.pdf', {type: 'application/pdf'})); up.files = dt.files;
 q('form[data-ssform=doc]').requestSubmit();
 ok(await until(() => /can't be read automatically/.test(text())), 'PDF: honest "can\'t be read automatically" message');
 q('.ss-tpl[data-id=investor]').click();
 await until(() => qa('tr[data-k]').length === 2);
 type(field(0, 'name'), 'Kabir Shah'); type(field(1, 'name'), 'Seed Fund LLP');
 ok(await until(() => out(0, 'shares') === '7,000' && out(1, 'shares') === '3,000'), 'founder and investor 70/30');
 ok(qa('tr[data-k]')[1].querySelector('[data-ssf=category]').value === 'investor', 'investor row categorised as investor');
 ok(!q('#ss-next'), 'planning has no record step');
 btn('#main button', /Save as proposal/).click();
 const pf = await until(() => q('#dlg form[data-ssform=plan]'));
 pf.querySelector('[name=name]').value = 'Seed round split'; pf.requestSubmit();
 ok(await toast(/Seed round split.*Ownership is unchanged/), 'proposal saved: ' + q('#toast').textContent);
 const pid = (await api('GET', `/api/companies/${q('#cosel').value}/shareholders/plans`))[1].plans[0];
 ok(pid?.status === 'proposed', 'stored as proposed');
 [, ct] = await api('GET', `/api/companies/${q('#cosel').value}/cap-table`);
 ok(ct.rows.length === 0, 'proposal does not change the cap table');
 await go('shareholders/overview');
 ok(await until(() => /Continue a proposal \(1\)/.test(text())), 'overview offers to continue the proposal');

 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('FAIL exception ' + e.message + '\n' + e.stack); log('RESULT: FAILED'); } })();
