{
/* =====================================================================================
   Legally on Track – founder app + advanced legal research workspace.
   Legal logic here is a faithful port of src/engine/*.py and reads only kb.json.
   ===================================================================================== */
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pd = s => { const [y,m,d] = s.split('-').map(Number); return new Date(y, m-1, d); };
const iso = d => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const addD = (d,n) => new Date(d.getFullYear(), d.getMonth(), d.getDate()+n);
const addM = (d,n) => { const t = new Date(d.getFullYear(), d.getMonth()+n, 1); const last = new Date(t.getFullYear(), t.getMonth()+1, 0).getDate(); return new Date(t.getFullYear(), t.getMonth(), Math.min(d.getDate(), last)); };
const fmt = d => d.toLocaleDateString('en-IN', {day:'numeric', month:'long', year:'numeric'});
const fmtS = d => d.toLocaleDateString('en-IN', {day:'numeric', month:'short', year:'numeric'});
const TODAY = (() => { const t = new Date(); return new Date(t.getFullYear(), t.getMonth(), t.getDate()); })();
const days = d => Math.round((d - TODAY) / 864e5);
const inr = v => v == null ? 'Not provided' : v >= 1e7 ? `₹${+(v/1e7).toFixed(2)} crore` : v >= 1e5 ? `₹${+(v/1e5).toFixed(2)} lakh` : `₹${v.toLocaleString('en-IN')}`;
let KB = null;

/* ---------------- storage (this browser only) ---------------- */
const KEY = 'lot.v1';
let S = { companies: [], directors: [], shareholders: [], meetings: [], documents: [], current: null, done: {}, admin: false };
let SEED = null;   // sample-data seed service (seed.js), created at boot
const P2 = window.P2 || {on: false};   // Phase 2 account mode (phase2.js); off on static deployments
const load = () => { try { const v = JSON.parse(localStorage.getItem(KEY)); if (v && v.companies) S = v; } catch (e) {} };
const save = () => { if (P2.on) return P2.saveLocal(S); try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) {} };
/* Appearance: 'system' follows the device; 'light'/'dark' override it. Kept apart from company data. */
const THEME_KEY = 'lot.theme';
const getTheme = () => { try { const t = localStorage.getItem(THEME_KEY); return t === 'light' || t === 'dark' ? t : 'system'; } catch (e) { return 'system'; } };
function setTheme(t){
 try { t === 'system' ? localStorage.removeItem(THEME_KEY) : localStorage.setItem(THEME_KEY, t); } catch (e) {}
 if (t === 'system') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
}
const themeSeg = (labels) => [['system','System','monitor'],['light','Light','sun'],['dark','Dark','moon']].map(([v, l, i]) => `<button type="button" data-theme-set="${v}" aria-pressed="${getTheme() === v}" title="${l} theme">${ic(i)}${labels ? `<span>${l}</span>` : `<span class="vh">${l}</span>`}</button>`).join('');
/* Transactional commit for the seed service: serialise and write the whole staged state in one call.
   If the write throws (quota, private mode) the in-memory state is not replaced, so nothing changes. */
const commit = next => { localStorage.setItem(KEY, JSON.stringify(next)); S = next; };

/* ---------------- applicability engine (port of src/engine/applicability.py – unchanged) ---------------- */
class Unknown extends Error {}
const thOn = (id,on) => { const v = KB.thresholds.filter(t => t.threshold_id === id).find(t => pd(t.valid_from) <= on && (!t.valid_to || on <= pd(t.valid_to))); if (!v) throw new Unknown(`no ${id} in force`); if (v.verification_status === 'Needs-Verification') throw new Unknown(`${id} not verified`); return v; };
const fact = (p,n) => { if (p[n] === undefined || p[n] === null || Number.isNaN(p[n])) throw new Unknown(`missing ${n}`); return p[n]; };
const D = {
 is_small_company(p,on){ if (fact(p,'entity_type') !== 'PRIVATE_LIMITED') return false; for (const k of ['is_holding_company','is_subsidiary_company','is_section8','is_special_act_company']) if (fact(p,k)) return false; return fact(p,'paid_up_capital') <= thOn('TH-SMALL-PUC',on).value && fact(p,'turnover_prev_fy') <= thOn('TH-SMALL-TO',on).value; },
 demat_mandatory(p,on){ if (fact(p,'entity_type') !== 'PRIVATE_LIMITED') return false; if (p.is_government_company) return false; return !D.is_small_company(p,on); },
 caro_exempt(p,on){ if (fact(p,'entity_type') !== 'PRIVATE_LIMITED') return false; if (fact(p,'is_holding_or_subsidiary_of_public')) return false; return fact(p,'paid_up_plus_reserves') <= thOn('TH-CARO-PUCRES',on).value && fact(p,'max_bank_borrowings_curr_fy') <= thOn('TH-CARO-BORR',on).value && fact(p,'total_revenue_curr_fy') <= thOn('TH-CARO-REV',on).value; }
};
function ev(e,p,on){
 if (e.all){ let unk = null; for (const x of e.all){ try { if (!ev(x,p,on)) return false; } catch(u){ if (!(u instanceof Unknown)) throw u; unk = u; } } if (unk) throw unk; return true; }
 if (e.any){ let unk = null; for (const x of e.any){ try { if (ev(x,p,on)) return true; } catch(u){ if (!(u instanceof Unknown)) throw u; unk = u; } } if (unk) throw unk; return false; }
 if (e.not) return !ev(e.not,p,on);
 if (e.event) return (e.event === 'INCORPORATED' && p.incorporation_date) || (p.events || []).includes(e.event);
 if (e.derived) return D[e.derived](p,on);
 if (e.fact){ let a = fact(p,e.fact); for (const op of ['eq','ne','lt','lte','gt','gte']) if (op in e){ let t = e[op]; if (t && typeof t === 'object' && t.threshold) t = thOn(t.threshold,on).value; if (e.fact.endsWith('_date')){ a = pd(a); t = pd(t); } return {eq: a === t || +a === +t && a instanceof Date, ne: a !== t, lt: a < t, lte: a <= t, gt: a > t, gte: a >= t}[op]; } }
 throw new Error('bad expr');
}
function evaluate(o,p,on){
 for (const n of o.decision_tree){
  if ('else' in n) return {o, out: n.else, v: n.variant || ''};
  try { if (ev(n.if,p,on)) return {o, out: n.then, v: n.variant || n.reason || '', ref: n.ref}; }
  catch(u){ if (u instanceof Unknown) return {o, out: 'REVIEW_REQUIRED', v: 'Cannot decide: ' + u.message, missing: u.message}; throw u; }
 }
 return {o, out: 'NOT_TRIGGERED', v: ''};
}

/* ---------------- deadline engine (port of src/engine/deadlines.py – unchanged rules) ---------------- */
const DL = {};
function fyEndFor(d){ return new Date(d.getMonth() <= 2 ? d.getFullYear() : d.getFullYear()+1, 2, 31); }
function firstFyEnd(inc){ return new Date(inc.getFullYear()+1, 2, 31); }   // s.2(41) incl. proviso
function compute(id, anchors){
 const c = DL[id]; if (!c) return {rule_id:id, status:'ERROR'};
 const an = c[0].anchor; let trig = anchors[an] ? pd(anchors[an]) : null;
 if (an === 'first_fy_end' && !trig && anchors.incorporation_date) trig = firstFyEnd(pd(anchors.incorporation_date));
 if (!trig && !['CONTINUOUS','PRECONDITION'].includes(c[0].type)) return {rule_id:id, status:'NEEDS_INPUT', anchor:an, rule:c[c.length-1]};
 const r = trig ? c.find(v => pd(v.valid_from) <= trig && (!v.valid_to || trig <= pd(v.valid_to))) : c[c.length-1];
 if (!r) return {rule_id:id, status:'NO_VERSION', anchor:an};
 const out = {rule_id:id, rule:r, anchor:an, trigger: trig};
 if (r.type === 'MANUAL_REVIEW' || r.verification_status === 'Needs-Verification') return {...out, status:'REVIEW_REQUIRED'};
 if (r.type === 'CONTINUOUS' || r.type === 'PRECONDITION') return {...out, status:'NO_FIXED_DATE'};
 let due = null;
 if (r.type === 'EVENT_OFFSET' || r.type === 'FY_OFFSET'){
  due = 'days' in r.offset ? addD(trig, r.offset.days) : addM(trig, r.offset.months);
  if (id === 'DL-AGM' && anchors.previous_agm_date){ const cap = addM(pd(anchors.previous_agm_date), r.secondary_cap.months); if (cap < due){ due = cap; out.capped_by = '15 months from previous AGM'; } }
 } else if (r.type === 'FIXED_ANNUAL'){
  const fy = (trig.getMonth() === 2 && trig.getDate() === 31) ? trig : fyEndFor(trig);
  due = new Date(fy.getFullYear(), r.offset.month - 1, r.offset.day);
 } else if (r.type === 'RECURRING_GAP'){ due = r.offset ? addD(trig, r.offset.days) : null; }
 else if (r.type === 'HALF_YEARLY'){
  if (id === 'DL-MSME1') due = trig.getMonth() === 8 ? new Date(trig.getFullYear(), 9, 31) : new Date(trig.getFullYear(), 3, 30);
  else due = trig.getMonth() <= 5 ? new Date(trig.getFullYear(), 5, 30) : new Date(trig.getFullYear(), 11, 31);
 } else return {...out, status:'UNSUPPORTED'};
 out.status = 'COMPUTED'; out.due = due;
 out.relaxations = KB.amendments.filter(a => a.affects.includes(id) && a.temporary && (!a.applies_to_fy || anchors.fy_label === a.applies_to_fy));
 return out;
}

/* Sample data now comes from the seed service in seed.js (Settings → Sample Data Management). */

/* company answers → engine facts (never guesses: unanswered stays undefined → professional review) */
function facts(c){
 const inc = c.inc ? pd(c.inc) : null;
 const linked = c.subsidiary || c.holding;
 const ev = [...(c.events || [])];
 if (!c.inc) ev.push('INCORPORATION_PLANNED');
 if (c.inc && !firstAgmDone(c)) ev.push('FIRST_AGM');
 return {
  entity_type: c.type === 'other' ? 'OTHER' : 'PRIVATE_LIMITED', has_share_capital: true, is_opc: c.type === 'opc',
  is_holding_company: c.holding, is_subsidiary_company: c.subsidiary, is_section8: false, is_special_act_company: false, is_government_company: false,
  is_holding_or_subsidiary_of_public: linked === false ? false : linked ? c.parentPublic : undefined,
  is_dpiit_startup: c.dpiit, ro_address_in_spice: c.roInSpice, has_corporate_shareholder: c.corpShareholder, books_electronic: c.books,
  has_din: (c.directors || 0) > 0, director_count: c.directors, director_count_after_event: c.directors == null ? undefined : Math.max(0, c.directors - 1),
  has_resident_director: c.resident, first_fy_completed: inc ? TODAY > firstFyEnd(inc) : undefined,
  has_outstanding_loans_or_receipts: c.otherMoney, has_mse_dues_over_45_days: c.mseDues, public_borrowings: c.bankLoans,
  net_worth_prev_fy: c.netWorth, net_profit_prev_fy: c.netProfit, incorporation_date: c.inc || undefined,
  paid_up_capital: c.puc, turnover_prev_fy: c.turnoverPrev, paid_up_plus_reserves: c.puc == null || c.reserves == null ? undefined : c.puc + c.reserves,
  total_revenue_curr_fy: c.revenueCurr, max_bank_borrowings_prev_fy: c.bankLoans, max_bank_borrowings_curr_fy: c.bankLoans, events: ev
 };
}
const FACT_LABEL = {turnover_prev_fy:'last year\'s turnover', paid_up_capital:'paid-up capital', paid_up_plus_reserves:'share capital plus reserves', total_revenue_curr_fy:'this year\'s revenue',
 max_bank_borrowings_curr_fy:'bank loans', max_bank_borrowings_prev_fy:'bank loans', is_dpiit_startup:'start-up recognition', ro_address_in_spice:'how the office address was registered',
 has_corporate_shareholder:'who your shareholders are', is_holding_company:'whether you own another company', is_subsidiary_company:'whether another company owns you',
 is_holding_or_subsidiary_of_public:'whether a linked company is public', has_outstanding_loans_or_receipts:'money received other than share capital', has_mse_dues_over_45_days:'payments to small suppliers',
 books_electronic:'how you keep your books', has_resident_director:'whether a director lives in India', director_count:'number of directors', net_worth_prev_fy:'net worth', net_profit_prev_fy:'net profit',
 public_borrowings:'borrowings', incorporation_date:'incorporation date', first_fy_completed:'incorporation date', director_count_after_event:'number of directors'};
function friendlyReview(r){
 const m = (r.missing || r.v || '').match(/missing (\w+)/);
 if (m) return `Add ${FACT_LABEL[m[1]] || m[1].replaceAll('_',' ')} to your profile, or ask your CA/CS.`;
 if (/not verified/.test(r.v || '')) return 'Our legal team is still verifying this rule. Check with your CA/CS.';
 return 'This depends on details a professional should confirm.';
}

/* ---------------- activity builder ---------------- */
const doneMap = c => c.account ? (c.doneMap ||= {}) : (S.done[c.id] ||= {});   // account mode: server compliance records
const isDone = (c,k) => !!doneMap(c)[k];
const firstAgmDone = c => c.firstAgmDone || isDone(c, 'OB-ANN-002|first');
const fyLabel = fe => `${fe.getFullYear()-1}-${String(fe.getFullYear() % 100).padStart(2,'0')}`;
const latestMar31 = d => new Date(d.getMonth() > 2 || (d.getMonth() === 2 && d.getDate() === 31) ? d.getFullYear() : d.getFullYear()-1, 2, 31);

