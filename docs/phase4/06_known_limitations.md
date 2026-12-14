# Phase 4 – Known limitations

1. **Templates are not yet professionally approved.** All 11 are "Under legal review" until a qualified reviewer approves them in Admin → Template review (see criterion 20).
2. **Governance rules are not yet professionally reviewed.** Quorum and notice rules were read from the Act but have not been reviewed by a Company Secretary (`legal_review_status = Pending`). A company's Articles can raise the quorum. Quorum is evaluated only after the company confirms its Articles. Video-conference attendance at general meetings is always manual review.
3. **No automatic share backfill.** Existing share counts become a ledger only when the founder clicks "Confirm as opening shareholding". Percentage-only records must be converted to share counts by the founder.
4. **Limited share types.** No partly-paid shares, buy-backs, bonus or split mechanics, convertible instruments, or ESOP vesting. An allotment with an issue method the KB does not cover gets a "check with your Company Secretary" note and no task.
5. **No beneficial ownership.** Significant beneficial ownership (BEN-1/2) and nominee declarations are not modelled.
6. **Notices are not sent.** The platform prepares documents. It does not send notices or collect e-signatures. "Notice sent" is the user's own record.
7. **Interested directors.** Agenda items marked as involving interested directors switch quorum to manual review. Disclosure forms (MBP-1) are not generated.
8. **Personal details not collected.** Date of birth, residential address and identity documents of directors are not collected (by design).
9. **Static mode.** The artifact's static mode does not include Phase 4. Phase 4 needs the server.
10. **Storage.** Generated and uploaded documents use the Phase 3 storage on disk (`<db dir>/evidence`, mode 0600). They are not encrypted at rest. Back them up with the database.

## Share ledger

See `08_share_ledger.md` section 9. In short:

- buybacks and cancellations are not available yet;
- reports are not a certified register of members;
- approvals are recorded, not verified;
- the single-writer SQLite lock is the concurrency control.
