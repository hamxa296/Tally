# Tally: Implementation Status

As of 13 November 2026. Maps every SRS v1.4 feature (Section 4) to what is built and the automated tests that verify it.
The traceability matrix in the SRS (Appendix C) will be updated from this table in the next SRS revision.

**Tests:**
- 384 backend tests. CI runs them on SQLite and again on PostgreSQL 16.
- 3 frontend unit tests.
- 8 end-to-end browser flows, each run on a phone and a desktop viewport (16 runs).
- CI also checks that the database migrations match the models.

| SRS | Feature | Priority | Status | Where | Verified by |
|---|---|---|---|---|---|
| 4.1 | User accounts and authentication | Must | Built | `routers/auth.py`, Sign in / Register screens | `test_api.py` (auth, rate limits per IP+email and per IP, delete), `test_pentest.py` (forged tokens, IDOR); e2e: login errors, delete account |
| 4.2 | Multi-account and pot ledger | Must | Built | `services/ledger.py`; Home, Pots, Accounts | `test_ledger.py` (invariant, idempotency); e2e: accounts, pots, move money |
| 4.3 | Automatic email ingestion | Must | Built (SC-05: Gmail inbox) | `services/mailbox.py`, `inbox.py`; Email forwarding screen | `test_mailbox.py` (tokens, forwarder lock, DKIM, deletion, DB outage), `test_security_otp.py`; e2e: forwarding page. Open: TBD-3 live DKIM check |
| 4.4 | Alert parsing, validation and import | Must | Built (Meezan, NayaPay, Askari, CSV, JSON) | `parsers/`, `services/imports.py`; CSV import sheet | `test_parsers.py`, `test_ingest.py` |
| 4.5 | Categorisation suggestions | Must | Payee baseline and ML classifier (naive Bayes) built; LLM candidate pending (TBD-2) | `services/suggest.py`, `services/evaluate.py`; Review pre-selects | `test_suggest.py` (schema and evidence validation, safety flags, read-only, chronological evaluation); e2e: suggestion |
| 4.6 | Review inbox and reversible corrections | Must | Built | Review, Transactions detail (send back to Review, re-sort) | `test_ledger.py` (reassign, reversal); e2e: review, undo |
| 4.7 | Approved categorisation rules | Must | Built | `services/rules.py`; Rules page, Save as rule | `test_rules.py` (conditions, priority, loan and protected-pot safety, API); e2e: save as rule |
| 4.8 | Protected pots, commitments and limits | Must | Built | `services/budget.py`; Bills & limits page, pot limit bars, Home warnings | `test_budget.py` (80%/100% levels, what counts as spending, daily vs monthly); e2e: protected pot confirmation, bills and limits |
| 4.9 | Affordability preview and summaries | Must | Built | Can I afford it? (limits and bills due in 30 days), Summaries (day, week, month) | `test_budget.py` (preview is read-only); e2e: afford, bills and limits |
| 4.10 | Balance reconciliation | Must | Built | Check balance | `test_ledger.py`; e2e: balance adjustment |
| 4.11 | Limited conversational correction | Should | Not started | Needs the LLM decision (TBD-2) | – |
| 4.12 | Personal loans and repayments | Could | Built (read-only balances) | `services/loans.py`; "Money people owe you" | `test_budget.py::test_loans_outstanding_per_person` |
| 4.13 | Recurring-pattern suggestions | Could | Not started | – | – |
| 4.14 | Counterparties and own-transfer detection | Must | Built | `services/counterparties.py`, `ingest.py` | `test_ingest.py` |

## Non-functional highlights

- **Security:**
  - OTP/password emails are discarded unread, enforced by a fail-closed detector, a database guard and log scrubbing (`docs/security/email-privacy.md`).
  - Every route is scoped to the signed-in user.
  - The login rate limit is keyed per IP+email, so one person can't lock out others on the same network.
  - The scheduler endpoint is hidden behind a secret.
- **Money:** amounts are integer paisa end to end; the frontend never does float arithmetic on balances.
- **Time:** stored in UTC, shown in Pakistan time; the API always sends explicit UTC offsets.
- **Hosting:** Vercel plus Supabase/Neon free tiers, with capacity measured for 500 users (`docs/05-deployment`).

## Open items

| Item | Needs |
|---|---|
| TBD-2: choose the LLM or ML classifier for suggestions | Team decision. The evaluation harness (`python -m scripts.evaluate_suggestions`) is ready to compare candidates against the payee baseline on 150+ labelled records. |
| TBD-3: confirm bank DKIM survives Gmail forwarding | One real forwarded alert per bank after deployment. |
| TBD-5: interviews and questionnaire | Team. Then SRS sources get updated. |
| 4.11 conversational correction, 4.13 recurring patterns | After TBD-2; both are lower priority (Should/Could). |
