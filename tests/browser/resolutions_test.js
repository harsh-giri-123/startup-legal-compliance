/* End-to-end test of the Resolutions module (overview, guided creation, decisions) through the real UI and server
   (see run_resolutions_test.sh). ?stop=<point> stops at a named point and leaves the page as it is (screenshots). */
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
const setv = (form, name, v) => { const el = form.querySelector(`[name="${name}"]`); el.value = v; el.dispatchEvent(new w.Event('change', {bubbles: true})); };
const setFile = (input, name, body, type) => { const dt = new w.DataTransfer(); dt.items.add(new w.File([body], name, {type})); input.files = dt.files; };
const PDF = '%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n';
const RAW = /\b[0-9a-f]{32}\b/;
const api = async (method, path, body) => {
 const me = await (await w.fetch('/api/auth/me')).json();
 const r = await w.fetch(path, {method, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf}, body: body ? JSON.stringify(body) : undefined});
 return [r.status, await r.json().catch(() => null)];
};
const iso = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const kind = re => btn('#main .rs-kind', re);
const tpl = re => btn('#main .rs-tpl', re);
const stage = () => q('#main .lede .pill')?.textContent || '';

(async () => { try {
 f.src = 'index.html';
 await until(() => f.contentWindow.document.querySelector('#nav a, [data-auth=sso]'));
 ok(await signIn(`rs${Date.now()}@example.com`, 'Resolution Test', 'home'), 'signed in');
 await createOrganisation('Resolutions Org');
 const INC = iso(-200);
 const [s0, co] = await api('POST', '/api/companies', {company_name: 'Nexora Technologies Private Limited', company_type: 'PRIVATE_LIMITED', incorporation_date: INC,
  authorised_share_capital: 1500000, paid_up_share_capital: 100000,
  directors: [{full_name: 'Asha Rao', din: '99100001', appointment_date: INC, is_resident_director: true}, {full_name: 'Ravi Iyer', din: '99100002', appointment_date: INC, is_resident_director: true}]});
 ok(s0 === 201, 'company created (' + s0 + ')');
 const cid = co.company.id, B = `/api/companies/${cid}`;
 const [s1] = await api('POST', `${B}/meetings`, {meeting_type: 'board', title: 'Board meeting – next month', meeting_date: iso(20)});
 ok(s1 === 201, 'board meeting scheduled (' + s1 + ')');
 w.location.reload(); await sleep(300);
 w = f.contentWindow; await until(() => (d = w.document) && w.document.querySelector('#cosel option'));
 d = w.document;
 const cs = q('#cosel'); cs.value = cid; cs.dispatchEvent(new w.Event('change', {bubbles: true})); await sleep(400);

 // ---- overview: empty state
 await go('resolutions');
 ok(await until(() => text().includes('Manage Your Company Decisions')), 'empty state heading');
 ok(text().includes('Record important company decisions, prepare resolutions and keep your governance records organised.'), 'empty state description');
 ok(!!btn('#main .rs-act', /Record a Decision/) && !!btn('#main .rs-act', /Create a Resolution/), 'record a decision and create a resolution offered');
 ok(/Import Meeting Notes/.test(text()) && /Coming soon/i.test(text()) && !q('#main .rs-act.off[data-rs]'), 'import meeting notes is marked coming soon and does nothing');
 stopAt('empty');

 // ---- guided creation: board resolution from a template
 btn('#main .rs-act', /Create a Resolution/).click();
 ok(await until(() => text().includes('What would you like to record?') && w.location.hash === '#resolutions/new'), 'guided creation opens');
 ok(['Board meeting decision', 'Shareholder meeting decision', 'Circular resolution', 'General company decision', 'Custom resolution'].every(k => !!kind(new RegExp(k))), 'five choices');
 stopAt('kind');
 kind(/Board meeting decision/).click();
 ok(await until(() => text().includes('Choose a template')), 'template library');
 ok(['Company Management', 'Finance and Banking', 'Shareholding', 'Governance', 'Business Operations', 'General'].every(c => !!btn('#main .chip', new RegExp('^' + c + '$', 'i'))), 'six categories');
 ok(/not been reviewed|not reviewed/i.test(text()), 'templates are marked as not professionally reviewed');
 const all = qa('#main .rs-tpl').length;
 btn('#main .chip', /^Finance and banking$/i).click();
 ok(await until(() => qa('#main .rs-tpl').length < all && tpl(/Open a bank account/) && !tpl(/Appointment of a director/)), 'category filter');
 btn('#main .chip', /^All$/).click(); await until(() => qa('#main .rs-tpl').length === all);
 const sr = q('[data-rsf=q]'); sr.value = 'director'; sr.dispatchEvent(new w.Event('input', {bubbles: true}));
 ok(await until(() => tpl(/Appointment of a director/) && !tpl(/Open a bank account/)), 'search');
 stopAt('templates');
 tpl(/Appointment of a director/).click();
 let fm = await until(() => q('form[data-rsform=details]'));
 ok(!!fm && /Board resolution/.test(text()), 'details step for a board resolution');
 const msel = fm.querySelector('[name=meeting_id]');
 ok(!!msel && [...msel.options].some(o => /Board meeting – next month/.test(o.text)), 'board meetings offered to link');
 setv(fm, 'meeting_id', [...msel.options].find(o => /next month/.test(o.text)).value);
 setv(fm, 'person_id', '__new');
 ok(!fm.querySelector('input[name=person]').hidden, 'someone new can be named');
 fm.querySelector('input[name=person]').value = 'Meera Shah';
 fm.querySelector('[name=din]').value = '99100003';
 fm.querySelector('[name=effective_date]').value = iso(20);
 setFile(fm.querySelector('[type=file]'), 'consent.pdf', PDF, 'application/pdf');
 fm.requestSubmit();
 ok(await until(() => q('form[data-rsform=save]')), 'draft prepared');
 ok(/Nexora Technologies Private Limited/.test(text()) && /Meera Shah/.test(q('[name=content]').value) && /99100003/.test(q('[name=content]').value), 'draft uses the company and the details given');
 ok(/Draft – not reviewed/.test(text()), 'draft is clearly marked as not reviewed');
 ok(/consent\.pdf/.test(text()), 'supporting document waiting to be linked');
 stopAt('draft');
 q('[name=content]').value += '\nRESOLVED FURTHER THAT this wording was edited in the test.';
 btn('#main button', /Save and request review/).click();
 ok(await until(() => w.location.hash.startsWith('#resolution/') && text().includes('Progress') === false && /edited in the test/.test(text())), 'resolution saved with the edited wording');
 ok(/Awaiting review/.test(stage()), 'stage is Awaiting review: ' + stage());
 ok(/Board meeting – next month/.test(text()), 'linked to the meeting');
 ok(/Drafted from “Appointment of a director”/.test(text()), 'template and version recorded');
 ok(await until(() => /consent/.test(text())), 'supporting document linked to the resolution');
 ok([/Drafting/, /review/i, /approval/i, /Filing/].every(re => qa('.rs-s').some(li => re.test(li.textContent))), 'drafting, review, approval and filing shown as separate steps');
 ok(/Created\s*Rs\d+ ·/.test(text()) && /Review requested\s*Rs\d+ ·/.test(text()), 'who created it and who requested review: ' + (q('#main section:nth-last-of-type(2)')?.innerText || '').replace(/\s+/g, ' '));
 ok(!RAW.test(text()), 'resolution page shows no internal identifiers');
 stopAt('resolution');
 btn('#main button', /Edit wording/).click();
 fm = await until(() => q('form[data-rsform=wording]'));
 fm.querySelector('textarea').value += '\nRESOLVED FURTHER THAT a second edit was made.'; fm.requestSubmit();
 ok(await toast(/Wording saved/) && await until(() => /second edit/.test(text())), 'wording edited after saving');
 btn('#main button', /Ready for approval/).click(); await sleep(150);
 q('#dlg form')?.requestSubmit?.(); q('#p4yes')?.click();
 ok(await until(() => /Ready for approval/.test(stage())), 'sent for approval: ' + stage());
 const resA = w.location.hash.split('/')[1];

 // ---- shareholder resolution
 await go('resolutions/new'); await until(() => kind(/Shareholder meeting decision/));
 kind(/Shareholder meeting decision/).click();
 await until(() => tpl(/Increase authorised share capital/));
 ok(!tpl(/Open a bank account/), 'shareholder library hides board-only templates');
 tpl(/Increase authorised share capital/).click();
 fm = await until(() => q('form[data-rsform=details]'));
 ok(/no general meeting|No general meeting/i.test(text()), 'no general meeting yet: told it can be linked later');
 ok(fm.querySelector('[name=current_capital]').value === '1500000' && /Filled in from the company record/.test(text()), 'current capital filled in from the company record: ' + fm.querySelector('[name=current_capital]').value);
 fm.querySelector('[name=new_capital]').value = '2500000';
 const sp = fm.querySelector('input[name=resolution_type][value=ordinary]'); if (sp){ sp.checked = true; sp.dispatchEvent(new w.Event('change', {bubbles: true})); await sleep(200); fm = q('form[data-rsform=details]'); }
 fm.requestSubmit();
 ok(await until(() => q('form[data-rsform=save]') && /Ordinary resolution/i.test(q('.rs-id').innerText) && /15,00,000 to ₹25,00,000/.test(q('[name=content]').value)), 'shareholder wording with Indian number format');
 btn('#main button', /^Save as draft$/).click();
 ok(await until(() => w.location.hash.startsWith('#resolution/') && /^Draft/.test(stage())), 'saved as a draft: ' + stage());

 // ---- circular resolution, approved; approval does not complete filing
 await go('resolutions/new'); await until(() => kind(/Circular resolution/));
 kind(/Circular resolution/).click();
 await until(() => tpl(/Open a bank account/)); tpl(/Open a bank account/).click();
 fm = await until(() => q('form[data-rsform=details]'));
 ok(/passed by circulation/i.test(text()) && !fm.querySelector('[name=meeting_id]'), 'circular resolutions have no meeting');
 fm.querySelector('[name=bank]').value = 'HDFC Bank Limited';
 fm.querySelector('[name=signatories_ids]').checked = true;
 fm.requestSubmit();
 await until(() => q('form[data-rsform=save]'));
 btn('#main button', /^Save as draft$/).click();
 await until(() => w.location.hash.startsWith('#resolution/') && btn('#main button', /Record approval/));
 btn('#main button', /Record approval/).click();
 fm = await until(() => q('#dlg form[data-p4form=res-approve]')); fm.requestSubmit();
 ok(await toast(/Approval recorded/), 'approval recorded: ' + q('#toast').textContent);
 ok(await until(() => /Approved/.test(stage())), 'circular resolution approved');
 ok(qa('.rs-s').some(li => /approval/i.test(li.textContent) && li.classList.contains('done')) && !qa('.rs-s').some(li => /Filing/.test(li.textContent) && li.classList.contains('done')), 'approval done; filing not marked done');

 // ---- decisions
 await go('resolutions/decide');
 fm = await until(() => q('form[data-rsform=decision]'));
 ok(/not a formal approval/.test(text()), 'decision form says it is not a formal approval');
 fm.querySelector('[name=title]').value = 'Open a current account with HDFC Bank';
 setv(fm, 'category', 'finance'); setv(fm, 'template_id', 'bank_account');
 fm.querySelector('[name=participants]').checked = true;
 fm.querySelector('[name=participants_other]').value = 'Kiran (advisor)';
 setFile(fm.querySelector('[type=file]'), 'call-notes.pdf', PDF, 'application/pdf');
 fm.requestSubmit();
 ok(await toast(/DEC-001 recorded/), 'decision recorded: ' + q('#toast').textContent);
 ok(await until(() => w.location.hash.startsWith('#decision/') && /DEC-001/.test(text()) && /Agreed/.test(text())), 'decision page');
 ok(/Asha Rao/.test(text()) && /Kiran \(advisor\)/.test(text()), 'participants recorded');
 ok(await until(() => /call-notes|DEC-001 – Open/.test(text())), 'supporting document attached to the decision');
 ok(/not a formal approval|does not make|is not/i.test(q('#main .lede').innerText), 'agreed is explained as not a formal approval');
 ok(!RAW.test(text()), 'decision page shows no internal identifiers');
 stopAt('decision');
 const decUrl = w.location.hash;
 btn('#main button', /Turn into a resolution/).click();
 ok(await until(() => /Drafting a resolution from decision/.test(text()) && /DEC-001/.test(text())), 'conversion starts guided creation with the decision');
 kind(/Board meeting decision/).click();
 fm = await until(() => q('form[data-rsform=details]'));
 ok(/Open a bank account/.test(text()), 'the decision\'s template is chosen');
 fm.querySelector('[name=bank]').value = 'HDFC Bank Limited'; fm.querySelector('[name=signatories_ids]').checked = true;
 fm.requestSubmit(); await until(() => q('form[data-rsform=save]'));
 btn('#main button', /^Save as draft$/).click();
 ok(await until(() => w.location.hash.startsWith('#resolution/') && /From decision/.test(text()) && /DEC-001/.test(text())), 'resolution created from the decision and linked back');
 await go(decUrl.slice(1));
 ok(await until(() => /Turned into a resolution/.test(text()) && q('#main .list a[href^="#resolution/"]')), 'decision shows converted with its resolution');
 // a second resolution from the same decision
 btn('#main button', /Turn into a resolution/).click();
 await until(() => kind(/Custom resolution/)); kind(/Custom resolution/).click();
 fm = await until(() => q('form[data-rsform=details]'));
 fm.querySelector('[name=title]').value = 'Authorise online banking'; fm.querySelector('[name=text]').value = 'the Company use online banking for the account';
 fm.requestSubmit(); await until(() => q('form[data-rsform=save]'));
 btn('#main button', /^Save as draft$/).click();
 await until(() => w.location.hash.startsWith('#resolution/'));
 await go(decUrl.slice(1));
 ok(await until(() => q('#main .list') && qa('#main .list a[href^="#resolution/"]').length === 2), 'one decision, two resolutions');

 // ---- overview with records
 await go('resolutions');
 ok(await until(() => text().includes('Recent decisions') && text().includes('Recent activity')), 'overview with records');
 const st = qa('.sum4 .stat').map(c => c.innerText.replace(/\s+/g, ' '));
 ok(/5 resolutions/.test(st[0]) && /3 drafts/.test(st[1]) && /1 awaiting approval/.test(st[2]) && /1 approved/.test(st[3]), 'counts: ' + st.join(' | '));
 ok(/DEC-001/.test(text()), 'recent decision listed');
 ok(/Approving a resolution records your company's internal approval/.test(text()), 'approval and filing explained as separate');
 stopAt('overview');

 // ---- meeting page still creates resolutions through the guided flow
 await go('meetings'); await until(() => text().includes('Board meeting – next month'));
 qa('#main a').find(a => a.textContent.includes('next month')).click();
 await until(() => text().includes('Agenda'));
 const rb = q('[data-p4=res-add]');
 ok(!!rb, 'meeting page offers a resolution');
 if (rb){ rb.click(); ok(await until(() => w.location.hash === '#resolutions/new' && kind(/Board meeting decision/)), 'from a meeting it opens guided creation'); }
 const [sv, ov] = await api('GET', `${B}/resolutions/${resA}`);
 ok(sv === 200 && ov.resolution.meeting_id, 'first resolution still linked to its meeting');
} catch (e) { if (!(e instanceof Stop)) ok(false, 'exception: ' + e.message + '\n' + e.stack); }
log(STOP ? 'STOPPED' : fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
})();
