# Tally: Implementation Status

As of 21 November 2026. Maps every SRS v2.6 feature (Section 4) to what is built and the automated tests that verify it.
SRS v1.5 Appendix D carries the same status. SC-06 and SC-07 (Scope Change Log v1.3) came from the team's first live use.

**Tests:**
- 599 backend tests. CI runs them on SQLite and again on PostgreSQL 16.
- 10 frontend unit tests.
- 36 end-to-end browser flows, each run on a phone and a desktop viewport (72 runs). Ask Tally runs against a fake Groq server (`frontend/e2e/fake-groq.mjs`).
- Edge-case audit (SC-14, `Audit-Findings.md`, AF-01 to AF-12): `tests/test_hardening.py`, `tests/test_google_auth.py`; e2e: account edit, forgot password.
- Reading an alert Tally couldn't read, inside Review (REQ-ING-15): `services/mailbox.readable_copy`, `GET /review/{id}/email`, `Review.tsx` EmailCopy; e2e: alert could not read.
- Ask Tally, typed or spoken (SC-15, SC-16, feature 4.16, REQ-AI-01 to -10): a chat; one JSON answer per message can hold several actions; questions about money answered from the ledger (`assistant._answer`); follow-ups correct the drafts. `services/assistant.py`, `routers/assistant.py`, `components/AskTally.tsx`; `tests/test_assistant.py` (20); e2e: sentence to draft, correction and question, voice note (fake microphone). Needs `TALLY_GROQ_API_KEY` on tally-api; without it the bar is hidden.
- Notifications (SC-17, feature 4.17, REQ-NOT-01 to -08): bell with unread count, Notifications page, Web Push sent after commit (`services/notify.py`, `routers/notifications.py`, `pages/Notifications.tsx`, Settings → Notifications); triggers in `mailbox.handle`, `ledger.assign_transaction` (limits), `peers` (friends) and the scheduler (`notify.tick`, due dates). `tests/test_notifications.py` (13, incl. real RFC 8291 encryption); e2e: the bell. Push needs the VAPID variables.
- Labels and spending reviews (SC-19, features 4.19 and 4.20, REQ-LBL-01 to -06, REQ-REP-01 to -06, REQ-AI-11, -12): `services/labels.py` (ready-made set, guessed from the payee, remembered per payee), `services/reports.py`, `routers/insights.py` (`/labels`, `/reports`), `pages/Summaries.tsx` (Spending), `components/Labels.tsx`; review notifications in `notify.digests` (9 pm, from the scheduler). `tests/test_labels_reports.py` (13); e2e: labels and the spending review, a new label offered everywhere, Ask Tally on spending.
- Faster start (SC-20, NFR-PRF-04): `GET /home` replaces about fifteen requests; `lib/data.ts` keeps loaded data in memory and the last Home on the device (cleared on sign-out); the saved user skips the wait for `/auth/me`; screens load their code when opened (main bundle 145 KB → 90 KB gzipped). Can I afford it? and Check balance left Home (Check balance is on Accounts).
- From the second interviews and the questionnaire (SC-22; INT-06 to INT-08, QST-01 with 14 valid responses, 50 scripted ones excluded): only ask when unsure (REQ-SUG-10, `services/autosort.is_sure`, sorted as the alert arrives in `notify.after_alert`); split a bill with friends (REQ-REV-12, `splits.Part.person`, `components/Split.tsx` With friends); claims (REQ-LON-15, `Loan.kind`); a reminder message for what is owed (REQ-LON-16, `pages/Loans.tsx` ShareOwed); weekly and per-label limits (REQ-PRT-06, `budget.spent(label_id=)`); repeating bills (REQ-PRT-07, `services/bills.paid`); payees that look like monthly bills (4.13, REQ-RCP-01 to -04, `bills.spot`, `GET /commitments/spotted`); next income date (REQ-AFF-06, `User.next_income_on`, `budget.next_income`). Migration `c3f8a2d6e714`. `tests/test_round_two.py` (15); e2e: second interviews.
- Spending export and uncluttered screens (SC-21, REQ-REP-07, NFR-QUA-09): `services/exports.py`, `GET /exports/{transactions|by_label|by_pot|by_month|all}?start=&end=`, `components/Export.tsx` (Export on the Spending page; share sheet on phones). Captions moved behind `InfoTip` (`components/ui.tsx`); Move money picks pots as tiles. `tests/test_exports.py` (5); e2e: spending exported as CSV.
- Installable app (SC-18, feature 4.18, REQ-PWA-01 to -04): `public/manifest.webmanifest`, `public/icons/`, `public/sw.js`, `lib/pwa.ts`, Settings → Install Tally. Checked in Chrome: installable with no errors, opens offline, push shows a notification; e2e: manifest, icons and service worker served.
- Guided tour for new users (NFR-QUA-08): `frontend/src/components/Tour.tsx`, 20 stops across every screen, shown once and replayable from Settings; e2e: tour.
- From interviews INT-01 to INT-05 (SC-08): suggestion modes with opt-in automatic sorting (REQ-SUG-09, `services/autosort.py`), daily safe-to-spend amount (REQ-AFF-05, `lib/allowance.ts`), quick cash entry (REQ-LED-13, `components/QuickCash.tsx`).
- Split payments (SC-09): one payment divided into parts, each with its own pot or loan (REQ-REV-06 to -08, `services/splits.py`, `components/Split.tsx`); one repayment can cover several loans.
- People, money to move and account-per-pot (SC-10): one stable person per name with netted loans and labels (REQ-LON-11 to -13, `services/loans.py`, `pages/Loans.tsx`); every pot has a home account and money in the wrong account becomes an "I've moved it" reminder (REQ-LED-14 to -16, `services/moves.py`, `components/Moves.tsx`); "Keep in account for now", "Not in a pot yet" naming, and Reversal only with an original (REQ-REV-09 to -11).
- Pots can't pay what they don't hold (SC-13): money out is refused from a pot that holds less, in sorting, re-sorting, splits, loans and cash; Review greys those pots out; rules and auto-sort leave such payments in Review (REQ-LED-17, `ledger.check_pots_cover`).
- Settle up in one payment (SC-12): paying the net owed to a person clears every open loan with them; Review suggests it first when the amount matches the net, and a linked person sees it as one "settled up" item with the money that moved and the cleared loans (REQ-LON-14, `loans.settle_plan`, `suggest.loan_repayment_guess`, `components/LoanSort.tsx`).
- Loans kept in step between linked users (SC-11): link a person once by link or QR code; after that every loan and repayment either side records appears on the other, marked To review on the Loans page (confirm, propose an amount, or remove); edits, deletes and unlinking reach the other side (REQ-P2P-01 to -06; `services/peers.py`, `pages/PairLink.tsx`, `pages/Loans.tsx`).
- CI also checks that the database migrations match the models.

