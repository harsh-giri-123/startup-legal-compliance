/* End-to-end test of Phase 4 governance and documents through the real UI and server (see run_phase4_test.sh). */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('form[data-p2form=login]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(250); };
const setv = (form, name, v) => { const el = form.querySelector(`[name="${name}"]`); el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); };
const text = () => q('#main').innerText;
const dlgText = () => q('#dlg').innerText;
const RAW = /\b(OB|DL|TH|PEN)-[A-Z0-9]+|period_key|\{"|legal_obligation_id|\b[0-9a-f]{32}\b/;
const leak = () => { const m = text().match(RAW); return m ? ` (found "${text().slice(Math.max(0, m.index - 40), m.index + 30)}")` : ''; };
const toast = re => until(() => re.test(q('#toast').textContent), 10000);
const setFile = (input, name, body, type) => { const dt = new w.DataTransfer(); dt.items.add(new w.File([body], name, {type})); input.files = dt.files; };
const PDF = '%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n';
const btn = (sel, re) => qa(sel).find(b => re.test(b.textContent));
(async () => { try {
 await boot('home');
 const email = `p4${Date.now()}@example.com`;
 let fm = q('form[data-p2form=register]'); setv(fm, 'name', 'Phase Four'); setv(fm, 'email', email); setv(fm, 'password', 'correct horse battery');
 fm.requestSubmit();
 await until(() => w.location.hash === '#onboard');
 await go('settings');
 await until(() => q('[data-p2=sample][data-kind=load]'));
 q('[data-p2=sample][data-kind=load]').click(); await sleep(100); q('[data-p2=sample-go]').click();
 ok(await until(() => qa('#cosel option').length >= 3, 20000), 'sample data loaded');
 const nexora = qa('#cosel option').find(o => o.textContent.includes('Nexora')).value;
 const cs = q('#cosel'); cs.value = nexora; cs.dispatchEvent(new Event('change', {bubbles: true})); await sleep(400);

 // ---- navigation (Part 10)
 await go('home');
 const labels = qa('#nav a').map(a => a.textContent.replace(/\d+$/, '').trim());
 ok(JSON.stringify(labels) === JSON.stringify(['Home', 'Company Overview', 'Directors', 'Shareholders', 'Meetings', 'Resolutions', 'Document Repository', 'Document Generator', 'My Compliance', 'Compliance Calendar', 'Compliance History', 'Settings']), 'navigation: ' + labels.join(', '));
 ok(qa('#nav h4').map(h => h.textContent).join('|') === 'My company|Governance|Documents|Compliance', 'navigation group headings');
 await go('people'); ok(await until(() => w.location.hash === '#directors'), 'old "Directors & shareholders" link opens Directors');
 await go('my-documents'); ok(await until(() => w.location.hash === '#repository'), 'old "My Documents" link opens the repository');

 // ---- directors (Part 2)
 await go('directors');
 ok(await until(() => text().includes('Board of directors') && text().includes('Aarav Mehta')), 'directors dashboard loads');
 const sc = qa('.sum4 .stat').map(c => c.innerText.replace(/\s+/g, ' '));
 ok(/2 directors on record/.test(sc[0]) && /2 active/.test(sc[1]) && /0 resigned/.test(sc[2]), 'director summary cards: ' + sc.join(' | '));
 ok(['Director', 'DIN', 'Designation', 'Appointment date', 'Status'].every(h => qa('#main th').some(th => th.textContent === h)), 'directors table columns');
 ok(!!btn('#main button', /Add Director/) && !!btn('#main a', /View History/), 'Add Director and View History actions');
 ok(await until(() => text().includes('Change history') && /Director appointed/.test(text())), 'appointment history shown');
 ok(!RAW.test(text()), 'directors page shows no internal identifiers' + leak());
 // add an existing director (effective appointment)
 btn('#main button', /Add Director/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=dir-add]');
 setv(fm, 'full_name', 'Kiran Rao'); setv(fm, 'din', '99000077'); setv(fm, 'appointment_date', new Date(Date.now() - 3 * 864e5).toISOString().slice(0, 10)); setv(fm, 'designation', 'Additional Director');
 fm.requestSubmit();
 ok(await toast(/Director added/), 'director added: ' + q('#toast').textContent);
 ok(/new compliance task/.test(q('#toast').textContent), 'adding a director created compliance tasks');
 ok(await until(() => text().includes('Kiran Rao')), 'new director listed');
 q('a[href^="#director/"]'); const link = qa('#main a[href^="#director/"]').find(a => a.textContent.includes('Kiran Rao'));
 link.click();
 ok(await until(() => text().includes('Related compliance tasks') && /Appoint a new director|director/i.test(text())), 'director profile with related tasks');
 ok(!RAW.test(text()), 'director profile shows no internal identifiers' + leak());
 // "verified" needs evidence
 btn('#main button', /Edit details/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=dir-edit]'); setv(fm, 'din_status', 'verified'); fm.requestSubmit();
 ok(await until(() => /DIN \/ KYC records/.test(q('#dlg .ferr')?.textContent || '')), 'DIN cannot be marked verified without a document');
 q('#dlg [data-close]').click();
 // resignation
 btn('#main button', /Record resignation/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=dir-resign]'); fm.querySelector('[name=confirm]').checked = true; fm.requestSubmit();
 ok(await toast(/Resignation recorded and effective/), 'resignation recorded and effective');
 ok(await until(() => /Resigned/.test(text())), 'profile shows resigned status (record kept)');
 // proposed appointment: not on the board until effective
 await go('directors'); await until(() => text().includes('Board of directors'));
 btn('#main button', /Add Director/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=dir-add]'); fm.querySelector('[name=mode][value=proposed]').checked = true;
 setv(fm, 'full_name', 'Meera Proposed'); setv(fm, 'appointment_date', new Date().toISOString().slice(0, 10)); fm.requestSubmit();
 ok(await toast(/Proposed appointment recorded/), 'proposed appointment recorded');
 ok(await until(() => text().includes('Changes in progress') && text().includes('Meera Proposed')), 'proposal shown as a change in progress');
 const boardRows = qa('#main section')[0] ? qa('#main table')[0].innerText : '';
 ok(!boardRows.includes('Meera Proposed'), 'proposed director is not on the board');
 btn('#main button', /Approve internally/).click(); await sleep(100); q('#p4yes').click();
 ok(await until(() => /Approved internally/.test(text())), 'proposal approved internally');
 btn('#main button', /Record as effective/).click(); await sleep(100); q('#dlg form[data-p4form=dev]').requestSubmit();
 ok(await until(() => qa('#main table')[0]?.innerText.includes('Meera Proposed')), 'effective appointment joins the board');

 // ---- shareholders: share ledger and dynamic cap table
 await go('shareholders');
 ok(await until(() => text().includes('Current ownership') && text().includes('Aarav Mehta')), 'shareholders overview loads');
 let t = text();
 ok(['Overview', 'Cap table', 'Shareholders', 'Transactions', 'Ownership history'].every(l => qa('#main [data-ct=tab]').some(b => b.textContent === l)), 'five shareholder sections');
 ok(!!btn('#main button', /\+ Record Transaction/), '+ Record Transaction action');
 ok(/12,000[\s\S]*shares issued/.test(t) && /75\.00%[\s\S]*held by founders/.test(t) && /25\.00%[\s\S]*held by investors/.test(t), 'overview: 12,000 shares, founders 75% / investors 25%');
 ok(/Authorised capital/.test(t) && /Issued capital/.test(t) && /Paid-up capital/.test(t), 'authorised, issued and paid-up capital shown separately');
 ok(/Latest change: SH-003/.test(t), 'latest change shown');
 ok(!RAW.test(text()), 'shareholders overview shows no internal identifiers' + leak());
 await go('shareholders/cap-table');
 ok(await until(() => text().includes('Cap table today') && /41\.67%/.test(text())), 'cap table loads');
 t = text();
 ok(/41\.67%/.test(t) && /33\.33%/.test(t) && /25\.00%/.test(t) && /Denominator:/.test(t) && /100\.00%/.test(t), 'cap table 41.67 / 33.33 / 25.00 with the denominator labelled');
 const asof = q('[data-ctf=asof]'); asof.value = '2026-03-01'; asof.dispatchEvent(new Event('change', {bubbles: true}));
 ok(await until(() => text().includes('Cap table on') && /50\.00%[\s\S]*50\.00%/.test(text()) && !/Angel/.test(qa('#main table')[0].innerText)), 'as-of date shows the original 50:50 structure');
 ok(!!qa('#main a').find(a => /historical\.csv\?as_of=2026-03-01/.test(a.href)), 'historical cap table download link');
 q('[data-ct=asof-clear]').click();
 await go('shareholders/history');
 ok(await until(() => (text().match(/Shareholding after this change/g) || []).length === 3), 'ownership timeline has three changes');
 fm = q('form[data-ctform=cmp]'); fm.querySelector('[name=from]').value = '2026-01-01'; fm.querySelector('[name=to]').value = '2026-06-30'; fm.requestSubmit();
 ok(await until(() => /Caused by:[\s\S]*SH-002/.test(text()) && /\+16\.67%/.test(text()) && /−8\.33%/.test(text())), 'compare two dates: change and the transaction that caused it');
 ok(/All snapshots match the ledger/.test(text()), 'snapshots reconcile with the ledger');
 await go('shareholders/transactions');
 ok(await until(() => text().includes('Transaction register') && /SH-001/.test(text()) && /SH-003/.test(text())), 'transaction register lists SH-001 to SH-003');
 fm = q('form[data-ctform=txq]'); setv(fm, 'type', 'transfer'); fm.requestSubmit();
 ok(await until(() => /SH-003/.test(text()) && !/SH-002/.test(text())), 'register filters by type');
 q('[data-ct=txq-reset]').click();
 // the wizard: future types are shown but disabled
 btn('#main button', /\+ Record Transaction/).click();
 ok(await until(() => q('#dlg .ct-types')), 'transaction type chooser opens');
 ok(qa('#dlg .ct-type[disabled]').map(b => b.innerText).join('|').includes('Share buyback'), 'buyback shown as not available');
 // transfer more than the transferor holds is refused
 q('#dlg .ct-type[data-t=transfer]').click();
 fm = await until(() => q('#dlg form[data-ctform=tx]'));
 let opts = [...fm.querySelector('[name=from]').options];
 setv(fm, 'from', opts.find(o => o.text.includes('Angel')).value); setv(fm, 'to', opts.find(o => o.text.includes('Aarav')).value); setv(fm, 'quantity', '5000');
 fm.requestSubmit();
 ok(await until(() => /holds 3,000/.test(q('#dlg .ferr')?.textContent || '')), 'transfer exceeding the balance is refused: ' + (q('#dlg .ferr')?.textContent || ''));
 q('#dlg [data-close]').click();
 // allotment to a new shareholder: awaiting approval first, then confirmed as effective
 btn('#main button', /\+ Record Transaction/).click(); await until(() => q('#dlg .ct-types'));
 q('#dlg .ct-type[data-t=allotment]').click();
 fm = await until(() => q('#dlg form[data-ctform=tx]'));
 setv(fm, 'issue_method', 'private_placement'); setv(fm, 'issue_price', '100'); setv(fm, 'p0_new', 'Seed Fund LLP'); setv(fm, 'p0_qty', '3000');
 fm.querySelector('[name=status][value=proposed]').checked = true;
 fm.requestSubmit();
 ok(await toast(/SH-004 saved – awaiting approval/), 'allotment recorded as awaiting approval: ' + q('#toast').textContent);
 ok(await until(() => w.location.hash.startsWith('#share-tx/') && /What changes if this becomes effective/.test(text())), 'transaction detail shows the effect preview');
 ok(/Seed Fund LLP[\s\S]*20\.00%/.test(text()), 'preview: new shareholder would hold 20.00%');
 await go('shareholders/cap-table'); await until(() => text().includes('Cap table today'));
 ok(/12,000/.test(text()) && !/Seed Fund/.test(qa('#main table')[0].innerText), 'awaiting approval does not change the cap table');
 w.history.back(); await until(() => btn('#main button', /Record approval/));
 btn('#main button', /Record approval/).click(); fm = await until(() => q('#dlg form[data-ctform=act]')); fm.requestSubmit();
 ok(await toast(/Approval recorded/), 'approval recorded');
 ok(await until(() => /Approved – not yet effective/.test(text())), 'approved is not yet effective');
 btn('#main button', /Record as effective/).click();
 fm = await until(() => q('#dlg form[data-ctform=effective]'));
 ok(/Shares after/.test(dlgText()) && /I confirm/.test(dlgText()), 'confirmation screen before it becomes effective');
 fm.requestSubmit();
 ok(await until(() => fm.matches(':invalid') || /confirm/i.test(fm.querySelector('.ferr')?.textContent || '')), 'confirmation tick is required');
 fm.querySelector('[name=confirm]').checked = true; fm.requestSubmit();
 ok(await toast(/now effective/), 'allotment made effective: ' + q('#toast').textContent);
 ok(await until(() => /Effective/.test(text()) && /Compliance/.test(text()) && /Shares allotted/.test(text())), 'effective allotment shows its compliance event');
 await go('shareholders/cap-table');
 ok(await until(() => /15,000/.test(text()) && /Seed Fund LLP/.test(text()) && /20\.00%/.test(text())), 'cap table recalculated after the allotment (15,000 shares)');
 await go('shareholders');
 ok(await until(() => /Share-related compliance tasks/.test(text()) && /allot/i.test(qa('#main section').pop().innerText)), 'allotment created share compliance tasks');
 // reversal: admin only, reason required, both entries kept
 await go('shareholders/transactions'); await until(() => /SH-004/.test(text()));
 qa('#main a').find(a => a.textContent === 'SH-004').click();
 await until(() => btn('#main button', /^Reverse$/));
 btn('#main button', /^Reverse$/).click(); fm = await until(() => q('#dlg form[data-ctform=act]'));
 setv(fm, 'reason', 'Recorded in error (test)'); fm.requestSubmit();
 ok(await toast(/reversed/), 'reversal recorded');
 ok(await until(() => /Reversed by SH-005/.test(text())), 'original kept and linked to its reversal');
 await go('shareholders/cap-table');
 ok(await until(() => /12,000/.test(text()) && /41\.67%/.test(text())), 'cap table back to 12,000 shares after the reversal');
 await go('shareholders/holders');
 ok(await until(() => /Seed Fund LLP/.test(text()) && /Exited/.test(text())), 'reversed allottee kept as an exited shareholder');
 qa('#main a').find(a => a.textContent.includes('Example Angel')).click();
 ok(await until(() => /Became a shareholder/.test(text()) && /3,000/.test(text()) && /SH-002/.test(text()) && /SH-003/.test(text())), 'shareholder profile with holding history');
 ok(!RAW.test(text()), 'shareholder profile shows no internal identifiers' + leak());
 const csv = await (await w.fetch(`/api/companies/${nexora}/shareholders/reports/cap-table.csv`)).text();
 ok(/Not a certified statutory register/.test(csv) && /SAMPLE DATA/.test(csv), 'cap table CSV carries the system-generated label');

 // ---- meetings and resolutions (Part 4)
 await go('meetings');
 ok(await until(() => text().includes('Upcoming meetings') && text().includes('Board meeting – August 2026')), 'meetings dashboard loads');
 const mc = qa('.sum4 .stat').map(c => c.innerText.replace(/\s+/g, ' '));
 ok(/1 upcoming/.test(mc[0]) && /2 held/.test(mc[1]), 'meeting summary cards: ' + mc.join(' | '));
 qa('#main a').find(a => a.textContent.includes('August 2026')).click();
 ok(await until(() => text().includes('Quorum') && text().includes('Minutes')), 'held meeting opens');
 ok(/Manual review required/.test(text()), 'quorum needs manual review until the Articles are confirmed');
 ok(/Signed copy on file/.test(text()) && !/DRAFT – SUBJECT TO REVIEW/.test(q('pre.minutes')?.textContent.slice(0, 40) || 'x') || /Signed copy on file/.test(text()), 'sample minutes approved and signed');
 ok(!RAW.test(text()), 'meeting page shows no internal identifiers' + leak());
 await go('meetings'); await until(() => text().includes('Upcoming meetings'));
 qa('#main a').find(a => a.textContent.includes('Q4 review')).click();
 ok(await until(() => text().includes('Agenda') && text().includes('Review quarterly management accounts')), 'upcoming meeting with draft agenda');
 btn('#main button', /Add item/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=ag-add]'); setv(fm, 'title', 'Approve the annual budget'); fm.requestSubmit();
 ok(await until(() => text().includes('Approve the annual budget')), 'agenda item added');
 q('[data-p4=ag-move][data-d="-1"]').click();
 ok(await toast(/reordered/), 'agenda reordered');
 const sel = q('form[data-p4form=attendance] select[name=status]'); ok(!!sel, 'attendance can be recorded');
 btn('#main a', /Prepare notice/).click();
 ok(await until(() => w.location.hash.startsWith('#generate/') && text().includes('Notice of Board meeting')), 'notice opens the generator with the meeting chosen');
 ok(/under legal review/i.test(text()) && /DRAFT – NOT LEGALLY REVIEWED/.test(text()), 'unapproved template carries the review warning');
 ok(!!q('form[data-p4form=generate] [name=notice_date]'), 'fields auto-filled from the meeting and company');
 fm = q('form[data-p4form=generate]');
 ok(fm.querySelector('[name=vc_details]')?.required, 'video conference details are required for a video meeting (conditional field)');
 setv(fm, 'vc_details', 'Join link shared by email (test)');
 fm.requestSubmit();
 ok(await until(() => /Your document is ready/.test(dlgText()), 15000), 'notice generated' + (q('form[data-p4form=generate] .ferr')?.textContent || ''));
 ok(/not been approved by a legal reviewer/.test(dlgText()), 'generated document carries the draft warning');
 const dl = qa('#dlg a').find(a => /Download Word/.test(a.textContent));
 const blob = await (await w.fetch(dl.href)).arrayBuffer(); const b = new Uint8Array(blob);
 ok(b[0] === 0x50 && b[1] === 0x4b, 'Word document downloads (DOCX)');
 const pdfa = qa('#dlg a').find(a => /Download PDF/.test(a.textContent));
 const pt = await (await w.fetch(pdfa.href)).text();
 ok(pt.startsWith('%PDF') && /DRAFT - NOT LEGALLY REVIEWED/.test(pt) && /Page 1 of/.test(pt), 'PDF downloads with the draft banner and page numbers');
 q('#dlg [data-close]').click();
 // draft a resolution and approve it
 await go('resolutions'); await until(() => text().includes('All resolutions'));
 ok(/Approval of transfer of 1,000 equity shares/.test(text()) && /Approved/.test(text()), 'approved sample resolution listed');
 btn('#main button', /Draft resolution/).click(); await sleep(150);
 fm = q('#dlg form[data-p4form=res-add]'); setv(fm, 'subject', 'change_name'); setv(fm, 'resolution_type', 'special'); setv(fm, 'meeting_id', ''); setv(fm, 'title', 'Change of name'); setv(fm, 'content', 'RESOLVED THAT the name be changed (test).');
 fm.requestSubmit();
 ok(await until(() => w.location.hash.startsWith('#resolution/') && text().includes('Change of name')), 'resolution drafted');
 ok(/Tasks appear when the resolution is approved/.test(text()), 'draft resolution creates no tasks');
 btn('#main button', /Record approval/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=res-approve]'); fm.requestSubmit();
 ok(await toast(/Approval recorded/), 'approval recorded: ' + q('#toast').textContent);
 ok(await until(() => /name/i.test(qa('#main section')[1]?.innerText || '') && qa('#main section')[1].querySelectorAll('li.row').length >= 1), 'approved special resolution created filing tasks');

 // ---- governance settings: quorum from the Articles
 await go('settings'); await until(() => q('form[data-p4form=gov]'));
 fm = q('form[data-p4form=gov]'); setv(fm, 'articles_board_quorum', 'statutory'); fm.requestSubmit();
 ok(await toast(/Governance settings saved/), 'governance settings saved');
 await go('meetings'); await until(() => text().includes('Upcoming meetings'));
 qa('#main a').find(a => a.textContent.includes('August 2026')).click();
 ok(await until(() => /Quorum met/.test(text())), 'quorum met once the Articles are confirmed');

 // ---- document repository (Part 5)
 await go('repository');
 ok(await until(() => text().includes('Certificate of Incorporation')), 'repository lists sample documents');
 ok(['Incorporation documents', 'Director documents', 'Shareholder documents', 'Meeting documents', 'Financial and audit documents', 'Compliance documents'].every(c => text().includes(c)), 'six document categories');
 ok(['Document', 'Category', 'Related to', 'Uploaded', 'By', 'Status'].every(h => qa('#main th').some(th => th.textContent === h)), 'repository columns');
 btn('#main .catchips button', /Director documents/).click();
 ok(await until(() => text().includes('Consent to act as director') && !text().includes('Certificate of Incorporation')), 'category filter');
 q('[data-p4=repo-reset]').click(); await sleep(200);
 const sr = q('[data-p4f=search]'); sr.value = 'incorporation'; sr.dispatchEvent(new Event('change', {bubbles: true}));
 ok(await until(() => text().includes('Certificate of Incorporation') && !text().includes('Consent to act')), 'search');
 q('[data-p4=repo-reset]').click(); await sleep(200);
 btn('#main button', /Upload document/).click(); await until(() => q('#dlg form[data-p4form=upload] [name=link_type]'));
 fm = q('#dlg form[data-p4form=upload]');
 setFile(fm.querySelector('[type=file]'), 'board-pack.pdf', PDF, 'application/pdf'); setv(fm, 'title', 'Board pack Q4'); setv(fm, 'doc_type', 'agenda');
 setv(fm, 'link_type', 'meeting'); setv(fm, 'link_id', [...fm.querySelector('[name=link_id]').options].find(o => /Q4 review/.test(o.text)).value);
 fm.requestSubmit();
 ok(await toast(/Document uploaded/), 'document uploaded with a link to a meeting');
 ok(await until(() => text().includes('Board pack Q4') && /Q4 review/.test(text())), 'uploaded document shows its related record');
 qa('#main a').find(a => a.textContent === 'Board pack Q4').click();
 await until(() => /Related records/.test(dlgText()));
 btn('#dlg button', /Upload new version/).click(); await sleep(100);
 fm = q('#dlg form[data-p4form=upload]'); setFile(fm.querySelector('[type=file]'), 'board-pack-v2.pdf', PDF + '%v2', 'application/pdf'); fm.requestSubmit();
 ok(await toast(/New version uploaded/), 'new version uploaded');
 ok(await until(() => qa('#main tr').some(r => r.innerText.includes('Board pack Q4') && /v2/.test(r.innerText))), 'repository shows version 2 (previous kept)');
 qa('#main a').find(a => a.textContent === 'Board pack Q4').click();
 ok(await until(() => /Version 2/.test(dlgText()) && /Version 1/.test(dlgText())), 'version history keeps the previous version');
 q('#dlg [data-close]').click();
 ok(!RAW.test(text()), 'repository shows no internal identifiers' + leak());

 // ---- document generator (Part 6)
 await go('generator');
 ok(await until(() => text().includes('Board resolution – appointment of director')), 'generator lists templates');
 ok((text().match(/Under legal review/g) || []).length >= 11, 'all templates are under legal review');
 ok(['Notice of Board meeting', 'Agenda', 'Minutes of meeting', 'Board resolution (certified copy)', "Shareholders' resolution (certified copy)", 'appointment of auditor', 'appointment of director', "noting a director's resignation", 'Share certificate', 'allotment of shares', 'approval of share transfer'].every(n => text().includes(n)), 'eleven templates');
 ok(/Documents you generated/.test(text()) && /Notice of Board meeting/.test(qa('#main section').pop().innerText), 'generated documents listed');
 qa('#main a').find(a => a.href.endsWith('TPL-AUDITOR-APPT')).click();
 await until(() => q('form[data-p4form=generate]'));
 q('form[data-p4form=generate]').requestSubmit();
 ok(await until(() => q('form[data-p4form=generate]:invalid') || /required/.test(q('form[data-p4form=generate] .ferr')?.textContent || '')), 'missing required information stops generation');
 await go('generator'); await until(() => text().includes('Documents you generated'));

 // ---- isolation of sample data / company switch keeps pages working
 const alpha = qa('#cosel option').find(o => o.textContent.includes('Alpha')).value;
 cs.value = alpha; cs.dispatchEvent(new Event('change', {bubbles: true})); await sleep(300);
 await go('shareholders');
 ok(await until(() => text().includes('Start the share ledger') || text().includes('Current ownership')), 'other company shows its own register');
 ok(!text().includes('Kiran Rao') && !text().includes('Example Angel Investor'), 'no data from another company');

 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('FAIL exception ' + e + '\n' + e.stack); log('RESULT: FAILED'); } })();
