/* =====================================================================================
   Founder Ownership Setup (Shareholders, Stage 1). Loaded after captable.js, attached through P4.ext.
   Views: #founder-setup[/1-4] (guided page: founders, template, allocation, summary) and #founder-convert.
   The server (server/founders.py) stores and validates the proposal and works out every share count used in a
   conversion. The browser only adds up the percentages typed on screen, so the chart and the total update while
   the user types. A proposal is a plan: nothing here touches the share ledger until the user converts it.
   ===================================================================================== */
(() => {
const FULL = 10000;                     // 100.00 % in hundredths
const STEPS = ['Founders', 'Ownership template', 'Adjust ownership', 'Summary'];
const ROLE_OPTS = [['ceo', 'CEO'], ['cto', 'CTO'], ['coo', 'COO'], ['cofounder', 'Co-founder'], ['other', 'Other']];
const ST_TONE = {draft: '', proposed: 'blu', confirmed: 'gr', converted: 'gr'};
let X, L, H;
let W = null;                           // wizard state {cid, key, founders, template, step, notice}
const UI = {existing: false, conv: null};
let seq = 0;

window.P4.ext.push((x, l, h) => {
 X = x; L = l; H = h;
 Object.assign(X.V, {'founder-setup': setupView, 'founder-convert': convertView});
 window.P4.NEEDS_CO.push('founder-setup', 'founder-convert');
 const navOf = window.P2.navOf;
 window.P2.navOf = r => (r === 'founder-setup' || r === 'founder-convert') ? 'shareholders' : navOf(r);
});

/* ---------------- helpers ---------------- */
const esc = v => X.esc(v);
const data = () => H.get('/founder-ownership');
const hund = v => { if (v === '' || v == null) return 0; const n = Number(v); return Number.isFinite(n) ? Math.round(n * 100) : NaN; };
const fmtP = h => `${(h / 100).toLocaleString('en-IN', {maximumFractionDigits: 2})}%`;
const pctOk = v => { if (v === '' || v == null) return true; const n = Number(v); return Number.isFinite(n) && n >= 0 && n <= 100 && Math.abs(n * 100 - Math.round(n * 100)) < 1e-6; };
const roleL = r => (ROLE_OPTS.find(([k]) => k === r) || [, ''])[1];
const swatch = c => `<i class="fo-sw fo-c${c}" aria-hidden="true"></i>`;
const blank = c => ({k: ++seq, c, id: null, full_name: '', founder_type: 'individual', email: '', phone: '', founder_role: '', ownership_percentage: '', shareholder_id: null, include: true});
const freeColour = () => { const used = new Set(W.founders.map(f => f.c)); for (let i = 0; i < 8; i++) if (!used.has(i)) return i; return 0; };
const totalH = fs => fs.reduce((a, f) => a + (Number.isNaN(hund(f.ownership_percentage)) ? 0 : hund(f.ownership_percentage)), 0);

function initW(d){
 const cid = X.CUR().id, p = d.plan, key = p ? `${p.id}:${p.updated_at}` : 'new';
 if (W && W.cid === cid && W.key === key) return W;
 const src = p ? p.founders : (d.prefill?.length ? d.prefill : [{}]);
 W = {cid, key, template: p?.template || null, step: p?.step || 1, notice: null,
  founders: src.map((f, i) => ({...blank(i), ...f, full_name: f.full_name || '', email: f.email || '', phone: f.phone || '', founder_role: f.founder_role || '',
   ownership_percentage: f.ownership_percentage ? String(f.ownership_percentage) : (p ? '0' : ''), k: ++seq, c: i % 8, include: true}))};
 return W;
}
function payload(status, step){
 return {status, step, template: W.template, founders: W.founders.map(f => ({id: f.id, full_name: f.full_name.trim(), founder_type: f.founder_type, email: f.email.trim() || null,
  phone: f.phone.trim() || null, founder_role: f.founder_role || null, ownership_percentage: hund(f.ownership_percentage) / 100, shareholder_id: f.shareholder_id || null}))};
}

/* ---------------- donut (SVG) ---------------- */
function donut(rows, total, size = 200){
 const r = 80, sw = 26, C = 2 * Math.PI * r, scale = Math.max(total, FULL);
 const segs = rows.filter(x => x.h > 0);
 const gap = segs.length + (total < FULL ? 1 : 0) > 1 ? 2 : 0;
 let off = 0;
 const arcs = segs.map(x => { const len = C * x.h / scale; const s = `<circle class="seg fo-c${x.c}" r="${r}" cx="100" cy="100" fill="none" stroke="var(--c)" stroke-width="${sw}"
  stroke-dasharray="${Math.max(0, len - gap)} ${C}" stroke-dashoffset="${-off}"><title>${esc(x.name || 'Unnamed founder')}: ${fmtP(x.h)}</title></circle>`; off += len; return s; }).join('');
 const free = total < FULL ? `<circle class="seg" r="${r}" cx="100" cy="100" fill="none" stroke="var(--fo-free)" stroke-width="${sw}" stroke-dasharray="${Math.max(0, C * (FULL - total) / scale - gap)} ${C}" stroke-dashoffset="${-off}"><title>Unallocated: ${fmtP(FULL - total)}</title></circle>` : '';
 const label = rows.map(x => `${x.name || 'Unnamed founder'} ${fmtP(x.h)}`).join(', ') + (total < FULL ? `, unallocated ${fmtP(FULL - total)}` : '');
 return `<svg class="fo-donut" viewBox="0 0 200 200" width="${size}" height="${size}" role="img" aria-label="Ownership: ${esc(label)}">
  <circle r="${r}" cx="100" cy="100" fill="none" stroke="var(--fo-free)" stroke-width="${sw}" opacity="${segs.length ? 0 : 1}"></circle>
  <g transform="rotate(-90 100 100)">${arcs}${free}</g>
  <text x="100" y="100" text-anchor="middle" class="c1" ${total > FULL ? 'style="fill:var(--red)"' : ''}>${fmtP(total)}</text><text x="100" y="122" text-anchor="middle" class="c2">allocated</text></svg>`;
}
const legend = (rows, total) => `<ul class="fo-legend">${rows.map(x => `<li>${swatch(x.c)}<span>${esc(x.name || 'Unnamed founder')}</span><b>${fmtP(x.h)}</b></li>`).join('')}
 ${total < FULL ? `<li class="free"><i class="fo-sw" aria-hidden="true"></i><span>Unallocated</span><b>${fmtP(FULL - total)}</b></li>` : ''}</ul>`;
function state(total){
 if (total > FULL) return `<span class="fo-state bad">${X.ic('alert')} Over by ${fmtP(total - FULL)}. Reduce someone's share.</span>`;
 if (total < FULL) return `<span class="fo-state warn">${fmtP(FULL - total)} not allocated yet</span>`;
 return `<span class="fo-state ok">${X.ic('check')} Fully allocated</span>`;
}
const chartRows = () => W.founders.map(f => ({name: f.full_name.trim(), c: f.c, h: Number.isNaN(hund(f.ownership_percentage)) ? 0 : hund(f.ownership_percentage)}));
const planRows = p => p.founders.map((f, i) => ({name: f.full_name, c: i % 8, h: hund(f.ownership_percentage)}));

/* ---------------- guided page ---------------- */
function frame(step, body, d){
 const steps = `<ol class="fo-steps" aria-label="Progress">${STEPS.map((s, i) => `<li class="${i + 1 < step ? 'done' : ''}" ${i + 1 === step ? 'aria-current="step"' : ''}><span>${esc(s)}</span></li>`).join('')}</ol>`;
 return `<div class="fo-page"><p class="sm fo-back"><a href="#shareholders">← Shareholders</a></p><h1>Set up your company's ownership</h1>
  <p class="lede">${esc(d.company.name)} · Step ${step} of 4. You can configure the share details later.</p>${steps}${body}</div>`;
}
function setupView(){
 const d = data();
 if (d === undefined) return `<h1>Set up your company's ownership</h1>${H.loading}`;
 if (!d) return '<h1>Set up your company\'s ownership</h1>';
 if (!d.can_manage || d.plan?.status === 'converted') return frameView(d);
 initW(d);
 const a = Number(X.arg());
 const step = a >= 1 && a <= 4 ? a : W.step || 1;
 if (step !== W.step) W.step = step;
 return frame(step, [step1, step2, step3, step4][step - 1](d), d);
}
function frameView(d){            // read-only: a viewer, or a converted proposal kept as a record
 const p = d.plan;
 const head = `<div class="fo-page"><p class="sm fo-back"><a href="#shareholders">← Shareholders</a></p><h1>Proposed Founder Ownership</h1>`;
 if (!p) return head + '<section class="card fo-card"><p class="empty">No founder ownership has been proposed yet.</p></section></div>';
 return head + `<p class="lede">${esc(d.company.name)}</p>${summaryCard(d, p.founders.map((f, i) => ({...f, c: i % 8})), p)}</div>`;
}

/* step 1 – founders */
function step1(d){
 const max = d.max_founders;
 const items = W.founders.map((f, i) => `<li class="fo-f" data-k="${f.k}">${swatch(f.c)}
  <div><div class="fo-grid">${L.inp('full_name', `Full name`, f.full_name, `required maxlength="150" autocomplete="name" data-fo="f" aria-label="Founder ${i + 1} full name"`)}
   ${L.sel('founder_type', 'Founder type', Object.entries(d.founder_types), f.founder_type).replace('<option value="">—</option>', '').replace('<select', '<select data-fo="f"')}
   ${L.sel('founder_role', 'Role <small>(optional)</small>', ROLE_OPTS, f.founder_role).replace('<select', '<select data-fo="f"')}</div>
   <details class="fo-more" ${f.email || f.phone ? 'open' : ''}><summary>Contact details (optional)</summary><div class="fo-grid2">
    ${L.inp('email', 'Email <small>(optional)</small>', f.email, 'type="email" maxlength="254" autocomplete="off" data-fo="f"')}${L.inp('phone', 'Contact number <small>(optional)</small>', f.phone, 'type="tel" maxlength="20" autocomplete="off" data-fo="f"')}</div></details>
   ${f.shareholder_id ? '<p class="fo-link">Linked to this person\'s existing shareholder record.</p>' : ''}<p class="err sm" data-err="${f.k}"></p></div>
  <div class="fo-tools"><button type="button" class="btn ghost" data-fo="up" aria-label="Move ${esc(f.full_name || 'founder')} up" ${i ? '' : 'disabled'}>↑</button>
   <button type="button" class="btn ghost" data-fo="down" aria-label="Move ${esc(f.full_name || 'founder')} down" ${i < W.founders.length - 1 ? '' : 'disabled'}>↓</button>
   <button type="button" class="btn ghost" data-fo="rm" aria-label="Remove ${esc(f.full_name || 'founder')}" ${W.founders.length > 1 ? '' : 'disabled'}>Remove</button></div></li>`).join('');
 return `<section class="card fo-card" data-fo-step="1"><h2>Who are the founders of your company?</h2><p class="lede">Add the people who started or are starting this business. We don't need identity numbers now.</p>
  ${notice()}<ol class="fo-list">${items}</ol>
  ${W.founders.length < max ? `<button type="button" class="btn fo-add" data-fo="add">+ Add another founder</button>` : `<p class="sm mute fo-add">You can add up to ${max} founders here.</p>`}
  ${foot('<button type="button" class="btn ghost fo-lg" data-fo="exit">Save and exit</button>', '<button type="button" class="btn pri fo-lg" data-fo="next">Continue</button>')}</section>`;
}
/* step 2 – template */
function step2(d){
 const n = W.founders.length;
 const cards = d.templates.map(t => {
  const fits = t.split.length === n;
  const bar = t.split.length ? `<span class="fo-split" aria-hidden="true">${t.split.map((v, i) => `<i class="fo-c${i}" style="width:${v}%"></i>`).join('')}</span><span class="fo-nums">${t.split.map(v => v + '%').join(' · ')}</span>` : '<span class="fo-nums">Your own percentages</span>';
  return `<button type="button" class="fo-tpl" data-fo="tpl" data-t="${esc(t.key)}" aria-pressed="${W.template === t.key}"><b>${esc(t.label)}</b>${bar}<span class="sm">${esc(t.description)}</span>${fits ? H.pill(`Fits your ${n} founder${n === 1 ? '' : 's'}`, 'gr') : ''}</button>`;
 }).join('');
 return `<section class="card fo-card" data-fo-step="2"><h2>How would you like to divide ownership?</h2><p class="lede">Pick a starting point. You can change every number on the next step.</p>
  ${notice()}<div class="fo-tpls" role="group" aria-label="Ownership templates">${cards}</div><p class="sm mute">${esc(d.template_note)}</p>
  ${foot('<button type="button" class="btn ghost fo-lg" data-fo="go" data-s="1">Back</button>', `<button type="button" class="btn ghost fo-lg" data-fo="skip">Skip, I'll set them myself</button><button type="button" class="btn pri fo-lg" data-fo="next">Continue</button>`)}</section>`;
}
/* step 3 – allocation */
function step3(d){
 const rows = W.founders.map((f, i) => `<div class="fo-r fo-c${f.c}" data-k="${f.k}">${swatch(f.c)}
   <input name="full_name" value="${esc(f.full_name)}" maxlength="150" required data-fo="f" aria-label="Founder ${i + 1} name" placeholder="Founder name">
   <select name="founder_role" data-fo="f" class="fo-role" aria-label="Role of founder ${i + 1}"><option value="">Role</option>${H.opt(ROLE_OPTS, f.founder_role)}</select>
   <div class="fo-pct"><input type="range" min="0" max="100" step="0.5" value="${Number(f.ownership_percentage) || 0}" data-fo="range" aria-label="Ownership of ${esc(f.full_name || 'founder ' + (i + 1))} (slider)">
    <span class="fo-pin"><input name="ownership_percentage" inputmode="decimal" value="${esc(f.ownership_percentage)}" data-fo="f" placeholder="0" aria-label="Ownership of ${esc(f.full_name || 'founder ' + (i + 1))}, percent"></span></div>
   <label class="fo-inc" title="Include in &quot;Distribute equally&quot;"><input type="checkbox" data-fo="inc" ${f.include ? 'checked' : ''} aria-label="Include ${esc(f.full_name || 'founder ' + (i + 1))} when distributing equally"> Split</label>
   <button type="button" class="btn ghost fo-x" data-fo="rm" aria-label="Remove ${esc(f.full_name || 'founder')}" title="Remove founder" ${W.founders.length > 1 ? '' : 'disabled'}>✕</button>
   <p class="err" data-err="${f.k}" role="alert"></p></div>`).join('');
 return `<section class="card fo-card" data-fo-step="3"><h2>Adjust each founder's ownership</h2><p class="lede">Type a percentage or drag the slider. The chart updates as you go, and the total can't go over 100%.</p>
  ${notice()}<div class="fo-alloc"><div><div class="fo-rows"><div class="fo-r head"><span></span><span>Founder</span><span>Role</span><span>Ownership</span><span>Equal split</span><span></span></div>${rows}
   <div class="fo-r tot"><span></span><span>Total allocated</span><span></span><span class="num" data-live="total"></span><span></span><span></span></div></div>
   <div class="fo-split-act"><button type="button" class="btn" data-fo="equal" data-live="equal">Distribute equally</button><span class="sm mute" data-live="equal-help"></span>
    ${W.founders.length < d.max_founders ? '<button type="button" class="btn ghost" data-fo="add">+ Add founder</button>' : ''}</div></div>
   <aside class="fo-side" aria-label="Ownership chart"><div data-live="donut"></div><div data-live="state" aria-live="polite"></div><div data-live="legend" style="width:100%"></div></aside></div>
  ${foot('<button type="button" class="btn ghost fo-lg" data-fo="go" data-s="2">Back</button>', '<button type="button" class="btn ghost fo-lg" data-fo="exit">Save and exit</button><button type="button" class="btn pri fo-lg" data-fo="next">Review summary</button>')}</section>`;
}
/* step 4 – summary */
function step4(d){
 const p = d.plan, total = totalH(W.founders);
 const rows = W.founders.map(f => ({...f, ownership_percentage: hund(f.ownership_percentage) / 100, role_label: roleL(f.founder_role), founder_type_label: d.founder_types[f.founder_type]}));
 const ok = total === FULL && W.founders.every(f => hund(f.ownership_percentage) > 0);
 return summaryCard(d, rows, p, `${total !== FULL ? `<div class="fo-note warn">${fmtP(FULL - total)} of the company isn't allocated yet. Go back and allocate it before saving.</div>` : ''}
  ${total === FULL && !ok ? '<div class="fo-note warn">Every founder needs some ownership. Give them a share, or remove them.</div>' : ''}
  <div class="ferr"></div>${foot('<button type="button" class="btn ghost fo-lg" data-fo="go" data-s="3">Go back and edit</button>', `<button type="button" class="btn pri fo-lg" data-fo="propose" ${ok ? '' : 'disabled'}>Save Proposed Ownership</button>`)}`);
}
function summaryCard(d, founders, p, extra = ''){
 const rows = founders.map(f => ({name: f.full_name, c: f.c, h: hund(f.ownership_percentage)}));
 const total = rows.reduce((a, r) => a + r.h, 0);
 const st = p;
 const meta = [['Company', esc(d.company.name)], ['Founders', founders.length], ['Total allocated ownership', fmtP(total)],
  ['Date created', esc(H.dS(p?.created_at || H.today()))], ...(p?.updated_at && p.updated_at !== p.created_at ? [['Last updated', esc(H.dS(p.updated_at))]] : []),
  ['Status', st ? H.pill(st.status_label, ST_TONE[st.status] ?? '') : H.pill('Not saved yet')]];
 const dir = H.tbl(['Founder', 'Role', 'Type', 'Email', 'Ownership'], founders.map(f => `<tr>${H.td('Founder', `${swatch(f.c)}<b>${esc(f.full_name)}</b>`)}${H.td('Role', esc(f.role_label || '—'))}
  ${H.td('Type', esc(f.founder_type_label || d.founder_types[f.founder_type] || ''))}${H.td('Email', esc(f.email || '—'))}${H.td('Ownership', `<b>${fmtP(hund(f.ownership_percentage))}</b>`, 'num')}</tr>`), '');
 const conv = p?.status === 'converted' && p.transaction ? `<div class="fo-note"><span>Converted to shareholding on ${esc(H.dS(p.converted_at))} as <a href="#share-tx/${esc(p.transaction.id)}"><b>${esc(p.transaction.ref)}</b></a> (${H.n0(p.conversion?.total_shares)} shares of ${H.rs(p.conversion?.face_value)}). This proposal is kept unchanged as a record.</span></div>` : '';
 return `<section class="card fo-card" data-fo-step="4"><span class="fo-tag">${esc(d.label)}</span><h2>Ownership summary</h2><p class="lede">${extra ? 'Check the split before you save it. You can come back and change it until it is converted into shareholding.' : p?.status === 'converted' ? 'The founders\' original proposal, kept as a record. Shareholdings now change only through the share register.' : 'The founders\' proposed split of ownership.'}</p>
  ${conv}<dl class="fo-meta">${meta.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>
  <div class="fo-sum"><div>${donut(rows, total)}${legend(rows, total)}</div><div class="fo-dir">${dir}</div></div>
  <p class="fo-dis">${esc(d.disclaimer)}</p>${extra}</section>`;
}
const foot = (left, right) => `<div class="fo-foot"><span>${left}</span><span>${right}</span></div>`;
function notice(){
 const n = W.notice; if (!n) return '';
 return `<div class="fo-note ${n.tone || ''}" role="status"><span>${esc(n.text)}</span>${n.undo ? '<button type="button" class="btn sm" data-fo="undo">Undo</button>' : ''}<button type="button" class="btn sm ghost" data-fo="dismiss" aria-label="Dismiss">Dismiss</button></div>`;
}

/* live refresh of the allocation step (no full re-render while typing) */
function live(){
 const root = document.querySelector('[data-fo-step="3"]'); if (!root) return;
 const rows = chartRows(), total = totalH(W.founders);
 const set = (k, html) => { const el = root.querySelector(`[data-live="${k}"]`); if (el) el.innerHTML = html; };
 set('donut', donut(rows, total)); set('state', state(total)); set('legend', legend(rows, total));
 const t = root.querySelector('[data-live="total"]'); if (t){ t.textContent = fmtP(total); t.style.color = total > FULL ? 'var(--red)' : total < FULL ? 'var(--or)' : ''; }
 const sel = W.founders.filter(f => f.include), rem = FULL - total, eq = root.querySelector('[data-live="equal"]');
 if (eq){ eq.disabled = rem <= 0 || !sel.length; eq.textContent = rem > 0 ? `Distribute remaining ${fmtP(rem)} equally` : 'Distribute equally'; }
 set('equal-help', rem <= 0 ? 'Nothing left to distribute.' : sel.length ? `Shared between the ${sel.length} founder${sel.length === 1 ? '' : 's'} ticked "Split".` : 'Tick "Split" for at least one founder.');
 for (const f of W.founders){
  const e = root.querySelector(`[data-err="${f.k}"]`); if (!e) continue;
  e.textContent = !pctOk(f.ownership_percentage) ? 'Enter a percentage from 0 to 100, with at most two decimals.' : '';
 }
 const next = root.querySelector('[data-fo="next"]'); if (next) next.disabled = total > FULL || W.founders.some(f => !pctOk(f.ownership_percentage));
}

/* ---------------- actions ---------------- */
const byK = el => W.founders.find(f => String(f.k) === el.closest('[data-k]')?.dataset.k);
function namesOk(){
 let ok = true; const seen = new Set();
 for (const f of W.founders){
  const n = f.full_name.trim().toLowerCase(), e = document.querySelector(`[data-err="${f.k}"]`);
  const msg = !n ? 'Enter the founder\'s full name.' : seen.has(n) ? 'Two founders have the same name. Make each name distinct.' : '';
  if (msg){ ok = false; if (e) e.textContent = msg; }
  seen.add(n);
 }
 return ok;
}
async function save(status, step){
 const r = await L.api('PUT', `${H.base()}/founder-ownership`, payload(status, step));
 H.cur()['/founder-ownership'] = r;
 W.key = r.plan ? `${r.plan.id}:${r.plan.updated_at}` : W.key;
 W.founders.forEach((f, i) => { const s = r.plan?.founders[i]; if (s) f.id = s.id; });
 return r;
}
const fieldMsg = x => x.fields ? Object.values(x.fields).join(' ') : x.message;
function go(step){ W.step = step; location.hash = `founder-setup/${step}`; }
function applyTemplate(d, key){
 const t = d.templates.find(x => x.key === key); W.template = key;
 if (!t || !t.split.length){ W.notice = {text: 'Custom split: set each founder\'s percentage on the next step.'}; return; }
 const added = Math.max(0, t.split.length - W.founders.length);
 while (W.founders.length < t.split.length) W.founders.push(blank(freeColour()));
 W.founders.forEach((f, i) => { f.ownership_percentage = String(t.split[i] ?? 0); });
 const zero = W.founders.length - t.split.length;
 W.notice = {tone: added || zero ? 'warn' : '', text: `${t.label} applied: ${W.founders.map((f, i) => `${f.full_name.trim() || `Founder ${i + 1}`} ${t.split[i] ?? 0}%`).join(', ')}.`
  + (added ? ` ${added} founder row${added === 1 ? ' was' : 's were'} added: enter their names on the next step.` : '')
  + (zero ? ` ${zero} founder${zero === 1 ? ' has' : 's have'} 0%: adjust the split on the next step.` : '')};
}
function equalSplit(){
 const sel = W.founders.filter(f => f.include), rem = FULL - totalH(W.founders);
 if (rem <= 0 || !sel.length) return;
 const each = Math.floor(rem / sel.length); let extra = rem - each * sel.length;
 sel.forEach(f => { const add = each + (extra-- > 0 ? 1 : 0); f.ownership_percentage = String((Math.max(0, hund(f.ownership_percentage) || 0) + add) / 100); });
 W.notice = {text: `${fmtP(rem)} shared equally between ${sel.map(f => f.full_name.trim() || 'an unnamed founder').join(', ')}.`};
}

document.addEventListener('input', e => {
 const el = e.target; if (!W || !el.closest('[data-fo-step]')) return;
 const f = byK(el); if (!f) return;
 if (el.dataset.fo === 'f'){ f[el.name] = el.value; if (el.name === 'ownership_percentage'){ const r = el.closest('.fo-r')?.querySelector('[data-fo="range"]'); if (r && pctOk(el.value)) r.value = Number(el.value) || 0; } }
 else if (el.dataset.fo === 'range'){
  const others = totalH(W.founders) - (hund(f.ownership_percentage) || 0);
  let v = Math.min(Number(el.value), (FULL - others) / 100);              // the slider stops where 100% is reached
  v = Math.max(0, Math.round(v * 100) / 100); if (Number(el.value) !== v) el.value = v;
  f.ownership_percentage = String(v);
  const box = el.closest('.fo-r')?.querySelector('input[name="ownership_percentage"]'); if (box) box.value = f.ownership_percentage;
 }
 else if (el.dataset.fo === 'inc') f.include = el.checked;
 const err = document.querySelector(`[data-err="${f.k}"]`); if (err && el.name === 'full_name') err.textContent = '';
 live();
});
document.addEventListener('change', e => { const el = e.target; if (W && el.dataset.fo === 'inc' && el.closest('[data-fo-step]')){ const f = byK(el); if (f){ f.include = el.checked; live(); } } });

document.addEventListener('click', async e => {
 const t = e.target.closest('[data-fo],[data-foa]'); if (!t || !X || !window.P2?.on) return;
 const a = t.dataset.fo || t.dataset.foa, d = data();
 try {
  if (t.dataset.foa){ await overviewAction(a, t); return; }
  if (!W || !d || t.tagName === 'INPUT' || t.tagName === 'SELECT') return;
  const f = byK(t), i = f ? W.founders.indexOf(f) : -1;
  if (a === 'add'){ W.founders.push(blank(freeColour())); W.notice = null; X.render(); document.querySelector(`[data-k="${W.founders.at(-1).k}"] input[name="full_name"]`)?.focus(); }
  else if (a === 'rm' && f){
   const was = hund(f.ownership_percentage) || 0;
   W.undo = {f, i}; W.founders.splice(i, 1);
   W.notice = {tone: 'warn', undo: true, text: `Removed ${f.full_name.trim() || 'a founder'}${was ? `. Their ${fmtP(was)} is now unallocated; nobody else's share was changed` : ''}.`};
   X.render();
  }
  else if (a === 'undo' && W.undo){ W.founders.splice(W.undo.i, 0, W.undo.f); W.undo = null; W.notice = null; X.render(); }
  else if (a === 'dismiss'){ W.notice = null; X.render(); }
  else if ((a === 'up' || a === 'down') && f){ const j = a === 'up' ? i - 1 : i + 1; [W.founders[i], W.founders[j]] = [W.founders[j], W.founders[i]]; X.render(); document.querySelector(`[data-k="${f.k}"] [data-fo="${a}"]`)?.focus(); }
  else if (a === 'tpl'){ applyTemplate(d, t.dataset.t); X.render(); }
  else if (a === 'skip'){ W.template = 'custom'; W.notice = null; go(3); }
  else if (a === 'go'){ W.notice = null; go(Number(t.dataset.s)); }
  else if (a === 'equal'){ equalSplit(); X.render(); }
  else if (a === 'next' || a === 'exit'){
   const step = W.step;
   if ((step === 1 || step === 3 || a === 'exit') && !namesOk()) return X.toast('Add a name for every founder.', 'err');
   if (step === 3 && totalH(W.founders) > FULL) return X.toast('The total is over 100%. Reduce someone\'s share first.', 'err');
   if (step === 2 && !W.template) applyTemplate(d, W.founders.length <= 4 ? ['solo', 'two', 'three', 'four'][W.founders.length - 1] : 'custom');
   const next = a === 'exit' ? step : step + 1;
   if (W.founders.every(f => f.full_name.trim())) await save('draft', next);
   if (a === 'exit'){ X.toast('Draft saved. Nothing about your shareholding has changed.', 'ok'); location.hash = 'shareholders'; return; }
   if (step !== 2) W.notice = null;
   go(next);
  }
  else if (a === 'propose'){
   t.disabled = true;
   await save('proposed', 4);
   await H.done('Proposed founder ownership saved. It is a plan, not issued shares.');
   W = null; location.hash = 'shareholders';
  }
 } catch (x) {
  const err = document.querySelector('[data-fo-step] .ferr');
  if (err) err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`;
  X.toast(fieldMsg(x), 'err'); if (a === 'propose') t.disabled = false;
 }
});
/* after each render of the allocation step, draw the live parts */
new MutationObserver(() => { if (document.querySelector('[data-fo-step="3"] [data-live="donut"]:empty')) live(); }).observe(document.documentElement, {childList: true, subtree: true});

/* ---------------- Shareholders overview: entry point and proposal card ---------------- */
function hero(m, s){
 const counts = s?.legacy?.rows?.some(x => x.shares);
 return `<section class="card fo-hero"><div><h2>Set up your company's ownership</h2>
  <p>Start by adding your founders and deciding how ownership will be divided. You can configure the share details later.</p>
  ${counts ? '<div class="fo-note">Your company profile already lists share counts. Choose "I Already Have Shareholding Records" to confirm them as your starting shareholding.</div>' : ''}
  <div class="fo-acts">${m ? '<a class="btn pri fo-lg" href="#founder-setup/1">Set Up Founder Ownership</a>' : ''}<button type="button" class="btn fo-lg" data-foa="existing">I Already Have Shareholding Records</button></div>
  ${m ? '' : '<p class="sm mute">Your role can view the shareholding but not set it up.</p>'}</div>
  <svg class="fo-ill" viewBox="0 0 200 200" aria-hidden="true"><g transform="rotate(-90 100 100)"><circle class="fo-c0" r="70" cx="100" cy="100" fill="none" stroke="var(--c)" stroke-width="30" stroke-dasharray="${2 * Math.PI * 70 * .5 - 3} 999"/>
  <circle class="fo-c1" r="70" cx="100" cy="100" fill="none" stroke="var(--c)" stroke-width="30" stroke-dasharray="${2 * Math.PI * 70 * .3 - 3} 999" stroke-dashoffset="${-2 * Math.PI * 70 * .5}"/>
  <circle class="fo-c2" r="70" cx="100" cy="100" fill="none" stroke="var(--c)" stroke-width="30" stroke-dasharray="${2 * Math.PI * 70 * .2 - 3} 999" stroke-dashoffset="${-2 * Math.PI * 70 * .8}"/></g></svg></section>`;
}
function planCard(d, m, compact){
 const p = d.plan, rows = planRows(p), total = rows.reduce((a, r) => a + r.h, 0), cv = d.conversion;
 const meta = [['Founders', p.founders.length], ['Allocated', fmtP(total)], ['Last updated', esc(H.dS(p.updated_at))], ['Setup status', H.pill(p.status_label, ST_TONE[p.status] ?? '')]];
 const tx = p.status === 'converted' && p.transaction ? `<p class="sm">Converted on ${esc(H.dS(p.converted_at))} as <a href="#share-tx/${esc(p.transaction.id)}"><b>${esc(p.transaction.ref)}</b></a>. The proposal is kept as a record.</p>` : '';
 const acts = p.status === 'converted' ? '<a class="btn" href="#founder-setup">View proposal</a>' : m ? `<a class="btn ${p.status === 'draft' ? 'pri' : ''}" href="#founder-setup/${p.status === 'draft' ? p.step : 4}">${p.status === 'draft' ? 'Continue setup' : 'Edit proposal'}</a>
   <button type="button" class="btn ${p.status !== 'draft' ? 'pri' : ''}" data-foa="convert" ${cv.available ? '' : 'disabled aria-describedby="fo-why"'}>Convert to Shareholding</button>` : '<a class="btn" href="#founder-setup">View proposal</a>';
 const why = p.status !== 'converted' && m && !cv.available ? `<ul class="fo-why" id="fo-why">${cv.reasons.map(r => `<li>${esc(r)}</li>`).join('')}</ul>` : '';
 return `<section class="card sec"><div class="sech"><div><span class="fo-tag">${esc(d.label)}</span><h2>${p.status === 'draft' ? 'Founder ownership (draft)' : 'Founder ownership plan'}</h2></div><span>${acts}</span></div>
  <div class="fo-ov">${donut(rows, total, 160)}<div><dl class="fo-meta">${meta.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>${compact ? '' : legend(rows, total)}${tx}
   <p class="fo-dis">${esc(p.status === 'converted' ? 'The cap table now comes from the share register. This plan does not change it.' : d.disclaimer)}</p>${why}</div></div></section>`;
}
/* replaces the start panel of an empty share register; legacy() renders the existing workflow */
function startPanel(s, m, legacy){
 const d = data();
 if (d === undefined) return H.loading;
 if (!d) return legacy();
 const back = `<p class="sm"><button type="button" class="btn sm ghost" data-foa="founder-first">← Back to founder ownership setup</button></p>`;
 if (UI.existing) return back + legacy();
 if (d.plan) return planCard(d, m) + `<p class="sm mute">Already have shareholding records? <button type="button" class="btn sm ghost" data-foa="existing">Record them instead</button></p>`;
 return hero(m, s);
}
/* below the overview once the register has started: the proposal stays visible as a record */
function overviewCard(s, m){
 const d = data();
 return d?.plan ? planCard(d, m, true) : '';
}
async function overviewAction(a){
 if (a === 'existing'){ UI.existing = true; X.render(); }
 else if (a === 'founder-first'){ UI.existing = false; X.render(); }
 else if (a === 'convert'){ UI.conv = null; location.hash = 'founder-convert'; }
}
window.FOUNDERS = {startPanel, overviewCard};

/* ---------------- conversion ---------------- */
function convertView(){
 const d = data();
 const head = `<div class="fo-page fo-conv"><p class="sm fo-back"><a href="#shareholders">← Shareholders</a></p><h1>Convert to shareholding</h1>`;
 if (d === undefined) return head + H.loading + '</div>';
 if (!d) return head + '</div>';
 const p = d.plan, cv = d.conversion;
 if (!p || !cv.available) return head + `<section class="card fo-card"><p>This proposal can't be converted right now:</p><ul class="fo-why">${(cv.reasons || []).map(r => `<li>${esc(r)}</li>`).join('')}</ul>
  <p><a class="btn" href="#shareholders">Back to Shareholders</a></p></section></div>`;
 const co = d.company;
 const face = UI.conv?.face_value ?? co.face_value ?? 10;
 const shares = UI.conv?.total_shares ?? (co.paid_up_capital && face ? Math.round(co.paid_up_capital / face) || 10000 : 10000);
 UI.conv ||= {allotment_date: co.incorporation_date, face_value: face, total_shares: shares, shares: {}, preview: null};
 const c = UI.conv;
 return head + `<p class="lede">Turn your proposed founder ownership into the company's first shareholding. Nothing is recorded until you confirm on this page.</p>
  <form data-foform="convert" class="card fo-card" novalidate>
   <h2>1. Share details</h2><p class="sm mute">Usually found in your Memorandum of Association and incorporation documents.</p>
   <div class="fgrid">${L.inp('allotment_date', 'Allotment date', c.allotment_date, `type="date" required min="${esc(co.incorporation_date)}" max="${H.today()}"`, 'Usually the date of incorporation.')}
    ${L.inp('face_value', 'Face value per share (₹)', c.face_value, `type="number" min="0.01" step="any" required ${co.face_value ? 'readonly' : ''}`, co.face_value ? 'Set by your share class.' : 'The nominal value of one share, often ₹10 or ₹1.')}
    ${L.inp('total_shares', 'Total initial shares', c.total_shares, 'type="number" min="1" step="1" inputmode="numeric" required', 'How many shares the founders receive in total.')}</div>
   <h2 style="margin-top:var(--sp-6)">2. Review the allocation</h2><p class="sm mute">Worked out from each founder's proposed percentage. You can correct any share count.</p>
   <div data-fo-pv>${H.loading}</div>
   <h2 style="margin-top:var(--sp-6)">3. Confirm</h2>
   <label class="chk"><input type="checkbox" name="confirm" value="1" required> <span>I confirm these shares were issued to the founders on the allotment date, for example as the subscribers to the Memorandum.</span></label>
   <p class="sm mute">This records the initial shareholding in your share register through the usual ledger checks. It takes legal effect from the allotment date: a snapshot is kept and your requirements are re-checked. Later corrections are made with a reversal. Your proposal is kept unchanged.</p>
   <div class="ferr"></div>${foot('<a class="btn ghost fo-lg" href="#shareholders">Cancel</a>', '<button class="btn pri fo-lg" data-fo-go>Convert to Shareholding</button>')}</form></div>`;
}
function pvTable(pv){
 const tot = pv.rows.reduce((a, r) => a + r.shares, 0);
 return `${pv.shares_error ? `<div class="fo-note bad" role="alert">${esc(pv.shares_error)}</div>` : ''}${pv.capital_error ? `<div class="fo-note bad">${esc(pv.capital_error)}</div>` : ''}${pv.warnings.map(w => `<div class="fo-note warn">${esc(w)}</div>`).join('')}
  ${H.tbl(['Founder', 'Proposed', 'Shares', 'Resulting ownership', 'Nominal value'], pv.rows.map(r => `<tr>${H.td('Founder', `${swatch(r.position % 8)} <b>${esc(r.full_name)}</b>${r.role_label ? ` <span class="sm mute">${esc(r.role_label)}</span>` : ''}`)}
   ${H.td('Proposed', fmtP(hund(r.proposed_percentage)), 'num')}${H.td('Shares', `<input type="number" min="1" step="1" inputmode="numeric" data-fo-sh="${esc(r.id)}" value="${r.shares}" aria-label="Shares for ${esc(r.full_name)}">${r.shares !== r.suggested_shares ? `<div class="sm mute">Suggested ${H.n0(r.suggested_shares)}</div>` : ''}`, 'num')}
   ${H.td('Resulting ownership', `<span class="${r.differs ? 'diff' : ''}">${fmtP(hund(r.resulting_percentage))}</span>`, 'num')}${H.td('Nominal value', H.rs(r.nominal_value), 'num')}</tr>`)
   .concat(`<tr class="tot">${H.td('', 'Total')}${H.td('', '100%', 'num')}${H.td('Shares', `${H.n0(tot)}${tot !== pv.total_shares ? ` <span class="err">of ${H.n0(pv.total_shares)}</span>` : ''}`, 'num')}${H.td('', '', 'num')}${H.td('Nominal value', H.rs(pv.nominal_capital), 'num')}</tr>`), '')}`;
}
let pvTimer = null, pvSeq = 0;
async function refreshPreview(){
 const box = document.querySelector('[data-fo-pv]'); if (!box || !UI.conv) return;
 const c = UI.conv, mine = ++pvSeq;
 try {
  const pv = await L.api('POST', `${H.base()}/founder-ownership/conversion-preview`, {allotment_date: c.allotment_date, face_value: Number(c.face_value), total_shares: Number(c.total_shares), shares: c.shares});
  if (mine !== pvSeq) return;
  c.preview = pv;
  const focus = document.activeElement?.dataset?.foSh, pos = document.activeElement?.selectionStart;
  box.innerHTML = pvTable(pv);
  if (focus){ const el = box.querySelector(`[data-fo-sh="${focus}"]`); if (el){ el.focus(); try { el.setSelectionRange(pos, pos); } catch (x) {} } }
 } catch (x) {
  if (mine !== pvSeq) return;
  c.preview = null;
  box.innerHTML = `<div class="fo-note bad">${x.fields ? Object.values(x.fields).map(esc).join(' ') : esc(x.message)}</div>`;
 }
}
const queuePreview = () => { clearTimeout(pvTimer); pvTimer = setTimeout(refreshPreview, 300); };
document.addEventListener('input', e => {
 const el = e.target, f = el.closest('[data-foform="convert"]'); if (!f || !UI.conv) return;
 if (el.dataset.foSh){ UI.conv.shares[el.dataset.foSh] = el.value; queuePreview(); }
 else if (['allotment_date', 'face_value', 'total_shares'].includes(el.name)){ UI.conv[el.name] = el.value; UI.conv.shares = {}; queuePreview(); }
});
new MutationObserver(() => { const b = document.querySelector('[data-fo-pv]'); if (b && !b.dataset.ready){ b.dataset.ready = 1; refreshPreview(); } })
 .observe(document.documentElement, {childList: true, subtree: true});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-foform="convert"]'); if (!f) return;
 e.preventDefault();
 const c = UI.conv, err = f.querySelector('.ferr'), btn = f.querySelector('[data-fo-go]');
 if (!f.confirm.checked){ err.innerHTML = '<p class="err">Tick the confirmation to record the shareholding.</p>'; return; }
 btn.disabled = true;
 try {
  const shares = Object.fromEntries(Object.entries(c.shares).map(([k, v]) => [k, Number(v)]));
  const r = await L.api('POST', `${H.base()}/founder-ownership/convert`, {allotment_date: c.allotment_date, face_value: Number(c.face_value), total_shares: Number(c.total_shares),
   shares, confirm: true, request_id: (crypto.randomUUID ? crypto.randomUUID() : String(Date.now())).replace(/-/g, '')});
  if (r.warnings?.length) X.toast(r.warnings.join(' '), 'warn');
  UI.conv = null; W = null;
  await H.done(`Initial shareholding recorded as ${r.transaction.ref}.`, r.event);
  location.hash = 'shareholders/cap-table';
 } catch (x) {
  err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`;
  btn.disabled = false;
 }
});
})();