function annualCycles(c){
 const inc = pd(c.inc), ffe = firstFyEnd(inc), list = [];
 if (!firstAgmDone(c)) list.push({key:'first', fe: ffe, agm: compute('DL-AGM-FIRST', {incorporation_date: c.inc})});
 let fe = latestMar31(TODAY); if (fe <= ffe) fe = new Date(ffe.getFullYear()+1, 2, 31);
 if (list.length && fe <= ffe) fe = new Date(ffe.getFullYear()+1, 2, 31);
 for (let i = 0; i < 3; i++, fe = new Date(fe.getFullYear()+1, 2, 31)){
  const key = fyLabel(fe), prevKey = fyLabel(new Date(fe.getFullYear()-1, 2, 31));
  const prev = doneMap(c)[`OB-ANN-002|${prevKey}`] || doneMap(c)['OB-ANN-002|first'];
  list.push({key, fe, agm: compute('DL-AGM', {fy_end: iso(fe), previous_agm_date: prev})});
 }
 return list;  // tracking starts at the first FY or the current FY; earlier years are assumed filed
}
const agmAnchor = (c, cy) => { const d = doneMap(c)[`OB-ANN-002|${cy.key}`]; return d ? pd(d) : cy.agm.due; };

function schedule(c, o, r){
 const id = o.obligation_id, rules = o.deadline_rule_ids;
 const once = (calc) => ({kind:'dated', due: calc.due, key:`${id}|${calc.due ? iso(calc.due) : 'once'}`, calc});
 if (!c.inc) return o.category === 'Incorporation' ? {kind:'step', key:`${id}|once`} : {kind:'after', key:`${id}|after`};
 const cycles = ['OB-ANN-002','OB-ANN-003','OB-ANN-004','OB-ANN-005','OB-ANN-006','OB-ANN-007','OB-ANN-011'].includes(id) ? annualCycles(c) : null;
 if (cycles){
  const pool = id === 'OB-ANN-011' ? cycles.filter(x => x.key === 'first') : cycles;
  for (const cy of pool){
   const key = `${id}|${cy.key}`; if (isDone(c, key)) continue;
   if (cy.agm.status !== 'COMPUTED') return {kind:'review', key};
   let calc = cy.agm;
   if (id === 'OB-ANN-006') calc = compute('DL-AOC4', {agm_date: iso(agmAnchor(c, cy)), fy_label: fyLabel(cy.fe)});
   if (id === 'OB-ANN-007') calc = compute('DL-MGT7', {agm_date: iso(agmAnchor(c, cy)), fy_label: fyLabel(cy.fe)});
   if (id === 'OB-ANN-011') calc = compute('DL-ADT1', {auditor_appointment_meeting_date: iso(agmAnchor(c, cy))});
   if (['OB-ANN-006','OB-ANN-007','OB-ANN-011'].includes(id) && !isDone(c, `OB-ANN-002|${cy.key}`)) calc = {...calc, afterAgm: true};
   const before = ['OB-ANN-003','OB-ANN-004','OB-ANN-005'].includes(id);
   return {kind:'dated', due: calc.due, key, calc, cycle: cy.key === 'first' ? 'first financial year' : `FY ${cy.key}`, beforeAgm: before};
  }
  return {kind:'none', key:`${id}|none`};
 }
 if (id === 'OB-ANN-001'){
  if (r.out === 'APPLIES_MODIFIED'){
   let a = TODAY;
   for (let i = 0; i < 3; i++){ const calc = compute('DL-BM-SMALL', {calendar_half_year: iso(a)}); const key = `${id}|${iso(calc.due)}`; if (!isDone(c, key)) return {kind:'dated', due: calc.due, key, calc, cycle:'this half of the year'}; a = addD(calc.due, 1); }
  }
  const last = Object.entries(doneMap(c)).filter(([k]) => k.startsWith(id)).map(([,v]) => v).concat(c.lastBoardMeeting || []).sort().pop();
  const calc = compute('DL-BM-GAP', {previous_board_meeting_date: last});
  return calc.status === 'COMPUTED' ? {kind:'dated', due: calc.due, key:`${id}|${iso(calc.due)}`, calc} : {kind:'step', key:`${id}|next`, calc, needs:'Add the date of your last board meeting by marking one as done.'};
 }
 if (id === 'OB-ANN-012'){
  let fe = latestMar31(TODAY); const ffe = firstFyEnd(pd(c.inc)); if (fe < ffe) fe = ffe;
  for (let i = 0; i < 2; i++, fe = new Date(fe.getFullYear()+1, 2, 31)){ const calc = compute('DL-DPT3', {fy_end: iso(fe)}); const key = `${id}|${iso(calc.due)}`; if (!isDone(c, key)) return {kind:'dated', due: calc.due, key, calc}; }
 }
 if (id === 'OB-ANN-013'){
  const recent = TODAY.getMonth() >= 9 || TODAY.getMonth() < 3 ? new Date(TODAY.getMonth() < 3 ? TODAY.getFullYear()-1 : TODAY.getFullYear(), 8, 30) : new Date(TODAY.getFullYear(), 2, 31);
  let he = recent;
  for (let i = 0; i < 3; i++){ const calc = compute('DL-MSME1', {half_year_end: iso(he)}); const key = `${id}|${iso(calc.due)}`; if (!isDone(c, key)) return {kind:'dated', due: calc.due, key, calc}; he = he.getMonth() === 8 ? new Date(he.getFullYear()+1, 2, 31) : new Date(he.getFullYear(), 8, 30); }
 }
 const anchors = {incorporation_date: c.inc};
 let review = null, nofix = null, needs = null;
 for (const rid of rules){
  const calc = compute(rid, anchors);
  if (calc.status === 'COMPUTED') return once(calc);
  if (calc.status === 'REVIEW_REQUIRED') review ||= calc;
  else if (calc.status === 'NO_FIXED_DATE') nofix ||= calc;
  else if (calc.status === 'NEEDS_INPUT') needs ||= calc;
 }
 if (review) return {kind:'review', key:`${id}|review`, calc: review};
 if (o.category === 'Event-based' || (needs && o.trigger_condition && !nofix)) return {kind:'event', key:`${id}|event`, calc: needs || nofix};
 return {kind:'ongoing', key:`${id}|ongoing`, calc: nofix || needs};
}

function activities(c){
 const f = facts(c), acts = [];
 let small = null; if (c.account) small = c.small ?? null; else try { small = D.is_small_company(f, TODAY); } catch (e) {}
 for (const o of KB.obligations){
  // Account mode: applicability comes only from the server's rules engine. Local mode: Phase 1 port below.
  const r = c.account ? P2.result(c, o) : evaluate(o, f, TODAY);
  const copy = FOUNDER_COPY[o.obligation_id] || [o.obligation_name, o.plain_summary, ''];
  const a = {o, r, title: copy[0], why: copy[1], next: copy[2]};
  if (c.account){ const k = P2.kind(c, o, r); if (k){ Object.assign(a, k); acts.push(a); continue; } Object.assign(a, schedule(c, o, r)); acts.push(a); continue; }
  if (r.out === 'NOT_APPLICABLE' || r.out === 'NOT_TRIGGERED'){ if (!c.inc && o.product_status === 'In Scope' && r.out === 'NOT_TRIGGERED' && !['Event-based'].includes(o.category)) { Object.assign(a, {kind:'after', key:`${o.obligation_id}|after`}); acts.push(a); continue; } Object.assign(a, {kind:'na', key:`${o.obligation_id}|na`}); acts.push(a); continue; }
  if (r.out === 'OUT_OF_SCOPE'){ Object.assign(a, {kind:'oos', key:`${o.obligation_id}|oos`}); acts.push(a); continue; }
  if (r.out === 'REVIEW_REQUIRED' && c.inc){ Object.assign(a, {kind:'review', key:`${o.obligation_id}|review`, reviewText: friendlyReview(r)}); acts.push(a); continue; }
  Object.assign(a, schedule(c, o, r));
  if (r.out === 'REVIEW_REQUIRED' && !c.inc && o.category === 'Incorporation') a.kind = 'step';
  acts.push(a);
 }
 for (const a of acts){
  a.doneKey = isDone(c, a.key) ? a.key : c.account && isDone(c, a.o.obligation_id + '|once') && a.kind === 'dated' && !a.cycle ? a.o.obligation_id + '|once' : null;
  a.done = a.doneKey ? pd(doneMap(c)[a.doneKey]) : null;
  if (a.done) a.status = 'done';
  else if (a.kind === 'dated'){ const n = days(a.due); a.status = n < 0 ? (a.due < FY_START ? 'confirm' : 'over') : n <= 14 ? 'soon' : n <= 30 ? 'month' : 'later'; }
  else a.status = a.kind;
 }
 const doneList = Object.entries(doneMap(c)).map(([k, v]) => { const o = KB.obligations.find(x => x.obligation_id === k.split('|')[0]); return o ? {o, key:k, title:(FOUNDER_COPY[o.obligation_id] || [o.obligation_name])[0], done:pd(v), cycle:k.split('|')[1]} : null; }).filter(Boolean).sort((a, b) => b.done - a.done);
 return {acts, small, f, doneList};
}
/* Dates that fell before the current financial year are shown as "confirm this was done", not as fresh alarms:
   an established company signing up has usually completed them. Presentation only: the due date itself is unchanged. */
const FY_START = new Date(TODAY.getMonth() <= 2 ? TODAY.getFullYear() - 1 : TODAY.getFullYear(), 3, 1);
const ATTN = ['over','soon','month','event','step','confirm','info'];
const rank = a => ({over:0, soon:1, month:2, info:3, event:4, step:5, confirm:6, review:7, later:8}[a.status] ?? 9);

/* ---------------- UI helpers ---------------- */
const ICON = {bell:'M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0', upload:'M12 16V4M7 9l5-5 5 5M4 20h16', home:'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z', building:'M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16M15 9h4a1 1 0 0 1 1 1v11M8 8h3M8 12h3M8 16h3M2 21h20',
 users:'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20c0-3 3-5 6-5s6 2 6 5M16 11a3 3 0 1 0 0-6M21 20c0-2.5-2-4.3-4.5-4.8', list:'M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01',
 cal:'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3 10h18M8 3v4M16 3v4', check:'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12l3 3 5-6',
 file:'M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8zM14 3v5h5M9 13h6M9 17h6', tmpl:'M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM4 10h16M10 10v10',
 book:'M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 19a2 2 0 0 1 2-2h13', scale:'M12 3v18M5 7h14M5 7l-3 6a3 3 0 0 0 6 0zM19 7l-3 6a3 3 0 0 0 6 0zM8 21h8',
 alert:'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8v5M12 16h.01', clock:'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2', db:'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
 tree:'M12 3v6M6 15v-3h12v3M4 15h4v6H4zM16 15h4v6h-4zM10 3h4v4h-4z', shield:'M12 3l7 4v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V7z', link:'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
 plus:'M12 5v14M5 12h14', sun:'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4', moon:'M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z', monitor:'M3 5h18v11H3zM8 20h8M12 16v4', gavel:'M14 4l6 6M11 7l6 6M12.5 5.5l-6 6 3 3 6-6M8 13l-5 5 2 2 5-5M13 21h8', folder:'M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z', gear:'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 13a7.5 7.5 0 0 0 0-2l2-1.6-2-3.4-2.4 1a7.4 7.4 0 0 0-1.7-1L15 3.5h-4l-.4 2.5a7.4 7.4 0 0 0-1.7 1l-2.4-1-2 3.4 2 1.6a7.5 7.5 0 0 0 0 2l-2 1.6 2 3.4 2.4-1a7.4 7.4 0 0 0 1.7 1l.4 2.5h4l.4-2.5a7.4 7.4 0 0 0 1.7-1l2.4 1 2-3.4z', box:'M3 7l9-4 9 4-9 4zM3 7v10l9 4 9-4V7', meet:'M3 20h18M5 20v-6h14v6M8.5 10a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM15.5 10a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z'};
/* navigation icons (site/sidebar.js and the module nav lists): same 24px grid, 1.7 stroke, outline only */
Object.assign(ICON, {usersr:'M18 21a8 8 0 0 0-16 0M10 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM22 20c0-3.4-2-6.5-4-8a5 5 0 0 0-.5-8.3',
 workflow:'M3 4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM15 16a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-4a1 1 0 0 1-1-1zM6 9v3a3 3 0 0 0 3 3h6',
 fileplus:'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M12 11v6M9 14h6',
 cliplist:'M9 3h6v3H9zM15 4.5h2a2 2 0 0 1 2 2V19a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6.5a2 2 0 0 1 2-2h2M12 11h4M12 16h4M8 11h.01M8 16h.01',
 caldays:'M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM16 3v4M8 3v4M4 11h16M8 15h.01M12 15h.01M16 15h.01M8 18h.01M12 18h.01',
 history:'M3 12a9 9 0 1 0 2.6-6.4L3 8M3 3v5h5M12 7v5l3 2',
 briefcase:'M4 7h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1zM16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2M3 13h18',
 landmark:'M3 21h18M6 18v-7M10 18v-7M14 18v-7M18 18v-7M12 3l8 5H4z',
 files:'M15 2H9a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V7zM15 2v5h5M3 8v12a2 2 0 0 0 2 2h10',
 shieldck:'M12 21c-4-1.5-7-4.5-7-9V6l7-3 7 3v6c0 4.5-3 7.5-7 9zM9 12l2 2 4-4',
 sliders:'M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M2 14h4M10 8h4M18 16h4',
 review:'M9 3h6v3H9zM15 4.5h2a2 2 0 0 1 2 2V19a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6.5a2 2 0 0 1 2-2h2M9 14l2 2 4-4',
 menu:'M4 6h16M4 12h16M4 18h16', x:'M18 6L6 18M6 6l12 12', chev:'M9 6l6 6-6 6'});
