# Email privacy and OTP protection

**Goal:** a user can forward bank alerts to Tally without any risk that Tally stores, logs,
shows or shares a one-time password (OTP), PIN, password or other login secret.

**Policy: fail closed.** If an email *might* contain a secret, the whole email is dropped before
anything is stored. Losing one real transaction is recoverable (the user adds it by hand and sees
a "discarded for safety" count); storing an OTP is not.

## What the inbox analysis showed (DOC-01 to DOC-03)

| Bank | Transaction alerts come from | Secrets seen | Same sender? |
|---|---|---|---|
| NayaPay | `service@nayapay.com` | "Your OTP to login without password" | **Yes.** OTPs and transactions share one address, so sender filtering alone is not enough |
| Meezan Bank | `no-reply@meezanbank.com` | "OTP Alert" with a live OTP (2 seen) | **Yes.** Same address as transactions |
| Askari Bank | `askari.inet@askaribank.com.pk` | account-opening email with a **plain-text password** | **No.** It came from `askari.dobapp@askaribank.com.pk` |

Marketing (`communications@info.meezanbank.com`, `updates@askaribank.com.pk`) and documents
(`dobc@askaribank.com.pk`) use other addresses as well.

## Defence in depth: 7 independent layers

Each layer works even if every other layer fails.

| # | Layer | Where | What it does | Status |
|---|---|---|---|---|
| 0 | **Narrow forwarding filter** | User's Gmail | Forward only exact sender addresses with transaction subjects; exclude OTP/PIN/password subjects. Most secrets never leave the user's inbox. | Setup guide below |
| 1 | **Inbox gate** | `app/services/mailbox.py`, `app/inbox.py` | Before any parsing: the +token must belong to a user; after Gmail's confirmation only that user's Gmail may forward; the bank's DKIM signature must pass (read only from the topmost Authentication-Results, which our Gmail adds). Every email is permanently deleted after processing. Nothing about a rejected email is stored or logged (SC-05). | Built |
| 2 | **Exact sender allow-list** | `app/parsers/*.py` | Only `service@nayapay.com`, `no-reply@meezanbank.com`, `askari.inet@askaribank.com.pk`. Look-alike domains and other bank addresses are refused. DKIM is checked in layer 1. | Built |
| 3 | **Secret detector before parsing** | `app/sensitive.py` | Runs on the raw and normalised email. Defeats disguises: HTML entities (double-encoded), tags splitting words, zero-width characters, fullwidth Unicode, `0TP`, `O.T.P`, `Pa ssword`, Urdu (او ٹی پی، پاس ورڈ). Also flags any 4-8 digit number next to "code", "PIN", "sign in". | Built |
| 4 | **Deny by default** | parsers | An email is only posted if it matches a known transaction template exactly. Everything else is ignored or sent to review; nothing is guessed. A real transaction email that also contains a code is dropped whole. | Built |
| 5 | **Database guard** | `app/db_guard.py` | SQLAlchemy `before_flush` hook re-checks every alert-derived text field and **refuses the write** (whole transaction rolls back) if it looks secret. Catches future bugs in layers 2-4. | Built |
| 6 | **Redaction + log scrubbing** | `app/sensitive.py`, `app/logging_filter.py` | Review-inbox text has IBANs, phone numbers, long IDs masked. Every log line is scrubbed; secret-looking lines are withheld entirely. API errors never echo the email back. | Built |
| 7 | **No raw email to the AI** | suggestion service | Prompts are built only from parsed fields (amount, merchant, date), never raw text. | Rule for F3 build |

What we **keep**: only parsed fields (amount, time, counterparty name, last 4 digits, merchant category).
What we **never keep**: email bodies of posted transactions, anything from a discarded email (not even the
subject or sender; only a counter), full account numbers, phone numbers.

## Gmail forwarding filters (Layer 0)

Users create these filters with "Forward it to: `<their Tally address>`".
NayaPay exclusions are subject-only because its footer mentions "OTP" in every email; Meezan and Askari can also exclude by body.
Each exclusion is negated on its own (`-subject:OTP -subject:PIN`), never as a group (`-subject:(OTP OR PIN)`): when Gmail
turns a search into a filter it drops that group's brackets, which turns the exclusions into matches.

**NayaPay**
```
from:(service@nayapay.com) subject:("You sent Rs" OR "You got Rs" OR "You spent Rs" OR "Cash withdrawal" OR "topped up" OR reversed OR "Refund for your transaction" OR "transaction fee") -subject:OTP -subject:password -subject:PIN -subject:code -subject:verification
```

**Meezan Bank (some debit alerts have no subject, so it matches body phrases instead)**
```
from:(no-reply@meezanbank.com) ("sent from your account" OR "received to your account" OR "has been debited") -OTP -"One Time Password" -subject:password -subject:PIN -subject:code
```

**Askari Bank**
```
from:(askari.inet@askaribank.com.pk) subject:("Raast Fund Transfer" OR "Funds Transfer") -OTP -password -PIN
```

The app serves these at `GET /settings/forwarding-filters`, for the banks the user has added.

## Tests (backend/tests)

| File | What it proves |
|---|---|
| `test_security_otp.py` | **Canary test:** 23 OTP styles × 6 senders (138 cases) pushed through ingestion; afterwards every text column of every table and all captured logs are searched for the canary code: never found. Fuzzing (Hypothesis, 300 random disguises per run). Real alerts aren't false positives. DB guard blocks secrets even if ingestion is bypassed. Logs withhold secret lines. Review text is redacted. |
| `test_parsers.py` | Only exact transaction senders accepted; look-alike domains (`service@nayapay.com.evil.com`) and other bank addresses (`askari.dobapp@`) refused. |
| `test_pentest.py` | Forged/expired/`alg=none` JWTs, tampered payloads, deleted-user tokens; IDOR on 11 endpoints; mass assignment; SQL/template/prompt-injection strings; attacker-controlled merchant text can't change amounts; 1 MB body limit; absurd amounts (`1e30`, `NaN`); security headers; CORS; endpoint never echoes an email. |

The fuzzer already caught a real gap during development ("Pa ssword" with a space), which is now fixed and
covered.

## Still to do (penetration testing roadmap)

| When | What | Tool |
|---|---|---|
| Every commit (CI) | Static analysis for Python security bugs | Bandit, Semgrep |
| Every commit (CI) | Known-vulnerable dependencies | pip-audit, npm audit |
| Every commit (CI) | Secrets accidentally committed | gitleaks |
| Inbox poller | Token, forwarder lock, DKIM (including forged headers lower in the message), fake Gmail confirmations, deletion, database outage | `tests/test_mailbox.py` |
| Before pilot | Automated scan of the deployed API | OWASP ZAP baseline + API scan |
| Before pilot | Manual test pass against OWASP API Security Top 10 | checklist |
| Before pilot | Red-team day: team members try to get an OTP stored or shown | manual |

## Honest limits

- No detector is perfect. A bank could invent a new wording we don't catch, which is why Layers 0, 1 and 5
  exist and why the policy is fail-closed.
- Tally can't stop a user from forwarding their whole inbox. The setup guide and Layer 1 mitigate this.
- Forwarded mail passes through the user's Gmail and Tally's Gmail inbox (deleted within about 5 minutes); Google is outside our control.
