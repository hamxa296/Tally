// SRS content as data. Source codes are defined in Section 1.2 / Appendix E.
module.exports.features = [
  {
    id: '4.1', name: 'User Accounts and Authentication', area: 'AUTH', priority: 'High (Must)', trace: 'SC-02; O1, O5',
    desc: 'Because Tally is hosted (SC-02), each user registers and signs in to a private workspace. No user can see or change another user\'s data. This feature is new relative to the Scope Document and is introduced by change request SC-02.',
    stim: [
      'User opens Tally for the first time → system shows Register and Sign in options.',
      'User registers with email and password → system creates an empty workspace and signs the user in.',
      'User selects Delete my data in Settings and confirms → system permanently removes the workspace and signs the user out.',
    ],
    reqs: [
      ['The system shall allow a user to register with an email address and a password of at least 8 characters.', 'SCL SC-02; BRN-01'],
      ['The system shall store passwords only as salted hashes produced by a slow password-hashing algorithm (bcrypt or Argon2).', 'SCL SC-02; FSR 4.3'],
      ['The system shall issue an authenticated session on sign-in that expires after 7 days of inactivity, and shall let the user sign out, ending the session.', 'SCL SC-02; BRN-01'],
      ['The system shall scope every data request to the authenticated user; a request for a resource owned by another user shall return "not found".', 'SCL SC-02; FSR 4.3'],
      ['The system shall let a user permanently delete their account and all associated data after an explicit confirmation step.', 'SCP 3 (pilot participants); FSR 4.3; SCL SC-02'],
      ['The system shall limit repeated failed sign-in attempts from the same client (at most 10 per 15 minutes).', 'BRN-01'],
    ],
  },
  {
    id: '4.2', name: 'Multi-Account and Pot Ledger', area: 'LED', priority: 'High (Must)', trace: 'F1; O1, O4',
    desc: 'Accounts record where money physically sits (bank, wallet, cash). Pots record what money is for. Both are views of the same PKR total. The ledger is the core of Tally and must stay consistent under every operation.',
    stim: [
      'User adds an account with an opening balance → system adds the amount to the account and to the Unallocated pot.',
      'User moves PKR 2,000 from Account A to Account C → both account balances change; combined balance and all pots stay unchanged.',
      'User moves PKR 1,000 from Clothing to Everyday → both pot balances change; no account balance changes.',
    ],
    reqs: [
      ['The system shall let the user create, rename and archive accounts of type bank, wallet or cash, each with an opening balance in PKR and an as-of date.', 'SCP F1, O1; CMP-01'],
      ['The system shall support at least three active accounts per user and display the combined balance of all active accounts.', 'SCP F1, O1'],
      ['The system shall let the user create, rename and archive pots, and shall provide two system pots that cannot be deleted: Unallocated and Pending.', 'SCP F1, 1.3; FSR 3.1'],
      ['The system shall maintain the invariant that the sum of all account balances equals the sum of all pot balances (including Unallocated and Pending) after every committed operation.', 'SCP O1, O4; FSR A.1'],
      ['A purchase shall reduce the paying account and the assigned pot by the same amount.', 'FSR A.1; SCP 4.1'],
      ['A transfer between two of the user\'s own accounts shall change neither the combined balance nor any pot balance.', 'FSR A.1; SCP 4.1'],
      ['A reallocation between pots shall change no account balance.', 'SCP F1'],
      ['Incoming money (income or refunds) shall increase the receiving account and be placed in Pending until assigned to a pot.', 'SCP 1.2; FSR 3.1'],
      ['Every operation that changes more than one balance shall be executed in a single database transaction; on failure no partial change shall remain.', 'SCP F1, O4; FSR R3'],
      ['All monetary amounts shall be stored as integer paisa (1 PKR = 100 paisa); floating-point arithmetic shall not be used for money.', 'BRN-01'],
      ['Amounts entered or received shall be plain decimal numbers with at most 2 decimal places and at most 13 digits before the point; exponents, NaN, Infinity and other forms shall be rejected.', 'BRN-02; FSR R3'],
    ],
  },
  {
    id: '4.3', name: 'Automatic Email Ingestion', area: 'ING', priority: 'High (Must)', trace: 'F2 (as amended by SC-03); O2',
    desc: 'The user sets up a filter in their own Gmail that forwards Meezan Bank, NayaPay and Askari Bank alert emails to a personal Tally ingestion address (tally.inbox+<token>@gmail.com). All addresses deliver to one inbox owned by the project; the backend reads it over IMAP when a scheduler calls it, processes each message and deletes it. Tally never reads the user\'s own mailbox.',
    stim: [
      'User opens Settings → Email forwarding → system shows the user\'s ingestion address and step-by-step setup instructions for Gmail.',
      'Mail provider sends a forwarding-confirmation email to the ingestion address → system shows the confirmation code or link to the user.',
      'A forwarded bank alert arrives → system verifies it, parses it and posts the transaction (see 4.4), or routes it to the review inbox.',
    ],
    reqs: [
      ['The system shall generate for each user a unique ingestion address whose identifying part contains at least 128 bits of randomness, and shall let the user regenerate it.', 'SCL SC-03'],
      ['The system shall detect forwarding-confirmation emails sent by the mail provider and display the confirmation code or link to the owning user.', 'SCL SC-03; BRN-01'],
      ['The system shall accept a message for posting only if, once forwarding has been confirmed, it was forwarded from the Gmail account that confirmed forwarding for that user, and its original sender is one of the exact transaction addresses (no-reply@meezanbank.com, service@nayapay.com, askari.inet@askaribank.com.pk). Other addresses at the same banks (marketing, account opening) and look-alike domains shall be rejected. Subjects are not required because some Meezan debit alerts have none.', 'SCL SC-03; DOC-01; DOC-02; DOC-03'],
      ['The system shall require a passing DKIM signature from the original sender\'s domain, read only from the authentication results added by the receiving inbox on arrival; messages that fail shall be deleted and nothing from them stored.', 'SCL SC-03 (risk: spoofed alerts); SC-05'],
      ['The backend shall read the ingestion inbox over IMAP with TLS only when the scheduler calls the poll endpoint with the shared scheduler secret; other calls shall be refused. Each processed message shall be deleted permanently; if the database is unavailable, unprocessed messages shall stay in the inbox for the next run.', 'SCL SC-05; BRN-01'],
      ['The system shall not keep the full raw email after successful parsing; raw content of messages routed to review shall be deleted once the item is resolved.', 'SCP 7 (privacy); FSR 4.3'],
      ['The system shall not request, store or use the user\'s mailbox password or mailbox OAuth tokens.', 'SCP X2; SCL SC-03; FSR 4.3'],
      ['Any email that may contain a one-time code, password, PIN or credentials shall be discarded in full before parsing, even if it also looks like a transaction; nothing from it shall be stored except a per-user count of discarded emails.', 'DOC-01; DOC-02; DOC-03 (OTPs share the transaction sender); BRN-02'],
      ['The database layer shall independently refuse to store any alert-derived text that looks like a secret, rolling back the whole operation.', 'BRN-02'],
      ['Every log line shall be redacted, and lines that may contain a secret shall be withheld entirely.', 'FSR R5; BRN-02'],
      ['The system shall generate bank-specific forwarding filter queries that forward only transaction alerts and exclude OTP, password, PIN and code emails.', 'DOC-01; DOC-02; DOC-03; BRN-02'],
      ['The poll endpoint shall not open a database connection when the inbox is empty.', 'SCL SC-05 (free-tier compute)'],
    ],
  },
  {
    id: '4.4', name: 'Alert Parsing, Validation and Import', area: 'IMP', priority: 'High (Must)', trace: 'F2; O2, O4',
    desc: 'Deterministic parsers extract the transaction from each alert. Validation and duplicate checks run before anything is posted. Manual paste and CSV upload remain available as a fallback input path.',
    stim: [
      'A valid Meezan alert is received → system extracts the fields, matches the account, posts the amount to that account and to Pending.',
      'The same alert arrives twice → second copy is recognised as a duplicate and not posted.',
      'An alert in an unknown format arrives → system creates a review item without posting anything.',
    ],
    reqs: [
      ['The system shall provide parsers for Meezan Bank, NayaPay and Askari Bank alert emails covering every transaction type in Appendix F, extracting amount, direction, account identifier, date-time and, where present, transaction reference, counterparty (name, bank, last digits), merchant category and fees.', 'SCL SC-03; SCP F2, O2; DOC-01; DOC-02; DOC-03'],
      ['The system shall match the extracted account identifier (for example the last four digits) to one of the user\'s configured accounts; if no single account matches, the item shall go to the review inbox.', 'SCP F2; BRN-01'],
      ['The system shall post every successfully parsed and matched transaction to the matched account and to the Pending pot.', 'SCP 1.2, 4.1; FSR 3.1'],
      ['The system shall reject duplicates using the bank transaction reference when present, or otherwise a fingerprint of account, amount, direction and date-time; duplicates shall be logged and not posted.', 'SCP F2, O4; FSR R3'],
      ['Records with an unknown format, a missing amount or a missing direction shall be routed to the review inbox and shall never be posted with guessed values.', 'SCP 6 (F2 criterion), F4'],
      ['The system shall let the user paste alert text or upload a CSV file in a documented column format as an alternative to email ingestion; the same validation and duplicate rules shall apply.', 'SCP F2, 4.4; SCL SC-03'],
      ['Every import request shall carry an operation ID; repeating a request with the same operation ID shall return the original result without posting again.', 'SCP O4, 6; FSR R3'],
      ['Imported text shall be treated as untrusted data: it shall never be executed, interpreted as instructions, or rendered as HTML.', 'FSR 4.3, R9'],
      ['The system shall post the total amount debited and store any fees (service, ATM, FX) separately on the transaction.', 'DOC-01; DOC-02'],
      ['A reversal alert that references an original transaction ID shall be linked to that transaction, and the two shall cancel out (back to the same pot if the original was already assigned).', 'DOC-02'],
      ['An alert without a bank reference that duplicates an existing transaction to the minute shall be flagged for review rather than silently dropped.', 'DOC-01'],
    ],
  },
  {
    id: '4.5', name: 'Categorization Suggestions (LLM or ML Classifier)', area: 'SUG', priority: 'High (Must)', trace: 'F3; O3',
    desc: 'For each Pending transaction, a suggestion model proposes the intent (what kind of movement it is) and the pot, with a short explanation that cites earlier confirmed transactions. Two candidates, a lightweight LLM and a simpler ML classifier, are evaluated against a payee-only baseline and the better one is kept (SC-01).',
    stim: [
      'A transaction enters Pending → if no rule matches, system requests a suggestion and shows it in the review inbox.',
      'Model returns invalid output or is unavailable → item stays in the review inbox without a suggestion.',
    ],
    reqs: [
      ['For each Pending transaction not handled by a rule, the system shall request a suggestion containing: intent (purchase, own transfer, income, loan given, loan repayment, other), target pot, a short explanation, and the IDs of the earlier transactions used as evidence.', 'SCP F3, 4.1; FSR 3.1'],
      ['The context sent to the model shall contain only the user\'s own earlier confirmed transactions and figures calculated by application code.', 'SCP O3; FSR 1.4'],
      ['The system shall validate every model response against a fixed schema and check that all cited evidence IDs exist in the user\'s data; any failure shall drop the suggestion and leave the item for manual review.', 'SCP 6 (model safety), X6; FSR R9'],
      ['Model output shall never write to the database, execute queries, or change transaction amounts or accounting formulas; only application code may apply a confirmed suggestion.', 'SCP X6; FSR 4.3'],
      ['Suggestions for a first-time counterparty, any loan-related intent, or any change involving a protected pot shall always require explicit user confirmation.', 'SCP 1.2; FSR 3.2'],
      ['A hosted LLM shall be used only after the user opts in; prompts shall exclude full account numbers, passwords and unrelated message content.', 'SCP 7; FSR 4.3'],
      ['Before integration, both candidates shall be evaluated on a chronological split of at least 150 labelled records against a payee-only baseline, reporting intent/category accuracy, coverage, corrections per 100 records, latency and cost; the better candidate shall be integrated and the results documented.', 'SCP O3, F3, 6; SCL SC-01'],
      ['Spending on hosted model calls shall stop automatically when the configured cost cap is reached.', 'SCP 7; FSR 4.2, R9'],
    ],
  },
  {
    id: '4.6', name: 'Review Inbox and Reversible Corrections', area: 'REV', priority: 'High (Must)', trace: 'F4; O2, O4, O5',
    desc: 'All transactions that need a human decision appear in one inbox. Every change to the ledger is recorded in an append-only journal so that any mistake can be reversed.',
    stim: [
      'User opens Review → system lists Pending and flagged items, each with its suggestion (if any).',
      'User accepts a suggestion → amount moves from Pending to the chosen pot; the journal records the change.',
      'User reverses an earlier assignment → system adds a compensating entry and restores the previous balances.',
    ],
    reqs: [
      ['The system shall show a review inbox listing all Pending transactions and all flagged items (unknown format, failed authentication, unmatched account, invalid suggestion) with the reason for each.', 'SCP F4'],
      ['The user shall be able to accept, edit or reject a suggestion, and to accept several selected suggestions at once.', 'SCP F4; FSR R7 (batch review)'],
      ['Every change to balances shall be written to an append-only journal recording the operation, affected accounts and pots, amounts, time, and whether it came from the user, a rule or a confirmed suggestion.', 'SCP F4, O4; FSR R3'],
      ['Any assignment or correction shall be reversible by a compensating journal entry; existing journal entries shall never be edited or deleted (except when the user deletes their whole account).', 'SCP F4, O4'],
      ['After any correction the ledger invariant in REQ-LED-04 shall still hold.', 'SCP O4'],
    ],
  },
  {
    id: '4.7', name: 'Approved Categorization Rules', area: 'RUL', priority: 'High (Must)', trace: 'F5; O3',
    desc: 'When confirming an assignment, the user may apply it once or save it as a rule. Rules are deterministic and run before the model, reducing repetitive review.',
    stim: [
      'User confirms "Cafeteria → Everyday spending" and selects Save as rule → later matching transactions are assigned automatically.',
    ],
    reqs: [
      ['When confirming an assignment, the system shall offer two separate choices: Apply once, and Save as rule.', 'SCP F5; FSR 3.2'],
      ['A rule shall match on any combination of source, counterparty text, direction and amount range, and shall set intent and pot.', 'SCP F5; CMP-02'],
      ['Rules shall be evaluated in a user-defined priority order before any model suggestion; the first matching rule applies.', 'SCP F5; CMP-02'],
      ['The user shall be able to view, edit, disable and delete rules, and each transaction shall show which rule (if any) assigned it.', 'SCP F5; BRN-01'],
      ['A rule shall never assign a loan-related intent or move money out of a protected pot without confirmation.', 'SCP 1.2, F6'],
    ],
  },
  {
    id: '4.8', name: 'Protected Pots, Commitments and Limits', area: 'PRT', priority: 'High (Must)', trace: 'F6; O4',
    desc: 'Protected pots hold money reserved for bills and savings. Commitments record known upcoming expenses. Limits warn the user about overspending.',
    stim: [
      'User tries to move money out of the Savings pot (protected) → system shows the amounts and asks for explicit confirmation.',
      'A purchase pushes monthly spending in Everyday past 80 percent of its limit → system shows a warning.',
    ],
    reqs: [
      ['The user shall be able to mark any pot as protected.', 'SCP F6'],
      ['Moving money out of a protected pot shall require a separate confirmation step that shows the amount and the resulting balances; without confirmation nothing shall change.', 'SCP F6, O4, 6'],
      ['The user shall be able to record commitments with a name, amount, due date and pot.', 'SCP F6; FSR 3.2'],
      ['The user shall be able to set daily and monthly spending limits overall and per pot.', 'SCP F6'],
      ['The system shall warn when spending reaches 80 percent and 100 percent of a limit; limits shall warn, not block, because payments happen outside Tally.', 'SCP F6; SCP X2'],
    ],
  },
  {
    id: '4.9', name: 'Affordability Preview and Spending Summaries', area: 'AFF', priority: 'High (Must)', trace: 'F7; O4',
    desc: 'The user can check whether a planned purchase fits before making it, and see where money went. All numbers come from application code.',
    stim: [
      'User enters "PKR 3,000 from Clothing" in Can I afford it? → system shows resulting pot balance, limit status and upcoming commitments, without changing anything.',
    ],
    reqs: [
      ['The system shall provide an affordability preview for an amount and pot, showing the resulting pot and account balances, limit status and commitments due in the next 30 days.', 'SCP F7; FSR 3.2'],
      ['The affordability preview shall be read-only: database balances before and after a preview shall be identical.', 'SCP F7, O4, 6'],
      ['The system shall show spending summaries by pot and by period (day, week, month), and reserved versus available funds.', 'SCP F7; SCP 2.1'],
      ['All figures in previews and summaries shall be calculated by application code; any generated text shall only restate those figures.', 'SCP F7, X5'],
    ],
  },
  {
    id: '4.10', name: 'Balance Reconciliation', area: 'REC', priority: 'High (Must)', trace: 'F8; O4',
    desc: 'The user compares Tally\'s recorded balance with the real balance shown by the bank or wallet app at the same point in time.',
    stim: [
      'User enters the real balance of Account A as of now → system shows the recorded balance and the difference; user records an adjustment or investigates.',
    ],
    reqs: [
      ['The user shall be able to enter a confirmed balance for an account at a given date-time; the system shall show the recorded balance at that time and the difference.', 'SCP F8, 1.3'],
      ['The user shall be able to resolve a difference by recording a journaled adjustment assigned to a pot.', 'SCP F8; CMP-01'],
      ['The system shall keep a history of reconciliations per account.', 'SCP F8'],
    ],
  },
  {
    id: '4.11', name: 'Limited Conversational Correction', area: 'CNV', priority: 'Medium (Should)', trace: 'F9; O3',
    desc: 'One bounded conversational action: the user describes a correction in plain language and the system turns it into a structured, previewed change.',
    stim: [
      'User types "the 500 to Ali yesterday was a loan" → system shows the matched transaction and the proposed change; user chooses Apply once or Save as rule.',
    ],
    reqs: [
      ['The system shall accept one type of natural-language request: reassigning the intent and/or pot of an existing transaction.', 'SCP F9, 7'],
      ['The system shall convert the request into a structured proposal and show a read-only preview before any change is applied.', 'SCP F9'],
      ['Requests outside this action (for example financial advice or forecasting) shall be declined with a short explanation.', 'SCP X5'],
    ],
  },
  {
    id: '4.12', name: 'Personal Loans and Repayments', area: 'LON', priority: 'Low (Could)', trace: 'F10',
    desc: 'Optional. Money lent to friends is tracked as a receivable and only becomes spendable when repayment is recorded. Built only after core features pass acceptance (first to be dropped after F11).',
    stim: [
      'User marks a payment as Loan given → cash decreases and a receivable for that person appears.',
    ],
    reqs: [
      ['Recording a loan given shall reduce the paying account and pot and create a receivable for the named person.', 'SCP F10; FSR A.1'],
      ['Recording a repayment shall clear the receivable and place the amount in a pot chosen by the user.', 'SCP F10; FSR 3.1'],
      ['The system shall never mark a loan as repaid only because an incoming amount matches it; the user must confirm.', 'SCP X4; FSR 4.3, R4; CMP-03'],
    ],
  },
  {
    id: '4.13', name: 'Recurring-Pattern Suggestions', area: 'RCP', priority: 'Low (Could)', trace: 'F11',
    desc: 'Stretch feature. Detects repeated payments and suggests turning them into commitments. First feature to be dropped if the schedule slips.',
    stim: [
      'Three similar payments to the same counterparty at monthly intervals → system suggests a monthly commitment; user confirms or dismisses.',
    ],
    reqs: [
      ['The system shall suggest a commitment when at least three payments to the same counterparty with similar amounts occur at a regular interval.', 'SCP F11'],
      ['A suggested commitment shall be created only after the user confirms it.', 'SCP F11, 1.2'],
    ],
  },
  {
    id: '4.14', name: 'Counterparties and Own-Transfer Detection', area: 'CPY', priority: 'High (Must)', trace: 'F1, F3, F10; O1, O3',
    desc: 'Alerts name who was paid or who paid the user, often with their bank and the last digits of their account. Tally keeps these as counterparties so that a label given once (for example "roommate" or "this is me") applies to every later transaction, and so that transfers between the user\'s own accounts are recognised automatically.',
    stim: [
      'A NayaPay alert shows "Bilal Ahmed · SadaPay · ●●●●2222" → system links the transaction to the existing counterparty for that bank and account, or creates one.',
      'Meezan reports PKR 3,584 sent to "T.USER" and NayaPay reports PKR 3,584 received from the user\'s Meezan account in the same minute → both are marked as an own transfer and cancel out.',
      'User merges "Bilal Ahmed" and "Bilal Ahmed Khan" → future alerts for either account attach to one counterparty.',
    ],
    reqs: [
      ['The system shall identify a counterparty by bank and account last digits when the alert shows them, otherwise by normalised name, and shall reuse the same record for later alerts.', 'DOC-02; DOC-03'],
      ['The user shall be able to rename a counterparty, add a note, mark it as themselves, and merge two counterparties; merged records keep all names and accounts.', 'DOC-02; BRN-02'],
      ['A name matching the user\'s registered full name (including initial-plus-surname forms such as "T.USER") or an account matching one of the user\'s own accounts shall mark the counterparty as the user.', 'DOC-01; DOC-02'],
      ['Merchants, ATMs, top-ups and bank fees shall be stored as non-person counterparties, with the merchant category kept where provided.', 'DOC-02'],
      ['When a transaction to or from the user\'s own counterparty arrives, the system shall look for exactly one opposite transaction on another of the user\'s accounts with the same amount (excluding fees) within 30 minutes, and mark both as an own transfer; ambiguous cases are left for the user.', 'DOC-01; DOC-02; DOC-03; BR-01'],
    ],
  },
];
