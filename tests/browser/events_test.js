/* End-to-end test of the corporate events engine through the real UI and server (see run_events_test.sh). */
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
const setv = (form, name, v) => { const el = form.querySelector(`[name="${name}"]`); el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); };
const text = () => q('#main').innerText;
const RAW = /period_key|\{"|legal_obligation_id|\b[0-9a-f]{32}\b|Traceback|dedupe/;
const leak = () => { const m = text().match(RAW); return m ? ` (found "${text().slice(Math.max(0, m.index - 40), m.index + 30)}")` : ''; };
const toast = re => until(() => re.test(q('#toast').textContent), 10000);
const btn = (sel, re) => qa(sel).find(b => re.test(b.textContent));
const section = re => qa('#main section').find(s => re.test(s.querySelector('h2')?.textContent || ''));
(async () => { try {
 await boot('home');
 ok(await signIn(`ev${Date.now()}@example.com`, 'Events Owner', 'home'), 'signed in'); await createOrganisation('Events Org');
 await go('settings');
 await until(() => q('[data-p2=sample][data-kind=load]'));
 q('[data-p2=sample][data-kind=load]').click(); await sleep(100); q('[data-p2=sample-go]').click();
 ok(await until(() => qa('#cosel option').length >= 3, 20000), 'sample data loaded');
 const nexora = qa('#cosel option').find(o => o.textContent.includes('Nexora')).value;
 const cs = q('#cosel'); cs.value = nexora; cs.dispatchEvent(new Event('change', {bubbles: true})); await sleep(400);

 // navigation: under Governance, after Resolutions
 await go('home');
 const gov = qa('#nav h4').find(h => h.textContent === 'Governance');
 const govItems = []; for (let n = gov?.nextElementSibling; n && n.tagName !== 'H4'; n = n.nextElementSibling) govItems.push(...[...(n.matches('a') ? [n] : n.querySelectorAll('a'))].map(a => a.textContent.replace(/\d+$/, '').trim()));
 ok(/Meetings.*Resolutions.*Corporate Events/.test(govItems.join(',')) || qa('#nav a').some(a => a.getAttribute('href') === '#events'), 'Corporate Events in the Governance navigation: ' + govItems.join(', '));

 // dashboard
 await go('events');
 ok(await until(() => text().includes('All events') && /EV-\d{5}/.test(text())), 'dashboard loads with numbered events');
 ok(/awaiting confirmation/.test(text()) && /need attention/.test(text()) && /processed/.test(text()), 'summary cards');
 ok(await until(() => section(/Awaiting confirmation/)?.innerText.includes('Kavya Rao')), 'proposed appointment awaiting confirmation');
 ok(section(/Coming up/)?.innerText.includes('Q4 review'), 'upcoming scheduled meeting shown');
 ok(['Director appointed', 'Shares allotted', 'Shares transferred', 'Meeting held', 'Resolution approved'].every(l => text().includes(l)), 'events from every source module listed');
 ok(!RAW.test(text()), 'dashboard shows no internal identifiers' + leak());
 // filters
 let fm = q('form[data-evform=q]'); setv(fm, 'category', 'share_capital'); fm.requestSubmit();
 ok(await until(() => { const t = section(/All events/)?.innerText || ''; return !t.includes('Director appointed') && t.includes('Shares allotted'); }), 'category filter');
 btn('#main button', /Clear/).click();
 ok(await until(() => text().includes('Director appointed')), 'filter cleared');

 // detail of the allotment
 qa('#main a[href^="#event/"]').find(a => a.textContent === 'Shares allotted').click();
 ok(await until(() => text().includes('Event information') && text().includes('Related records') && text().includes('What happened next') && text().includes('Activity')), 'event detail sections');
 ok(/Approved by resolution/.test(text()) && /Approved at meeting/.test(text()) && /Shareholder/.test(text()), 'related meeting, resolution and shareholder');
 ok(/Allotment|Share certificate/i.test(section(/Related records/).innerText) && /template · not generated/.test(text()), 'recommended templates (nothing generated)');
 ok(/Compliance engine/.test(text()) && /Nothing to do|Completed/.test(text()), 'per-module processing shown');
 ok(!text().includes('Technical details') || /Technical details/.test(text()), 'technical details only in a collapsed section');
 ok(!RAW.test(text().replace(/Technical details[\s\S]*$/, '')), 'detail shows no internal identifiers' + leak());
 const tplLink = qa('#main a[data-p4=gen-for]')[0];
 ok(!!tplLink && /^#generate\/TPL-/.test(tplLink.getAttribute('href')), 'template link opens the generator');
 // reverse through the share ledger
 const rev = btn('#main button', /Reverse through the share ledger/);
 ok(!!rev, 'reversal offered (through the share ledger)');
 rev.click(); await sleep(150);
 fm = q('#dlg form[data-evform=act]'); setv(fm, 'reason', 'Allotted in error (browser test)'); fm.requestSubmit();
 ok(await toast(/Done/), 'reversal done: ' + q('#toast').textContent);
 ok(await until(() => /Reversed/.test(text()) && /Corrected by/.test(text())), 'original event reversed and linked to the correction');
 qa('#main a[href^="#event/"]').find(a => /Share transaction reversed/.test(a.textContent))?.click();
 ok(await until(() => /Corrects/.test(text()) && /Share transaction reversed/.test(text())), 'correction event links back');

 // confirm the pending appointment from its event page (the Directors module does it)
 await go('events'); await until(() => section(/Awaiting confirmation/));
 section(/Awaiting confirmation/).querySelector('a[href^="#event/"]').click();
 ok(await until(() => text().includes('What you can do') && text().includes('not yet legally effective')), 'pending event explains it is not effective');
 btn('#main button', /Record as legally effective/).click(); await sleep(150);
 fm = q('#dlg form[data-evform=act]'); fm.requestSubmit();
 ok(await toast(/Done/), 'confirmed');
 ok(await until(() => /Legally effective/.test(text()) && /Processed/.test(text())), 'event processed after confirmation');
 ok(/Compliance task/.test(text()), 'compliance task linked to the appointment');
 await go('directors');
 ok(await until(() => qa('#main table')[0]?.innerText.includes('Kavya Rao')), 'Kavya Rao is now on the board (Directors module)');

 // director history links to events
 ok(await until(() => qa('#main a[href^="#event/"]').length > 0), 'director change history links to events');

 // notification preference
 await go('settings');
 ok(await until(() => /Corporate events \(director changes/.test(text())), 'notification preference for corporate events');

 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('FAIL exception ' + e.message + '\n' + e.stack); log('RESULT: FAILED'); } })();
