# Corporate event registry

Generated from `server/event_registry.py`, the single definition. Do not edit by hand. Regenerate with:

```
python3 -c "import sys;sys.path.insert(0,'.');from server import event_registry as ER;print(ER.markdown())" > docs/events/02_event_registry.md
```

Subscribers run in this order: Meetings & resolutions (`governance`), Compliance engine (`compliance`), Document module (`documents`), Notifications (`notifications`), Company history (`history`).

- **Meetings & resolutions** (`governance`): Links the meeting and resolution that approved the change, and the resolutions passed at a meeting.
- **Compliance engine** (`compliance`): Re-checks applicability (Phase 2 engine) and reconciles compliance tasks (Phase 3). Links the tasks this event triggered.
- **Document module** (`documents`): Makes the relevant document templates available for this record. Nothing is generated automatically.
- **Notifications** (`notifications`): Tells the people who can see this company what happened (in-app; e-mail where they turned it on).
- **Company history** (`history`): Adds the event to the company's compliance history.

## Active event types

| Event type | Code | Category | Source module / record | Confirmation | Legal effect | Subscribers | Templates | Reversal |
|---|---|---|---|---|---|---|---|---|
| `director_appointed` – Director appointed | DIRECTOR_APPOINTMENT_EFFECTIVE | Directors | Directors / `director_event` | yes | yes | governance, compliance, documents, notifications, history | TPL-DIR-APPT | not_supported: An effective appointment is not undone. Record the director's cessation (resignation) instead. |
| `director_resigned` – Director resigned | DIRECTOR_RESIGNATION_EFFECTIVE | Directors | Directors / `director_event` | yes | yes | governance, compliance, documents, notifications, history | TPL-DIR-RESIGN-ACK | not_supported: An effective resignation is not undone. Appoint the person again if they return. |
| `director_filing_recorded` – Director filing recorded | DIRECTOR_FILING_REPORTED | Directors | Directors / `director_event` | – | – | history | – | not_supported |
| `shareholder_added` – New shareholder added | SHAREHOLDER_ADDED | Shareholders | Share transaction ledger / `shareholder` | – | – | history | – | not_supported |
| `opening_balance_recorded` – Opening shareholding recorded | INITIAL_SHARE_ALLOTMENT_EFFECTIVE | Share capital | Share transaction ledger / `share_transaction` | – | yes | compliance, documents, notifications, history | TPL-SHARE-CERT | source_correction |
| `shares_allotted` – Shares allotted | SHARE_ALLOTMENT_EFFECTIVE | Share capital | Share transaction ledger / `share_transaction` | – | yes | governance, compliance, documents, notifications, history | TPL-ALLOTMENT, TPL-SHARE-CERT | source_correction |
| `shares_transferred` – Shares transferred | SHARE_TRANSFER_EFFECTIVE | Share capital | Share transaction ledger / `share_transaction` | – | yes | governance, compliance, documents, notifications, history | TPL-TRANSFER, TPL-SHARE-CERT | source_correction |
| `shareholding_corrected` – Shareholding corrected | SHAREHOLDING_CORRECTED | Share capital | Share transaction ledger / `share_transaction` | – | yes | compliance, notifications, history | – | source_correction |
| `shares_reversed` – Share transaction reversed | SHARE_TRANSACTION_REVERSED | Share capital | Share transaction ledger / `share_transaction` | – | yes | compliance, notifications, history | – | not_supported |
| `meeting_scheduled` – Meeting scheduled | MEETING_SCHEDULED | Meetings | Meetings / `meeting` | – | – | documents | TPL-BOARD-NOTICE, TPL-AGENDA | source_cancel |
| `meeting_held` – Meeting held | MEETING_COMPLETED | Meetings | Meetings / `meeting` | – | – | governance, compliance, documents, notifications, history | TPL-MINUTES | not_supported |
| `meeting_cancelled` – Meeting cancelled | MEETING_CANCELLED | Meetings | Meetings / `meeting` | – | – | notifications | – | not_supported |
| `minutes_finalised` – Minutes approved | MINUTES_APPROVED | Meetings | Meetings / `meeting` | – | – | history | – | not_supported |
| `resolution_proposed` – Resolution proposed | RESOLUTION_PROPOSED | Resolutions | Resolutions / `resolution` | – | – | none | – | not_supported |
| `resolution_approved` – Resolution approved | RESOLUTION_APPROVED | Resolutions | Resolutions / `resolution` | – | – | governance, compliance, documents, notifications, history | TPL-BOARD-RES, TPL-SH-RES | not_supported |
| `resolution_rejected` – Resolution rejected | RESOLUTION_REJECTED | Resolutions | Resolutions / `resolution` | – | – | notifications | – | not_supported |
| `resolution_withdrawn` – Resolution withdrawn | RESOLUTION_WITHDRAWN | Resolutions | Resolutions / `resolution` | – | – | none | – | not_supported |
| `resolution_executed` – Resolution executed | RESOLUTION_EXECUTED | Resolutions | Resolutions / `resolution` | – | – | none | – | not_supported |

## Inactive (defined for later; creating one is refused)

| Event type | Label | Note |
|---|---|---|
| `director_appointment_proposed` | Director appointment proposed | legacy: rows recorded before schema v7 still display |
| `director_appointment_approved` | Director appointment approved | legacy: rows recorded before schema v7 still display |
| `auditor_appointed` | Auditor appointment | not yet raised by any module |
| `auditor_resigned` | Auditor resignation | not yet raised by any module |
| `registered_office_changed` | Registered office change | not yet raised by any module |
| `company_name_changed` | Company name change | not yet raised by any module |
| `financial_year_changed` | Financial year change | not yet raised by any module |
| `director_removed` | Director removal | not yet raised by any module |
| `director_kyc_changed` | Director KYC status change | not yet raised by any module |
| `shares_bought_back` | Share buyback | not yet raised by any module |
| `shares_cancelled` | Share cancellation | not yet raised by any module |

