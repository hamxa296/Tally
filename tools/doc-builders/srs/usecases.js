// Fully dressed use cases (Appendix G), course format (SE-08, fully dressed example).
// Names match the ovals in Figure B.1. Included and extending use cases from the diagram
// (Screen for Secrets, Parse Alert, Pair Own Transfer, Suggest Category, Save Categorisation Rule,
// Confirm Protected Pot, Merge Counterparties) appear as the marked steps or extensions of their base use case.

const SCOPE = 'Tally web application (client, API and inbox poller)';
const USER = 'Student User';
const S_USER = (interest) => ['Student User', interest];
const S_TEAM = ['Tally team (maintainers)', 'Wants every change journaled and testable, and no secrets in logs or storage.'];

module.exports.useCases = [
  {
    id: 'UC-01', name: 'Register Account', level: 'User goal', actor: USER,
    reqs: 'REQ-AUTH-01, REQ-AUTH-02, REQ-LED-03', freq: 'Once per user.',
    stake: [S_USER('Wants to start quickly without giving bank passwords or card details.'), S_TEAM],
    pre: 'The user is not signed in and has an email address.',
    success: 'A user record exists with a hashed password; a workspace exists with the Pending and Unallocated system pots; the user is signed in.',
    main: [
      'Student User opens Tally and chooses Create account.',
      'Student User enters email, password and full name as their banks show it.',
      'System validates the input and stores the password as a bcrypt hash.',
      'System creates the workspace with the Pending and Unallocated pots.',
      'System signs the user in and shows the empty dashboard.',
    ],
    ext: [
      '3a. If the email is already registered, then the system says so and offers Log In (UC-02).',
      '3b. If the password is shorter than 8 characters, then the system rejects it and the user re-enters it (return to step 2).',
      '*a. If the connection drops at any time, then no partial account is kept; the user starts again.',
    ],
    special: [
      ['Security', 'Passwords are never stored or logged in plain text (NFR-SEC-05).'],
      ['Security', 'All traffic uses HTTPS (NFR-SEC-01).'],
      ['Usability', 'Registration fits on one screen at 360 px width (NFR-QUA-07).'],
    ],
  },
  {
    id: 'UC-02', name: 'Log In', level: 'User goal', actor: USER,
    reqs: 'REQ-AUTH-03, REQ-AUTH-04, REQ-AUTH-06', freq: 'Whenever a session has expired; a few times a week.',
    stake: [S_USER('Wants to get in quickly and stay signed in on their own phone.'), S_TEAM],
    pre: 'The user has registered (UC-01).',
    success: 'The user holds a signed session token valid for 7 days of inactivity.',
    main: [
      'Student User opens Tally and enters email and password.',
      'System checks the password against the stored hash.',
      'System issues a signed session token.',
      'System shows the dashboard with account and pot balances.',
    ],
    ext: [
      '2a. If the email or password is wrong, then the system shows one generic error that does not reveal which part was wrong.',
      '2b. If there have been 10 failed attempts from the client in 15 minutes, then the system refuses further attempts for a while.',
      '3a. If an old token is presented after 7 days of inactivity, then the system rejects it and asks the user to log in again.',
    ],
    special: [
      ['Security', 'Every endpoint except registration, sign-in and the signed ingestion endpoint requires the token (NFR-SEC-03).'],
      ['Performance', 'Dashboard usable within 3 seconds on a mobile connection (NFR-PRF-04).'],
    ],
  },
  {
    id: 'UC-03', name: 'Manage Accounts', level: 'User goal', actor: USER,
    reqs: 'REQ-LED-01, REQ-LED-02, REQ-LED-04, REQ-LED-11', freq: 'A few times during setup, then rarely.',
    stake: [S_USER('Wants each bank, wallet and cash balance in Tally to match reality.'), S_TEAM],
    pre: 'The user is signed in.',
    success: 'The account exists with its institution and last digits; its opening balance is posted to the account and to Unallocated, so the account total still equals the pot total.',
    main: [
      'Student User chooses Add account.',
      'Student User enters a name, kind (bank, wallet or cash), institution, the last 4 to 6 digits and the opening balance.',
      'System validates the amount and stores it in paisa.',
      'System posts one journal entry: the opening balance to the account and to Unallocated.',
      'System shows the account list with the new balance.',
    ],
    ext: [
      '3a. If the opening balance is negative, not a number or above the limit, then the system rejects it with a message.',
      '5a. If the user archives an account later, then it is hidden from lists but its history is kept.',
    ],
    special: [
      ['Safety', 'The ledger invariant is checked after the entry (NFR-SAF-01).'],
      ['Performance', 'The operation completes within 500 ms (NFR-PRF-01).'],
    ],
  },
  {
    id: 'UC-04', name: 'Manage Pots', level: 'User goal', actor: USER,
    reqs: 'REQ-LED-03, REQ-LED-04, REQ-PRT-01', freq: 'During setup and at the start of each month.',
    stake: [S_USER('Wants money split into purposes such as Mess, Transport and Savings.'), S_TEAM],
    pre: 'The user is signed in and has money in Unallocated.',
    success: 'The pot exists, optionally protected, and holds the amount moved into it; the account total is unchanged.',
    main: [
      'Student User chooses New pot and enters a name and kind.',
      'Student User optionally marks the pot as protected.',
      'System creates the pot with a zero balance.',
      'Student User moves an amount from Unallocated into the pot.',
      'System posts one reallocation entry and shows the updated pot balances.',
    ],
    ext: [
      '4a. If the amount is more than Unallocated holds, then the system rejects the move and shows what is available.',
      '1a. If the name clashes with an existing pot, then the system asks for a different name.',
    ],
    special: [
      ['Safety', 'Pending and Unallocated cannot be renamed, archived or protected.'],
      ['Usability', 'Pot balances update without a page reload.'],
    ],
  },
  {
    id: 'UC-05', name: 'Set Up Email Forwarding', level: 'User goal', actor: USER,
    reqs: 'REQ-ING-01, REQ-ING-02, REQ-ING-11', freq: 'Once per user and bank.',
    stake: [
      S_USER('Wants alerts to arrive automatically and is afraid OTP or password emails could reach Tally.'),
      ['Mail Provider', 'Needs the forwarding address confirmed before it forwards.'],
      S_TEAM,
    ],
    pre: 'The user is signed in and has an account at Meezan Bank, NayaPay or Askari Bank.',
    success: 'A Gmail filter forwards only transaction alerts from the exact sender addresses to the user\'s private ingestion address.',
    main: [
      'Student User opens Settings > Email forwarding.',
      'System shows the private ingestion address and, for each of the user\'s banks, a ready-made Gmail filter that matches only the transaction sender and excludes OTP, PIN and password wording.',
      'Student User creates the filter in Gmail with Forward to the ingestion address.',
      'Mail Provider sends a confirmation email to the ingestion address.',
      'System records which Gmail account confirmed and shows the confirmation code to the user.',
      'Student User confirms forwarding in Gmail.',
    ],
    ext: [
      '2a. If the user has no supported bank, then the system explains that CSV import is available instead.',
      '*a. If the user suspects the address has leaked, then the user regenerates it and the old address stops working.',
    ],
    special: [
      ['Security', 'Filters forward from exact sender addresses only (REQ-ING-03).'],
      ['Privacy', 'OTP emails are also screened on arrival (UC-06 step 4), so a wrong filter cannot leak a code into storage.'],
    ],
  },
  {
    id: 'UC-06', name: 'Ingest Alert Email', level: 'Subfunction (system)', actor: 'Mail Provider',
    reqs: 'REQ-ING-03 to REQ-ING-10, REQ-IMP-01 to REQ-IMP-05, REQ-CPY-01 to REQ-CPY-05', freq: 'Several times a day per user.',
    stake: [
      S_USER('Wants every real transaction recorded once, and never wants an OTP or password stored.'),
      ['Bank', 'Its alerts are read but never answered; Tally never contacts the bank.'],
      S_TEAM,
    ],
    pre: 'Forwarding is set up (UC-05).',
    success: 'Exactly one of: one transaction posted to its account and to Pending (or a neutral own-transfer pair); one redacted review item; or nothing stored.',
    main: [
      'Mail Provider forwards a bank alert to the user\'s ingestion address.',
      'Scheduler triggers the poll; System fetches the message from the ingestion inbox.',
      'System checks the address token, the forwarding Gmail account, the exact sender, the bank\'s DKIM signature and the 1 MB size limit.',
      'System canonicalises the text and screens it for OTP, PIN or password content («include» Screen for Secrets).',
      'System selects the parser for the exact sender and extracts amount, fee, direction, time, reference and counterparty digits («include» Parse Alert).',
      'System matches the alert to one of the user\'s accounts and checks the fingerprint for duplicates.',
      'System resolves the counterparty by institution and last digits.',
      'System posts the amount to the account and to Pending.',
    ],
    ext: [
      '3a. If any check fails, then the email is deleted and nothing is stored.',
      '3b. If the database is unavailable, then the email stays in the inbox and is processed on the next poll.',
      '4a. If a secret is suspected, then the whole email is discarded and only a discard counter is increased.',
      '5a. If the email is a login alert, card notice or failed payment, then it is ignored.',
      '5b. If the format is unknown or no single account matches, then a redacted review item is created and nothing is posted.',
      '6a. If the same reference or fingerprint was already posted, then the email is ignored.',
      '8a. If the counterparty is the user and the opposite leg exists within 30 minutes, then both legs are paired and marked neutral («extend» Pair Own Transfer).',
      '8b. If the alert reverses an earlier transaction, then it is linked to the original.',
      '8c. If an approved rule matches, then the amount moves from Pending to the rule\'s pot.',
    ],
    special: [
      ['Security', 'Fail closed: any error while screening discards the email (NFR-SAF-04).'],
      ['Security', 'Logs never contain raw alert content or full account numbers (NFR-SEC-05).'],
      ['Security', 'Canary OTP tests in at least 20 formats run before each release (NFR-SEC-10).'],
      ['Performance', 'The alert appears in Tally within 6 minutes (NFR-PRF-02).'],
      ['Maintainability', 'Each bank is a separate parser behind one interface (NFR-QUA-05).'],
    ],
  },
  {
    id: 'UC-07', name: 'Review Transactions', level: 'User goal', actor: USER,
    reqs: 'REQ-REV-01, REQ-REV-02, REQ-SUG-01 to REQ-SUG-05', freq: 'Daily or every few days.',
    stake: [
      S_USER('Wants to clear new transactions in seconds and understand each suggestion.'),
      ['Suggestion Model', 'Receives only minimised context, and only with the user\'s opt-in.'],
      S_TEAM,
    ],
    pre: 'The user is signed in and at least one transaction is in Pending.',
    success: 'The user sees every Pending transaction with a suggestion or a clear "no suggestion" state; nothing has moved yet.',
    main: [
      'Student User opens the review inbox.',
      'System lists Pending transactions with counterparty, amount, fee and time.',
      'System asks for a suggested intent and pot for each item («include» Suggest Category).',
      'System shows each suggestion with the evidence it used (rule, past choice or model).',
      'Student User selects items to assign (UC-08).',
    ],
    ext: [
      '3a. If the user has not opted in to the hosted model, then only rules and past choices are used.',
      '3b. If the suggestion service is slow (over 5 seconds) or returns invalid output, then the item is shown without a suggestion.',
      '2a. If Pending is empty, then the system shows that everything is assigned.',
    ],
    special: [
      ['Security', 'Hosted model calls need opt-in and send minimised context (NFR-SEC-06).'],
      ['Performance', 'Suggestions return within 5 seconds at the 95th percentile (NFR-PRF-03).'],
      ['Safety', 'Suggestions never move money by themselves (NFR-SAF-03).'],
    ],
  },
  {
    id: 'UC-08', name: 'Assign Transaction', level: 'User goal', actor: USER,
    reqs: 'REQ-LED-05, REQ-REV-02, REQ-REV-03, REQ-RUL-01, REQ-RUL-02, REQ-PRT-02', freq: 'Several times a day.',
    stake: [S_USER('Wants each spend charged to the right pot with one tap.'), S_TEAM],
    pre: 'A transaction is in Pending (UC-07).',
    success: 'The amount has moved from Pending to the chosen pot in one journal entry; the transaction records its intent; the ledger invariant holds.',
    main: [
      'Student User accepts the suggestion or picks another intent and pot.',
      'System checks the pot and intent.',
      'System posts one entry moving the amount from Pending to the pot.',
      'System marks the transaction assigned and removes it from the inbox.',
    ],
    ext: [
      '1a. If the user selects several items and accepts all, then each is assigned in its own entry.',
      '1b. If the user ticks Save as rule, then the system stores a rule for this counterparty and intent («extend» Save Categorisation Rule).',
      '2a. If the intent is a loan, the counterparty is new, or the pot is protected, then the system asks for explicit confirmation before step 3.',
      '3a. If the same operation ID is sent twice, then the system returns the first result without posting again.',
    ],
    special: [
      ['Safety', 'Invariant checked after the entry (NFR-SAF-01).'],
      ['Performance', 'Completes within 500 ms (NFR-PRF-01).'],
    ],
  },
  {
    id: 'UC-09', name: 'Correct Assignment', level: 'User goal', actor: USER,
    reqs: 'REQ-REV-04, REQ-REV-05', freq: 'A few times a week.',
    stake: [S_USER('Wants to fix a mistake without losing history.'), S_TEAM],
    pre: 'A transaction is assigned to a pot.',
    success: 'The original entry and a reversing entry both remain in the journal; a new assignment entry reflects the corrected pot and intent.',
    main: [
      'Student User opens the transaction and chooses a different intent or pot.',
      'System posts a reversing entry for the old assignment.',
      'System posts a new assignment entry.',
      'System shows the updated pot balances.',
    ],
    ext: [
      '1a. If the user chooses Unassign, then only the reversing entry is posted and the transaction returns to Pending.',
      '2a. If the same operation ID is repeated, then the earlier result is returned.',
    ],
    special: [
      ['Safety', 'Journal entries are never edited or deleted, only reversed.'],
      ['Correctness', 'Covered by the correction acceptance tests (NFR-QUA-01).'],
    ],
  },
  {
    id: 'UC-10', name: 'Move Money Between Pots', level: 'User goal', actor: USER,
    reqs: 'REQ-LED-04, REQ-PRT-01, REQ-PRT-02, BR-02', freq: 'Weekly.',
    stake: [S_USER('Wants to rebalance pots, but be stopped before raiding savings by accident.'), S_TEAM],
    pre: 'The user is signed in and the source pot holds money.',
    success: 'The amount has moved between the two pots in one entry; money left a protected pot only with explicit confirmation.',
    main: [
      'Student User chooses a source pot, a target pot and an amount.',
      'System checks the source balance.',
      'System posts one reallocation entry.',
      'System shows both pot balances.',
    ],
    ext: [
      '2a. If the source pot is protected, then the system shows the amount and the resulting balance and asks for explicit confirmation («extend» Confirm Protected Pot).',
      '2a1. If the user cancels, then nothing changes.',
      '2b. If the amount is more than the source pot holds, then the system rejects it.',
    ],
    special: [
      ['Safety', 'Confirmation cannot be skipped by a repeated or scripted request.'],
      ['Performance', 'Completes within 500 ms (NFR-PRF-01).'],
    ],
  },
  {
    id: 'UC-11', name: 'Check Affordability', level: 'User goal', actor: USER,
    reqs: 'REQ-AFF-01, REQ-AFF-02', freq: 'Before most non-routine purchases.',
    stake: [S_USER('Wants a quick yes or no before spending.'), S_TEAM],
    pre: 'The user is signed in.',
    success: 'The user sees the before and after balance of the pot and the money free outside protected pots. No data changes.',
    main: [
      'Student User enters an amount and the pot it would come from.',
      'System reads current balances.',
      'System shows the pot balance before and after, whether it fits, and the total available outside protected pots.',
    ],
    ext: [
      '1a. If the amount is not a valid positive number, then the system rejects it.',
      '3a. If the spend does not fit, then the system shows which unprotected pots could cover it.',
    ],
    special: [
      ['Safety', 'Read-only; verified by a test that the journal is unchanged (NFR-QUA-01).'],
      ['Safety', 'No open-ended advice or forecasts (NFR-SAF-03).'],
    ],
  },
  {
    id: 'UC-12', name: 'Reconcile Account', level: 'User goal', actor: USER,
    reqs: 'REQ-REC-01, REQ-REC-02, REQ-REC-03', freq: 'Weekly or monthly per account.',
    stake: [S_USER('Wants to trust that Tally matches the bank app.'), S_TEAM],
    pre: 'The account exists with an opening balance.',
    success: 'A reconciliation is recorded; either the balances agree or the difference is posted as an adjustment to the account and Unallocated.',
    main: [
      'Student User enters the real balance from the bank app and the time it was shown.',
      'System computes Tally\'s recorded balance at that time and the difference.',
      'System shows the difference.',
      'Student User chooses Record adjustment.',
      'System posts the difference to the account and to Unallocated and saves the reconciliation.',
    ],
    ext: [
      '3a. If the difference is zero, then the system saves the reconciliation and stops.',
      '4a. If the user chooses to investigate first, then the reconciliation is saved without an adjustment.',
    ],
    special: [
      ['Safety', 'Invariant checked after the adjustment (NFR-SAF-01).'],
    ],
  },
  {
    id: 'UC-13', name: 'Label Counterparty', level: 'User goal', actor: USER,
    reqs: 'REQ-CPY-01 to REQ-CPY-05', freq: 'When a new person or merchant appears.',
    stake: [
      S_USER('Wants to see "Bilal (roommate)" instead of masked digits.'),
      ['Counterparty (third party)', 'Only a display name and the last digits are kept, never a full account number.'],
      S_TEAM,
    ],
    pre: 'Tally has seen at least one transaction with the counterparty.',
    success: 'The label and notes are saved; future alerts with the same institution and last digits attach to this counterparty.',
    main: [
      'Student User opens Counterparties and selects one.',
      'Student User enters a display name and optional note, or marks it as "this is me".',
      'System checks the text.',
      'System saves the label and links the digits alias.',
    ],
    ext: [
      '2a. If two records are the same person, then the user merges them and the system moves all transactions and aliases to the kept record («extend» Merge Counterparties).',
      '3a. If the label looks like it contains a code or password, then the system refuses to save it.',
      '4a. If the user marked "this is me", then later alerts with these digits can be paired as own transfers (UC-06 8a).',
    ],
    special: [
      ['Privacy', 'Only the last 4 to 6 digits are stored, never a full account number (REQ-CPY-01).'],
    ],
  },
  {
    id: 'UC-14', name: 'Delete My Data', level: 'User goal', actor: USER,
    reqs: 'REQ-AUTH-05', freq: 'Rare.',
    stake: [S_USER('Wants every trace removed when they leave.'), S_TEAM],
    pre: 'The user is signed in.',
    success: 'No row about the user remains; the old session token no longer works.',
    main: [
      'Student User chooses Delete my data.',
      'System explains what will be removed and asks the user to type DELETE.',
      'Student User types DELETE.',
      'System removes the user, accounts, pots, journal, transactions, counterparties, rules and review items in one transaction.',
      'System ends the session.',
    ],
    ext: [
      '3a. If the confirmation text is wrong, then nothing is deleted.',
    ],
    special: [
      ['Security', 'Deletion is permanent; no soft-delete copy is kept.'],
    ],
  },
];
