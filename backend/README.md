# Tally backend

FastAPI service that owns the ledger: accounts, pots, transactions, imports, the review inbox,
previews and reconciliation. Requirement IDs in comments (e.g. `REQ-LED-04`) refer to
`docs/03-srs/SRS-v1.0.docx`.

## Run locally

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env               # macOS/Linux: cp .env.example .env
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API (register, then click **Authorize** and paste the token).

## Tests

```bash
pytest
```

304 tests: ledger invariants, auth and per-user isolation, CSV/JSON/email import, parsers for every
real alert format (redacted fixtures in `tests/fixtures/alerts/`), counterparties, own-transfer pairing,
reversals, OTP protection (canary + fuzzing) and attack-style API tests. See `docs/security/email-privacy.md`.

## How the ledger works

| Concept | Rule |
|---|---|
| Money | Stored as integer **paisa** (PKR 249.50 = 24950). The API takes and returns PKR strings like `"249.50"`. Never floats. |
| Journal | Every balance change is a `JournalEntry` with `Posting`s. Balances are the sum of postings, never stored. |
| Invariant | In every entry, account postings and pot postings sum to the same amount, so **total in accounts = total in pots**, always. Unbalanced entries are refused. |
| System pots | Every user has **Pending** (transactions waiting for a purpose) and **Unallocated** (money not yet given a purpose). |
| Transaction | An imported/manual movement posts to its account and to Pending. Assigning it moves the amount from Pending to a pot. |
| Own transfer | The outgoing and incoming legs cancel out in Pending; no pot changes. A manual `/transfers` call moves money between accounts directly. |
| Corrections | Entries are append-only. Undo = a reversing entry (`/transactions/{id}/unassign`, `/entries/{id}/reverse`). |
| Idempotency | Write endpoints accept an `operation_id`; repeating it returns the original result without posting again. Imports are also deduplicated by bank reference or content fingerprint. |
| Protected pots | Moving money out returns **409 `protected_pot_confirmation_required`** with the resulting balance; resend with `confirm_protected: true`. |

## Main endpoints

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`, `DELETE /auth/me` |
| Accounts and pots | `GET/POST /accounts`, `GET/POST /pots`, `PATCH /pots/{id}`, `GET /summary` |
| Money movements | `POST /transfers`, `POST /reallocations`, `POST /entries/{id}/reverse` |
| Transactions | `GET/POST /transactions`, `POST /transactions/{id}/assign`, `/unassign`, `/reassign` |
| Import | `POST /imports/records` (JSON), `POST /imports/csv`, `POST /imports/email` (paste one alert email) |
| Counterparties | `GET /counterparties`, `PATCH /counterparties/{id}`, `POST /counterparties/{id}/merge` |
| Settings | `PATCH /auth/me` (full name, AI opt-in), `GET /settings/forwarding-filters` |
| Review | `GET /review`, `POST /review/{id}/resolve` |
| Tools | `GET /preview/spend?pot_id=&amount=`, `POST /reconciliations` |

### CSV format (manual import)

```
date,amount,direction,account,counterparty,reference
2026-11-10T13:05:00,450,debit,1234,Cafe,FT001
```

`direction`: debit/out or credit/in. `account`: the account identifier (e.g. last 4 digits) or its exact name.
Times without a timezone are treated as Pakistan time. Bad rows go to the review inbox instead of being guessed.

## Bank alerts

Supported senders (exact addresses only) and every format seen in real inboxes:
`no-reply@meezanbank.com`, `service@nayapay.com`, `askari.inet@askaribank.com.pk`
(details: `docs/04-elicitation/document-analysis/Alert-Email-Analysis.md`).

- Set each account's `institution` (`meezan` / `nayapay` / `askari`) and last 4 digits so alerts match it.
- Set your `full_name` (`PATCH /auth/me`) so transfers to yourself ("T.USER") are recognised.
- **OTP / password emails are discarded unstored**; only a count is kept (`security_discards`).

## Not built yet

- Cloudflare Email Worker + signed ingestion endpoint (SRS 4.3), DKIM/ARC checks.
- Suggestions (LLM vs ML), rules, commitments and limits, summaries by period.
- Alembic migrations (tables are created on startup for now; required before production).
