/* Organisations in the browser (see run_tenancy_test.sh): sign-in, first organisation, Organisation settings, invitations
   by link, company-limited access, role and permission changes, the audit log, the organisation switcher, suspension. */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 6000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('[data-auth=sso]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(250); };
const text = () => q('#main').innerText;
const toast = () => q('#toast').textContent;
const reloaded = async () => { const nw = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a') && fw; }, 10000); if (nw){ w = nw; d = w.document; await sleep(300); } return !!nw; };
const change = (el, v) => { el.value = v; el.dispatchEvent(new Event('change', {bubbles: true})); };
(async () => { try {
 const ts = Date.now(), owner = `owner${ts}@example.com`, emp = `emp${ts}@example.com`, viewer = `viewer${ts}@example.com`;
 await boot('home');
 ok(!!q('[data-auth=sso]') && !q('#orgswb') && !q('#topbar'), 'signed out: sign-in screen, no top bar or organisation switcher');
 ok(await signIn(owner, 'Owner', 'home'), 'owner signs in');
 ok(await until(() => q('form[data-tnform=create-org]')) && !q('#cosel option[value]:not([value=""]):not([value=__new])'), 'first run asks for an organisation before anything else');
 ok(await createOrganisation('Acme Advisors'), 'organisation created; the page reloads into it');
 ok(await until(() => q('#orgswn')?.textContent === 'Acme Advisors'), 'top bar shows the organisation');
 ok(!q('#orgbox:not([hidden])') && !q('#acctbox'), 'organisation and account are no longer duplicated in the sidebar');
 ok(!q('.pvflag') && /Owner/.test(q('#tacctb')?.textContent || '') && !!q('#tacctm [data-p2=logout]'), 'members get no platform-view flag; account menu shows the role and Sign out');
 ok(!!q('#tbell #bell'), 'notification bell sits in the top bar, before the account menu');
 ok((() => { const r = [...q('#topbar .tright').children].map(e => e.id || e.className); return r.indexOf('tbell') < r.indexOf('tacct') && r.indexOf('orgsw') < r.indexOf('tbell') && r[r.length - 1] === 'tacct'; })(), 'top bar order: organisation, bell, account last');
 await go('settings'); await until(() => q('[data-p2=sample][data-kind=load]'));
 q('[data-p2=sample][data-kind=load]').click(); await sleep(150); q('[data-p2=sample-go]').click();
 ok(await until(() => qa('#cosel option').length >= 3, 20000), 'owner loads the sample companies');
 const opt = re => qa('#cosel option').find(o => re.test(o.textContent));
 const nexora = opt(/Nexora/).value, alpha = opt(/Alpha/).value;
 ok(!!opt(/Add a company/), 'owner may add companies');

 ok(!!q('a[href="#org"]'), 'navigation has Organisation settings');
 await go('org');
 ok(await until(() => text().includes('At a glance') && text().includes('2 companies')), 'overview with counts');
 let fm = q('form[data-tnform=org-details]'); fm.querySelector('[name=legal_name]').value = 'Acme Advisors LLP'; fm.requestSubmit();
 ok(await until(() => /Saved/.test(toast())), 'organisation details saved');
 await go('org/users');
 ok(await until(() => q('form[data-tnform=invite]')) && text().includes('You'), 'people tab: the owner and an invitation form');
 fm = q('form[data-tnform=invite]'); fm.querySelector('[name=email]').value = emp; change(fm.querySelector('[name=role]'), 'compliance_employee');
 q('input[name=company_scope][value=assigned]').click(); q('input[name=company_scope][value=assigned]').dispatchEvent(new Event('change', {bubbles: true}));
 await until(() => q(`form[data-tnform=invite] input[name=co][value="${alpha}"]`));
 fm = q('form[data-tnform=invite]'); fm.querySelector('[name=email]').value = emp; fm.querySelector('[name=role]').value = 'compliance_employee';
 fm.querySelector(`input[name=co][value="${alpha}"]`).checked = true; fm.requestSubmit();
 const linkEl = await until(() => q('#dlg[open] input[readonly]'));
 ok(!!linkEl && /#invite=/.test(linkEl.value), 'no email server: the inviter gets the invitation link to pass on');
 const link = linkEl.value; q('#dlg [data-close]').click();
 ok(await until(() => text().includes(emp) && text().includes('Waiting')), 'invitation listed as waiting');
 fm = q('form[data-tnform=invite]'); fm.querySelector('[name=email]').value = viewer; fm.querySelector('[name=role]').value = 'viewer';
 q('input[name=company_scope][value=all]').click(); q('input[name=company_scope][value=all]').dispatchEvent(new Event('change', {bubbles: true})); await sleep(200);
 fm = q('form[data-tnform=invite]'); fm.querySelector('[name=email]').value = viewer; fm.querySelector('[name=role]').value = 'viewer'; fm.requestSubmit();
 await until(() => q('#dlg[open] input[readonly]')); q('#dlg [data-close]').click();
 await until(() => text().includes(viewer));
 const cancel = await until(() => [...qa('tr')].find(tr => tr.innerText.includes(viewer))?.querySelector('[data-tn=cancel]'));
 cancel.click();
 ok(await until(() => /cancelled/.test(toast()) && !text().includes(viewer)), 'a pending invitation can be cancelled');
 fm = q('form[data-tnform=invite]'); fm.querySelector('[name=email]').value = owner; fm.requestSubmit();
 ok(await until(() => q('form[data-tnform=invite] .ferr').innerText.trim().length), 'inviting an existing member is refused with a message');

 await go('org/roles');
 ok(await until(() => q('table.perm')), 'roles & permissions matrix');
 ok(qa('input[data-tn=perm]').length > 10 && !qa('input[data-tn=perm][data-role=tenant_owner], input[data-tn=perm][data-role=tenant_admin]').length, 'owner and administrator columns are locked');
 const box = q('input[data-tn=perm][data-role=viewer][data-perm="compliance.note"]');
 ok(box && !box.checked, 'viewer cannot add notes by default');
 box.click();
 ok(await until(() => /Permission updated/.test(toast()) && q('input[data-tn=perm][data-role=viewer][data-perm="compliance.note"]').checked), 'owner grants viewers notes for this organisation');
 q('input[data-tn=perm][data-role=viewer][data-perm="compliance.note"]').click();
 await until(() => !q('input[data-tn=perm][data-role=viewer][data-perm="compliance.note"]').checked);

 await go('org/audit');
 ok(await until(() => text().includes('invitation.create') && text().includes('role.permissions') && text().includes('tenant.update')), 'audit log records the changes');
 ok(!/token|secret/i.test(qa('td[data-l=Detail]').map(t => t.innerText).join(' ')), 'audit details contain no tokens');

 // the invited employee opens the link
 ok(await signOut(), 'owner signs out');
 const hash = link.split('#')[1];
 ok(await signIn(emp, 'Employee', hash), 'invitee signs in from the invitation link');
 ok(await until(() => q('[data-tn=inv-token]')), 'invitation screen offered');
 w.__stale = true; q('[data-tn=inv-token]').click();
 ok(await reloaded(), 'invitation accepted; the page reloads into the organisation');
 ok(await until(() => q('#orgswn')?.textContent === 'Acme Advisors'), 'employee is in Acme Advisors');
 const eopts = qa('#cosel option').map(o => o.textContent);
 ok(eopts.some(t => /Alpha/.test(t)) && !eopts.some(t => /Nexora/.test(t)), 'employee sees only the assigned company: ' + eopts.join(' | '));
 ok(!eopts.some(t => /Add a company/.test(t)), 'employee is not offered "Add a company"');
 let r = await fetch(`/api/companies/${nexora}`); ok(r.status === 404, 'unassigned company refused by the API (404)');
 r = await fetch(`/api/companies/${alpha}`); ok(r.ok, 'assigned company readable');
 await go('org');
 ok(await until(() => q('nav[aria-label="Organisation settings"]')) && !q('a[href="#org/users"]') && !q('a[href="#org/roles"]'), 'employee: no People or Roles tabs');
 await go('org/users');
 ok(await until(() => text().includes('Access denied')), 'opening People directly shows access denied');
 r = await fetch(`/api/tenants/${w.P2.tid}/users`); ok(r.status === 403, 'people API refused for an employee (403)');
 await signOut();

 // owner narrows the employee to viewer, then suspends them
 await signIn(owner, 'Owner', 'org/users');
 await until(() => q('select[data-tn=role]'));
 change(q('select[data-tn=role]'), 'viewer');
 ok(await until(() => /Role changed/.test(toast()) && [...qa('tr')].find(tr => tr.innerText.includes(emp))?.innerText.includes('Viewer')), 'owner changes the employee to viewer');
 [...qa('tr')].find(tr => tr.innerText.includes(emp)).querySelector('[data-tn=status]').click();
 ok(await until(() => /Suspended/.test(toast()) && [...qa('tr')].find(tr => tr.innerText.includes(emp))?.innerText.includes('Suspended')), 'owner suspends the member');

 // a second organisation and the switcher
 await go('org-start');
 fm = await until(() => q('form[data-tnform=create-org]'));
 ok(await createOrganisation('Second Ventures'), 'owner creates a second organisation');
 q('#orgswb').click();
 ok(await until(() => qa('#orgswlist [role=option]').length === 2 && !!q('#orgswf a[href="#org-start"]')), 'organisation menu lists both organisations and offers a new one');
 ok(q('#orgswlist [aria-selected=true] .n')?.textContent === 'Second Ventures', 'the open organisation is marked as current');
 q('#orgsws').value = 'acme'; q('#orgsws').dispatchEvent(new Event('input'));
 ok(await until(() => qa('#orgswlist [role=option]').length === 1), 'organisation menu is searchable');
 ok(!qa('#cosel option').some(o => /Nexora|Alpha/.test(o.textContent)), 'the second organisation shows none of the first one\'s companies');
 w.__stale = true; qa('#orgswlist [role=option]').find(o => o.querySelector('.n').textContent === 'Acme Advisors').click();
 ok(await reloaded() && await until(() => qa('#cosel option').some(o => /Nexora/.test(o.textContent))), 'switching back reloads Acme Advisors and its companies');
 await signOut();

 // the suspended member has lost access
 await signIn(emp, 'Employee', 'home');
 ok(await until(() => q('form[data-tnform=create-org]')) && !q('#orgbox:not([hidden])'), 'suspended member no longer sees the organisation');
 r = await fetch(`/api/companies/${alpha}`); ok(r.status === 404, 'suspended member cannot read the company (404)');
 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('ERROR ' + e.stack); log('RESULT: ERROR'); } })();
