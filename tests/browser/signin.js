/* Shared by the browser tests: sign in through the real OIDC flow (server ⇄ development identity provider, see
   tests/support/fake_idp.py). The standard login_hint parameter tells the development provider which email signs in;
   emails starting with "platform-admin" get the platform_super_admin realm role, "template-manager" and
   "template-reviewer" the template roles. */
async function signIn(email, name, hash = 'home'){
 try { f.contentWindow.__stale = true; } catch (e) {}
 f.src = '/api/auth/login?login_hint=' + encodeURIComponent(email) + '&return_to=' + encodeURIComponent('/index.html#' + hash);
 const done = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.location.pathname === '/index.html' && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a, [data-tnform], .wiz') && fw; }, 15000);
 w = done || f.contentWindow; d = w.document;
 await sleep(300);
 return !!done;
}
async function createOrganisation(name){
 await until(() => q('form[data-tnform=create-org]'));
 const fm = q('form[data-tnform=create-org]'); fm.querySelector('[name=name]').value = name; fm.requestSubmit();
 w.__stale = true;
 const nw = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.document.readyState === 'complete' && fw.document.querySelector('#nav a') && fw; }, 10000);
 w = nw || f.contentWindow; d = w.document; await sleep(300);
 return !!nw;
}
async function signOut(){
 const b = q('[data-p2=logout]'); if (!b) return false;
 w.__stale = true; b.click();
 const nw = await until(() => { const fw = f.contentWindow; return !fw.__stale && fw.document.readyState === 'complete' && fw.document.querySelector('[data-auth=sso]') && fw; }, 10000);
 if (nw){ w = nw; d = w.document; }
 return !!nw;
}
