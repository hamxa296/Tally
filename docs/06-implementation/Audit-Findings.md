# Edge-case audit, 18 November 2026

After an outside review flagged gaps, every write endpoint and the alert pipeline were probed with
edge-case inputs. Each finding below was reproduced first (a probe or test that failed), then fixed
with a regression test in `backend/tests/test_hardening.py` or `test_google_auth.py`.

## Findings and fixes

| ID | What was wrong | Impact | Fix |
|---|---|---|---|
| AF-01 | An email that reached Tally but was refused (wrong forwarder, failed sender check, unsupported bank) or crashed left no trace. On 17 Nov an Askari→Meezan transfer arrived and vanished, and the cause can't be proven after the fact. | Lost transactions with no way to notice | Every email that reaches a user is now logged (time, bank, outcome; never content) and shown under **Settings → Email forwarding → Recent emails**. A crash during processing becomes a Review item ("add it by hand") instead of being dropped. Failed sender checks log which check failed. |
| AF-02 | Two identical cash entries in the same minute (two Rs 50 teas) were merged into one. The duplicate check meant for bank alerts was also applied to typed-in entries. | Under-counted spending | Typed-in entries are only treated as duplicates when they are a retry of the same submit (same operation id). Alerts and CSV imports keep the content check. |
| AF-03 | Any date was accepted: 2031 or 1990. | A typo silently skews balances, summaries and payday maths | Dates must fall between 2000 and tomorrow (transactions, loan start, loan payments). A loan's due date can't be before its start. |
| AF-04 | Names made of spaces were accepted (an account called "   "). | Blank rows in lists | Names are trimmed and must not be empty (accounts, pots, people, loans, commitments). |
| AF-05 | A typed-in transfer could move more than an account held, leaving it negative. | Wrong balances from a typo | Refused with the amount Tally thinks the account holds and a pointer to Check balance. Bank alerts still always post. |
| AF-06 | Re-sorting a transaction into a pot id that doesn't exist crashed the server (500). | Error page instead of a message | Returns "Pot not found" (404). |
| AF-07 | There was no way to rename an account, fix the last digits alerts are matched on, or remove an old account. | A wrong digit meant every alert for that account was unmatched for good | Tap an account to rename it, change its digits, or archive it. Archiving needs the account empty, no pot kept in it and nothing left to sort. |
| AF-08 | Loan pairing links never expired. A link pasted in a group chat could be accepted by anyone, weeks later. | Wrong person linked to your loans | Links last 7 days; asking again issues a fresh one. |
| AF-09 | No way to recover a forgotten password. | Locked out of your own data | "Forgot password?" emails a 6-digit code (15 minutes, 5 tries, only a hash is stored, the answer never reveals whether an email has an account). Resetting signs out every other device. |
| AF-10 | Password sign-up doesn't verify the email, so someone could sign up with another person's Gmail first. When the real owner later used "Continue with Google" they landed in that account while the squatter still knew the password. | Squatter could watch the real owner's money | The first Google sign-in on an unverified account retires the old password and ends every session it opened. The owner is told to use Google or reset the password. |
| AF-11 | Sessions couldn't be revoked: a token stayed valid for 7 days whatever happened. | Nothing could sign out a stolen session | Tokens carry a version; password reset and AF-10 bump it, which signs out every device at once. |
| AF-12 | A test depended on today's date (written for 16 Nov) and started failing on 18 Nov. | False alarm in CI | The test now uses the current time. |
| AF-13 | Askari-to-Askari transfers arrive as "Internal Funds Transfer", which wasn't on the subject allow-list, so they were ignored as non-transactions (found 20 Nov). | A real transfer missing from Tally | The allow-list now accepts Internal, Raast, IBFT and Interbank funds transfers; a new fixture and test cover the Askari-to-Askari format. |

## Checked and found sound

Cross-user access (every id belongs-to check returned 404), amounts (zero, negative, 3 decimals,
letters, over a trillion), assigning the same transaction twice, splits that don't add up or have a
zero part, reallocating to the same pot, transferring to the same account, archiving a pot that
still holds money, changing system pots, paying a loan more than is owed, re-using a pairing link,
deleting a paired loan (the friend gets a notice), deleting a paired user's account (the friend keeps
their side, unlinked), rules with no condition, over-long text fields, and the payday maths for day
31 in short months. Replaying the 17 Nov emails through the parser and ledger on both SQLite and
Postgres posted and paired them correctly, so AF-01's root cause was outside the parser and ledger.

## Still open

- AF-01's original cause can't be confirmed retroactively; the new log will show it if it recurs.
- Password reset needs the inbox app password on the server (already set for alert polling) and
  outbound SMTP from Vercel; if sending fails the page says so rather than pretending a code went out.
