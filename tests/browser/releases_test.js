/* End-to-end test of version information and release management through the real UI and server (see run_releases_test.sh). */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const boot = hash => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('[data-auth=sso]')); r(); }; f.src = 'index.html?' + Math.random() + '#' + hash; });
const go = async h => { w.location.hash = h; await sleep(300); };
const text = () => q('#main').innerText;
const navLabels = () => qa('#nav a').map(a => a.textContent.replace(/\d+$/, '').trim());
// a platform administrator without an organisation gets the organisation picker (site/orgswitch.js); #org-start is still open to them
async function ensureOrg(name){
 await until(() => q('form[data-tnform=create-org]') || /Choose an organisation/.test(q('#main h1')?.textContent || '') || q('#nav a'));
 if (!q('form[data-tnform=create-org]') && /Choose an organisation/.test(q('#main h1')?.textContent || '')){ await go('org-start'); await until(() => q('form[data-tnform=create-org]')); }
 if (q('form[data-tnform=create-org]')) await createOrganisation(name);
}
const toast = re => until(() => re.test(q('#toast').textContent), 10000);
(async () => { try {
 await boot('home');
 const stamp = Date.now();

 // ---- an ordinary user (owner of their own organisation): read-only version information
 ok(await signIn(`rel${stamp}@example.com`, 'Rel User', 'settings'), 'ordinary user signed in');
 await createOrganisation('Release Test Org');
 await go('settings');
 const about = await until(() => q('#about dl'), 10000);
 ok(about, 'Settings shows the About section');
 const a = q('#about').innerText;
 ok(/Legally on Track/.test(a) && /v\d+\.\d+\.\d+/.test(a), 'About: application name and version');
 ok(/Environment\s*Development/.test(a), 'About: environment is shown (development here)');
 ok(/Released\s*\d{1,2} \w+ \d{4}/.test(a), 'About: release date in long form');
 ok(!/Commit/.test(a), 'About: no commit row when the build did not provide one');
 ok(await until(() => qa('#about table tbody tr').length >= 6), 'Version history table lists releases');
 ok(/Show all \d+ releases/.test(q('#about').innerText), 'longer history is folded');
 q('#about [data-rel=show]').click();
 ok(await until(() => q('#dlg').open && /New features/.test(q('#dlg').innerText) && /Breaking changes/.test(q('#dlg').innerText)), 'clicking a version opens its categorised release notes');
 q('#dlg [data-close]').click();
 ok(!q('#about a[href="#admin-releases"]'), 'no Release management link for ordinary users');
 ok(!navLabels().includes('Release management'), 'no Release management in the navigation');
 await go('admin-releases');
 ok(!/Release management/.test(q('#main h1')?.textContent || ''), 'the admin page does not open for ordinary users');
 await signOut();

 // ---- a template manager has a platform role, but not one that reaches release management
 ok(await signIn(`template-manager${stamp}@example.com`, 'Tpl Manager', 'home'), 'template manager signed in');
 await ensureOrg('Tpl Org');
 ok(!navLabels().includes('Release management'), 'template managers do not see Release management');
 await signOut();

 // ---- platform administrator: create, publish, correct, record deployments
 ok(await signIn(`platform-admin${stamp}@example.com`, 'Plat Admin', 'home'), 'platform administrator signed in');
 await ensureOrg('Admin Org');
 ok(navLabels().includes('Release management'), 'Release management is in the Administration navigation');
 await go('admin-releases');
 ok(await until(() => /This server/.test(text()) && qa('#main table tbody tr').length >= 6), 'release list and this server\'s version');
 const cur = (text().match(/Current published version: (\d+\.\d+\.\d+)/) || [])[1];
 ok(cur, 'current published version shown: ' + cur);
 const [ma, mi] = cur.split('.').map(Number);
 q('a[href="#admin-release/new"]').click();
 const fm = await until(() => q('form[data-relform=new]'));
 ok(fm && fm.querySelector('[name=version]').value === `${ma}.${mi}.${+cur.split('.')[2] + 1}`, 'patch is suggested first');
 fm.querySelector('[name=release_type][value=minor]').click();
 ok(fm.querySelector('[name=version]').value === `${ma}.${mi + 1}.0`, 'choosing Minor suggests the next minor version');
 fm.querySelector('[name=release_type][value=major]').click();
 ok(fm.querySelector('[name=version]').value === `${ma + 1}.0.0`, 'choosing Major suggests the next major version');
 fm.querySelector('[name=release_type][value=minor]').click();
 fm.querySelector('[name=release_name]').value = 'Browser test release';
 fm.querySelector('[name=n_feature]').value = '- First feature\n- Second feature';
 fm.querySelector('[name=n_bug_fix]').value = 'Fixed upload validation';
 fm.requestSubmit();
 const next = `${ma}.${mi + 1}.0`;
 ok(await until(() => new RegExp(`Draft ${next.replace(/\./g, '\\.')}`).test(q('#main h1')?.textContent || '')), 'draft created with version ' + next);
 const draftHash = w.location.hash;
 await go('admin-releases');
 ok(await until(() => q(`a[href="${draftHash}"]`) && /Continue draft/.test(text())), 'only one draft at a time: "Continue draft" replaces "New release"');
 await go(draftHash.slice(1));
 (await until(() => q('[data-rel=publish]'))).click();
 const pf = await until(() => q('#dlg form[data-relform=publish]'));
 pf.querySelector('[name=confirm]').checked = true; pf.requestSubmit();
 ok(await toast(/Release published/), 'published');
 ok(await until(() => /Published releases cannot be changed/.test(text()) && !q('form[data-relform=edit]')), 'published release is read-only');
 ok(/First feature/.test(text()) && /Fixed upload validation/.test(text()), 'release notes shown by category');
 const am = q('form[data-relform=amend]');
 am.querySelector('[name=note]').value = 'Also improved the export.'; am.querySelector('[name=reason]').value = 'Left out of the notes';
 am.requestSubmit();
 ok(await until(() => /Corrections after publication/.test(text()) && /Also improved the export/.test(text())), 'correction appended beside the original notes');

 // deployment registry
 await go('admin-releases');
 (await until(() => q('[data-rel=tab][data-v=deployments]'))).click();
 (await until(() => q('[data-rel=dep-new]'))).click();
 let df = await until(() => q('#dlg form[data-relform=dep-new]'));
 df.querySelector('[name=target]').value = '10.1.2.3';
 df.querySelector('[name=version]').value = next;
 df.requestSubmit();
 ok(await until(() => /not an address/i.test(df.querySelector('.ferr').innerText)), 'an IP address as the server name is refused');
 df.querySelector('[name=target]').value = 'Server Alpha'; df.requestSubmit();
 ok(await toast(/DEP-\d+ recorded/), 'deployment recorded');
 ok(await until(() => /Server Alpha/.test(text()) && new RegExp(next.replace(/\./g, '\\.')).test(text())), 'currently deployed: Server Alpha runs ' + next);
 (await until(() => q('[data-rel=dep-new]'))).click();
 df = await until(() => q('#dlg form[data-relform=dep-new]'));
 df.querySelector('[name=target]').value = 'Server Beta'; df.querySelector('[name=environment]').value = 'staging'; df.querySelector('[name=version]').value = cur;
 df.requestSubmit();
 ok(await toast(/DEP-\d+ recorded/), 'second server recorded independently');
 ok(await until(() => qa('#main table')[0]?.querySelectorAll('tbody tr').length === 2), 'two servers in "Currently deployed"');
 q('#main [data-rel=dep]').click();
 ok(await until(() => q('#dlg').open && /Deployment DEP-/.test(q('#dlg').innerText)), 'deployment detail opens');
 q('#dlg [data-close]').click();
 await signOut();

 // ---- support: reads the admin area, no write buttons
 ok(await signIn(`platform-support${stamp}@example.com`, 'Plat Support', 'home'), 'platform support signed in');
 await ensureOrg('Support Org');
 await go('admin-releases');
 ok(await until(() => /Release management/.test(q('#main h1')?.textContent || '') && /cannot change them|can read them/.test(text())), 'support sees release management read-only');
 ok(!q('a[href="#admin-release/new"]') && !/Continue draft/.test(text()), 'no New release for support');

 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('ERROR ' + (e.stack || e)); log('RESULT: ERROR'); } })();
