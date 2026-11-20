const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType,
  ShadingType, AlignmentType, HeadingLevel, Header, Footer, PageNumber,
  LevelFormat, BorderStyle, PageBreak, TableOfContents
} = require('docx');

const FONT = 'Calibri';
const W = 9026; // A4 width minus 1" margins

const p = (text, opts = {}) => new Paragraph({
  spacing: { after: 120 },
  alignment: opts.align,
  children: [new TextRun({ text, bold: opts.bold, italics: opts.italics, size: opts.size, font: FONT })],
});
const rich = (runs) => new Paragraph({
  spacing: { after: 120 },
  children: runs.map(r => typeof r === 'string' ? new TextRun({ text: r, font: FONT }) : new TextRun({ font: FONT, ...r })),
});
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const bullet = (t) => new Paragraph({
  numbering: { reference: 'bullets', level: 0 }, spacing: { after: 60 },
  children: (Array.isArray(t) ? t : [t]).map(r => typeof r === 'string' ? new TextRun({ text: r, font: FONT }) : new TextRun({ font: FONT, ...r })),
});

const border = { style: BorderStyle.SINGLE, size: 4, color: '808080' };
const borders = { top: border, bottom: border, left: border, right: border };

function table(widths, rows, headerRows = 1) {
  return new Table({
    width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA },
    columnWidths: widths,
    rows: rows.map((r, i) => new TableRow({
      tableHeader: i < headerRows,
      children: r.map((c, j) => new TableCell({
        width: { size: widths[j], type: WidthType.DXA },
        borders,
        margins: { top: 60, bottom: 60, left: 100, right: 100 },
        shading: i < headerRows ? { type: ShadingType.CLEAR, color: 'auto', fill: 'D9E2F3' } : undefined,
        children: String(c).split('\n').map(line => new Paragraph({
          children: [new TextRun({ text: line, bold: i < headerRows, size: 20, font: FONT })],
        })),
      })),
    })),
  });
}

// Key/value table for a change request
function crTable(rows) {
  return table([2300, W - 2300], [['Field', 'Detail'], ...rows]);
}

const children = [];

// ---------- Cover ----------
children.push(
  new Paragraph({ spacing: { before: 600, after: 80 }, alignment: AlignmentType.CENTER, children: [new TextRun({ text: 'Ghulam Ishaq Khan Institute of Engineering Sciences and Technology', bold: true, size: 28, font: FONT })] }),
  p('Faculty of Computer Science and Engineering', { align: AlignmentType.CENTER }),
  p('Software Engineering', { align: AlignmentType.CENTER }),
  p('BS Artificial Intelligence, 5th Semester', { align: AlignmentType.CENTER }),
  new Paragraph({ spacing: { before: 600, after: 120 }, alignment: AlignmentType.CENTER, children: [new TextRun({ text: 'Scope Change Log', bold: true, size: 48, font: FONT })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 }, children: [new TextRun({ text: 'Tally', bold: true, size: 36, font: FONT })] }),
  p('Group No: 3', { align: AlignmentType.CENTER }),
  new Paragraph({ spacing: { before: 300 }, children: [] }),
  table([2200, 3600, W - 5800], [
    ['Registration No.', 'Student Name', 'Role in Team'],
    ['2024206', 'Hamza Arif', 'Backend and ledger lead'],
    ['2024545', 'Saad Hasan Ellahie', 'AI and import lead'],
    ['2024413', 'Ibrahim Umar', 'Frontend lead'],
    ['2024519', 'Nohail Faraz', 'QA and product lead'],
  ]),
  new Paragraph({ spacing: { before: 300 }, children: [] }),
  p('Submitted to: Engr. Israr Ahmad'),
  p('Version: 1.1'),
  p('Date: 12 November 2026'),
  new Paragraph({ children: [new PageBreak()] }),
);

