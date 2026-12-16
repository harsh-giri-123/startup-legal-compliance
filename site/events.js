/* =====================================================================================
   Corporate events (account mode only). Loaded after phase4.js, attached through P4.ext.
   Views: #events (dashboard), #event/<id> (detail), #admin-events (platform monitoring).
   Everything shown comes from the server (server/corporate_events.py, event_processor.py): statuses, what each module
   did, related records and the actions available. Actions are performed by the source module (directors, share ledger,
   meetings); the page never changes an event directly.
   ===================================================================================== */
(() => {
const UI = {q: {}};
const TONE = {pending_confirmation: 'blu', confirmed: 'blu', published: 'or', processing: 'or', partially_processed: 'or', processed: 'gr', failed: 'red',
 cancelled: '', reversed: 'or', effective: 'gr', not_effective: 'blu', pending_review: 'or', not_applicable: '',
 completed: 'gr', not_required: '', pending: 'blu'};
const STEP = {created: 'Recorded', confirmed: 'Confirmed as legally effective', processing_started: 'Processing started', approved_internally: 'Approved internally',
 status_changed: 'Status changed', subscriber_completed: 'Completed', subscriber_not_required: 'Nothing to do', subscriber_failed: 'Could not finish',
 retry_requested: 'Retry requested', cancelled: 'Cancelled', reversed: 'Reversed', migrated: 'Recorded before the events engine', processed: 'Processed'};
let X, L, H, ADM = null;

window.P4.ext.push((x, l, h) => {
 X = x; L = l; H = h;
 Object.assign(X.V, {events: dashboard, event: detail, 'admin-events': admin});
 window.P4.NEEDS_CO.push('events', 'event');
 const P2 = window.P2, navOf = P2.navOf, nav = P2.nav;
 P2.ADMIN_VIEWS.push('admin-events');
 P2.navOf = r => r === 'event' ? 'events' : navOf(r);
 P2.nav = () => nav().map(([g, items]) => [g, g === 'Governance' ? [...items, ['events', 'Corporate Events', 'workflow']]
  : g === 'Administration' ? [...items, ['admin-events', 'Corporate event processing', 'link']] : items]);
});

const esc = v => X.esc(v);
const pill = (t, k) => H.pill(t, TONE[k] ?? '');
const evPills = e => pill(e.status_label, e.status) + (e.legal && e.legal !== 'not_applicable' && e.status !== 'cancelled' ? ' ' + pill(e.legal_label, e.legal) : '') + (e.sample ? ' ' + H.pill('Sample') : '');
const errHtml = x => x.fields ? L.errList(x) : `<p class="err">${esc(x.message)}</p>`;
const kv = (l, v) => `<div><dt>${esc(l)}</dt><dd>${v}</dd></div>`;
const when = s => s ? `${esc(H.dS(s))} <span class="sm mute">${esc(String(s).slice(11, 16))}</span>` : '—';

/* ---------------- dashboard ---------------- */
function dashboard(){
 const d = H.get('/events' + H.qs(UI.q));
 if (d === undefined) return H.loading;
 if (!d) return '<p class="empty">Corporate events could not be loaded.</p>';
 const k = d.counts, f = d.filters, q = UI.q;
 const opts = (o, v) => `<option value="">All</option>` + Object.entries(o).map(([a, b]) => `<option value="${esc(a)}" ${v === a ? 'selected' : ''}>${esc(b)}</option>`).join('');
 const attn = d.attention.filter(e => e.status !== 'pending_confirmation'), waiting = d.attention.filter(e => e.status === 'pending_confirmation');
 return `<h1>Corporate Events</h1>
 <p class="lede">Every important corporate action is recorded here once: a director joining or leaving, shares allotted or transferred, meetings and resolutions. Each event shows what the other parts of the platform did with it: compliance tasks, documents and notifications.</p>
 <div class="sum sum4">${H.card('clock', k.pending_confirmation, 'awaiting confirmation', '', k.pending_confirmation ? 't-ne' : '')}${H.card('alert', k.failed + k.partially_processed, 'need attention', '', k.failed + k.partially_processed ? 't-or' : '')}
  ${H.card('check', k.processed, 'processed', '', 't-gr')}${H.card('cal', k.last_30_days, 'in the last 30 days', '')}</div>
 ${attn.length ? `<section class="card sec"><div class="sech"><h2>Needs attention</h2></div>${list(attn, 'Nothing needs attention.')}
  <p class="sm mute">The change itself is saved. One part of the follow-up work did not finish${d.can_process ? '. Open the event to see why and retry.' : '; your administrator has been told.'}</p></section>` : ''}
 ${waiting.length ? `<section class="card sec"><div class="sech"><h2>Awaiting confirmation</h2></div>${list(waiting, '')}
  <p class="sm mute">These changes are recorded but not yet legally effective. Nothing changes and no compliance task is created until they are confirmed in the module they belong to.</p></section>` : ''}
 ${d.upcoming.length ? `<section class="card sec"><div class="sech"><h2>Coming up</h2></div><ul class="list">${d.upcoming.map(u => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="${esc(u.href)}">${esc(u.title)}</a></div><div class="s">${esc(u.status_label)}</div></div><span class="sm mute">${esc(H.dS(u.date))}</span></li>`).join('')}</ul></section>` : ''}
 <section class="card sec"><div class="sech"><h2>All events</h2><span class="sm mute">${d.total} event${d.total === 1 ? '' : 's'}</span></div>
  <form class="toolbar" data-evform="q" role="search">
   <label>Category<select name="category">${opts(f.categories, q.category)}</select></label>
   <label>Status<select name="status">${opts(f.statuses, q.status)}</select></label>
   <label>From<input type="date" name="from" value="${esc(q.from || '')}"></label><label>To<input type="date" name="to" value="${esc(q.to || '')}"></label>
   <label>Search<input name="q" value="${esc(q.q || '')}" placeholder="EV-00012, director, allotment…" maxlength="100"></label>
   <button class="btn sm">Apply</button>${Object.keys(q).length ? '<button type="button" class="btn sm ghost" data-ev="q-reset">Clear</button>' : ''}</form>
  ${H.tbl(['Event', 'Date', 'Status', 'Recorded by'], d.events.map(e => `<tr>${H.td('Event', `<a href="#event/${esc(e.id)}"><b>${esc(e.label)}</b></a> <span class="sm mute">${esc(e.ref)}</span><div class="sm">${esc(e.summary)}</div>`)}
   ${H.td('Date', esc(H.dS(e.date)))}${H.td('Status', evPills(e))}${H.td('Recorded by', `<span class="sm">${esc(e.by)}</span>`)}</tr>`), Object.keys(q).length ? 'No events match these filters.' : 'No corporate events yet. They appear when you record changes under Directors, Shareholders, Meetings and Resolutions.')}
  ${d.total > d.page_size ? `<div class="wnav">${d.page > 1 ? `<button class="btn sm" data-ev="page" data-p="${d.page - 1}">Previous</button>` : '<span></span>'}<span class="sm mute">Page ${d.page} of ${Math.ceil(d.total / d.page_size)}</span>${d.page * d.page_size < d.total ? `<button class="btn sm" data-ev="page" data-p="${d.page + 1}">Next</button>` : '<span></span>'}</div>` : ''}
 </section>
 <p class="sm mute">An event records what your team entered. It is not proof that a filing was made or that a change is legally valid.</p>`;
}
const list = (evs, empty) => evs.length ? `<ul class="list">${evs.map(e => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t"><a href="#event/${esc(e.id)}">${esc(e.label)}</a> ${evPills(e)}</div><div class="s">${esc(e.ref)} · ${esc(e.summary)}</div></div><span class="sm mute">${esc(H.dS(e.date))}</span></li>`).join('')}</ul>` : `<p class="empty">${esc(empty)}</p>`;

/* ---------------- detail ---------------- */
function detail(){
 const id = X.arg(), d = H.get(`/events/${id}`);
 if (d === undefined) return H.loading;
 if (!d) return '<p class="sm"><a href="#events">← Corporate Events</a></p><p class="empty">This event could not be found.</p>';
 const e = d.event, def = d.definition || {};
 const groups = {};
 for (const r of d.relationships) (groups[r.relationship_label] ||= []).push(r);
 const relHtml = r => r.type === 'document_template' ? `<a href="#generate/${esc(r.id)}" data-p4="gen-for" data-tpl="${esc(r.id)}" data-rec="${esc(r.record_id || '')}">${esc(r.name)}</a> <span class="sm mute">template · not generated</span>`
  : r.href ? `<a href="${esc(r.href)}">${esc(r.name)}</a>` : esc(r.name);
 return `<p class="sm"><a href="#events">← Corporate Events</a></p>
 <h1>${esc(e.label)} <span class="sm mute">${esc(e.ref)}</span></h1>
 <p>${evPills(e)}</p>
 ${e.status === 'pending_confirmation' ? '<div class="banner">Recorded but not yet legally effective. Nothing has been processed: compliance tasks, documents and notifications follow once it is confirmed.</div>' : ''}
 ${e.status === 'reversed' ? '<div class="banner">This event was reversed by a later correction (see Related records). Its history is kept.</div>' : ''}
 ${d.actions.length ? `<section class="card sec"><div class="sech"><h2>What you can do</h2></div><ul class="list">${d.actions.map(a => `<li class="row" style="display:block"><div class="t">${esc(a.label)}</div><div class="s">${esc(a.note)}</div><div class="acts" style="margin-top:8px"><button class="btn sm" data-ev="act" data-a="${esc(a.action)}" data-id="${esc(e.id)}" data-date="${a.needs_date ? 1 : ''}">${esc(a.label)}</button></div></li>`).join('')}</ul></section>` : ''}
 <section class="card sec"><div class="sech"><h2>Event information</h2></div><dl class="p4kv">
  ${kv('What happened', esc(e.summary))}${e.description ? kv('Details', esc(e.description)) : ''}${kv('Company', esc(X.CUR().name))}
  ${kv('Event type', `${esc(e.label)} <span class="sm mute">${esc(e.category_label)}</span>`)}${kv(e.status === 'pending_confirmation' ? 'Proposed effective date' : 'Event date', esc(H.dS(e.date)))}
  ${kv('Effective date', e.effective_date ? esc(H.dS(e.effective_date)) : (e.legal === 'not_applicable' ? 'Not applicable' : 'Not yet effective'))}
  ${kv('Recorded in', esc(e.source_module_label))}${kv('Recorded by', `${esc(e.by)} · ${when(e.at)}`)}
  ${e.confirmed_by ? kv('Confirmed by', `${esc(e.confirmed_by)} · ${when(e.confirmed_at)}`) : ''}
  ${def.reversal_label ? kv('Corrections', esc(def.reversal_note || def.reversal_label)) : ''}</dl></section>
 <section class="card sec"><div class="sech"><h2>Related records</h2></div>
  ${Object.keys(groups).length ? `<dl class="p4kv">${Object.entries(groups).map(([g, rs]) => kv(g, rs.map(relHtml).join('<br>'))).join('')}</dl>` : '<p class="empty">No related records.</p>'}</section>
 <section class="card sec"><div class="sech"><h2>What happened next</h2>${d.can_retry ? `<button class="btn sm" data-ev="retry" data-id="${esc(e.id)}">Retry what failed</button>` : ''}</div>
  ${d.processing.length ? `<ul class="list">${d.processing.map(p => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(p.subscriber_label)} ${pill(p.status_label, p.status)}</div>
   <div class="s">${esc(p.summary || (p.status === 'failed' ? (d.can_process ? '' : 'This did not finish. Your administrator has been told.') : ''))}</div>
   ${d.can_process && p.status === 'failed' ? `<div class="s err">${esc(p.error || '')} <span class="mute">(${esc(p.error_kind || '')}, attempt ${p.attempts} of ${p.max_attempts}${p.retry_after ? `, next try ${esc(p.retry_after.slice(11, 16))} UTC` : ', no automatic retry'})</span></div>` : ''}</div>
   <span class="sm mute">${p.completed_at ? esc(H.dS(p.completed_at)) : ''}</span></li>`).join('')}</ul>`
   : `<p class="empty">${e.status === 'pending_confirmation' ? 'Waiting for confirmation.' : e.status === 'cancelled' ? 'Cancelled before it took effect.' : 'Nothing else needed to happen.'}</p>`}</section>
 <section class="card sec"><div class="sech"><h2>Activity</h2></div><ul class="list tl">${d.history.map(h => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc(h.subscriber ? `${h.by}: ${STEP[h.action] || h.action}` : STEP[h.action] || h.action)}${h.to && h.action === 'status_changed' ? ' → ' + esc(h.to.replace(/_/g, ' ')) : ''}</div>
   ${h.comments ? `<div class="s">${esc(h.comments)}</div>` : ''}<div class="s mute">${h.subscriber ? '' : esc(h.by)}</div></div><span class="sm mute">${when(h.at)}</span></li>`).join('')}</ul></section>
 ${d.can_process ? `<details class="card sec"><summary>Technical details (administrators)</summary><dl class="p4kv">${kv('Event id', `<code>${esc(e.id)}</code>`)}${kv('Idempotency key', `<code>${esc(e.dedupe_key || '')}</code>`)}
  ${kv('Payload', `<code>${esc(JSON.stringify(e.payload))}</code>`)}${kv('Outcome', `<code>${esc(JSON.stringify(e.outcome))}</code>`)}</dl></details>` : ''}`;
}

/* ---------------- platform monitoring ---------------- */
function admin(){
 if (!ADM){ ADM = 'loading'; L.api('GET', '/api/admin/events').then(r => { ADM = r; }).catch(e => { ADM = null; X.toast(e.message, 'err'); }).finally(() => X.render()); }
 const a = ADM && ADM !== 'loading' ? ADM : null;
 if (!a) return H.loading;
 const super_ = (window.P2.user?.platform_roles || []).includes('platform_super_admin');
 const n = o => Object.entries(o).map(([k, v]) => `${esc(k.replace(/_/g, ' '))} <b>${v}</b>`).join(' · ') || 'none';
 const byType = {};
 for (const s of a.subscribers) (byType[s.event_label] ||= []).push(s);
 return `<div class="banner">Administration. Technical details are shown here only.</div><h1>Corporate event processing</h1>
 <p class="lede">Events are processed right after they are recorded; the background worker retries temporary failures every minute (back-off 1, 5, 30, 120, 720 minutes; 5 attempts). Permanent failures wait for a retry from the event page.</p>
 <section class="card sec"><div class="sech"><h2>Health</h2><button class="btn sm" data-ev="adm-reload">Refresh</button></div>
  <p class="sm">Events: ${n(a.events)}</p><p class="sm">Subscriber runs: ${n(a.processing)}${a.stuck ? ` · <b class="err">${a.stuck} claim(s) past their lease</b>` : ''}</p></section>
 <section class="card sec"><div class="sech"><h2>Failed subscriber runs</h2></div>
  ${H.tbl(['Event', 'Company', 'Subscriber', 'Error', 'Retry'], a.failed.map(f => `<tr>${H.td('Event', `<b>${esc(f.ref)}</b> ${esc(f.type)}<div class="sm mute">${esc(f.status)}</div>`)}${H.td('Company', `${esc(f.company)}<div class="sm mute">${esc(f.organisation || '')}</div>`)}
   ${H.td('Subscriber', esc(f.subscriber))}${H.td('Error', `<span class="sm">${esc(f.error || '')}</span><div class="sm mute">${esc(f.kind || '')} · attempt ${f.attempts}</div>`)}${H.td('Retry', `<span class="sm">${esc(f.retry_after || 'manual')}</span>`)}</tr>`), 'No failures.')}
  <p class="sm mute">Retries are started by the company's administrators from the event page (they hold the events.process permission).</p></section>
 <section class="card sec"><div class="sech"><h2>Subscribers by event type</h2></div>
  ${H.tbl(['Event type', 'Subscribers'], Object.entries(byType).map(([t, subs]) => `<tr>${H.td('Event type', esc(t))}${H.td('Subscribers', subs.map(s => `<label class="chk" style="display:inline-flex;margin-right:12px"><input type="checkbox" ${s.enabled ? 'checked' : ''} ${super_ ? '' : 'disabled'} data-ev="sub" data-id="${esc(s.id)}"> ${esc(s.subscriber_label)}</label>`).join(''))}</tr>`), 'No subscribers.')}
  <p class="sm mute">Switching a subscriber off applies to events published afterwards. ${super_ ? '' : 'Only a platform super administrator can change this.'}</p></section>`;
}

/* ---------------- actions ---------------- */
document.addEventListener('click', async e => {
 const t = e.target.closest('[data-ev]'); if (!t || !window.P2?.on || !X) return;
 const a = t.dataset.ev, id = t.dataset.id, B = H.base();
 try {
  if (a === 'q-reset'){ UI.q = {}; X.render(); }
  else if (a === 'page'){ UI.q = {...UI.q, page: t.dataset.p}; X.render(); }
  else if (a === 'retry'){ await L.api('POST', `${B}/events/${id}/retry`, {}); await H.done('Retried.'); }
  else if (a === 'adm-reload'){ ADM = null; X.render(); }
  else if (a === 'sub'){ await L.api('POST', `/api/admin/event-subscribers/${id}`, {enabled: t.checked}); X.toast('Saved.', 'ok'); ADM = null; X.render(); }
  else if (a === 'act'){
   const act = t.dataset.a, needsDate = !!t.dataset.date;
   const title = t.textContent.trim();
   L.dlg(esc(title), `<form data-evform="act" data-id="${esc(id)}" data-a="${esc(act)}">
    ${needsDate ? H.field('effective_date', 'Effective date', `<input type="date" name="effective_date" value="${esc(H.today())}" max="${esc(H.today())}" required>`, 'The date the change took legal effect. It cannot be in the future.') : ''}
    ${!needsDate ? H.ta('reason', 'Reason', '', 'rows="2" maxlength="300" required') : ''}
    <p class="sm mute">This is done in the ${act === 'reverse' ? 'share ledger' : act === 'cancel' && t.closest('li')?.textContent.includes('meeting') ? 'Meetings module' : 'module the record belongs to'}, with its usual checks. The event follows.</p>
    ${H.btns(title)}</form>`);
  }
 } catch (x){ X.toast(x.message, 'err'); }
});
document.addEventListener('submit', async e => {
 const f = e.target.closest('[data-evform]'); if (!f || !window.P2?.on) return;
 e.preventDefault();
 const k = f.dataset.evform, d = L.formData(f), err = f.querySelector('.ferr');
 if (k === 'q'){ UI.q = Object.fromEntries(Object.entries(d).filter(([, v]) => v)); X.render(); return; }
 const btn = f.querySelector('button.pri'); if (btn) btn.disabled = true;
 try {
  if (k === 'act'){
   await L.api('POST', `${H.base()}/events/${f.dataset.id}/source/${f.dataset.a}`, d);
   if (X.$('#dlg').open) X.$('#dlg').close();
   await H.done('Done.');
  }
 } catch (x){ if (err) err.innerHTML = errHtml(x); else X.toast(x.message, 'err'); }
 finally { if (btn) btn.disabled = false; }
});
})();