const ic = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[n]}"/></svg>`;
function whenText(a){
 if (a.status === 'done') return `Done on ${fmt(a.done)}${CUR()?.sample ? ' (simulated)' : ''}.`;
 if (a.kind === 'dated' && a.due){ const n = days(a.due); return `By ${fmt(a.due)}${n < 0 ? `. This is overdue by ${-n} day${n === -1 ? '' : 's'}` : n === 0 ? ', which is today' : ` (${n} day${n === 1 ? '' : 's'} from now)`}.`; }
 return {event: 'Only when the event happens. A short time limit then applies, usually 15 to 30 days. The exact rule is in the legal details below.', step: 'Before you incorporate. The exact timing is in the legal details below.', ongoing: 'All the time. This is a standing responsibility, not a one-off task.',
  review: 'It depends on details we don\'t have yet. Your CA or CS can confirm.', info: 'We need a little more information before we can tell. See below.', cond: 'Only if the event described below happens. Nothing to do until then.', after: 'After your company is incorporated.', oos: 'Outside what we cover today. Ask a professional.',
  na: 'It does not apply to your company right now.'}[a.kind] || 'See the legal details below.';
}
function dueText(a){
 if (a.status === 'done') return `${CUR()?.sample ? 'Simulated · done' : 'Done'} ${fmtS(a.done)}`;
 if (a.kind === 'dated'){ const n = days(a.due); const pre = a.beforeAgm ? 'Before AGM · ' : a.calc?.afterAgm ? 'By ' : '';
  return n < 0 ? (a.status === 'confirm' ? `Confirm done · was due ${fmtS(a.due)}` : `Overdue · ${fmtS(a.due)}`) : n === 0 ? 'Due today' : n <= 14 ? `${pre}${fmtS(a.due)} · ${n} day${n === 1 ? '' : 's'}` : `${pre}${fmtS(a.due)}`; }
 return {event:'When it happens', step:'Next step', review:'Ask a professional', info:'Information needed', cond:'Only if it happens', ongoing:'Ongoing', after:'After incorporation', oos:'Professional help', na:'Not required'}[a.kind] || '';
}
const row = a => `<li class="row"><span class="dot ${esc(a.status)}"></span><div><div class="t">${esc(a.title)}</div><div class="s">${esc(['review','info','cond'].includes(a.kind) ? (a.reviewText || 'Check with your CA/CS') : a.why)}</div></div><span class="due ${esc(a.status)}">${esc(dueText(a))}</span><button class="btn sm" data-open="${esc(a.key)}">View details</button></li>`;
const listOf = (arr, empty) => arr.length ? `<ul class="list">${arr.map(row).join('')}</ul>` : `<p class="empty">${esc(empty)}</p>`;

/* ---------------- views: founder ---------------- */
const CUR = () => S.companies.find(c => c.id === S.current);
let A = null;  // activities for current company
const V = {};

V.home = () => {
 const c = CUR();
 if (!c && P2.on) return P2.homeEmpty();
 if (!c) return `<h1>Your Company, Legally on Track</h1><p class="lede">Understand your company's legal responsibilities and stay on top of important deadlines.</p><div class="card"><h2>Let's set up your company</h2><p class="mute">Answer a few simple questions. It takes about three minutes.</p><div style="display:flex;gap:10px;flex-wrap:wrap"><a class="btn pri" href="#setup">Get started</a><a class="btn" href="#settings">Explore with sample data</a></div></div>`;
 const {acts, small, doneList} = A;
 const attn = acts.filter(a => ATTN.includes(a.status)).sort((x, y) => rank(x) - rank(y) || (x.due || 0) - (y.due || 0));
 const up30 = acts.filter(a => a.kind === 'dated' && !a.done && days(a.due) >= 0 && days(a.due) <= 30);
 const dated = acts.filter(a => a.kind === 'dated' && !a.done && days(a.due) >= 0).sort((x, y) => x.due - y.due);
 const soon = dated.filter(a => days(a.due) <= 14), month = dated.filter(a => days(a.due) > 14 && days(a.due) <= 30), later = dated.filter(a => days(a.due) > 30);
 let budget = 5; const take = arr => { const t = arr.slice(0, Math.max(0, budget)); budget -= t.length; return t; };
 const gs = [['Due soon', take(soon)], ['Due this month', take(month)], ['Coming later', take(later)]].filter(g => g[1].length);
 const next = dated[0];
 return `<h1>Your Company, Legally on Track</h1><p class="lede">Understand your company's legal responsibilities and stay on top of important deadlines.</p>
  <div class="card profile"><div class="kv"><span>Company</span><b>${esc(c.name)}</b></div><div class="kv"><span>Type</span><b>${esc(TYPE[c.type])}</b></div>
  <div class="kv"><span>Incorporated</span><b>${c.inc ? esc(fmtS(pd(c.inc))) : 'Not yet'}</b></div><div class="kv"><span>Size category</span><b>${small == null ? 'Need more details' : small ? 'Small company' : 'Not a small company'}</b></div>
  <div class="kv"><span>Next deadline</span><b>${next ? esc(fmtS(next.due)) : 'None scheduled'}</b>${next ? `<span>${esc(next.title)}</span>` : ''}</div>
  <a class="btn sm" href="#company" style="margin-left:auto">View profile</a></div>
 <div class="sum">
  <a class="card stat t-or" href="#obligations"><span class="ic">${ic('alert')}</span><div><b>${attn.length}</b><span>${attn.length === 1 ? 'activity needs' : 'activities need'} your attention</span></div></a>
  <a class="card stat t-ne" href="#deadlines"><span class="ic">${ic('cal')}</span><div><b>${up30.length}</b><span>${up30.length === 1 ? 'deadline' : 'deadlines'} in the next 30 days</span></div></a>
  <a class="card stat t-gr" href="#completed"><span class="ic">${ic('check')}</span><div><b>${doneList.length}</b><span>completed</span></div></a>
 </div>
 <section class="sec card"><div class="sech"><h2>What needs your attention</h2><a class="sm" href="#obligations">See all obligations</a></div>
  ${listOf(attn.slice(0, 6), 'Nothing needs your attention right now. Nice work.')}
  ${attn.length > 6 ? `<p class="sm mute" style="margin-top:8px">+ ${attn.length - 6} more in <a href="#obligations">My obligations</a></p>` : ''}</section>
 <section class="sec card"><div class="sech"><h2>Upcoming</h2><a class="btn sm" href="#deadlines">View all activities</a></div>
  ${gs.length ? gs.map(([h, arr]) => `<div class="grp"><h3>${h}</h3>${listOf(arr, '')}</div>`).join('') : '<p class="empty">No dated deadlines ahead.</p>'}</section>
 <p class="note">Guidance is based on the Companies Act, 2013 as researched on 4 December 2026. It is awaiting review by a Company Secretary and is not legal advice. Your progress is saved in this browser only.</p>`;
};
const TYPE = {pvt:'Private Limited Company', opc:'One Person Company', other:'Other entity'};