// ---------- Revision history ----------
children.push(
  new Paragraph({ spacing: { after: 160 }, children: [new TextRun({ text: 'Revision History', bold: true, size: 28, font: FONT })] }),
  table([1100, 1900, 3826, 2200], [
    ['Version', 'Date', 'Description of Change', 'Author'],
    ['1.0', '12 November 2026', 'Initial change log created. Records SC-01 (carried over from the Scope Document) and proposes SC-02 (hosted split deployment) and SC-03 (automatic email ingestion for Meezan Bank and NayaPay alerts).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.1', '12 November 2026', 'Added SC-04 (Askari Bank as a third alert source; counterparties and own-transfer detection) following the alert email analysis.', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.2', '13 November 2026', 'Added SC-05 (alerts received in a shared Gmail inbox instead of a Cloudflare Email Worker; backend on Vercel). Updates the hosting in SC-02 and the inbound handler in SC-03, and removes the domain cost.', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.3', '14 November 2026', 'Added SC-06 (pots kept in a home account, pot moves on own transfers, registered loans) and SC-07 (near-instant alerts through Gmail push notifications), both raised from the team\'s first live use of the deployed app.', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.4', '15 November 2026', 'Revised SC-06: a transfer between own accounts must have both sides before it is accepted, after live use showed a one-sided transfer leaving an account short.', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.5', '15 November 2026', 'Added SC-08 (how suggestions are used, daily safe-to-spend amount, quick cash entry) from interviews INT-01 to INT-05.', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.6', '16 November 2026', 'Added SC-09 (splitting one payment into parts, each with its own pot or loan).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.7', '16 November 2026', 'Added SC-10 (people, accounts for parts, money to move, guards) and SC-11 (loans kept in step between linked users) SC-12 (settle up in one payment) and SC-13 (pots cannot pay what they do not hold).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.8', '18 November 2026', 'Added SC-14 (hardening from an edge-case audit, plus Google sign-in).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['1.9', '20 November 2026', 'Added SC-15 (Ask Tally, a plain-language assistant).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['2.1', '21 November 2026', 'Added SC-19 (labels and spending reviews, and Ask Tally answers about spending) and SC-20 (a faster start and a simpler Home).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
    ['2.0', '21 November 2026', 'Added SC-16 (Ask Tally reworked: a chat that also answers questions, on models that are still offered), SC-17 (notifications in the app and on the phone) and SC-18 (Tally installable as an app with its own icon).', 'Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz'],
  ]),
);

// ---------- 1. Introduction ----------
children.push(
  h1('1. Introduction'),
  h2('1.1 Purpose of this Document'),
  p('This document records every change made to the approved scope of Tally after the Project Scope Document (Version 1.0, 25 October 2026) and the Feasibility Report (Version 1.2, 11 October 2026) were submitted. Both baseline documents remain frozen as submitted. Where a change recorded here conflicts with a baseline document, the change recorded here takes precedence once its status is Approved.'),
  p('Later documents, starting with the Software Requirements Specification (SRS), reference the change IDs in this log so that every departure from the baseline is traceable.'),
  h2('1.2 Baseline Documents'),
  table([1000, 4500, 1600, W - 7100], [
    ['Ref.', 'Document', 'Version', 'Date'],
    ['[1]', 'Feasibility Report: Tally', '1.2', '11 October 2026'],
    ['[2]', 'Project Scope Document: Tally', '1.0', '25 October 2026'],
  ]),
  h2('1.3 Change Control Procedure'),
  p('Changes follow the procedure in Section 11 of the Scope Document [2]:'),
  bullet([{ text: 'Request submission: ', bold: true }, 'any team member or the course instructor logs the proposed change, rationale and affected features.']),
  bullet([{ text: 'Impact assessment: ', bold: true }, 'the QA and Product Lead, with the technical leads, assesses the change against the 180 person-hour budget, the PKR 3,000 cash cap and the Week 4 feature freeze.']),
  bullet([{ text: 'Prioritisation: ', bold: true }, 'if a change consumes capacity, optional features F10 (personal loans) and F11 (recurring-pattern suggestions) are dropped first. Ledger testing is never reduced.']),
  bullet([{ text: 'Approval and recording: ', bold: true }, 'changes that alter committed deliverables or objectives require approval from the Product Lead and the Course Instructor, and are recorded in this log.']),
  h2('1.4 Status Definitions'),
  table([1800, W - 1800], [
    ['Status', 'Meaning'],
    ['Proposed', 'Logged and assessed by the team; awaiting instructor approval.'],
    ['Approved', 'Accepted by the Product Lead and Course Instructor; supersedes the affected baseline sections.'],
    ['Rejected', 'Not accepted; the baseline remains in force.'],
    ['Withdrawn', 'Withdrawn by the requester before a decision.'],
  ]),
);

// ---------- 2. Summary ----------
children.push(
  h1('2. Change Log Summary'),
  table([900, 2500, 2826, 1500, 1300], [
    ['ID', 'Title', 'Baseline Sections Affected', 'Date', 'Status'],
    ['SC-01', 'Retain both LLM and ML classifier as candidates', 'Feasibility Report v1.2 (all AI sections)', '11 Oct 2026', 'Approved'],
    ['SC-02', 'Hosted split deployment', 'Scope 4.1, 4.4, 7, 8.1; Feasibility 4.1, 4.2, 4.3', '12 Nov 2026', 'Proposed'],
    ['SC-03', 'Automatic email ingestion via forwarding', 'Scope 4.2 (F2), 4.3 (X1), 4.4, 7, 8.2; Feasibility 4.1', '12 Nov 2026', 'Proposed'],
    ['SC-04', 'Askari Bank source; counterparties and own-transfer detection', 'Scope 4.2 (F2, "one or two sources"), 4.4', '12 Nov 2026', 'Proposed'],
    ['SC-05', 'Shared Gmail inbox for alerts; backend on Vercel', 'SC-02 (backend host); SC-03 (inbound handler, cost)', '13 Nov 2026', 'Proposed'],
    ['SC-06', 'Pots kept in accounts; pot moves on own transfers; registered loans', 'Scope 4.2 (F1, F10); SRS REQ-LED-06, 4.12', '14 Nov 2026', 'Proposed'],
    ['SC-07', 'Near-instant alerts through Gmail push notifications', 'SC-05 (5-minute polling); SRS NFR-PRF-02', '14 Nov 2026', 'Proposed'],
    ['SC-08', 'Suggestion modes, daily safe-to-spend amount, quick cash entry', 'Scope 4.2 (F1, F3, F7); SRS 4.2, 4.5, 4.9', '15 Nov 2026', 'Proposed'],
    ['SC-09', 'Split one payment into parts; one repayment for several loans', 'Scope 4.2 (F1, F4, F10); SRS 4.6', '16 Nov 2026', 'Proposed'],
    ['SC-10', 'People with netted loans; account for every pot and part; money to move; guards', 'Scope 4.2 (F1, F10); SRS 4.2, 4.6, 4.12', '16 Nov 2026', 'Proposed'],
    ['SC-13', 'Pots cannot pay what they do not hold', 'SRS 4.1 (REQ-LED-17)', '17 Nov 2026', 'Approved and implemented (17 Nov 2026)'],
    ['SC-14', 'Hardening from an edge-case audit; Google sign-in', 'SRS 4.1, 4.2, 4.3, 4.15', '18 Nov 2026', 'Approved and implemented (18 Nov 2026)'],
    ['SC-20', 'Faster start; Afford and Check balance off Home', 'SRS NFR-PRF-04 (new), REQ-PWA-02, 3.1', '21 Nov 2026', 'Approved and implemented (21 Nov 2026)'],
    ['SC-19', 'Labels, spending reviews, Ask Tally answers about spending', 'SRS 4.19, 4.20 (new); REQ-AI-11, -12', '21 Nov 2026', 'Approved and implemented (21 Nov 2026)'],
    ['SC-18', 'Tally installable as an app, with its own icon', 'SRS 4.18 (new), 3.3, 3.4', '21 Nov 2026', 'Approved and implemented (21 Nov 2026)'],
    ['SC-17', 'Notifications in the app and on the phone', 'SRS 4.17 (new), 3.3, 3.4, B.5', '21 Nov 2026', 'Approved and implemented (21 Nov 2026)'],
    ['SC-16', 'Ask Tally reworked: chat, questions about money, current models', 'SRS 4.16 (REQ-AI-01 to -10), 3.3', '21 Nov 2026', 'Approved and implemented (21 Nov 2026)'],
    ['SC-15', 'Ask Tally: describe money in plain words', 'SRS 4.16 (new), 7.2', '20 Nov 2026', 'Approved and implemented (20 Nov 2026)'],
    ['SC-12', 'Settle up with a person in one payment', 'SRS 4.12 (REQ-LON-14)', '16 Nov 2026', 'Approved and implemented (16 Nov 2026)'],
    ['SC-11', 'Loans kept in step between two linked Tally users', 'Scope 4.2 (F10, new); SRS 4.15', '16 Nov 2026', 'Approved and implemented (16 Nov 2026)'],
  ]),
);

// ---------- 3. Change requests ----------
children.push(h1('3. Change Requests'));

// SC-01
children.push(
  h2('SC-01: Retain Both an LLM and an ML Classifier as Candidates'),
  crTable([
    ['Requested by', 'Group 3 Team'],
    ['Date', '11 October 2026'],
    ['Status', 'Approved (recorded in Scope Document [2], Section 11)'],
    ['Description', 'Kept both a lightweight LLM and a simpler ML classifier as candidate suggestion approaches, deferring the final choice to an empirical evaluation against a payee-only baseline.'],
    ['Affected features', 'F3 (Contextual Model Suggestions)'],
    ['Impact', 'Fits within the 24 person-hour AI evaluation allocation; improves empirical rigour.'],
  ]),
  p('Carried over from the Scope Document for completeness; no further action required.', { italics: true }),
);

// SC-02
children.push(
  h2('SC-02: Hosted Split Deployment'),
  crTable([
    ['Requested by', 'Group 3 Team'],
    ['Date', '12 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', 'Tally will be deployed as a hosted web application instead of running only on localhost:\n• Frontend: React single-page application hosted on Vercel.\n• Backend: Python/FastAPI service hosted on a platform such as Render, Railway or Fly.io.\n• Database: managed PostgreSQL (for example Neon or Supabase) in production; SQLite remains available for local development and automated tests through a database abstraction layer.'],
    ['Rationale', 'The team intends Tally to be a usable product beyond the course assessment, which requires access from any device without running a local server. Vercel was already named as the deployment target in Feasibility Report [1], Section 4.1. Vercel serverless functions do not retain a local disk between requests, so the backend and database are hosted separately.'],
    ['Supersedes', '• Scope [2] 4.1 and 4.4: "local web application running on localhost" and "local SQLite database".\n• Scope [2] 7: hosting cost of PKR 0 using localhost deployment.\n• Scope [2] 8.1 and Feasibility [1] 4.3: ledger data stays in local storage.'],
    ['New requirements introduced', '• User registration, login and session handling.\n• Strict per-user data isolation (each user sees only their own workspace).\n• Encryption in transit (HTTPS) and at rest (provider-managed).\n• User-initiated deletion of all of their stored data.\n• Pilot consent wording updated to cover cloud storage.\n• Deployment, environment configuration and continuous integration.'],
    ['Unchanged', 'Single personal workspace per user, PKR only, no shared group data, and all model safety guardrails (X6).'],
    ['Effort impact', 'Estimated 10 to 15 additional person-hours (authentication, deployment, CI), drawn from the 20-hour contingency.'],
    ['Cost impact', 'Free tiers are expected to keep hosting at PKR 0. Exact tier limits are to be confirmed before deployment (TBD). Any paid tier draws from the PKR 3,000 cap.'],
    ['Risks', '• Free-tier backends may sleep when idle, causing a slow first request.\n• Hosting real financial records increases the impact of a security failure (raises R5).\nMitigation: authentication on every API route, restricted CORS, no raw-data logging, anonymised fixtures in tests.'],
  ]),
);

// SC-03
children.push(
  h2('SC-03: Automatic Email Ingestion via Forwarding'),
  crTable([
    ['Requested by', 'Group 3 Team'],
    ['Date', '12 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', 'Transaction alerts will be captured automatically from email instead of being pasted or uploaded manually:\n1. The user creates a filter in their own mailbox that auto-forwards alert emails from the supported sources to a personal Tally ingestion address.\n2. An inbound email handler (Cloudflare Email Routing with an Email Worker) receives each forwarded message and passes it to the FastAPI ingestion endpoint.\n3. The existing parser, validation and duplicate checks post the transaction to the account and the Pending allocation.\nManual paste and CSV import are retained as a fallback.'],
    ['Supported sources', 'Meezan Bank and NayaPay alert emails. This fixes the "one or two supported sources" left open in Scope [2] 4.2 (F2).'],
    ['Rationale', 'Scope [2] X1 excluded continuous email capture because reading Gmail requires restricted OAuth scopes and Google app verification. Forwarding needs no access to the user\'s mailbox, so that obstacle does not apply. Only the alert emails the user chooses to forward leave their inbox, which minimises the personal data Tally receives. The approach also works with mail providers other than Gmail.'],
    ['Rejected alternatives', '• Gmail API in OAuth Testing mode: limited to 100 test users, authorisations expire after seven days, and users see an unverified-app warning.\n• IMAP with app passwords: requires storing credentials to the user\'s whole mailbox, which conflicts with the rule that Tally never requests passwords.'],
    ['Supersedes', '• Scope [2] X1: continuous email capture is now in scope through user-configured forwarding. Direct reading of a user\'s mailbox through the Gmail API or IMAP remains out of scope.\n• Scope [2] F2 and 4.4: manual import becomes the fallback rather than the primary input.\n• Scope [2] 7 and Feasibility [1] 4.1: "Automated Gmail OAuth capture is excluded".'],
    ['New requirements introduced', '• A unique, hard-to-guess ingestion address per user.\n• Acceptance only of messages forwarded from the user\'s confirmed email address and originating from a known bank sender, with DKIM/SPF results checked.\n• Handling of the mail provider\'s one-time forwarding confirmation message.\n• Parsers for the email bodies of Meezan Bank and NayaPay alerts.\n• Unknown or unparseable messages routed to the review inbox (no guessed postings, as in F4).'],
    ['Effort impact', 'Estimated 8 to 12 additional person-hours (inbound handler, sender verification, email parsing).'],
    ['Cost impact', 'Requires a domain managed on Cloudflare; registration cost is drawn from the PKR 3,000 cap (exact cost TBD). Email Routing and Workers are expected to stay within free limits.'],
    ['Risks', '• Spoofed or forged alert emails (new). Mitigation: sender and DKIM verification, confirmed forwarding address, duplicate checks, and user review for anything unusual.\n• Banks change email formats (existing R1). Mitigation: format validation and fallback to the review inbox.'],
  ]),
);

// SC-04
children.push(
  h2('SC-04: Askari Bank Source, Counterparties and Own-Transfer Detection'),
  crTable([
    ['Requested by', 'Group 3 Team'],
    ['Date', '12 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', '• Askari Bank Raast transfer alerts added as a third supported source (Scope F2 allowed "one or two").\n• Counterparties: people and merchants are remembered by bank and account last digits, so labels persist.\n• Transfers between the user\'s own accounts are detected and paired automatically.\n• Reversals are linked to the original payment; fees are stored separately.'],
    ['Rationale', 'The alert email analysis (DOC-01 to DOC-03) showed a third bank in active use, recipient details in most alerts, and frequent transfers between the user\'s own accounts that would otherwise look like spending and income.'],
    ['Supersedes', 'Scope [2] 4.2 F2 and 4.4: "one or two supported sources" becomes three.'],
    ['Security finding', 'Meezan and NayaPay send OTP emails from the same address as transaction alerts. Mitigated by exact-sender and subject allow-lists, an OTP detector that discards whole emails, a database-level guard and log scrubbing (docs/security/email-privacy.md).'],
    ['Effort impact', 'About 6 to 8 person-hours (parsers and counterparties); already implemented with automated tests.'],
    ['Cost impact', 'None.'],
  ]),
);

// SC-05
children.push(
  h2('SC-05: Shared Gmail Inbox for Alerts; Backend on Vercel'),
  crTable([
    ['Requested by', 'Group 3 Team'],
    ['Date', '13 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', 'Changes how SC-03 receives forwarded alerts and where SC-02 runs the backend:\n• Each user gets a private address tally.inbox+<token>@gmail.com on one Gmail account owned by the project. Gmail delivers every +token address to the same inbox.\n• A free external scheduler calls the backend every 5 minutes. The backend reads the inbox over IMAP (TLS), processes each message with the existing parsers and checks, and permanently deletes it.\n• The FastAPI backend runs on Vercel (Hobby) next to the frontend instead of Render, Railway or Fly.io. The database is managed PostgreSQL (Neon or Supabase, see the cost and risk rows).'],
    ['Rationale', 'SC-03 needed a domain on Cloudflare for Email Routing. The team has decided not to buy a domain, and a Vercel address cannot receive email. Gmail plus-addressing gives every user a private address at no cost. Running the backend on Vercel removes one hosting provider and the cold-start sleep of free Render instances.'],
    ['Security', 'Layered checks, in order; a message failing any check is deleted and nothing from it is stored:\n1. The +token (130 bits of randomness) must belong to a user.\n2. After Gmail\'s forwarding confirmation, only the Gmail account that confirmed may forward for that user (X-Forwarded-For).\n3. The original sender must be an exact bank transaction address.\n4. The bank\'s DKIM signature must pass, read only from the Authentication-Results header that Gmail adds on arrival.\n5. The existing OTP and password screening, database guard and log scrubbing (SC-04) still apply.\nThe IMAP app password belongs to Tally\'s own inbox only. Users\' mailbox passwords are still never requested, as SC-03 requires.'],
    ['Supersedes', '• SC-02: "Backend: Render, Railway or Fly.io" becomes Vercel.\n• SC-03 steps 2 and Cost impact: Cloudflare Email Routing and the domain are no longer needed.\n• SC-03 "the approach also works with mail providers other than Gmail": the first release supports forwarding from Gmail only (sender lock relies on Gmail\'s forwarding headers).'],
    ['New requirements introduced', '• Scheduler-only poll endpoint protected by a shared secret.\n• The database is not opened when the inbox is empty.\n• Messages stay in the inbox if the database is unavailable, and are processed on the next run.\n• Users can regenerate their address; the old one stops working immediately.'],
    ['Effort impact', 'About 4 to 6 person-hours (inbox reader, poller, migrations, deployment files); implemented with 24 automated tests.'],
    ['Cost impact', 'PKR 0. Removes the domain cost from SC-03. All services are free tiers (deployment and capacity document, docs/05-deployment).'],
    ['Risks', '• Free database compute: Neon Free allows 100 compute-hours a month, which a measured model shows is used up at roughly 50 daily-active users. Supabase Free has no compute-hour cap but 500 MB of storage. Mitigation: Supabase for the 500-user target, Neon for development; the change is one connection string.\n• Alerts are delayed by up to 5 minutes (scheduler interval).\n• Google could lock the shared inbox for unusual activity. Mitigation: dedicated account with 2-Step Verification; manual paste and CSV import remain as fallback.'],
  ]),
);

// SC-06
children.push(
  h2('SC-06: Pots Kept in Accounts, Pot Moves on Own Transfers, and Registered Loans'),
  crTable([
    ['Requested by', 'Hamza Arif (team member), from live use of the deployed app'],
    ['Date', '14 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Source', 'Feedback from the first real use of Tally with real Meezan, NayaPay and Askari alerts (13 to 14 November 2026). It is a team member\'s own requirement, not an interview or survey result; the planned interviews (TBD-5) will be asked about it and their answers recorded separately.'],
    ['Description', '1. Home account for pots. Each spending pot can be marked as kept in one bank account (for example, Mess and a roommate\'s funds kept in Meezan). The Pots page groups pots by account and shows any money in an account that no pot claims. System pots (Pending, Unallocated) have no home account.\n2. Pot moves on own transfers. When a transfer between two of the user\'s accounts is recognised, and either account holds pots, the user is asked which pot the money left and which pot it joined. Tally pre-fills its best guess (the pots used the last time money moved between the same accounts, otherwise the sending account\'s pot that covers the amount and the receiving account\'s largest pot). The user can confirm, change, split the amount across pots, say that no pot changed, or undo.\n3. Registered loans. A Loans page lets the user record money borrowed (they owe) and money lent (owed to them): person, amount, date, optional due date and optional pot. Repayments are typed in or linked to a real transaction going the right way. For a borrowed loan kept in a pot, the pot shows how much of it is owed and how much is the user\'s own.\n4. Loan details when sorting. Marking a transaction as a loan in Review asks which kind it is (money out: lent, or paying back a loan; money in: borrowed, or being paid back), who, and for a repayment which loan. The loan register is updated in the same step, so there is one kind of loan, not two. Loan transactions sorted earlier can be added to the register in one step.\n5. Repayment guesses. Money from someone the user lent to, or to someone they borrowed from, that fits what is still owed is suggested as a repayment of that loan (an exact match first). The user still confirms every loan.'],
    ['Revision (15 Nov 2026)', 'In live use a transfer from a bank account to a wallet was sorted as an own transfer although the wallet sent no alert. Only the sending side was recorded, so the wallet balance stayed short and no pot question was asked. The change now requires both sides: the user names the other account and Tally links the matching transaction there or records that side itself; otherwise the transaction stays in Review. A late alert for a side Tally recorded is attached to it, not posted twice. Own transfers cannot be made into rules. One-sided transfers sorted earlier are listed in Review (SRS REQ-CPY-09, -10). About 3 person-hours; 7 backend tests and 1 end-to-end test added.'],
    ['Rationale', 'With money spread over several accounts, users think of each account as holding particular pots. Treating own transfers as pot-neutral (SRS REQ-LED-06) left pots out of step with where the money actually was. Loans recorded only by sorting transactions could not represent money borrowed before using Tally, and gave no view of what the user owes.'],
    ['Supersedes', '• SRS REQ-LED-06: an own transfer still never changes the combined balance, but pot balances may now change through the pot move the user confirms.\n• SRS 4.12 (F10, Could): extended from loans given only to borrowed and lent loans with a register and repayments; sorting a transaction as a loan now records it on the register; priority raised to Should because it is built and in use.'],
    ['Safeguards', '• Pot moves change no account balance and keep the ledger invariant (REQ-LED-04).\n• A pot move must take money from a pot kept in the sending account and put it in a pot kept in the receiving account; protected pots still need confirmation.\n• A repayment is never linked to a loan automatically (REQ-LON-03 still holds): guesses are suggestions the user confirms. A repayment cannot exceed what is owed, and one transaction can repay only one loan.'],
    ['Effort impact', 'About 10 to 12 person-hours (data model and migrations, ledger operations, API, four screens); implemented with 40 backend tests and 3 end-to-end tests.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', '• A wrong pre-filled guess could be confirmed without reading. Mitigation: nothing moves until the user confirms, and every move can be undone.\n• Users who keep pots without home accounts see no change.'],
  ]),
);

// SC-07
children.push(
  h2('SC-07: Near-Instant Alerts through Gmail Push Notifications'),
  crTable([
    ['Requested by', 'Hamza Arif (team member), from live use of the deployed app'],
    ['Date', '14 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', 'Gmail\'s watch API publishes a notification to a Google Cloud Pub/Sub topic whenever the Tally inbox changes. Pub/Sub pushes it to the backend, which runs the same inbox read as the scheduler. Alerts reach Tally within seconds instead of within 5 minutes. The 5-minute scheduler stays on as a fallback and renews Gmail\'s watch once a day (a watch lapses after 7 days).'],
    ['Rationale', 'Users expect a payment to appear while they still remember it; a delay of up to 5 minutes made Tally feel broken during the first live test.'],
    ['Security', '• The push endpoint acts only on requests signed by Google (OIDC token) for the project\'s own Pub/Sub service account and audience; anything else is refused. The notification body is ignored.\n• The inbox account grants only the gmail.metadata scope, which can start notifications and read the inbox address but not message content. Any other Google account is refused at sign-in. The refresh token is stored encrypted.\n• A message read by two overlapping runs is processed once: each run first claims the message by its SHA-256 digest (no content stored, kept 3 days).'],
    ['Supersedes', '• SC-05 risk "Alerts are delayed by up to 5 minutes" and SRS NFR-PRF-02 (6 minutes): seconds with push, 6 minutes on fallback.'],
    ['Effort impact', 'About 4 to 5 person-hours; implemented with 24 automated tests. Verified live on 14 November 2026: a NayaPay alert was posted 5 seconds after the payment.'],
    ['Cost impact', 'PKR 0. Gmail API and Pub/Sub free tier (10 GB a month; one notification is under 1 KB). No billing account was needed.'],
    ['Risks', '• The Google sign-in screen warns that the app is unverified, because gmail.metadata is a restricted scope. Only the project\'s own inbox account ever signs in, so this affects the team, not users.\n• If Google stops sending notifications, alerts fall back to the 5-minute scheduler.'],
  ]),
);

// SC-08
children.push(
  h2('SC-08: Suggestion Modes, Daily Safe-to-Spend Amount, Quick Cash Entry'),
  crTable([
    ['Requested by', 'Team, from interviews INT-01 to INT-05 (synthesis report received 15 November 2026)'],
    ['Date', '15 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', '• How suggestions are used becomes a user setting: always ask (default), apply an unanswered suggestion after 24 hours, or no suggestions (SRS REQ-SUG-09).\n• The user can record the day of the month their money arrives; Home then shows what is free to spend divided over the days until then (REQ-AFF-05).\n• Cash spending can be entered with an amount and one tap on a pot (REQ-LED-13).'],
    ['Rationale', '• The five interviewees wanted different amounts of automation: INT-01 wants to be asked first, INT-04 wants it fully automatic, INT-05 wants a prompt with the guess applied if ignored, INT-03 wants none. One fixed behaviour cannot serve all four.\n• INT-05 already divides the remaining money by the days until the next allowance by hand; INT-02 runs out mid-month; INT-04 asks how much can be allocated.\n• INT-01 and INT-03 spend mostly in cash, in many small amounts, and found entry in existing apps too slow.'],
    ['Safeguards', '• The default is unchanged: nothing is sorted without the user unless they choose the automatic mode.\n• In the automatic mode the system never decides a loan, a protected pot, a transfer or a first-time counterparty (REQ-SUG-05 still holds), marks what it sorted, and every such assignment can be undone (REQ-REV-04).\n• The daily amount is calculated by application code and moves no money.\n• Quick cash entry asks twice before spending from a protected pot.'],
    ['Not included', 'Push notifications and support for further banks and SMS-only wallets (Easypaisa, HBL, SadaPay, JazzCash) were also raised. They are held until the remaining interviews and the questionnaire show how common they are.'],
    ['Evidence note', 'Based on a synthesis report of five interviews. Raw notes and consent records are to be filed with the elicitation documents; further interviews and the questionnaire are pending (SRS TBD-5).'],
    ['Effort impact', 'About 6 to 8 person-hours; implemented with 4 backend tests, 5 unit tests and 2 end-to-end tests.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', '• A wrong automatic assignment could go unnoticed. Mitigation: opt-in only, limited to ordinary purchases and income with history behind them, marked and undoable.\n• Five interviews are a small sample. Mitigation: all three changes are optional for the user and do not alter the default behaviour.'],
  ]),
);


// SC-09
children.push(
  h2('SC-09: Splitting One Payment into Parts'),
  crTable([
    ['Requested by', 'Team, from use of the live system and interviews INT-01 to INT-05'],
    ['Date', '16 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', '• A payment can be divided, when it is sorted or afterwards, into two to twelve parts. Each part has an amount, what it was, and a pot (SRS REQ-REV-06).\n• A part that repays a loan names the loan, so one payment can repay several loans at once (REQ-REV-07).\n• Undoing the split returns the payment to Pending in one step (REQ-REV-08).'],
    ['Rationale', 'A single payment often covers several things: one repayment settles more than one loan, or one transfer is part rent and part spending. Until now the whole amount went into one pot and the user had to move the rest by hand afterwards, which was slow and left the ledger harder to follow.'],
    ['Safeguards', '• The parts must add up exactly to the payment; otherwise nothing is saved.\n• All pot changes are one journal entry, so the ledger invariant holds and undo is one reversal.\n• Loan parts are checked for direction and for the amount still owed.\n• Own transfers and reversals cannot be split.'],
    ['Not included', 'Splitting a payment across accounts, and creating a new loan from a part, are not part of this change.'],
    ['Effort impact', 'About 5 to 7 person-hours; implemented with 9 backend tests and 1 end-to-end test.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'A split is more to understand than one pot. Mitigation: the single-pot path is unchanged and splitting is an optional button.'],
  ]),
);


// SC-10, SC-11
children.push(
  h2('SC-10: People, Accounts for Every Part, Money to Move'),
  crTable([
    ['Requested by', 'Team member, from live use of the app (16 November 2026)'],
    ['Date', '16 November 2026'],
    ['Status', 'Proposed (instructor to be informed)'],
    ['Description', '• Loans belong to a person from a saved list, so one friend is never entered twice. The Loans page groups by person with one net figure and expands to the individual loans, each with a label and date (SRS REQ-LON-11 to -13).\n• Every pot has a home account, and every part of a split names an account (REQ-LED-14, REQ-REV-09).\n• When money sits in a different account from the one its pot belongs to, Home and Pots list "Money to move". The user marks it moved with one tap, which Tally trusts, and a later bank alert attaches to it (REQ-LED-15).\n• Review offers "Keep in <account> for now" (REQ-REV-10). Moving money above a pot\'s balance is refused, Unallocated is renamed "Not in a pot yet" (REQ-LED-16), and Reversal is offered only when an original is found (REQ-REV-11).'],
    ['Rationale', 'A payment recorded as going to a pot in another bank left money in the wrong account with nothing to remind the user, and a one-sided Reversal left money stuck in Pending. Loans with one friend were hard to total because each was a separate row.'],
    ['Safeguards', '• Money to move is trusted on the user\'s word but still posts a two-sided transfer, so account totals stay equal to pot totals.\n• A late alert is attached, not posted twice.\n• People are merged, never deleted with loans.'],
    ['Effort impact', 'About 10 to 14 person-hours.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'More screens to learn. Mitigation: the single-account case sets everything automatically.'],
  ]),
  h2('SC-20: A Faster Start and a Simpler Home'),
  crTable([
    ['Requested by', 'Team member (product owner), from live use, 21 November 2026'],
    ['Date', '21 November 2026'],
    ['Status', 'Approved and implemented, 21 November 2026.'],
    ['Description', 'Opening the app waited for the session check and then made about fifteen requests, several of them the same, including 500 transactions just to count a badge; on Vercel each can start its own cold function. Now: Home and the menu come in one request (GET /home); the user and the last Home figures are kept on the device so a refresh shows them at once while fresh ones load (cleared on sign-out); screens other than Home and sign-in load their code when first opened (the first download fell from 145 KB to 90 KB compressed). Can I afford it? and Check balance leave Home: Check balance moves to Accounts, Can I afford it? stays in More and Ask Tally answers it. New NFR-PRF-04; REQ-PWA-02 reworded.'],
    ['Rationale', 'The app felt slow after every refresh, and the two Home shortcuts were used rarely and took the space of what students check most: what they spent this week.'],
    ['Effort impact', 'About 4 to 5 person-hours.'],
    ['Cost impact', 'PKR 0; fewer function calls on Vercel.'],
    ['Risks', 'Figures from the last visit shown for a moment (mitigated: replaced within the first request; kept only for the signed-in user and deleted on sign-out).'],
  ]),
  h2('SC-19: Labels and Spending Reviews'),
  crTable([
    ['Requested by', 'Team member (product owner), from live use, 21 November 2026'],
    ['Date', '21 November 2026'],
    ['Status', 'Approved and implemented, 21 November 2026.'],
    ['Description', 'Labels say what money was for (Food, Laundry, Transport…), separately from the pot it came from: a ready-made set, the user\'s own added once and reused, filled in from the payee and remembered per payee (new feature 4.19, REQ-LBL-01 to -06). Spending reviews by day, week or month: spent, came in, what is left, by label, pot, payee and day, compared with the period before, on a Spending page, as a this-week card on Home, and as optional notifications every evening, Sunday evening or month end (new feature 4.20, REQ-REP-01 to -06). Ask Tally answers spending by label and by month, and lists the last transactions (REQ-AI-11, -12).'],
    ['Rationale', 'Tally knew which pot paid, but not what the money was spent on, so it could not answer "where did my money go this month?", the main question a budget tracker exists for.'],
    ['Effort impact', 'About 10 to 12 person-hours.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'Wrong automatic labels (mitigated: only from the user\'s own past choice or a clear word in the payee\'s name; one tap to change, and the change is remembered); too many notifications (mitigated: only the reviews the user chose, at most one per period, none for a quiet day).'],
  ]),
  h2('SC-18: Tally Installable as an App'),
  crTable([
    ['Requested by', 'Team member (product owner), 21 November 2026'],
    ['Date', '21 November 2026'],
    ['Status', 'Approved and implemented, 21 November 2026.'],
    ['Description', 'Tally becomes a Progressive Web App: a manifest, a tally-mark icon (standard and maskable, plus an iPhone home-screen icon), full-screen display, shortcuts to Ask Tally, cash spending and Review, an Install button in Settings (Add to Home Screen steps on iPhone), and a service worker that keeps the app shell for offline opening and shows push notifications. API responses are never cached. New feature 4.18, REQ-PWA-01 to -04.'],
    ['Rationale', 'Students open Tally many times a day on their phones; a home-screen app opens faster and full screen, and iPhones only allow web push for apps added to the Home Screen, so SC-17 needs it.'],
    ['Effort impact', 'About 3 to 4 person-hours.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'A cached old version after a release (mitigated: pages are fetched from the network first, the service worker file is never cached, old caches are deleted); stale balances on a shared phone (mitigated: nothing from the API is cached).'],
  ]),
  h2('SC-17: Notifications in the App and on the Phone'),
  crTable([
    ['Requested by', 'Team member (product owner), 21 November 2026'],
    ['Date', '21 November 2026'],
    ['Status', 'Approved and implemented, 21 November 2026.'],
    ['Description', 'A notifications list under a bell with an unread count, and Web Push to devices where the user allows it. Notified: a bank alert recorded (with what to do next), an alert that needs a look, 80% and 100% of a spending limit, a linked friend adding or changing a shared loan, and bills or loans due today or tomorrow (from the 5-minute scheduler). Each event is announced once; push is sent only after the change is saved; the user chooses which kinds reach the phone. New feature 4.17, REQ-NOT-01 to -08.'],
    ['Rationale', 'Alerts already reach Tally within seconds (SC-07), but the user only found out by opening the app; an alert that could not be read sat unnoticed in Review, and limits and due dates were only visible on their own pages.'],
    ['Effort impact', 'About 8 to 10 person-hours.'],
    ['Cost impact', 'PKR 0. Web Push is free; the VAPID key pair is generated once and kept in the server environment.'],
    ['Risks', 'Too many notifications (mitigated: once per event, per-kind switches, the in-app list keeps everything); a push revealing money details on a lock screen (mitigated: only the title and one line, which the user can turn off per kind); push services seeing content (mitigated: messages are encrypted for the device, RFC 8291).'],
  ]),
  h2('SC-16: Ask Tally Reworked'),
  crTable([
    ['Requested by', 'Team member (product owner), from live use, 21 November 2026'],
    ['Date', '21 November 2026'],
    ['Status', 'Approved and implemented, 21 November 2026.'],
    ['Description', 'Ask Tally becomes a short chat. The model answers with one JSON object holding a reply and a list of actions, so one message can hold several events; questions about the user\'s money (free to spend, a pot or account, spending by period, who owes whom, recent payments, bills due) are answered by Tally from the ledger while the model only picks the question; follow-ups correct the drafts; drafts are shown as one line each with only missing fields asked. Models changed to gpt-oss-120b with gpt-oss-20b as backup. SRS 4.16 revised; new REQ-AI-08 to -10.'],
    ['Rationale', 'In live use the assistant felt poor: its backup model (llama-3.1-8b-instant) had been shut down by Groq on 16 August 2026, the main model can make only one tool call per turn so "chai 120 and lent Ali 300" lost an event, questions about money got "nothing to record", and the full forms for every draft made the screen feel like a gimmick.'],
    ['Effort impact', 'About 5 to 6 person-hours.'],
    ['Cost impact', 'PKR 0 on the Groq free tier.'],
    ['Risks', 'The larger model being slower (mitigated: 6-second leash, then the faster backup); a wrong figure from the model (mitigated: the model never sees balances and any number it states is not shown; answers come from the ledger).'],
  ]),
  h2('SC-15: Ask Tally, a Plain-Language Assistant'),
  crTable([
    ['Requested by', 'Team member (product owner), 20 November 2026'],
    ['Date', '20 November 2026'],
    ['Status', 'Approved and implemented, 20 November 2026.'],
    ['Description', 'A small language model with tools: the user types what happened ("lent Hassan 500 from Meezan"), the model proposes tool calls, and Tally shows each as a filled-in form to check, edit and confirm. Nothing is saved before the user confirms, and confirmed changes go through the normal checks. New feature 4.16, REQ-AI-01 to -07, including voice notes transcribed with Groq Whisper. Settles TBD-2 for the assistant.'],
    ['Rationale', 'Typing amounts, picking accounts and pots for every cash payment or loan is the slowest part of using Tally on a phone; the assistant fills the forms from one sentence while the user stays in control.'],
    ['Effort impact', 'About 6 person-hours.'],
    ['Cost impact', 'PKR 0 on the Groq free tier (roughly 30 requests a minute); a per-user limit of 20 a minute keeps within it.'],
    ['Risks', 'The model misreading a sentence (mitigated: every field is shown and editable, unknown names are highlighted, nothing is saved without Confirm); the provider being slow or down (mitigated: backup model, time limit, forms still work); privacy (mitigated: only names and the sentence are sent, and only with AI help turned on).'],
  ]),
  h2('SC-14: Hardening From an Edge-Case Audit, and Google Sign-In'),
  crTable([
    ['Requested by', 'Team member, after an outside review of the live app (17 and 18 November 2026)'],
    ['Date', '18 November 2026'],
    ['Status', 'Approved and implemented, 18 November 2026.'],
    ['Description', 'An audit of every write endpoint and the alert pipeline found 12 flaws (docs/06-implementation/Audit-Findings.md, AF-01 to AF-12). Added: Continue with Google; password reset by emailed code; ending every session at once; renaming and archiving accounts and fixing their last digits; date and name checks; keeping two identical typed-in entries; refusing typed-in transfers larger than the account holds; a per-user log of received alert emails; 7-day pairing links (SRS REQ-AUTH-07 to -09, REQ-LED-18 to -20, REQ-ING-14, REQ-P2P-07).'],
    ['Rationale', 'An Askari to Meezan transfer reached Tally and vanished without trace, and the review showed other inputs that could quietly corrupt balances or lock a user out.'],
    ['Effort impact', 'About 6 to 8 person-hours.'],
    ['Cost impact', 'PKR 0. Reset codes are sent from the existing Tally inbox.'],
    ['Risks', 'Reset emails landing in spam or SMTP being blocked. Mitigation: the page says so instead of pretending a code was sent, and Google sign-in remains a way back in.'],
  ]),
  h2('SC-13: Pots Cannot Pay What They Do Not Hold'),
  crTable([
    ['Requested by', 'Team member, from live use (17 November 2026)'],
    ['Date', '17 November 2026'],
    ['Status', 'Approved and implemented, 17 November 2026.'],
    ['Description', 'A PKR 140 repayment could be sorted into a pot holding PKR 0, leaving it at minus PKR 140. Money going out is now paid only from pots that hold it; Review greys out pots that are short, a refused re-sort changes nothing, and rules or automatic sorting leave such payments in Review (SRS REQ-LED-17).'],
    ['Rationale', 'A pot is money set aside; spending from an empty pot hides where the money really came from.'],
    ['Effort impact', 'About 2 person-hours.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'A real payment with no pot able to cover it. Mitigation: the user moves money into a pot first or splits the payment across pots.'],
  ]),
  h2('SC-12: Settle Up With a Person in One Payment'),
  crTable([
    ['Requested by', 'Team member, from live use (16 November 2026)'],
    ['Date', '16 November 2026'],
    ['Status', 'Approved and implemented, 16 November 2026.'],
    ['Description', 'Paying the net amount owed to a person (for example PKR 100 when owing PKR 170 and being owed PKR 70) now settles every open loan with them in one step. Review suggests this first when the amount matches the net, and a single loan second. A linked person sees it as one item ("settled up · 2 loans cleared", the PKR 100 that moved, and the loans on request) rather than separate repayments (SRS REQ-LON-14).'],
    ['Rationale', 'Tally suggested the PKR 100 was part of the PKR 170 loan, leaving both loans open although the user had squared up.'],
    ['Effort impact', 'About 2 to 3 person-hours.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'Settling the wrong person. Mitigation: it needs the exact net and the user\'s OK, and undoing the sort reopens the loans.'],
  ]),
  h2('SC-11: Loans Kept in Step Between Users'),
  crTable([
    ['Requested by', 'Team member (16 November 2026)'],
    ['Date', '16 November 2026'],
    ['Status', 'Approved and implemented, 16 November 2026. The instructor should be informed because it is the only feature where one user\'s data reaches another.'],
    ['Description', 'Two users link once per person by a link or QR code. After that every loan and repayment either records with the other appears on both sides, marked To review on the side that did not record it, which confirms it, proposes a different amount (the other side accepts or keeps theirs) or removes its copy (SRS feature 4.15, REQ-P2P-01 to -06).'],
    ['Rationale', 'Both people should know the same amount is owed, and a disagreement should be seen early.'],
    ['Safeguards', '• Linking needs both users; nothing but the loans between the two is shared.\n• Random unguessable link; no search for users.\n• Either side can unlink at any time; each keeps their copy.\n• Deleting an account unlinks everything.'],
    ['Effort impact', 'About 14 to 18 person-hours.'],
    ['Cost impact', 'PKR 0.'],
    ['Risks', 'Privacy and unwanted links. Mitigation: a link does nothing until the other user opens it signed in and chooses to link; either side can unlink.'],
  ]),
);

// ---------- 4. Cumulative impact ----------
children.push(
  h1('4. Cumulative Impact Assessment'),
  table([2600, 2200, 2200, W - 7000], [
    ['Resource', 'Baseline', 'Proposed Changes', 'Position'],
    ['Person-hours', '160 planned + 20 contingency', 'SC-02: 10 to 15\nSC-03: 8 to 12\nSC-04: 6 to 8\nSC-05: 4 to 6\nSC-06: 13 to 15\nSC-07: 4 to 5\nSC-08: 6 to 8\nSC-09: 5 to 7\nSC-10: 10 to 14\nSC-11: 14 to 18\nSC-12: 2 to 3\nSC-13: 2\nSC-14: 6 to 8\nSC-15: 6\nSC-16: 5 to 6\nSC-17: 8 to 10\nSC-18: 3 to 4\nSC-19: 10 to 12\nSC-20: 4 to 5', '126 to 164 hours against a 20-hour contingency'],
    ['Cash', 'Up to PKR 3,000 (LLM inference)', 'None (SC-05 removed the domain cost; SC-07 uses free tiers; hosting stays on free tiers)', 'Full PKR 3,000 remains for inference'],
    ['Feature freeze', 'End of Week 4', 'No change', 'Unchanged'],
  ]),
  p(''),
  p('The changes exceed the 20-hour contingency. In line with the de-scoping rule in Scope [2] Section 11, the team will drop F11 (recurring-pattern suggestions) first if progress slips. F10 (personal loans) is now built and in use (SC-06), so it is no longer a candidate for dropping. Core budgeting, ledger testing and the LLM-versus-ML evaluation are protected.'),
);

// ---------- 5. Approval ----------
children.push(
  new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: true, children: [new TextRun('5. Approval')] }),
  p('By signing below, the Product Lead and the Course Instructor approve the change requests marked Approved in Section 2.'),
  table([2600, 2200, 2100, W - 6900], [
    ['Name', 'Role', 'Signature', 'Date'],
    ['Nohail Faraz', 'QA and Product Lead', '', ''],
    ['Engr. Israr Ahmad', 'Course Instructor', '', ''],
  ]),
);

const doc = new Document({
  creator: 'Group 3',
  title: 'Tally Scope Change Log',
  styles: {
    default: { document: { run: { font: FONT, size: 22 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { font: FONT, size: 30, bold: true, color: '1F3864' },
        paragraph: { spacing: { before: 320, after: 140 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { font: FONT, size: 25, bold: true, color: '2F5496' },
        paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [{ reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
    headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: 'Scope Change Log | Tally', size: 18, color: '808080', font: FONT })] })] }) },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: 'Tally | ', size: 18, color: '808080', font: FONT }), new TextRun({ children: [PageNumber.CURRENT], size: 18, color: '808080', font: FONT })] })] }) },
    children,
  }],
});

Packer.toBuffer(doc).then(b => fs.writeFileSync(require('path').join(process.env.OUT || '.', 'Scope-Change-Log.docx'), b));
