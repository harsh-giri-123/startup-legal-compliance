/* End-to-end test of Phase 2 account mode through the real UI and server (see run_account_test.sh). */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 6000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('form[data-p2form=login]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(150); };
const setv = (form, name, v) => { const el = form.querySelector(`[name="${name}"]`); el.value = v; };
const pick = (root, name, v) => { const el = root.querySelector(`input[name="${name}"][value="${v}"]`); el.checked = true; el.dispatchEvent(new Event('change', {bubbles: true})); };
const submit = async (sel, btnVal) => { const fm = q(sel); const b = btnVal ? fm.querySelector(`button[value="${btnVal}"]`) : null; fm.requestSubmit(b || undefined); await sleep(200); };
const text = () => q('#main').innerText;
(async () => { try {
 await boot('home');
 ok(!!q('form[data-p2form=login]') && !!q('form[data-p2form=register]'), 'signed-out visitor sees sign-in and registration');
 const email = `e2e${Date.now()}@example.com`;
 let fm = q('form[data-p2form=register]'); setv(fm, 'name', 'E2E Founder'); setv(fm, 'email', email); setv(fm, 'password', 'correct horse battery');
 await submit('form[data-p2form=register]');
 ok(await until(() => w.location.hash === '#onboard' && q('form[data-p2form=w0]')), 'registration lands on onboarding step 1');
 ok(!!q('input[name=company_type][value=OPC][disabled]'), 'One Person Company is shown but unavailable');
 fm = q('form[data-p2form=w0]'); setv(fm, 'company_name', 'E2E Labs Private Limited'); setv(fm, 'incorporation_date', '2026-06-15'); setv(fm, 'pin_code', '560001');
 await submit('form[data-p2form=w0]');
 ok(await until(() => q('form[data-p2form=w-dir]')), 'step 2: directors');
 for (const [n, din] of [['Asha Rao', '99100001'], ['Vikram Shah', '99100002']]){
  fm = q('form[data-p2form=w-dir]'); setv(fm, 'full_name', n); setv(fm, 'din', din); setv(fm, 'appointment_date', '2026-06-15'); pick(fm, 'is_resident_director', 'true');
  await submit('form[data-p2form=w-dir]');
 }
 ok(qa('[data-p2=w-del][data-kind=dir]').length === 2, 'two directors added');
 q('[data-p2=w-edit][data-kind=dir][data-i="1"]').click(); await sleep(100);
 fm = q('form[data-p2form=w-dir]'); ok(fm.querySelector('[name=full_name]').value === 'Vikram Shah', 'director can be edited'); setv(fm, 'full_name', 'Vikram S. Shah'); await submit('form[data-p2form=w-dir]');
 ok(text().includes('Vikram S. Shah'), 'director edit saved');
 await submit('form[data-p2form=w-next]');
 ok(await until(() => q('form[data-p2form=w-sh]')), 'step 3: shareholders');
 fm = q('form[data-p2form=w-sh]'); setv(fm, 'shareholder_name', 'Asha Rao'); setv(fm, 'number_of_shares', '5000'); setv(fm, 'shareholding_percentage', '50'); await submit('form[data-p2form=w-sh]');
 ok(text().includes('You can complete it later'), 'incomplete ownership allowed with a message');
 fm = q('form[data-p2form=w-sh]'); setv(fm, 'shareholder_name', 'Too Much'); setv(fm, 'shareholding_percentage', '60'); await submit('form[data-p2form=w-sh]');
 ok(qa('[data-p2=w-del][data-kind=sh]').length === 1, 'ownership above 100% rejected');
 fm = q('form[data-p2form=w-sh]'); setv(fm, 'shareholder_name', 'Vikram S. Shah'); setv(fm, 'number_of_shares', '5000'); setv(fm, 'shareholding_percentage', '50'); await submit('form[data-p2form=w-sh]');
 ok(text().includes('Ownership adds up to 100%'), 'ownership summary reaches 100%');
 await submit('form[data-p2form=w-next]');
 ok(await until(() => q('form[data-p2form=w3]')), 'step 4: financial information');
 const fy = q('fieldset.fin').dataset.fy;
 fm = q('form[data-p2form=w3]'); setv(fm, 'paid_up_share_capital', '100000'); setv(fm, 'authorised_share_capital', '100000'); pick(fm, `${fy}.data_status`, 'no_revenue');
 setv(fm, `${fy}.reserves_and_surplus`, '0'); setv(fm, `${fy}.max_bank_borrowings`, '0'); setv(fm, `${fy}.bank_borrowings`, '0'); setv(fm, `${fy}.deposits`, '0');
 ok(text().includes('No revenue yet') && text().includes('Financial information unavailable'), 'financial status options offered');
 await submit('form[data-p2form=w3]');
 ok(await until(() => q('form[data-p2form=w4]')), 'step 5: business information');
 ok(qa('fieldset.q').length === 5 && text().includes('Why we ask'), 'only rule-relevant business questions, each with why-we-ask');
 fm = q('form[data-p2form=w4]'); pick(fm, 'A_HOLDING', 'no'); pick(fm, 'A_SUBSIDIARY', 'no'); pick(fm, 'A_SPECIAL_TYPE', 'none'); pick(fm, 'A_DPIIT', 'unknown'); pick(fm, 'E_BOOKS_ELECTRONIC', 'yes');
 await submit('form[data-p2form=w4]');
 ok(await until(() => text().includes('Review and confirm')) && text().includes('Create Company Profile'), 'step 6: review and confirm');
 await submit('form[data-p2form=w-create]');
 ok(await until(() => w.location.hash === '#questionnaire' && q('form[data-p2form=q]'), 8000), 'create company redirects to the questionnaire');
 ok(/\d+ of \d+ answered/.test(text()), 'questionnaire shows progress');
 // answer every group: "no"/"none" except the progress questions
 for (let g = 0; g < 6; g++){
  await until(() => q('form[data-p2form=q]'));
  for (const fs of qa('fieldset.q')){
   const id = fs.dataset.qid, has = v => fs.querySelector(`input[value="${v}"]`);
   if (fs.querySelector('input:checked')) continue;
   const v = ['D_FIRST_BOARD_MEETING', 'D_FIRST_AUDITOR', 'D_MEETINGS', 'A_RO_IN_SPICE'].includes(id) ? 'yes' : id === 'C_MSME_DUES' ? 'unknown' : has('none') ? 'none' : 'no';
   pick(fs, id, v);
  }
  const fin = q('form[data-p2form=q] button[value=finish]');
  await submit('form[data-p2form=q]', fin ? 'finish' : 'next');
  if (fin) break;
  await until(() => q('form[data-p2form=q]'));
 }
 ok(await until(() => w.location.hash === '#assessment' && text().includes("Understanding Your Company's Legal Responsibilities"), 8000), 'assessment screen after the questionnaire');
 const t = text();
 ok(t.includes('We have evaluated your company information against the applicable Companies Act requirements.'), 'assessment description');
 ok(['Applicable', 'Not applicable', 'Conditional', 'Information required', 'Professional review required'].every(s => t.includes(s)), 'five status cards');
 ok(['Incorporation', 'Initial compliance', 'Annual compliance', 'Corporate governance', 'Financial compliance', 'Event-based compliance'].every(s => t.includes(s)), 'six report categories');
 ok(t.includes('This assessment is based on the information provided by your company and the legal rules currently available in the system. Requirements requiring additional information or professional interpretation have been identified separately. This assessment is not a substitute for professional legal advice.'), 'exact disclaimer');
 ok(['Download Assessment', 'Review My Information', 'Go to Dashboard'].every(s => t.includes(s)), 'three report buttons');
 ok(!/OB-[A-Z]+-\d{3}|TH-[A-Z]|decision_tree|\{"/.test(t), 'no internal IDs, trees or JSON shown to founders');
 ok(/payments to small suppliers|small suppliers/i.test(t) && t.includes('Information required'), '"Not sure" shows as information required');
 const dl = q('a[download]'); const rep = await fetch(dl.getAttribute('href')); const rh = await rep.text();
 ok(rep.ok && rh.includes('not a substitute for professional legal advice'), 'downloadable report');
 const lb = qa('[data-p2=ob]'); ok(lb.length === 65, `View Legal Details on every item (${lb.length})`);
 const na = lb.find(b => b.closest('li').querySelector('.pill')?.textContent === 'Not applicable');
 na.click();
 ok(await until(() => q('#dlg').open && q('#dlg').innerText.includes('Applicability for your company') && q('#dlg').innerText.includes('View legal details')), 'legal details dialog for a requirement without a task');
 q('#dlg [data-close]').click();
 const ap = lb.find(b => b.closest('li').querySelector('.pill')?.textContent === 'Applicable');
 ap.click();
 ok(await until(() => /^#task\//.test(w.location.hash) && text().includes('Legal Details') && text().includes('What You Need to Do')), 'an applicable requirement opens its compliance task');
 await go('home');
 ok(await until(() => text().includes('What Needs Your Attention') && text().includes('Compliance progress')), 'dashboard renders from server tasks');
 await go('people');   // Phase 4: the old "Directors & shareholders" link opens Directors; resignations use the workflow
 ok(await until(() => w.location.hash === '#directors' && text().includes('Board of directors') && /2\s*active/.test(text())), 'directors page');
 q('#main a[href^="#director/"]').click();
 await until(() => q('[data-p4=dir-resign]'));
 q('[data-p4=dir-resign]').click(); await sleep(100);
 q('#dlg form [name=confirm]').checked = true; q('#dlg form').requestSubmit();
 ok(await until(() => /Resignation recorded and effective/.test(q('#toast').textContent), 10000), 'director stepped down');
 ok(/requirements re-checked|compliance task/.test(q('#toast').textContent), 'resignation triggers automatic reassessment: ' + q('#toast').textContent);
 await go('directors');
 ok(await until(() => text().includes('Former directors')), 'former directors kept on record');
 await go('assessment');
 ok(await until(() => text().includes('What changed') && /Conditional → Applicable/.test(text())), 'history shows the status change');
 await go('company');
 ok(await until(() => text().includes('Financial information by year')), 'company profile with per-year financials');
 await go('settings');
 q('[data-p2=sample][data-kind=load]').click(); await sleep(100); q('[data-p2=sample-go]').click();
 ok(await until(() => qa('#cosel option').length >= 4, 10000), 'sample data adds Nexora and Alpha');
 ok(qa('#cosel option').some(o => o.textContent.includes('Alpha Innovations')), 'Alpha Innovations listed');
 await go('settings'); await until(() => q('[data-p2=sample][data-kind=remove]'));
 q('[data-p2=sample][data-kind=remove]').click(); await sleep(100); q('[data-p2=sample-go]').click();
 ok(await until(() => qa('#cosel option').length === 2, 10000), 'removing sample data keeps only the real company');
 ok(!q('a[href="#admin-companies"]'), 'founder has no administration menu');
 const adm = await fetch('/api/admin/companies'); ok(adm.status === 404, 'admin API refused for a founder');
 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('ERROR ' + e.stack); log('RESULT: ERROR'); } })();
