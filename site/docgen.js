/* =====================================================================================
   Document generation engine (account mode only). Loaded after phase4.js and attached through P4.ext.
   Views: #generator (template library and generated documents), #generate/<TPL-ID> (wizard),
          #gendoc/<id> (a generated document: preview, review workflow, versions),
          #admin-templates, #admin-template/<TPL-ID>, #admin-tplver/<version id> (template administration).
   The server decides everything: which template version is usable, what data is missing, the wording (from the
   template), the review steps a user may take. This file only shows it and sends what the user chose.
   ===================================================================================== */
(() => {
const UI = {gen: {}, list: {}, adm: {}};
const TONE = {generated: 'blu', draft: '', under_review: 'or', changes_requested: 'red', approved: 'gr', rejected: 'red', signed: 'gr', filed: 'gr', archived: '',
 deprecated: 'red', standard: 'gr', exceptional: 'red', legacy: ''};
const ACT_LABEL = {save_draft: 'Save as draft', submit: 'Submit for review', approve: 'Approve', request_changes: 'Request changes', reject: 'Reject',
 sign: 'Record as signed', file: 'Record filing', archive: 'Archive', regenerate: 'Regenerate', upload_edited: 'Upload edited Word file'};
const TPL_ACT = {submit: 'Submit for review', approve: 'Approve', request_changes: 'Request changes', reject: 'Reject', deprecate: 'Deprecate', archive: 'Archive'};
let X, L, H;
const ADM = {};                                    // admin responses by path (not company-scoped)

window.P4.ext.push((x, l, h) => {
 X = x; L = l; H = h;
 Object.assign(X.V, {generator, generate: wizard, gendoc, 'admin-templates': admTemplates, 'admin-template': admTemplate, 'admin-tplver': admVersion});
 window.P4.NEEDS_CO.push('gendoc');
 const P2 = window.P2, navOf = P2.navOf, nav = P2.nav;
 P2.ADMIN_VIEWS.push('admin-template', 'admin-tplver');
 P2.navOf = r => ({gendoc: 'generator', 'admin-template': 'admin-templates', 'admin-tplver': 'admin-templates'}[r] || navOf(r));
 P2.nav = () => nav().map(([g, items]) => g !== 'Administration' ? [g, items] : [g, items
  .filter(([k]) => k === 'admin-templates' ? tplRole() : platRole())
  .map(([k, l, i]) => k === 'admin-templates' ? [k, 'Template administration', i] : [k, l, i])]).filter(([, items]) => items.length);
});
const roles = () => new Set(window.P2.user?.platform_roles || []);
const tplRole = () => ['platform_super_admin', 'platform_template_manager', 'platform_template_reviewer', 'platform_support'].some(r => roles().has(r));
const platRole = () => ['platform_super_admin', 'platform_support'].some(r => roles().has(r));

/* ---------------- helpers ---------------- */
const esc = v => X.esc(v);
const pill = (t, k) => H.pill(t, TONE[k] ?? '');
const nul = v => v === '' || v == null ? null : v;
const errHtml = x => x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`;
function admGet(path){
 if (path in ADM) return ADM[path];
 if (ADM['~' + path]) return undefined;
 ADM['~' + path] = 1;
 L.api('GET', path).then(r => { ADM[path] = r; }).catch(e => { ADM[path] = null; if (e.status !== 401) X.toast(e.message, 'err'); })
  .finally(() => { delete ADM['~' + path]; X.render(); });
 return undefined;
}
const admReset = () => { for (const k of Object.keys(ADM)) delete ADM[k]; };
const companyReset = () => { if (!X.CUR()) return; const c = H.cur(); for (const k of Object.keys(c)) if (!k.startsWith('~')) delete c[k]; };

/* the document as blocks (from the server's reading of the Word file) */
function blocksHtml(blocks, header){
 const out = [];
 if (header?.length) out.push(`<div class="dghdr">${header.map(h => esc(Array.isArray(h) ? h.join(' ') : h)).join('<br>')}</div>`);
 for (const b of blocks || []){
  const [k, a, c] = Array.isArray(b) ? b : [b];
  if (k === 'title') out.push(`<h2 class="dgc">${esc(a)}</h2>`);
  else if (k === 'subtitle') out.push(`<p class="dgc"><b>${esc(a)}</b></p>`);
  else if (k === 'center') out.push(`<p class="dgc">${esc(a)}</p>`);
  else if (k === 'right') out.push(`<p class="dgr">${esc(a)}</p>`);
  else if (k === 'h') out.push(`<h3>${esc(a)}</h3>`);
  else if (k === 'note') out.push(`<p class="sm mute">${esc(a)}</p>`);
  else if (k === 'pre') out.push(`<pre class="minutes">${esc(a)}</pre>`);
  else if (k === 'bullets' || k === 'numbered') out.push(`<${k === 'bullets' ? 'ul' : 'ol'}>${(a || []).map(i => `<li>${esc(Array.isArray(i) ? i.join(' ') : i)}</li>`).join('')}</${k === 'bullets' ? 'ul' : 'ol'}>`);
  else if (k === 'table') out.push(`<div class="scroll"><table><thead><tr>${(a || []).map(x => `<th>${esc(x)}</th>`).join('')}</tr></thead><tbody>${(c || []).map(r => `<tr>${r.map(x => `<td>${esc(x)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
  else if (k === 'sig') out.push(`<div class="dgsig">${(a || []).map(col => `<div>${col.map(esc).join('<br>')}</div>`).join('')}</div>`);
  else if (k === 'pagebreak') out.push('<hr class="dgpb" aria-label="Page break">');
  else if (k === 'space') out.push('<br>');
  else if (a != null) out.push(`<p>${esc(a)}</p>`);
 }
 return `<div class="dgdoc">${out.join('')}</div>`;
}
const warnList = w => w?.length ? `<div class="banner"><ul>${w.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : '';

/* ================================================================ library */
function generator(){
 const f = UI.list, d = H.get('/templates'), g = H.get('/generated' + H.qs(f));
 const head = `<h1>Document Generator</h1><p class="lede">Prepare corporate documents from your company records, as an editable Word file and a PDF.</p>`;
 if (d === undefined) return head + H.loading;
 if (!d) return head;
 const draftOnly = d.templates.some(t => !t.ready);
 return head + `${draftOnly ? '<div class="banner">Templates marked "Under review" have not yet been approved by a qualified reviewer. Documents made from them are drafts only and carry a "DRAFT – NOT LEGALLY REVIEWED" banner. Have them checked by your Company Secretary or lawyer before use.</div>' : ''}
 <p class="note">A generated document is a starting point. Generation does not make it legally valid, and this platform never files anything with the MCA.</p>
 ${d.categories.map(c => `<section class="card sec"><div class="sech"><h2>${esc(c.label)}</h2></div><ul class="list">${c.templates.map(t => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div>
   <div class="t">${esc(t.name)} ${pill(t.status_label, t.status)}${t.complex ? ' ' + H.pill('Professional review advised', 'or') : ''}</div>
   <div class="s">${esc(t.description || '')}</div><div class="s">${esc((t.legal_references || []).map(p => p.reference).join(' · ') || 'General document')} · version ${esc(t.version)} · ${esc(t.format_label || '')}</div></div>
   <span class="acts">${d.can_generate ? `<a class="btn sm" href="#generate/${esc(t.id)}">Use template</a>` : ''}</span></li>`).join('')}</ul></section>`).join('') || '<p class="empty">No templates are available for your company type yet.</p>'}
 <section class="card sec" id="generated"><div class="sech"><h2>Generated documents</h2></div>
  <div class="chips catchips">${[{value: '', label: 'All'}, ...(g?.statuses || []).filter(s => s.count)].map(s => `<button class="chip ${String(f.status || '') === s.value ? 'on' : ''}" data-dg="list-status" data-v="${esc(s.value)}">${esc(s.label)}${s.count != null ? ` <b>${s.count}</b>` : ''}</button>`).join('')}</div>
  ${g === undefined ? H.loading : !g ? '' : H.tbl(['Document', 'Template', 'Status', 'Created', ''], g.documents.map(x => `<tr>${H.td('Document', `<a href="#gendoc/${esc(x.id)}"><b>${esc(x.name)}</b></a>${x.sample ? ' ' + H.pill('Sample') : ''}${x.version_no > 1 ? ` <span class="sm mute">version ${x.version_no}</span>` : ''}`)}
   ${H.td('Template', `${esc(x.template)} <span class="sm mute">v${esc(x.version)}</span><div class="sm">${pill(x.mode_label, x.mode)}</div>`)}${H.td('Status', pill(x.review_label, x.review_status) + (x.edited ? ' ' + H.pill('Edited') : ''))}
   ${H.td('Created', esc(H.dS(x.created_at)) + `<div class="sm mute">${esc(x.author || '')}</div>`)}${H.td('', `${x.docx ? H.docLink(x.docx, 'Word') : ''} ${x.pdf ? H.docLink(x.pdf, 'PDF') : ''}`)}</tr>`), f.status ? 'No documents with this status.' : 'Nothing generated yet.')}
  <p class="sm mute">Review statuses record what your team did with a document (for example that your Company Secretary approved it). They are not a check by this platform.</p></section>`;
}

/* ================================================================ wizard */
function wizState(tid){
 const s = UI.gen[tid] ||= {records: {}, inputs: {}, document_date: '', place: '', signatory_id: '', step: 'records'};
 const pre = window.P4.genPreset;
 if (pre && pre.tpl === tid){ s.preset = pre.rec; window.P4.genPreset = null; s.data = null; }
 return s;
}
function check(tid){
 const s = UI.gen[tid];
 s.busy = true;
 L.api('POST', `${H.base()}/templates/${tid}/check`, body(s)).then(r => { s.data = r; s.err = null; }).catch(e => { s.err = e; s.data = null; })
  .finally(() => { s.busy = false; X.render(); });
}
const body = s => ({records: s.records, inputs: s.inputs, document_date: nul(s.document_date), place: nul(s.place), signatory_id: nul(s.signatory_id),
 document_name: nul(s.document_name), category: nul(s.category)});
function wizard(){
 const tid = X.arg(), s = wizState(tid);
 if (!s.data && !s.busy && !s.err){
  if (s.preset){ L.api('GET', `${H.base()}/templates/${tid}`).then(r => { const slot = r.records[0]?.slot; if (slot) s.records[slot] = s.preset; s.preset = null; check(tid); }).catch(e => { s.err = e; X.render(); }); s.busy = true; }
  else check(tid);
  return H.loading;
 }
 if (s.err) return `<p class="sm"><a href="#generator">← Document Generator</a></p>${errHtml(s.err)}`;
 if (!s.data) return H.loading;
 const d = s.data, t = d.template, recsChosen = d.records.every(r => !r.required || r.selected);
 const steps = [['records', '1. Records'], ['review', '2. Data review'], ['details', '3. Details'], ['generate', '4. Generate']];
 return `<p class="sm"><a href="#generator">← Document Generator</a></p><h1>${esc(t.name)}</h1>
 <p class="lede">${pill(t.status_label, t.status)} ${pill(t.mode_label, t.mode)} · version ${esc(t.version)}${t.reviewed_by ? ` · reviewed by ${esc(t.reviewed_by)}` : ''}</p>
 ${!t.ready ? '<div class="banner">This template has not been approved by a legal reviewer. The document will be a draft marked "DRAFT – NOT LEGALLY REVIEWED".</div>' : ''}
 ${t.legal_references?.length ? `<p class="sm mute">Legal basis listed by the template: ${esc(t.legal_references.map(p => p.reference).join(' · '))}</p>` : ''}
 <div class="chips">${steps.map(([k, l]) => `<button class="chip ${s.step === k ? 'on' : ''}" data-dg="step" data-tpl="${esc(tid)}" data-v="${k}" ${k !== 'records' && !recsChosen ? 'disabled' : ''}>${l}</button>`).join('')}</div>
 <section class="card sec">${s.step === 'records' || !recsChosen ? stepRecords(tid, d) : s.step === 'review' ? stepReview(tid, d) : s.step === 'details' ? stepDetails(tid, d, s) : stepGenerate(tid, d, s)}</section>`;
}
function stepRecords(tid, d){
 if (!d.records.length) return `<p>This document does not use a company record. Your company profile, directors and shareholders are filled in automatically.</p><button class="btn pri" data-dg="step" data-tpl="${esc(tid)}" data-v="review">Continue</button>`;
 return `<form data-dgform="records" data-tpl="${esc(tid)}">${d.records.map(r => H.field(`rec_${r.slot}`, `Choose the ${esc(r.label.toLowerCase())}${r.required ? ' *' : ''}`,
   `<select name="${esc(r.slot)}" ${r.required ? 'required' : ''}><option value="">—</option>${H.opt(r.choices.map(c => [c.id, c.name]), r.selected)}</select>`,
   r.choices.length ? '' : 'Nothing suitable is recorded for this company yet.')).join('')}
  ${d.problems['record.' + d.records[0].slot] && d.records[0].selected ? `<p class="err">${esc(d.problems['record.' + d.records[0].slot])}</p>` : ''}
  <div class="ferr"></div><button class="btn pri">Continue</button></form>`;
}
const REV_TONE = {available: ['gr', 'Available'], missing: ['red', 'Missing'], optional_missing: ['', 'Optional – not recorded']};
function stepReview(tid, d){
 const missing = d.review.flatMap(g => g.items).filter(i => i.status === 'missing');
 const recProblems = Object.entries(d.problems).filter(([k]) => k.startsWith('record.') || k === 'rules');
 return `<h2>Data review</h2><p class="sm mute">What the document will use from your records. Required information is never left out silently: generation stops until it is provided.</p>
 ${recProblems.map(([, v]) => `<p class="err">${esc(v)}</p>`).join('')}
 ${missing.length ? `<div class="banner">${missing.length} required item${missing.length === 1 ? ' is' : 's are'} missing. Add ${missing.length === 1 ? 'it' : 'them'} to your records first.</div>` : ''}
 ${d.review.map(g => `<h3>${esc(g.group)}</h3>${H.tbl(['Field', 'Value', 'Status'], g.items.map(i => `<tr>${H.td('Field', esc(i.label) + (i.required ? ' *' : ''))}${H.td('Value', i.value != null ? esc(i.value) : '<span class="mute">—</span>')}
   ${H.td('Status', H.pill(REV_TONE[i.status][1], REV_TONE[i.status][0]) + (i.status === 'missing' && (d.problems[i.path] || i.fix) ? `<div class="sm">${esc(d.problems[i.path] || 'Add it in ' + i.fix + '.')}</div>` : ''))}</tr>`), '')}`).join('')}
 <div class="wnav"><button class="btn ghost" data-dg="step" data-tpl="${esc(tid)}" data-v="records">Back</button><span><button class="btn" data-dg="recheck" data-tpl="${esc(tid)}">Check again</button> <button class="btn pri" data-dg="step" data-tpl="${esc(tid)}" data-v="details">Continue</button></span></div>`;
}
function inputField(f, val){
 const name = 'in_' + f.key, lab = esc(f.label) + (f.required ? ' *' : ''), req = f.required ? 'required' : '', help = esc(f.help || '');
 const v = val ?? f.value;
 if (f.type === 'textarea') return H.ta(name, lab, v, `rows="3" maxlength="5000" ${req}`, help);
 if (f.type === 'select' || f.type === 'pick') return H.field(name, lab, `<select name="${name}" ${req}><option value="">—</option>${H.opt((f.options || []).map(o => [o.value, o.label]), typeof v === 'object' && v ? (v.shareholder_id ?? v.value) : v)}</select>`, help);
 if (f.type === 'bool') return H.field(name, lab, `<select name="${name}" ${req}><option value="">—</option>${H.opt([['true', 'Yes'], ['false', 'No']], v == null ? '' : String(v))}</select>`, help);
 const type = f.type === 'date' ? 'date' : ['number', 'money'].includes(f.type) ? 'number' : 'text';
 return L.inp(name, lab, v, `type="${type}" ${req} ${type === 'number' ? 'step="any" min="0"' : 'maxlength="500"'}`, help);
}
function stepDetails(tid, d, s){
 return `<form data-dgform="details" data-tpl="${esc(tid)}"><h2>Details</h2>
  ${d.inputs.length ? `<div class="fgrid">${d.inputs.map(f => inputField(f, s.inputs[f.key])).join('')}</div>` : '<p class="sm mute">This template needs no extra details.</p>'}
  <h3>Document</h3><div class="fgrid">${L.inp('document_date', 'Document date', s.document_date || d.document.date, 'type="date" required')}${L.inp('place', 'Place', s.place || d.document.place || '', 'maxlength="100"')}
  ${L.sel('signatory_id', 'Signatory', d.signatories.map(o => [o.value, o.label]), s.signatory_id || d.document.signatory_id)}
  ${L.sel('category', 'Repository category', d.repo_categories.map(o => [o.value, o.label]), s.category || d.default_category)}${L.inp('document_name', 'Document name (optional)', s.document_name || '', 'maxlength="150"')}</div>
  <div class="ferr"></div><div class="wnav"><button type="button" class="btn ghost" data-dg="step" data-tpl="${esc(tid)}" data-v="review">Back</button><button class="btn pri">Continue</button></div></form>`;
}
function stepGenerate(tid, d, s){
 const probs = Object.entries(d.problems);
 return `<h2>Generate</h2>${warnList(d.warnings)}
 ${d.banners.length ? `<p class="sm">The document will carry: ${d.banners.map(b => H.pill(b, 'or')).join(' ')}</p>` : ''}
 ${probs.length ? `<div class="banner"><b>Generation is blocked until this is fixed:</b><ul>${probs.map(([k, v]) => `<li>${esc(v)}</li>`).join('')}</ul></div>` : ''}
 <div class="ferr" id="dgerr"></div>
 <div class="wnav"><button class="btn ghost" data-dg="step" data-tpl="${esc(tid)}" data-v="details">Back</button>
  <span>${d.can_generate ? `<button class="btn pri" data-dg="generate" data-tpl="${esc(tid)}" ${probs.length ? 'disabled' : ''}>Generate Word and PDF</button>` : '<span class="sm mute">Your role cannot generate documents.</span>'}</span></div>
 <p class="sm mute">The document is saved in your Document Repository with the template version and the data it used, so it can be reproduced later.</p>`;
}

/* ================================================================ a generated document */
function gendoc(){
 const id = X.arg(), d = H.get(`/generated/${id}`);
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Document not found.</p>';
 const g = d.document, a = new Set(d.actions);
 const btn = (k, cls = '') => a.has(k) ? `<button class="btn sm ${cls}" data-dg="gact" data-a="${k}" data-id="${esc(g.id)}">${esc(ACT_LABEL[k])}</button> ` : '';
 return `<p class="sm"><a href="#generator">← Document Generator</a></p><h1>${esc(g.name)}</h1>
 <p class="lede">${pill(g.review_label, g.review_status)} ${pill(g.mode_label, g.mode)}${g.sample ? ' ' + H.pill('Sample (fictional)') : ''}${g.edited ? ' ' + H.pill('Edited after generation') : ''} · template ${esc(g.template)} v${esc(g.version)} (${esc((g.template_version_status || g.template_status || '').toLowerCase())}) · version ${g.version_no} of this document</p>
 ${g.superseded ? '<div class="banner">A newer version of this document exists. This version is kept for the record.</div>' : ''}
 ${warnList(g.warnings)}
 <div class="toolbar">${g.docx ? H.docLink(g.docx, 'Download Word') : ''} ${g.pdf ? H.docLink(g.pdf, 'Download PDF') : ''}</div>
 <div class="toolbar">${btn('save_draft')}${btn('submit', 'pri')}${btn('approve', 'pri')}${btn('request_changes')}${btn('reject', 'ghost')}${btn('sign')}${btn('file')}${btn('regenerate')}${btn('upload_edited')}${btn('archive', 'ghost')}
  ${!g.edited && g.mode !== 'legacy' ? `<button class="btn sm ghost" data-dg="reproduce" data-id="${esc(g.id)}">Check reproducibility</button>` : ''}</div>
 ${g.signed_on ? `<p class="sm">Signed on ${esc(H.dS(g.signed_on))} by ${esc(g.signed_by_names)} (as recorded by your team).</p>` : ''}
 ${g.filing_reference ? `<p class="sm">Filing reference ${esc(g.filing_reference)} on ${esc(H.dS(g.filed_on))} (as recorded by your team; not checked with the MCA).</p>` : ''}
 <div class="grid2 sec"><section class="card"><div class="sech"><h2>Preview</h2></div>${d.preview.length ? blocksHtml(d.preview, d.header) : '<p class="empty">No preview available.</p>'}</section>
 <div><section class="card"><div class="sech"><h2>Made from</h2></div><ul class="sm">${d.records.map(r => `<li>${esc(r.label)}: ${esc(r.name)}</li>`).join('') || '<li class="mute">No records</li>'}</ul>
  ${d.inputs.length ? `<h3>Entered details</h3><dl class="p4kv">${d.inputs.map(i => `<div><dt>${esc(i.label)}</dt><dd>${esc(typeof i.value === 'object' && i.value ? JSON.stringify(i.value) : i.value ?? '—')}</dd></div>`).join('')}</dl>` : ''}</section>
 <section class="card sec"><div class="sech"><h2>Versions</h2></div><ul class="sm">${d.versions.map(v => `<li>${v.id === g.id ? '<b>' : `<a href="#gendoc/${esc(v.id)}">`}Version ${v.version_no}${v.id === g.id ? '</b>' : '</a>'} – ${esc(v.review_label)} – template v${esc(v.version)} – ${esc(H.dS(v.created_at))}${v.edited ? ' (edited)' : ''}</li>`).join('')}</ul></section>
 <section class="card sec"><div class="sech"><h2>Review history</h2></div><ul class="sm">${d.reviews.map(r => `<li>${esc(H.dS(r.at))} – ${esc(r.action.replace('_', ' '))}${r.to_status ? ` → ${esc(d.review_statuses[r.to_status] || r.to_status)}` : ''} ${esc(r.user_name || '')}${r.comments ? `<div class="mute">${esc(r.comments)}</div>` : ''}</li>`).join('')}</ul></section></div></div>`;
}
function gactDialog(a, id){
 const B = H.base(), today = H.today();
 const go = async (payload, msg) => { await L.api('POST', `${B}/generated/${id}/${a}`, payload); companyReset(); X.toast(msg, 'ok'); X.render(); };
 if (a === 'regenerate'){
  L.dlg('Regenerate the document', `<form data-dgform="regen" data-id="${esc(id)}"><p>Makes a new version from your current records, with the same details. The current version is kept in the history.</p>
   <label class="chk"><input type="checkbox" name="use_latest_template" value="1"> <span>Use the latest usable version of the template</span></label>${H.btns('Regenerate')}</form>`); return;
 }
 if (a === 'upload_edited'){
  L.dlg('Upload the edited Word file', `<form data-dgform="edited" data-id="${esc(id)}">${H.field('file', 'Edited Word file', '<input type="file" name="file" required accept=".docx">', 'The file becomes the next version; the PDF is rebuilt from it. The document goes back to Draft.')}${H.btns('Upload')}</form>`); return;
 }
 const forms = {
  sign: `${L.inp('signed_on', 'Signed on', today, `type="date" required max="${today}"`)}${L.inp('signed_by_names', 'Signed by', '', 'required maxlength="300"')}<p class="sm mute">Record what happened. Upload the signed copy to the repository as well.</p>`,
  file: `${L.inp('filing_reference', 'Filing reference (for example the SRN)', '', 'required maxlength="60"')}${L.inp('filed_on', 'Filed on', today, `type="date" required max="${today}"`)}
   <label class="chk"><input type="checkbox" name="confirm" value="1" required> <span>I have the filing acknowledgement for this document. (This platform does not file with the MCA or check the reference.)</span></label>`,
  request_changes: H.ta('comments', 'What needs to change? *', '', 'rows="3" required maxlength="2000"'),
  reject: H.ta('comments', 'Reason *', '', 'rows="3" required maxlength="2000"')};
 L.dlg(esc(ACT_LABEL[a]), `<form data-dgform="gact" data-a="${a}" data-id="${esc(id)}">${forms[a] || H.ta('comments', 'Comments (optional)', '', 'rows="2" maxlength="2000"')}${H.btns(ACT_LABEL[a])}</form>`);
}

/* ================================================================ template administration */
function admTemplates(){
 const f = UI.adm, d = admGet('/api/admin/templates' + H.qs(f));
 const head = `<div class="banner">Administration. Templates are shared by every organisation. Only versions approved here (with the reviewer named) make standard documents.</div><h1>Template administration</h1>`;
 if (d === undefined) return head + H.loading;
 if (!d) return head;
 return head + `<div class="toolbar filters"><label>Search<input type="search" data-dgf="search" value="${esc(f.search || '')}" maxlength="100" placeholder="Name or ID"></label>
  <label>Category<select data-dgf="category"><option value="">All</option>${H.opt(d.categories || [], f.category)}</select></label>
  <label>Status<select data-dgf="status"><option value="">All</option>${H.opt(H.pairs(d.statuses), f.status)}</select></label>
  ${d.can_manage ? '<button class="btn pri" data-dg="tpl-new">New template</button>' : ''}</div>
 <section class="card">${H.tbl(['Template', 'Category', 'Current', 'Latest', 'Updated'], d.templates.map(t => `<tr>${H.td('Template', `<a href="#admin-template/${esc(t.id)}"><b>${esc(t.name)}</b></a><div class="sm mute">${esc(t.id)}</div>`)}
  ${H.td('Category', esc(t.category_label))}${H.td('Current', t.current_version ? `v${esc(t.current_version)} ${H.pill('Approved', 'gr')}` : '<span class="mute">None approved</span>')}
  ${H.td('Latest', t.latest_version ? `v${esc(t.latest_version)} ${pill(d.statuses[t.latest_status] || t.latest_status, t.latest_status)}` : '—')}${H.td('Updated', esc(H.dS(t.updated_at)))}</tr>`), 'No templates match.')}</section>`;
}
function admTemplate(){
 const tid = X.arg(), d = admGet(`/api/admin/templates/${tid}`), list = ADM['/api/admin/templates'];
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Template not found.</p>';
 const t = d.template;
 return `<p class="sm"><a href="#admin-templates">← Template administration</a></p><h1>${esc(t.name)}</h1>
 <p class="lede">${esc(t.id)} · ${esc(t.category_label)}${t.archived_at ? ' · ' + H.pill('Archived') : ''}</p><p>${esc(t.description || '')}</p>
 <section class="card sec"><div class="sech"><h2>Versions</h2>${list?.can_manage !== false ? `<button class="btn sm" data-dg="tpl-newver" data-id="${esc(tid)}">New version</button>` : ''}</div>
  ${H.tbl(['Version', 'Status', 'Change', 'Reviewed', ''], d.versions.map(v => `<tr>${H.td('Version', `<a href="#admin-tplver/${esc(v.id)}"><b>v${esc(v.version)}</b></a>${v.is_current ? ' ' + H.pill('Current', 'gr') : ''}`)}${H.td('Status', pill(v.status_label, v.status))}
   ${H.td('Change', esc(v.change_summary || ''))}${H.td('Reviewed', v.reviewer_name ? `${esc(v.reviewer_name)}<div class="sm mute">${esc(H.dS(v.approved_at))}</div>` : '—')}${H.td('', `<a class="btn sm" href="#admin-tplver/${esc(v.id)}">Open</a>`)}</tr>`), 'No versions.')}</section>
 <section class="card sec"><div class="sech"><h2>History</h2></div>${histList(d.history)}</section>`;
}
const histList = h => h?.length ? `<ul class="sm">${h.map(x => `<li>${esc(H.dS(x.at))} – v${esc(x.version_number)} ${esc(x.action.replace(/_/g, ' '))}${x.to_status ? ` → ${esc(x.to_status.replace('_', ' '))}` : ''} ${esc(x.user_name || '')}${x.reviewer_name ? ` · reviewer: ${esc(x.reviewer_name)}` : ''}${x.legal_reference_status ? ` · legal references: ${esc(x.legal_reference_status.replace('_', ' '))}` : ''}${x.comments ? `<div class="mute">${esc(x.comments)}</div>` : ''}</li>`).join('')}</ul>` : '<p class="empty">No history yet.</p>';
function admVersion(){
 const vid = X.arg(), v = admGet(`/api/admin/template-versions/${vid}`);
 if (v === undefined) return H.loading;
 if (!v) return '<p class="empty">Version not found.</p>';
 const m = v.metadata || {}, c = v.can || {}, val = UI.val?.[vid] || v.validation, pv = UI.prev?.[vid];
 const act = k => `<button class="btn sm ${k === 'approve' || k === 'submit' ? 'pri' : k === 'reject' || k === 'archive' ? 'ghost' : ''}" data-dg="tpl-act" data-a="${k}" data-id="${esc(vid)}">${esc(TPL_ACT[k])}</button> `;
 return `<p class="sm"><a href="#admin-template/${esc(v.template_id)}">← ${esc(v.template?.name || v.template_id)}</a></p><h1>${esc(m.name)} <span class="mute">v${esc(v.version)}</span></h1>
 <p class="lede">${pill(v.status_label, v.status)} · ${esc(v.source_kind === 'docx' ? 'Word file' : 'Template text')} · legal references: ${esc(v.legal_reference_status_label)}${v.reviewer_name ? ` · reviewed by ${esc(v.reviewer_name)} on ${esc(H.dS(v.approved_at))}` : ''}</p>
 ${c.own_version && v.status === 'under_review' ? '<p class="note">You created or submitted this version, so another reviewer must review it.</p>' : ''}
 <div class="toolbar">${c.submit ? act('submit') : ''}${c.review ? act('approve') + act('request_changes') + act('reject') : ''}${c.deprecate ? act('deprecate') : ''}${c.archive ? act('archive') : ''}
  <button class="btn sm" data-dg="tpl-validate" data-id="${esc(vid)}">Validate</button> <button class="btn sm" data-dg="tpl-preview" data-id="${esc(vid)}">Preview with sample data</button>
  <a class="btn sm ghost" href="/api/admin/template-versions/${esc(vid)}/file">Download Word file</a></div>
 ${val ? `<section class="card sec"><div class="sech"><h2>Validation</h2>${val.ok ? H.pill('Passed', 'gr') : H.pill('Errors', 'red')}</div>
  ${val.errors?.length ? `<ul class="err">${val.errors.map(e => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}${val.warnings?.length ? `<ul class="sm">${val.warnings.map(e => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}</section>` : ''}
 ${pv ? `<section class="card sec"><div class="sech"><h2>Preview (fictional sample data)</h2><span><a class="btn sm" href="/api/admin/template-versions/${esc(vid)}/preview?format=docx">Word</a> <a class="btn sm" href="/api/admin/template-versions/${esc(vid)}/preview?format=pdf">PDF</a></span></div>
  <p class="sm">${H.pill(pv.banner, 'or')}</p>${blocksHtml(pv.blocks, pv.header)}</section>` : ''}
 <section class="card sec"><div class="sech"><h2>${c.edit ? 'Edit this draft' : 'Content'}</h2></div>
  <form data-dgform="tplver" data-id="${esc(vid)}"><div class="fgrid">${L.inp('name', 'Name', m.name, `required maxlength="150" ${c.edit ? '' : 'disabled'}`)}
   ${L.sel('category', 'Category', v.categories.map(o => [o.value, o.label]), m.category)}
   ${L.sel('document_format', 'Output', [['docx_pdf', 'Word and PDF'], ['docx', 'Word only'], ['pdf', 'PDF only']], m.document_format || 'docx_pdf')}${L.inp('effective_from', 'Effective from', v.effective_from || '', `type="date" ${c.edit ? '' : 'disabled'}`)}</div>
   ${H.ta('description', 'Description', m.description, `rows="2" maxlength="1000" ${c.edit ? '' : 'disabled'}`)}
   ${H.ta('legal_references', 'Legal references (one per line)', (m.legal_references || []).map(r => r.reference).join('\n'), `rows="3" ${c.edit ? '' : 'disabled'}`, 'Cite the provision; do not invent wording. A reviewer must verify these before approval.')}
   ${v.source_kind === 'markup' ? H.ta('source_text', 'Template text', v.source_text, `rows="18" class="mono" maxlength="200000" ${c.edit ? '' : 'disabled'}`, 'Placeholders: {{company.legal_name}}, {{meeting.date | date:"DD Month YYYY"}}, {{#if …}}…{{/if}}, {{#each directors}}…{{/each}}.') : `<p class="sm">This version uses an uploaded Word file (${esc(v.file_name)}).</p><details class="sm"><summary>Text of the file</summary><pre class="minutes">${esc(v.text || '')}</pre></details>`}
   ${H.ta('config', 'Configuration (records, inputs, required fields, rules)', JSON.stringify(v.config, null, 1), `rows="12" class="mono" ${c.edit ? '' : 'disabled'}`)}
   ${H.ta('change_summary', 'Change summary', v.change_summary || '', `rows="2" maxlength="500" ${c.edit ? '' : 'disabled'}`)}
   ${c.edit ? `<div class="ferr"></div><div class="wnav"><button type="button" class="btn" data-dg="tpl-upload" data-id="${esc(vid)}">Upload Word file</button><button class="btn pri">Save draft</button></div>` : ''}</form></section>
 <section class="card sec"><div class="sech"><h2>Available fields</h2></div><details class="sm"><summary>${v.fields.length} fields</summary><ul>${v.fields.map(f => `<li><code>${esc(f.path)}</code> – ${esc(f.label)} <span class="mute">(${esc(f.type)})</span></li>`).join('')}</ul></details></section>
 <section class="card sec"><div class="sech"><h2>History of this version</h2></div>${histList(v.history)}</section>`;
}
function tplActDialog(a, vid){
 const f = {approve: `${L.inp('reviewer_name', 'Reviewer (name and qualification) *', '', 'required maxlength="150"', 'For example a practising Company Secretary or advocate.')}
   ${L.sel('legal_reference_status', 'Legal references *', [['verified', 'Verified against the source'], ['not_applicable', 'Not applicable (no legal references)']], '')}
   ${L.inp('effective_from', 'Effective from', H.today(), 'type="date"')}${H.ta('comments', 'Review notes', '', 'rows="3" maxlength="2000"')}
   <p class="sm mute">Approval records a review by a qualified person. It does not make documents made from the template legally valid.</p>`,
  request_changes: H.ta('comments', 'What needs to change? *', '', 'rows="3" required maxlength="2000"'),
  reject: H.ta('comments', 'Reason *', '', 'rows="3" required maxlength="2000"')}[a] || H.ta('comments', 'Comments (optional)', '', 'rows="2" maxlength="2000"');
 L.dlg(esc(TPL_ACT[a]), `<form data-dgform="tpl-act" data-a="${a}" data-id="${esc(vid)}">${f}${H.btns(TPL_ACT[a])}</form>`);
}

/* ================================================================ events */
document.addEventListener('change', e => {
 const t = e.target; if (!window.P2?.on || !X || !t.matches('[data-dgf]')) return;
 const k = t.dataset.dgf;
 UI.adm = {...UI.adm, [k]: t.value}; if (!t.value) delete UI.adm[k];
 X.render();
});
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-dg]'); if (!t || !window.P2?.on || !X) return;
 const a = t.dataset.dg, tid = t.dataset.tpl, id = t.dataset.id;
 try {
  const B = X.CUR() ? H.base() : '';
  if (a === 'list-status'){ UI.list = t.dataset.v ? {status: t.dataset.v} : {}; X.render(); }
  else if (a === 'step'){ const s = UI.gen[tid]; s.step = t.dataset.v; if (s.step === 'generate' || s.step === 'review') check(tid); X.render(); }
  else if (a === 'recheck') check(tid);
  else if (a === 'generate'){
   t.disabled = true;
   const s = UI.gen[tid];
   try {
    const r = await L.api('POST', `${B}/templates/${tid}/generate`, body(s));
    delete UI.gen[tid]; companyReset();
    X.toast('Document generated and saved in your Document Repository.', 'ok');
    location.hash = `gendoc/${r.id}`;
   } catch (x) { const el = document.getElementById('dgerr'); if (el) el.innerHTML = errHtml(x); t.disabled = false; }
  }
  else if (a === 'gact') gactDialog(t.dataset.a, id);
  else if (a === 'reproduce'){
   const r = await L.api('POST', `${B}/generated/${id}/reproduce`, {});
   L.dlg('Reproducibility check', !r.supported ? `<p>${esc(r.reason)}</p>` : r.identical ? `<p>Generating again from template version ${esc(r.template_version)} and the recorded data gives exactly the same Word file.</p>`
    : `<p>Generating again would not give the same file.${r.reason ? ' ' + esc(r.reason) : ''}</p>${r.changed_fields?.length ? `<p>These records changed since the document was made:</p><ul>${r.changed_fields.map(f => `<li>${esc(f.label)}</li>`).join('')}</ul>` : ''}`);
  }
  else if (a === 'tpl-new'){
   const d = ADM['/api/admin/templates' + H.qs(UI.adm)] || {};
   L.dlg('New template', `<form data-dgform="tpl-new"><div class="fgrid">${L.inp('name', 'Name', '', 'required maxlength="150"')}${L.sel('category', 'Category', (d.categories || []).map(o => [o.value, o.label]), 'general')}</div>
    ${H.ta('description', 'Description', '', 'rows="2" required maxlength="1000"')}${H.ta('legal_references', 'Legal references (one per line)', '', 'rows="2"')}
    <p class="sm mute">The template starts as a Draft version 1.0. Write its text or upload a Word file, validate it, then submit it for review.</p>${H.btns('Create')}</form>`);
  }
  else if (a === 'tpl-newver') L.dlg('New version', `<form data-dgform="tpl-newver" data-id="${esc(id)}">${H.ta('change_summary', 'What will change?', '', 'rows="2" maxlength="500"')}
   <label class="chk"><input type="checkbox" name="major" value="1"> <span>Major change (next whole version number)</span></label><p class="sm mute">Approved versions never change. The new version starts as a Draft copy.</p>${H.btns('Create draft')}</form>`);
  else if (a === 'tpl-act') tplActDialog(t.dataset.a, id);
  else if (a === 'tpl-validate'){ const r = await L.api('POST', `/api/admin/template-versions/${id}/validate`, {}); (UI.val ||= {})[id] = r; X.toast(r.ok ? 'Validation passed.' : 'Validation found errors.', r.ok ? 'ok' : 'err'); X.render(); }
  else if (a === 'tpl-preview'){ const r = await L.api('GET', `/api/admin/template-versions/${id}/preview`); (UI.prev ||= {})[id] = r; X.render(); }
  else if (a === 'tpl-upload') L.dlg('Upload a Word template', `<form data-dgform="tpl-upload" data-id="${esc(id)}">${H.field('file', 'Word file (.docx)', '<input type="file" name="file" required accept=".docx">', 'Macros, embedded objects and external links are refused. Up to 5 MB.')}${H.btns('Upload')}</form>`);
 } catch (x) { X.toast(x.message, 'err'); }
});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-dgform]'); if (!f || !window.P2?.on) return;
 e.preventDefault();
 const k = f.dataset.dgform, id = f.dataset.id, tid = f.dataset.tpl, d = L.formData(f), err = f.querySelector('.ferr'), B = X.CUR() ? H.base() : '';
 const btn = f.querySelector('button.pri'); if (btn) btn.disabled = true;
 const close = () => { if (X.$('#dlg').open) X.$('#dlg').close(); };
 const file = () => { const x = f.querySelector('input[type=file]')?.files[0]; if (!x) throw new Error('Choose a file.'); if (!x.name.toLowerCase().endsWith('.docx')) throw new Error('Choose a Word (.docx) file.'); if (x.size > 10 * 1024 * 1024) throw new Error('The limit is 10 MB.'); return x; };
 try {
  if (k === 'records'){ const s = UI.gen[tid]; s.records = Object.fromEntries(Object.entries(d).filter(([, v]) => v)); s.step = 'review'; check(tid); }
  else if (k === 'details'){
   const s = UI.gen[tid];
   s.inputs = Object.fromEntries(Object.entries(d).filter(([n]) => n.startsWith('in_')).map(([n, v]) => [n.slice(3), v === '' ? null : v]));
   Object.assign(s, {document_date: d.document_date, place: d.place, signatory_id: d.signatory_id, category: d.category, document_name: d.document_name, step: 'generate'});
   check(tid);
  }
  else if (k === 'gact'){
   const p = {...d}; if ('confirm' in p) p.confirm = (p.confirm || []).length > 0 || p.confirm === '1';
   await L.api('POST', `${B}/generated/${id}/${f.dataset.a}`, p); close(); companyReset(); X.toast('Saved.', 'ok'); X.render();
  }
  else if (k === 'regen'){
   const r = await L.api('POST', `${B}/generated/${id}/regenerate`, {use_latest_template: (d.use_latest_template || []).length > 0 || d.use_latest_template === '1'});
   close(); companyReset(); X.toast(`Version ${r.version_no} generated.`, 'ok'); location.hash = `gendoc/${r.id}`;
  }
  else if (k === 'edited'){ const x = file(); await L.upload(`${B}/generated/${id}/edited${H.qs({name: x.name})}`, x); close(); companyReset(); X.toast('Edited file saved as a new version.', 'ok'); X.render(); }
  else if (k === 'tpl-new'){ const r = await L.api('POST', '/api/admin/templates', d); close(); admReset(); location.hash = `admin-tplver/${r.version_id}`; }
  else if (k === 'tpl-newver'){ const r = await L.api('POST', `/api/admin/templates/${id}/versions`, {change_summary: d.change_summary, major: (d.major || []).length > 0 || d.major === '1'}); close(); admReset(); location.hash = `admin-tplver/${r.version_id}`; }
  else if (k === 'tplver'){
   let cfg; try { cfg = JSON.parse(d.config || '{}'); } catch (_) { throw Object.assign(new Error('The configuration is not valid JSON.'), {fields: {config: 'The configuration is not valid JSON.'}}); }
   const p = {name: d.name, category: d.category, document_format: d.document_format, description: d.description, legal_references: d.legal_references, config: cfg,
    change_summary: d.change_summary, ...(d.effective_from ? {effective_from: d.effective_from} : {}), ...('source_text' in d ? {source_text: d.source_text} : {})};
   await L.api('PUT', `/api/admin/template-versions/${id}`, p); admReset(); delete UI.val?.[id]; delete UI.prev?.[id]; X.toast('Draft saved.', 'ok'); X.render();
  }
  else if (k === 'tpl-act'){ await L.api('POST', `/api/admin/template-versions/${id}/${f.dataset.a}`, d); close(); admReset(); X.toast('Saved.', 'ok'); X.render(); }
  else if (k === 'tpl-upload'){ const x = file(); await L.upload(`/api/admin/template-versions/${id}/file${H.qs({name: x.name})}`, x); close(); admReset(); X.toast('Word file uploaded.', 'ok'); X.render(); }
 } catch (x) { if (err) err.innerHTML = errHtml(x); else X.toast(x.message, 'err'); }
 finally { if (btn && document.body.contains(btn)) btn.disabled = false; }
});
})();
