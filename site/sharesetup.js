/* =====================================================================================
   Guided shareholding setup (#shareholders/setup). Loaded after captable.js, attached through P4.ext.
   Four steps: company stage → starting point (template, company profile or an Excel cap table) → who owns what → review.
   Every share count, percentage, rounding adjustment and error comes from the server
   (POST /shareholders/setup/calculate, server/share_setup.py). The browser only keeps what the person typed.
   Recording goes through POST /shareholders/setup, which writes one initial allotment or opening balance through the
   existing share ledger. A proposed structure (POST /shareholders/plans) never changes ownership.
   ===================================================================================== */
(() => {
let X, L, H;
const W = {co: null};
const STEPS = ['Company stage', 'Starting point', 'Who owns what', 'Review'];
const DOC_TYPE = {new: 'moa_aoa', existing: 'register_extract'};

window.P4.ext.push((x, l, h) => { X = x; L = l; H = h; });
window.SSW = {view};

const esc = v => X.esc(v);
const rid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()).replace(/-/g, '');
const pct = v => v == null ? '—' : `${Number(v).toFixed(2)}%`;
const ctx = () => H.cur()['/shareholders/setup'];
let keySeq = 0;
const row = (o = {}) => ({key: 'r' + (++keySeq), name: '', type: 'individual', category: 'founder', shareholder_id: null, percent: '', shares: '', investment: '', ...o});

function reset(c){
 const inc = c.company.incorporation_date;
 Object.assign(W, {co: X.CUR().id, step: 0, stage: c.started ? 'planning' : c.profile_holdings ? 'existing' : inc ? 'new' : 'planning', source: null,
  mode: 'percent', total: c.defaults.total_shares, face: c.defaults.face_value, rows: [], calc: null, plan_id: null, plan_name: '', read: null,
  rid: rid(), seq: 0, date: null, busy: false});
}
const stageOk = (c, k) => k === 'planning' || (!c.started && !!c.company.incorporation_date && !(k === 'new' && c.profile_holdings));
function stageWhy(c, k){
 if (k === 'planning') return '';
 if (c.started) return 'The shareholding is already recorded. Later changes are made by recording a transaction.';
 if (!c.company.incorporation_date) return 'Add the incorporation date in Company profile first.';
 if (k === 'new' && c.profile_holdings) return 'Your company profile already lists share counts, so this company has existing shareholders.';
 return '';
}

/* ---------------- the view ---------------- */
function view(){
 const c = H.get('/shareholders/setup');
 const head = `<p class="sm"><a href="#shareholders/overview">← Shareholders</a></p><h1>Set up shareholding</h1>
  <p class="lede">Tell us who owns the company. We work out the exact share numbers, show you every rounding, and record it only when you confirm.</p>`;
 if (c === undefined) return head + H.loading;
 if (!c) return head;
 if (W.co !== X.CUR().id) reset(c);
 if (!c.can_manage) return head + '<p class="empty">Only people who manage governance records for this company can set up the shareholding.</p>';
 const steps = `<ol class="ss-steps" aria-label="Steps">${STEPS.map((s, i) => `<li ${i === W.step ? 'aria-current="step"' : ''} class="${i < W.step ? 'done' : ''}"><span>${i + 1}</span>${esc(s)}</li>`).join('')}</ol>`;
 return head + steps + [stepStage, stepStart, stepAlloc, stepReview][W.step](c);
}

/* step 1: company stage */
function stepStage(c){
 const card = k => { const ok = stageOk(c, k), why = stageWhy(c, k);
  return `<label class="card ss-opt ${ok ? '' : 'off'}"><input type="radio" name="ss-stage" value="${k}" data-ssf="stage" ${W.stage === k ? 'checked' : ''} ${ok ? '' : 'disabled'}>
   <b>${esc(c.stages[k])}</b><span class="sm">${esc(c.stage_help[k])}</span>${why ? `<span class="sm mute">${esc(why)}</span>` : ''}</label>`; };
 const plans = c.plans.length ? `<section class="card sec"><div class="sech"><h2>Proposed structures</h2><span class="sm mute">Saved plans. They do not change ownership.</span></div>
  <ul class="list">${c.plans.map(p => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(p.name)} ${H.pill('Proposed', 'blu')}</div>
   <div class="s">${p.rows.map(r => `${esc(r.name || 'Unnamed')} ${pct(r.percent)}`).join(' · ')}${Number(p.unallocated_percent || 0) > 0 ? ` · ${esc(p.unallocated_percent)}% not allocated` : ''} · updated ${esc(H.dS(p.updated_at))}</div></div>
   <span class="acts"><button class="btn sm" data-ss="plan-open" data-id="${esc(p.id)}">Continue</button> <button class="btn sm ghost" data-ss="plan-discard" data-id="${esc(p.id)}">Discard</button></span></li>`).join('')}</ul></section>` : '';
 return `${c.started ? '<div class="banner">The shareholding is already recorded. You can still plan a proposed structure here; to change actual ownership, record a transaction.</div>' : ''}
 <section class="card sec"><div class="sech"><h2>Where is the company today?</h2></div>
  <div class="ss-opts" role="radiogroup" aria-label="Company stage">${['new', 'existing', 'planning'].map(card).join('')}</div>
  ${!c.company.incorporation_date && !c.started ? '<p class="sm">The incorporation date is not in your company profile yet, so for now you can plan a structure. <a href="#company">Open Company profile</a></p>' : ''}
  <div class="toolbar"><span class="grow"></span><button class="btn pri" data-ss="next" ${stageOk(c, W.stage) ? '' : 'disabled'}>Continue</button></div></section>${plans}`;
}

/* step 2: starting point */
function stepStart(c){
 const tpl = c.templates.map(t => `<button type="button" class="card ss-tpl" data-ss="tpl" data-id="${esc(t.id)}" aria-pressed="${W.source === t.id}"><b>${esc(t.name)}</b>
  ${t.split.length ? `<span class="sm">${t.split.map(p => p + '%').join(' / ')}</span><div class="own">${t.split.map((p, i) => `<i style="width:${p}%" class="s${i % 8}"></i>`).join('')}</div>` : '<span class="sm">Start from a blank table and enter your own split.</span>'}</button>`).join('');
 const prof = c.holders.filter(h => h.profile_shares > 0);
 const profCard = prof.length ? `<button type="button" class="card ss-tpl" data-ss="tpl" data-id="profile" aria-pressed="${W.source === 'profile'}"><b>Use my company profile</b>
  <span class="sm">${prof.map(h => `${esc(h.name)}: ${H.n0(h.profile_shares)}`).join(' · ')}</span></button>` : '';
 const docs = c.documents.filter(d => !d.sample);
 const xl = docs.filter(d => /\.xlsx$/i.test(d.name) || d.file_type === 'xlsx');
 const docOpts = docs.map(d => [d.id, `${d.name}${/\.xlsx$/i.test(d.name) ? '' : ' (for reference only)'}`]);
 const rd = W.read;
 const readOut = rd ? (rd.readable ? `<div class="ss-read"><p><b>${H.n0(rd.rows.length)} rows read from ${esc(rd.document.name)}</b>${rd.sheet ? ` (sheet “${esc(rd.sheet)}”)` : ''}. Check every figure against the file; nothing is saved yet.</p>
   ${rd.total_mismatch ? `<div class="banner">${esc(rd.total_mismatch)}</div>` : ''}${rd.uncertain ? `<div class="banner">${H.n0(rd.uncertain)} row${rd.uncertain > 1 ? 's need' : ' needs'} checking. They are marked below.</div>` : ''}
   ${H.tbl(['Shareholder', 'Shares', 'In the file', 'Check'], rd.rows.map(r => `<tr class="${r.issues.length ? 'flag' : ''}">${H.td('Shareholder', esc(r.name || '—') + `<div class="sm mute">cell ${esc(r.source.name)}</div>`)}
    ${H.td('Shares', r.shares == null ? '<span class="mute">not read</span>' : H.n0(r.shares), 'num')}${H.td('In the file', (r.percent_in_file != null ? pct(r.percent_in_file <= 1 && rd.rows.every(x => (x.percent_in_file || 0) <= 1) ? r.percent_in_file * 100 : r.percent_in_file) : '—') + `<div class="sm mute">cells ${esc([r.source.shares, r.source.percent].filter(Boolean).join(', '))}</div>`)}
    ${H.td('Check', r.issues.length ? r.issues.map(esc).join('<br>') : H.pill('Looks fine', 'gr'))}</tr>`), '')}
   ${rd.face_value ? `<p class="sm">Face value found in ${esc(rd.face_value.cell)}: ${H.rs(rd.face_value.value)}</p>` : ''}
   <div class="toolbar"><span class="grow"></span><button class="btn pri" data-ss="use-read">Use these figures</button></div><p class="sm mute">You can correct anything on the next step.</p></div>`
  : `<div class="banner">${esc(rd.message)}</div>`) : '';
 return `<section class="card sec"><div class="sech"><h2>Pick a starting point</h2><span class="sm mute">${esc(c.template_note)}</span></div>
  <div class="ss-tpls">${profCard}${tpl}</div></section>
 <section class="card sec"><div class="sech"><h2>Or start from a document</h2><span class="sm mute">Optional</span></div>
  <p class="sm">An Excel cap table (.xlsx) is read into a draft for you to check: each figure shows the cell it came from, and anything unclear is flagged, not guessed. Other files (PDF, Word, images) are kept with your company documents for reference; they are not read automatically.</p>
  <form class="fgrid" data-ssform="doc">${docOpts.length ? L.sel('document_id', 'A document you already uploaded', docOpts, rd?.document?.id || xl[0]?.id) : ''}
   ${c.can_upload ? H.field('file', 'Upload a file', '<input type="file" name="file" accept=".xlsx,.pdf,.docx,.jpg,.jpeg,.png">', 'Up to 10 MB.') : ''}
   <div class="fld"><span>&nbsp;</span><button class="btn">Read table</button></div><div class="ferr"></div></form>${readOut}</section>
 <div class="toolbar"><button class="btn ghost" data-ss="back">Back</button></div>`;
}

/* step 3: who owns what */
function stepAlloc(c){
 const cats = Object.entries(c.holder_categories), types = Object.entries(c.holder_types);
 const pm = W.mode === 'percent';
 const tr = (r, i) => `<tr data-k="${esc(r.key)}">${H.td('Shareholder', `<input aria-label="Shareholder ${i + 1} name" data-ssf="name" data-k="${esc(r.key)}" value="${esc(r.name)}" maxlength="150" list="ss-holders" placeholder="Full name">`)}
  ${H.td('Type', `<select aria-label="Shareholder ${i + 1} type" data-ssf="type" data-k="${esc(r.key)}">${H.opt(types, r.type)}</select>`)}
  ${H.td('Category', `<select aria-label="Shareholder ${i + 1} category" data-ssf="category" data-k="${esc(r.key)}">${H.opt(cats, r.category)}</select>`)}
  ${H.td(pm ? 'Ownership %' : 'Shares', `<input aria-label="Shareholder ${i + 1} ${pm ? 'percentage' : 'shares'}" data-ssf="${pm ? 'percent' : 'shares'}" data-k="${esc(r.key)}" value="${esc(pm ? r.percent : r.shares)}" inputmode="decimal" class="num">`, 'num')}
  ${H.td(pm ? 'Shares' : 'Ownership', `<span data-out="${pm ? 'shares' : 'percent'}">—</span>`, 'num')}${H.td('Nominal value', '<span data-out="nominal">—</span>', 'num')}
  ${H.td('Amount paid (optional)', `<input aria-label="Shareholder ${i + 1} amount paid" data-ssf="investment" data-k="${esc(r.key)}" value="${esc(r.investment)}" inputmode="decimal" class="num" placeholder="₹">`, 'num')}
  ${H.td('', W.rows.length > 1 ? `<button class="btn sm ghost" data-ss="del" data-k="${esc(r.key)}" aria-label="Remove shareholder ${i + 1}">Remove</button>` : '')}</tr>`;
 const settings = `<div class="toolbar ss-set"><div class="seg" role="group" aria-label="Enter ownership as"><button type="button" data-ss="mode" data-v="percent" aria-pressed="${pm}">Percentages</button><button type="button" data-ss="mode" data-v="shares" aria-pressed="${!pm}">Share numbers</button></div>
  ${pm ? `<label>Total shares <input data-ssf="total" value="${esc(W.total)}" inputmode="numeric" class="num" size="10"></label>` : ''}
  <label>Face value per share (₹) <input data-ssf="face" value="${esc(W.face)}" inputmode="decimal" class="num" size="6" ${c.defaults.face_value_locked ? 'disabled' : ''}></label>
  ${c.defaults.face_value_locked ? '<span class="sm mute">Locked: equity shares already exist with this face value.</span>' : ''}</div>`;
 return `<section class="card sec"><div class="sech"><h2>Who owns what</h2><span class="sm mute">${esc(c.stages[W.stage])}</span></div>${settings}
  <datalist id="ss-holders">${c.holders.map(h => `<option value="${esc(h.name)}">`).join('')}</datalist>
  ${H.tbl(['Shareholder', 'Type', 'Category', pm ? 'Ownership %' : 'Shares', pm ? 'Shares' : 'Ownership', 'Nominal value', 'Amount paid (optional)', ''], W.rows.map(tr), '')}
  <div class="toolbar"><button class="btn sm" data-ss="add">+ Add shareholder</button><span class="grow"></span></div>
  <div id="ss-out" aria-live="polite">${H.loading}</div></section>
 <div class="toolbar"><button class="btn ghost" data-ss="back">Back</button><span class="grow"></span><button class="btn" data-ss="save-plan">Save as proposal</button>
  ${W.stage === 'planning' ? '' : '<button class="btn pri" data-ss="next" id="ss-next" disabled>Review</button>'}</div>`;
}

function outHtml(r){
 const list = Object.entries(r.errors || {});
 const rowsWithShares = r.rows.filter(x => x.shares > 0);
 const fix = r.suggested_total ? `<button class="btn sm" data-ss="use-total" data-v="${r.suggested_total}">Use ${H.n0(r.suggested_total)} shares instead</button>` : '';
 return `<div class="ss-sum"><div>${window.CT ? window.CT.donut(rowsWithShares.map(x => ({id: x.key, name: x.name || 'Unnamed', percentage: x.percent})), {size: 132, center: [H.n0(r.total_shares), 'shares']}) : ''}</div>
  <dl class="p4kv">${[['Allocated', r.mode === 'percent' ? `${Number(r.total_percent).toFixed(2).replace(/\.00$/, '')}%` : '100%'],
   ...(Number(r.unallocated_percent) > 0 ? [['Not allocated yet', `${esc(r.unallocated_percent)}%`]] : []),
   ['Shares to be issued', H.n0(r.total_shares)], ['Issued capital (nominal)', r.nominal_capital == null ? '—' : H.rs(r.nominal_capital)],
   ['Authorised capital (company profile)', r.authorised_capital == null ? 'Not recorded' : H.rs(r.authorised_capital)],
   ...(r.investment_total != null ? [['Total amount paid', H.rs(r.investment_total)]] : [])].map(([l, v]) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`).join('')}</dl></div>
  ${list.length ? `<div class="banner err" role="alert"><b>Fix before continuing</b><ul>${list.map(([k, v]) => { const m = /^rows\[(\d+)\]/.exec(k), n = m && r.rows[+m[1]]; return `<li>${m ? `<b>${esc(n?.name || `Shareholder ${+m[1] + 1}`)}:</b> ` : ''}${esc(v)}</li>`; }).join('')}</ul></div>` : ''}
  ${r.adjustments.length ? `<div class="banner"><b>Rounded to whole shares</b><ul>${r.adjustments.map(a => `<li>${esc(a.explain)}</li>`).join('')}</ul><p class="sm">${esc(r.rounding_note)}</p>${fix}</div>` : ''}
  ${r.warnings.map(w => `<div class="banner">${esc(w)}</div>`).join('')}
  ${r.missing.length ? `<ul class="sm mute ss-miss">${r.missing.map(m => `<li>${esc(m)}</li>`).join('')}</ul>` : ''}`;
}

/* step 4: review */
function stepReview(c){
 const r = W.calc;
 if (!r) return H.loading;
 const isNew = W.stage === 'new', inc = c.company.incorporation_date;
 const date = W.date || (isNew ? inc : H.today());
 const what = isNew ? `<p>We will record <b>one initial allotment</b> (the shares issued to the subscribers to the Memorandum), dated your incorporation date, <b>${esc(H.dS(inc))}</b>. It takes effect immediately and starts your share ledger.</p>`
  : `<p>We will record <b>one opening balance</b>: the shareholding as it stands on the date below. It is not a new issue of shares. Changes after that date are recorded as transactions.</p>`;
 const tbl = H.tbl(['Shareholder', 'Category', 'Shares', 'Ownership', 'Nominal value', 'Amount paid'], r.rows.map(x => `<tr>${H.td('Shareholder', esc(x.name) + `<div class="sm mute">${esc(x.type_label)}${c.holders.some(h => h.name.toLowerCase() === x.name.trim().toLowerCase()) ? ' · existing record' : ' · new record'}</div>`)}
  ${H.td('Category', esc(c.holder_categories[x.category] || '—'))}${H.td('Shares', H.n0(x.shares), 'num')}${H.td('Ownership', `<b>${pct(x.percent)}</b>`, 'num')}${H.td('Nominal value', x.nominal == null ? '—' : H.rs(x.nominal), 'num')}${H.td('Amount paid', x.investment == null ? '—' : H.rs(x.investment), 'num')}</tr>`)
  .concat([`<tr class="tot">${H.td('', '<b>Total</b>')}${H.td('', '')}${H.td('Shares', `<b>${H.n0(r.total_shares)}</b>`, 'num')}${H.td('', '<b>100.00%</b>', 'num')}${H.td('', r.nominal_capital == null ? '' : `<b>${H.rs(r.nominal_capital)}</b>`, 'num')}${H.td('', r.investment_total == null ? '' : `<b>${H.rs(r.investment_total)}</b>`, 'num')}</tr>`]), '');
 const capital = `<dl class="p4kv">${[['Authorised capital', r.authorised_capital == null ? 'Not recorded' : H.rs(r.authorised_capital), 'The maximum your Memorandum allows. From your company profile.'],
  ['Issued capital (nominal)', r.nominal_capital == null ? '—' : H.rs(r.nominal_capital), `${H.n0(r.total_shares)} shares × ${H.rs(r.face_value)} face value.`],
  ['Paid-up capital', c.company.paid_up_capital == null ? 'Not recorded' : H.rs(c.company.paid_up_capital), 'From your company profile. This setup does not change it; update it in Company profile when money is received.'],
  ['Share class', esc(r.share_class), 'Equity shares, created with the first transaction if it does not exist yet.']].map(([l, v, h]) => `<div><dt>${esc(l)}</dt><dd>${v}</dd><dd class="sm mute">${esc(h)}</dd></div>`).join('')}</dl>`;
 return `<form data-ssform="commit"><section class="card sec"><div class="sech"><h2>What will be recorded</h2></div>${what}
  ${isNew ? '' : `<div class="fgrid">${L.inp('transaction_date', 'Shareholding as on', date, `type="date" required min="${esc(inc || '')}" max="${H.today()}"`)}</div>`}
  ${tbl}${r.adjustments.length ? `<div class="banner"><b>Some percentages were rounded to whole shares</b><ul>${r.adjustments.map(a => `<li>${esc(a.explain)}</li>`).join('')}</ul></div>
   <label class="chk"><input type="checkbox" name="confirm_rounding" value="1" required> <span>I accept the adjusted share numbers above.</span></label>` : ''}
  ${r.warnings.map(w => `<div class="banner">${esc(w)}</div>`).join('')}</section>
 <section class="card sec"><div class="sech"><h2>Share capital</h2></div>${capital}</section>
 <section class="card sec"><div class="sech"><h2>Supporting document</h2><span class="sm mute">Optional</span></div>
  ${c.can_upload ? H.field('file', isNew ? 'For example the subscriber page of the Memorandum' : 'For example your register of members', '<input type="file" name="file" accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'It is linked to the recorded transaction.') : '<p class="sm mute">You can attach documents later from the transaction.</p>'}</section>
 <section class="card sec"><label class="chk"><input type="checkbox" name="confirm" value="1" required> <span>I confirm this is the correct ${isNew ? 'initial' : 'current'} shareholding of ${esc(c.company.name)}.</span></label>
  <p class="sm mute">Once recorded, this cannot be edited. A mistake is corrected with a reversal or an adjustment, and both entries stay in the history.</p><div class="ferr"></div>
  <div class="toolbar"><button type="button" class="btn ghost" data-ss="back">Back</button><span class="grow"></span><button type="button" class="btn" data-ss="save-plan">Save as proposal instead</button><button class="btn pri">Record shareholding</button></div></section></form>`;
}

/* ---------------- calculation (server) ---------------- */
const body = () => ({mode: W.mode, stage: W.stage, total_shares: W.total, face_value: W.face,
 rows: W.rows.map(r => ({key: r.key, name: r.name, type: r.type, category: r.category, shareholder_id: r.shareholder_id, investment: r.investment === '' ? null : r.investment, ...(W.mode === 'percent' ? {percent: r.percent} : {shares: r.shares})}))});
let timer;
function recalc(now){
 clearTimeout(timer);
 timer = setTimeout(async () => {
  const seq = ++W.seq;
  try {
   const r = await L.api('POST', `${H.base()}/shareholders/setup/calculate`, body());
   if (seq !== W.seq) return;
   W.calc = r; paint();
  } catch (x) { if (seq === W.seq) { const o = X.$('#ss-out'); if (o) o.innerHTML = `<div class="banner err">${esc(x.message)}</div>`; } }
 }, now ? 0 : 250);
}
function paint(){
 const r = W.calc, o = X.$('#ss-out'); if (!o || !r) return;
 const e = r.errors || {};
 r.rows.forEach((x, i) => {
  const tr = document.querySelector(`tr[data-k="${CSS.escape(x.key)}"]`); if (!tr) return;
  const sh = tr.querySelector('[data-out=shares]'), pc = tr.querySelector('[data-out=percent]'), nm = tr.querySelector('[data-out=nominal]');
  if (sh) sh.textContent = x.shares == null ? '—' : H.n0(x.shares);
  if (pc) pc.textContent = x.shares ? pct(x.percent) : '—';
  if (nm) nm.textContent = x.nominal == null ? '—' : '₹' + H.n0(x.nominal);
  for (const f of ['name', 'percent', 'shares', 'investment']){ const el = tr.querySelector(`[data-ssf=${f}]`); if (el) el.setAttribute('aria-invalid', e[`rows[${i}].${f}`] ? 'true' : 'false'); }
 });
 o.innerHTML = outHtml(r);
 const n = X.$('#ss-next'); if (n) n.disabled = !r.ok;
}

/* ---------------- starting points ---------------- */
function fromTemplate(c, id){
 if (id === 'profile'){
  W.mode = 'shares';
  W.rows = c.holders.filter(h => h.profile_shares > 0).map(h => row({name: h.name, type: h.type, category: h.category || 'founder', shareholder_id: h.id, shares: String(h.profile_shares)}));
  return;
 }
 const t = c.templates.find(x => x.id === id), names = c.holders.slice();
 W.mode = 'percent';
 W.rows = (t.split.length ? t.split : [50, 50].map(() => '')).map((p, i) => { const h = names[i];
  return row({name: h?.name || '', type: h?.type || 'individual', shareholder_id: h?.id || null, category: t.categories?.[i] || h?.category || 'founder', percent: String(p)}); });
}

/* ---------------- events ---------------- */
const go = step => { W.step = step; X.render(); window.scrollTo(0, 0); if (step === 2) recalc(true); };
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-ss]'); if (!t || !X || !window.P2?.on) return;
 const a = t.dataset.ss, c = ctx(), B = H.base();
 try {
  if (a === 'next'){
   if (W.step === 2 && !W.calc?.ok) return;
   go(W.step + 1);
  }
  else if (a === 'back') go(W.step - 1);
  else if (a === 'tpl'){ fromTemplate(c, t.dataset.id); W.source = t.dataset.id; go(2); }
  else if (a === 'use-read'){
   W.mode = 'shares';
   W.rows = W.read.rows.map(r => { const h = c.holders.find(x => x.name.toLowerCase() === (r.name || '').toLowerCase());
    return row({name: r.name || '', type: r.type, category: h?.category || 'founder', shareholder_id: h?.id || null, shares: r.shares == null ? '' : String(r.shares)}); });
   if (W.read.face_value && !c.defaults.face_value_locked) W.face = W.read.face_value.value;
   W.source = 'document'; go(2);
  }
  else if (a === 'add'){ W.rows.push(row({category: W.rows.some(r => r.category === 'founder') ? 'investor' : 'founder'})); X.render(); recalc(true); setTimeout(() => document.querySelector(`tr[data-k="${W.rows.at(-1).key}"] [data-ssf=name]`)?.focus(), 0); }
  else if (a === 'del'){ W.rows = W.rows.filter(r => r.key !== t.dataset.k); X.render(); recalc(true); }
  else if (a === 'mode'){
   const m = t.dataset.v; if (m === W.mode) return;
   const r = W.calc;                     // carry the server's figures across, so switching never changes the split
   if (r) W.rows.forEach(x => { const s = r.rows.find(y => y.key === x.key); if (s){ if (m === 'shares') x.shares = s.shares ? String(s.shares) : ''; else x.percent = s.shares ? s.percent_exact : ''; } });
   W.mode = m; X.render(); recalc(true);
  }
  else if (a === 'use-total'){ W.total = Number(t.dataset.v); X.render(); recalc(true); }
  else if (a === 'save-plan'){
   L.dlg('Save as a proposed structure', `<form data-ssform="plan">${L.inp('name', 'Name', W.plan_name || (W.stage === 'planning' ? 'Proposed ownership' : `${c.stages[W.stage]} – draft`), 'required maxlength="120"')}
    ${H.ta('notes', 'Notes (optional)', '', 'rows="2" maxlength="1000"')}<p class="sm mute">A proposed structure is kept separately. It never changes the cap table or anyone's ownership; you can convert it once the company is incorporated.</p>${H.btns('Save proposal')}</form>`);
  }
  else if (a === 'plan-open'){
   const p = c.plans.find(x => x.id === t.dataset.id);
   W.plan_id = p.id; W.plan_name = p.name; W.mode = p.mode || 'percent'; W.face = c.defaults.face_value_locked ? c.defaults.face_value : (p.face_value || W.face);
   if (p.requested_total) W.total = p.requested_total;
   W.rows = p.rows.map(r => { const h = c.holders.find(x => x.name.toLowerCase() === (r.name || '').toLowerCase());
    return row({name: r.name, type: r.type, category: r.category || 'founder', shareholder_id: h?.id || null, investment: r.investment == null ? '' : String(r.investment),
     ...(W.mode === 'percent' ? {percent: r.percent_exact ?? String(r.percent)} : {shares: String(r.shares)})}); });
   if (!stageOk(c, W.stage)) W.stage = stageOk(c, 'new') ? 'new' : 'planning';
   W.source = 'plan'; go(2);
  }
  else if (a === 'plan-discard') H.dialogYes('Discard this proposal', '<p>The proposal is marked as discarded and kept in the history. Ownership is not affected.</p>', 'Discard', async () => {
   await L.api('POST', `${B}/shareholders/plans/${t.dataset.id}/discard`, {}); if (W.plan_id === t.dataset.id) W.plan_id = null; await H.done('Proposal discarded.'); });
 } catch (x) { X.toast(x.message, 'err'); }
});
document.addEventListener('input', e => {
 const t = e.target, f = t.dataset?.ssf; if (!f || !X) return;
 if (f === 'stage') return;
 if (f === 'total'){ W.total = t.value; recalc(); return; }
 if (f === 'face'){ W.face = t.value; recalc(); return; }
 const r = W.rows.find(x => x.key === t.dataset.k); if (!r) return;
 r[f] = t.value;
 if (f === 'name'){ const h = ctx()?.holders.find(x => x.name.toLowerCase() === t.value.trim().toLowerCase()); r.shareholder_id = h?.id || null; }
 recalc();
});
document.addEventListener('change', e => {
 const t = e.target, f = t.dataset?.ssf; if (!f || !X) return;
 if (f === 'stage'){ W.stage = t.value; W.date = null; X.render(); return; }
 if (f === 'type' || f === 'category'){ const r = W.rows.find(x => x.key === t.dataset.k); if (r){ r[f] = t.value; recalc(); } }
 if (f === 'name'){ const r = W.rows.find(x => x.key === t.dataset.k), h = ctx()?.holders.find(x => x.name.toLowerCase() === t.value.trim().toLowerCase());
  if (r && h){ r.type = h.type; if (h.category) r.category = h.category; X.render(); recalc(true); } }
 if (t.name === 'transaction_date' && t.closest('[data-ssform=commit]')) W.date = t.value;
});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-ssform]'); if (!f || !X) return;
 e.preventDefault();
 const k = f.dataset.ssform, B = H.base(), d = L.formData(f), err = f.querySelector('.ferr'), c = ctx();
 const btn = f.querySelector('button.pri, button:not([type])'); if (btn) btn.disabled = true;
 try {
  if (k === 'doc'){
   let id = d.document_id;
   if (f.querySelector('input[type=file]')?.files[0]){
    const up = await H.uploadFile(f, {doc_type: W.stage === 'new' ? 'moa_aoa' : 'register_extract', title: 'Shareholding source document', link_type: 'company', link_id: X.CUR().id});
    id = up.document.id; delete H.cur()['/shareholders/setup'];
   }
   if (!id) throw new Error('Choose a document or upload a file.');
   W.read = await L.api('GET', `${B}/shareholders/setup/read/${id}`);
   X.render();
  }
  else if (k === 'plan'){
   const b = {...body(), name: d.name, notes: d.notes || null};
   const r = W.plan_id ? await L.api('PUT', `${B}/shareholders/plans/${W.plan_id}`, b) : await L.api('POST', `${B}/shareholders/plans`, b);
   W.plan_id = r.id; W.plan_name = r.name;
   X.$('#dlg').close();
   await H.done(`Proposal “${r.name}” saved. Ownership is unchanged.`);
  }
  else if (k === 'commit'){
   if (W.busy) return; W.busy = true;
   const r = await L.api('POST', `${B}/shareholders/setup`, {...body(), confirm: true, confirm_rounding: !!(d.confirm_rounding || []).length,
    transaction_date: W.stage === 'new' ? null : (d.transaction_date || null), request_id: W.rid, plan_id: W.plan_id});
   let note = '';
   if (f.querySelector('input[type=file]')?.files[0]){
    try { await H.uploadFile(f, {doc_type: DOC_TYPE[W.stage], title: W.stage === 'new' ? 'Subscribers to the Memorandum' : 'Register of members (opening shareholding)', link_type: 'share_transaction', link_id: r.id}); }
    catch (x) { note = ` The document was not uploaded (${x.message}); attach it from ${r.ref}.`; }
   }
   W.co = null;
   await H.done(`Shareholding recorded as ${r.ref}.${note}`, r.event);
   location.hash = 'shareholders/overview';
  }
 } catch (x) {
  if (err) err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`; else X.toast(x.message, 'err');
 } finally { W.busy = false; if (btn && document.body.contains(btn)) btn.disabled = false; }
});
})();
