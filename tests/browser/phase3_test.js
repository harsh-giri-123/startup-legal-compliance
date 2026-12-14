/* End-to-end test of Phase 3 compliance management through the real UI and server (see run_phase3_test.sh). */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('[data-auth=sso]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(200); };
const setv = (form, name, v) => { form.querySelector(`[name="${name}"]`).value = v; };
const text = () => q('#main').innerText;
const leak = () => { const m = text().match(RAW); return m ? ` (found "${text().slice(Math.max(0, m.index - 40), m.index + 30)}")` : ''; };
const RAW = /\b(OB|DL|TH|SRC|PEN)-[A-Z0-9]+|decision_tree|period_key|\{"|legal_obligation_id|\b[0-9a-f]{32}\b/;
const PDF = '%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n';
const setFile = (input, name, body, type) => { const dt = new w.DataTransfer(); dt.items.add(new w.File([body], name, {type})); input.files = dt.files; };
(async () => { try {
 await boot('home');
 const email = `p3${Date.now()}@example.com`;
 ok(await signIn(email, 'Phase Three', 'home'), 'signed in'); await createOrganisation('Phase Three Org');
 let fm;
 await go('settings');
 await until(() => q('[data-p2=sample][data-kind=load]'));
 q('[data-p2=sample][data-kind=load]').click(); await sleep(100); q('[data-p2=sample-go]').click();
 ok(await until(() => qa('#cosel option').length >= 3, 15000), 'sample data loaded');
 const nexora = qa('#cosel option').find(o => o.textContent.includes('Nexora')).value;
 const alpha = qa('#cosel option').find(o => o.textContent.includes('Alpha')).value;

 // ---- navigation (Part 14)
 await go('home');
 const labels = qa('#nav a').map(a => a.textContent.replace(/\d+$/, '').trim());
 // Phase 4 (Part 10) extended the Phase 3 navigation; the compliance pages keep their names
 ok(JSON.stringify(labels) === JSON.stringify(['Home', 'Company Overview', 'Directors', 'Shareholders', 'Meetings', 'Resolutions', 'Corporate Events', 'Document Repository', 'Document Generator', 'My Compliance', 'Compliance Calendar', 'Compliance History', 'Organisation settings', 'Settings']), 'navigation matches the required structure: ' + labels.join(', '));
 ok(qa('#nav h4').map(h => h.textContent).join('|') === 'My company|Governance|Documents|Compliance', 'navigation group headings');

 // ---- dashboard (Part 4)
 ok(await until(() => text().includes('What Needs Your Attention') && text().includes('Compliance progress')), 'dashboard loads');
 ok(q('#main .demo') || q('.banner.demo'), 'demo banner shown for sample company');
 const cards = qa('.sum4 .stat'); ok(cards.length === 4 && /need action/i.test(cards[0].innerText) && /due in the next 30 days/i.test(cards[1].innerText) && /overdue/i.test(cards[2].innerText) && /completed/i.test(cards[3].innerText), 'four summary cards');
 ok(!!q('[role=progressbar]') && text().includes('How we calculate this'), 'progress indicator with its method');
 const att = qa('#attn tbody tr');
 ok(att.length >= 1 && att.length <= 5, `attention list has 1-5 tasks (${att.length})`);
 ok([...att].every(li => li.innerText.includes('View Details')) && [...att].some(li => li.innerText.includes('Update Status')), 'View Details / Update Status actions');
 ok(['Obligation', 'Category', 'Due date', 'Assigned to', 'Status', 'Priority'].every(h => qa('#attn th').some(th => th.textContent === h)), 'obligations table columns');
 ok(text().includes('Compliance Overview') && /DEMO ENVIRONMENT/.test(q('.banner.demo').innerText), 'Compliance Overview heading and demo environment indicator');
 ok(['Upcoming Deadlines', 'Recently Completed', 'Overdue', 'Quick Access to Documents', 'View All Compliance Tasks'].every(s => text().includes(s)), 'dashboard sections');
 ok(!RAW.test(text()), 'dashboard shows no internal identifiers' + leak());
 const catSel = q('.filters select[data-p3f=category]'); catSel.value = 'annual'; catSel.dispatchEvent(new Event('change', {bubbles: true}));
 ok(await until(() => q('.filters select[data-p3f=category]')?.value === 'annual' && text().includes('Clear filters') && q('.sum4')), 'dashboard category filter');
 q('[data-p3=reset]').click(); await sleep(200);
 // Update Status from the attention list
 const ub = await until(() => q('[data-p3=status]')); ub.click(); await sleep(100);
 fm = q('#dlg form[data-p3form=status]'); fm.querySelector('[name=status]').value = 'in_progress'; fm.requestSubmit();
 ok(await until(() => /Status updated/.test(q('#toast').textContent)), 'status updated from the dashboard');

 // ---- legacy routes
 await go('obligations'); ok(await until(() => w.location.hash === '#compliance' && text().includes('My Compliance')), 'old "My obligations" link goes to My Compliance');
 await go('deadlines'); ok(await until(() => w.location.hash === '#calendar'), 'old deadlines link goes to the calendar');

 // ---- My Compliance (Part 5)
 await go('compliance');
 ok(await until(() => qa('table.tasks tbody tr').length > 3), 'My Compliance table');
 ok(qa('table.tasks th').map(t => t.textContent.trim()).join('|') === 'Task|Category|Due|Priority|Status|Action', 'table columns');
 ok(!RAW.test(text()), 'My Compliance shows no internal identifiers' + leak());
 const st = q('.filters select[data-p3f=status]'); st.value = 'completed'; st.dispatchEvent(new Event('change', {bubbles: true}));
 ok(await until(() => qa('table.tasks tbody tr').length >= 1 && qa('table.tasks tbody tr').every(r => r.innerText.includes('Completed'))), 'status filter: completed');
 q('[data-p3=reset]').click(); await sleep(150);
 const st2 = q('.filters select[data-p3f=status]'); st2.value = 'open'; st2.dispatchEvent(new Event('change', {bubbles: true}));
 await until(() => qa('table.tasks tbody tr').length > 1);

 // ---- task detail (A–E), evidence, completion, reopen
 let target = null;
 for (const a of qa('table.tasks tbody a.tl')){
  w.location.hash = a.getAttribute('href').slice(1);
  await until(() => text().includes('Activity History'));
  if (q('[data-p3=complete]') && text().includes('Before marking this complete')){ target = w.location.hash; break; }
  await go('compliance'); await until(() => qa('table.tasks tbody tr').length > 1);
 }
 ok(!!target, 'found an open task that needs evidence');
 const t = text();
 ok(['Task details', 'What You Need to Do', 'Documents', 'Legal Details', 'Activity History'].every(s => t.includes(s)), 'task page sections A–E');
 ok(t.includes('We do not file anything with the Ministry of Corporate Affairs'), 'task page says the platform does not file with the government');
 q('details summary').click(); await sleep(50);
 ok(!RAW.test(text()) && text().includes('How the date was worked out') || text().includes('Why it applies'), 'legal details expand without internal identifiers');
 ok(!RAW.test(text()), 'task page shows no internal identifiers' + leak());
 q('[data-p3=complete]').click(); await sleep(100);
 ok(q('#dlg').open && q('#dlg button.pri').disabled && q('#dlg').innerText.includes('not'), 'completion blocked until evidence is uploaded, and says it is not an MCA confirmation');
 q('#dlg [data-close]').click();
 const up = q('form[data-p3form=upload]');
 setFile(up.querySelector('input[type=file]'), 'notes.pdf', 'just text, not a pdf', 'application/pdf'); up.requestSubmit();
 ok(await until(() => up.querySelector('.ferr').textContent.length > 5), 'fake PDF rejected by content check: ' + up.querySelector('.ferr').textContent.trim());
 const up2 = q('form[data-p3form=upload]');
 setFile(up2.querySelector('input[type=file]'), 'evidence.pdf', PDF, 'application/pdf'); setv(up2, 'description', 'Signed copy'); up2.requestSubmit();
 ok(await until(() => /Document uploaded/.test(q('#toast').textContent) && text().includes('evidence.pdf')), 'PDF evidence uploaded');
 const prev = q('a[href*="/preview"]'); const pr = await fetch(prev.getAttribute('href'));
 ok(pr.ok && pr.headers.get('content-type') === 'application/pdf' && /inline/.test(pr.headers.get('content-disposition')), 'evidence preview served privately');
 q('[data-p3=complete]').click(); await sleep(100);
 ok(!q('#dlg button.pri').disabled, 'completion allowed once evidence exists');
 fm = q('#dlg form[data-p3form=complete]'); setv(fm, 'filing_reference', 'SRN-TEST-1'); fm.requestSubmit();
 ok(await until(() => text().includes('Reported by your team') && text().includes('not a government filing confirmation')), 'completion recorded as user-reported, not as a filing confirmation');
 ok(text().includes('SRN-TEST-1'), 'filing reference recorded as entered');
 q('[data-p3=reopen]').click(); await sleep(100);
 fm = q('#dlg form[data-p3form=reopen]'); fm.requestSubmit(); await sleep(150);
 ok(q('#dlg').open, 'reopen requires a reason');
 setv(fm, 'reason', 'Wrong date entered'); fm.requestSubmit();
 ok(await until(() => text().includes('Reopened') && text().includes('Wrong date entered')), 'reopen recorded in the activity history');
 q('[data-p3=note]').click(); await sleep(100); fm = q('#dlg form[data-p3form=note]'); setv(fm, 'reason', 'Waiting on the CA'); fm.requestSubmit();
 ok(await until(() => text().includes('Waiting on the CA')), 'note added');
 q('[data-p3=assign]').click(); await sleep(100); fm = q('#dlg form[data-p3form=assign]');
 const opt = [...fm.querySelectorAll('option')].find(o => o.value.startsWith('director:')); fm.querySelector('[name=who]').value = opt.value; fm.requestSubmit();
 ok(await until(() => text().includes('Assigned to') && /Assignment saved/.test(q('#toast').textContent)), 'task assigned to a director');

 // ---- calendar (Part 7)
 await go('calendar');
 ok(await until(() => q('.month') && qa('.month .cell:not(.pad)').length >= 28), 'monthly calendar is the default view');
 ok(['Overdue', 'Due soon', 'Upcoming', 'Completed', 'Not required'].every(s => q('.calleg').innerText.includes(s)), 'colour legend');
 ok(text().includes('Coming up'), 'upcoming panel grouped by month');
 for (let i = 0; i < 12 && !q('.chipev'); i++){ q('[data-p3=calmove][data-d="1"]').click(); await until(() => q('.month'), 3000); await sleep(200); }
 const chip = q('.chipev'); ok(!!chip, 'calendar shows task events');
 if (chip){ chip.click(); ok(await until(() => /^#task\//.test(w.location.hash) && text().includes('What You Need to Do')), 'calendar events open the task'); await go('calendar'); }
 q('[data-p3=calview][data-v=year]').click(); ok(await until(() => qa('.year .ym').length === 12), 'yearly view');
 q('[data-p3=calview][data-v=list]').click(); ok(await until(() => !q('.year') && !q('.month')), 'list view');
 for (const [k, ct] of [['csv', 'text/csv'], ['ics', 'text/calendar'], ['pdf', 'application/pdf']]){
  const a = q(`a[href*="export.${k}"]`); const r = await fetch(a.getAttribute('href')); const b = await r.text();
  ok(r.ok && r.headers.get('content-type').startsWith(ct) && (k !== 'ics' || b.includes('BEGIN:VCALENDAR')) && (k !== 'pdf' || b.startsWith('%PDF')), `export ${k.toUpperCase()}`);
 }

 // ---- history (Part 11), documents (Part 8)
 await go('history');
 ok(await until(() => text().includes('Compliance History') && text().includes('Reopened') && text().includes('Wrong date entered')), 'Compliance History lists who did what and why');
 ok(!RAW.test(text()), 'history shows no internal identifiers' + leak());
 await go('my-documents');
 ok(await until(() => w.location.hash === '#repository' && text().includes('evidence.pdf')), 'My Documents (now the Document Repository) lists uploaded evidence');

 // ---- notifications (Part 9) and settings
 ok(!!q('#bell'), 'notification centre link in the sidebar');
 await go('notifications');
 ok(await until(() => text().includes('Notifications') && qa('.notif li').length >= 1), 'notification centre lists notifications');
 if (q('[data-p3=readall]')){ q('[data-p3=readall]').click(); ok(await until(() => !q('#bell .n')), 'mark all as read clears the unread count'); }
 await go('settings');
 ok(await until(() => q('form[data-p3form=prefs]') && text().includes('Team access')), 'settings has notification preferences and team access');
 fm = q('form[data-p3form=prefs]'); setv(fm, 'due_soon_days', '14'); setv(fm, 'reminder_days', '20, 5'); fm.requestSubmit();
 ok(await until(() => /Notification settings saved/.test(q('#toast').textContent)), 'notification preferences saved');
 fm = q('form[data-p3form=prefs]'); setv(fm, 'reminder_days', '0, 500'); fm.requestSubmit();
 ok(await until(() => fm.querySelector('.ferr').textContent.includes('between 1 and 180')), 'invalid reminder days rejected');
 await go('home');
 ok(await until(() => /due in the next 14 days/i.test(text())), 'due-soon window follows the preference');

 // ---- Alpha: simulated completions
 const cs = q('#cosel'); cs.value = alpha; cs.dispatchEvent(new Event('change', {bubbles: true}));
 await go('compliance');
 const s3 = await until(() => q('.filters select[data-p3f=status]')); s3.value = 'completed'; s3.dispatchEvent(new Event('change', {bubbles: true}));
 ok(await until(() => text().includes('Simulated')), 'sample completions are labelled as simulated');

 // ---- security: another company's task id is refused
 const other = await fetch(`/api/companies/${nexora}/tasks/${'0'.repeat(32)}`); ok(other.status === 404, 'unknown task id refused');
 const jobs = await fetch('/api/admin/jobs'); ok(jobs.status === 404, 'jobs admin API refused for a founder');
 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('ERROR ' + e.stack); log('RESULT: ERROR'); } })();
