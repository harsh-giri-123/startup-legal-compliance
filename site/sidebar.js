/* =====================================================================================
   Sidebar navigation: renders the existing navigation lists (P2.nav() as extended by every module, or the static NAV
   plus the Advanced list) as expandable groups. Presentation only: routes, labels, permission filtering and active-route
   detection (P2.navOf) stay where they are; app.js drawNav() passes the finished list and the active route here.
   - Groups: [label, items]. A group without a label (Home; Organisation settings and Settings) is drawn as plain rows.
     Labelled groups expand and collapse; the group holding the active page opens whenever the page changes. The open
     groups are remembered on this device ('lot.nav.open').
   - Collapsed rail (desktop and tablet, 'lot.nav.mini'): icons only; a group shows its pages in a flyout on hover, focus
     or click; single rows get a tooltip. The main column widens with it (CSS variable --sbw).
   - Mobile (<= 900px): the sidebar is a slide-in drawer with a backdrop; choosing a page, the backdrop, the close
     button or Escape closes it. While closed it is inert, so keyboard focus never lands off-screen.
   ===================================================================================== */
(() => {
const SB = window.SB = {};
const root = document.documentElement;
const K_MINI = 'lot.nav.mini', K_OPEN = 'lot.nav.open';
const load = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
const save = (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} };
const mobile = matchMedia('(max-width: 900px)');
const isMini = () => !mobile.matches && root.dataset.nav === 'mini';
/* Group icons: one concept per group, distinct from the icons of its pages. Unknown (future) groups use their first page's icon. */
const GROUP_ICON = {'My company': 'briefcase', Governance: 'landmark', Documents: 'files', Compliance: 'shieldck', Administration: 'shield',
 Advanced: 'db', 'Legal library': 'book', Workspace: 'gear'};
let open; try { open = new Set(JSON.parse(load(K_OPEN) || '[]')); } catch (e) { open = new Set(); }
let lastRoute = null, fly = null, quiet = false, ic = () => '', esc = String;

/* ---------------- rendering ---------------- */
SB.draw = (groups, r, badge, icon, escape) => {
 ic = icon; esc = escape;
 const nav = document.getElementById('nav'); if (!nav) return;
 const active = groups.find(([h, items]) => h && items.some(([id]) => id === r))?.[0];
 if (r !== lastRoute){ lastRoute = r; if (active) open.add(active); closeFly(); }   // open the active page's group on navigation
 const keepScroll = nav.scrollTop, pinned = fly;
 const row = ([id, l, i]) => { const n = badge(id), on = r === id;
  return `<a href="#${id}" class="ni${on ? ' on' : ''}" ${on ? 'aria-current="page"' : ''} data-tip="${esc(l)}">${ic(i)}<span class="nl">${esc(l)}</span>${n ? `<span class="n">${n}</span>` : ''}</a>`; };
 let k = 0;
 nav.innerHTML = groups.filter(([, items]) => items.length).map(([h, items]) => {
  if (!h) return `<div class="nrows">${items.map(row).join('')}</div>`;
  const id = `ng${k++}`, on = open.has(h), here = h === active, alert = items.some(([i]) => +badge(i) > 0);
  return `<div class="ng${on ? ' open' : ''}${here ? ' here' : ''}" data-g="${esc(h)}">
   <h4 class="ngt"><button type="button" class="ngh" aria-expanded="${on}" aria-controls="${id}">${ic(GROUP_ICON[h] || items[0][2])}<span class="nl">${esc(h)}</span>${alert ? '<span class="nd" title="Needs attention"></span>' : ''}<svg class="nch" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button></h4>
   <div class="ngb" id="${id}" role="group" aria-label="${esc(h)}"><div class="ngi"><p class="nft" aria-hidden="true">${esc(h)}</p>${items.map(row).join('')}</div></div></div>`;
 }).join('');
 nav.scrollTop = keepScroll;
 if (pinned){ const g = [...nav.querySelectorAll('.ng')].find(x => x.dataset.g === pinned.dataset.g); fly = null; if (g) showFly(g, true); }
};

/* ---------------- groups ---------------- */
function toggleGroup(g){
 const on = !g.classList.contains('open'), h = g.dataset.g;
 g.classList.toggle('open', on); g.querySelector('.ngh').setAttribute('aria-expanded', on);
 on ? open.add(h) : open.delete(h);
 save(K_OPEN, JSON.stringify([...open]));
}

/* ---------------- collapsed rail: flyouts and tooltips ---------------- */
const tip = document.createElement('div'); tip.id = 'navtip'; tip.setAttribute('role', 'tooltip'); tip.hidden = true;
function place(el, target){
 const r = target.getBoundingClientRect(), side = document.querySelector('.side').getBoundingClientRect();
 el.style.left = side.right + 'px';
 el.style.top = Math.max(8, Math.min(r.top, innerHeight - el.offsetHeight - 8)) + 'px';
}
function showTip(target){
 const t = target.dataset.tip || target.getAttribute('aria-label'); if (!t) return;
 if (!tip.isConnected) document.body.append(tip);
 tip.textContent = t; tip.hidden = false; place(tip, target);
 tip.style.top = parseFloat(tip.style.top) + (target.offsetHeight - tip.offsetHeight) / 2 + 'px';
}
const hideTip = () => { tip.hidden = true; };
function showFly(g, pinned = false){
 if (fly && fly !== g) closeFly();
 fly = g; g.classList.add('fly'); if (pinned) g.classList.add('pin');
 g.querySelector('.ngh').setAttribute('aria-expanded', 'true');
 place(g.querySelector('.ngb'), g.querySelector('.ngh'));
}
function closeFly(focus = false){
 if (!fly) return;
 const g = fly; fly = null; g.classList.remove('fly', 'pin');
 const b = g.querySelector('.ngh'); if (!b) return;
 b.setAttribute('aria-expanded', g.classList.contains('open') && !isMini() ? 'true' : 'false');
 if (focus){ quiet = true; b.focus(); quiet = false; }   // returning focus must not reopen the flyout
}

/* ---------------- collapse / expand ---------------- */
function setMini(on){
 closeFly(); hideTip();
 if (on) root.dataset.nav = 'mini'; else delete root.dataset.nav;
 save(K_MINI, on ? '1' : '0');
 sync();
}

/* ---------------- mobile drawer ---------------- */
let opener = null;
function openDrawer(){
 opener = document.activeElement;
 root.dataset.drawer = 'open'; sync();
 document.getElementById('navtog')?.focus();
}
function closeDrawer(focus = true){
 if (root.dataset.drawer !== 'open') return;
 delete root.dataset.drawer; sync();
 if (focus) (opener && opener.isConnected ? opener : document.getElementById('navopen'))?.focus();
}

/* Labels and states of the controls, and inertness of the off-screen drawer. */
function sync(){
 const side = document.querySelector('.side'), tog = document.getElementById('navtog'), op = document.getElementById('navopen');
 const drawer = mobile.matches, isOpen = root.dataset.drawer === 'open';
 if (side) side.inert = drawer && !isOpen;
 const bd = document.getElementById('navbd'); if (bd) bd.hidden = !(drawer && isOpen);
 if (op) op.setAttribute('aria-expanded', String(drawer && isOpen));
 if (tog){
  const label = drawer ? 'Close navigation' : isMini() ? 'Expand navigation' : 'Collapse navigation';
  tog.setAttribute('aria-label', label); tog.dataset.tip = label;
  tog.setAttribute('aria-expanded', String(drawer ? isOpen : !isMini()));
 }
 if (!drawer && isOpen) delete root.dataset.drawer;
 document.querySelectorAll('#nav .ng').forEach(g => g.querySelector('.ngh').setAttribute('aria-expanded', String(isMini() ? g === fly : g.classList.contains('open'))));
}
mobile.addEventListener('change', () => { closeFly(); hideTip(); sync(); });

/* ---------------- events ---------------- */
document.addEventListener('click', e => {
 const t = e.target;
 if (t.closest('#navtog')){ mobile.matches ? closeDrawer() : setMini(!isMini()); return; }
 if (t.closest('#navopen')){ openDrawer(); return; }
 if (t.closest('#navbd')){ closeDrawer(); return; }
 if (t.closest('#comini')){ setMini(false); document.getElementById('cosel')?.focus(); return; }
 const h = t.closest('#nav .ngh');
 if (h){ const g = h.closest('.ng'); if (isMini()) (fly === g && g.classList.contains('pin') ? closeFly() : showFly(g, true)); else toggleGroup(g); return; }
 if (t.closest('#nav a')){ closeFly(); hideTip(); closeDrawer(false); return; }
 if (fly && !t.closest('#nav .ng.fly')) closeFly();
});
document.addEventListener('keydown', e => {
 if (e.key !== 'Escape') return;
 if (fly){ e.preventDefault(); closeFly(true); return; }
 if (root.dataset.drawer === 'open'){ e.preventDefault(); closeDrawer(); }
});
document.addEventListener('mouseover', e => {
 if (!isMini()) return;
 const g = e.target.closest('#nav .ng');
 if (g && g !== fly && !fly?.classList.contains('pin')) showFly(g);
 const tt = e.target.closest('.nrows .ni, #navtog, #comini');
 if (tt) showTip(tt); else hideTip();
});
document.addEventListener('mouseout', e => {
 if (!isMini()) return;
 if (fly && !fly.classList.contains('pin') && !fly.contains(e.relatedTarget)) closeFly();
 if (!e.relatedTarget?.closest?.('.nrows .ni, #navtog, #comini')) hideTip();
});
document.addEventListener('focusin', e => {
 if (!isMini() || quiet) return;
 const g = e.target.closest('#nav .ng');
 if (fly && fly !== g) closeFly();
 if (g && g !== fly) showFly(g);
 const tt = e.target.closest('.nrows .ni, #navtog, #comini');
 if (tt) showTip(tt); else hideTip();
});
addEventListener('resize', () => { if (fly) place(fly.querySelector('.ngb'), fly.querySelector('.ngh')); hideTip(); });
document.addEventListener('scroll', e => { if (e.target.id === 'nav'){ closeFly(); hideTip(); } }, true);
addEventListener('DOMContentLoaded', sync);
})();
