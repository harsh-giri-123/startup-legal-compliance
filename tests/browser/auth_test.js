/* The sign-in experience (see run_auth_test.sh): full-screen page without the workspace, real OIDC redirects from
   both buttons, loading/failure/session-expiry states, organisation choice after sign-in, protected data. */
const L = []; let fails = 0;
const log = m => { L.push(m); document.getElementById('log').textContent = L.join('\n'); };
const ok = (c, m) => { if (!c) fails++; log((c ? 'PASS ' : 'FAIL ') + m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const f = document.getElementById('f');
let w, d;
const q = s => d.querySelector(s), qa = s => [...d.querySelectorAll(s)];
async function until(fn, ms = 8000){ for (let t = 0; t < ms; t += 50){ try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; }
const open = src => new Promise(r => { f.onload = async () => { w = f.contentWindow; d = w.document; await until(() => q('#nav a') || q('[data-auth=sso]') || q('.au')); await sleep(200); r(); }; f.src = src; });
const fresh = async () => { const nw = await until(() => { const fw = f.contentWindow; return !fw.__stale && ['/', '/index.html'].includes(fw.location.pathname) && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a, .au') && fw; }, 12000); if (nw){ w = nw; d = w.document; await sleep(300); } return !!nw; };
const visible = el => !!el && getComputedStyle(el).display !== 'none' && el.getClientRects().length > 0;
const api = async (m, p, b) => { const me = await (await fetch('/api/auth/me')).json(); const r = await fetch(p, {method: m, headers: {'Content-Type': 'application/json', 'X-CSRF-Token': me.csrf || ''}, body: b ? JSON.stringify(b) : undefined}); return [r.status, await r.json().catch(() => null)]; };
(async () => { try {
 const id = Date.now().toString(36);
 // ---- signed out
 await open('index.html#home');
 ok(d.body.dataset.shell === 'auth' && q('.au'), 'signed-out visitor gets the sign-in page');
 ok(!visible(q('.side')) && !visible(q('#cosel')) && !visible(q('#nav')), 'no sidebar, company selector or navigation before sign-in');
 ok(q('h2').textContent === 'Welcome back' && /Sign in with SSO/.test(q('[data-auth=sso]').textContent), 'welcome message and SSO as the primary action');
 ok(/Your business journey continues\. Sign in to pick up where you left off\./.test(q('.au-sub').textContent) && /Building something new\? Create your account\./.test(q('.au-alt')?.textContent || ''), 'founder-friendly sign-in copy');
 ok(/From your first big idea to your next milestone/.test(q('.au-hero p').textContent) && ['Start Your Company', 'Manage Your Team', 'Stay Compliant', 'Grow With Confidence'].every(t => qa('.au-feat b').some(b => b.textContent === t)), 'brand panel message and four feature cards');
 ok(!q('input[type=password]'), 'no password field in the application');
 ok(await until(() => q('a[data-auth=register]')?.getAttribute('href').includes('register=1')), 'registration goes to Keycloak registration');
 ok(/reset-credentials\?client_id=legalops-web/.test(q('label[for=au-email] a')?.href || ''), 'forgot password goes to the identity service');
 ok(qa('.au-foot a').length === 0 && !!q('.au-foot details'), 'footer: no invented legal links; disclaimer text available');
 ok(visible(q('.au-brand')) && qa('.au-feat').length === 4, 'brand panel with four capabilities');
 let [s] = await api('GET', '/api/companies'); ok(s === 401, 'company data is refused before sign-in (401)');
 // keyboard order: SSO button, email field, continue
 const order = qa('.au-side a[href], .au-side button, .au-side input, .au-side summary').filter(visible).map(e => e.dataset.auth || e.id || e.tagName.toLowerCase());
 ok(order.indexOf('sso') < order.indexOf('au-email'), 'keyboard order starts with SSO: ' + order.join(','));
 ok(q('#au-email').labels.length === 1, 'email field has a label');

 // ---- email: validation, then a real redirect with login_hint
 const fm = q('form[data-authform=email]');
 fm.querySelector('#au-email').value = 'not-an-email'; fm.requestSubmit(); await sleep(100);
 ok(q('#au-email').getAttribute('aria-invalid') === 'true' && /valid email/.test(q('.au-ferr').textContent), 'invalid email explained inline, no redirect');
 const email = `owner.${id}@example.com`;
 q('#au-email').value = email; w.__stale = true; q('form[data-authform=email]').requestSubmit();
 await sleep(30);
 ok(/Redirecting to secure sign-in/.test(q('form[data-authform=email] button').textContent) && q('form[data-authform=email] button').disabled, 'continue shows a loading state and disables repeat clicks');
 ok(await fresh(), 'email path: Keycloak flow (login_hint) and back');
 ok(d.body.dataset.shell === 'auth' && q('form[data-tnform=create-org]'), 'new account: organisation step, still without the workspace');
 ok(q('.au-who')?.textContent.includes(email), 'signed-in account shown with a sign-out option');
 w.__stale = true; q('form[data-tnform=create-org] [name=name]').value = 'Alpha Org'; q('form[data-tnform=create-org]').requestSubmit();
 ok(await fresh() && d.body.dataset.shell === 'app' && visible(q('.side')), 'after the organisation exists: the workspace and sidebar appear');

 // ---- several organisations: choose one after sign-in
 await api('POST', '/api/tenants', {name: 'Beta Org'});
 w.localStorage.removeItem('lot.tenant');
 await open('index.html?' + id + '#home');
 ok(d.body.dataset.shell === 'auth' && qa('[data-auth=org]').length === 2, 'two organisations and none chosen on this device: organisation chooser');
 w.__stale = true; qa('[data-auth=org]').find(b => b.textContent.includes('Beta')).click();
 ok(await fresh() && q('#orgswn')?.textContent === 'Beta Org' && visible(q('.side')) && visible(q('#topbar')), 'choosing an organisation opens its workspace');
 await open('index.html?' + id + 'b#home');
 ok(d.body.dataset.shell === 'app', 'the choice is remembered on this device');

 // ---- session expiry
 await api('POST', '/api/auth/logout', {});
 w.location.hash = 'org/users'; await sleep(600);
 ok(await until(() => d.body.dataset.shell === 'auth' && /session has expired/.test(q('.au-msg')?.textContent || '')), 'expired session: sign-in page with "Your session has expired"');
 ok(!visible(q('.side')), 'workspace hidden after the session ends');

 // ---- SSO button: loading state, then the real Keycloak flow
 w.__stale = true; q('[data-auth=sso]').click(); await sleep(20);
 ok(q('[data-auth=sso]')?.disabled && /Redirecting to secure sign-in/.test(q('[data-auth=sso]').textContent), 'SSO shows "Redirecting to secure sign-in…" and is disabled');
 const picker = await until(() => { const fw = f.contentWindow; return fw.location.pathname.includes('/protocol/openid-connect/auth') && fw.document.querySelector('input[name=login_email]') && fw; }, 10000);
 ok(!!picker, 'SSO reaches the identity provider\'s sign-in page with the authorization request');
 if (picker){
  const u = new URL(picker.location.href);
  ok(u.searchParams.get('code_challenge_method') === 'S256' && u.searchParams.get('state') && u.searchParams.get('nonce') && !u.searchParams.get('client_secret'), 'authorization request uses PKCE S256, state and nonce; no secret in the browser');
  picker.document.querySelector('input[name=login_email]').value = email; picker.document.querySelector('form').submit();
  ok(await fresh() && d.body.dataset.shell === 'app' && q('#orgswn')?.textContent === 'Beta Org', 'signed in again through SSO, back in the workspace');
 }

 // ---- failures come back as plain messages
 await api('POST', '/api/auth/logout', {});
 await open('/api/auth/callback?state=forged&code=x');
 await until(() => q('.au-msg'));
 ok(/expired or was started in another browser/.test(q('.au-msg')?.textContent || '') && !/state|token|exception/i.test(q('.au-msg').textContent), 'a bad callback returns to the sign-in page with a plain message');
 ok(!f.contentWindow.location.search.includes('auth_error'), 'the error code is removed from the address bar');
 await open('index.html?auth_error=cancelled#home');
 ok(/cancelled/.test(q('.au-msg')?.textContent || ''), 'cancelled sign-in message');
 await open('index.html?auth_error=refused#home');
 ok(/can't sign in/.test(q('.au-msg')?.textContent || '') && q('.au-msg').getAttribute('role') === 'alert', 'refused account: access-denied message announced as an alert');
 log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASSED');
} catch (e) { log('ERROR ' + e.stack); log('RESULT: ERROR'); } })();
