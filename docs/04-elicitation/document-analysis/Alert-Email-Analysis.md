# Alert email analysis (DOC-01 Meezan, DOC-02 NayaPay, DOC-03 Askari)

Source: one team member's inbox, about 300 alert emails from Jun to Nov 2026, read with consent on 12 Nov 2026.
Redacted samples of every format are in `backend/tests/fixtures/alerts/` (names, account digits,
transaction IDs and phone numbers replaced). Real emails are never committed.

## Meezan Bank (DOC-01) · `no-reply@meezanbank.com`

| Type | Count seen | Money? | Fields available |
|---|---|---|---|
| Debit Transaction Alert | 15 | Out | amount, own account (xxx last 4), beneficiary name (often abbreviated, e.g. "T.USER"), date, time (minute), fee |
| Same debit format with **no subject** | 8 | Out | same; must be classified from the body |
| Credit Transaction Alert | 5 | In | amount, own account, **sender** (in a field labelled "Beneficiary"), sender bank from the IBAN code |
| Transaction Alert | 1 | Out | amount and time only |
| Mobile App Login Alert | 21 | No | ignored |
| OTP Alert | 2 | No | **contains a live OTP**: discarded |

No transaction ID and minute-level times: duplicates are matched by content; same-minute identical alerts go to review.

## NayaPay (DOC-02) · `service@nayapay.com`

| Type | Money? | Fields available |
|---|---|---|
| You sent | Out | recipient name, bank, last 4 digits, transaction ID, channel |
| You got | In | sender name, bank, last 4 digits / Raast ID, transaction ID |
| You spent (card POS / online) | Out | merchant, **merchant category**, card last 4, fee breakdown incl. FX |
| You spent (retail, Raast QR) | Out | merchant, merchant category |
| Cash withdrawal | Out | amount + ATM fee, ATM bank |
| Mobile top-up | Out | operator, **user's phone number** (not stored) |
| Reversal | In | **original transaction ID** (auto-linked) |
| Refund | In | merchant, original date |
| Failed international transaction fee | Out | fee |
| Card authorisation, frozen/unfrozen, insufficient funds, declined, limit notices | No | ignored |
| OTP to log in | No | **contains a live OTP**: discarded |

## Askari Bank (DOC-03)

| Sender | Type | Money? |
|---|---|---|
| `askari.inet@` | Raast Fund Transfer: sender and beneficiary name, bank, masked IBAN, reference, purpose | Out |
| `askari.inet@` | Login, password change, device registration | No, ignored |
| `askari.dobapp@` | Account opening **with plain-text username and password** | No, discarded and never processed |
| `dobc@`, `updates@` | Documents, marketing | No, not accepted |

## Requirements this produced

- Counterparties identified by bank + last digits and remembered (SRS 4.14).
- Automatic pairing of transfers between the user's own accounts (REQ-CPY-05).
- Reversals linked to the original payment (REQ-IMP-10); fees stored separately (REQ-IMP-09).
- Exact-sender and subject allow-lists, OTP discard, storage guard, log scrubbing (REQ-ING-03, -08 to -10).
- Askari added as a third supported source (REQ-IMP-01).
