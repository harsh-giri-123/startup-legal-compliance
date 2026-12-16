/* =====================================================================================
   Share ledger and dynamic cap table (account mode only). Loaded after phase4.js, attached through P4.ext.
   Views: #shareholders[/overview|cap-table|holders|transactions|history|setup], #shareholder/<id>, #share-tx/<id>.
   #shareholders/setup is the guided setup in sharesetup.js.
   Every figure here comes from the server (server/shares.py, share_reports.py): holdings, percentages, the
   denominator, validation and what each transaction changes. The browser never calculates ownership.
   ===================================================================================== */
(() => {
const UI = {asOf: '', txq: {}, cmp: {from: '', to: ''}, histAsOf: '', ctq: '', ctcat: ''};
const TABS = [['overview', 'Overview'], ['cap-table', 'Cap table'], ['holders', 'Shareholders'], ['transactions', 'Transactions'], ['history', 'Ownership history']];
const TX_TONE = {draft: '', proposed: 'blu', approved: 'or', effective: 'gr', rejected: 'red', withdrawn: '', reversed: 'or'};
const HOLDER_TONE = {active: 'gr', exited: '', no_shares: 'blu'};
let X, L, H;

window.P4.ext.push((x, l, h) => {
 X = x; L = l; H = h;
 Object.assign(X.V, {shareholders, shareholder, 'share-tx': txView});
 window.P4.NEEDS_CO.push('share-tx');
 const navOf = window.P2.navOf;
 window.P2.navOf = r => r === 'share-tx' ? 'shareholders' : navOf(r);
});

/* ---------------- small helpers ---------------- */
const esc = v => X.esc(v);
const rid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()).replace(/-/g, '');
const txPill = t => H.pill(t.status_label, TX_TONE[t.status] ?? '') + (t.sample ? ' ' + H.pill('Sample') : '');
const ref = t => `<a href="#share-tx/${esc(t.id)}" class="nowrap"><b>${esc(t.ref)}</b></a>`;
const pct = v => v == null ? '—' : `${Number(v).toFixed(2)}%`;
const chg = (v, unit = '') => v > 0 ? `<span class="up">+${unit === '%' ? Number(v).toFixed(2) : H.n0(v)}${unit}</span>` : v < 0 ? `<span class="down">−${unit === '%' ? Math.abs(v).toFixed(2) : H.n0(Math.abs(v))}${unit}</span>` : '<span class="mute">—</span>';
const dash = () => H.get('/shareholders');
const report = (kind, label, q = {}) => `<span class="rep">${esc(label)}: <a href="${H.base()}/shareholders/reports/${kind}.csv${H.qs(q)}" download>CSV</a> · <a href="${H.base()}/shareholders/reports/${kind}.pdf${H.qs(q)}" download>PDF</a></span>`;
const REPORT_NOTE = '<p class="sm mute">Reports are system-generated from the share ledger. They are not a certified register of members and not an MCA filing.</p>';
const typeName = (o, t) => o.types[t] || t;
const kv = (l, v) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`;
/* ownership bar: each shareholder keeps the same colour on every view (order of the shareholder records) */
function colourOf(id){
 const ids = (dash()?.contacts || []).map(c => c.id), i = ids.indexOf(id);
 return 's' + ((i < 0 ? ids.length : i) % 8);
}
/* donut: the server's percentages drawn as a ring (conic gradient); the legend carries the same figures as text */
function donut(rows, o = {}){
 rows = rows.filter(r => r.percentage > 0);
 const size = o.size || 168, col = o.colour || (r => colourOf(r.id)), slot = c => `var(--k${c.slice(1)})`;
 let at = 0;
 const stops = rows.map(r => { const c = col(r), from = at; at += Number(r.percentage); return `${slot(c)} ${from}% ${Math.min(at, 100)}%`; });
 if (at < 99.99) stops.push(`var(--surf2) ${at}% 100%`);
 return `<div class="dn" role="img" aria-label="Ownership: ${esc(rows.map(r => `${r.name} ${pct(r.percentage)}`).join(', ') || 'none yet')}" style="--sz:${size}px;background:conic-gradient(${stops.join(',') || 'var(--surf2) 0 100%'})">
  ${o.center ? `<span><b>${o.center[0]}</b>${esc(o.center[1])}</span>` : ''}</div>`;
}
window.CT = {donut: (rows, o = {}) => donut(rows, {colour: r => 's' + (rows.indexOf(r) % 8), ...o})};
const legend = rows => `<ul class="dnl">${rows.filter(r => r.percentage > 0).map(r => `<li><i class="${colourOf(r.id)}"></i><span>${esc(r.name)}</span><b>${pct(r.percentage)}</b><span class="sm mute">${H.n0(r.shares)}</span></li>`).join('')}</ul>`;
const ownBar = rows => { rows = rows.map(r => ({id: r.id || r.shareholder_id, name: r.name, percentage: r.percentage})).filter(r => r.percentage > 0);
 return `<div class="own" role="img" aria-label="Ownership: ${esc(rows.map(r => `${r.name} ${pct(r.percentage)}`).join(', '))}">${rows.map(r => `<i style="width:${r.percentage}%" class="${colourOf(r.id)}"></i>`).join('')}</div>
 <div class="ownl">${rows.map(r => `<span><i class="${colourOf(r.id)}"></i>${esc(r.name)} <b>${pct(r.percentage)}</b></span>`).join('')}</div>`; };

/* ---------------- hub ---------------- */
function shareholders(){
 if (X.arg() === 'setup' && window.SSW) return window.SSW.view();
 const tab = TABS.some(([k]) => k === X.arg()) ? X.arg() : 'overview';
 const s = dash();
 const head = `<h1>Shareholders</h1><p class="lede">Who owns the company and how that changed. Ownership is worked out from recorded share transactions; it is never typed in.</p>`;
 if (s === undefined) return head + H.loading;
 if (!s) return head;
 const m = H.can(s);
 const nav = `<div class="sech ct-nav"><div class="seg" role="tablist" aria-label="Shareholder sections">${TABS.map(([k, l]) => `<button type="button" role="tab" data-ct="tab" data-t="${k}" aria-selected="${tab === k}" aria-pressed="${tab === k}">${esc(l)}</button>`).join('')}</div>
  ${m && s.started ? `<button class="btn pri" data-ct="record">+ Record Transaction</button>` : ''}</div>`;
 const body = {overview, 'cap-table': capTab, holders: holdersTab, transactions: txTab, history: historyTab}[tab](s, m);
 return head + nav + body;
}

/* ---- overview ---- */
function overview(s, m){
 const r = s.cap_table, cat = r.by_category || {}, cap = s.capital;
 if (!s.started) return startPanel(s, m);
 const pend = s.pending || [], plans = H.get('/shareholders/setup')?.plans || [];
 return `<div class="sum sum4">${H.card('users', r.holders, 'shareholders with shares', '#shareholders/holders')}${H.card('scale', H.n0(r.total_shares), 'shares issued', '#shareholders/cap-table')}
  ${H.card('building', pct(cat.founder?.percentage ?? 0), 'held by founders')}${H.card('check', pct(cat.investor?.percentage ?? 0), 'held by investors')}</div>
 <div class="ct-two"><section class="card sec"><div class="sech"><h2>Current ownership</h2><a class="sm" href="#shareholders/cap-table">Full cap table</a></div>
  ${r.rows.length ? `<div class="ct-own">${donut(r.rows, {center: [H.n0(r.total_shares), 'shares']})}${legend(r.rows)}</div>` : '<p class="empty">No shares issued yet.</p>'}
  <p class="sm mute">${esc(r.denominator)}${r.last_change ? ` Last change ${esc(H.dS(r.last_change))}.` : ''}</p></section>
 <section class="card sec"><div class="sech"><h2>Share capital</h2></div>${capital(cap)}</section></div>
 ${pend.length ? `<section class="card sec"><div class="sech"><h2>Not yet effective</h2><a class="sm" href="#shareholders/transactions" data-ct="txq" data-k="status" data-v="open">See all</a></div>${txTable(pend, false)}
  <p class="sm mute">Draft, awaiting approval and approved transactions do not change anyone's holding. Approval is not the same as legal effect: ownership changes only when a transaction is recorded as effective.</p></section>` : ''}
 <section class="card sec"><div class="sech"><h2>Recent activity</h2><a class="sm" href="#shareholders/transactions">All transactions</a></div>
  ${s.latest_change ? `<p class="sm">Latest change: <b>${esc(s.latest_change.ref)}</b> ${esc(s.latest_change.type_label)} on ${esc(H.dS(s.latest_change.date))} – ${esc(s.latest_change.summary)}</p>` : ''}${txTable(s.recent || [], false)}</section>
 ${plans.length ? `<section class="card sec"><div class="sech"><h2>Proposed structures</h2><a class="sm" href="#shareholders/setup">Open</a></div><p class="sm">${plans.map(p => esc(p.name)).join(', ')}. ${H.pill('Not effective', 'blu')} Proposals never change ownership.</p></section>` : ''}
 <section class="card sec"><div class="sech"><h2>Share-related compliance tasks</h2><a class="sm" href="#compliance">All tasks</a></div>${H.taskList(s.tasks, 'No open share-related tasks.')}
  <p class="sm mute">Tasks are created by the compliance engine when an allotment or transfer becomes effective, using its verified rules. Completing a task needs your confirmation; nothing is completed automatically.</p></section>`;
}
function capital(cap){
 const rows = [['Authorised capital', H.rs(cap.authorised), cap.explain?.authorised], ['Issued capital (nominal)', cap.issued_nominal == null ? 'Add the face value of each class' : H.rs(cap.issued_nominal), cap.explain?.issued],
  ['Paid-up capital (company profile)', H.rs(cap.paid_up), cap.explain?.paid_up], ['Room to issue more', cap.headroom == null ? '—' : H.rs(cap.headroom), 'Authorised capital minus issued capital (nominal).']];
 return `<dl class="p4kv">${rows.map(([l, v, h]) => `<div><dt>${esc(l)}</dt><dd>${v}</dd>${h ? `<dd class="sm mute">${esc(h)}</dd>` : ''}</div>`).join('')}</dl>${cap.note ? `<div class="banner">${esc(cap.note)}</div>` : ''}`;
}
function startPanel(s, m){
 const g = s.legacy, ctx = H.get('/shareholders/setup'), plans = ctx?.plans || [];
 const steps = [['Company stage', 'Newly incorporated, already running, or still planning.'], ['Starting point', 'A common split, your company profile, or an Excel cap table.'],
  ['Who owns what', 'Enter percentages or share numbers. We work out the exact shares.'], ['Review', 'Check everything, then confirm. Nothing is recorded before that.']];
 const legacy = g && g.rows.length ? `<details><summary>Confirm the holdings in your company profile as they are</summary><p class="sm">Your company profile already lists these holdings. Confirm them once as the opening shareholding, dated your incorporation date.</p>
  ${H.tbl(['Shareholder', 'Shares', 'Ownership'], g.rows.map(x => `<tr>${H.td('Shareholder', esc(x.name))}${H.td('Shares', H.n0(x.shares), 'num')}${H.td('Ownership', x.percentage == null ? '—' : pct(x.percentage), 'num')}</tr>`), '')}
  ${m && g.ready ? '<button class="btn" data-ct="opening">Confirm as opening shareholding</button>' : '<p class="sm mute">Add the number of shares each shareholder holds in Company Overview → Shareholders first, or use the guided setup above.</p>'}</details>` : '';
 return `<section class="card sec ct-hero"><div><h2>Set up your company's shareholding</h2>
  <p>Start with who owns what. Pick a common split such as 50/50, adjust it, and we turn it into exact share numbers, showing you any rounding before anything is saved.</p>
  ${m ? `<div class="toolbar"><a class="btn pri" href="#shareholders/setup">Set up shareholding</a>${plans.length ? `<a class="btn" href="#shareholders/setup">Continue a proposal (${plans.length})</a>` : ''}</div>` : '<p class="sm mute">Someone who manages governance records for this company can set this up.</p>'}</div>
  <ol class="ct-steps">${steps.map(([t, d]) => `<li><b>${esc(t)}</b><span class="sm">${esc(d)}</span></li>`).join('')}</ol></section>
 ${m ? `<section class="card sec"><div class="sech"><h2>Other ways to start</h2></div>${legacy}
  ${!g || !g.rows.some(x => x.shares) ? '<details><summary>Record the initial shareholding by hand</summary><p class="sm">The shares issued when the company was set up, for example to the subscribers to the Memorandum.</p><button class="btn" data-ct="record" data-t="initial_allotment">Record initial shareholding</button></details>' : ''}</section>` : ''}
 <section class="card sec"><div class="sech"><h2>Share capital</h2></div>${capital(s.capital)}
  <p class="sm mute">Authorised capital is the maximum your Memorandum allows; issued capital is what has actually been issued; paid-up capital is what has been paid on it. They are tracked separately.</p></section>`;
}

/* ---- cap table ---- */
function capTab(s, m){
 const r = UI.asOf ? H.get(`/cap-table?as_of=${UI.asOf}`) : s.cap_table;
 const bar = `<div class="toolbar"><label>Ownership on <input type="date" data-ctf="asof" value="${esc(UI.asOf)}" max="${H.today()}"></label>${UI.asOf ? '<button class="btn sm ghost" data-ct="asof-clear">Today</button>' : ''}
  <a class="sm" href="#shareholders/history">Compare two dates</a><span class="grow"></span>${UI.asOf ? report('historical', 'Download', {as_of: UI.asOf}) : report('cap-table', 'Download')}</div>`;
 const cats = [...new Map((r?.rows || []).map(x => [x.category, x.category_label])).entries()];
 const find = `<div class="toolbar ct-filter" role="search"><label>Search <input type="search" data-ctf="ctq" value="${esc(UI.ctq)}" placeholder="Shareholder name" maxlength="80"></label>
  <label>Category <select data-ctf="ctcat"><option value="">All</option>${H.opt(cats, UI.ctcat)}</select></label></div>`;
 const status = Object.fromEntries((s.contacts || []).map(c => [c.id, c]));
 if (r === undefined) return `<section class="card sec">${bar}${H.loading}</section>`;
 if (!r) return bar;
 const multi = r.multi_class;
 const heads = ['Shareholder', 'Category', 'Status', ...(multi ? ['Class', 'Shares in class', '% of class'] : []), 'Shares', '% of all issued shares', 'Nominal value'];
 const q = UI.ctq.trim().toLowerCase(), shown = r.rows.filter(x => (!q || x.name.toLowerCase().includes(q)) && (!UI.ctcat || x.category === UI.ctcat));
 const rows = shown.map(x => `<tr>${H.td('Shareholder', `<span class="ct-sw ${colourOf(x.id)}"></span><a href="#shareholder/${esc(x.id)}">${esc(x.name)}</a>${x.sample ? ' ' + H.pill('Sample') : ''}`)}${H.td('Category', esc(x.category_label))}
  ${H.td('Status', UI.asOf ? H.pill('Held on this date', 'gr') : status[x.id] ? H.pill(status[x.id].status_label, HOLDER_TONE[status[x.id].status] ?? '') : '—')}
  ${multi ? H.td('Class', x.classes.map(c => esc(c.class)).join('<br>')) + H.td('Shares in class', x.classes.map(c => H.n0(c.shares)).join('<br>'), 'num') + H.td('% of class', x.classes.map(c => pct(c.class_percentage)).join('<br>'), 'num') : ''}
  ${H.td('Shares', H.n0(x.shares), 'num')}${H.td('% of all issued shares', `<b>${pct(x.percentage)}</b>`, 'num')}${H.td('Nominal value', x.nominal == null ? '—' : H.rs(x.nominal), 'num')}</tr>`);
 const nominal = r.rows.every(x => x.nominal != null) ? r.rows.reduce((a, x) => a + x.nominal, 0) : null;   // display sum of server figures, not an ownership calculation
 if (r.rows.length) rows.push(`<tr class="tot">${H.td('', shown.length < r.rows.length ? `<b>Total issued</b> <span class="sm mute">(showing ${shown.length} of ${r.rows.length})</span>` : '<b>Total issued</b>')}${H.td('', '')}${H.td('', '')}${multi ? H.td('', '') + H.td('', '') + H.td('', '') : ''}${H.td('Shares', `<b>${H.n0(r.total_shares)}</b>`, 'num')}${H.td('', '<b>100.00%</b>', 'num')}${H.td('', nominal == null ? '' : `<b>${H.rs(nominal)}</b>`, 'num')}</tr>`);
 return `<section class="card sec"><div class="sech"><h2>${UI.asOf ? `Cap table on ${esc(H.dS(UI.asOf))}` : 'Cap table today'}</h2><span class="sm mute">${r.last_change ? `Reflects transactions effective up to ${esc(H.dS(r.last_change))}` : ''}</span></div>
  ${bar}${r.rows.length ? `<div class="ct-own">${donut(r.rows, {center: [H.n0(r.total_shares), 'shares']})}${legend(r.rows)}</div>${find}` : ''}
  ${H.tbl(heads, rows, UI.asOf ? 'No shares were issued on that date.' : 'No shares issued yet.')}
  <p class="sm"><b>Denominator:</b> ${esc(r.denominator)}${multi ? ' ' + esc(r.class_denominator) : ''} Percentages are rounded to two decimals; exact share counts are the basis.</p></section>
 <section class="card sec"><div class="sech"><h2>Share classes</h2>${m ? '<button class="btn sm" data-ct="cls">Add share class</button>' : ''}</div>
  ${H.tbl(['Class', 'Code', 'Face value', 'Issued', '% of all issued', 'Nominal value', 'Rights', 'Status', ''], (r.classes || []).map(c => `<tr>${H.td('Class', esc(c.name) + (c.default ? ' ' + H.pill('Default') : ''))}${H.td('Code', esc(c.code || '—'))}
   ${H.td('Face value', c.face_value == null ? 'Not recorded' : H.rs(c.face_value))}${H.td('Issued', H.n0(c.issued), 'num')}${H.td('% of all issued', pct(c.percentage_of_all), 'num')}${H.td('Nominal value', c.nominal == null ? '—' : H.rs(c.nominal), 'num')}
   ${H.td('Rights', `<div class="sm">${[c.voting_rights && 'Voting: ' + esc(c.voting_rights), c.dividend_rights && 'Dividend: ' + esc(c.dividend_rights), c.liquidation_preference && 'Liquidation: ' + esc(c.liquidation_preference)].filter(Boolean).join('<br>') || '—'}</div>`)}
   ${H.td('Status', H.pill(c.status === 'active' ? 'Active' : 'Inactive', c.status === 'active' ? 'gr' : ''))}${H.td('', m ? `<button class="btn sm" data-ct="cls" data-id="${esc(c.id)}">Edit</button>` : '')}</tr>`), 'The default class "Equity shares" is created with the first transaction.')}
  <p class="sm mute">Rights are recorded as you describe them (from your Articles or the terms of issue). The platform does not interpret them.</p>
  <div class="toolbar">${report('classes', 'Class summary')}</div></section>${REPORT_NOTE}`;
}

/* ---- shareholders ---- */
function holdersTab(s, m){
 const r = s.cap_table, held = Object.fromEntries(r.rows.map(x => [x.id, x]));
 const order = {active: 0, no_shares: 1, exited: 2};
 const list = s.contacts.slice().sort((a, b) => (order[a.status] - order[b.status]) || ((held[b.id]?.shares || 0) - (held[a.id]?.shares || 0)) || a.name.localeCompare(b.name));
 return `<section class="card sec"><div class="sech"><h2>Shareholder records</h2>${m ? '<button class="btn sm" data-ct="sh-add">Add shareholder</button>' : ''}</div>
  ${H.tbl(['Shareholder', 'Category', 'Status', 'Shares', 'Ownership', 'Added', ''], list.map(x => `<tr>${H.td('Shareholder', `<a href="#shareholder/${esc(x.id)}">${esc(x.name)}</a>${x.sample ? ' ' + H.pill('Sample') : ''}<div class="sm mute">${esc(x.type)}</div>`)}
   ${H.td('Category', esc(x.category_label))}${H.td('Status', H.pill(x.status_label, HOLDER_TONE[x.status] ?? ''))}${H.td('Shares', H.n0(held[x.id]?.shares || 0), 'num')}${H.td('Ownership', held[x.id] ? pct(held[x.id].percentage) : '—', 'num')}
   ${H.td('Added', esc(H.dS(x.added_on)))}${H.td('', `<a class="btn sm" href="#shareholder/${esc(x.id)}">Profile</a>`)}</tr>`), 'No shareholders recorded yet.')}
  <p class="sm mute">A shareholder who transferred all their shares is shown as Exited. The record and its history are kept and never deleted. Shares are added only by recording a transaction.</p>
  <div class="toolbar">${report('holdings', 'Holdings by shareholder')}</div></section>${REPORT_NOTE}`;
}

/* ---- transactions ---- */
function txTab(s, m){
 const q = UI.txq, o = s.options;
 const d = H.get('/share-transactions' + H.qs(q));
 const f = (k, inner) => `<label>${inner}</label>`;
 const filters = `<form class="toolbar ct-filter" data-ctform="txq" role="search">
  ${f('search', `Search <input type="search" name="search" value="${esc(q.search || '')}" placeholder="SH-002, name or note" maxlength="80">`)}
  ${f('type', `Type <select name="type"><option value="">All</option>${H.opt(H.pairs(o.types), q.type)}</select>`)}
  ${f('status', `Status <select name="status"><option value="">All</option>${H.opt([['open', 'Not yet effective'], ...H.pairs(o.statuses)], q.status)}</select>`)}
  ${f('shareholder_id', `Shareholder <select name="shareholder_id"><option value="">All</option>${H.opt(s.contacts.map(c => [c.id, c.name]), q.shareholder_id)}</select>`)}
  ${f('date_from', `From <input type="date" name="date_from" value="${esc(q.date_from || '')}">`)}${f('date_to', `To <input type="date" name="date_to" value="${esc(q.date_to || '')}">`)}
  <button class="btn sm">Apply</button>${Object.keys(q).length ? '<button type="button" class="btn sm ghost" data-ct="txq-reset">Clear</button>' : ''}</form>`;
 return `<section class="card sec"><div class="sech"><h2>Transaction register</h2></div>${filters}
  ${d === undefined ? H.loading : txTable(d?.transactions || [], true)}
  <div class="toolbar">${report('transactions', 'Transaction register', q)}</div></section>${REPORT_NOTE}`;
}
function txTable(txs, full){
 return H.tbl(['Ref', 'Effective date', 'Type', 'Details', 'Status'], txs.map(t => `<tr>${H.td('Ref', ref(t))}${H.td('Effective date', esc(H.dS(t.effective_date || t.date)) + (t.effective_date && t.effective_date !== t.date ? `<div class="sm mute">dated ${esc(H.dS(t.date))}</div>` : !t.effective_date && t.counts === false ? '<div class="sm mute">not effective</div>' : ''))}
  ${H.td('Type', esc(t.type_label) + (t.issue_method_label ? `<div class="sm mute">${esc(t.issue_method_label)}</div>` : ''))}
  ${H.td('Details', esc(t.summary) + (full ? `<div class="sm mute">${esc(t.class || '')}${t.issue_price != null ? ' · issue price ' + H.rs(t.issue_price) : ''}${t.premium ? ' (premium ' + H.rs(t.premium) + ')' : ''}${t.consideration_amount != null ? ' · consideration ' + H.rs(t.consideration_amount) : ''}${t.reverses_ref ? ' · reverses ' + esc(t.reverses_ref) : ''}${t.reversed_by_ref ? ' · reversed by ' + esc(t.reversed_by_ref) : ''}</div>` : ''))}
  ${H.td('Status', txPill(t))}</tr>`), 'No transactions match.');
}

/* ---- history ---- */
function historyTab(s){
 const h = H.get('/shareholders/history');
 const c = UI.cmp, cmp = c.from && c.to ? H.get(`/shareholders/compare${H.qs(c)}`) : null;
 const list = (h?.history || []).slice().reverse();
 const dates = (h?.history || []).map(x => x.date);
 const timeline = h === undefined ? H.loading : list.length ? `<ol class="ct-time">${list.map((x, i) => `<li><div class="ct-when"><b>${esc(H.dS(x.date))}</b>${i === 0 ? ' ' + H.pill('Current', 'gr') : ''}</div>
   <div class="sm">${x.transactions.map(t => `<a href="#share-tx/${esc(t.id)}">${esc(t.ref)}</a> ${esc(t.type_label)} – ${esc(t.summary)}`).join('<br>')}</div>
   ${ownBar(x.ownership)}
   <details><summary class="sm">Shareholding after this change (${H.n0(x.total_shares)} shares)</summary>${H.tbl(['Shareholder', 'Shares', 'Ownership'], x.ownership.map(o => `<tr>${H.td('Shareholder', esc(o.name))}${H.td('Shares', H.n0(o.shares), 'num')}${H.td('Ownership', pct(o.percentage), 'num')}</tr>`), '')}</details></li>`).join('')}</ol>` : '<p class="empty">No ownership history yet.</p>';
 const dl = `<datalist id="ctdates">${dates.map(d => `<option value="${esc(d)}">`).join('')}</datalist>`;
 return `<section class="card sec"><div class="sech"><h2>Timeline</h2><span class="sm mute">Each entry is a date on which ownership changed.</span></div>${timeline}</section>
 <section class="card sec"><div class="sech"><h2>Compare two dates</h2></div>
  <form class="toolbar" data-ctform="cmp">${dl}<label>From <input type="date" name="from" value="${esc(c.from || dates[0] || '')}" list="ctdates" required></label><label>To <input type="date" name="to" value="${esc(c.to || H.today())}" list="ctdates" required></label><button class="btn sm">Compare</button></form>
  ${cmp === undefined ? H.loading : cmp ? compareView(cmp) : '<p class="sm mute">Choose two dates to see how ownership changed between them and which transactions caused it.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>Snapshots and reconciliation</h2>${H.can(s) ? '<button class="btn sm" data-ct="snap">Take snapshot</button>' : ''}</div>${snapView()}</section>
 <section class="card sec"><div class="sech"><h2>Reports</h2></div>
  <form class="toolbar" data-ctform="hist-rep"><label>Shareholding on <input type="date" name="as_of" value="${esc(UI.histAsOf || H.today())}" max="${H.today()}" required></label>${report('historical', 'Historical cap table', {as_of: UI.histAsOf || H.today()})}</form>
  <div class="toolbar">${c.from && c.to ? report('changes', `Changes ${H.dS(c.from)} – ${H.dS(c.to)}`, c) : '<span class="sm mute">Compare two dates above to download the change report.</span>'}</div>${REPORT_NOTE}</section>`;
}
function compareView(c){
 return `${H.tbl(['Shareholder', `Shares on ${H.dS(c.from)}`, `Shares on ${H.dS(c.to)}`, 'Change', `% on ${H.dS(c.from)}`, `% on ${H.dS(c.to)}`, 'Change'], c.rows.map(r => `<tr>${H.td('Shareholder', `<a href="#shareholder/${esc(r.id)}">${esc(r.name)}</a>`)}
  ${H.td('Before', H.n0(r.shares_before), 'num')}${H.td('After', H.n0(r.shares_after), 'num')}${H.td('Change', chg(r.shares_change), 'num')}${H.td('% before', pct(r.percentage_before), 'num')}${H.td('% after', pct(r.percentage_after), 'num')}${H.td('Change', chg(r.percentage_change, '%'), 'num')}</tr>`)
  .concat([`<tr class="tot">${H.td('', '<b>Total issued</b>')}${H.td('', `<b>${H.n0(c.total_before)}</b>`, 'num')}${H.td('', `<b>${H.n0(c.total_after)}</b>`, 'num')}${H.td('', chg(c.total_after - c.total_before), 'num')}${H.td('', '')}${H.td('', '')}${H.td('', '')}</tr>`]), 'No shareholders on either date.')}
  <p class="sm"><b>Caused by:</b> ${c.transactions.length ? c.transactions.map(t => `${ref(t)} ${esc(t.type_label)} (${esc(H.dS(t.effective_date || t.date))})`).join(', ') : 'no transactions in this period.'}</p><p class="sm mute">${esc(c.denominator)}</p>`;
}
function snapView(){
 const sn = H.get('/shareholders/snapshots'), rc = H.get('/shareholders/reconcile');
 if (sn === undefined || rc === undefined) return H.loading;
 const byId = Object.fromEntries((rc?.snapshots || []).map(x => [x.id, x]));
 const TYPE = {initial: 'Initial', transaction: 'After a transaction', periodic: 'Month end', manual: 'Requested'};
 return `<p class="sm">${rc?.all_match ? H.pill('All snapshots match the ledger', 'gr') : H.pill('Some snapshots differ from the ledger', 'or')} <span class="mute">${esc(rc?.note || '')}</span></p>
  ${H.tbl(['Date', 'Kind', 'Shares', 'Taken', 'Matches ledger'], (sn?.snapshots || []).slice().reverse().map(x => { const r = byId[x.id] || {};
   return `<tr>${H.td('Date', esc(H.dS(x.date)))}${H.td('Kind', esc(TYPE[x.type] || x.type) + (x.transaction_ref ? ` <span class="sm mute">${esc(x.transaction_ref)}</span>` : ''))}${H.td('Shares', H.n0(x.total_shares), 'num')}${H.td('Taken', esc(H.dS(x.created_at)))}
    ${H.td('Matches ledger', r.matches ? H.pill('Yes', 'gr') : `${H.pill('Differs', 'or')}<div class="sm">${(r.differences || []).map(d => `${esc(d.shareholder)}: ${H.n0(d.snapshot)} in snapshot, ${H.n0(d.ledger)} now`).join('<br>')}${r.explained_by?.length ? `<br>Explained by ${r.explained_by.map(e => esc(e.ref)).join(', ')}` : ''}</div>`)}</tr>`; }), 'No snapshots yet.')}
  <p class="sm mute">Snapshots are read-only copies taken at the start, after each effective transaction, at each month end and on request. The ledger stays the source of truth.</p>`;
}

/* ---------------- shareholder profile ---------------- */
function shareholder(){
 const id = X.arg(), d = H.get(`/shareholders/${id}`);
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Shareholder not found.</p>';
 const h = d.holder, m = d.can_manage;
 return `<p class="sm"><a href="#shareholders/holders">← Shareholders</a></p><h1>${esc(h.name)}</h1>
 <p class="lede">${esc(h.category_label)} · ${H.pill(h.status_label, HOLDER_TONE[h.status] ?? '')}${h.sample ? ' ' + H.pill('Sample') : ''}</p>
 <div class="sum sum4">${H.card('scale', H.n0(d.shares), 'shares held now')}${H.card('check', pct(d.percentage), 'of all issued shares')}${H.card('upload', H.n0(d.total_acquired), 'shares acquired in total')}${H.card('clock', H.n0(d.total_disposed), 'shares transferred away')}</div>
 <section class="card sec"><div class="sech"><h2>Holding</h2></div>
  <dl class="p4kv">${kv('Became a shareholder', esc(H.dS(d.became_shareholder)))}${kv('Record added', esc(H.dS(h.added_on)))}${(d.classes || []).map(c => kv(c.class, `${H.n0(c.shares)} shares · ${pct(c.class_percentage)} of the class`)).join('')}</dl>
  ${d.timeline.length ? H.tbl(['Date', 'Shares after', 'Ownership after'], d.timeline.slice().reverse().map(p => `<tr>${H.td('Date', esc(H.dS(p.date)))}${H.td('Shares', H.n0(p.shares), 'num')}${H.td('Ownership', pct(p.percentage), 'num')}</tr>`), '') : ''}
  <p class="sm mute">${esc(d.denominator || '')}</p></section>
 <section class="card sec"><div class="sech"><h2>Transactions</h2>${m ? `<a class="btn sm" href="#shareholders/transactions" data-ct="txq" data-k="shareholder_id" data-v="${esc(h.id)}">Open in register</a>` : ''}</div>${txTable(d.transactions, true)}</section>
 <section class="card sec"><div class="sech"><h2>Details</h2>${m ? `<button class="btn sm" data-ct="sh-edit" data-id="${esc(h.id)}">Edit</button>` : ''}</div>
  <dl class="p4kv">${kv('Type', esc(h.type))}${kv('Category', esc(h.category_label))}${kv('Email', esc(h.email || '—'))}${kv('Phone', esc(h.phone || '—'))}${kv('Address', esc(h.address || '—'))}</dl>
  <p class="sm mute">Changing these details never changes the share history. We store only what the register needs.</p></section>
 <section class="card sec">${H.docsList(d.documents, m ? ['shareholder', h.id, 'share_certificate'] : null)}</section>`;
}

/* ---------------- transaction detail ---------------- */
function txView(){
 const id = X.arg(), d = H.get(`/share-transactions/${id}`);
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Transaction not found.</p>';
 const t = d.transaction, o = d.options, a = new Set(d.actions);
 const btn = (k, label, cls = '') => a.has(k) ? `<button class="btn sm ${cls}" data-ct="tx-${k}" data-id="${esc(t.id)}">${esc(label)}</button>` : '';
 const actions = [btn('edit', 'Edit'), btn('submit', 'Submit for approval'), btn('approve', 'Record approval'), btn('effective', 'Record as effective', 'pri'), btn('reject', 'Reject'), btn('cancel', 'Cancel transaction', 'ghost'), btn('reverse', 'Reverse', 'ghost')].join(' ');
 const party = p => `<tr>${H.td('Shareholder', `<a href="#shareholder/${esc(p.shareholder_id)}">${esc(p.name)}</a>`)}${H.td('Role', esc(p.role_label))}${H.td('Shares', H.n0(p.quantity), 'num')}${H.td('Certificate', esc(p.certificate_reference || '—'))}</tr>`;
 const pv = d.preview;
 return `<p class="sm"><a href="#shareholders/transactions">← Transactions</a></p><h1>${esc(t.ref)} · ${esc(t.type_label)}</h1>
 <p class="lede">${txPill(t)} <span class="sm">${esc(t.status_help)}</span></p>
 ${t.status_reason ? `<div class="banner">${esc(t.status === 'reversed' ? 'Reversal reason' : 'Reason')}: ${esc(t.status_reason)}</div>` : ''}
 ${t.reverses_ref ? `<p>This entry reverses <a href="#share-tx/${esc(t.reverses_id)}">${esc(t.reverses_ref)}</a>.</p>` : ''}${t.reversed_by_ref ? `<p>Reversed by <a href="#share-tx/${esc(t.reversed_by_id)}">${esc(t.reversed_by_ref)}</a>. Both entries stay in the history.</p>` : ''}
 ${actions.trim() ? `<div class="toolbar">${actions}</div>` : ''}
 ${pv ? `<section class="card sec"><div class="sech"><h2>What changes if this becomes effective</h2></div>${previewTable(pv)}</section>` : ''}
 <section class="card sec"><div class="sech"><h2>Details</h2></div><dl class="p4kv">
  ${kv('Transaction date', esc(H.dS(t.date)))}${kv('Effective date', t.effective_date ? esc(H.dS(t.effective_date)) : 'Not effective')}${kv('Share class', esc(t.class || '—'))}${kv('Shares', H.n0(t.quantity))}
  ${t.face_value != null ? kv('Face value per share', H.rs(t.face_value)) : ''}${t.issue_price != null ? kv('Issue price per share', H.rs(t.issue_price)) : ''}${t.premium != null ? kv('Premium per share', H.rs(t.premium)) : ''}
  ${t.issue_method_label ? kv('Issue method', esc(t.issue_method_label)) : ''}${t.consideration_label ? kv('Consideration', esc(t.consideration_label) + (t.consideration_amount != null ? ' · ' + H.rs(t.consideration_amount) : '')) : ''}
  ${t.application_money_received_on ? kv('Application money received', esc(H.dS(t.application_money_received_on))) : ''}${t.instrument_executed_on ? kv('Transfer deed signed', esc(H.dS(t.instrument_executed_on))) : ''}${t.instrument_received_on ? kv('Deed received by the company', esc(H.dS(t.instrument_received_on))) : ''}
  ${kv('Approval', esc(t.approval_details || '—') + (t.approval_date ? ` · ${esc(H.dS(t.approval_date))}` : '') + (t.approved_by ? ` · recorded by ${esc(t.approved_by)}` : ''))}${t.reference ? kv('Reference', esc(t.reference)) : ''}
  ${kv('Recorded', `${esc(H.dS(t.created_at))} by ${esc(t.created_by || '—')}`)}${t.effective_at ? kv('Made effective', `${esc(H.dS(t.effective_at))} by ${esc(t.effective_by || '—')}`) : ''}${t.notes ? kv('Notes', esc(t.notes)) : ''}</dl>
  ${H.tbl(['Shareholder', 'Role', 'Shares', 'Certificate'], t.parties.map(party), 'No parties.')}</section>
 <section class="card sec"><div class="sech"><h2>Approval records</h2></div>
  ${d.meeting || d.resolution ? `<ul class="list">${d.meeting ? `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="#meeting/${esc(d.meeting.id)}">${esc(d.meeting.title)}</a></div><div class="s">${esc(H.dS(d.meeting.meeting_date))} · ${esc(d.meeting.status)}</div></div><span></span></li>` : ''}
   ${d.resolution ? `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="#resolution/${esc(d.resolution.id)}">${esc(d.resolution.title)}</a></div><div class="s">${esc(d.resolution.status)}${d.resolution.approval_date ? ' · passed ' + esc(H.dS(d.resolution.approval_date)) : ''}</div></div><span></span></li>` : ''}</ul>` : '<p class="sm mute">No meeting or resolution linked. Link them when you edit a draft or pending transaction.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>Compliance</h2></div>${H.eventsList(d.events)}${H.taskList(d.tasks, 'No compliance tasks were created for this transaction.')}
  <p class="sm mute">Events and tasks come from the compliance engine once the transaction is effective. The platform does not file anything with the MCA.</p></section>
 <section class="card sec">${H.docsList(d.documents, d.can_manage ? ['share_transaction', t.id, t.type === 'transfer' ? 'share_transfer' : 'share_certificate'] : null)}</section>
 <section class="card sec"><div class="sech"><h2>Audit trail</h2></div>${d.audit.length ? `<ul class="list">${d.audit.map(x => `<li class="row" style="grid-template-columns:auto minmax(0,1fr) auto"><span class="dot done"></span><div><div class="t">${esc(x.action.replace(/_/g, ' '))}</div><div class="s">${esc(x.by || 'System')}${x.detail?.reason ? ' · ' + esc(x.detail.reason) : ''}${x.detail?.changed ? ' · changed ' + esc(Object.keys(x.detail.changed).join(', ')) : ''}</div></div><span class="sm mute">${esc(new Date(x.at).toLocaleString())}</span></li>`).join('')}</ul>` : '<p class="sm mute">No changes recorded for this entry.</p>'}
  <p class="sm mute">Effective transactions cannot be edited. Mistakes are corrected with a reversal, which keeps both entries.</p></section>`;
}
function previewTable(pv){
 return `${pv.problem ? `<div class="banner err">${esc(pv.problem)}</div>` : ''}
  ${H.tbl(['Shareholder', 'Shares now', 'Shares after', 'Change', '% now', '% after'], pv.rows.filter(r => r.shares_change || r.percentage_change).concat(pv.rows.filter(r => !r.shares_change && !r.percentage_change)).map(r => `<tr>${H.td('Shareholder', esc(r.name))}${H.td('Shares now', H.n0(r.shares_before), 'num')}${H.td('Shares after', H.n0(r.shares_after), 'num')}${H.td('Change', chg(r.shares_change), 'num')}${H.td('% now', pct(r.percentage_before), 'num')}${H.td('% after', pct(r.percentage_after), 'num')}</tr>`)
   .concat([`<tr class="tot">${H.td('', '<b>Total issued</b>')}${H.td('', `<b>${H.n0(pv.total_before)}</b>`, 'num')}${H.td('', `<b>${H.n0(pv.total_after)}</b>`, 'num')}${H.td('', chg(pv.total_after - pv.total_before), 'num')}${H.td('', '')}${H.td('', '')}</tr>`]), '')}`;
}

/* ---------------- record / edit transaction ---------------- */
async function lists(){
 const md = H.cur()['/meetings'] || await L.api('GET', `${H.base()}/meetings`).then(r => (H.cur()['/meetings'] = r));
 return {meetings: (md.meetings || []).filter(m => m.status !== 'cancelled'), resolutions: (md.resolutions || []).filter(r => !['rejected', 'withdrawn'].includes(r.status))};
}
const ACTIONS = [
 {k: 'investor', type: 'allotment', title: 'Add an investor', help: 'Issue new shares to an investor or anyone else. Everyone else\'s percentage goes down; their share count stays the same.'},
 {k: 'transfer', type: 'transfer', title: 'Transfer shares', help: 'Move existing shares from one shareholder to another. The total number of shares does not change.'},
 {k: 'buyback', type: 'buyback', title: 'Buy back shares', help: 'The company buys its own shares back and cancels them.', off: 'Not available yet: needs a verified legal workflow.'},
 {k: 'cancel', type: 'reduction', title: 'Cancel shares', help: 'Reduce share capital by cancelling shares.', off: 'Not available yet: needs a verified legal workflow.'},
 {k: 'correct', type: 'correction', title: 'Correct a record', help: 'Fix a figure recorded by mistake. Needs an explanation and approval; both entries stay in the history.', admin: true},
];
function pickType(s){
 if (!s.started){ location.hash = 'shareholders/setup'; return; }
 const card = x => { const off = x.off || (x.admin && !s.can_admin ? 'An administrator can record corrections.' : '');
  return `<button type="button" class="card ct-type" ${off ? 'disabled aria-disabled="true"' : `data-ct="record" data-t="${x.type}" data-intent="${x.k}"`}><b>${esc(x.title)}</b><span class="sm">${esc(x.help)}</span>${off ? `<span>${H.pill('Not available')} <span class="sm mute">${esc(off)}</span></span>` : ''}</button>`; };
 L.dlg('What would you like to do?', `<div class="ct-types">${ACTIONS.map(card).join('')}</div>
  <p class="sm mute">Each change shows you the shareholding before and after, then goes through draft, approval and effect. Ownership changes only when a transaction is effective. To undo an effective transaction, open it and use Reverse.</p>`);
}
function holderPick(name, label, holders, val, allowNew = true){
 return `<div class="ct-who">${L.sel(name, label, holders, val)}${allowNew ? `<label class="fld"><span>or a new shareholder</span><input name="${name}_new" maxlength="150" placeholder="Full name"></label>` : ''}</div>`;
}
async function txForm(type, t, intent){
 const s = H.cur()['/shareholders'] || await L.api('GET', `${H.base()}/shareholders`);
 const o = s.options, {meetings, resolutions} = await lists();
 const holders = s.contacts.map(h => [h.id, h.name]), cls = s.classes.filter(c => c.status === 'active' || c.id === t?.class_id).map(c => [c.id, `${c.name}${c.face_value != null ? ` (face value ${H.rs(c.face_value)})` : ''}`]);
 const v = t || {}, parts = v.parties || [];
 const by = role => parts.filter(p => p.role === role);
 const clsSel = cls.length > 1 ? L.sel('share_class_id', 'Share class', cls, v.class_id || cls[0][0]) : cls.length ? `<input type="hidden" name="share_class_id" value="${esc(cls[0][0])}">` : '';
 const link = `<details ${v.resolution_id || v.meeting_id ? 'open' : ''}><summary>Approval and supporting records</summary><div class="fgrid">
  ${L.sel('meeting_id', 'Meeting that approved it', meetings.map(m => [m.id, `${m.title} (${H.dS(m.date)})`]), v.meeting_id)}${L.sel('resolution_id', 'Resolution', resolutions.map(r => [r.id, `${r.title} – ${r.status_label}`]), v.resolution_id)}
  ${L.inp('approval_details', 'Approval (in words)', v.approval_details, 'maxlength="500"', 'For example "Board meeting of 12 June 2026".')}${L.inp('reference', 'Your reference (optional)', v.reference, 'maxlength="80"')}</div></details>`;
 const rows = (role, n, extra) => {
  const ex = by(role);
  return Array.from({length: Math.max(n, ex.length)}, (_, i) => `<div class="fgrid prow">${holderPick(`p${i}`, i ? '' : 'Shareholder', holders, ex[i]?.shareholder_id)}
   ${L.inp(`p${i}_qty`, i ? '' : 'Number of shares', ex[i]?.quantity, 'type="number" min="1" step="1" inputmode="numeric"')}${extra(i, ex[i] || {})}</div>`).join('');
 };
 const cert = (i, p) => L.inp(`p${i}_cert`, i ? '' : 'Certificate no. (optional)', p.certificate_reference, 'maxlength="60"');
 const dates = (lbl, help) => `${L.inp('transaction_date', lbl, v.date || H.today(), 'type="date" required', help)}${L.inp('effective_date', 'Legally effective from (if different)', v.effective_date && v.effective_date !== v.date ? v.effective_date : '', 'type="date"', 'Leave blank if it is the same date.')}`;
 let body = '';
 if (type === 'initial_allotment') body = `<div class="fgrid">${L.inp('transaction_date', 'Date (usually the incorporation date)', v.date || X.CUR()?.inc || '', 'type="date" required')}${L.inp('face_value', 'Face value per share (₹)', s.classes[0]?.face_value ?? 10, 'type="number" min="0.01" step="any" required')}</div>
  <h3>Initial shareholders</h3>${rows('holder', 4, cert)}`;
 else if (type === 'allotment') body = `${intent === 'investor' ? '<p class="sm">Enter the investor (or pick an existing shareholder), how many new shares they get and what they pay. You will see everyone\'s ownership before and after on the next step.</p>' : ''}<div class="fgrid">${dates('Allotment date', 'The date the Board allotted the shares.')}${clsSel}
  ${L.sel('issue_method', 'How are the shares issued?', H.pairs(o.issue_methods).filter(([k]) => k !== 'subscriber'), v.issue_method || '')}${L.inp('issue_price', 'Issue price per share (₹)', v.issue_price, 'type="number" min="0" step="any"', 'Face value plus any premium.')}
  ${L.sel('consideration_type', 'Consideration', H.pairs(o.consideration), v.consideration_type || 'cash')}${L.inp('consideration_amount', 'Total consideration (₹)', v.consideration_amount, 'type="number" min="0" step="any"')}
  ${L.inp('application_money_received_on', 'Application money received on', v.application_money_received_on, `type="date" max="${H.today()}"`)}</div>
  <h3>${intent === 'investor' ? 'Investor' : 'Allottees'}</h3>${rows('allottee', intent === 'investor' && !t ? 1 : 3, cert)}`;
 else if (type === 'transfer'){ const fr = by('transferor')[0] || {}, to = by('transferee')[0] || {};
  body = `<div class="fgrid">${dates('Date the transfer was registered', 'The date the Board approved and registered the transfer.')}${clsSel}</div>
  <div class="fgrid">${holderPick('from', 'From (transferor)', holders, fr.shareholder_id, false)}${holderPick('to', 'To (transferee)', holders, to.shareholder_id)}
  ${L.inp('quantity', 'Number of shares', fr.quantity, 'type="number" min="1" step="1" inputmode="numeric" required')}${L.inp('certificate_reference', 'Certificate no. issued (optional)', to.certificate_reference, 'maxlength="60"')}
  ${L.sel('consideration_type', 'Consideration', H.pairs(o.consideration), v.consideration_type || 'cash')}${L.inp('consideration_amount', 'Consideration (₹)', v.consideration_amount, 'type="number" min="0" step="any"')}
  ${L.inp('instrument_executed_on', 'Transfer deed (SH-4) signed on', v.instrument_executed_on, `type="date" max="${H.today()}"`)}${L.inp('instrument_received_on', 'Deed received by the company on', v.instrument_received_on, `type="date" max="${H.today()}"`)}</div>
  <p class="sm mute">We check that the transferor holds enough shares on that date, counting transfers already waiting to take effect. The total number of issued shares does not change.</p>`; }
 else body = `<div class="fgrid">${L.inp('transaction_date', 'Adjustment date', v.date || H.today(), `type="date" required max="${H.today()}"`)}${clsSel}</div>
  ${rowsRole(parts)}
  ${H.ta('notes', 'Why is the ledger being adjusted? (required)', v.notes, 'rows="3" required maxlength="1000"')}<p class="sm mute">Manual adjustments are for administrators, need an explanation and must be approved before they take effect. To undo a transaction, open it and use Reverse instead.</p>`;
 const stages = type === 'initial_allotment' ? '' : type === 'correction' ? '<input type="hidden" name="status" value="proposed">' : `<fieldset class="fld"><legend>Stage</legend><div class="chips">
  ${[['draft', 'Save as draft'], ['proposed', 'Submit for approval'], ['approved', 'Approved, not yet effective'], ['effective', 'Already legally effective']].map(([k, l]) => `<label class="chip"><input type="radio" name="status" value="${k}" ${(v.status || 'proposed') === k ? 'checked' : ''} ${t && !['draft', 'proposed'].includes(k) ? 'disabled' : ''}> ${l}</label>`).join('')}</div>
  <small>Ownership changes only when the transaction is effective. You will see what changes and confirm before it takes effect.</small></fieldset>`;
 const title = (t ? `Edit ${t.ref}: ` : '') + (intent === 'investor' && !t ? 'Add an investor' : typeName(o, type));
 const guided = !t && type !== 'initial_allotment';
 const doc = guided && s.can_upload !== false ? `<details><summary>Supporting document (optional)</summary>${H.field('file', type === 'transfer' ? 'For example the signed transfer deed (SH-4)' : 'For example the Board resolution or share certificate', '<input type="file" name="file" accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'Linked to the transaction once it is saved.')}</details>` : '';
 L.dlg(esc(title), `<form data-ctform="tx" data-type="${type}" data-intent="${esc(intent || '')}" data-id="${esc(t?.id || '')}">${body}${type === 'initial_allotment' || type === 'correction' ? '' : link}${type !== 'correction' ? H.ta('notes', 'Notes (optional)', v.notes, 'rows="2" maxlength="1000"') : ''}${doc}${t ? '' : stages}
  <div class="ct-pv" aria-live="polite"></div>
  <input type="hidden" name="request_id" value="${rid()}"><label class="chk" hidden data-dup><input type="checkbox" name="allow_duplicate" value="1"> <span>Yes, this is a separate transaction</span></label>${H.btns(t ? 'Save changes' : guided ? 'Preview the change' : 'Continue')}</form>`);
}
function rowsRole(parts){
 const s = H.cur()['/shareholders'], holders = s.contacts.map(h => [h.id, h.name]);
 const ex = parts.length ? parts : [{}, {}];
 return ex.map((p, i) => `<div class="fgrid prow">${L.sel(`c${i}`, i ? '' : 'Shareholder', holders, p.shareholder_id)}${L.inp(`c${i}_qty`, i ? '' : 'Number of shares', p.quantity, 'type="number" min="1" step="1"')}${L.sel(`c${i}_role`, i ? '' : 'Change', [['increase', 'Add shares'], ['decrease', 'Remove shares']], p.role || 'increase')}</div>`).join('');
}
const num = v => v === '' || v == null ? null : Number(v);
const nul = v => v === '' || v == null ? null : v;
function txBody(type, d, intent){
 const who = (k) => d[`${k}_new`] ? {new_holder: {shareholder_name: d[`${k}_new`].trim(), ...(intent === 'investor' ? {holder_category: 'investor'} : {})}} : {shareholder_id: nul(d[k])};
 const b = {transaction_type: type, transaction_date: d.transaction_date, effective_date: nul(d.effective_date), share_class_id: nul(d.share_class_id), notes: nul(d.notes),
  meeting_id: nul(d.meeting_id), resolution_id: nul(d.resolution_id), approval_details: nul(d.approval_details), reference: nul(d.reference), request_id: d.request_id, allow_duplicate: !!(d.allow_duplicate || []).length};
 if (type === 'transfer'){
  const q = num(d.quantity);
  Object.assign(b, {consideration_type: nul(d.consideration_type), consideration_amount: num(d.consideration_amount), instrument_executed_on: nul(d.instrument_executed_on), instrument_received_on: nul(d.instrument_received_on),
   parties: [{...who('from'), role: 'transferor', quantity: q}, {...who('to'), role: 'transferee', quantity: q, certificate_reference: nul(d.certificate_reference)}]});
 } else if (type === 'correction'){
  b.parties = [0, 1, 2, 3].filter(i => d[`c${i}`]).map(i => ({shareholder_id: d[`c${i}`], role: d[`c${i}_role`] || 'increase', quantity: num(d[`c${i}_qty`])}));
 } else {
  const role = type === 'allotment' ? 'allottee' : 'holder';
  b.parties = [0, 1, 2, 3, 4, 5].filter(i => d[`p${i}`] || d[`p${i}_new`]).map(i => ({...who(`p${i}`), role, quantity: num(d[`p${i}_qty`]), certificate_reference: nul(d[`p${i}_cert`])}));
  if (type === 'allotment') Object.assign(b, {issue_method: nul(d.issue_method), issue_price: num(d.issue_price), consideration_type: nul(d.consideration_type), consideration_amount: num(d.consideration_amount), application_money_received_on: nul(d.application_money_received_on)});
  else { b.face_value = num(d.face_value); b.issue_price = b.face_value; }
 }
 return b;
}

/* effective confirmation: the server's preview of the change, then one explicit confirmation */
async function confirmEffective(id, note = ''){
 const d = await L.api('GET', `${H.base()}/share-transactions/${id}`), t = d.transaction;
 const date = t.effective_date || t.date;
 L.dlg(`Make ${esc(t.ref)} legally effective`, `<form data-ctform="effective" data-id="${esc(id)}">${note ? `<p class="note">${esc(note)}</p>` : ''}
  <p><b>${esc(t.type_label)}</b>: ${esc(t.summary)}</p>
  ${d.preview ? previewTable(d.preview) : ''}
  <div class="fgrid">${L.inp('effective_date', 'Legally effective from', date <= H.today() ? date : H.today(), `type="date" required max="${H.today()}" min="${esc(t.date)}"`)}</div>
  <label class="chk"><input type="checkbox" name="confirm" value="1" required> <span>I confirm this ${t.type === 'transfer' ? 'transfer has been approved and registered' : 'allotment has been approved and made'} and is legally effective from this date.</span></label>
  <p class="sm mute">Ownership is recalculated from this date, a snapshot is kept, your requirements are re-checked and any filing tasks are created. An effective transaction cannot be edited; mistakes are corrected by a reversal.</p>
  ${H.btns('Make effective')}</form>`);
}

/* ---------------- events ---------------- */
async function done(msg, ev){ UI.txq = {...UI.txq}; await H.done(msg, ev); }
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-ct]'); if (!t || !window.P2?.on || !X) return;
 const a = t.dataset.ct, id = t.dataset.id, B = H.base(), C = H.cur();
 try {
  if (a === 'tab'){ location.hash = 'shareholders/' + t.dataset.t; }
  else if (a === 'txq'){ UI.txq = {[t.dataset.k]: t.dataset.v}; }
  else if (a === 'txq-reset'){ UI.txq = {}; X.render(); }
  else if (a === 'asof-clear'){ UI.asOf = ''; X.render(); }
  else if (a === 'record'){ const s = C['/shareholders'] || await L.api('GET', `${B}/shareholders`); if (t.dataset.t) await txForm(t.dataset.t, null, t.dataset.intent); else pickType(s); }
  else if (a === 'opening') H.dialogYes('Confirm opening shareholding', '<p>Record the shareholding in your company profile as the starting point of the share ledger, dated your incorporation date. From then on, holdings change only through recorded transactions.</p>', 'Confirm', async () => { const r = await L.api('POST', `${B}/share-transactions/opening`, {request_id: rid()}); await done('Share ledger started.', r.event); });
  else if (a === 'snap') H.dialogYes('Take a snapshot', '<p>Save a read-only copy of today\'s shareholding. Snapshots are compared with the ledger to show any later back-dated changes.</p>', 'Take snapshot', async () => { await L.api('POST', `${B}/shareholders/snapshots`, {}); await done('Snapshot saved.'); });
  else if (a === 'sh-add' || a === 'sh-edit'){ const s = C['/shareholders'] || await L.api('GET', `${B}/shareholders`), h = id ? C[`/shareholders/${id}`].holder : {};
   L.dlg(id ? 'Edit shareholder details' : 'Add a shareholder', `<form data-ctform="${a}" data-id="${esc(id || '')}"><div class="fgrid">${L.inp('shareholder_name', 'Name', h.name, 'required maxlength="150"')}${L.sel('shareholder_type', 'Type', s.options.holder_types.map(x => [x, x[0].toUpperCase() + x.slice(1)]), h.type || 'individual')}
    ${L.sel('holder_category', 'Category', H.pairs(s.options.holder_categories), h.category)}${L.inp('email', 'Email (optional)', h.email, 'type="email" maxlength="254"')}${L.inp('phone', 'Phone (optional)', h.phone, 'maxlength="20"')}</div>${H.ta('address', 'Address (optional)', h.address, 'rows="2" maxlength="500"')}
    ${id ? '' : '<p class="sm mute">Shares are added only by recording a transaction. We do not ask for identity numbers.</p>'}${H.btns('Save')}</form>`); }
  else if (a === 'cls'){ const s = C['/shareholders'], c = id ? s.classes.find(x => x.id === id) : {};
   L.dlg(id ? 'Edit share class' : 'Add a share class', `<form data-ctform="cls" data-id="${esc(id || '')}"><div class="fgrid">${L.inp('class_name', 'Name', c.name, 'required maxlength="80"')}${L.inp('class_code', 'Code', c.code, 'maxlength="12" placeholder="EQ, PREF-A"')}
    ${L.sel('class_type', 'Type', [['equity', 'Equity'], ['preference', 'Preference']], c.type || 'equity')}${L.inp('face_value', 'Face value per share (₹)', c.face_value, `type="number" min="0.01" step="any" ${c.issued ? 'disabled' : ''}`, c.issued ? 'Locked: shares of this class have been issued.' : '')}
    ${L.inp('voting_rights', 'Voting rights', c.voting_rights, 'maxlength="300"')}${L.inp('dividend_rights', 'Dividend rights', c.dividend_rights, 'maxlength="300"')}${L.inp('liquidation_preference', 'Liquidation preference', c.liquidation_preference, 'maxlength="300"')}
    ${id ? L.sel('status', 'Status', [['active', 'Active'], ['inactive', 'Inactive']], c.status || 'active') : ''}</div>${H.ta('other_terms', 'Other terms', c.other_terms, 'rows="2" maxlength="1000"')}
    <p class="sm mute">Describe the rights as your Articles or the terms of issue state them. The platform records them; it does not interpret them.</p>${H.btns('Save')}</form>`); }
  else if (a.startsWith('tx-')){
   const k = a.slice(3), d = C[`/share-transactions/${id}`], tx = d?.transaction;
   if (k === 'edit') await txForm(tx.type, tx);
   else if (k === 'effective') await confirmEffective(id);
   else if (k === 'reject' || k === 'reverse') L.dlg(k === 'reject' ? `Reject ${esc(tx.ref)}` : `Reverse ${esc(tx.ref)}`, `<form data-ctform="act" data-a="${k}" data-id="${esc(id)}">
    ${k === 'reverse' ? `<div class="banner">A reversal is a new effective entry that undoes ${esc(tx.ref)} from its effective date. Both stay in the history; historical cap tables change from that date. It is refused if someone has since transferred the shares on.</div>` : '<p>The transaction stays in the history and ownership is unchanged.</p>'}
    ${H.ta('reason', 'Reason (required)', '', 'rows="3" required maxlength="1000"')}${H.btns(k === 'reject' ? 'Reject' : 'Reverse')}</form>`);
   else if (k === 'approve') L.dlg(`Record approval of ${esc(tx.ref)}`, `<form data-ctform="act" data-a="approve" data-id="${esc(id)}"><div class="fgrid">${L.inp('approval_date', 'Approved on', '', `type="date" max="${H.today()}"`)}${L.inp('approval_details', 'Approved by (for example the Board)', tx.approval_details, 'maxlength="500"')}</div>
    <p class="sm mute">Approval does not change ownership. Record the transaction as effective when it legally takes effect.</p>${H.btns('Record approval')}</form>`);
   else H.dialogYes(k === 'submit' ? 'Submit for approval' : 'Cancel this transaction', `<p>${k === 'submit' ? 'Send this draft for approval? Ownership does not change.' : 'Cancel this transaction? It stays in the history as Cancelled; ownership is unchanged.'}</p>`, 'Yes, continue', async () => { await L.api('POST', `${B}/share-transactions/${id}/${k}`, {}); await done('Saved.'); });
  }
 } catch (x) { X.toast(x.message, 'err'); }
});
document.addEventListener('change', e => {
 const t = e.target; if (!window.P2?.on || !X) return;
 if (t.dataset.ctf === 'asof'){ UI.asOf = t.value; X.render(); }
 if (t.dataset.ctf === 'ctcat'){ UI.ctcat = t.value; X.render(); }
 if (t.closest('[data-ctform="hist-rep"]') && t.name === 'as_of'){ UI.histAsOf = t.value; X.render(); }
});
document.addEventListener('input', e => {
 const pf = e.target.closest?.('form[data-ctform="tx"][data-previewed="1"]');
 if (pf && e.target.type !== 'file'){ pf.dataset.previewed = ''; pf.querySelector('.ct-pv').innerHTML = '<p class="sm mute">Changed – preview again before recording.</p>'; const b = pf.querySelector('button.pri'); if (b) b.textContent = 'Preview the change'; }
 const t = e.target; if (t.dataset?.ctf !== 'ctq' || !X) return;
 UI.ctq = t.value; clearTimeout(UI.ctt);
 UI.ctt = setTimeout(() => { const pos = t.selectionStart; X.render(); const n = document.querySelector('[data-ctf=ctq]'); if (n){ n.focus(); n.setSelectionRange(pos, pos); } }, 200);
});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-ctform]'); if (!f || !window.P2?.on) return;
 e.preventDefault();
 const k = f.dataset.ctform, B = H.base(), id = f.dataset.id, d = L.formData(f), err = f.querySelector('.ferr');
 const btn = f.querySelector('button.pri'); if (btn) btn.disabled = true;
 const close = () => { if (X.$('#dlg').open) X.$('#dlg').close(); };
 try {
  if (k === 'txq'){ UI.txq = Object.fromEntries(Object.entries(d).filter(([, v]) => v)); X.render(); }
  else if (k === 'cmp'){ if (d.from > d.to) throw new Error('"From" must be on or before "To".'); UI.cmp = {from: d.from, to: d.to}; X.render(); }
  else if (k === 'hist-rep'){ UI.histAsOf = d.as_of; X.render(); }
  else if (k === 'sh-add' || k === 'sh-edit'){
   const body = {shareholder_name: d.shareholder_name, shareholder_type: d.shareholder_type || 'individual', holder_category: nul(d.holder_category), email: nul(d.email), phone: nul(d.phone), address: nul(d.address)};
   if (id) await L.api('PUT', `${B}/share-register/holders/${id}`, body); else await L.api('POST', `${B}/share-register/holders`, body);
   close(); await done(id ? 'Saved.' : 'Shareholder added.');
  }
  else if (k === 'cls'){ const body = {...d, face_value: num(d.face_value)}; if (f.face_value?.disabled) delete body.face_value; if (id) await L.api('PUT', `${B}/share-classes/${id}`, body); else await L.api('POST', `${B}/share-classes`, body); close(); await done('Share class saved.'); }
  else if (k === 'tx'){
   const type = f.dataset.type, body = txBody(type, d, f.dataset.intent);
   if (id){ await L.api('PUT', `${B}/share-transactions/${id}`, body); close(); await done('Changes saved.'); return; }
   const pvBox = f.querySelector('.ct-pv');
   if (type !== 'initial_allotment' && f.dataset.previewed !== '1'){        // step 1: the server's before/after, nothing saved
    const pv = await L.api('POST', `${B}/share-transactions/preview`, body);
    pvBox.innerHTML = `<h3>Before and after</h3>${previewTable(pv)}${(pv.warnings || []).map(w => `<div class="banner">${esc(w)}</div>`).join('')}
     <p class="sm mute">This is a preview. Nothing is saved until you record it${type === 'correction' ? '' : ', and ownership changes only when the transaction is effective'}.</p>`;
    f.dataset.previewed = '1'; btn.textContent = 'Record transaction'; err && (err.innerHTML = '');
    pvBox.scrollIntoView({block: 'nearest'}); return;
   }
   const want = d.status || 'proposed';
   body.status = type === 'initial_allotment' ? 'effective' : want === 'effective' ? 'proposed' : want;   // "already effective" is confirmed on the next screen
   const r = await L.api('POST', `${B}/share-transactions`, body);
   if (r.warnings?.length) X.toast(r.warnings.join(' '), 'warn');
   if (f.querySelector('input[type=file]')?.files[0]){
    try { await H.uploadFile(f, {doc_type: type === 'transfer' ? 'share_transfer' : 'share_certificate', title: `${r.ref} supporting document`, link_type: 'share_transaction', link_id: r.id}); }
    catch (x) { X.toast(`${r.ref} is saved, but the document was not uploaded: ${x.message}`, 'warn'); }
   }
   H.cur()['/shareholders'] = undefined; delete H.cur()['/shareholders'];
   if (type === 'initial_allotment'){ close(); await done('Initial shareholding recorded.', r.event); location.hash = 'shareholders/cap-table'; }
   else if (want === 'effective'){ await H.done(`${r.ref} saved.`); await confirmEffective(r.id, `${r.ref} is saved as awaiting approval. Check the change below and confirm to make it legally effective. If you close this, it stays saved and ownership is unchanged.`); }
   else { close(); await done(`${r.ref} saved – ${({draft: 'draft', proposed: 'awaiting approval', approved: 'approved, not yet effective'})[want]}. Ownership is unchanged.`); location.hash = `share-tx/${r.id}`; }
  }
  else if (k === 'effective'){
   const r = await L.api('POST', `${B}/share-transactions/${id}/effective`, {effective_date: d.effective_date});
   close(); await done(`${r.ref || 'Transaction'} is now effective. Cap table updated.`, r.event); location.hash = `share-tx/${id}`;
  }
  else if (k === 'act'){
   const a = f.dataset.a, r = await L.api('POST', `${B}/share-transactions/${id}/${a}`, {reason: nul(d.reason), approval_date: nul(d.approval_date), approval_details: nul(d.approval_details)});
   close(); await done({reject: 'Transaction rejected.', reverse: 'Transaction reversed. Both entries are kept.', approve: 'Approval recorded. Ownership changes when it is effective.'}[a], r.event);
  }
 } catch (x) {
  if (x.fields?.duplicate) f.querySelector('[data-dup]')?.removeAttribute('hidden');
  if (err) err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`; else X.toast(x.message, 'err');
 } finally { if (btn && document.body.contains(btn)) btn.disabled = false; }
});
})();
