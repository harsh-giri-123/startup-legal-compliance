/* End-to-end test of Founder Ownership Setup through the real UI and server (see run_founders_test.sh).
   ?stop=<point> stops at a named point and leaves the page as it is (used to take screenshots). */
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
const toast = re => until(() => re.test(q('#toast').textContent), 10000);
const btn = (sel, re) => qa(sel).find(b => re.test(b.textContent));
const STOP = new URLSearchParams(location.search).get('stop');
class Stop extends Error {}
const stopAt = p => { if (STOP === p){ log('STOPPED at ' + p); throw new Stop(); } };
const type = (el, v) => { el.value = v; el.dispatchEvent(new w.Event('input', {bubbles: true})); };
const row = name => qa('.fo-r[data-k]').find(r => r.querySelector('input[name=full_name]').value === name);
const pctOf = name => row(name).querySelector('input[name=ownership_percentage]');
const api = async (method, path, body) => {
 const me = await (await w.fetch('/api/auth/me')).json();
 const r = await w.fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf}, body: body ? JSON.stringify(body) : undefined});
 return [r.status, await r.json().catch(() => null)];
};
const iso = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);

(async () => { try {
 f.src = 'index.html';
 await until(() => f.contentWindow.document.querySelector('#nav a, [data-auth=sso]'));
 ok(await signIn(`fo${Date.now()}@example.com`, 'Founder Test', 'home'), 'signed in');
 await createOrganisation('Founder Org');
 const INC = iso(-15);
 const [s0, co] = await api('POST', '/api/companies', {company_name: 'Nexora Technologies Private Limited', company_type: 'PRIVATE_LIMITED', incorporation_date: INC,
  authorised_share_capital: 1000000});
 ok(s0 === 201, 'company created (' + s0 + ')');
 const cid = co.company.id, B = `/api/companies/${cid}`;
 w.location.reload(); await sleep(300);
 w = f.contentWindow; await until(() => (d = w.document) && w.document.querySelector('#cosel option'));
 d = w.document;
 const cs = q('#cosel'); cs.value = cid; cs.dispatchEvent(new w.Event('change', {bubbles: true})); await sleep(400);

 // ---- entry point
 await go('shareholders');
 ok(await until(() => text().includes("Set up your company's ownership")), 'empty register shows the founder-first entry point');
 ok(text().includes('Start by adding your founders and deciding how ownership will be divided. You can configure the share details later.'), 'entry description');
 ok(!!btn('#main a', /Set Up Founder Ownership/) && !!btn('#main button', /I Already Have Shareholding Records/), 'both primary actions offered');
 ok(!/face value|Face value/.test(text().split('Share capital')[0]), 'no technical share information asked up front');
 stopAt('entry');
 btn('#main button', /I Already Have Shareholding Records/).click();
 ok(await until(() => text().includes('Start the share ledger') && btn('#main button', /Record initial shareholding/)), 'existing initial-shareholding workflow is kept');
 btn('#main button', /Back to founder ownership setup/).click();
 ok(await until(() => btn('#main a', /Set Up Founder Ownership/)), 'back to the founder-first entry point');

 // ---- step 1: founders
 btn('#main a', /Set Up Founder Ownership/).click();
 ok(await until(() => text().includes('Who are the founders of your company?') && q('[aria-current=step]')?.textContent === 'Founders'), 'step 1 opens on a dedicated page with progress');
 ok(text().includes('Add the people who started or are starting this business.'), 'step 1 description');
 ok(!/PAN|Aadhaar|DIN/.test(text()), 'no PAN, Aadhaar or DIN requested');
 let first = q('[data-fo-step="1"] .fo-f');
 type(first.querySelector('[name=full_name]'), 'Harsh Giri');
 first.querySelector('[name=founder_role]').value = 'ceo'; first.querySelector('[name=founder_role]').dispatchEvent(new w.Event('input', {bubbles: true}));
 for (const [n, r] of [['Founder B', 'cto'], ['Founder C', 'coo']]){
  btn('#main button', /Add another founder/).click(); await sleep(100);
  const li = qa('.fo-f').at(-1);
  type(li.querySelector('[name=full_name]'), n); const sel = li.querySelector('[name=founder_role]'); sel.value = r; sel.dispatchEvent(new w.Event('input', {bubbles: true}));
 }
 ok(qa('.fo-f').length === 3, 'three founders added');
 qa('.fo-f')[1].querySelector('[data-fo=up]').click(); await sleep(100);
 ok(qa('.fo-f [name=full_name]').map(i => i.value).join('|') === 'Founder B|Harsh Giri|Founder C', 'founders reordered');
 qa('.fo-f')[0].querySelector('[data-fo=down]').click(); await sleep(100);
 qa('.fo-f')[2].querySelector('[data-fo=rm]').click(); await sleep(100);
 ok(qa('.fo-f').length === 2 && /Removed Founder C/.test(text()), 'founder removed with a notice');
 btn('#main button', /^Undo$/).click(); await sleep(100);
 ok(qa('.fo-f [name=full_name]').map(i => i.value).join('|') === 'Harsh Giri|Founder B|Founder C', 'removal undone, order kept');
 type(qa('.fo-f')[2].querySelector('[name=full_name]'), '');
 btn('#main button', /^Continue$/).click(); await sleep(200);
 ok(/Enter the founder's full name/.test(text()) && q('[aria-current=step]').textContent === 'Founders', 'a founder without a name is stopped inline');
 type(qa('.fo-f')[2].querySelector('[name=full_name]'), 'Founder C');
 stopAt('step1');
 btn('#main button', /^Continue$/).click();

 // ---- step 2: templates
 ok(await until(() => text().includes('How would you like to divide ownership?')), 'step 2: templates');
 const tpls = qa('.fo-tpl').map(t => t.querySelector('b').textContent);
 ok(tpls.join('|') === 'Solo founder|Two co-founders|Three co-founders|Four co-founders|Custom', 'templates A–E offered: ' + tpls.join(', '));
 ok(/Fits your 3 founders/.test(btn('.fo-tpl', /Three co-founders/).textContent), 'matching template highlighted');
 ok(/illustrative starting points, not legal or financial advice/.test(text()), 'templates labelled as illustrative');
 btn('.fo-tpl', /Four co-founders/).click(); await sleep(100);
 ok(/1 founder row was added/.test(text()), 'a four-founder template adds a row to fill in');
 btn('.fo-tpl', /Three co-founders/).click(); await sleep(100);
 ok(/Three co-founders applied: Harsh Giri 40%, Founder B 30%, Founder C 30%, Founder 4 0%/.test(text()), 'three-founder template applied to the founders entered');
 stopAt('step2');
 btn('#main button', /^Continue$/).click();

 // ---- step 3: allocation
 ok(await until(() => q('[data-fo-step="3"] .fo-donut')), 'step 3: allocation with live chart');
 ok(qa('.fo-r[data-k]').length === 4, 'four rows (template-added row kept for review)');
 qa('.fo-r[data-k]')[3].querySelector('[data-fo=rm]').click(); await sleep(150);
 ok(['Harsh Giri', 'Founder B', 'Founder C'].map(n => pctOf(n).value).join('/') === '40/30/30', 'template values populated: 40/30/30');
 ok(q('[data-live=total]').textContent === '100%' && /Fully allocated/.test(q('[data-live=state]').textContent), 'total 100%, fully allocated');
 type(pctOf('Harsh Giri'), '50');
 ok(/Over by 10%/.test(q('[data-live=state]').textContent) && q('[data-fo-step="3"] [data-fo=next]').disabled, 'over 100% is flagged at once and blocks continuing');
 ok(/Harsh Giri 50%/.test(q('.fo-donut').getAttribute('aria-label')), 'chart updated immediately');
 type(pctOf('Founder C'), '20');
 ok(/Fully allocated/.test(q('[data-live=state]').textContent) && !q('[data-fo=next]').disabled, '50/30/20 fully allocated');
 type(pctOf('Founder B'), '30.555');
 ok(/at most two decimals/.test(row('Founder B').innerText), 'invalid percentage flagged inline');
 type(pctOf('Founder B'), '30');
 const range = row('Founder C').querySelector('[data-fo=range]'); range.value = '60'; range.dispatchEvent(new w.Event('input', {bubbles: true}));
 ok(pctOf('Founder C').value === '20', 'slider stops at the remaining ownership (cannot exceed 100%)');
 row('Founder C').querySelector('[data-fo=rm]').click(); await sleep(150);
 ok(/Their 20% is now unallocated; nobody else's share was changed/.test(text()) && pctOf('Harsh Giri').value === '50' && pctOf('Founder B').value === '30', 'removing a founder does not redistribute silently');
 await until(() => q('[data-live=total]')?.textContent);
 ok(q('[data-live=total]').textContent === '80%' && /20% not allocated yet/.test(q('[data-live=state]').textContent), 'unallocated ownership shown clearly');
 btn('#main button', /^Undo$/).click(); await sleep(150);
 type(pctOf('Founder C'), '0');
 row('Harsh Giri').querySelector('[data-fo=inc]').click();
 ok(/Distribute remaining 20% equally/.test(q('[data-live=equal]').textContent), 'distribute action names the remainder');
 q('[data-live=equal]').click(); await sleep(150);
 ok(['Harsh Giri', 'Founder B', 'Founder C'].map(n => pctOf(n).value).join('/') === '50/40/10', 'remaining 20% split equally between the ticked founders: ' + ['Harsh Giri', 'Founder B', 'Founder C'].map(n => pctOf(n).value).join('/'));
 ok(qa('.fo-legend li').length === 3 && getComputedStyle(row('Harsh Giri').querySelector('.fo-sw')).backgroundColor === getComputedStyle(qa('.fo-legend .fo-sw')[0]).backgroundColor, 'same colour per founder in the table and the chart');
 stopAt('step3');
 btn('#main button', /Save and exit/).click();
 ok(await toast(/Draft saved/), 'draft saved and exited');

 // ---- overview card and draft reopen
 ok(await until(() => w.location.hash === '#shareholders' && /Founder ownership \(draft\)/.test(text())), 'overview shows the draft');
 ok(q('[data-foa=convert]').disabled && /Save your proposed founder ownership first/.test(text()), 'conversion not offered for a draft');
 let [, ct] = await api('GET', `${B}/cap-table`); ok(ct.rows.length === 0, 'cap table unchanged by a draft');
 btn('#main a', /Continue setup/).click();
 ok(await until(() => q('[data-fo-step="3"]') && pctOf('Founder B')?.value === '40'), 'draft reopened at the allocation step with its values');

 // ---- mobile
 f.style.width = '390px'; await sleep(400);
 ok(d.documentElement.scrollWidth <= 392, 'allocation step fits a phone screen (' + d.documentElement.scrollWidth + 'px)');
 const dn = q('.fo-donut').getBoundingClientRect(); ok(dn.width >= 150 && dn.top < qa('.fo-r[data-k]')[0].getBoundingClientRect().top, 'chart shown above the founders on mobile');
 stopAt('mobile');
 f.style.width = '1280px'; await sleep(300);

 // ---- step 4: summary and save
 btn('#main button', /Review summary/).click();
 ok(await until(() => text().includes('Ownership summary')), 'step 4: summary');
 const sum = text();
 ok(/PROPOSED FOUNDER OWNERSHIP/i.test(sum) && sum.includes('Nexora Technologies Private Limited') && /Total allocated ownership\s*100%/.test(sum) && /Date created/.test(sum), 'summary shows label, company, total and date');
 ok(['Harsh Giri', 'Founder B', 'Founder C'].every(n => sum.includes(n)) && /CEO/.test(sum) && /not issued shares/.test(sum), 'founder directory and plan disclaimer');
 ok(!!btn('#main button', /Go back and edit/), 'go back and edit offered');
 stopAt('summary');
 btn('#main button', /Save Proposed Ownership/).click();
 ok(await toast(/Proposed founder ownership saved/), 'proposal saved');
 ok(await until(() => /Founder ownership plan/.test(text()) && /Proposed/.test(text()) && /3\s*Allocated\s*100%/.test(text())), 'overview: founders, distribution, status');
 ok(/Last updated/.test(text()) && !q('[data-foa=convert]').disabled, 'last updated shown; conversion offered (company incorporated)');
 [, ct] = await api('GET', `${B}/cap-table`); ok(ct.rows.length === 0, 'cap table still empty: a proposal is not shareholding');
 let [, sh] = await api('GET', `${B}/shareholders`); ok(!sh.started && sh.transactions.length === 0, 'no share transaction recorded');
 stopAt('overview');

 // ---- conversion
 q('[data-foa=convert]').click();
 ok(await until(() => text().includes('Convert to shareholding') && q('[data-fo-pv] table')), 'conversion page with a server preview');
 const fm = q('form[data-foform=convert]');
 ok(fm.allotment_date.value === INC && fm.face_value.value === '10' && fm.total_shares.value === '10000', 'asks for date, face value and total shares (defaults shown)');
 const cells = () => qa('[data-fo-pv] tbody tr').map(r => r.innerText.replace(/\s+/g, ' '));
 const shv = () => qa('[data-fo-sh]').map(i => i.value).join('/');
 ok(shv() === '5000/4000/1000' && /Harsh Giri.*50%.*50%.*₹50,000/.test(cells()[0]), 'shares calculated from the proposal: ' + shv());
 type(fm.total_shares, '7'); await until(() => /can't match the proposal exactly/.test(text()));
 ok(/can't match the proposal exactly/.test(text()), 'rounding difference explained');
 type(fm.total_shares, '10000'); await until(() => shv() === '5000/4000/1000' && !/can't match/.test(text()));
 const shIn = q('[data-fo-sh]'); shIn.focus(); type(shIn, '4999'); await until(() => /of 10,000/.test(text()));
 ok(/of 10,000/.test(text()) && /add up to 9,999/.test(text()) && q('[data-fo-sh]') === d.activeElement, 'a correction that breaks the total is shown; editing continues');
 type(q('[data-fo-sh]'), '5000'); await sleep(600);
 stopAt('convert');
 fm.requestSubmit(); await sleep(200);
 ok(/Tick the confirmation/.test(text()), 'explicit confirmation required');
 [, ct] = await api('GET', `${B}/cap-table`); ok(ct.rows.length === 0, 'nothing recorded before confirmation');
 fm.confirm.checked = true; fm.requestSubmit();
 ok(await toast(/Initial shareholding recorded as SH-001/), 'converted: ' + q('#toast').textContent);
 ok(await until(() => w.location.hash === '#shareholders/cap-table' && /Harsh Giri/.test(text()) && /50\.00%/.test(text())), 'cap table shows the new shareholding');
 [, ct] = await api('GET', `${B}/cap-table`);
 ok(JSON.stringify(ct.rows.map(r => [r.name, r.shares]).sort()) === JSON.stringify([['Founder B', 4000], ['Founder C', 1000], ['Harsh Giri', 5000]]), 'ledger holdings 5000/4000/1000');
 await go('shareholders/overview');
 ok(await until(() => /Converted to shareholding/.test(text()) && q('#main a[href^="#share-tx/"]')), 'proposal kept on the overview, linked to SH-001');
 await go('founder-setup');
 ok(await until(() => /Converted to shareholding on/.test(text()) && !q('[data-fo=propose]')), 'converted proposal is read-only');
 const [s9] = await api('PUT', `${B}/founder-ownership`, {status: 'proposed', founders: [{full_name: 'X', ownership_percentage: 100}]});
 ok(s9 === 422, 'converted proposal cannot be changed (' + s9 + ')');
 stopAt('done');
} catch (e) { if (!(e instanceof Stop)) ok(false, 'exception: ' + e.message + '\n' + e.stack); }
log(STOP ? 'STOPPED' : fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
})();
