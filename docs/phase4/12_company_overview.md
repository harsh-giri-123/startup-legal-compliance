# Company Overview (founder-first redesign)

`#company` used to be "Company profile", a page of every company field plus a financial table. It is now **Company Overview**. The page shows what a founder needs, asks only for what is missing, and keeps everything else one click away.

The whole change is in the browser (`site/phase2.js`, `VIEWS.company`, and the CSS in `site/index.html`). **There is no change to APIs, the schema, the applicability engine, classification, thresholds, obligation generation, permissions or tenancy.**

## Page structure

1. **Header:** "Company Overview", with the supporting text and *Edit company details* (the existing edit dialog).
2. **Company identity card:** name, company type, incorporation date, industry, registered office (city and state) and financial year end.
   - A missing value shows as *Not added*.
   - The card carries a **status** worked out from real data:
     - **Action required:** the company has no assessment yet (the questions about the company aren't finished).
     - **Information required:** the latest assessment lists missing information (figures, questions or profile fields), or a mandatory detail is missing (CIN once incorporated, registered office, paid-up capital).
     - **Profile looks good:** none of the above.
   - *Verification pending* is never shown. The platform holds no company-verification data, and the status is not invented.
3. **A little information needed:** shown only when something is missing. What appears comes from `missing_information` in the latest assessment, which lists the exact facts the rules engine could not decide without.
   - *Add your financial information*, with the years and the number of figures needed.
   - *Answer N questions*, which opens the questionnaire at the first unanswered one.
   - *Complete your directors' details*.
   - *Add your incorporation date* or paid-up capital.
4. **Your company setup:** one row each for company details, directors and shareholders, financial information, questions about the company, and company documents (optional). Each row has a plain status and opens the relevant page or dialog.
5. **View all company details** (collapsed): CIN, paid-up and authorised capital, the full registered office, the company classification (small company or not, worked out automatically), the per-year financial table with the existing Add, Edit and Remove actions, and links to the questionnaire answers and the applicability assessment.
   - **Remove this company** has moved here from the bottom of the page. It is shown only with the `company.delete` permission and never for sample companies, and it keeps its confirmation. Organisation settings also has *Archive*.

## Guided financial information

*Add information* opens a short guided form for **one financial year**:

1. **This year:** did the company earn revenue? The choices are no revenue yet, yes, or figures not available yet. The answer already on record is pre-selected.
2. **Financial details:** only the figures the assessment is missing for that year, chosen from turnover, other income, net profit or loss, net worth, and reserves and surplus.
3. **Capital and borrowing:** paid-up capital (only if the company record has none; it is saved to the company), and highest bank borrowing, bank borrowings at year end and deposits, again only if they are missing.
4. **Review:** every answer, with *Edit*, and *Save information*.

A step with nothing to ask is skipped.

- Each field explains the term in plain language and shows `₹`, with the amount in words (for example "₹25 lakh").
- Whole rupees only. Negatives are accepted only for net profit, net worth and reserves.
- A figure left blank stays marked as needed.
- Answers are kept while the browser tab is open, including after the dialog is closed. There is no server-side draft.

Saving uses the existing `PUT /api/companies/{id}/financials/{fy}` (and `PUT /api/companies/{id}` for paid-up capital). Both reassess as before.

**Figures already on record for the year are sent back unchanged.** A year marked as estimates stays marked as estimates.

## Bug fixed in passing

The existing per-year *Edit* dialog did not show paid-up capital for the year, outstanding borrowings or employee count, and every save cleared them. It now sends their current values back.

## Founder and administrator separation

- The overview has no administrator controls.
- The administration pages (company assessments, rule execution and review, background jobs) stay separate, under platform roles that the server checks on every call.
- *Edit company details*, *Add information* and the per-year actions appear only with `company.update`. The server still enforces every permission, as before.

## Tests

- `tests/browser/run_company_test.sh`, end to end, 44 checks: the header, identity card and status, only the needed figures asked, validation, the review, earlier figures kept, the details section, removal moved and still confirmed, the edit form, and no overflow at 390px.
- `tests/browser/account_test.js` now opens *View all company details* before checking the per-year table.