V.obligations = () => {
 const {acts} = A;
 const g = (h, arr, empty, open = true) => arr.length || empty ? `<section class="sec card"><details ${open ? 'open' : ''}><summary><h2 style="display:inline">${h}</h2> <span class="pill">${arr.length}</span></summary>${listOf(arr, empty || '')}</details></section>` : '';
 const by = k => acts.filter(a => k.includes(a.status)).sort((x, y) => rank(x) - rank(y) || (x.due || 0) - (y.due || 0));
 return `<h1>My obligations</h1><p class="lede">Everything the law expects of ${esc(CUR().name)}, in plain language.</p>
 ${g('Needs your attention', by(ATTN), 'Nothing urgent.')}
 ${g('Scheduled later', by(['later']), '')}
 ${g('Ongoing responsibilities', by(['ongoing']), '', false)}
 ${g('Check with a professional', by(['review','oos']), '', false)}
 ${g('Only if something happens', by(['cond']), '', false)}
 ${g('After you incorporate', by(['after']), '', false)}
 ${g('Done', acts.filter(a => a.status === 'done'), '', false)}
 ${g('Not required for your company', by(['na']).filter(a => a.o.product_status === 'In Scope'), '', false)}`;
};
V.deadlines = () => {
 const dated = A.acts.filter(a => a.kind === 'dated' && !a.done).sort((x, y) => x.due - y.due);
 const over = dated.filter(a => a.status === 'over'), past = dated.filter(a => a.status === 'confirm'), soon = dated.filter(a => days(a.due) >= 0 && days(a.due) <= 14), month = dated.filter(a => days(a.due) > 14 && days(a.due) <= 30);
 const later = dated.filter(a => days(a.due) > 30); const byM = {};
 later.forEach(a => (byM[a.due.toLocaleDateString('en-IN', {month:'long', year:'numeric'})] ||= []).push(a));
 return `<h1>Upcoming deadlines</h1><p class="lede">Every dated activity, in order. Dates are worked out from your incorporation date and financial year.</p>
 <p class="sm mute legend"><span><span class="dot over"></span> High priority: overdue</span><span><span class="dot soon"></span> Medium: due within 30 days</span><span><span class="dot later"></span> Planned: later</span><span><span class="dot done"></span> Completed</span></p>
 ${over.length ? `<section class="sec card"><h2>Overdue</h2>${listOf(over)}</section>` : ''}
 ${past.length ? `<section class="sec card"><h2>Earlier steps to confirm</h2><p class="sm mute">These were due before the current financial year. Most established companies have already done them. Mark each as done, or ask a professional if it was missed.</p>${listOf(past)}</section>` : ''}
 <section class="sec card"><h2>Due soon</h2><p class="sm mute">Within 14 days</p>${listOf(soon, 'Nothing due in the next 14 days.')}</section>
 <section class="sec card"><h2>Due this month</h2><p class="sm mute">15 to 30 days away</p>${listOf(month, 'Nothing in this window.')}</section>
 <section class="sec card"><h2>Coming later</h2>${Object.entries(byM).map(([m, arr]) => `<div class="grp"><h3>${esc(m)}</h3>${listOf(arr)}</div>`).join('') || '<p class="empty">Nothing further scheduled.</p>'}</section>
 <p class="note">AGM-linked filings assume the AGM is held on its last permissible date. When you mark the AGM as done, later dates are recalculated from it. Weekend dates are not moved.</p>`;
};
V.completed = () => {
 const l = A.doneList;
 return `<h1>Completed activities</h1><p class="lede">What you've already taken care of.</p>${CUR().sample ? '<p class="sm mute">Demo company: these completions are simulated. No filing was made.</p>' : ''}<section class="card">${l.length ? `<ul class="list">${l.map(d => `<li class="row"><span class="dot done"></span><div><div class="t">${esc(d.title)}</div><div class="s">${esc(/^\d{4}-\d{2}-\d{2}$/.test(d.cycle) ? 'Deadline ' + fmtS(pd(d.cycle)) : /^\d{4}-\d{2}$/.test(d.cycle) ? 'FY ' + d.cycle : d.cycle === 'first' ? 'First financial year' : 'One-time')}</div></div><span class="due">${CUR().sample ? 'Simulated · done' : 'Done'} ${esc(fmtS(d.done))}</span><button class="btn sm ghost" data-undo="${esc(d.key)}">Undo</button></li>`).join('')}</ul>` : '<p class="empty">Nothing marked as done yet. Open any activity and choose "Mark as done".</p>'}</section>`;
};
V.company = () => {
 const c = CUR(), {small, f} = A;
 let why = '';
 try { const puc = thOn('TH-SMALL-PUC', TODAY), to = thOn('TH-SMALL-TO', TODAY);
  why = c.subsidiary || c.holding ? 'Holding and subsidiary companies are never small companies.' : `Small company limits today: paid-up capital up to ${inr(puc.value)} and turnover up to ${inr(to.value)} (in force since ${fmtS(pd(puc.valid_from))}).`; } catch (e) {}
 const yn = v => v == null ? 'Not answered' : v ? 'Yes' : 'No';
 const item = (k, v) => `<div class="kv"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;
 return `<h1>Company profile</h1><p class="lede">The answers we use to work out your obligations. Keep them up to date.</p>
 <div class="card"><div class="sech"><h2>${esc(c.name)}</h2><a class="btn" href="#setup">Edit answers</a></div>
 <div class="grid3">${item('Type', TYPE[c.type])}${item('Incorporated', c.inc ? fmt(pd(c.inc)) : 'Not yet')}${item('Financial year ends', '31 March')}
 ${item('Paid-up capital', inr(c.puc))}${item('Turnover, last year', inr(c.turnoverPrev))}${item('Revenue, this year', inr(c.revenueCurr))}
 ${item('Highest bank loans', inr(c.bankLoans))}${item('DPIIT-recognised start-up', yn(c.dpiit))}${item('Books kept in software', yn(c.books))}
 ${c.cin ? item('CIN', c.cin) : ''}${c.industry ? item('Industry', c.industry) : ''}${c.office ? item('Registered office', c.office) : ''}${c.employees != null ? item('Employees', String(c.employees)) : ''}${c.shareholdersCount != null ? item('Shareholders', String(c.shareholdersCount)) : ''}</div>${c.sample ? `<p class="sm mute" style="margin:12px 0 0">${esc(SEED.NOTE)}</p>` : ''}</div>
 <div class="card sec"><h2>${small == null ? 'Size category needs more details' : small ? 'You are a small company' : 'You are not a small company'}</h2><p class="mute">${esc(why)}</p>
 <p>${small ? 'Small companies get lighter rules: fewer board meetings, a shorter annual return and a shorter directors\' report.' : small === false ? 'Your company follows the standard rules for board meetings, annual returns and share records.' : 'Add your paid-up capital and last year\'s turnover to find out.'}</p></div>
 ${c.inc ? `<p class="note">Annual filings are tracked from your ${firstAgmDone(c) ? `current financial year (FY ${esc(fyLabel(latestMar31(TODAY)))})` : 'first financial year'}. Earlier years are assumed to be filed.</p>` : ''}`;
};
V.people = () => {
 const c = CUR(); const ids = ['OB-INC-003','OB-ANN-008','OB-ANN-009','OB-ANN-010','OB-GOV-001','OB-POST-006','OB-POST-007','OB-POST-005','OB-POST-010','OB-POST-004'];
 const rel = A.acts.filter(a => ids.includes(a.o.obligation_id) && !['na'].includes(a.kind));
 const ok = (b, t, f) => `<li class="row" style="grid-template-columns:auto minmax(0,1fr)"><span class="dot ${b === true ? 'done' : b === false ? 'over' : 'review'}"></span><div>${esc(b === true ? t : b === false ? f : 'Not answered: ' + t.toLowerCase())}</div></li>`;
 return `<h1>Directors &amp; shareholders</h1><p class="lede">Who runs the company, who owns it, and what each of them must do.</p>
 <div class="grid2"><section class="card"><h2>Board of directors</h2><p class="mute">${c.directors == null ? 'Number of directors not provided.' : `${c.directors} director${c.directors === 1 ? '' : 's'}`}</p><ul class="list">
  ${ok(c.directors == null ? null : c.directors >= 2, 'At least two directors', 'Fewer than two directors: appoint another one now')}
  ${ok(c.resident, 'At least one director lives in India', 'No director lives in India for 182+ days a year')}
  ${ok(c.directors == null ? null : c.directors <= 15, 'Within the 15-director limit', 'More than 15 directors needs a special resolution')}</ul></section>
 <section class="card"><h2>Shareholders</h2><p class="mute">${c.corpShareholder ? 'Includes a company or fund as a shareholder.' : c.corpShareholder === false ? 'Founders and individual investors only.' : 'Shareholder mix not provided.'}</p><ul class="list">
  ${ok(c.subsidiary === undefined ? null : !c.subsidiary, 'Not owned by another company', 'Owned by another company (subsidiary)')}
  ${ok(c.type === 'other' ? false : true, 'Private company limits apply (up to 200 shareholders)', 'Entity type outside current scope')}</ul></section></div>
 ${(() => { const ds = mine('directors'), sh = mine('shareholders'); if (!ds.length && !sh.length) return ''; const tot = sh.reduce((n, s) => n + s.shares, 0);
  return `<section class="sec card"><h2>Directors</h2><div class="scroll">${registerTable('directors')}</div></section>
  <section class="sec card"><h2>Shareholders and ownership</h2><div class="own" role="img" aria-label="Ownership split">${sh.map((s, i) => `<i style="width:${100 * s.shares / tot}%" class="s${i % 4}" title="${esc(s.name)}"></i>`).join('')}</div>
  <div class="ownl">${sh.map((s, i) => `<span><i class="s${i % 4}"></i>${esc(s.name)} · ${(100 * s.shares / tot).toFixed(0)}%</span>`).join('')}</div><div class="scroll">${registerTable('members')}</div>${simNote()}</section>`; })()}
 <section class="sec card"><h2>What directors and shareholders need to do</h2>${listOf(rel.sort((x, y) => rank(x) - rank(y)), 'Nothing here yet.')}</section>`;
};
V.documents = () => {
 const live = A.acts.filter(a => !['na','oos','after'].includes(a.kind) && a.status !== 'done');
 const docs = {}; live.forEach(a => a.o.required_documents.forEach(d => (docs[d] ||= []).push(a)));
 const urgent = Object.entries(docs).filter(([, as]) => as.some(a => ATTN.includes(a.status)));
 const rest = Object.entries(docs).filter(([, as]) => !as.some(a => ATTN.includes(a.status)));
 const li = ([d, as]) => `<li class="row" style="grid-template-columns:auto minmax(0,1fr)"><span class="dot ${as.some(a => ATTN.includes(a.status)) ? 'soon' : ''}"></span><div><div class="t">${esc(d)}</div><div class="s">For: ${as.map(a => `<a href="#" data-open="${esc(a.key)}">${esc(a.title)}</a>`).join(', ')}</div></div></li>`;
 return `<h1>Required documents</h1><p class="lede">The paperwork your open activities need. Gather it early.</p>
 <section class="card"><h2>Needed soon</h2>${urgent.length ? `<ul class="list">${urgent.map(li).join('')}</ul>` : '<p class="empty">No documents needed for urgent items.</p>'}</section>
 <section class="sec card"><details><summary><h2 style="display:inline">Everything else</h2> <span class="pill">${rest.length}</span></summary><ul class="list">${rest.map(li).join('')}</ul></details></section>`;
};
/* ---------------- company records: meetings, documents (sample data or, later, user-created) ---------------- */
const mine = k => (S[k] || []).filter(r => r.companyId === S.current);
const dirName = id => (S.directors.find(d => d.id === id) || {}).name || 'Unknown director';
const obLinks = ids => (ids || []).map(id => { const o = KB.obligations.find(x => x.obligation_id === id); if (!o) return '';
 return `<button class="chip ref" data-ob="${esc(id)}" title="Open the legal obligation">${esc(o.sections.slice(0, 2).map(x => 's.' + x).join(', ') || o.rules[0] || '')} · ${esc((FOUNDER_COPY[id] || [o.obligation_name])[0])}</button>`; }).join('');
const simNote = () => CUR()?.sample ? `<p class="sm mute">${esc(SEED.NOTE)}</p>` : '';
V.governance = () => {
 const ms = mine('meetings').sort((a, b) => b.date.localeCompare(a.date));
 const up = ms.filter(m => m.status !== 'Held').reverse(), held = ms.filter(m => m.status === 'Held');
 const card = m => `<section class="sec card"><details ${m.status !== 'Held' ? 'open' : ''}><summary><span class="pill ${m.status === 'Held' ? 'gr' : 'or'}">${esc(m.status)}</span> <h2 style="display:inline">${esc(m.title)}</h2> <span class="mute">· ${esc(fmt(pd(m.date)))}</span></summary>
  <div class="grid3" style="margin-top:12px"><div class="kv"><span>Type</span><b>${esc(m.type)}</b></div><div class="kv"><span>Chair</span><b>${esc(dirName(m.chair))}</b></div><div class="kv"><span>Attended</span><b>${esc(m.attendees.map(dirName).join(', '))}</b></div>
  <div class="kv"><span>Venue</span><b>${esc(m.venue)}</b></div><div class="kv"><span>Minutes signed</span><b>${m.minutesSigned ? esc(fmtS(pd(m.minutesSigned))) : 'Not yet'}</b></div></div>
  <h3>Agenda</h3><ol class="agenda">${m.agenda.map(a => `<li>${esc(a)}</li>`).join('')}</ol>
  ${m.resolutions.length ? `<h3>Resolutions</h3><ul class="list">${m.resolutions.map(r => `<li class="row" style="grid-template-columns:7.5em minmax(0,1fr)"><b>${esc(r.no)}</b><div><div>${esc(r.text)}</div>${r.obligationIds.length ? `<div class="chips" style="margin-top:6px">${obLinks(r.obligationIds)}</div>` : ''}</div></li>`).join('')}</ul>` : ''}
  ${m.minutes ? `<h3>Minutes</h3><p>${esc(m.minutes)}</p>` : '<p class="mute">Minutes are written after the meeting, within 30 days.</p>'}
  <h3>Legal basis</h3><div class="chips">${obLinks(m.obligationIds)}</div></details></section>`;
 return `<h1>Meetings &amp; resolutions</h1><p class="lede">Board meetings, what was decided and the minutes that record it.</p>
 ${ms.length ? simNote() + (up.length ? `<h2 class="sec">Coming up</h2>${up.map(card).join('')}` : '') + `<h2 class="sec">Held</h2>${held.map(card).join('') || '<p class="empty">No meetings held yet.</p>'}`
  : `<div class="card"><h2>No meetings recorded yet</h2><p class="mute">Recording your own board meetings is coming in the next phase. To see how it will work, <a href="#settings">load the sample data</a>. Meanwhile, <a href="#obligations">My obligations</a> shows when meetings are due.</p></div>`}`;
};
const CATS = ['Incorporation documents', 'Board meeting records', 'Auditor appointment records', 'Statutory registers'];
V.records = () => {
 const ds = mine('documents');
 return `<h1>Company documents</h1><p class="lede">Your company's key records, each linked to the legal requirement behind it.</p>
 ${ds.length ? simNote() + CATS.map(cat => { const l = ds.filter(d => d.category === cat).sort((a, b) => a.date.localeCompare(b.date)); return l.length ? `<section class="sec card"><h2>${esc(cat)}</h2><ul class="list">${l.map(d => `<li class="row"><span class="dot done"></span><div><div class="t">${esc(d.title)}</div><div class="chips" style="margin-top:6px">${obLinks(d.obligationIds)}</div></div><span class="due">${esc(fmtS(pd(d.date)))}</span><button class="btn sm" data-doc="${esc(d.id)}">Open</button></li>`).join('')}</ul></section>` : ''; }).join('')
  : `<div class="card"><h2>No documents stored yet</h2><p class="mute">Document storage is coming in the next phase. <a href="#documents">Required documents</a> lists what each activity needs, and you can <a href="#settings">load the sample data</a> to preview this page.</p></div>`}`;
};
function registerTable(kind){
 if (kind === 'members'){ const sh = mine('shareholders'), tot = sh.reduce((n, s) => n + s.shares, 0);
  return `<table><thead><tr><th>Folio</th><th>Member</th><th>Class</th><th>Shares</th><th>Holding</th><th>Certificate</th><th>Member since</th></tr></thead><tbody>${sh.map(s => `<tr><td>${esc(s.folio)}</td><td>${esc(s.name)}</td><td>${esc(s.shareClass)} (₹${s.faceValue})</td><td>${s.shares.toLocaleString('en-IN')}</td><td>${(100 * s.shares / tot).toFixed(0)}%</td><td>${esc(s.certificate)}</td><td>${esc(fmtS(pd(s.since)))}</td></tr>`).join('')}</tbody></table>`; }
 return `<table><thead><tr><th>Name</th><th>DIN</th><th>Designation</th><th>Appointed</th><th>Shares held</th></tr></thead><tbody>${mine('directors').map(d => `<tr><td>${esc(d.name)}</td><td>${esc(d.din)}</td><td>${esc(d.designation)}</td><td>${esc(fmtS(pd(d.appointed)))}</td><td>${(mine('shareholders').find(s => s.directorId === d.id)?.shares || 0).toLocaleString('en-IN')}</td></tr>`).join('')}</tbody></table>`;
}
function openDoc(id){
 const d = S.documents.find(x => x.id === id); if (!d) return;
 const m = d.meetingId && S.meetings.find(x => x.id === d.meetingId);
 const res = d.resolution && m?.resolutions.find(r => r.no === d.resolution);
 const body = d.register ? registerTable(d.register) : res ? `<p><b>${esc(res.no)}</b> (passed at the ${esc(m.title.toLowerCase())}, ${esc(fmt(pd(m.date)))})</p><p>${esc(res.text)}</p>`
  : m && !d.body ? (m.minutes ? `<p>${esc(m.minutes)}</p><h3>Resolutions</h3><ul>${m.resolutions.map(r => `<li><b>${esc(r.no)}</b> ${esc(r.text)}</li>`).join('')}</ul>` : `<ol class="agenda">${m.agenda.map(a => `<li>${esc(a)}</li>`).join('')}</ol>`)
  : `<p>${esc(d.body || '')}</p>`;
 $('#dlg').innerHTML = `<div class="dh"><div><span class="pill">${esc(d.category)}</span><h2 id="dlgt" style="margin-top:8px">${esc(d.title)}</h2><p class="mute" style="margin:0">${esc(fmt(pd(d.date)))}${m ? ` · <a href="#governance" data-close>${esc(m.title)}</a>` : ''}</p></div><button class="btn sm ghost" data-close>Close</button></div>
 <div class="db">${d.sample ? `<div class="flag">${esc(SEED.NOTE)}</div>` : ''}<div class="scroll">${body}</div>
 <h3>Why this record exists</h3><div class="chips">${obLinks(d.obligationIds)}</div></div>`;
 $('#dlg').showModal();
}

/* ---------------- settings ---------------- */
V.settings = () => {
 const st = SEED.status(), c = st.counts;
 return `<h1>Settings</h1><p class="lede">Workspace options.</p>
 <section class="card"><div class="sech"><h2>Sample Data Management</h2>${st.loaded ? '<span class="pill or">Loaded</span>' : '<span class="pill">Not loaded</span>'}</div>
  <p class="mute">Populate your workspace with realistic sample company information, compliance activities and documents to explore the application.</p>
  ${st.loaded ? `<p class="sm">Nexora Technologies Private Limited (fictional) was loaded ${esc(fmt(new Date(st.meta?.loadedAt || Date.now())))}: ${c.directors} directors, ${c.shareholders} shareholders, ${c.meetings} meetings, ${c.documents} documents and ${c.completions} simulated completions. Deadlines and applicability come from the same legal rules as your own companies.</p>`
   : `<p class="sm">Adds one fictional company, Nexora Technologies Private Limited (incorporated 15 June 2026, Bengaluru), with directors, shareholders, board meetings, documents and simulated completions. Your own companies are not changed.</p>`}
  <div style="display:flex;gap:10px;flex-wrap:wrap"><button class="btn pri" data-sample="load" ${st.loaded ? 'disabled title="Sample data is already loaded"' : ''}>Load Sample Data</button><button class="btn" data-sample="remove" ${st.loaded || st.partial ? '' : 'disabled title="No sample data to remove"'}>Remove Sample Data</button></div>
  <p class="sm mute" style="margin-top:12px">Sample records are tagged as sample data and kept apart from your own records. Removing them deletes only those records. All names and identifiers are fictional, and no MCA filing confirmations are created.</p></section>
 <section class="sec card"><div class="sech"><h2>Appearance</h2></div><p class="mute">Choose light or dark, or follow your device setting.</p><span class="seg" role="group" aria-label="Theme">${themeSeg(true)}</span></section>
 <p class="note">Your data is stored in this browser only.</p>`;
};
function confirmSample(kind){
 if (P2.on) return P2.confirmSample(kind);
 const load = kind === 'load';
 $('#dlg').innerHTML = `<div class="dh"><div><h2 id="dlgt">${load ? 'Load sample data?' : 'Remove sample data?'}</h2></div><button class="btn sm ghost" data-close>Close</button></div>
 <div class="db"><p>${load ? 'This adds a fictional company, Nexora Technologies Private Limited, with directors, shareholders, meetings, documents and simulated compliance progress. Your own companies and progress are not changed. If sample data is already loaded, nothing is added.'
  : 'This deletes only the fictional sample records: the Nexora company, its directors, shareholders, meetings, documents and simulated progress. Your own companies and progress are kept.'}</p>
 <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px"><button class="btn ghost" data-close>Cancel</button><button class="btn pri" data-sample-go="${load ? 'load' : 'remove'}">${load ? 'Load Sample Data' : 'Remove Sample Data'}</button></div></div>`;
 $('#dlg').showModal();
}
function runSample(kind){
 const res = kind === 'load' ? SEED.load() : SEED.remove();
 $('#dlg').close();
 toast(res.message, res.ok ? (res.changed ? 'ok' : '') : 'err');
 if (res.ok && res.changed && kind === 'load') location.hash = 'home';
 render();
}
let toastT;
function toast(msg, kind){ const t = $('#toast'); t.textContent = msg; t.className = 'show ' + (kind || ''); clearTimeout(toastT); toastT = setTimeout(() => t.className = '', 4500); }
V.templates = () => `<h1>Templates</h1><p class="lede">Ready-to-use drafts for board resolutions, notices and registers.</p>
 <div class="card"><h2>Coming in the next phase</h2><p class="mute">Phase 1 built and verified the legal rules. Templates will be drafted on top of these and reviewed by a Company Secretary before release. Until then, use <a href="#documents">Required documents</a> to see what each activity needs.</p></div>`;
