// v3: refined wording, help texts, section intros. 14 questions, 2 pages.
module.exports.FORM = {
  title: 'Tally: Where does your money actually go?',
  desc: 'Takes less than a minute (honestly, quicker than deciding what to order at the café).\n\n' +
    'We\'re building Tally, an app that shows students exactly how much money they can spend, across all their banks and wallets. Your answers decide what we build.\n\n' +
    'Anonymous. No account numbers or balances, ever.\n' +
    'By submitting, you\'re okay with us using your answers for our GIKI course project.',
  confirm: 'That\'s it, you\'re done! Thanks for helping us build Tally. Share this with a friend who\'s always "broke by the 20th"',
};
module.exports.Q = [
  { sec: 'Part 1 of 2 · Your money right now', secDesc: 'Quick taps, no wrong answers.' },
  { t: 'cb', q: 'Which of these do you use?', help: 'Pick all that apply', opts: ['Meezan Bank', 'NayaPay', 'SadaPay', 'JazzCash', 'Easypaisa', 'HBL', 'UBL', 'Another bank', 'Cash'], other: true, req: true, map: 'REQ-LED-02 (number of accounts); REQ-IMP-01 (choice of sources)' },
  { t: 'mc', q: 'Do your banks or wallets send you EMAIL alerts for transactions?', help: 'Not SMS, email', opts: ['Yes, all of them', 'Yes, some of them', 'No, only SMS / app notifications', 'No idea'], req: true, map: '4.3 Email ingestion (SCL SC-03)' },
  { t: 'mc', q: 'Where do you usually check your money?', opts: ['Phone', 'Laptop', 'Both'], req: true, map: 'NFR-QUA-07; 2.4' },
  { t: 'cb', q: 'How do you keep track of what you spend?', help: 'Pick all that apply', opts: ['Honestly, I don\'t', 'In my head', 'Notes app', 'Excel / Google Sheets', 'A budgeting app', 'I just check my bank app'], other: true, req: true, map: '2.1 Current process; 4.2' },
  { t: 'scale', q: 'Right now, how sure are you about how much you can freely spend?', lo: 'No clue', hi: 'To the rupee', req: true, map: 'O1; 4.2; 4.9' },
  { t: 'cb', q: 'What do you keep money aside for?', help: 'Pick all that apply', opts: ['Mess / food', 'University fees', 'Transport', 'Savings', 'Family', 'Phone / subscriptions', 'Nothing, it\'s all one pile'], other: true, req: true, map: '4.2 Pots; 4.8 Protected pots and commitments' },
  { t: 'mc', q: 'Ever spent money that was meant for something else?', help: 'Like dipping into mess money for a night out', opts: ['Never', 'Rarely', 'Sometimes', 'All the time'], req: true, map: '4.8 Protected pots; 4.9 Affordability' },
  { t: 'grid', q: 'Sound familiar?', rows: [
    'I can\'t easily see my total money across all accounts',
    'I forget small purchases',
    'Moving money between my own accounts confuses me',
    'Writing down every transaction is too much effort',
  ], cols: ['Nope', 'Kind of', 'Yes, that\'s me'], req: true, map: 'REQ-LED-02; 4.3/4.4; REQ-LED-06; 4.3' },
  { sec: 'Part 2 of 2 · What you\'d actually use', secDesc: 'Almost done.' },
  { t: 'top3', q: 'Pick your top 3 features', help: 'Choose up to 3', opts: [
    'Auto-adds transactions from bank alert emails',
    'Separate "pots" (mess, savings, fun...)',
    'Locked savings / bills pots',
    'Spending limit warnings',
    '"Can I afford this?" check',
    'AI guesses what each payment was for',
    'Tracks money friends owe me',
    'Spots recurring bills',
    'Weekly / monthly summaries',
  ], req: true, map: 'Feature priorities: 4.3, 4.2, 4.8, 4.8, 4.9, 4.5, 4.12, 4.13, 4.9' },
  { t: 'scale', q: 'Would you forward ONLY your bank alert emails to an app?', help: 'Just the alerts. The app never sees the rest of your inbox.', lo: 'No way', hi: 'Sure', req: true, map: '4.3 (SCL SC-03); NFR-SEC' },
  { t: 'scale', q: 'Would you let AI read transaction details (amount, payee, date) to sort them for you?', lo: 'No way', hi: 'Sure', req: true, map: 'REQ-SUG-06 (opt-in); NFR-SEC-06' },
  { t: 'mc', q: 'When the app guesses what a payment was for, it should:', opts: ['Ask me every time', 'Only ask when it\'s unsure', 'Just do it, I\'ll fix mistakes'], req: true, map: 'REQ-SUG-05; 4.6; 4.7' },
  { t: 'para', q: 'What\'s the most annoying thing about managing your money?', help: 'Optional, but we read every one', req: false, map: 'New requirements / validation' },
  { t: 'text', q: 'Want early access to Tally? Drop your email', help: 'Optional. Only used to invite you to try it.', req: false, map: 'DP-3 Pilot recruitment' },
];
