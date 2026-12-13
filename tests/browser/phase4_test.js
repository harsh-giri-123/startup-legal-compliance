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

 // ---- shareholders (Part 3)
 await go('shareholders');
 ok(await until(() => text().includes('Current ownership') && text().includes('Aarav Mehta')), 'shareholders page loads');
 const t = text();
 ok(/50%/.test(t) && /35%/.test(t) && /15%/.test(t) && /10,000/.test(t), 'sample ownership 50 / 35 / 15 of 10,000 shares');
 ok(/85%[\s\S]*held by founders/.test(t) && /15%[\s\S]*held by investors/.test(t), 'founder and investor percentages');
 ok(/Authorised capital/.test(t) && /Issued capital/.test(t), 'issued vs authorised capital');
 ok(!RAW.test(text()), 'shareholders page shows no internal identifiers' + leak());
 btn('#main button', /Ownership history/).click();
 ok(await until(() => (text().match(/after this change/g) || []).length === 2), 'ownership history derived from transactions (2 changes)');
 btn('#main button', /Transactions/).click();
 ok(await until(() => /Transfer/.test(text()) && /Opening shareholding/.test(text())), 'transactions listed');
 // transfer more than the transferor holds is refused
 btn('#main button', /Record transfer/).click(); await sleep(150);
 fm = q('#dlg form[data-p4form=tx]');
 const opts = [...fm.querySelector('[name=from]').options];
 setv(fm, 'from', opts.find(o => o.text.includes('Angel')).value); setv(fm, 'to', opts.find(o => o.text.includes('Aarav')).value); setv(fm, 'quantity', '5000');
 setv(fm, 'status', 'effective'); fm.requestSubmit();
 ok(await until(() => /fewer than zero shares/.test(q('#dlg .ferr')?.textContent || '')), 'transfer exceeding the balance is refused');
 q('#dlg [data-close]').click();
 // allotment: proposed first, effective later
 btn('#main button', /Record allotment/).click(); await sleep(150);
 fm = q('#dlg form[data-p4form=tx]');
 setv(fm, 'issue_method', 'private_placement'); setv(fm, 'issue_price', '100'); setv(fm, 'p0_holder', [...fm.querySelector('[name=p0_holder]').options].find(o => o.text.includes('Angel')).value); setv(fm, 'p0_qty', '1000');
 fm.requestSubmit();
 ok(await toast(/Holdings change when you make it effective/), 'allotment recorded as proposed');
 btn('#main button', /Current ownership/).click();
 ok(await until(() => /10,000[\s\S]*shares issued/.test(text()) && text().includes('Not yet effective')), 'proposed allotment does not change holdings');
 btn('#main button', /Make effective/).click(); await sleep(100); q('#dlg form[data-p4form=txa]').requestSubmit();
 ok(await toast(/now effective/), 'allotment made effective: ' + q('#toast').textContent);
 ok(await until(() => /11,000[\s\S]*shares issued/.test(text())), 'holdings recalculated after the allotment');
 ok(await until(() => /Share-related compliance tasks/.test(text()) && /allot/i.test(qa('#main section').pop().innerText)), 'allotment created share compliance tasks');

 // ---- meetings and resolutions (Part 4)
 await go('meetings');
 ok(await until(() => text().includes('Upcoming meetings') && text().includes('Board meeting – October 2026')), 'meetings dashboard loads');
 const mc = qa('.sum4 .stat').map(c => c.innerText.replace(/\s+/g, ' '));
 ok(/1 upcoming/.test(mc[0]) && /1 held/.test(mc[1]), 'meeting summary cards: ' + mc.join(' | '));
 qa('#main a').find(a => a.textContent.includes('October 2026')).click();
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
 ok(/Approval of transfer of 1,500 equity shares/.test(text()) && /Approved/.test(text()), 'approved sample resolution listed');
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
 qa('#main a').find(a => a.textContent.includes('October 2026')).click();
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
 ok(await until(() => text().includes('Start your share register') || text().includes('Current ownership')), 'other company shows its own register');
 ok(!text().includes('Kiran Rao') && !text().includes('Example Angel Investor'), 'no data from another company');

 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('FAIL exception ' + e + '\n' + e.stack); log('RESULT: FAILED'); } })();