V.learn = () => `<h1>Understand company law</h1><p class="lede">The handful of ideas that make everything else make sense.</p>
 <div class="grid2">${LEARN.map(([t, b]) => `<div class="card"><h3>${esc(t)}</h3><p class="mute" style="margin:0">${esc(b)}</p></div>`).join('')}</div>
 <section class="sec card"><details><summary><h2 style="display:inline">MCA forms explained</h2></summary><ul class="list">${KB.forms.filter(f => f.status === 'Current').map(f => `<li class="row" style="grid-template-columns:8em minmax(0,1fr)"><b>${esc(f.form_code)}</b><div><div>${esc(f.purpose)}</div><div class="s">${esc(f.form_name)}</div></div></li>`).join('')}</ul></details></section>`;
V.requirements = () => {
 const cats = ['Incorporation','Post-Incorporation','Annual','Governance','Event-based'];
 const nice = {Incorporation:'Starting the company','Post-Incorporation':'First months after incorporation',Annual:'Every year',Governance:'Always, day to day','Event-based':'When something changes'};
 return `<h1>Legal requirements</h1><p class="lede">Every requirement we cover, grouped by when it applies. Open one for the plain-English version and the legal details.</p>
 ${cats.map(k => `<section class="sec card"><details ${k === 'Annual' ? 'open' : ''}><summary><h2 style="display:inline">${nice[k]}</h2> <span class="pill">${KB.obligations.filter(o => o.category === k).length}</span></summary><ul class="list">${KB.obligations.filter(o => o.category === k).map(o => `<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div><div class="t">${esc((FOUNDER_COPY[o.obligation_id] || [o.obligation_name])[0])}</div><div class="s">${esc((FOUNDER_COPY[o.obligation_id] || [, o.plain_summary])[1])}</div></div><button class="btn sm" data-ob="${esc(o.obligation_id)}">View details</button></li>`).join('')}</ul></details></section>`).join('')}
 <section class="sec card"><h2>Not covered yet</h2><p class="mute">For these, get help from a Company Secretary or lawyer.</p><ul>${KB.obligations.filter(o => o.product_status !== 'In Scope').map(o => `<li>${esc(o.obligation_name)}</li>`).join('')}</ul></section>`;
};

