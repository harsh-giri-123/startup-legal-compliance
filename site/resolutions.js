/* =====================================================================================
   Resolutions and decisions (founder-first). Loaded after phase4.js, attached through P4.ext.
   Views: #resolutions (overview), #resolutions/new (guided creation), #resolutions/decide (record a decision),
          #resolution/<id> (resolution, with its stages), #decision/<id> (decision).
   Wording comes from server/resolution_templates.py (POST /resolutions/draft); approvals, events and filing tasks stay in
   the existing resolution workflow (server/meetings.py). A decision is never treated as a formal approval.
   ===================================================================================== */
(() => {
let X, L, H;
const W = {co: null};            // guided creation state, per company
const STAGE_TONE = {draft: '', review: 'blu', awaiting_approval: 'or', approved: 'gr', executed: 'gr', rejected: 'red', withdrawn: ''};
const DEC_TONE = {identified: '', under_discussion: 'blu', agreed: 'gr', requires_approval: 'or', converted: 'blu', completed: 'gr', not_proceeding: ''};
const STEPS = ['What to record', 'Template', 'Details', 'Review draft'];

window.P4.ext.push((x, l, h) => {
 X = x; L = l; H = h;
 Object.assign(X.V, {resolutions, resolution, decision});
 window.P4.NEEDS_CO.push('decision');
 const navOf = window.P2.navOf;
 window.P2.navOf = r => r === 'decision' ? 'resolutions' : navOf(r);
});
window.RSW = {start};

const esc = v => X.esc(v);
const rid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()).replace(/-/g, '');
const stagePill = r => H.pill(r.stage_label, STAGE_TONE[r.stage] ?? '') + (r.sample ? ' ' + H.pill('Sample') : '');
const decPill = d => H.pill(d.status_label, DEC_TONE[d.status] ?? '');
const when = v => v ? esc(H.dS(String(v).slice(0, 10))) : '—';
const B = () => H.base();
const niceDates = t => String(t || '').replace(/\b(\d{4}-\d{2}-\d{2})\b/g, (_, v) => H.dS(v));
const invalidate = () => { const c = H.cur(); for (const k of Object.keys(c)) if (/^\/(resolutions|decisions|meetings)/.test(k)) delete c[k]; };

function reset(){ Object.assign(W, {co: X.CUR().id, step: 0, kind: null, tpl: null, rtype: null, meeting_id: null, values: {}, draft: null, q: '', cat: '', decision: null, subject: null, file: null, rid: rid()}); }
function start(o = {}){
 reset();
 if (o.meeting_id) W.meeting_id = o.meeting_id;
 if (o.decision){ W.decision = o.decision; if (o.template_id) W.tpl = o.template_id; }
 if (location.hash === '#resolutions/new') X.render(); else location.hash = 'resolutions/new';
}

/* ---------------- overview ---------------- */
function resolutions(){
 const a = X.arg();
 if (a === 'new') return wizard();
 if (a === 'decide') return decideForm();
 const d = H.get('/resolutions/overview');
 const head = `<h1>Resolutions</h1><p class="lede">Record company decisions, prepare resolutions and keep your governance records organised.</p>`;
 if (d === undefined) return head + H.loading;
 if (!d) return head;
 const m = d.can_manage;
 const act = (k, icon, t, s, attrs) => `<button type="button" class="card rs-act" ${attrs}><span class="ic">${X.ic(icon)}</span><b>${esc(t)}</b><span class="sm">${esc(s)}</span></button>`;
 const actions = `<div class="rs-acts">${act('decide', 'check', 'Record a Decision', 'You have already discussed and agreed something and want it on record.', m ? 'data-rs="decide"' : 'disabled')}
  ${act('new', 'gavel', 'Create a Resolution', 'Prepare a formal resolution for the Board or the shareholders to approve.', m ? 'data-rs="new"' : 'disabled')}
  <div class="card rs-act off" aria-disabled="true"><span class="ic">${X.ic('upload')}</span><b>Import Meeting Notes ${H.pill('Coming soon', 'blu')}</b><span class="sm">Upload notes or a transcript and we'll suggest the decisions in it for you to check. Not available yet.</span></div></div>`;
 if (d.empty) return `<h1>Resolutions</h1><section class="card sec rs-hero"><h2>Manage Your Company Decisions</h2>
   <p>Record important company decisions, prepare resolutions and keep your governance records organised.</p>${actions}
   ${m ? '' : '<p class="sm mute">Someone who manages governance records for this company can add decisions and resolutions.</p>'}</section>`;
 const k = d.counts;
 const resRows = d.resolutions.map(r => `<tr>${H.td('Resolution', `<a href="#resolution/${esc(r.id)}"><b>${esc(r.title)}</b></a><div class="sm mute">${esc(r.type_label)}${r.meeting ? ' · ' + esc(r.meeting) : ''}</div>`)}
  ${H.td('Stage', stagePill(r))}${H.td('Approved', when(r.approval_date))}${H.td('', `<a class="btn sm" href="#resolution/${esc(r.id)}">Open</a>`)}</tr>`);
 const decRows = d.decisions.map(x => `<tr>${H.td('Decision', `<a href="#decision/${esc(x.id)}"><b>${esc(x.ref)}</b> ${esc(x.title)}</a><div class="sm mute">${esc(x.category_label)}${x.meeting ? ' · ' + esc(x.meeting.title) : ''}</div>`)}
  ${H.td('Status', decPill(x))}${H.td('Discussed', when(x.date_discussed))}${H.td('Resolutions', x.resolutions.length ? x.resolutions.map(r => `<a href="#resolution/${esc(r.id)}">${esc(r.stage_label)}</a>`).join(', ') : '—')}</tr>`);
 return `${head}<div class="sum sum4">${H.card('gavel', k.total, 'resolutions')}${H.card('file', k.drafts, 'drafts', '', k.drafts ? 't-ne' : '')}${H.card('clock', k.awaiting_approval, 'awaiting approval', '', k.awaiting_approval ? 't-or' : '')}${H.card('check', k.approved, 'approved', '', 't-gr')}</div>
 ${m ? `<div class="toolbar rs-bar"><button class="btn pri" data-rs="new">Create a Resolution</button><button class="btn" data-rs="decide">Record a Decision</button><button class="btn" disabled title="Not available yet">Import Meeting Notes (coming soon)</button></div>` : ''}
 <div class="rs-two"><section class="card sec"><div class="sech"><h2>Recent decisions</h2><span class="sm mute">${H.n0(k.decisions_open)} open</span></div>
  ${d.recent_decisions.length ? `<ul class="list">${d.recent_decisions.map(x => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="#decision/${esc(x.id)}">${esc(x.ref)} ${esc(x.title)}</a></div><div class="s">${when(x.date_discussed || x.created_at)}</div></div>${decPill(x)}</li>`).join('')}</ul>` : '<p class="empty">No decisions recorded yet.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>Recent activity</h2></div>
  ${d.activity.length ? `<ul class="list">${d.activity.map(x => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${x.link ? `<a href="${esc(x.link)}">${esc(niceDates(x.text))}</a>` : esc(niceDates(x.text))}</div><div class="s">${esc(x.by || '')}</div></div><span class="sm mute">${when(x.at)}</span></li>`).join('')}</ul>` : '<p class="empty">Nothing yet.</p>'}</section></div>
 <section class="card sec"><div class="sech"><h2>Resolutions</h2></div>${H.tbl(['Resolution', 'Stage', 'Approved', ''], resRows, 'No resolutions yet.')}
  <p class="sm mute">Approving a resolution records your company's internal approval. Any filing with the Registrar is a separate compliance task, created only where the rules say it applies.</p></section>
 <section class="card sec"><div class="sech"><h2>Decisions</h2></div>${H.tbl(['Decision', 'Status', 'Discussed', 'Resolutions'], decRows, 'No decisions recorded yet.')}
  <p class="sm mute">A decision is a record of what was agreed. It is not a formal approval; where one is needed, turn the decision into a resolution.</p></section>`;
}

/* ---------------- guided creation ---------------- */
function wizard(){
 const c = H.get('/resolutions/templates');
 const head = `<p class="sm"><a href="#resolutions">← Resolutions</a></p><h1>Create a resolution</h1>
  <p class="lede">Pick what you are recording and a template. We fill in what your records already know and prepare a draft for you to check.</p>`;
 if (c === undefined) return head + H.loading;
 if (!c) return head;
 if (W.co !== X.CUR().id) reset();
 const steps = `<ol class="rs-wsteps" aria-label="Steps">${STEPS.map((s, i) => `<li ${i === W.step ? 'aria-current="step"' : ''} class="${i < W.step ? 'done' : ''}"><span>${i + 1}</span>${esc(s)}</li>`).join('')}</ol>`;
 const dec = W.decision ? `<div class="banner">Drafting a resolution from decision <b>${esc(W.decision.ref)} ${esc(W.decision.title)}</b>. The decision stays on record; approval happens on the resolution.</div>` : '';
 return head + steps + dec + [stepKind, stepTemplate, stepDetails, stepDraft][W.step](c);
}
function stepKind(c){
 const order = ['board', 'shareholder', 'circular', 'general', 'custom'];
 return `<section class="card sec"><div class="sech"><h2>What would you like to record?</h2></div>
  <div class="rs-opts">${order.map(k => `<button type="button" class="card rs-kind" data-rs="kind" data-k="${k}" aria-pressed="${W.kind === k}"><b>${esc(c.kinds[k].label)}</b><span class="sm">${esc(c.kinds[k].help)}</span></button>`).join('')}</div>
  <details class="rs-legal"><summary>Which one applies?</summary><p class="sm">Whether something needs a board resolution, a shareholders' resolution, or no resolution at all depends on the matter, your Articles of Association and the law.
  The templates show which kinds they are normally used for, but they don't decide that for you. If you are unsure, ask your Company Secretary.</p></details></section>`;
}
function tplCard(t, c){
 const types = t.types.filter(x => kindTypes(c).includes(x));
 return `<button type="button" class="card rs-tpl" data-rs="tpl" data-id="${esc(t.id)}" aria-pressed="${W.tpl === t.id}"><span class="sm mute">${esc(t.category_label)}</span><b>${esc(t.name)}</b><span class="sm">${esc(t.summary)}</span>
  <span class="sm">${types.map(x => esc(c.types[x])).join(' · ')}</span>
  ${t.checks.length ? `<ul class="rs-checks">${t.checks.map(k => `<li class="${k.ok ? 'ok' : 'no'}">${k.ok ? '✓' : '!'} ${esc(k.ok ? k.label : k.fix)}</li>`).join('')}</ul>` : ''}</button>`;
}
const kindTypes = c => W.kind ? c.kinds[W.kind].types : Object.keys(c.types);
function stepTemplate(c){
 const q = W.q.trim().toLowerCase();
 const list = c.templates.filter(t => !t.decision_only && t.types.some(x => kindTypes(c).includes(x)) && (!W.cat || t.category === W.cat)
  && (!q || (t.name + ' ' + t.summary + ' ' + t.category_label).toLowerCase().includes(q)));
 return `<section class="card sec"><div class="sech"><h2>Choose a template</h2><span class="sm mute">${esc(c.kinds[W.kind].label)}</span></div>
  <div class="toolbar ct-filter" role="search"><label>Search <input type="search" data-rsf="q" value="${esc(W.q)}" placeholder="For example: bank, director, auditor" maxlength="60"></label>
   <div class="chips" role="group" aria-label="Category">${[['', 'All'], ...c.categories].map(([k, l]) => `<button type="button" class="chip ${W.cat === k ? 'on' : ''}" data-rs="cat" data-k="${k}" aria-pressed="${W.cat === k}">${esc(l)}</button>`).join('')}</div></div>
  <div class="rs-tpls" id="rs-tpls">${list.map(t => tplCard(t, c)).join('') || '<p class="empty">No template matches. Try another word, or use Custom resolution.</p>'}</div>
  <p class="sm mute">${esc(c.review_note)}</p></section>
 <div class="toolbar"><button class="btn ghost" data-rs="back">Back</button></div>`;
}
function fieldHtml(f, c){
 const v = W.values[f.key] ?? f.default ?? '', req = f.required ? ' <span class="mute">(required)</span>' : '', help = f.help ? esc(f.help) : '';
 const name = f.key;
 if (f.type === 'director'){
  const sel = W.values[name + '_id'] || '', other = !sel && v;
  return `<div class="fld rs-who"><span>${esc(f.label)}${req}</span><select name="${name}_id" data-rsf="dir" data-k="${name}"><option value="">Choose…</option>${c.context.directors.map(d => `<option value="${esc(d.id)}" ${sel === d.id ? 'selected' : ''}>${esc(d.name)}${d.status !== 'active' ? ' (former)' : ''}</option>`).join('')}${f.existing_only ? '' : `<option value="__new" ${other ? 'selected' : ''}>Someone else…</option>`}</select>
   <input name="${name}" value="${esc(other ? v : '')}" placeholder="Full name" maxlength="150" ${other ? '' : 'hidden'} aria-label="${esc(f.label)} (name)">${help ? `<small>${help}</small>` : ''}</div>`;
 }
 if (f.type === 'directors'){
  const ids = W.values[name + '_ids'] || [];
  return `<fieldset class="fld"><legend>${esc(f.label)}${req}</legend><div class="chips">${c.context.directors.filter(d => d.status === 'active').map(d => `<label class="chip"><input type="checkbox" name="${name}_ids" value="${esc(d.id)}" ${ids.includes(d.id) ? 'checked' : ''}> ${esc(d.name)}</label>`).join('')}</div>
   <input name="${name}" value="${esc(v)}" placeholder="Other names, separated by commas (optional)" maxlength="500" aria-label="${esc(f.label)}: other names">${help ? `<small>${help}</small>` : ''}</fieldset>`;
 }
 if (f.type === 'shareholder') return L.sel(name + '_id', esc(f.label) + req, c.context.shareholders.map(h => [h.id, `${h.name}${h.shares ? ` (${H.n0(h.shares)} shares)` : ''}`]), W.values[name + '_id'], help);
 if (f.type === 'select') return L.sel(name, esc(f.label) + req, f.options.map(o => [o, o]), v || f.default, help);
 if (f.type === 'textarea') return H.ta(name, esc(f.label) + req, v, 'rows="3" maxlength="2000"', help);
 const t = {date: 'type="date"', number: 'type="number" min="1" step="1" inputmode="numeric"', money: 'type="number" min="0" step="any" inputmode="decimal"'}[f.type] || 'maxlength="300"';
 const fromRec = f.prefilled && String(v) === String(f.default);
 return L.inp(name, esc(f.label) + req, v, t, fromRec ? `Filled in from ${esc(f.prefilled)}; change it if it is out of date. ${help}` : help);
}
function stepDetails(c){
 const t = c.templates.find(x => x.id === W.tpl), types = t.types.filter(x => kindTypes(c).includes(x));
 if (!W.rtype || !types.includes(W.rtype)) W.rtype = types[0];
 const mt = c.kinds[W.kind].meeting, meetings = c.context.meetings.filter(m => W.rtype === 'circular' ? false : W.rtype === 'board' ? m.type === 'board' : m.type !== 'board');
 const notes = [t.notice, t.choose_subject ? null : t.filing_note, t.related].filter(Boolean);
 const subj = t.choose_subject ? Object.entries(c.subjects).filter(([, v]) => v.types.includes(W.rtype)) : [];
 if (t.choose_subject && !subj.some(([k]) => k === W.subject)) W.subject = subj.some(([k]) => k === 'general') ? 'general' : subj[0]?.[0];
 return `<form data-rsform="details"><section class="card sec"><div class="sech"><h2>${esc(t.name)}</h2><span class="sm mute">${esc(t.category_label)}</span></div>
  ${t.checks.length ? `<ul class="rs-checks">${t.checks.map(k => `<li class="${k.ok ? 'ok' : 'no'}">${k.ok ? '✓' : '!'} ${esc(k.ok ? k.label : k.fix)}${!k.ok && k.link ? ` <a href="${esc(k.link)}">Open</a>` : ''}</li>`).join('')}</ul>` : ''}
  ${notes.map(n => `<p class="note">${esc(n)}</p>`).join('')}
  <div class="fgrid">${types.length > 1 ? `<fieldset class="fld"><legend>Kind of resolution</legend><div class="chips">${types.map(x => `<label class="chip"><input type="radio" name="resolution_type" value="${x}" data-rsf="rtype" ${W.rtype === x ? 'checked' : ''}> ${esc(c.types[x])}</label>`).join('')}</div><small>${esc(c.type_help[W.rtype])}</small></fieldset>`
   : `<input type="hidden" name="resolution_type" value="${esc(W.rtype)}"><div class="fld"><span>Kind of resolution</span><b>${esc(c.types[W.rtype])}</b><small>${esc(c.type_help[W.rtype])}</small></div>`}
   ${W.rtype === 'circular' ? '<div class="fld"><span>Meeting</span><b>None – passed by circulation</b></div>' : L.sel('meeting_id', 'Meeting', meetings.map(m => [m.id, `${m.title} (${H.dS(m.date)})${m.status === 'held' ? '' : ' – scheduled'}`]), W.meeting_id, meetings.length ? 'Optional now; you can link it later.' : `No ${mt === 'general' || ['ordinary', 'special'].includes(W.rtype) ? 'general' : 'board'} meeting is recorded yet. You can link one later from the resolution.`)}</div>
  ${t.choose_subject ? `<div class="fgrid">${L.sel('subject', 'What is it about?', subj.map(([k, v]) => [k, v.label]), W.subject, 'This decides whether a filing follows approval. Choose "General business" if nothing else fits.')}</div>` : ''}
  <h3>Details</h3><div class="fgrid">${t.fields.map(f => fieldHtml(f, c)).join('')}</div>
  ${H.field('file', 'Supporting document (optional)', '<input type="file" name="file" accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'For example a consent letter or quotation. It is linked to the resolution when you save.')}
  <div class="ferr"></div></section>
  <div class="toolbar"><button type="button" class="btn ghost" data-rs="back">Back</button><span class="grow"></span><button class="btn pri">Prepare draft</button></div></form>`;
}
function stepDraft(c){
 const d = W.draft; if (!d) return H.loading;
 const i = d.identification, t = d.template;
 return `<form data-rsform="save"><div class="banner rs-draftnote"><b>Draft – not reviewed.</b> ${esc(d.review_note)}</div>
 <section class="card sec rs-paper"><div class="rs-id"><b>${esc(i.company)}</b><span>CIN: ${esc(i.cin)}</span><span>Registered office: ${esc(i.office)}</span><span>${esc(i.meeting)}</span><span class="sm mute">${esc(i.type_label)}</span></div>
  ${L.inp('title', 'Title', d.title, 'required maxlength="200"')}
  ${H.ta('content', 'Wording', d.content, 'rows="12" maxlength="20000" class="mono"', 'Edit freely. Text in [square brackets] still needs filling in.')}
  ${d.placeholders.length ? `<div class="banner"><b>Still to fill in:</b> ${d.placeholders.map(p => esc(p.label.replace(/\?$/, ''))).join(', ')}. You can save the draft now and complete these later.</div>` : ''}
  ${W.file ? `<p class="sm">Supporting document: <b>${esc(W.file.name)}</b> (linked when you save)</p>` : ''}
  ${t.next ? `<p class="note">${esc(t.next)}</p>` : ''}
  ${t.may_create_filing ? '<p class="sm mute">Approving this kind of resolution can lead to a filing with the Registrar. If the compliance rules say one applies, a task appears after approval. Approval does not mark any filing as done.</p>' : ''}
  <div class="ferr"></div></section>
 <div class="toolbar"><button type="button" class="btn ghost" data-rs="back">Back</button><span class="grow"></span>
  <button class="btn" name="go" value="draft">Save as draft</button><button class="btn" name="go" value="download">Save and download</button><button class="btn pri" name="go" value="review">Save and request review</button></div></form>`;
}

/* ---------------- record a decision ---------------- */
function decideForm(){
 const c = H.get('/resolutions/templates');
 const head = `<p class="sm"><a href="#resolutions">← Resolutions</a></p><h1>Record a decision</h1>
  <p class="lede">Write down what was agreed, when and by whom. This is a record, not a formal approval; you can turn it into a resolution later if one is needed.</p>`;
 if (c === undefined) return head + H.loading;
 if (!c) return head;
 const st = [['agreed', 'Agreed'], ['requires_approval', 'Needs formal approval'], ['under_discussion', 'Still under discussion'], ['identified', 'To be decided']];
 return head + `<form data-rsform="decision"><section class="card sec"><div class="fgrid">${L.inp('title', 'What was decided?', '', 'required maxlength="200" placeholder="For example: Open a current account with HDFC Bank"')}
  ${L.sel('category', 'Area', c.categories, 'general')}${L.sel('template_id', 'Closest template (optional)', c.templates.filter(t => !t.decision_only && t.id !== 'custom').map(t => [t.id, t.name]), '', 'Helps prepare the resolution later.')}
  ${L.sel('meeting_id', 'Discussed at (optional)', c.context.meetings.map(m => [m.id, `${m.title} (${H.dS(m.date)})`]), '')}${L.inp('date_discussed', 'Date discussed', H.today(), `type="date" max="${H.today()}"`)}</div>
  ${H.ta('description', 'Details (optional)', '', 'rows="3" maxlength="5000"')}
  <fieldset class="fld"><legend>Where does it stand?</legend><div class="chips">${st.map(([k, l], i) => `<label class="chip"><input type="radio" name="status" value="${k}" ${i ? '' : 'checked'}> ${esc(l)}</label>`).join('')}</div>
   <small>"Agreed" records that the people involved agreed. It does not make the decision formally approved.</small></fieldset>
  <fieldset class="fld"><legend>Who took part? (optional)</legend><div class="chips">${c.context.directors.filter(d => d.status === 'active').map(d => `<label class="chip"><input type="checkbox" name="participants" value="${esc(d.name)}"> ${esc(d.name)}</label>`).join('')}</div>
   <input name="participants_other" placeholder="Other people, separated by commas" maxlength="500" aria-label="Other participants"></fieldset>
  ${H.field('file', 'Supporting document (optional)', '<input type="file" name="file" accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'For example call notes or an email.')}
  <div class="ferr"></div><div class="toolbar"><a class="btn ghost" href="#resolutions">Cancel</a><span class="grow"></span><button class="btn pri">Save decision</button></div></section></form>`;
}

/* ---------------- decision detail ---------------- */
function decision(){
 const id = X.arg(), d = H.get(`/decisions/${id}`);
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Decision not found.</p>';
 const x = d.decision, m = d.can_manage;
 const kv = (l, v) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`;
 return `<p class="sm"><a href="#resolutions">← Resolutions</a></p><h1>${esc(x.ref)} · ${esc(x.title)}</h1>
 <p class="lede">${decPill(x)} <span class="sm">${esc(x.status_help)}</span></p>
 ${m ? `<div class="toolbar">${x.status !== 'not_proceeding' ? `<button class="btn pri" data-rs="convert">Turn into a resolution</button>` : ''}
  <form class="rs-inline" data-rsform="dstatus"><label>Status <select name="status">${H.opt(Object.entries(d.statuses), x.status === 'converted' ? '' : x.status)}</select></label><button class="btn sm">Update</button></form></div>` : ''}
 <section class="card sec"><div class="sech"><h2>Decision</h2></div>${x.description ? `<p>${esc(x.description)}</p>` : ''}
  <dl class="p4kv">${kv('Area', esc(x.category_label))}${kv('Discussed', when(x.date_discussed))}${kv('Meeting', x.meeting ? `<a href="#meeting/${esc(x.meeting.id)}">${esc(x.meeting.title)}</a>` : '—')}
   ${kv('Participants', x.participants.length ? x.participants.map(esc).join(', ') : '—')}${kv('Closest template', esc(x.template_name || '—'))}${kv('Recorded', `${when(x.created_at)} by ${esc(x.created_by || '—')}`)}</dl>
  ${x.source_excerpt ? `<blockquote class="rs-quote">${esc(x.source_excerpt)}${x.source_locator ? `<span class="sm mute"> – ${esc(x.source_locator)}</span>` : ''}</blockquote>` : ''}
  ${d.source ? `<p class="sm mute">Source: ${esc(d.source.type_label)} · ${esc(d.source.processing_label)}</p>` : ''}</section>
 <section class="card sec"><div class="sech"><h2>Resolutions from this decision</h2></div>
  ${x.resolutions.length ? `<ul class="list">${x.resolutions.map(r => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="#resolution/${esc(r.id)}">${esc(r.title)}</a></div><div class="s">${esc(r.type_label)}</div></div>${H.pill(r.stage_label, STAGE_TONE[r.stage] ?? '')}</li>`).join('')}</ul>` : '<p class="empty">None yet. If this needs formal approval, turn it into a resolution.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>Documents</h2>${m ? '<button class="btn sm" data-rs="ddoc">Upload</button>' : ''}</div>
  ${d.documents.length ? `<ul class="list">${d.documents.map(f => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(f.name)}</div><div class="s">${esc(f.doc_type_label)} · ${when(f.uploaded_at)}</div></div>${H.docLink(f.id)}</li>`).join('')}</ul>` : '<p class="empty">No documents yet.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>History</h2></div><ul class="list">${d.history.map(h => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(h.action.replace('decision.', '').replace(/_/g, ' '))}</div><div class="s">${esc(h.by || '')}</div></div><span class="sm mute">${esc(new Date(h.at).toLocaleString())}</span></li>`).join('')}</ul></section>`;
}

/* ---------------- resolution detail ---------------- */
function resolution(){
 const id = X.arg(), d = H.get(`/resolutions/${id}`);
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Resolution not found.</p>';
 const r = d.resolution, m = d.can_manage, open = ['draft', 'awaiting_approval'].includes(r.status), p = d.people;
 const tpl = !['approved', 'executed'].includes(r.status) ? 'TPL-DRAFT-RES' : ['board', 'circular'].includes(r.type) ? 'TPL-BOARD-RES' : 'TPL-SH-RES';
 const step = s => `<li class="rs-s ${s.state}"><span></span>${esc(s.label)}${s.key === 'filing' && s.state === 'none' ? '<small>none needed</small>' : ''}</li>`;
 const btn = (a, l, cls = '') => `<button class="btn sm ${cls}" ${a}>${esc(l)}</button>`;
 const acts = m ? [r.status === 'draft' && !r.review_requested_at && btn('data-rs="review"', 'Request review'),
  r.status === 'draft' && btn('data-p4="ra" data-a="submit"', 'Ready for approval'),
  open && btn('data-p4="res-approve"', 'Record approval', 'pri'), open && btn('data-p4="ra" data-a="reject"', 'Rejected', 'ghost'), open && btn('data-p4="ra" data-a="withdraw"', 'Withdraw', 'ghost'),
  r.status === 'approved' && btn('data-p4="ra" data-a="execute"', 'Mark as signed / executed'),
  `<a class="btn sm" href="#generate/${tpl}" data-p4="gen-for" data-tpl="${tpl}" data-rec="${esc(r.id)}">${['approved', 'executed'].includes(r.status) ? 'Certified copy' : 'Download draft'} (Word / PDF)</a>`].filter(Boolean).join(' ') : '';
 const who = (l, x) => x ? `<div><dt>${esc(l)}</dt><dd>${esc(x.by || '—')} · ${when(x.at)}</dd></div>` : '';
 return `<p class="sm"><a href="#resolutions">← Resolutions</a></p><h1>${esc(r.title)}</h1>
 <p class="lede">${stagePill(r)} <span class="sm">${esc(r.type_label)}${r.meeting ? ' · ' + esc(r.meeting) : r.type === 'circular' ? ' · by circulation' : ''}</span></p>
 <ol class="rs-steps" aria-label="Progress">${d.process.steps.map(step).join('')}</ol>
 ${acts ? `<div class="toolbar">${acts}</div>` : ''}
 ${d.template ? `<div class="banner rs-draftnote"><b>Drafted from “${esc(d.template.name)}” (template version ${esc(d.template.version)}).</b> ${esc(d.template.review_note)}</div>` : ''}
 ${d.decision ? `<p class="sm">From decision <a href="#decision/${esc(d.decision.id)}">${esc(d.decision.ref)} ${esc(d.decision.title)}</a></p>` : ''}
 ${r.subject_note ? `<p class="note">${esc(r.subject_note)}</p>` : ''}
 <section class="card sec"><div class="sech"><h2>Wording</h2>${m && open ? '<span><button class="btn sm" data-rs="edit">Edit wording</button> <button class="btn sm ghost" data-p4="res-edit">Edit details and meeting</button></span>' : ''}</div>
  <div id="rs-wording">${r.content ? `<pre class="minutes">${esc(r.content)}</pre>` : '<p class="empty">No wording yet.</p>'}</div>
  <dl class="p4kv">${[['Meeting', r.meeting ? `<a href="#meeting/${esc(r.meeting_id)}">${esc(r.meeting)}</a>` : (r.type === 'circular' ? 'Passed by circulation' : 'Not linked yet')], ['Approved on', when(r.approval_date)],
   ['Votes', r.votes_for == null ? '—' : `${r.votes_for} for, ${r.votes_against ?? 0} against, ${r.votes_abstain ?? 0} abstained`], ['Reference', esc(r.reference || '—')]].map(([l, v]) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`).join('')}</dl>
  <p class="sm mute">${esc(d.process.note)}</p></section>
 <section class="card sec"><div class="sech"><h2>Compliance tasks from this resolution</h2></div>${H.taskList(d.tasks, ['approved', 'executed'].includes(r.status) ? 'No filing task results from this resolution.' : 'Tasks appear after approval, where the rules say a filing applies.')}</section>
 <section class="card sec">${H.docsList(d.documents, m ? ['resolution', r.id, 'board_resolution'] : null)}</section>
 <section class="card sec"><div class="sech"><h2>Who did what</h2></div><dl class="p4kv">${who('Created', p.created)}${who('Last edited', p.edited)}${who('Review requested', p.review_requested)}${who('Sent for approval', p.sent_for_approval)}${who('Approval recorded', p.approval_recorded)}${who('Signed / executed', p.executed)}</dl></section>
 <section class="card sec"><div class="sech"><h2>History</h2></div>${H.eventsList(d.events)}</section>`;
}

/* ---------------- events ---------------- */
async function draftNow(form){
 const c = H.cur()['/resolutions/templates'], t = c.templates.find(x => x.id === W.tpl), fd = new FormData(form);
 const vals = {};
 for (const f of t.fields){
  vals[f.key] = (fd.get(f.key) ?? '').toString().trim();
  if (f.type === 'director' || f.type === 'shareholder'){ const v = (fd.get(f.key + '_id') || '').toString(); vals[f.key + '_id'] = v === '__new' ? '' : v; }
  if (f.type === 'directors') vals[f.key + '_ids'] = fd.getAll(f.key + '_ids');
 }
 W.values = {...W.values, ...vals};
 W.rtype = (fd.get('resolution_type') || W.rtype).toString();
 W.meeting_id = (fd.get('meeting_id') || '').toString() || null;
 if (t.choose_subject) W.subject = (fd.get('subject') || W.subject || '').toString();
 const file = form.querySelector('input[type=file]')?.files[0]; if (file) W.file = file;
 const r = await L.api('POST', `${B()}/resolutions/draft`, {template_id: W.tpl, resolution_type: W.rtype, meeting_id: W.meeting_id, subject: t.choose_subject ? W.subject : undefined, values: vals});
 if (!r.ok){ const e = new Error('Check the highlighted details.'); e.fields = r.errors; throw e; }
 W.draft = r; W.step = 3; X.render(); window.scrollTo(0, 0);
}
async function uploadTo(file, params){
 const ext = file.name.split('.').pop().toLowerCase();
 if (!['pdf', 'docx', 'xlsx', 'jpg', 'jpeg', 'png'].includes(ext)) throw new Error('Use a PDF, Word (.docx), Excel (.xlsx), JPG or PNG file.');
 return L.upload(`${B()}/documents${H.qs({name: file.name, ...params})}`, file);
}
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-rs]'); if (!t || !X || !window.P2?.on) return;
 const a = t.dataset.rs, c = H.cur()['/resolutions/templates'];
 try {
  if (a === 'new'){ start(); }
  else if (a === 'decide'){ location.hash = 'resolutions/decide'; }
  else if (a === 'kind'){
   W.kind = t.dataset.k;
   if (W.kind === 'general'){ location.hash = 'resolutions/decide'; return; }
   if (W.kind === 'custom'){ W.tpl = 'custom'; W.step = 2; }
   else W.step = W.tpl && c.templates.find(x => x.id === W.tpl)?.types.some(x => c.kinds[W.kind].types.includes(x)) ? 2 : 1;
   X.render(); window.scrollTo(0, 0);
  }
  else if (a === 'cat'){ W.cat = t.dataset.k; X.render(); }
  else if (a === 'tpl'){ if (W.tpl !== t.dataset.id) W.values = {}; W.tpl = t.dataset.id; W.step = 2; X.render(); window.scrollTo(0, 0); }
  else if (a === 'back'){ W.step = W.kind === 'custom' && W.step === 2 ? 0 : W.step - 1; X.render(); window.scrollTo(0, 0); }
  else if (a === 'review') H.dialogYes('Request a review', '<p>Ask for this draft to be checked before it goes for approval. It stays a draft; nothing is approved by this.</p>', 'Request review', async () => {
   await L.api('POST', `${B()}/resolutions/${X.arg()}/review`, {}); await H.done('Review requested.'); });
  else if (a === 'edit'){
   const r = H.cur()[`/resolutions/${X.arg()}`].resolution, box = X.$('#rs-wording');
   box.innerHTML = `<form data-rsform="wording">${H.ta('content', 'Wording', r.content || '', 'rows="14" maxlength="20000" class="mono"')}<div class="ferr"></div>${H.btns('Save wording')}</form>`;
   box.querySelector('textarea').focus();
  }
  else if (a === 'convert'){
   const d = H.cur()[`/decisions/${X.arg()}`].decision;
   start({decision: {id: d.id, ref: d.ref, title: d.title}, template_id: d.template_id});
   W.meeting_id = d.meeting_id;
  }
  else if (a === 'ddoc') L.dlg('Upload a document', `<form data-rsform="ddoc">${H.field('file', 'File', '<input type="file" name="file" required accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png">', 'Up to 10 MB. It is kept in the document repository.')}${L.inp('title', 'Title (optional)', '', 'maxlength="150"')}${H.btns('Upload')}</form>`);
 } catch (x) { X.toast(x.message, 'err'); }
});
document.addEventListener('input', e => {
 const t = e.target; if (t.dataset?.rsf !== 'q' || !X) return;
 W.q = t.value; const c = H.cur()['/resolutions/templates'], box = X.$('#rs-tpls'); if (!c || !box) return;
 const q = W.q.trim().toLowerCase();
 box.innerHTML = c.templates.filter(x => !x.decision_only && x.types.some(y => kindTypes(c).includes(y)) && (!W.cat || x.category === W.cat) && (!q || (x.name + ' ' + x.summary + ' ' + x.category_label).toLowerCase().includes(q)))
  .map(x => tplCard(x, c)).join('') || '<p class="empty">No template matches. Try another word, or use Custom resolution.</p>';
});
document.addEventListener('change', e => {
 const t = e.target; if (!X || !t.dataset) return;
 if (t.dataset.rsf === 'rtype'){ const f = t.form; W.rtype = t.value; for (const el of f.elements) if (el.name && !['resolution_type', 'file', 'subject', 'meeting_id'].includes(el.name) && el.type !== 'checkbox') W.values[el.name] = el.value;
  if (f.elements.subject) W.subject = f.elements.subject.value; X.render(); return; }
 if (t.dataset.rsf === 'dir'){
  const k = t.dataset.k, txt = t.parentElement.querySelector(`input[name="${k}"]`);
  txt.hidden = t.value !== '__new'; if (!txt.hidden) txt.focus();
  const c = H.cur()['/resolutions/templates'], rec = c.context.directors.find(d => d.id === t.value), tpl = c.templates.find(x => x.id === W.tpl);
  if (rec) for (const f of tpl.fields) if (f.from && rec[f.from]){ const el = t.form.elements[f.key]; if (el && !el.value){ el.value = rec[f.from]; const s = el.parentElement.querySelector('small'); if (s) s.textContent = 'Filled in from the director record.'; else el.insertAdjacentHTML('afterend', '<small>Filled in from the director record.</small>'); } }
 }
});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-rsform]'); if (!f || !X) return;
 e.preventDefault();
 const k = f.dataset.rsform, err = f.querySelector('.ferr'), d = L.formData(f), sub = e.submitter;
 const btns = [...f.querySelectorAll('button')]; btns.forEach(b => { b.disabled = true; });
 try {
  if (k === 'details') await draftNow(f);
  else if (k === 'save'){
   const go = sub?.value || 'draft', body = {template_id: W.tpl, subject: W.draft.subject, resolution_type: W.draft.resolution_type, meeting_id: W.draft.meeting_id,
    title: d.title, content: d.content || null, request_review: go === 'review'};
   const r = W.decision ? await L.api('POST', `${B()}/decisions/${W.decision.id}/convert`, body) : await L.api('POST', `${B()}/resolutions`, body);
   const id = r.resolution.id;
   let note = '';
   if (W.file){ try { await uploadTo(W.file, {doc_type: 'board_resolution', title: `${d.title} – supporting document`, link_type: 'resolution', link_id: id}); } catch (x) { note = ` The document was not uploaded (${x.message}); add it from the resolution.`; } }
   W.co = null; invalidate();
   await H.done(({draft: 'Draft saved.', review: 'Draft saved and review requested.', download: 'Draft saved.'})[go] + note);
   if (go === 'download'){ window.P4.genPreset = {tpl: 'TPL-DRAFT-RES', rec: id}; location.hash = 'generate/TPL-DRAFT-RES'; }
   else location.hash = `resolution/${id}`;
  }
  else if (k === 'decision'){
   const parts = [...(d.participants || []), ...(d.participants_other || '').split(',').map(x => x.trim()).filter(Boolean)];
   const r = await L.api('POST', `${B()}/decisions`, {title: d.title, description: d.description || null, category: d.category || 'general', template_id: d.template_id || null,
    meeting_id: d.meeting_id || null, date_discussed: d.date_discussed || null, status: d.status, participants: parts});
   const id = r.decision.id, file = f.querySelector('input[type=file]')?.files[0];
   let note = '';
   if (file){ try { const up = await uploadTo(file, {doc_type: 'other', title: `${r.decision.ref} – ${d.title}`.slice(0, 150), link_type: 'company', link_id: X.CUR().id});
     await L.api('POST', `${B()}/decisions/${id}/documents`, {document_id: up.document.id}); } catch (x) { note = ` The document was not uploaded (${x.message}).`; } }
   invalidate(); await H.done(`${r.decision.ref} recorded.${note}`); location.hash = `decision/${id}`;
  }
  else if (k === 'dstatus'){ await L.api('PUT', `${B()}/decisions/${X.arg()}`, {status: d.status}); invalidate(); await H.done('Status updated.'); }
  else if (k === 'ddoc'){
   const file = f.querySelector('input[type=file]').files[0], dd = H.cur()[`/decisions/${X.arg()}`].decision;
   const up = await uploadTo(file, {doc_type: 'other', title: d.title || `${dd.ref} – supporting document`, link_type: 'company', link_id: X.CUR().id});
   await L.api('POST', `${B()}/decisions/${X.arg()}/documents`, {document_id: up.document.id}); X.$('#dlg').close(); invalidate(); await H.done('Document uploaded.');
  }
  else if (k === 'wording'){ await L.api('PUT', `${B()}/resolutions/${X.arg()}`, {content: d.content || null}); invalidate(); await H.done('Wording saved.'); }
 } catch (x) {
  if (err) err.innerHTML = x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`; else X.toast(x.message, 'err');
 } finally { btns.forEach(b => { if (document.body.contains(b)) b.disabled = false; }); }
});
})();