| SRS | Feature | Priority | Status | Where | Verified by |
|---|---|---|---|---|---|
| 4.1 | User accounts and authentication | Must | Built | `routers/auth.py`, Sign in / Register screens | `test_api.py` (auth, rate limits per IP+email and per IP, delete), `test_pentest.py` (forged tokens, IDOR); e2e: login errors, delete account |
| 4.2 | Multi-account and pot ledger | Must | Built, incl. pot home accounts (REQ-LED-12, SC-06) | `services/ledger.py`; Home, Pots (grouped by account), Accounts | `test_ledger.py` (invariant, idempotency), `test_pots_transfers_loans.py`; e2e: accounts, pots, move money |
| 4.3 | Automatic email ingestion | Must | Built and live (SC-05 Gmail inbox; SC-07 Gmail push, posted 5 s after a real payment) | `services/mailbox.py`, `services/gmail_push.py`, `inbox.py`; Email forwarding screen | `test_mailbox.py` (tokens, forwarder lock, DKIM, deletion, DB outage, overlapping polls), `test_gmail_push.py` (signed pushes only, token encryption, watch renewal), `test_security_otp.py`; e2e: forwarding page |
| 4.4 | Alert parsing, validation and import | Must | Built (Meezan, NayaPay, Askari, CSV, JSON) | `parsers/`, `services/imports.py`; CSV import sheet | `test_parsers.py`, `test_ingest.py` |
| 4.5 | Categorisation suggestions | Must | Payee baseline and ML classifier (naive Bayes) built; LLM candidate pending (TBD-2) | `services/suggest.py`, `services/evaluate.py`; Review pre-selects | `test_suggest.py` (schema and evidence validation, safety flags, read-only, chronological evaluation); e2e: suggestion |
| 4.6 | Review inbox and reversible corrections | Must | Built | Review, Transactions detail (send back to Review, re-sort) | `test_ledger.py` (reassign, reversal); e2e: review, undo |
| 4.7 | Approved categorisation rules | Must | Built | `services/rules.py`; Rules page, Save as rule | `test_rules.py` (conditions, priority, loan and protected-pot safety, API); e2e: save as rule |
| 4.8 | Protected pots, commitments and limits | Must | Built | `services/budget.py`; Bills & limits page, pot limit bars, Home warnings | `test_budget.py` (80%/100% levels, what counts as spending, daily vs monthly); e2e: protected pot confirmation, bills and limits |
| 4.9 | Affordability preview and summaries | Must | Built | Can I afford it? (limits and bills due in 30 days), Summaries (day, week, month) | `test_budget.py` (preview is read-only); e2e: afford, bills and limits |
| 4.10 | Balance reconciliation | Must | Built | Check balance | `test_ledger.py`; e2e: balance adjustment |
| 4.11 | Limited conversational correction | Should | Not started | Needs the LLM decision (TBD-2) | – |
| 4.12 | Personal loans and repayments | Should (SC-06) | Built: loan register for borrowed and lent money, repayments, amount owed shown on its pot; sorting as a loan asks for details and records the loan (REQ-LON-09); repayments guessed from open loans (REQ-LON-10) | `services/loans.py`, `routers/loans.py`, `services/suggest.py`; Loans page, Review loan details | `test_pots_transfers_loans.py` (register, repayments, owed per pot, loan sorting, guesses, older loans); e2e: loans, loan details and repayment guess |
| 4.13 | Recurring-pattern suggestions | Should (raised by SC-22) | Built (SC-22) | `services/bills.py` (`spot`, `dismiss`); Bills & limits shows payees that look monthly | `test_round_two.py`; e2e: second interviews |
| 4.16 | Ask Tally | Should | Built (SC-15, SC-16) | `services/assistant.py`; Ask Tally chat from Home | `test_assistant.py`; e2e: Ask Tally (3 flows) |
| 4.17 | Notifications | Must | Built (SC-17) | `services/notify.py`; bell, Notifications page, Settings | `test_notifications.py`; e2e: the bell |
| 4.19 | Labels | Must | Built (SC-19) | `services/labels.py`; pickers in cash, Review, Transactions, Ask Tally; Settings → Labels | `test_labels_reports.py`; e2e: labels |
| 4.20 | Spending reviews | Must | Built (SC-19, SC-21) | `services/reports.py`, `services/exports.py`; Spending page, Home week card, review notifications, CSV export | `test_labels_reports.py`, `test_exports.py`; e2e: spending review, CSV export |
| 4.18 | Installable app | Should | Built (SC-18) | `public/sw.js`, `public/manifest.webmanifest`, `lib/pwa.ts` | e2e: install files served |
| 4.14 | Counterparties and own-transfer detection | Must | Built, incl. pot moves on own transfers (REQ-CPY-06 to -08, SC-06) and both sides required for an own transfer, with late alerts matched to the side Tally recorded (REQ-CPY-09, -10) | `services/counterparties.py`, `ingest.py`, `ledger.move_transfer_pots`; Review transfer card | `test_ingest.py`, `test_pots_transfers_loans.py`; e2e: transfer pot question, transfer with no alert from the other account |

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
| TBD-3: confirm bank DKIM survives Gmail forwarding | Done for Meezan Bank and NayaPay (14 Nov). Askari: its first live alert. |
| TBD-5: interviews and questionnaire | Team. Then SRS sources get updated. |
| 4.11 conversational correction, 4.13 recurring patterns | After TBD-2; both are lower priority (Should/Could). |