/* ---------------- detail dialog (Level 1 founder view, Level 2 legal details) ---------------- */
function openDetail(a){
 const o = a.o, src = Object.fromEntries(KB.sources.map(s => [s.source_id, s])), pen = Object.fromEntries(KB.penalties.map(p => [p.penalty_id, p]));
 const rules = Object.fromEntries((KB.rules || []).map(r => [r.rule_id, r]));
 const calc = a.calc;
 const calcText = calc?.status === 'COMPUTED' ? `${calc.rule.display_text}. Calculation: ${calc.anchor.replaceAll('_',' ')} ${fmtS(calc.trigger)} + ${calc.rule.offset ? Object.entries(calc.rule.offset).map(([k, v]) => `${v} ${k}`).join(' ') : ''} = ${fmtS(calc.due)}${calc.capped_by ? ` (capped: ${calc.capped_by})` : ''}. Rule ${calc.rule_id} v${calc.rule.version}, valid from ${calc.rule.valid_from}.`
  : o.deadline_rule_ids.map(id => (DL[id] || []).map(d => `${d.display_text} [${id} v${d.version}, ${d.verification_status}]`).join('; ')).join(' · ') || o.deadline;
 const relax = calc?.relaxations?.length ? calc.relaxations.map(r => `<div class="flag">${esc(r.title)} (${esc(r.instrument)}). The statutory date above does not change.</div>`).join('') : '';
 const st = {done:['gr', CUR()?.sample ? 'Done (simulated)' : 'Done'], over:['red','Overdue'], soon:['or','Due soon'], month:['or','Due this month'], later:['','Scheduled'], event:['or','When it happens'], step:['or','Next step'], review:['or','Ask a professional'], info:['or','Information needed'], cond:['','Conditional'], ongoing:['','Ongoing'], oos:['red','Outside current scope'], after:['','After incorporation'], na:['','Not required for you']}[a.status] || ['', ''];
 const canDone = a.key && !['na','oos','ongoing','after','info','cond'].includes(a.kind) && CUR() && !a.preview;
 const tree = o.decision_tree.map(n => 'else' in n ? `ELSE → ${n.else}${n.variant ? '  [' + n.variant + ']' : ''}` : `IF ${exprT(n.if)}\n   THEN ${n.then}${(n.variant || n.reason) ? '  [' + (n.variant || n.reason) + ']' : ''}`).join('\n');
 $('#dlg').innerHTML = `<div class="dh"><div><span class="pill ${st[0]}">${esc(st[1])}</span><h2 id="dlgt" style="margin-top:8px">${esc(a.title)}</h2>${a.kind === 'dated' && a.due ? `<p class="mute" style="margin:0">${a.done ? 'Was due' : 'Due'} ${esc(fmt(a.due))}${a.cycle ? ` · ${esc(a.cycle)}` : ''}${a.calc?.afterAgm ? ' · if your AGM is on its last permissible date' : ''}</p>` : ''}</div><button class="btn sm ghost" data-close aria-label="Close">Close</button></div>
 <div class="db">
  <div class="qa"><b>What needs to be done?</b>${esc(o.plain_summary)}</div>
  <div class="qa"><b>Why is this necessary?</b>${esc(a.why)}</div>
  <div class="qa"><b>When should it be completed?</b>${esc(whenText(a))}</div>
  ${P2.on ? P2.detailExtra(a) : ''}<div class="qa"><b>What should you do next?</b>${esc(['review','info'].includes(a.kind) ? (a.reviewText || 'Speak to your CA or CS.') + ' ' + a.next : a.kind === 'oos' ? 'This is outside what we cover today. Professional legal or Company Secretary help is recommended.' : a.next)}</div>
  ${o.required_documents.length ? `<div class="qa"><b>What you'll need</b><ul style="margin:4px 0 0;padding-left:18px">${o.required_documents.slice(0, 5).map(d => `<li>${esc(d)}</li>`).join('')}</ul></div>` : ''}
  <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:16px">${canDone ? (a.done ? `<button class="btn" data-undo="${esc(a.doneKey || a.key)}">Mark as not done</button>` : `<button class="btn pri" data-done="${esc(a.key)}">${ic('check')} Mark as done</button>`) : ''}</div>
  <details class="legal"><summary>View legal details</summary>
   <div class="lg">
    <div><b>Companies Act section</b>${esc(o.sections.map(s => s === '–' ? s : 's.' + s).join(', '))}</div>
    <div><b>Rules</b>${esc(o.rules.map(r => rules[r] ? `${rules[r].rules_name}, Rule ${rules[r].rule_no}` : r).join('; ') || '–')}</div>
    <div><b>MCA form</b>${esc(o.mca_forms.join(', ') || 'No e-form')}</div>
    <div><b>Who is responsible</b>${esc(o.responsible_person)}</div>
    <div style="grid-column:1/-1"><b>Deadline calculation</b>${esc(calcText)}</div>
    <div><b>Applies to</b>${esc(o.applicability)}</div>
    <div><b>Result for your company</b>${a.r.p2 ? esc(a.r.p2.status_label) + ': ' + esc(a.r.p2.reason) : esc(a.r.out.replaceAll('_',' ').toLowerCase()) + (a.r.v ? ': ' + esc(a.r.v) : '')}</div>
    <div><b>Threshold / exemption</b>${esc(o.threshold)}</div>
    <div><b>If it is missed</b>${esc(o.consequence)}</div>
    <div style="grid-column:1/-1"><b>Legal sources</b>${o.source_ids.map(id => src[id] ? `<a href="${esc(src[id].url)}" rel="noopener">${esc(src[id].title)}</a> <span class="mute">(${esc(src[id].reference)})</span>` : esc(id)).join('<br>') || '–'}</div>
    <div style="grid-column:1/-1"><b>Review status</b>Research: ${esc(o.research_status)} (confidence ${esc(o.confidence)}). Professional review: <b style="display:inline">${esc(o.legal_review_status)}</b>. Research verification is not legal approval.</div>
   </div>
   ${relax}${o.penalty_ids.filter(p => pen[p]?.quantum_status === 'Needs-Verification').map(p => `<div class="flag">Penalty amount under s.${esc(pen[p].section_ref)} is still being verified.</div>`).join('')}
   ${o.review_flags.map(f => `<div class="flag">${esc(f)}</div>`).join('')}
   ${o.good_practice_notes ? `<div class="flag" style="border-color:var(--mute)">Good practice (not a legal requirement): ${esc(o.good_practice_notes)}</div>` : ''}
   ${S.admin ? `<details><summary class="sm">Decision tree (advanced)</summary><pre>${esc(tree)}</pre></details>` : ''}
  </details></div>`;
 const d = $('#dlg'); if (!d.open) d.showModal();
}
const exprT = e => e.all ? '(' + e.all.map(exprT).join(' AND ') + ')' : e.any ? '(' + e.any.map(exprT).join(' OR ') + ')' : e.not ? 'NOT ' + exprT(e.not) : e.event ? 'event ' + e.event : e.derived ? e.derived.replaceAll('_',' ') : e.fact ? `${e.fact} ${['eq','ne','lt','lte','gt','gte'].filter(k => k in e).map(k => ({eq:'=',ne:'≠',lt:'<',lte:'≤',gt:'>',gte:'≥'})[k] + ' ' + (e[k] && e[k].threshold ? e[k].threshold : JSON.stringify(e[k])))[0]}` : JSON.stringify(e);

/* ---------------- onboarding wizard ---------------- */
let W = null;
const yn3 = (name, v, labels = ['Yes','No','Not sure']) => `<div class="opts">${[[true, labels[0]], [false, labels[1]], [null, labels[2]]].map(([val, l]) => `<label class="opt"><input type="radio" name="${name}" value="${val}" ${v === val || (v === undefined && val === null && W.touched?.[name]) ? 'checked' : ''}><span>${l}</span></label>`).join('')}</div>`;
const money = (id, label, help, chips) => `<label class="fld" for="${id}"><span>${label}</span><input type="number" id="${id}" min="0" inputmode="numeric" placeholder="Amount in ₹" value="${W.d[id] ?? ''}"><small id="${id}_h">${W.d[id] != null ? inr(W.d[id]) : esc(help)}</small><div class="chips">${chips.map(([l, v]) => `<button type="button" class="chip" data-set="${id}" data-v="${v}">${esc(l)}</button>`).join('')}</div></label>`;
const STEPS = [
 {t:'What type of company do you run?', h:'Different company types follow different rules.', r:() => `<div class="opts">${[['pvt','Private Limited Company','The usual choice for start-ups. Two or more founders.'],['opc','One Person Company','A single founder. Our coverage is limited, so confirm with a CS.'],['other','Something else','LLP, public company, Section 8 company and others are outside our current scope.']].map(([v, l, s]) => `<label class="opt"><input type="radio" name="type" value="${v}" ${W.d.type === v ? 'checked' : ''}><span>${l}<small>${s}</small></span></label>`).join('')}</div>`,
  read: () => { const v = document.querySelector('[name=type]:checked')?.value; if (!v) return 'Choose one option to continue.'; W.d.type = v; }, noSkip:true},
 {t:'Tell us about your company', h:'Your incorporation date drives most deadlines. You can find it on your Certificate of Incorporation.', r:() => `<label class="fld" for="w_name"><span>Company name</span><input type="text" id="w_name" value="${esc(W.d.name || '')}" placeholder="e.g. Acme Labs Pvt Ltd"></label>
  <label class="fld" for="w_inc"><span>Date of incorporation</span><input type="date" id="w_inc" value="${esc(W.d.inc || '')}" max="${iso(TODAY)}"><small>Not incorporated yet? Leave this blank and we'll show you how to get started.</small></label>
  <div class="fld"><span>Did you give your office address in the incorporation form?</span>${yn3('roInSpice', W.d.roInSpice)}<small>Most founders using SPICe+ did. If not, a separate filing is needed.</small></div>`,
  read: () => { W.d.name = $('#w_name').value.trim() || 'My company'; W.d.inc = $('#w_inc').value || null; W.d.roInSpice = radio('roInSpice'); }, noSkip:true},
 {t:'How many directors does your company have?', h:'Directors run the company. A private company needs at least two.', r:() => `<label class="fld" for="w_dir"><span>Number of directors</span><input type="number" id="w_dir" min="0" max="50" value="${W.d.directors ?? ''}"></label>
  <div class="fld"><span>Does at least one director live in India for 182 days or more a year?</span>${yn3('resident', W.d.resident)}</div>`,
  read: () => { const v = $('#w_dir').value; W.d.directors = v === '' ? undefined : +v; W.d.resident = radio('resident'); }},
 {t:'Does your company have any external investors?', h:'Founders only? Answer "No, only individuals". If you have investors, tell us what kind: companies and funds bring extra record-keeping about who ultimately controls them.', r:() => `<div class="fld"><span>Is any shareholder or investor a company, fund or other entity (not a person)?</span>${yn3('corpShareholder', W.d.corpShareholder, ['Yes, a company or fund','No, only individuals','Not sure'])}</div>
  <div class="fld"><span>Does another company own more than half of yours?</span>${yn3('subsidiary', W.d.subsidiary)}</div>
  <div class="fld"><span>Does your company own more than half of another company?</span>${yn3('holding', W.d.holding)}</div>
  <label class="opt"><input type="checkbox" id="w_foreign" ${W.d.events?.includes('FOREIGN_INVESTMENT') ? 'checked' : ''}><span>We have received money from a foreign investor<small>Foreign investment reporting is handled outside company law. We'll point you to a professional.</small></span></label>`,
  read: () => { W.d.corpShareholder = radio('corpShareholder'); W.d.subsidiary = radio('subsidiary'); W.d.holding = radio('holding'); setEv('FOREIGN_INVESTMENT', $('#w_foreign').checked); }},
 {t:'What size is the company?', h:'These figures decide whether you count as a "small company", which means lighter rules. Rough figures are fine. Skip anything you don\'t know.', r:() => money('puc', 'Paid-up share capital', 'The total value of shares issued, from your share certificates.', [['₹1 lakh', 100000], ['₹10 lakh', 1000000], ['₹1 crore', 10000000]])
  + money('turnoverPrev', 'Turnover last financial year', 'Sales for the year ending last 31 March.', [['No revenue yet', 0], ['₹50 lakh', 5000000], ['₹5 crore', 50000000]])
  + money('revenueCurr', 'Revenue this financial year so far', 'Include other income such as interest.', [['None yet', 0], ['₹50 lakh', 5000000]]),
  read: () => { ['puc','turnoverPrev','revenueCurr'].forEach(numIn); }},
 {t:'A few money details', h:'Used for audit-report rules and larger-company checks. Skipping only means a few items will say "ask a professional".', r:() => money('reserves', 'Profits kept in the company (reserves)', 'Choose "None or losses" if you haven\'t made a profit yet.', [['None or losses', 0]])
  + money('bankLoans', 'Highest bank loan balance in the last 12 months', 'We use this figure for both this year and last year. Your CA can refine it.', [['No bank loans', 0]])
  + money('netProfit', 'Net profit last year', '', [['Loss or no profit', 0]])
  + money('netWorth', 'Net worth', '', [['Below ₹500 crore', 0]]),
  read: () => { ['reserves','bankLoans','netProfit','netWorth'].forEach(numIn); }},
 {t:'Is your company recognised as a start-up by DPIIT?', h:'DPIIT recognition (Startup India) brings a few company-law concessions, such as not needing a cash-flow statement.', r:() => yn3('dpiit', W.d.dpiit),
  read: () => { W.d.dpiit = radio('dpiit'); }},
 {t:'How does the company run day to day?', h:'Tick everything that applies.', r:() => `<div class="opts">
  <label class="opt"><input type="checkbox" id="w_books" ${W.d.books !== false ? 'checked' : ''}><span>We keep our accounts in accounting software</span></label>
  <label class="opt"><input type="checkbox" id="w_mse" ${W.d.mseDues ? 'checked' : ''}><span>We owe micro or small suppliers money for more than 45 days</span></label>
  <label class="opt"><input type="checkbox" id="w_money" ${W.d.otherMoney ? 'checked' : ''}><span>A director or someone else has lent the company money<small>This includes convertible notes and advances.</small></span></label></div>`,
  read: () => { W.d.books = $('#w_books').checked; W.d.mseDues = $('#w_mse').checked; W.d.otherMoney = $('#w_money').checked; }},
 {t:'Is anything happening soon?', h:'Optional. Tick upcoming events and we\'ll add the steps they need. You can change this later.', r:() => `<div class="opts">${[['ALLOTMENT_PRIVATE_PLACEMENT','Raising money from new investors'],['ALLOTMENT_RIGHTS','Issuing more shares to existing shareholders'],['ESOP_SCHEME_OR_EXERCISE','Setting up or exercising ESOPs'],['SHARE_TRANSFER','A shareholder selling or transferring shares'],['AUTHORISED_CAPITAL_INCREASE','Increasing authorised capital'],['DIRECTOR_APPOINTED','Adding a director'],['DIRECTOR_RESIGNED','A director leaving'],['RO_CHANGE_SAME_CITY','Moving office within the same city'],['RO_CHANGE_OTHER_STATE','Moving office to another state'],['NAME_CHANGE','Changing the company name'],['AUDITOR_RESIGNED','The auditor resigning'],['MONEY_RECEIVED_NON_EQUITY','Taking a loan or convertible note'],['RELATED_PARTY_CONTRACT','A contract with a director or their relatives'],['CHARGE_CREATED','A secured bank loan'],['MERGER_OR_ACQUISITION','A merger or acquisition']].map(([v, l]) => `<label class="opt"><input type="checkbox" data-wev="${v}" ${W.d.events?.includes(v) ? 'checked' : ''}><span>${l}</span></label>`).join('')}</div>`,
  read: () => { document.querySelectorAll('[data-wev]').forEach(x => setEv(x.dataset.wev, x.checked)); }}
];
function radio(n){ const v = document.querySelector(`[name=${n}]:checked`)?.value; return v === 'true' ? true : v === 'false' ? false : undefined; }
function numIn(id){ const v = $('#' + id)?.value; W.d[id] = v === '' || v == null ? undefined : Math.max(0, +v); }
function setEv(code, on){ W.d.events = (W.d.events || []).filter(e => e !== code); if (on) W.d.events.push(code); }
V.setup = () => {
 if (!W){ const c = CUR(); W = {i:0, d: c && !c.sample ? structuredClone(c) : {events:[]}, editing: !!(c && !c.sample)}; }
 if (W.i >= STEPS.length) return `<div class="wiz"><div class="prog"><i style="width:100%"></i></div><h1>Your company profile is ready.</h1>
  <p class="lede">Based on the information provided, we have identified your applicable compliance responsibilities.</p>
  ${(() => { const pv = {...W.d, id: W.d.id || '__preview'}; const had = pv.id in S.done; const {acts, small} = activities(pv); if (!had) delete S.done[pv.id];
     const n = st => acts.filter(a => st.includes(a.status)).length;
     return `<div class="sum"><div class="card stat t-or"><span class="ic">${ic('alert')}</span><div><b>${n(ATTN)}</b><span>need your attention</span></div></div>
      <div class="card stat t-ne"><span class="ic">${ic('cal')}</span><div><b>${acts.filter(a => a.kind === 'dated' && !a.done && days(a.due) >= 0).length}</b><span>dated deadlines ahead</span></div></div>
      <div class="card stat t-gr"><span class="ic">${ic('shield')}</span><div><b style="font-size:20px">${small == null ? 'To confirm' : small ? 'Small company' : 'Standard rules'}</b><span>size category</span></div></div></div>
      <p class="sm mute" style="margin-top:12px">${n(['review'])} ${n(['review']) === 1 ? 'item needs' : 'items need'} a professional's input before we can say whether ${n(['review']) === 1 ? 'it applies' : 'they apply'}.</p>`; })()}
  ${W.d.type === 'other' ? '<div class="banner">Your entity type is outside our current scope. You\'ll still see general information, but please work with a Company Secretary.</div>' : ''}
  <div class="wnav"><button class="btn ghost" data-wiz="back">Back</button><button class="btn pri" data-wiz="finish">View My Compliance Dashboard</button></div></div>`;
 const s = STEPS[W.i];
 return `<div class="wiz"><p class="sm mute">Step ${W.i + 1} of ${STEPS.length}</p><div class="prog"><i style="width:${(W.i / STEPS.length) * 100}%"></i></div>
 <h1 style="font-size:30px">${esc(s.t)}</h1><div class="help">${esc(s.h)}</div><form id="wf">${s.r()}</form><p class="sm" id="werr" style="color:var(--red)"></p>
 <div class="wnav"><button class="btn ghost" data-wiz="back" ${W.i === 0 ? 'disabled' : ''}>Back</button><span style="display:flex;gap:10px">${s.noSkip ? '' : '<button class="btn ghost" data-wiz="skip">Skip for now</button>'}<button class="btn pri" data-wiz="next">Continue</button></span></div></div>`;
};
function wiz(act){
 const s = STEPS[W.i];
 if (act === 'next'){ const err = s.read(); if (err){ $('#werr').textContent = err; return; } W.i++; }
 if (act === 'skip') W.i++;
 if (act === 'back') W.i = Math.max(0, W.i - 1);
 if (act === 'finish'){
  const c = W.d; c.id ||= 'c-' + Date.now().toString(36); delete c.sample; delete c.done;
  const ix = S.companies.findIndex(x => x.id === c.id); if (ix >= 0) S.companies[ix] = c; else S.companies.push(c);
  S.current = c.id; W = null; save(); location.hash = 'home'; route(); return;
 }
 render();
}

/* ---------------- advanced workspace (legal research / admin) ---------------- */
const ADMIN_BANNER = `<div class="banner">Advanced workspace for legal researchers, developers and Company Secretaries. Founders don't see this.</div>`;
let regShown = [];
V['admin-register'] = () => `${ADMIN_BANNER}<h1>Obligation register</h1><p class="lede">The full legal database: sections, rules, forms, deadline rules, penalties, sources and open review points. Click a row to expand it.</p>
 <div class="toolbar"><label>Search<input id="q" type="text" placeholder="e.g. AOC-4, s.42, auditor"></label><label>Category<select id="fc"><option value="">All</option>${[...new Set(KB.obligations.map(o => o.category))].map(c => `<option>${esc(c)}</option>`).join('')}</select></label>
 <label>Research status<select id="fs"><option value="">All</option><option>Verified-Statute</option><option>Verified-Secondary</option><option>Needs-Verification</option></select></label>
 <label class="chk" style="flex:0 0 auto"><input type="checkbox" id="ff"> Only open review points</label><button class="btn" id="copy" type="button">Copy as CSV</button></div>
 <p class="sm mute" id="count"></p><div class="scroll"><table class="stack" id="tbl"><thead><tr><th>ID</th><th>Obligation</th><th>Law</th><th>Form</th><th>Deadline</th><th>Status</th></tr></thead><tbody></tbody></table></div>`;
function regRows(){
 const q = $('#q').value.trim().toLowerCase(), c = $('#fc').value, s = $('#fs').value, f = $('#ff').checked;
 regShown = KB.obligations.filter(o => (!c || o.category === c) && (!s || o.research_status === s) && (!f || o.review_flags.length) && (!q || JSON.stringify([o.obligation_id, o.obligation_name, o.sections.map(x => 's.' + x), o.mca_forms, o.plain_summary, o.responsible_person]).toLowerCase().includes(q)));
 $('#count').textContent = `${regShown.length} of ${KB.obligations.length} entries`;
 $('#tbl tbody').innerHTML = regShown.map(o => `<tr class="ob" tabindex="0" data-id="${esc(o.obligation_id)}"><td class="id" data-l="ID">${esc(o.obligation_id)}</td><td data-l="Obligation"><b style="font-weight:500">${esc(o.obligation_name)}</b><div class="sm mute">${esc(o.category)}</div></td><td data-l="Law">${esc(o.sections.map(x => x === '–' ? x : 's.' + x).join(', '))}</td><td data-l="Form">${esc(o.mca_forms.join(', ') || '–')}</td><td data-l="Deadline">${esc(o.deadline)}</td><td data-l="Status"><span class="pill">${esc(o.legal_review_status)}</span> ${o.review_flags.length ? `<span class="pill or">${o.review_flags.length} open</span>` : ''}${o.product_status !== 'In Scope' ? ' <span class="pill red">Out of scope</span>' : ''}</td></tr>`).join('');
}
function regDetail(o){
 const src = Object.fromEntries(KB.sources.map(s => [s.source_id, s])), pen = Object.fromEntries(KB.penalties.map(p => [p.penalty_id, p]));
 const tree = o.decision_tree.map(n => 'else' in n ? `ELSE → ${n.else}${n.variant ? '  [' + n.variant + ']' : ''}` : `IF ${exprT(n.if)}\n   THEN ${n.then}${(n.variant || n.reason) ? '  [' + (n.variant || n.reason) + ']' : ''}`).join('\n');
 const dls = o.deadline_rule_ids.map(id => (DL[id] || []).map(d => `${d.deadline_rule_id} v${d.version}: ${d.type} · ${d.anchor}${d.offset ? ' + ' + JSON.stringify(d.offset) : ''} · ${d.valid_from}→${d.valid_to || 'now'} · ${d.verification_status}`).join('\n')).join('\n');
 return `<td colspan="6"><p>${esc(o.plain_summary)}</p><div class="dgrid"><div><b>Applicability</b>${esc(o.applicability)}</div><div><b>Trigger</b>${esc(o.trigger_condition)}</div><div><b>Threshold</b>${esc(o.threshold)}</div><div><b>Responsible</b>${esc(o.responsible_person)}</div><div><b>Documents</b>${esc(o.required_documents.join('; ') || '–')}</div>
 <div><b>Consequence</b>${esc(o.consequence)}${o.penalty_ids.map(id => pen[id] && pen[id].quantum_status === 'Needs-Verification' ? ` <span class="pill or">${esc(id)} quantum to verify</span>` : '').join('')}</div>
 <div><b>Sources</b>${o.source_ids.map(id => src[id] ? `<a href="${esc(src[id].url)}" rel="noopener">${esc(id)}</a> ${esc(src[id].reference)}` : esc(id)).join('<br>') || '–'}</div><div><b>Research</b>${esc(o.research_status)} · confidence ${esc(o.confidence)} · effective ${esc(o.effective_from || '–')} · checked ${esc(o.last_verified)}</div></div>
 ${o.review_flags.map(f => `<div class="flag">${esc(f)}</div>`).join('')}${o.good_practice_notes ? `<div class="flag" style="border-color:var(--mute)">Good practice: ${esc(o.good_practice_notes)}</div>` : ''}
 <div class="dgrid" style="margin-top:12px"><div><b>Decision tree</b><pre>${esc(tree)}</pre></div><div><b>Deadline rules</b><pre>${esc(dls || '–')}</pre></div></div></td>`;
}
V['admin-rules'] = () => {
 const c = CUR(); const f = c ? facts(c) : {};
 return `${ADMIN_BANNER}<h1>Applicability rules</h1><p class="lede">Test the decision-tree engine with any set of facts. It runs exactly the same rules as <code>src/engine/applicability.py</code>, so a missing fact or an unverified threshold gives REVIEW_REQUIRED.</p>
 <div class="grid2"><div class="card"><label class="fld" for="tf"><span>Facts (JSON), prefilled from the selected company</span><textarea id="tf" rows="18" style="width:100%;font:13px/1.5 ui-monospace,monospace;background:var(--surf2);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:10px">${esc(JSON.stringify(f, null, 1))}</textarea></label>
 <label class="fld" for="tasof"><span>Evaluate as of</span><input type="date" id="tasof" value="${iso(TODAY)}"></label><button class="btn pri" id="trun">Run decision trees</button><p class="sm" id="terr" style="color:var(--red)"></p></div>
 <div class="card"><h2>Results</h2><div id="tres" class="sm"></div></div></div>`;
};
function runTester(){
 let f; try { f = JSON.parse($('#tf').value); $('#terr').textContent = ''; } catch (e) { $('#terr').textContent = 'Facts are not valid JSON: ' + e.message; return; }
 const on = pd($('#tasof').value || iso(TODAY)); const rs = KB.obligations.map(o => evaluate(o, f, on));
 const order = ['REVIEW_REQUIRED','OUT_OF_SCOPE','APPLIES_MODIFIED','APPLIES','NOT_APPLICABLE','NOT_TRIGGERED'];
 $('#tres').innerHTML = order.map(k => { const g = rs.filter(r => r.out === k); return g.length ? `<details ${k.startsWith('NOT') ? '' : 'open'}><summary>${esc(k)} <span class="pill">${g.length}</span></summary><ul class="list">${g.map(r => `<li style="padding:6px 0;border-top:1px solid var(--line)"><b style="font-weight:500">${esc(r.o.obligation_id)}</b> ${esc(r.o.obligation_name)}${r.v ? `<div class="mute">${esc(r.v)}</div>` : ''}</li>`).join('')}</ul></details>` : ''; }).join('');
}
V['admin-deadlines'] = () => `${ADMIN_BANNER}<h1>Deadline rules</h1><p class="lede">Versioned calculation logic, kept separate from the text founders see. Try any rule with an anchor date.</p>
 <div class="card"><div class="toolbar"><label>Rule<select id="drule">${Object.keys(DL).map(k => `<option>${esc(k)}</option>`).join('')}</select></label><label>Anchor date<input type="date" id="danc" value="${iso(TODAY)}"></label><label>FY label (relaxations)<input type="text" id="dfy" placeholder="e.g. 2025-26"></label><button class="btn pri" id="drun">Calculate</button></div><pre id="dout">Pick a rule and an anchor date.</pre></div>
 <section class="sec card"><h2>All rules and versions</h2><div class="scroll"><table class="stack"><thead><tr><th>Rule</th><th>v</th><th>Type</th><th>Anchor + offset</th><th>Valid</th><th>Shown to founders</th><th>Status</th></tr></thead><tbody>
 ${KB.deadline_rules.map(d => `<tr><td class="id" data-l="Rule">${esc(d.deadline_rule_id)}</td><td data-l="v">${d.version}</td><td data-l="Type">${esc(d.type)}</td><td data-l="Anchor">${esc(d.anchor)}${d.offset ? ' + ' + esc(Object.entries(d.offset).map(([k, v]) => `${k} ${v}`).join(', ')) : ''}</td><td data-l="Valid" style="white-space:nowrap">${esc(d.valid_from)}<br>→ ${esc(d.valid_to || 'now')}</td><td data-l="Text">${esc(d.display_text)}</td><td data-l="Status"><span class="pill ${d.verification_status === 'Needs-Verification' ? 'or' : ''}">${esc(d.verification_status)}</span></td></tr>`).join('')}</tbody></table></div></section>`;
function runDl(){
 const id = $('#drule').value, r = DL[id][0], a = {}; a[r.anchor] = $('#danc').value; if ($('#dfy').value) a.fy_label = $('#dfy').value.trim();
 const o = compute(id, a); $('#dout').textContent = JSON.stringify({rule: id, anchor: `${r.anchor} = ${a[r.anchor]}`, status: o.status, version: o.rule?.version, due_date: o.due ? iso(o.due) : null, capped_by: o.capped_by, relaxations: (o.relaxations || []).map(x => x.amendment_id), basis: o.rule?.statutory_basis}, null, 1);
}
V['admin-validation'] = () => {
 const m = KB.validation.metrics, ob = KB.obligations;
 const inS = ob.filter(o => o.product_status === 'In Scope'), out = ob.filter(o => o.product_status !== 'In Scope');
 const rv = inS.filter(o => o.research_status !== 'Needs-Verification').length, appr = ob.filter(o => o.legal_review_status === 'Approved').length, pend = ob.length - appr;
 const rows = [['Total entries in the database', ob.length, m.total_obligations], ['In-scope obligations', inS.length, m.in_scope_obligations], ['Excluded areas (documented, with referral)', out.length, m.out_of_scope_obligations],
  ['Research-verified (in scope)', rv, m.research_verified_obligations], ['…with no open review points', inS.filter(o => o.research_status !== 'Needs-Verification' && !o.review_flags.length && o.deadline_rule_ids.every(id => (DL[id] || []).filter(d => !d.valid_to).every(d => d.verification_status !== 'Needs-Verification'))).length, m.research_verified_no_open_flags],
  ['Professionally approved (all entries)', appr, m.approved_obligations], ['Pending professional review (all entries)', pend, m.pending_legal_reviews]];
 const bad = rows.filter(r => r[1] !== r[2]);
 const warns = KB.validation.checks.filter(c => c.status === 'WARN').length, fails = KB.validation.checks.filter(c => c.status === 'FAIL').length;
 return `${ADMIN_BANNER}<h1>Validation</h1><p class="lede">${fails ? `${fails} QA checks failing.` : `All structural QA checks pass. ${warns} legal-verification warnings stay open.`} ${m.tests_passed}/${m.tests_run} decision-tree and deadline tests pass.</p>
 <section class="card"><h2>How the numbers fit together</h2><p class="mute sm">Counted live from the database and compared with the build-time validation report. ${ob.length} entries = ${inS.length} in scope + ${out.length} excluded. Research verification is not professional approval: ${appr} entries are approved and ${pend} are pending.</p>
 <div class="scroll"><table class="recon"><thead><tr><th>Measure</th><th>Live count</th><th>Validation report</th></tr></thead><tbody>${rows.map(r => `<tr><td>${esc(r[0])}</td><td>${r[1]}</td><td>${r[2]}${r[1] !== r[2] ? ' ⚠' : ''}</td></tr>`).join('')}</tbody></table></div>
 <p class="sm ${bad.length ? '' : 'mute'}" style="margin-top:8px">${bad.length ? `⚠ ${bad.length} measures disagree. Rebuild with <code>python3 src/build.py</code>.` : 'Every measure matches the validation report.'}</p></section>
 <div class="grid2 sec"><section class="card"><h2>QA checks</h2><ul class="checks">${KB.validation.checks.map(c => `<li><span class="st-${esc(c.status)}">${esc(c.status)}</span><span>${esc(c.check)}${c.items.length && c.status !== 'PASS' ? `<div class="sm mute">${esc(c.items.slice(0, 6).join(' · '))}</div>` : ''}</span><span class="mute sm">${c.count || ''}</span></li>`).join('')}</ul></section>
 <section class="card"><h2>Open research items</h2><ul class="checks">${[['Unverified thresholds (blocked)', m.unverified_thresholds], ['Unverified current deadline rules (not computed)', m.unverified_current_deadline_rules], ['Penalty amounts to verify', m.penalties_needing_quantum_verification], ['Entries with open review points', m.obligations_with_open_review_flags], ['Missing statutory references', m.missing_statutory_references], ['Missing deadline calculations', m.missing_deadline_calculations], ['Sources with click-checked URLs', `${m.sources_url_checked} / ${m.sources_total}`]].map(([l, v]) => `<li><span style="font-weight:600">${esc(v)}</span><span>${esc(l)}</span><span></span></li>`).join('')}</ul></section></div>`;
};
V['admin-reviews'] = () => {
 const ob = KB.obligations, h = KB.review_history || [], by = st => ob.filter(o => o.legal_review_status === st).length;
 const last = Object.fromEntries(h.map(x => [x.obligation_id, x]));
 return `${ADMIN_BANNER}<h1>Legal review tracking</h1><p class="lede">Professional sign-off for every entry. Research verification is not approval: only a practising Company Secretary or advocate can move an entry to Approved.</p>
 <div class="sum"><div class="card stat t-or"><span class="ic">${ic('clock')}</span><div><b>${by('Pending')}</b><span>pending review</span></div></div><div class="card stat t-ne"><span class="ic">${ic('list')}</span><div><b>${by('Reviewed')}</b><span>reviewed, not yet approved</span></div></div><div class="card stat t-gr"><span class="ic">${ic('check')}</span><div><b>${by('Approved')}</b><span>approved</span></div></div></div>
 <section class="sec card"><h2>Review log</h2><p class="sm mute">${h.length} entries, append-only (table <code>legal_review_history</code>). Latest entry per obligation shown.</p><div class="scroll"><table class="stack"><thead><tr><th>Obligation</th><th>Status</th><th>Research</th><th>Last action</th><th>By</th><th>Comment</th></tr></thead><tbody>
 ${ob.map(o => { const x = last[o.obligation_id] || {}; return `<tr><td data-l="Obligation"><b class="id">${esc(o.obligation_id)}</b><div class="sm">${esc(o.obligation_name)}</div></td><td data-l="Status"><span class="pill ${o.legal_review_status === 'Approved' ? 'gr' : 'or'}">${esc(o.legal_review_status)}</span></td><td data-l="Research" class="sm">${esc(o.research_status)}${o.review_flags.length ? ` · ${o.review_flags.length} open point${o.review_flags.length === 1 ? '' : 's'}` : ''}</td><td data-l="Last action" class="sm" style="white-space:nowrap">${esc(x.reviewed_on || '–')}${x.to_status ? ` → ${esc(x.to_status)}` : ''}</td><td data-l="By" class="sm">${esc(x.reviewer || '–')}</td><td data-l="Comment" class="sm">${esc(x.comment || '')}</td></tr>`; }).join('')}</tbody></table></div></section>`;
};
V['admin-sources'] = () => `${ADMIN_BANNER}<h1>Sources &amp; amendments</h1><p class="lede">Each link points to the expected official location. None has been click-checked yet, so confirm each one during review.</p>
 <section class="card"><div class="scroll"><table class="stack"><thead><tr><th>ID</th><th>Source</th><th>Reference</th><th>Status</th></tr></thead><tbody>${KB.sources.map(s => `<tr><td class="id" data-l="ID">${esc(s.source_id)}</td><td data-l="Source"><a href="${esc(s.url)}" rel="noopener">${esc(s.title)}</a>${s.alt_url ? `<div class="sm"><a class="mute" href="${esc(s.alt_url)}" rel="noopener">secondary confirmation</a></div>` : ''}</td><td data-l="Reference" class="sm">${esc(s.reference)}</td><td data-l="Status"><span class="pill ${s.research_status === 'Needs-Verification' ? 'red' : s.research_status === 'Verified-Secondary' ? 'or' : ''}">${esc(s.research_status)}</span></td></tr>`).join('')}</tbody></table></div></section>
 <section class="sec card"><h2>Amendments tracked</h2><ul class="list">${[...KB.amendments].sort((a, b) => (b.effective || '9999').localeCompare(a.effective || '9999')).map(a => `<li class="row" style="grid-template-columns:7em minmax(0,1fr)"><b>${esc(a.effective || 'pending')}</b><div><div>${esc(a.title)}</div><div class="s">${esc(a.instrument)} · ${esc(a.change_type)}</div></div></li>`).join('')}</ul></section>`;
V['admin-scope'] = () => `${ADMIN_BANNER}<h1>Legal scope</h1><div class="grid3">
 <div class="card"><h2>In scope</h2><p>Private Limited Companies, including small companies and DPIIT start-ups. Covers incorporation, post-incorporation, annual, governance and event-based obligations under the Companies Act, 2013 and its Rules.</p><p class="mute sm">Not modelled: state stamp duty, tax, GST, labour law, FEMA.</p></div>
 <div class="card"><h2>Excluded, with referral</h2><ul class="sm" style="padding-left:18px">${KB.obligations.filter(o => o.product_status !== 'In Scope').map(o => `<li>${esc(o.obligation_name)}</li>`).join('')}</ul><p class="sm"><b>${esc(KB.meta.out_of_scope_message)}</b></p></div>
 <div class="card"><h2>Limits of this research</h2><ul class="sm" style="padding-left:18px"><li>AI-assisted desk research. No professional has reviewed it yet.</li><li>2025–26 changes are confirmed by two or more secondary sources. Gazette texts are still to be pulled.</li><li>Unverified thresholds and deadline rules are blocked, not computed.</li><li>The Companies (Amendment) Bill is monitored only. It is not law.</li><li>The plain-language founder text is a UI layer and needs the same professional review.</li></ul></div></div>`;
V['admin-files'] = () => `${ADMIN_BANNER}<h1>Research deliverables</h1><div class="grid2"><div class="card"><h2>In the repository</h2><ul class="sm" style="padding-left:18px">
 <li>Scope: <code>docs/01_legal_scope.md</code></li><li>Master database: <code>data/legal_obligation_master.xlsx</code>, <code>data/legal_kb.json</code>, <code>data/csv/</code></li><li>Decision trees: <code>docs/03_applicability_decision_trees.md</code>, <code>src/engine/</code></li><li>Deadline spec: <code>docs/04_deadline_calculation_spec.md</code></li><li>Source register: <code>docs/05_legal_source_register.md</code></li><li>Schema: <code>db/schema.sql</code>, <code>db/seed.sql</code></li><li>Validation: <code>docs/07_validation_report.md</code></li></ul>
 <p class="sm"><a href="https://github.com/harsh-giri-123/startup-legal-compliance" rel="noopener">github.com/harsh-giri-123/startup-legal-compliance</a></p></div>
 <div class="card"><h2>Regenerate</h2><pre>python3 src/build.py
python3 -m unittest discover -s tests</pre><p class="sm mute">Founder copy: <code>site/copy.js</code>. App: <code>site/app.js</code>.</p></div></div>`;

/* ---------------- navigation & routing ---------------- */
const NAV = [
 ['', [['home','Home','home']]],
 ['My company', [['company','Company profile','building'], ['people','Directors & shareholders','users'], ['governance','Meetings & resolutions','gavel']]],
 ['Compliance', [['obligations','My obligations','list'], ['deadlines','Upcoming deadlines','cal'], ['completed','Completed activities','check']]],
 ['Documents', [['records','Company documents','folder'], ['documents','Required documents','file'], ['templates','Templates','tmpl']]],
 ['Legal library', [['learn','Understand company law','book'], ['requirements','Legal requirements','scale']]],
 ['Workspace', [['settings','Settings','gear']]]
];
const NAV_ADMIN = ['Advanced', [['admin-register','Obligation register','db'], ['admin-rules','Applicability rules','tree'], ['admin-deadlines','Deadline rules','clock'], ['admin-validation','Validation','shield'], ['admin-reviews','Legal review tracking','check'], ['admin-sources','Sources & amendments','link'], ['admin-scope','Legal scope','box'], ['admin-files','Research deliverables','file']]];
const NEEDS_CO = ['company','people','governance','records','obligations','deadlines','completed','documents','compliance','calendar','history','my-documents','task'];
let RARG = null;   // route argument: '#task/<id>' -> 'task' with RARG '<id>'
function drawNav(r){
 const attn = A ? A.acts.filter(a => ATTN.includes(a.status)).length : 0;
 const badge = id => P2.on ? (P2.badge ? P2.badge(id) : 0) : id === 'obligations' ? attn : 0;
 if (P2.on && P2.navOf) r = P2.navOf(r);
 SB.draw([...(P2.on ? P2.nav() : NAV), ...(S.admin ? [NAV_ADMIN] : [])], r, badge, ic, esc);   // site/sidebar.js
 $('#cosel').innerHTML = (S.companies.length ? '' : '<option value="" selected disabled>No company yet</option>') + S.companies.map(c => `<option value="${esc(c.id)}" ${c.id === S.current ? 'selected' : ''}>${esc(c.name)}${c.sample ? ' (sample)' : ''}</option>`).join('') + (!P2.on || P2.tcan('company.create') ? '<option value="__new">+ Add a company</option>' : '');
 $('#admin').checked = !!S.admin;
 $('#theme').innerHTML = themeSeg(false);
 const st = P2.on ? P2.sampleStatus() : SEED?.status(); $('#demoflag').innerHTML = st?.loaded ? `<a class="pill or" href="#settings" title="Fictional sample data is loaded">Demo data loaded</a>` : '';
 if (P2.on && P2.afterNav) P2.afterNav(r);
}
function render(){
 const parts = (location.hash || '#home').slice(1).split('/');
 let r = parts[0] || 'home'; RARG = parts.length > 1 ? decodeURIComponent(parts.slice(1).join('/')) : null;
 if (!V[r]) r = 'home';
 if (r.startsWith('admin-') && !S.admin && !(P2.on && P2.isAdmin() && P2.ADMIN_VIEWS.includes(r))) r = 'home';
 if (P2.on) r = P2.gate(r);
 const c = CUR();
 if (c && !c.account) S.done[c.id] ||= {};
 A = c && KB && (!c.account || c.server) ? activities(c) : null;
 if ((NEEDS_CO.includes(r) || (P2.on && window.P4?.NEEDS_CO.includes(r))) && !c) r = 'home';
 const shell = !!(P2.on && window.AUTH && AUTH.isShell(r));   // sign-in pages: no workspace, no sidebar
 document.body.dataset.shell = shell ? 'auth' : 'app';
 if (shell){ $('#main').innerHTML = AUTH.page(r, AUTH.wrapInner(r, V[r]())); W = null; return; }
 drawNav(r);
 const demo = c?.sample ? `<div class="banner demo" role="note"><span class="envtag">Demo environment</span><span class="envtx">You are viewing fictional sample company data.</span><button class="btn sm ghost" data-sample="remove">Remove demo data</button></div>` : '';
 $('#main').innerHTML = `<div class="wrap" data-view="${r}">${demo}${V[r]()}</div>`;
 if (r === 'admin-register'){ ['#q','#fc','#fs','#ff'].forEach(s => $(s).addEventListener('input', regRows)); regRows(); }
 if (r === 'admin-rules'){ $('#trun').addEventListener('click', runTester); runTester(); }
 if (r === 'admin-deadlines'){ $('#drun').addEventListener('click', runDl); }
 if (r !== 'setup') W = null;
}
const route = () => { render(); $('#main').focus?.(); window.scrollTo(0, 0); };

/* ---------------- events ---------------- */
document.addEventListener('click', e => {
 const t = e.target.closest('[data-open],[data-ob],[data-done],[data-undo],[data-close],[data-wiz],[data-set],[data-sample],[data-sample-go],[data-doc],[data-theme-set],#copy');
 if (!t) { const tr = e.target.closest('tr.ob'); if (tr && !e.target.closest('a')) toggleReg(tr); return; }
 if (t.dataset.open){ e.preventDefault(); const a = A?.acts.find(x => x.key === t.dataset.open); if (a) openDetail(a); }
 else if (t.dataset.ob){ const o = KB.obligations.find(x => x.obligation_id === t.dataset.ob); const a = A?.acts.find(x => x.o === o) || (() => { const c = FOUNDER_COPY[o.obligation_id] || [o.obligation_name, o.plain_summary, '']; return {o, r:{out:'NOT_TRIGGERED', v:''}, title:c[0], why:c[1], next:c[2], kind:'na', status:'na', preview:true}; })(); openDetail({...a, preview: !A}); }
 else if (t.dataset.done && CUR()?.account) P2.setDone(CUR(), t.dataset.done, true);
 else if (t.dataset.undo && CUR()?.account) P2.setDone(CUR(), t.dataset.undo, false);
 else if (t.dataset.done){ const c = CUR(); doneMap(c)[t.dataset.done] = iso(TODAY); save(); $('#dlg').close(); render(); }
 else if (t.dataset.undo){ const c = CUR(); delete doneMap(c)[t.dataset.undo]; save(); if ($('#dlg').open) $('#dlg').close(); render(); }
 else if ('close' in t.dataset) $('#dlg').close();
 else if (t.dataset.wiz) wiz(t.dataset.wiz);
 else if (t.dataset.set){ const i = $('#' + t.dataset.set); i.value = t.dataset.v; i.dispatchEvent(new Event('input', {bubbles:true})); }
 else if (t.dataset.themeSet){ setTheme(t.dataset.themeSet); document.querySelectorAll('[data-theme-set]').forEach(b => b.setAttribute('aria-pressed', b.dataset.themeSet === getTheme())); }
 else if (t.dataset.sample) confirmSample(t.dataset.sample);
 else if (t.dataset.sampleGo) runSample(t.dataset.sampleGo);
 else if (t.dataset.doc){ e.preventDefault(); openDoc(t.dataset.doc); }
 else if (t.id === 'copy') copyCsv();
});
document.addEventListener('input', e => { const h = e.target.id && $('#' + e.target.id + '_h'); if (h && e.target.type === 'number') h.textContent = e.target.value === '' ? '' : inr(+e.target.value); });
document.addEventListener('keydown', e => { const tr = e.target.closest?.('tr.ob'); if (tr && (e.key === 'Enter' || e.key === ' ')){ e.preventDefault(); toggleReg(tr); } });
$('#dlg').addEventListener('click', e => { if (e.target === $('#dlg')) $('#dlg').close(); });
$('#cosel').addEventListener('change', e => { if (e.target.value === '__new' && P2.on){ location.hash = 'onboard'; drawNav('onboard'); return; } if (e.target.value === '__new'){ S.current = S.current; W = {i:0, d:{events:[]}, editing:false}; location.hash = 'setup'; if (location.hash === '#setup') render(); return; } S.current = e.target.value; save(); render(); });
$('#admin').addEventListener('change', e => { S.admin = e.target.checked; save(); if (!S.admin && location.hash.startsWith('#admin-')) location.hash = 'home'; render(); });
window.addEventListener('hashchange', route);
document.addEventListener('submit', e => { if (e.target.id === 'wf') e.preventDefault(); });
function toggleReg(tr){ const nx = tr.nextElementSibling; if (nx && nx.classList.contains('det')){ nx.remove(); return; } const o = KB.obligations.find(x => x.obligation_id === tr.dataset.id); const d = document.createElement('tr'); d.className = 'det'; d.innerHTML = regDetail(o); tr.after(d); }
async function copyCsv(){
 const cq = v => '"' + String(v ?? '').replaceAll('"', '""') + '"';
 const rows = [['Obligation ID','Name','Category','Section','Rules','Forms','Deadline','Deadline rule ids','Responsible','Consequence','Sources','Research status','Legal review','Product status']].concat(regShown.map(o => [o.obligation_id, o.obligation_name, o.category, o.sections.join('; '), o.rules.join('; '), o.mca_forms.join('; '), o.deadline, o.deadline_rule_ids.join('; '), o.responsible_person, o.consequence, o.source_ids.join('; '), o.research_status, o.legal_review_status, o.product_status]));
 try { await navigator.clipboard.writeText(rows.map(r => r.map(cq).join(',')).join('\n')); $('#copy').textContent = `Copied ${regShown.length} rows`; } catch (e) { $('#copy').textContent = 'Copy blocked by browser'; }
 setTimeout(() => { const b = $('#copy'); if (b) b.textContent = 'Copy as CSV'; }, 2200);
}

/* ---------------- boot ---------------- */
load();
// Earlier versions injected two built-in demo companies. They were never user data, so drop them; sample data now lives in Settings.
S.companies = (S.companies || []).filter(c => !['s-nimbus','s-ledgerly'].includes(c.id)); S.done ||= {}; delete S.done['s-nimbus']; delete S.done['s-ledgerly'];
for (const k of ['directors','shareholders','meetings','documents']) S[k] ||= [];
if (!S.current || !S.companies.some(c => c.id === S.current)) S.current = S.companies[0]?.id ?? null;
Promise.all([fetch('kb.json').then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }), P2.detect ? P2.detect() : false]).then(async ([kb, account]) => {
 KB = kb; kb.deadline_rules.forEach(d => (DL[d.deadline_rule_id] ||= []).push(d));
 SEED = createSeedService({getState: () => S, commit, iso, obligationIds: new Set(kb.obligations.map(o => o.obligation_id)),
  plan: c => { const had = c.id in S.done; const acts = activities(c).acts; if (!had) delete S.done[c.id]; return acts; }});
 window.__LOT = {evaluate, compute, KB, activities, facts, seed: SEED, state: () => S};   // exposed for automated parity tests
 if (account) await P2.attach({V, render, toast, esc, $, iso, pd, fmt, fmtS, inr, TODAY, ic, listOf, rank, themeSeg, openDetail, CUR, getS: () => S, getA: () => A, KB: () => KB, arg: () => RARG});
 render();
}).catch(e => { document.body.dataset.shell = 'app'; $('#main').innerHTML = `<div class="wrap"><h1>Couldn't load the legal database</h1><p class="mute">kb.json failed to load (${esc(e.message)}).</p></div>`; });
}
