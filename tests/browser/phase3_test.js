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
const WS_due = r => { if (!r.querySelector('.dd small')) return null; const t = r.querySelector('.dd .due')?.textContent || ''; const m = t.match(/(\d{1,2}) (\w{3}) (\d{4})/); return m ? new Date(`${m[2]} ${m[1]}, ${m[3]}`).toISOString().slice(0, 10) : null; };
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
 ok(await until(() => text().includes('Compliance obligations') && text().includes('Compliance progress') && q('#attn tbody tr')), 'dashboard loads');
 ok(q('#main .demo') || q('.banner.demo'), 'demo banner shown for sample company');
 ok(q('.phead h1')?.textContent === 'Compliance' && /DEMO ENVIRONMENT/.test(q('.banner.demo').innerText), 'compact page header and demo environment indicator');
 ok(/Company/.test(q('.pctx').innerText) && /All financial years/.test(q('.pctx').innerText), 'header shows company and financial year');
 const mets = qa('.band .met');
 ok(mets.length === 5 && ['Total obligations', 'Need action', 'Due soon', 'Overdue', 'Completed'].every((l, i) => mets[i].querySelector('span').textContent === l) && /next 30 days/.test(mets[2].title), 'five summary metrics');
 ok(!!q('[role=progressbar]') && text().includes('How we calculate this') && /% complete/.test(q('.prog2').innerText), 'progress indicator with its method');
 // counts on the page are the server's, unchanged
 const cid0 = q('#cosel').value;
 const dj = await (await w.fetch(`/api/companies/${cid0}/dashboard`)).json(), tj = await (await w.fetch(`/api/companies/${cid0}/tasks`)).json();
 const mv = mets.map(m => +m.querySelector('b').textContent);
 ok(JSON.stringify(mv) === JSON.stringify([dj.total, dj.counts.action_required, dj.counts.due_soon, dj.counts.overdue, dj.counts.completed]), `metrics equal the dashboard API (${mv.join(',')})`);
 ok(q('.prog2 .ph b').textContent === `${dj.progress.percent}% complete` && q('.pcnt').textContent.startsWith(`${dj.progress.completed} of ${dj.progress.relevant} `), 'progress equals the dashboard API');
 ok(qa('#attn tbody tr').length === tj.tasks.length && tj.tasks.length === dj.total, `table lists every task the server returned (${tj.tasks.length})`);
 ok(JSON.stringify(qa('#attn th').map(th => th.textContent.trim()).filter(Boolean)) === JSON.stringify(['Obligation', 'Category', 'Due date', 'Assignee', 'Priority', 'Status', 'Actions']), 'obligations table columns');
 ok(!text().includes('View Details') && !qa('#attn tbody button').some(b => /Update Status/i.test(b.textContent)) && qa('#attn tbody tr').every(r => r.querySelector('.rmb')), 'no per-row buttons: one actions menu per row');
 ok(['Upcoming deadlines', 'Recently completed', 'Recent documents', 'View all obligations', 'Export'].every(s => text().includes(s)), 'dashboard sections and actions');
 ok(q('.xm a[href*="/calendar/export.csv"]') && q('.xm a[href*="/calendar/export.pdf"]'), 'export uses the existing export endpoints');
 ok(!RAW.test(text()), 'dashboard shows no internal identifiers' + leak());
 // sorting: by default what needs doing comes first (status, then due date)
 ok(q('[data-p3=sort][data-k=status]').closest('th').getAttribute('aria-sort') === 'ascending' && !/Completed|Not required/.test(q('#attn tbody tr td[data-l=Status]').innerText), 'default order: open work first');
 q('[data-p3=sort][data-k=due]').click();
 ok(await until(() => q('[data-p3=sort][data-k=due]')?.closest('th').getAttribute('aria-sort') === 'ascending'), 'sort by due date: ascending');
 const dues = qa('#attn tbody tr').map(r => WS_due(r)).filter(Boolean);
 ok(dues.every((v, i) => !i || dues[i - 1] <= v), 'rows ordered by due date');
 q('[data-p3=sort][data-k=due]').click(); await sleep(50);
 ok(q('[data-p3=sort][data-k=due]').closest('th').getAttribute('aria-sort') === 'descending', 'second click: descending');
 q('[data-p3=sort][data-k=due]').click(); await sleep(50);
 q('[data-p3=sort][data-k=priority]').click(); await sleep(50);
 const prs = qa('#attn tbody tr .prio').map(x => ({High: 0, Medium: 1, Low: 2})[x.textContent]);
 ok(prs.every((v, i) => !i || prs[i - 1] <= v), 'sort by priority');
 q('[data-p3=sort][data-k=priority]').click(); q('[data-p3=sort][data-k=priority]').click(); await sleep(50);
 // search narrows rows only; the counts stay the server's
 const sq = q('#wsq'); sq.value = 'zzzz-no-such'; sq.dispatchEvent(new Event('input', {bubbles: true}));
 ok(await until(() => text().includes('No obligations match these filters.') && d.activeElement === q('#wsq')), 'search with no match keeps focus in the box');
 ok(+q('.band .met b').textContent === dj.total, 'search does not change the summary');
 const first = tj.tasks[0].title; const sq2 = q('#wsq'); sq2.value = first.slice(0, 12); sq2.dispatchEvent(new Event('input', {bubbles: true}));
 ok(await until(() => qa('#attn tbody tr').length >= 1 && qa('#attn tbody tr').every(r => r.innerText.toLowerCase().includes(first.slice(0, 12).toLowerCase()))), 'search narrows the table');
 q('[data-p3=reset]').click(); await sleep(150);
 ok(q('#wsq').value === '' && qa('#attn tbody tr').length === dj.total, 'Clear filters resets the search');
 // needs attention view: the server's ranked list
 q('[data-p3=wsview][data-v=attn]').click();
 ok(await until(() => { const n = qa('#attn tbody tr').length; return n >= 1 && n <= 5 && n === dj.attention.length; }), 'needs attention view shows the server ranking');
 q('[data-p3=wsview][data-v=all]').click(); await sleep(50);
 const catSel = q('.filters select[data-p3f=category]'); catSel.value = 'annual'; catSel.dispatchEvent(new Event('change', {bubbles: true}));
 ok(await until(() => q('.filters select[data-p3f=category]')?.value === 'annual' && text().includes('Clear filters') && q('.band') && qa('#attn tbody tr').length && qa('#attn tbody tr').every(r => r.innerText.includes('Annual compliance'))), 'dashboard category filter applies to the table');
 const dja = await (await w.fetch(`/api/companies/${cid0}/dashboard?category=annual`)).json();
 ok(+q('.band .met b').textContent === dja.total && +qa('.band .met b')[3].textContent === dja.counts.overdue, 'summary follows the filter');
 q('[data-p3=reset]').click(); await sleep(200);
 // a click on the row opens the existing task page
 await until(() => q('#attn tbody tr td.cat'));
 const href = q('#attn tbody tr').dataset.href; q('#attn tbody tr td.cat').click();
 ok(await until(() => w.location.hash === href && text().includes('Activity History')), 'row click opens the task page');
 ok(q('.tside') && /Task details/.test(q('.tside').innerText) && /Financial year/.test(q('.tside').innerText) && /Company/.test(q('.tside').innerText), 'task page: details panel with company and financial year');
 await go('home'); await until(() => q('#attn tbody tr .rmb'));
 // Update Status from the row menu
 let mb = null;
 for (const b of qa('#attn tbody tr .rmb')){ b.click(); await sleep(30); if (q('.rmenu [data-p3=status]')){ mb = b; break; } b.click(); await sleep(30); }
 ok(mb && q('.rmenu [role=menuitem]').textContent === 'Open details' && d.activeElement === q('.rmenu [role=menuitem]'), 'row menu opens with focus on its first item');
 q('.rmenu').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
 ok(!q('.rmenu') && d.activeElement === mb, 'Escape closes the row menu and returns focus');
 mb.click(); await sleep(30);
 q('.rmenu [data-p3=status]').click(); await sleep(100);
 ok(!q('.rmenu'), 'menu closes when an action is chosen');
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
 ok(await until(() => /due soon \(next 14 days\)/i.test(q('.wsc')?.textContent || '') && /next 14 days/.test(q('.met.m-amb')?.title || '')), 'due-soon window follows the preference');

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
