/* =====================================================================================
   Sign-in experience: a full-screen page shown before the workspace exists for the visitor.
   - Signed out: brand panel + "Sign in with SSO" (Keycloak, Authorization Code + PKCE through the server).
   - Signed in, no organisation yet / invitation / several organisations: the same frame, without the workspace.
   Nothing here authenticates anyone: every button sends the browser to /api/auth/login, which starts the real
   Keycloak flow on the server. No password is ever typed into this application.
   ===================================================================================== */
(() => {
const AUTH = window.AUTH = {};
let X = null, cfg = null, cfgP = null, busy = null, err = null;

const ICON = {
 shield: '<path d="M12 3l7 4v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V7z"/><path d="M9.5 12.5l2 2 3.5-4"/>',
 mail: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3.5 7l8.5 6 8.5-6"/>',
 gov: '<path d="M3 21h18"/><path d="M5 21V10l7-5 7 5v11"/><path d="M9 21v-6h6v6"/><path d="M9.5 10.5h5"/>',
 law: '<path d="M12 4v16"/><path d="M7 20h10"/><path d="M5 8h14"/><path d="M5 8l-2.5 6a3 3 0 0 0 5 0z"/><path d="M19 8l-2.5 6a3 3 0 0 0 5 0z"/><circle cx="12" cy="4" r="1"/>',
 track: '<rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M3.5 10h17"/><path d="M8 3v4M16 3v4"/><path d="M9 14.5l2 2 4-4"/>',
 team: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8"/><path d="M18 14a6.5 6.5 0 0 1 3.5 6"/>',
 grow: '<path d="M3 20h18"/><path d="M4 16l5-5 4 3 7-7"/><path d="M15 7h5v5"/>',
 docs: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/>',
 alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.5h.01"/>',
 clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
 info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.5h.01"/>',
 arrow: '<path d="M9 6l6 6-6 6"/>'
};
const svg = (k, cls = '') => `<svg viewBox="0 0 24 24" aria-hidden="true" ${cls ? `class="${cls}"` : ''}>${ICON[k]}</svg>`;
const esc = v => X.esc(v);
const NAME = 'Legally on Track';

/* What a failed sign-in shows. The server only passes a short code (?auth_error=…), never details. */
const ERRORS = {
 cancelled: ['info', 'Sign-in was cancelled. You can try again whenever you are ready.'],
 expired: ['warn', 'That sign-in attempt expired or was started in another browser. Please sign in again.'],
 failed: ['err', 'We couldn\'t complete your sign-in. Please try again. If it keeps happening, contact your administrator.'],
 provider: ['err', 'The sign-in service reported a problem. Please try again in a few minutes.'],
 refused: ['err', 'This account can\'t sign in to ' + NAME + '. It may be suspended or linked to another identity. Contact your organisation administrator.'],
 unavailable: ['err', 'The sign-in service is unavailable right now. Please try again in a few minutes.']
};
(() => {   // read and remove ?auth_error= so a reload does not show it again
 const p = new URLSearchParams(location.search), code = p.get('auth_error');
 if (code){ err = ERRORS[code] ? code : 'failed'; history.replaceState(null, '', location.pathname + location.hash); }
})();

AUTH.attach = x => {
 X = x;
 X.V.login = loginView;
 X.V['org-select'] = orgSelectView;
 config();
 window.addEventListener('pageshow', e => { if (e.persisted && busy){ busy = null; X.render(); } });   // back from Keycloak
};
function config(){
 if (!cfgP) cfgP = fetch('/api/auth/config', {cache: 'no-store'}).then(r => r.ok ? r.json() : null).catch(() => null)
  .then(c => { cfg = c || {configured: false}; if (document.body.dataset.shell === 'auth') X.render(); });
 return cfg;
}

/* Which routes use the sign-in frame instead of the workspace. */
AUTH.isShell = r => r === 'login' || r === 'org-select' || ((r === 'org-start' || r === 'invite') && !!P2.user && !P2.tenants.length);

/* The frame: brand panel (left) and the content card (right). */
AUTH.page = (r, inner) => `<div class="au">
 <section class="au-brand" aria-label="About ${NAME}">
  <div class="au-mark"><img src="branding/logo-white.svg" alt="${NAME}" width="254" height="36"></div>
  <div class="au-hero">
   <h1>Your Business.<span>Legally on Track.</span></h1>
   <p>From your first big idea to your next milestone, stay on top of company compliance, governance and important deadlines. We handle the complexity so you can focus on building your business.</p>
   ${ART}
  </div>
  <ul class="au-feats">
   ${[['gov', 'Start Your Company', 'Get guidance through incorporation and early-stage formalities.'],
      ['team', 'Manage Your Team', 'Keep directors, shareholders and company records organised.'],
      ['track', 'Stay Compliant', 'Know what needs to be done and never miss important deadlines.'],
      ['grow', 'Grow With Confidence', 'Manage documents, governance and company milestones in one place.']]
     .map(([i, h, d]) => `<li class="au-feat"><i>${svg(i)}</i><b>${h}</b><span>${d}</span></li>`).join('')}
  </ul>
  <div class="au-copy"><span>© ${new Date().getFullYear()} ${NAME}</span><span>Built for Indian private companies</span></div>
 </section>
 <section class="au-side">
  <div class="au-card ${r === 'login' ? '' : 'wide'}">
   <div class="au-head"><img src="branding/logo-primary.svg" alt="${NAME}" width="212" height="30"></div>
   <p class="au-mobile">Your business. Legally on track.</p>
   ${inner}
  </div>
  ${footer()}
 </section>
</div>`;

function footer(){
 const L = cfg?.links || {}, item = (k, label) => L[k] ? `<a href="${esc(L[k])}" target="_blank" rel="noopener">${label}</a>` : '';
 return `<nav class="au-foot" aria-label="Legal">
  ${item('terms', 'Terms of Service')}${item('privacy', 'Privacy Policy')}${item('cookies', 'Cookie Policy')}
  ${L.disclaimer ? item('disclaimer', 'Legal Disclaimer') : `<details><summary>Legal Disclaimer</summary><p>${NAME} helps you organise your company's legal obligations using the information you provide and the legal rules in the system. It is not a substitute for professional legal advice.</p></details>`}
 </nav>`;
}

const msg = (kind, text, icon) => `<div class="au-msg ${kind}" role="${kind === 'err' ? 'alert' : 'status'}">${svg(icon || (kind === 'info' ? 'info' : 'alert'))}<span>${text}</span></div>`;

/* ---------------- sign-in ---------------- */
function loginView(){
 const c = config();
 const invited = /^#invite=/.test(location.hash);
 const notes = [];
 if (err) notes.push(msg(ERRORS[err][0], ERRORS[err][1]));
 else if (P2.ended) notes.push(msg('warn', 'Your session has expired. Please sign in again.', 'clock'));
 if (invited) notes.push(msg('info', 'You have been invited to join an organisation. Sign in, or create your account, with the email address the invitation was sent to.'));
 if (!c) return `<h2>Welcome back</h2><p class="au-sub">Preparing secure sign-in…</p>`;
 if (!c.configured) return `<h2>Sign-in is not available</h2><p class="au-sub">This server is not connected to the sign-in service yet. Please contact the administrator.</p>`;
 const sso = busy === 'sso', em = busy === 'email';
 return `<h2>${invited ? 'Join your team' : 'Welcome back'}</h2>
 <p class="au-sub">${invited ? 'Sign in, or create your account, to join your team.' : 'Your business journey continues. Sign in to pick up where you left off.'}</p>
 ${notes.join('')}
 <button type="button" class="au-btn pri" data-auth="sso" ${busy ? 'disabled' : ''} aria-busy="${sso}">
  ${sso ? '<span class="au-spin" aria-hidden="true"></span><span>Redirecting to secure sign-in…</span>' : `${svg('shield')}<span>Sign in with SSO</span>`}</button>
 ${c.email_hint ? `<div class="au-or">Or continue with email</div>
 <form data-authform="email" novalidate>
  <label class="au-lbl" for="au-email"><span>Work email</span>${c.reset_url ? `<a class="au-link" href="${esc(c.reset_url)}">Forgot password?</a>` : ''}</label>
  <input class="au-in" id="au-email" name="email" type="email" autocomplete="username" inputmode="email" placeholder="you@company.com" maxlength="254" required aria-describedby="au-email-h au-email-e" ${busy ? 'disabled' : ''}>
  <p class="au-ferr" id="au-email-e" aria-live="polite"></p>
  <p class="au-hint" id="au-email-h">You'll enter your password, and your one-time code if you use two-step verification, on the secure sign-in page.</p>
  <button class="au-btn sec" ${busy ? 'disabled' : ''} aria-busy="${em}">${em ? '<span class="au-spin" aria-hidden="true"></span><span>Redirecting to secure sign-in…</span>' : `${svg('mail')}<span>Continue with email</span>`}</button>
 </form>` : (c.reset_url ? `<p class="au-hint" style="text-align:center;margin-top:16px"><a class="au-link" href="${esc(c.reset_url)}">Forgot password?</a></p>` : '')}
 <p class="au-alt">${c.registration ? `Building something new? <a class="au-link" href="/api/auth/login?register=1&amp;return_to=${encodeURIComponent(returnTo())}" data-auth="register">Create your account.</a>`
   : 'Need access? Contact your organization administrator.'}</p>
 <p class="au-trust">${svg('lock')}<span>Secured by single sign-on · we never see your password</span></p>`;
}
const returnTo = () => '/' + (location.hash && location.hash !== '#login' ? location.hash : '#home');
function go(kind, extra = ''){
 busy = kind; X.render();
 const url = `/api/auth/login?return_to=${encodeURIComponent(returnTo())}${extra}`;
 setTimeout(() => { location.href = url; }, 60);   // let the loading state paint first
}

/* ---------------- choosing an organisation (signed in, several organisations, none chosen on this device) ---------------- */
function orgSelectView(){
 return `<h2>Choose an organisation</h2><p class="au-sub">You are a member of several organisations. Pick the one to open; you can switch at any time from the sidebar.</p>
 <ul class="au-orgs">${P2.tenants.map(t => `<li><button type="button" class="au-org" data-auth="org" data-id="${esc(t.id)}"><span class="ini" aria-hidden="true">${esc(t.name.trim().slice(0, 1).toUpperCase())}</span>
  <span><b>${esc(t.name)}</b><small>${esc(t.my_role_label)}${t.company_scope === 'all' ? ' · all companies' : ' · assigned companies'}</small></span>${svg('arrow')}</button></li>`).join('')}</ul>
 ${whoAmI()}`;
}
const whoAmI = () => P2.user ? `<p class="au-who"><span>Signed in as <b>${esc(P2.user.email)}</b></span>·<button type="button" data-p2="logout">Sign out</button></p>` : '';
AUTH.whoAmI = whoAmI;

/* Signed-in pages that reuse the frame (first organisation, invitations) get the account line at the bottom. */
AUTH.wrapInner = (r, html) => r === 'login' || r === 'org-select' ? html
 : `<h2>${r === 'invite' ? 'Join an organisation' : `Welcome, ${esc(P2.user.name)}`}</h2>${html}${whoAmI()}`;

/* ---------------- events ---------------- */
document.addEventListener('click', e => {
 const t = e.target.closest('[data-auth]'); if (!t) return;
 const a = t.dataset.auth;
 if (a === 'sso'){ e.preventDefault(); if (!busy) go('sso'); }
 else if (a === 'register'){ e.preventDefault(); if (!busy) go('register', '&register=1'); }
 else if (a === 'org'){ P2.switchTenant(t.dataset.id); }
});
document.addEventListener('submit', e => {
 const f = e.target.closest('form[data-authform=email]'); if (!f) return;
 e.preventDefault();
 const inp = f.querySelector('[name=email]'), v = inp.value.trim(), out = f.querySelector('.au-ferr');
 if (!/^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$/.test(v)){
  inp.setAttribute('aria-invalid', 'true'); out.textContent = v ? 'Enter a valid email address, like name@company.com.' : 'Enter your email address.'; inp.focus(); return;
 }
 if (!busy) go('email', '&login_hint=' + encodeURIComponent(v));
});
document.addEventListener('input', e => { if (e.target.id === 'au-email' && e.target.getAttribute('aria-invalid')){ e.target.removeAttribute('aria-invalid'); e.target.form.querySelector('.au-ferr').textContent = ''; } });

/* ---------------- illustration: a company record protected by a compliance shield, with its deadlines ---------------- */
const ART = `<svg class="au-art" viewBox="0 0 340 280" role="img" aria-label="A company record with a verified compliance shield and upcoming deadlines">
 <defs>
  <linearGradient id="auG1" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#35C98B"/><stop offset="1" stop-color="#1A9E6E"/></linearGradient>
  <linearGradient id="auG2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0B6B59"/><stop offset="1" stop-color="#075447"/></linearGradient>
  <radialGradient id="auGlow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#35C98B" stop-opacity=".35"/><stop offset="1" stop-color="#35C98B" stop-opacity="0"/></radialGradient>
 </defs>
 <circle cx="186" cy="140" r="126" fill="url(#auGlow)"/>
 <g fill="none" stroke="#78E4B0" stroke-opacity=".28" stroke-width="1">
  <circle cx="186" cy="140" r="118" stroke-dasharray="2 6"/><circle cx="186" cy="140" r="86"/>
  <path d="M30 60 L92 92 M30 60 L64 150 M64 150 L92 92 M300 40 L268 86 M318 210 L284 176 M300 40 L328 112 M328 112 L284 176"/>
 </g>
 <g fill="#78E4B0"><circle cx="30" cy="60" r="3"/><circle cx="64" cy="150" r="2.5"/><circle cx="300" cy="40" r="3"/><circle cx="328" cy="112" r="2.5"/><circle cx="318" cy="210" r="3"/></g>
 <g transform="translate(92 50)">
  <rect width="150" height="190" rx="14" fill="url(#auG2)" stroke="#78E4B0" stroke-opacity=".45"/>
  <rect x="18" y="20" width="62" height="8" rx="4" fill="#78E4B0" fill-opacity=".9"/>
  <rect x="18" y="38" width="112" height="6" rx="3" fill="#B8D9CE" fill-opacity=".35"/>
  <rect x="18" y="52" width="96" height="6" rx="3" fill="#B8D9CE" fill-opacity=".35"/>
  <g transform="translate(18 74)" font-family="Geist,system-ui,sans-serif" font-size="9" fill="#B8D9CE">
   <rect width="114" height="24" rx="6" fill="#fff" fill-opacity=".06"/><circle cx="12" cy="12" r="5" fill="#35C98B"/><path d="M9.6 12l1.6 1.6 3-3" stroke="#063D34" stroke-width="1.6" fill="none" stroke-linecap="round"/><rect x="24" y="9" width="52" height="6" rx="3" fill="#B8D9CE" fill-opacity=".55"/>
   <rect y="30" width="114" height="24" rx="6" fill="#fff" fill-opacity=".06"/><circle cx="12" cy="42" r="5" fill="#35C98B"/><path d="M9.6 42l1.6 1.6 3-3" stroke="#063D34" stroke-width="1.6" fill="none" stroke-linecap="round"/><rect x="24" y="39" width="64" height="6" rx="3" fill="#B8D9CE" fill-opacity=".55"/>
   <rect y="60" width="114" height="24" rx="6" fill="#fff" fill-opacity=".06"/><circle cx="12" cy="72" r="5" fill="none" stroke="#78E4B0" stroke-width="1.5"/><rect x="24" y="69" width="44" height="6" rx="3" fill="#B8D9CE" fill-opacity=".55"/>
  </g>
  <rect x="18" y="166" width="54" height="6" rx="3" fill="#B8D9CE" fill-opacity=".3"/>
 </g>
 <g transform="translate(206 142)">
  <path d="M44 0l40 18v28c0 26-17 43-40 52C21 89 4 72 4 46V18z" fill="url(#auG1)" stroke="#fff" stroke-opacity=".5" stroke-width="1.5"/>
  <path d="M27 49l12 12 23-25" fill="none" stroke="#fff" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>
 </g>
 <g transform="translate(40 178)" font-family="Geist,system-ui,sans-serif">
  <rect width="92" height="58" rx="11" fill="#063D34" stroke="#78E4B0" stroke-opacity=".45"/>
  <rect width="92" height="16" rx="11" fill="#35C98B" fill-opacity=".9"/><rect y="8" width="92" height="8" fill="#35C98B" fill-opacity=".9"/>
  <text x="46" y="12" text-anchor="middle" font-size="9" font-weight="600" fill="#063D34">DUE IN 12 DAYS</text>
  <text x="46" y="35" text-anchor="middle" font-size="13" font-weight="600" fill="#fff">AOC-4</text>
  <text x="46" y="49" text-anchor="middle" font-size="8.5" fill="#B8D9CE">Annual filing</text>
 </g>
</svg>`;
})();
