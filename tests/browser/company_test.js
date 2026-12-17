/* End-to-end test of the Company Overview (founder-first) through the real UI and server (see run_company_test.sh). */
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
const dlgText = () => q('#dlg').innerText;
const toast = re => until(() => re.test(q('#toast').textContent), 10000);
const btn = (sel, re) => qa(sel).find(b => re.test(b.textContent));
const api = async (method, path, body) => {
 const me = await (await w.fetch('/api/auth/me')).json();
 const r = await w.fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf}, body: body ? JSON.stringify(body) : undefined});
 return [r.status, await r.json().catch(() => null)];
};
const iso = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const pick = async name => { const s = q('#cosel'); s.value = [...s.options].find(o => o.textContent.includes(name)).value; s.dispatchEvent(new w.Event('change', {bubbles: true})); await sleep(500); };
const status = () => q('.cov-status b')?.textContent || '';

(async () => { try {
 f.src = 'index.html';
 await until(() => f.contentWindow.document.querySelector('#nav a, [data-auth=sso]'));
 ok(await signIn(`co${Date.now()}@example.com`, 'Overview Test', 'home'), 'signed in');
 await createOrganisation('Overview Org');
 const [s1] = await api('POST', `/api/sample-data/load?tenant=${w.P2.tid}`, {});
 ok(s1 === 200 || s1 === 201, 'sample data loaded (' + s1 + ')');
 const [s0, co] = await api('POST', '/api/companies', {company_name: 'Fresh Co Private Limited', company_type: 'PRIVATE_LIMITED', incorporation_date: iso(-30),
  directors: [{full_name: 'Asha Rao', din: '99100001', appointment_date: iso(-30), is_resident_director: true}]});
 ok(s0 === 201, 'own company created');
 const fresh = co.company.id;
 w.location.reload(); await sleep(300);
 w = f.contentWindow; await until(() => (d = w.document) && w.document.querySelector('#cosel option'));
 d = w.document;

 // ---- header, identity, status (Alpha: sample with missing figures)
 await pick('Alpha'); await go('company');
 ok(await until(() => q('.cov-id')), 'overview renders');
 ok(q('#main h1').textContent === 'Company Overview' && text().includes('Your company details and the information we use to manage compliance.'), 'heading and supporting text');
 ok(!/Company profile/.test(text()), 'old heading gone');
 ok(['Company type', 'Incorporated', 'Industry', 'Registered office', 'Financial year ends'].every(l => qa('.cov-f span').some(s => s.textContent === l)), 'identity card fields');
 ok(!qa('.cov-f span').some(s => /CIN|Paid-up|Authorised/.test(s.textContent)), 'CIN and capital not on the main card');
 ok(/Information required/.test(status()), 'status is derived from missing information: ' + status());
 ok(!!btn('#main button', /Edit company details/), 'edit company details offered');
 ok(qa('#main [data-p2=co-archive]').every(b => q('#covmore').contains(b)), 'no prominent remove action');
 ok(qa('.cov-rows li').length === 5 && ['Company details', 'Directors and shareholders', 'Financial information', 'Questions about your company', 'Company documents'].every(t => text().includes(t)), 'company setup rows');

 // ---- guided financial information: only the figures the assessment is missing
 const need = q('.cov-need .sm.mute')?.textContent || '';
 const m = need.match(/(FY \d{4}–\d{2})[^:]*: (\d+) figure/);
 ok(/A little information needed/.test(text()) && /Add your financial information/.test(text()) && m, 'financial information needed: ' + need);
 const [, , beforeProf] = await api('GET', `/api/companies/${q('#cosel').value}`).then(r => [0, 0, r[1]]);
 btn('#main button', /Add information/).click();
 ok(await until(() => q('#dlg[open] form[data-p2form=fw]')), 'guided form opens');
 ok(/Did the company earn any revenue/.test(dlgText()) && qa('#dlg .cov-steps li').length >= 2, 'step 1 asks about revenue, with steps shown');
 ok(q('#dlg input[value=actual]').checked, 'the answer already on record is pre-selected');
 q('#dlg input[value=actual]').checked = false; q('#dlg form').requestSubmit();
 ok(await until(() => /Choose one of the options/.test(dlgText())), 'an answer is required');
 q('#dlg input[value=actual]').checked = true; q('#dlg form').requestSubmit();
 await until(() => qa('#dlg input[type=number]').length);
 const asked = [];
 for (let i = 0; i < 3; i++){
  const ins = qa('#dlg input[type=number]'); if (!ins.length) break;
  ins.forEach(x => asked.push(x.name));
  if (i === 0){ ins[0].value = '1.5'; q('#dlg form').requestSubmit(); ok(await until(() => /whole number/.test(dlgText())), 'decimals are refused'); }
  ins.forEach(x => { x.value = x.name === 'net_profit' ? '-50000' : '700000'; x.dispatchEvent(new w.Event('input', {bubbles: true})); });
  ok(ins.every(x => /₹/.test(x.closest('label').innerText)), 'rupee unit shown');
  q('#dlg form').requestSubmit(); await sleep(300);
  if (/Review/.test(q('#dlg [aria-current=step]')?.textContent || '')) break;
 }
 ok(asked.length > 0 && asked.length <= +m[2] + 2, `only the needed figures asked (${asked.join(', ')})`);
 ok(!asked.includes('employee_count') && !asked.includes('paid_up_capital'), 'nothing the profile already has');
 ok(await until(() => /Review/.test(q('#dlg [aria-current=step]')?.textContent || '') && q('.cov-review')), 'review step');
 ok(qa('.cov-review button').length >= 2, 'each answer can be edited from the review');
 const fy = m[1].replace('FY ', '').replace('–', '-');
 const prev = beforeProf.financials.find(x => x.financial_year === fy) || {};
 btn('#dlg button', /Save information/).click();
 ok(await toast(/Financial information saved/), 'saved: ' + q('#toast').textContent);
 const [, after] = await api('GET', `/api/companies/${q('#cosel').value}`);
 const rec = after.financials.find(x => x.financial_year === fy);
 ok(rec && asked.every(k => rec[k] === (k === 'net_profit' ? -50000 : 700000)), 'figures stored');
 ok(['turnover', 'employee_count', 'paid_up_capital', 'outstanding_borrowings'].every(k => prev[k] == null || rec[k] === prev[k]), 'figures entered earlier for the year are kept');
 ok(await until(() => !new RegExp(m[1]).test(q('.cov-needs')?.innerText || '')), 'that year is no longer needed');

 // ---- advanced information
 ok(!q('#covmore').open, 'all company details start collapsed');
 q('#covmore summary').click();
 ok(await until(() => /CIN/.test(q('#covmore').innerText) && /Paid-up capital/.test(q('#covmore').innerText) && /Authorised capital/.test(q('#covmore').innerText)), 'CIN and capital under all company details');
 ok(/Company classification/.test(q('#covmore').innerText) && /Financial information by year/.test(q('#covmore').innerText), 'classification and figures by year kept');
 ok(!!q('#covmore [data-p2=fin-edit]') && !!q('#covmore a[href="#assessment"]'), 'existing editing and assessment links kept');
 ok(!q('#covmore [data-p2=co-archive]'), 'a sample company cannot be removed here');
 // the per-year edit keeps fields it does not show
 const cid = q('#cosel').value;
 await api('PUT', `/api/companies/${cid}/financials/${fy}`, {...rec, employee_count: 18, outstanding_borrowings: 1234});
 await pick('Nexora'); await pick('Alpha'); await go('company'); await until(() => q('#covmore'));
 q('#covmore').open = true; q(`#covmore [data-p2=fin-edit][data-fy="${fy}"]`).click();
 await until(() => q('#dlg form[data-p2form=fin]')); q('#dlg form[data-p2form=fin]').requestSubmit();
 await toast(/saved/);
 const [, a2] = await api('GET', `/api/companies/${cid}`), r2 = a2.financials.find(x => x.financial_year === fy);
 ok(r2.employee_count === 18 && r2.outstanding_borrowings === 1234, 'editing a year no longer clears fields that are not on the form');

 // ---- own company: no assessment yet, missing details, removal moved out of the way
 await pick('Fresh'); await go('company');
 ok(await until(() => q('.cov-id') && /Fresh Co/.test(text())), 'own company overview');
 ok(/Action required/.test(status()) && !/Profile looks good/.test(text()), 'no "looks good" while setup is unfinished: ' + status());
 ok(/Answer the questions about your company/.test(text()), 'tells the founder what to do next');
 ok(/Missing: CIN, registered office, paid-up capital/.test(text()), 'missing company details named');
 ok(/0 shareholders/.test(text()) && /Needed/.test(qa('.cov-rows li')[1].innerText), 'shareholders needed');
 ok(!q('.cov-id [data-p2=co-archive]') && !q('.cov-needs [data-p2=co-archive]'), 'remove is not on the main overview');
 q('#covmore').open = true;
 ok(!!q('#covmore [data-p2=co-archive]'), 'remove is under company management in all company details');
 q('#covmore [data-p2=co-archive]').click();
 ok(await until(() => /Are you sure/.test(dlgText())), 'removal still asks for confirmation');
 q('#dlg [data-close]').click();
 btn('#main button', /Edit company details/).click();
 ok(await until(() => q('#dlg form[data-p2form=co] [name=cin]')), 'existing edit form opens');
 q('#dlg [data-close]').click();

 // ---- mobile width: no horizontal overflow
 f.style.width = '390px'; await sleep(400);
 ok(d.documentElement.scrollWidth <= w.innerWidth + 1, 'no horizontal overflow at 390px');
 f.style.width = '1280px';
 const [s403] = await api('GET', `/api/companies/${fresh}`);
 ok(s403 === 200, 'company still readable after cancelling removal');
} catch (e) { ok(false, 'exception: ' + e.message + '\n' + e.stack); }
log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
})();
