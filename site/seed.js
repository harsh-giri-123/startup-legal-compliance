/* Sample-data seed service.
   Demonstration data only: the company, people, firms, addresses and identifiers below are fictional.
   Every record the service creates carries {sample: true, seed: SEED_ID}. Removal deletes exactly those records.
   The service creates no legal obligations. Completed activities are resolved through the app's existing
   compliance logic (ctx.plan), and every obligation it references must already exist in the legal database.
   No MCA filing confirmations (SRNs, challans, approval letters) are generated. */
(function () {
const SEED_ID = 'nexora-demo-v1';
const CO = 'demo-nexora', D1 = 'demo-dir-1', D2 = 'demo-dir-2';
const AUDITOR = 'Sample Audit Partners LLP, Chartered Accountants (fictional firm)';
const NOTE = 'SAMPLE – fictional demonstration record. Not an MCA-issued document. No filing has been made.';

const COMPANY = {
 id: CO, name: 'Nexora Technologies Private Limited', type: 'pvt', inc: '2026-06-15',
 cin: 'DEMO-CIN-NEXORA-0001 (dummy, not a real CIN)', industry: 'Software & Technology',
 office: 'Fictional address, Bengaluru, Karnataka', employees: 3, shareholdersCount: 2,
 roInSpice: true, directors: 2, resident: true, corpShareholder: false, subsidiary: false, holding: false,
 puc: 100000, turnoverPrev: 0, revenueCurr: 0, reserves: 0, bankLoans: 0, netProfit: 0, netWorth: 100000,
 dpiit: false, books: true, mseDues: false, otherMoney: false, events: [], lastBoardMeeting: '2026-10-14'
};

const DIRECTORS = [
 {id: D1, companyId: CO, name: 'Aarav Menon', din: 'DEMO-DIN-0001', designation: 'Director (co-founder)', appointed: '2026-06-15', resident: true, kycYear: 'Not due yet'},
 {id: D2, companyId: CO, name: 'Isha Raghavan', din: 'DEMO-DIN-0002', designation: 'Director (co-founder)', appointed: '2026-06-15', resident: true, kycYear: 'Not due yet'}
];

const SHAREHOLDERS = [
 {id: 'demo-sh-1', companyId: CO, name: 'Aarav Menon', directorId: D1, shares: 5000, faceValue: 10, shareClass: 'Equity', since: '2026-06-15', certificate: 'SC-DEMO-001', folio: 'DEMO-F-01'},
 {id: 'demo-sh-2', companyId: CO, name: 'Isha Raghavan', directorId: D2, shares: 5000, faceValue: 10, shareClass: 'Equity', since: '2026-06-15', certificate: 'SC-DEMO-002', folio: 'DEMO-F-02'}
];

const MEETINGS = [
 {id: 'demo-mtg-1', companyId: CO, type: 'Board meeting', title: 'First board meeting', date: '2026-07-08', status: 'Held',
  venue: 'Registered office (fictional address)', chair: D1, attendees: [D1, D2], minutesSigned: '2026-07-20',
  obligationIds: ['OB-POST-001', 'OB-POST-008'],
  agenda: ['Take note of the Certificate of Incorporation, MOA and AOA', 'Appoint the first statutory auditor', 'Open the company bank account',
   'Receive directors\' disclosures of interest (MBP-1) and non-disqualification (DIR-8)', 'Authorise issue of share certificates to subscribers'],
  resolutions: [
   {no: 'BR-2026-01', text: 'RESOLVED THAT the Certificate of Incorporation, Memorandum and Articles of Association be noted and placed on record.', obligationIds: ['OB-POST-001']},
   {no: 'BR-2026-02', text: `RESOLVED THAT ${AUDITOR} be appointed as the first statutory auditor of the company, to hold office until the conclusion of the first annual general meeting, on receipt of their written consent and eligibility certificate.`, obligationIds: ['OB-POST-002']},
   {no: 'BR-2026-03', text: 'RESOLVED THAT a current account be opened in the name of the company, operated jointly by both directors.', obligationIds: []},
   {no: 'BR-2026-04', text: 'RESOLVED THAT the disclosures received from the directors in Form MBP-1 and Form DIR-8 be taken on record.', obligationIds: ['OB-ANN-009', 'OB-ANN-010']}
  ],
  minutes: 'Both directors were present and Aarav Menon took the chair. The quorum was confirmed. The board noted the incorporation documents, appointed the first statutory auditor (BR-2026-02), approved opening a bank account and took the directors\' disclosures on record. The next meeting will approve share certificates once subscription money is received. The meeting closed with a vote of thanks to the chair.'},
 {id: 'demo-mtg-2', companyId: CO, type: 'Board meeting', title: 'Board meeting: share certificates', date: '2026-08-02', status: 'Held',
  venue: 'Video conference', chair: D1, attendees: [D1, D2], minutesSigned: '2026-08-14',
  obligationIds: ['OB-POST-004', 'OB-POST-005', 'OB-POST-008'],
  agenda: ['Confirm receipt of subscription money from both subscribers', 'Approve issue of share certificates SC-DEMO-001 and SC-DEMO-002', 'Update the register of members'],
  resolutions: [
   {no: 'BR-2026-05', text: 'RESOLVED THAT share certificates SC-DEMO-001 and SC-DEMO-002, for 5,000 equity shares of ₹10 each to each subscriber, be issued under the signature of two directors.', obligationIds: ['OB-POST-004']},
   {no: 'BR-2026-06', text: 'RESOLVED THAT the register of members be written up to reflect the subscribers to the Memorandum.', obligationIds: ['OB-POST-005']}
  ],
  minutes: 'Both directors were present. The board confirmed that subscription money of ₹1,00,000 had been received in the company bank account. It approved the share certificates (BR-2026-05) and directed that the register of members be updated (BR-2026-06).'},
 {id: 'demo-mtg-3', companyId: CO, type: 'Board meeting', title: 'Quarterly board meeting', date: '2026-10-14', status: 'Held',
  venue: 'Registered office (fictional address)', chair: D2, attendees: [D1, D2], minutesSigned: '2026-10-26',
  obligationIds: ['OB-ANN-001', 'OB-POST-008'],
  agenda: ['Review the compliance calendar', 'Plan the declaration for commencement of business (INC-20A)', 'Review accounting software audit-trail settings'],
  resolutions: [
   {no: 'BR-2026-07', text: 'RESOLVED THAT Aarav Menon, Director, be authorised to sign and file the declaration for commencement of business with supporting proof of subscription money.', obligationIds: ['OB-POST-003']},
   {no: 'BR-2026-08', text: 'RESOLVED THAT the board notes the audit-trail feature of the accounting software is enabled and cannot be switched off.', obligationIds: ['OB-GOV-007']}
  ],
  minutes: 'Both directors were present and Isha Raghavan took the chair. The board reviewed upcoming deadlines and noted that the commencement-of-business declaration is due in December 2026. It authorised filing (BR-2026-07) and recorded that the audit-trail feature is enabled (BR-2026-08).'},
 {id: 'demo-mtg-4', companyId: CO, type: 'Board meeting', title: 'Board meeting (scheduled)', date: '2026-12-18', status: 'Scheduled',
  venue: 'Video conference', chair: D1, attendees: [D1, D2], minutesSigned: null,
  obligationIds: ['OB-ANN-001'],
  agenda: ['Confirm the commencement-of-business declaration is filed', 'Review the registered office verification', 'Plan the first financial year close (31 March 2027)'],
  resolutions: [], minutes: null}
];

const DOCS = [
 {id: 'demo-doc-coi', title: 'Certificate of Incorporation', category: 'Incorporation documents', date: '2026-06-15', obligationIds: ['OB-INC-004'],
  body: `Placeholder. A real certificate is issued by the Registrar of Companies and carries the company's CIN. This sample stores no certificate. Dummy identifier for the demo: ${COMPANY.cin}.`},
 {id: 'demo-doc-moa', title: 'Memorandum of Association (MOA)', category: 'Incorporation documents', date: '2026-06-12', obligationIds: ['OB-INC-005'],
  body: 'Placeholder summary. Name: Nexora Technologies Private Limited. State: Karnataka. Main object: developing and licensing software products and providing related technology services. Authorised capital: ₹1,00,000 divided into 10,000 equity shares of ₹10 each. Subscribers: Aarav Menon (5,000 shares) and Isha Raghavan (5,000 shares).'},
 {id: 'demo-doc-aoa', title: 'Articles of Association (AOA)', category: 'Incorporation documents', date: '2026-06-12', obligationIds: ['OB-INC-006'],
  body: 'Placeholder summary. Based on the standard articles for a private company limited by shares. Restricts share transfers, limits members to 200 and prohibits public invitations to subscribe.'},
 {id: 'demo-doc-ro', title: 'Registered office proof (rent agreement, owner NOC, utility bill)', category: 'Incorporation documents', date: '2026-06-10', obligationIds: ['OB-INC-007'],
  body: 'Placeholder. The fictional landlord\'s no-objection letter, rent agreement and a recent utility bill for the Bengaluru office would be stored here.'},
 {id: 'demo-doc-min-1', title: 'Minutes: first board meeting (8 Jul 2026)', category: 'Board meeting records', date: '2026-07-20', meetingId: 'demo-mtg-1', obligationIds: ['OB-POST-001', 'OB-POST-008']},
 {id: 'demo-doc-min-2', title: 'Minutes: board meeting (2 Aug 2026)', category: 'Board meeting records', date: '2026-08-14', meetingId: 'demo-mtg-2', obligationIds: ['OB-POST-008']},
 {id: 'demo-doc-min-3', title: 'Minutes: board meeting (14 Oct 2026)', category: 'Board meeting records', date: '2026-10-26', meetingId: 'demo-mtg-3', obligationIds: ['OB-POST-008']},
 {id: 'demo-doc-notice-4', title: 'Notice and agenda: board meeting (18 Dec 2026)', category: 'Board meeting records', date: '2026-12-04', meetingId: 'demo-mtg-4', obligationIds: ['OB-GOV-003']},
 {id: 'demo-doc-aud-consent', title: 'Auditor\'s written consent and eligibility certificate', category: 'Auditor appointment records', date: '2026-07-06', meetingId: 'demo-mtg-1', obligationIds: ['OB-POST-002'],
  body: `Placeholder. Consent of ${AUDITOR} to act as first auditor, with a certificate that they satisfy the eligibility criteria. Membership and firm registration numbers are omitted from the sample.`},
 {id: 'demo-doc-aud-res', title: 'Certified extract: resolution appointing the first auditor (BR-2026-02)', category: 'Auditor appointment records', date: '2026-07-08', meetingId: 'demo-mtg-1', obligationIds: ['OB-POST-002'], resolution: 'BR-2026-02'},
 {id: 'demo-doc-reg-mem', title: 'Register of members', category: 'Statutory registers', date: '2026-08-02', obligationIds: ['OB-POST-005'], register: 'members'},
 {id: 'demo-doc-reg-dir', title: 'Register of directors and key managerial personnel', category: 'Statutory registers', date: '2026-07-08', obligationIds: ['OB-POST-006'], register: 'directors'},
 {id: 'demo-doc-reg-mbp4', title: 'Register of contracts with related parties', category: 'Statutory registers', date: '2026-07-08', obligationIds: ['OB-GOV-004'],
  body: 'No entries. The company has not entered into any contract in which a director is interested.'},
 {id: 'demo-doc-certs', title: 'Share certificates issued (SC-DEMO-001, SC-DEMO-002)', category: 'Statutory registers', date: '2026-08-02', meetingId: 'demo-mtg-2', obligationIds: ['OB-POST-004'],
  body: 'Record of share certificates for 5,000 equity shares each, issued under the signature of two directors. Certificate images are not part of the sample.'}
].map(d => ({...d, companyId: CO}));

/* [obligation, completed on, evidence meeting, optional due date to pick a cycle]. The activity key is
   resolved through the app's existing schedule, so the completion attaches to the real computed activity. */
const COMPLETED = [
 ['OB-INC-001', '2026-05-28'], ['OB-INC-002', '2026-05-26'], ['OB-INC-003', '2026-06-12'], ['OB-INC-004', '2026-06-12'],
 ['OB-INC-005', '2026-06-12'], ['OB-INC-006', '2026-06-12'],
 ['OB-POST-001', '2026-07-08', 'demo-mtg-1'], ['OB-POST-002', '2026-07-08', 'demo-mtg-1'], ['OB-POST-004', '2026-08-02', 'demo-mtg-2'],
 ['OB-ANN-001', '2026-10-14', 'demo-mtg-3', '2026-12-31']
];

const COLS = ['companies', 'directors', 'shareholders', 'meetings', 'documents'];
const tag = r => ({...structuredClone(r), sample: true, seed: SEED_ID});
const isTagged = r => !!r && r.seed === SEED_ID;

window.createSeedService = function (ctx) {
 const fail = m => { throw new Error('Integrity check failed: ' + m); };

 function status() {
  const S = ctx.getState(), counts = {};
  COLS.forEach(k => counts[k] = (S[k] || []).filter(isTagged).length);
  counts.completions = Object.keys((S.done || {})[CO] || {}).length;
  return {loaded: counts.companies > 0, partial: counts.companies === 0 && COLS.some(k => counts[k]), counts, meta: S.sampleMeta || null, companyId: CO};
 }

 // removes every record created by this seed (including leftovers of an interrupted run); nothing else
 function purge(N) {
  const ids = new Set(N.companies.filter(isTagged).map(c => c.id)); ids.add(CO);
  COLS.forEach(k => N[k] = (N[k] || []).filter(r => !isTagged(r) && !(k !== 'companies' && ids.has(r.companyId))));
  ids.forEach(id => delete N.done[id]);
  delete N.sampleMeta;
 }

 // referential integrity across the whole staged state
 function check(N) {
  const obs = ctx.obligationIds;
  for (const k of COLS) { const seen = new Set(); for (const r of N[k]) { if (!r.id) fail(`${k} record without id`); if (seen.has(r.id)) fail(`duplicate ${k} id ${r.id}`); seen.add(r.id); } }
  const co = new Set(N.companies.map(c => c.id)), dir = new Set(N.directors.map(d => d.id)), mtg = new Set(N.meetings.map(m => m.id));
  for (const k of ['directors', 'shareholders', 'meetings', 'documents']) for (const r of N[k]) if (!co.has(r.companyId)) fail(`${k} ${r.id} points to a missing company`);
  for (const s of N.shareholders) if (s.directorId && !dir.has(s.directorId)) fail(`shareholder ${s.id} points to a missing director`);
  for (const m of N.meetings) {
   for (const a of [m.chair, ...(m.attendees || [])]) if (a && !dir.has(a)) fail(`meeting ${m.id} names a missing director`);
   for (const o of [...(m.obligationIds || []), ...(m.resolutions || []).flatMap(r => r.obligationIds || [])]) if (!obs.has(o)) fail(`meeting ${m.id} cites unknown obligation ${o}`);
  }
  for (const d of N.documents) {
   if (d.meetingId && !mtg.has(d.meetingId)) fail(`document ${d.id} points to a missing meeting`);
   if (d.resolution && !N.meetings.find(m => m.id === d.meetingId)?.resolutions.some(r => r.no === d.resolution)) fail(`document ${d.id} cites a missing resolution`);
   for (const o of d.obligationIds || []) if (!obs.has(o)) fail(`document ${d.id} cites unknown obligation ${o}`);
  }
  for (const [cid, m] of Object.entries(N.done)) {
   const c = N.companies.find(x => x.id === cid);
   if (!c) { if (cid === CO) fail('completion records for a missing sample company'); continue; }   // stale genuine entries are left alone
   if (isTagged(c)) for (const k of Object.keys(m)) if (!obs.has(k.split('|')[0])) fail(`completion ${k} cites an unknown obligation`);
  }
 }

 function load() {
  try {
   const S = ctx.getState(), st = status();
   if (st.loaded) return {ok: true, changed: false, message: 'Sample data is already loaded. Nothing was added.'};
   const N = structuredClone(S);
   COLS.forEach(k => N[k] ||= []); N.done ||= {};
   purge(N);                                   // clears leftovers so a reload never duplicates
   if (N.companies.some(c => c.id === CO)) fail('a non-sample company already uses the sample id');
   const c = tag(COMPANY);
   N.companies.push(c);
   N.directors.push(...DIRECTORS.map(tag)); N.shareholders.push(...SHAREHOLDERS.map(tag));
   N.meetings.push(...MEETINGS.map(tag)); N.documents.push(...DOCS.map(tag));
   const acts = ctx.plan(c), done = {};
   for (const [ob, on, , due] of COMPLETED) {
    if (!ctx.obligationIds.has(ob)) fail(`unknown obligation ${ob}`);
    const cand = acts.filter(a => a.o.obligation_id === ob && !/\|(na|oos|after)$/.test(a.key));
    const a = due ? cand.find(x => x.due && ctx.iso(x.due) === due) : (cand.filter(x => x.due).sort((x, y) => x.due - y.due)[0] || cand[0]);
    if (due && !a) fail(`no ${ob} activity due ${due}`);
    done[a ? a.key : `${ob}|once`] = on;
   }
   N.done[c.id] = done;
   N.sampleMeta = {seed: SEED_ID, loadedAt: new Date().toISOString(), prevCurrent: S.current ?? null, simulated: true};
   N.current = c.id;
   check(N);
   ctx.commit(N);                              // one atomic write; if it throws, nothing has changed
   return {ok: true, changed: true, message: 'Sample data loaded. You are now viewing Nexora Technologies (demo).'};
  } catch (e) { return {ok: false, changed: false, message: 'Sample data could not be loaded. Nothing was changed. ' + e.message}; }
 }

 function remove() {
  try {
   const S = ctx.getState(), st = status();
   if (!st.loaded && !st.partial && !S.sampleMeta) return {ok: true, changed: false, message: 'There is no sample data to remove.'};
   const N = structuredClone(S);
   COLS.forEach(k => N[k] ||= []); N.done ||= {};
   const prev = S.sampleMeta?.prevCurrent;
   purge(N);
   if (!N.companies.some(c => c.id === N.current)) N.current = N.companies.some(c => c.id === prev) ? prev : (N.companies[0]?.id ?? null);
   check(N);
   ctx.commit(N);
   return {ok: true, changed: true, message: 'Sample data removed. Your own records were not touched.'};
  } catch (e) { return {ok: false, changed: false, message: 'Sample data could not be removed. Nothing was changed. ' + e.message}; }
 }

 return {SEED_ID, NOTE, status, load, remove};
};
})();
