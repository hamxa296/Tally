const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType,
  ShadingType, AlignmentType, HeadingLevel, Header, Footer, PageNumber,
  LevelFormat, BorderStyle, PageBreak, ImageRun, ExternalHyperlink,
} = require('docx');
const path = require('path');
const { features } = require('./content');
const { useCases } = require('./usecases');

// Diagrams are rendered from diagrams/*.dot and *.mmd (see diagrams/README.md).
function figure(file, caption, maxH = 820) {
  const buf = fs.readFileSync(path.join(__dirname, 'diagrams', file));
  const w0 = buf.readUInt32BE(16), h0 = buf.readUInt32BE(20);
  let w = 600, h = Math.round(h0 * 600 / w0);
  if (h > maxH) { w = Math.round(w * maxH / h); h = maxH; }
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
      children: [new ImageRun({ type: 'png', data: buf, transformation: { width: w, height: h } })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 },
      children: [new TextRun({ text: caption, italics: true, size: 18, font: FONT })] }),
  ];
}

const FONT = 'Calibri';
const W = 9026;

const URL_RE = /(https?:\/\/[^\s)'"<>]+)/g;
// split a string so every URL becomes a real clickable hyperlink
function linkify(text, base = {}) {
  return String(text).split(URL_RE).filter(x => x !== '').flatMap(part => {
    if (!/^https?:\/\//.test(part)) return [new TextRun({ text: part, font: FONT, ...base })];
    const m = part.match(/[.,;:]+$/); const trail = m ? m[0] : ''; const url = trail ? part.slice(0, -trail.length) : part;
    const out = [new ExternalHyperlink({ link: url, children: [new TextRun({ text: url, font: FONT, ...base, color: '0563C1', underline: {} })] })];
    if (trail) out.push(new TextRun({ text: trail, font: FONT, ...base }));
    return out;
  });
}
const runs = (t, base = {}) => (Array.isArray(t) ? t : [t]).flatMap(r =>
  typeof r === 'string' ? linkify(r, base) : (typeof r.text === 'string' && /https?:\/\//.test(r.text) && !r.color ? linkify(r.text, { ...base, ...r, text: undefined }) : [new TextRun({ font: FONT, ...base, ...r })]));
const p = (t, o = {}) => new Paragraph({ spacing: { after: 120 }, alignment: o.align, children: runs(t, { bold: o.bold, italics: o.italics, size: o.size }) });
const h1 = (t, brk = true) => new Paragraph({ heading: HeadingLevel.HEADING_1, pageBreakBefore: brk, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const h3 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(t)] });
const bullet = (t) => new Paragraph({ numbering: { reference: 'bullets', level: 0 }, spacing: { after: 60 }, children: runs(t) });
const num = (t, ref) => new Paragraph({ numbering: { reference: ref, level: 0 }, spacing: { after: 60 }, children: runs(t) });
const gap = () => new Paragraph({ spacing: { after: 60 }, children: [] });

const b = { style: BorderStyle.SINGLE, size: 4, color: '808080' };
const borders = { top: b, bottom: b, left: b, right: b };
function table(widths, rows, opts = {}) {
  const hdr = opts.header === false ? 0 : 1;
  return new Table({
    width: { size: widths.reduce((a, c) => a + c, 0), type: WidthType.DXA },
    columnWidths: widths,
    rows: rows.map((r, i) => new TableRow({
      tableHeader: i < hdr, cantSplit: !opts.rowSplit,
      children: r.map((c, j) => new TableCell({
        width: { size: widths[j], type: WidthType.DXA }, borders,
        margins: { top: 50, bottom: 50, left: 90, right: 90 },
        shading: i < hdr ? { type: ShadingType.CLEAR, color: 'auto', fill: 'D9E2F3' } : undefined,
        children: String(c).split('\n').map(line => new Paragraph({ children: linkify(line, { bold: i < hdr, size: 19 }) })),
      })),
    })),
  });
}

let numRefs = [];
const newNumRef = () => { const r = 'n' + numRefs.length; numRefs.push(r); return r; };

const C = [];

// ================= COVER =================
// Follows the cover page of the official IEEE SRS template (docs/templates/IEEE-SRS-Template.doc):
// a thick rule, then right-aligned Arial bold title, "for", project name and by-lines.
const CF = 'Arial';
const coverHead = (text, size, spacing) => new Paragraph({ alignment: AlignmentType.RIGHT, spacing,
  children: [new TextRun({ text, bold: true, size, font: CF })] });
const byLine = (lines, after = 480) => new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { before: 240, after },
  children: lines.map((t, i) => new TextRun({ text: t, bold: true, size: 28, font: CF, break: i ? 1 : 0 })) });
C.push(
  new Paragraph({ alignment: AlignmentType.RIGHT, spacing: { before: 240, after: 0 },
    border: { top: { style: BorderStyle.SINGLE, size: 36, space: 1, color: '000000' } }, children: [] }),
  coverHead('Software Requirements Specification', 64, { before: 240, after: 720 }),
  coverHead('for', 40, { before: 0, after: 400 }),
  coverHead('Tally', 64, { before: 240, after: 720 }),
  byLine(['Version 3.7']),
  byLine(['Prepared by', 'Hamza Arif (2024206)', 'Saad Hasan Ellahie (2024545)', 'Ibrahim Umar (2024413)', 'Nohail Faraz (2024519)']),
  byLine(['Group 3, Software Engineering', 'Faculty of Computer Science and Engineering', 'Ghulam Ishaq Khan Institute of Engineering Sciences and Technology']),
  byLine(['Submitted to Engr. Israr Ahmad']),
  byLine(['1 December 2026'], 0),
);

// ================= TEAM (moved off the cover so the cover matches the template) =================
C.push(
  new Paragraph({ pageBreakBefore: true, spacing: { after: 160 }, children: [new TextRun({ text: 'Project Team', bold: true, size: 28, font: FONT })] }),
  p('BS Artificial Intelligence, 5th Semester. Group No: 3.'),
  table([2200, 3600, W - 5800], [
    ['Registration No.', 'Student Name', 'Role in Team'],
    ['2024206', 'Hamza Arif', 'Backend and ledger lead'],
    ['2024545', 'Saad Hasan Ellahie', 'AI and import lead'],
    ['2024413', 'Ibrahim Umar', 'Frontend lead'],
    ['2024519', 'Nohail Faraz', 'QA and product lead'],
  ]),
  gap(),
);

// ================= REVISION HISTORY / TOC =================
C.push(
  new Paragraph({ spacing: { before: 240, after: 160 }, children: [new TextRun({ text: 'Revision History', bold: true, size: 28, font: FONT })] }),
  table([2300, 1700, 3826, 1200], [
    ['Name', 'Date', 'Reason For Changes', 'Version'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '12 November 2026', 'Initial SRS baseline derived from the Project Scope Document v1.0, the Feasibility Report v1.2 and the Scope Change Log v1.0 (SC-01 to SC-03).', '1.0'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '12 November 2026', 'Added results of alert email analysis (DOC-01 to DOC-03): Askari Bank as a third source, counterparties and own-transfer detection (4.14), fees and reversal linking, and layered OTP protection (REQ-ING-08 to -11). Added Appendix F.', '1.1'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '12 November 2026', 'Added analysis diagrams (use case, context and level-1 DFD, ER, state, ingestion sequence) and use case descriptions (Appendix G). Aligned requirements with the implemented backend: exact sender check without a subject allow-list (REQ-ING-03), amount input limits (REQ-LED-11), request size limit, security headers and secret-leak tests (NFR-SEC-08 to -10). Traceability matrix now shows implementation status and the automated tests that verify each feature. Closed TBD-7; updated TBD-3.', '1.2'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '12 November 2026', 'Redrew all analysis models in UML following the course conventions, as editable draw.io sources: use case diagram with include and extend relationships, class diagram (replaces the ER diagram), three sequence diagrams, two communication diagrams, a state diagram and two activity diagrams with swimlanes. Rewrote Appendix G as fully dressed use cases (UC-01 to UC-14) matching the use case diagram. Updated the state model in B.2 to match the state diagram. Added wireframes of six main screens to 3.1 (Figures 3.1 and 3.2).', '1.3'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '13 November 2026', 'Applied SC-05: alerts arrive in a shared Gmail inbox read over IMAP instead of a Cloudflare Email Worker; backend hosted on Vercel with PostgreSQL on Neon or Supabase. Updated 2.1, 2.4 to 2.7, 3.3, 3.4, 4.3 (REQ-ING-03 to -06, new REQ-ING-12), NFR-PRF-02, NFR-SEC-04, 6.1, UC-05, UC-06, SD-01 and AD-01. Closed TBD-1 and TBD-6; narrowed TBD-3.', '1.4'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '14 November 2026', 'Applied SC-06 and SC-07, raised by a team member from the first live use of the app (not from interviews, which are still pending under TBD-5). SC-06: pots can be kept in a home account (new REQ-LED-12); a transfer between own accounts asks which pots moved (REQ-LED-06 superseded; new REQ-CPY-06 to -08); a loan register for money borrowed and lent with repayments and the amount owed shown on its pot; sorting a transaction as a loan asks for its details and records it on the register; repayments are suggested from open loans (4.12 raised to Should; new REQ-LON-04 to -10). SC-07: alerts arrive within seconds through Gmail push, with the scheduler as fallback (new REQ-ING-13; NFR-PRF-02 updated). Traceability matrix brought up to date with the built system. Closed TBD-3 for Meezan Bank and NayaPay.', '1.5'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '15 November 2026', 'Revised SC-06 after a transfer was sorted with one side only because the receiving wallet sent no alert, leaving that account short: an own transfer now always has both sides (REQ-CPY-08 reworded; new REQ-CPY-09 and -10). A team member found this while using the app; it did not come from interviews. Also added NFR-QUA-08 (a guided tour for new users), which supports usability objective O5.', '1.6'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '15 November 2026', 'Applied SC-08 from the first five interviews (INT-01 to INT-05): a setting for how suggestions are used (REQ-SUG-09), a daily safe-to-spend amount (REQ-AFF-05) and quick cash entry (REQ-LED-13). The interviews confirmed the ledger, protected pots, limits and loans as specified. Further interviews and the questionnaire remain open under TBD-5.', '1.7'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '16 November 2026', 'Applied SC-09: one payment can be split into parts, each with its own pot or loan, so a repayment can cover several loans (REQ-REV-06 to REQ-REV-08).', '1.8'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '16 November 2026', 'Added SC-10 (a list of people with loans grouped and netted per person, an account for every pot and every part, money-to-move reminders, a Keep in account choice, guards on moving money and on Reversal; REQ-LED-14 to -16, REQ-REV-09 to -11, REQ-LON-11 to -13) and SC-11 (loans kept in step between two users who link once, new feature 4.15, REQ-P2P-01 to -06).', '1.9'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '17 November 2026', 'Sequence diagrams now separate synchronous calls, asynchronous messages and return values (with the value returned) and carry a legend; added a table of synchronous and asynchronous processes in B.5 and SD-04 (repayment reaching a paired friend, Figure B.6). Later figures renumbered.', '2.0'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '18 November 2026', 'Applied SC-14 from an edge-case audit after an outside review: Google sign-in, password reset by emailed code, ending all sessions at once, account rename and archive, date and name checks, typed-in duplicates and overdrafts, a per-user log of received alert emails, reading an unreadable alert inside Review, and 7-day pairing links (REQ-AUTH-07 to -09, REQ-LED-18 to -20, REQ-ING-14 and -15, REQ-P2P-07).', '2.1'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '20 November 2026', 'Added SC-15: feature 4.16 Ask Tally, a plain-language assistant, typed or spoken, that proposes changes through tools for the user to check and confirm (REQ-AI-01 to -07). Settles TBD-2 for the assistant: Groq, gpt-oss-20b with llama-3.1-8b-instant as backup.', '2.2'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '21 November 2026', 'Added SC-16, SC-17 and SC-18, raised by a team member from live use (not from interviews). SC-16: Ask Tally becomes a short chat that also answers questions about the user\'s money from the ledger, keeps the conversation for corrections, and reads one JSON answer holding several actions; gpt-oss-120b with gpt-oss-20b as backup, because Groq shut down llama-3.1-8b-instant (4.16 revised, REQ-AI-08 to -10). SC-17: notifications in the app and as Web Push (new feature 4.17, REQ-NOT-01 to -08). SC-18: Tally installable as an app with its own icon and an offline shell (new feature 4.18, REQ-PWA-01 to -04). Updated 3.3, 3.4, B.5, Appendix C (TBD-2) and Appendix D.', '2.3'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '21 November 2026', 'Added SC-19 and SC-20, raised by a team member from live use (not from interviews). SC-19: labels for what money was spent on, filled in from the payee and remembered (new feature 4.19, REQ-LBL-01 to -06); spending reviews by day, week and month, on a page, on Home and as notifications (new feature 4.20, REQ-REP-01 to -06); Ask Tally answers spending by label and month and lists the last transactions (REQ-AI-11, -12). SC-20: the app opens in one request with the last figures shown at once (new NFR-PRF-04, REQ-PWA-02 reworded); Can I afford it? and Check balance leave Home (Check balance moves to Accounts). Updated 3.1 and Appendix D.', '2.4'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '21 November 2026', 'Added SC-21, raised by a team member from live use: spending exports as CSV (new REQ-REP-07) and uncluttered screens (new NFR-QUA-09: no explanatory captions under headings and controls, help behind an info icon; Move money picks pots as tiles and does not open the keyboard). Updated 3.1 and Appendix D.', '2.5'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '21 November 2026', 'Applied SC-22 from interviews INT-06 to INT-08 and the questionnaire QST-01 (64 responses). New REQ-SUG-10 (only ask when unsure), REQ-REV-12 (split a bill with friends), REQ-PRT-06 (weekly and per-label limits), REQ-PRT-07 (repeating bills), REQ-AFF-06 (a next income date for money that is not monthly), REQ-LON-15 (claims) and REQ-LON-16 (a reminder message for what is owed). Feature 4.13 raised to Should and specified (REQ-RCP-01 to -04). New AS-5 (alerts by email reach only part of the users). Updated 3.1, Appendix C (TBD-5), Appendix D and Appendix E. Added Appendix H (editable sources and links: draw.io files for every figure including the two DFDs, the Figma design file, source code, live app). Ask Tally is now shown to new accounts, where the first tap offers to turn AI help on (REQ-AI-05).', '2.6'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '26 November 2026', 'Added SC-23 to SC-26, raised by team members from live use of the deployed app (not from interviews). SC-23: several inboxes per user, with Outlook, iCloud and other inboxes approved in the app (new REQ-ING-16 to -18; REQ-ING-03 and -11 revised; ingestion address now tallyapp.inbox). SC-24: HBL and Easypaisa alerts (REQ-IMP-01 revised, new REQ-IMP-12 and -13, new sources DOC-04 and DOC-05, Appendix F). SC-25: correcting own transfers and removing transactions (REQ-CPY-10 revised, new REQ-CPY-11 to -14 and REQ-REV-13). SC-26: one payment at a time in Review with a describe box, Free to spend net of unsorted spending, finding a payment with Ask Tally, a new look with light and dark modes (new REQ-REV-14, REQ-AFF-07, REQ-AI-13, -14, NFR-QUA-10). Updated 3.1, 3.4, 4.3.1, 4.3.2, UC-05, Appendix C (TBD-3, new TBD-8), Appendix D and Appendix E.', '2.7'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '27 November 2026', 'Final version for submission. Added SC-27 (changes in the app from 23 to 27 November): NayaPay wallet-to-wallet transfers (Appendix F), notifications that clear themselves when done (REQ-NOT-01 and -02 revised), every screen opening from data saved on the device with a connection status (REQ-PWA-02), loans sorted earlier added from the Loans page and loans deleted (new REQ-LON-17 and -18), and Ask Tally stat cards, language, amount and date checks, shared bills and money-to-move reminders (new REQ-AI-15 to -17). Corrected after a full check against the code: what Ask Tally sends to the model now includes the user\'s totals (REQ-AI-05, -08 and -14), Review is one payment at a time (REQ-REV-02), feature 4.11 is delivered by the Review describe box and Ask Tally (REQ-CNV-01 to -03), sign-in limits (REQ-AUTH-06), duplicate IDs (REQ-SEC-01 reference, NFR-PRF-05), Appendix B.1 lists all 26 tables. Updated every UML diagram to the current model: class diagram split into B.2a and B.2b, Discarded state and transfers sent back to Review (B.9), the linked-inbox check in SD-01 and AD-01, new use cases UC-15 Manage Loans and UC-16 Ask Tally. Wireframes redrawn for the current screens, and the final user interface added as Figures 3.3 to 3.5 with an editable Figma file. Closed TBD-2 and TBD-5 (28 November 2026).', '3.0'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '28 November 2026', 'Added the diagrams the course asks for that were missing: an ER diagram (Figure B.14), the high-level architecture (B.15), a component diagram (B.16), a deployment diagram (B.17) and a second state diagram, for linked inboxes (B.18), each with an editable draw.io source and a public link (Appendix H). Brought Section 2.1 (six components, as built) and 2.2 (five banks and wallets, linked inboxes, Ask Tally, notifications) up to date, and corrected the linked-inbox relationship in Appendix B.1.', '3.1'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '1 December 2026', 'Cover page now follows the official IEEE SRS template; the team table moved to the page after the cover. No requirement changed.', '3.2'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '1 December 2026', 'Applied the week 9 and 10 course material on data flow and sequence diagrams. B.9: Level 2 DFDs for processes 2.0, 3.0, 4.0 and 6.0 (new Figures B.13a to B.13d), a process decomposition chart (B.13e) and the list of activities they were built from; the context process numbered 0.0; Level 1 brought up to date with the built system (processes 1.0 to 9.0, data stores D1 to D9, every data flow labelled): suggestions come from the naive Bayes classifier inside Tally, the language model provider serves only plain-language requests (9.0), and linked inboxes, rules and loans are shown. B.5: lifelines named [instance]:Class with Boundary, Control, Entity or Active Object roles, stick-figure actors, loop fragments in SD-01 and SD-02, and «create» messages in SD-01 and SD-03; in SD-01 the one-time code check is now shown inside the alert parser, where it runs. No requirement changed.', '3.3'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '1 December 2026', 'Rewrote passages for readability in Sections 1.1, 1.2, 1.4, 2.1, 2.4, 2.7, 3.1, 3.3, 4.2 to 4.7, B.5, 4.12, 4.14, 5.1, 5.3, 5.4, 6.1 to 6.3 and Appendix G (UC-08). Brought four statements up to date with the built system: 1.4 now names all five supported banks and wallets and the naive Bayes classifier (TBD-2), 1.4 no longer limits the recorded scope changes to SC-02 to SC-07, 2.4 lists the linked inboxes from Gmail, Outlook and iCloud (REQ-ING-16), and the B.5 table now gives the 5-minute polling interval used in 3.3 and docs/05-deployment. No requirement changed.', '3.4'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '1 December 2026', 'Appendix H.1: the draw.io links for SD-01 to SD-04 and the two DFDs now open the updated diagrams. No other change.', '3.5'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '1 December 2026', 'Web addresses in the references and Appendix H are now clickable links. Re-uploaded the SD-01 to SD-04 and DFD diagram files to Drive as proper draw.io files and updated their links in Appendix H.1. No requirement changed.', '3.6'],
    ['Hamza Arif, Saad H. Ellahie, Ibrahim Umar, Nohail Faraz', '2 December 2026', 'Reworded more passages for readability in Sections 1.1, 1.2, 2.1, 2.2, 2.5, 3.3, 4 (ingestion, duplicates, Ask Tally, loans, own transfers), 5.2, 5.3, 6, B.1, B.2, B.5 and Appendix G. No requirement changed.', '3.7'],
  ]),
  gap(),
  p([{ text: 'Note on superseded baseline sections. ', bold: true }, 'Following discussion with the course instructor, this SRS specifies a hosted deployment (Vercel frontend, hosted FastAPI backend and managed PostgreSQL) and automatic email ingestion through user-configured forwarding. These supersede Scope Document Sections 4.1, 4.3 (X1), 4.4 and 7 as recorded in change requests SC-02 and SC-03 of the Scope Change Log. All other baseline decisions are unchanged.']),
);

// Manual TOC (static, reliable across Word and LibreOffice)
const toc = [
  ['1', 'Introduction'], ['2', 'Overall Description'], ['3', 'External Interface Requirements'],
  ['4', 'System Features'], ['5', 'Other Nonfunctional Requirements'], ['6', 'Other Requirements'],
  ['A', 'Appendix A: Glossary'], ['B', 'Appendix B: Analysis Models'], ['C', 'Appendix C: To Be Determined List'],
  ['D', 'Appendix D: Requirements Traceability Matrix'], ['E', 'Appendix E: Elicitation Sources Register'],
  ['F', 'Appendix F: Supported Alert Formats'], ['G', 'Appendix G: Fully Dressed Use Cases'],
  ['H', 'Appendix H: Editable Sources and Links'],
];
C.push(
  new Paragraph({ spacing: { before: 240, after: 120 }, children: [new TextRun({ text: 'Contents', bold: true, size: 28, font: FONT })] }),
  ...toc.map(([n, t]) => new Paragraph({ spacing: { after: 40 }, children: runs(/^\d/.test(n) ? `${n}. ${t}` : t) })),
);

// ================= 1. INTRODUCTION =================
C.push(
  h1('1. Introduction'),
  h2('1.1 Purpose'),
  p('This Software Requirements Specification (SRS) sets out the functional and nonfunctional requirements of Tally, release 1.0, which is the version delivered at the end of the six-week Software Engineering semester project. It covers the whole system, which includes the React web client, the FastAPI application services, the database, the inbound email handler and the suggestion model. It is also the baseline that the design, implementation and acceptance tests are traced back to.'),
  h2('1.2 Document Conventions'),
  bullet([{ text: 'Requirement IDs: ', bold: true }, 'Each requirement has an ID of the form REQ-<AREA>-<nn>, for example REQ-LED-04. Nonfunctional requirements follow the form NFR-<TYPE>-<nn>, and business rules follow BR-<nn>.']),
  bullet([{ text: 'Shall and should: ', bold: true }, '"Shall" is used for a requirement that must be met, whereas "should" is used for one that is desirable but not essential.']),
  bullet([{ text: 'Priority: ', bold: true }, 'Priority is given to each feature as a whole, and every requirement in that feature takes the same priority. High means Must, Medium means Should and Low means Could, which matches the MoSCoW labels used in the Scope Document.']),
  bullet([{ text: 'Source column: ', bold: true }, 'Every requirement names where it came from, using the codes in the table below. Appendix E lists all of these sources along with their status.']),
  bullet([{ text: 'Trace column: ', bold: true }, 'Each feature is traced back to a feature of the Scope Document (F1 to F11), an objective (O1 to O5) or a change request (SC-xx). The complete matrix is given in Appendix D.']),
  gap(),
  table([1500, W - 1500], [
    ['Source code', 'Meaning'],
    ['SCP <sec>', 'Project Scope Document v1.0, section, feature (F), objective (O) or exclusion (X) cited'],
    ['FSR <sec>', 'Feasibility Report v1.2, section or risk (R) cited'],
    ['SCL SC-xx', 'Scope Change Log v2.4, change request cited'],
    ['CMP-01..03', 'Competitor analysis: Goodbudget, Actual Budget, Splitwise documentation'],
    ['DOC-01..05', 'Document analysis of redacted Meezan Bank, NayaPay, Askari Bank, HBL and Easypaisa alert emails (Appendix F)'],
    ['INT-xx', 'Interviews with target student users'],
    ['QST-01', 'Student questionnaire'],
    ['BRN-01', 'Team requirements workshop, 12 November 2026'],
    ['BRN-02', 'Security review of email ingestion (OTP threat), 12 November 2026'],
  ]),
  h2('1.3 Intended Audience and Reading Suggestions'),
  table([2600, W - 2600], [
    ['Reader', 'Suggested sections'],
    ['Course instructor', '1, 2, 4 (feature descriptions), Appendices D and E'],
    ['Backend and ledger lead', '2.5, 3.3, 4.1 to 4.4, 4.6, 4.10, 5, 6, Appendix B'],
    ['AI and import lead', '3.3, 4.3 to 4.5, 4.7, 4.11, 5.2, 5.3'],
    ['Frontend lead', '3.1, 4 (stimulus/response sequences), 5.4'],
    ['QA and product lead', 'All; especially 4 (requirements), 5, Appendices C and D'],
    ['Pilot participants', '1.4 and 2.2 only'],
  ]),
  p('Section 2 gives the overall picture. Section 3 defines interfaces. Section 4 lists requirements feature by feature. Section 5 covers quality, safety and security. Appendices hold the glossary, analysis models, open items, traceability matrix and sources.'),
  h2('1.4 Product Scope'),
  p('Tally is a hosted web application for students who keep their money across several bank accounts and wallets. It shows them how much of that money is set aside for commitments and how much is actually free to spend. It does this by keeping physical accounts separate from the budget pots the user defines. Transactions are captured automatically from the forwarded alert emails of five banks and wallets (Meezan Bank, NayaPay, Askari Bank, HBL and Easypaisa), and each one is validated and checked for duplicates before it is recorded. Tally also suggests what each transaction was for, using a naive Bayes classifier trained on the user\'s own confirmed history. The user reviews anything Tally is unsure about, and every change can be undone.'),
  p('The full vision, the objectives (O1 to O5) and the exclusions are defined in the Project Scope Document [2], so they are not repeated here. Every scope change made since that baseline is recorded in the Scope Change Log [3].'),
  h2('1.5 References'),
  ...[
    '[1] H. Arif, S. H. Ellahie, I. Umar, and N. Faraz, "Feasibility Report: Tally," v1.2, FCSE, GIKI, 11 Oct. 2026.',
    '[2] H. Arif, S. H. Ellahie, I. Umar, and N. Faraz, "Project Scope Document: Tally," v1.0, FCSE, GIKI, 25 Oct. 2026.',
    '[3] H. Arif, S. H. Ellahie, I. Umar, and N. Faraz, "Scope Change Log: Tally," v2.4, FCSE, GIKI, 26 Nov. 2026.',
    '[4] Goodbudget, "Using Accounts." [Online]. Available: https://goodbudget.com/help/using-accounts/',
    '[5] Actual Budget, "Transaction Rules." [Online]. Available: https://actualbudget.org/docs/tour/rules/',
    '[6] Splitwise, "How do I use Splitwise?" [Online]. Available: https://kb.splitwise.com/getting-started/how-do-i-use-splitwise',
    '[7] Google AI for Developers, "Structured outputs." [Online]. Available: https://ai.google.dev/gemini-api/docs/structured-output',
    '[8] Google, "Automatically forward Gmail messages to another account." [Online]. Available: https://support.google.com/mail/answer/10957',
    '[9] IEEE Std 830-1998, "IEEE Recommended Practice for Software Requirements Specifications."',
  ].map(t => p(t)),
);

// ================= 2. OVERALL DESCRIPTION =================
C.push(
  h1('2. Overall Description'),
  h2('2.1 Product Perspective'),
  p('Tally is a new, self-contained product. It is not part of any larger system, and it does not connect to any bank directly. It replaces the routine of checking several banking apps, keeping track of reserves in one\'s head and maintaining a record in notes or a spreadsheet. It builds on established ideas, such as envelope budgeting from Goodbudget [4] and transaction rules from Actual Budget [5], but the team built it independently.'),
  p('The system is made up of six major components, listed in the table below. Figure B.15 shows the layered client-server architecture, Figure B.16 shows the software components and Figure B.17 shows how they are deployed.'),
  table([2300, 2600, W - 4900], [
    ['Component', 'Technology', 'Responsibility'],
    ['Web client', 'React installable web app (PWA) on Vercel', 'All user screens, saved data per account, push notifications; talks only to the API'],
    ['Application API', 'Python, FastAPI (hosted on Vercel)', 'Authentication, ledger operations, parsing, validation, rules, previews, summaries'],
    ['Database', 'PostgreSQL 16 on Neon; SQLite for development and tests', 'All 26 tables (Appendix B.1, Figure B.14)'],
    ['Ingestion inbox and poller', 'Project-owned Gmail inbox; Gmail push through Google Pub/Sub, plus an IMAP poller in the API called every 5 minutes by cron-job.org', 'Receives forwarded alerts; the API checks, ingests and deletes them'],
    ['Suggestion service', 'Naive Bayes classifier with a payee baseline, inside the API (TBD-2 closed)', 'Returns typed intent and pot proposals; no write access'],
    ['Assistant', 'Groq LLM API (gpt-oss-120b, backup gpt-oss-20b), only when AI help is on', 'Ask Tally and the Review describe box: turns plain language into proposed changes; no write access'],
  ]),
  p('Data flow: user\'s mailbox → (forwarding filter) → ingestion inbox → inbox poller (scheduled) → parser and validation → ledger (account + Pending) → rules → suggestion service → review inbox → user confirmation → ledger (pot). See Appendix B.'),
  h2('2.2 Product Functions'),
  ...[
    'Register, sign in and manage a private workspace; delete all data on request.',
    'Manage accounts and pots; view combined, reserved and available balances.',
    'Capture Meezan Bank, NayaPay, Askari Bank, HBL and Easypaisa transactions automatically from forwarded emails, from one or more linked inboxes; CSV or JSON upload as a fallback.',
    'Validate, deduplicate and post transactions to the right account and to Pending.',
    'Suggest the purpose of each transaction with cited evidence; apply approved rules automatically.',
    'Review, accept, edit and reverse assignments through a review inbox and journal.',
    'Protect bill and savings pots; record commitments; set daily and monthly limits.',
    'Preview affordability without changing data; view spending summaries.',
    'Reconcile recorded balances with real balances.',
    'Correct or record transactions in plain language, typed or spoken, through the Review describe box and Ask Tally (Should).',
    'Track personal loans and repayments, shared with linked friends; suggest recurring bills (Should).',
    'Send notifications in the app and as push messages; install on a phone as an app.',
  ].map(t => bullet(t)),
  h2('2.3 User Classes and Characteristics'),
  table([2000, 4826, 2200], [
    ['User class', 'Characteristics', 'Importance'],
    ['Student user', 'University students managing money across two or more accounts or wallets; comfortable with smartphones and web apps; little or no accounting knowledge; use the system several times a week, mostly on mobile.', 'Primary'],
    ['Pilot participant', 'At least three consenting students who complete guided tasks during Weeks 4 to 6; may use a synthetic demonstration dataset.', 'Secondary'],
    ['Maintainer', 'The development team; maintains parsers, rules engine, model and deployment; has no access to user data beyond what is needed to operate the service.', 'Secondary'],
    ['Course instructor', 'Evaluates the system and documents; not an operational user.', 'Stakeholder'],
  ]),
  h2('2.4 Operating Environment'),
  ...[
    'Client: Tally runs on current versions of Chrome, Edge, Firefox and Safari, on both desktop and mobile. The layout adjusts to screens as narrow as 360 px.',
    'Server: The API is written in Python 3.12 with FastAPI and runs on Vercel Functions (serverless). The database is PostgreSQL 15 or later, hosted on Neon or Supabase.',
    'Email: Tally uses one Gmail inbox owned by the project, with plus-addressing to tell users apart. Users forward their bank alerts to it from Gmail, Outlook, iCloud or any other inbox they have linked (REQ-ING-16).',
    'Development: The team works on Windows, macOS and Linux laptops. SQLite is used for local runs and tests, and Git and GitHub handle source control.',
  ].map(t => bullet(t)),
  h2('2.5 Design and Implementation Constraints'),
  ...[
    'Schedule: six-week semester; feature freeze at the end of Week 4 (SCP 7).',
    'Effort: 160 planned plus 20 contingency person-hours (SCP 7); SC-02 and SC-03 add an estimated 18 to 27 hours (SCL 4).',
    'Cost: cash spending is capped at PKR 3,000 for model calls and any paid hosting, and no domain is purchased (SCP 7; SCL SC-02, SC-05).',
    'Technology: React, Python/FastAPI, PostgreSQL/SQLite, Gmail IMAP, Vercel (SCP 4.1; SCL SC-02, SC-05).',
    'Currency: PKR only; no credit cards or foreign currencies (SCP X3).',
    'No connection to bank systems and no payment initiation (SCP X2).',
    'The suggestion model may not execute queries, change amounts or formulas, or bypass approvals (SCP X6).',
    'Real transaction data must stay out of the public repository, reports and screenshots (SCP 7).',
  ].map(t => bullet(t)),
  h2('2.6 User Documentation'),
  ...[
    'In-app onboarding: a short guided setup for accounts, pots and email forwarding, plus a tour of every screen (NFR-QUA-08).',
    'Email forwarding setup guide for Gmail, with screenshots using synthetic data.',
    'Help page explaining accounts versus pots, Pending, protected pots and the review inbox.',
    'Developer README and automatically generated API documentation (OpenAPI) in the repository.',
  ].map(t => bullet(t)),
  h2('2.7 Assumptions and Dependencies'),
  table([1000, W - 1000], [
    ['ID', 'Assumption or dependency'],
    ['AS-1', 'The alert emails of supported banks contain the amount, direction, account identifier and date-time consistently enough to be parsed by fixed rules. This has been confirmed for Meezan Bank, NayaPay and Askari Bank by DOC-01 to DOC-03, and for the HBL and Easypaisa formats seen so far by DOC-04 and DOC-05.'],
    ['AS-2', 'Gmail auto-forwarding, as well as Outlook and iCloud redirect rules, keep the bank\'s DKIM signature intact. Hence, the receiving inbox can still verify who originally sent the email (TBD-3, TBD-8).'],
    ['AS-3', 'The free tiers of Vercel, the database provider, Gmail and the scheduler are enough for up to 500 users. Their limits and the measured capacity are documented in docs/05-deployment (TBD-1).'],
    ['AS-4', 'Team members can commit about 7.5 hours per week each.'],
    ['DP-1', 'Third-party LLM provider availability, data-retention terms and pricing within the cost cap (SCP 8.2).'],
    ['DP-2', 'At least 150 labelled transactions available for model evaluation (SCP 8.2).'],
    ['DP-3', 'At least three consenting students for the pilot (SCP 8.2).'],
    ['DP-4', 'A dedicated Gmail account with 2-Step Verification and an app password for the ingestion inbox (SCL SC-05).'],
    ['AS-5', 'Automatic capture only works if a bank sends email alerts. In QST-01, only 10 of the 64 respondents said that every bank or wallet they use does so, 22 receive SMS or app notifications only, and 13 did not know. Since a web app cannot read SMS, Tally relies on quick cash entry, CSV import and Ask Tally for everyone else. Reading SMS would need a native Android app, which is out of scope for release 1.0 (INT-03, INT-07).'],
  ]),
);

// ================= 3. EXTERNAL INTERFACES =================
C.push(
  h1('3. External Interface Requirements'),
  h2('3.1 User Interfaces'),
  p('The web client is a responsive single-page application that comes in a light and a dark mode. On phones, every screen after sign-in shares a floating tab bar at the bottom with five tabs: Home, Review, Pots, Loans and You. The You tab opens Accounts, Transactions, Rules, Spending, Bills & limits, Can I afford it? and Settings. On wider screens, the same destinations sit in a side bar instead. The Review tab also carries a badge with the number of items waiting to be reviewed. Money is always shown in PKR with thousands separators. Errors appear in plain language right next to the field they relate to, and any destructive or protected action asks for confirmation in a dialog that states exactly what will happen.'),
  table([2400, W - 2400], [
    ['Screen', 'Purpose'],
    ['Sign in / Register', 'Account creation and sign-in (4.1)'],
    ['Home', 'Free to spend and per day (net of unsorted spending), Ask Tally, cash spending, move money, this week\'s spending by label, review count, loans, limit warnings, bills due, pots (4.2, 4.9, 4.20)'],
    ['Accounts', 'Create and manage accounts; Check balance (reconcile) from here (4.2, 4.10)'],
    ['Pots', 'Create, protect and reallocate pots; commitments and limits (4.2, 4.8)'],
    ['Transactions', 'Full history with filters; shows source, rule or suggestion used'],
    ['Review inbox', 'One payment at a time with Tally\'s pick and one-tap apply; describe a payment to sort it; split into parts or with friends; claims; discard with undo; pairs that look like a transfer between own accounts (4.6, 4.12, 4.14)'],
    ['Bills & limits', 'Bills, repeating or once, and payees that look like monthly bills; limits overall, per pot and per label (4.8, 4.13)'],
    ['Loans', 'Loans and claims by person, with a reminder message to send (4.12)'],
    ['Rules', 'View, reorder, edit and disable rules (4.7)'],
    ['Can I afford it?', 'Read-only affordability preview, from More or by asking Tally (4.9, 4.16)'],
    ['Spending', 'Spending review by day, week or month: by label, pot, payee and day; review notifications; export as CSV (4.20)'],
    ['Notifications', 'Everything Tally told the user, newest first (4.17)'],
    ['Settings', 'Install, light or dark mode, notifications, labels, AI help, how much Tally decides, payday or next income date, email forwarding (linked inboxes, bank filters, guides for Gmail, Outlook and iCloud), delete account'],
  ]),
  p('Figures 3.1 and 3.2 are low-fidelity wireframes of the main mobile screens (360 px class width, NFR-QUA-07). They fix layout and content, not visual design, and follow the screens as built: one payment at a time in Review, and the tab bar Home, Review, Pots, Loans and You. Editable draw.io sources are kept with the other diagrams (Appendix B), which open at app.diagrams.net.'),
  ...figure('uml/11-wireframes-home-review-pots.png', 'Figure 3.1: WF-01 Home (UC-02, UC-03, UC-04), WF-02 Review, one payment at a time (UC-07, UC-08), WF-03 Move money out of a protected pot (UC-10)'),
  ...figure('uml/12-wireframes-afford-reconcile-forwarding.png', 'Figure 3.2: WF-04 Check affordability (UC-11), WF-05 Reconcile account (UC-12), WF-06 Email forwarding setup (UC-05)'),
  p('Figures 3.3 to 3.5 show the final user interface as built and deployed, in light mode with made-up data. The screens are also kept as editable designs: in the Figma file "Tally Wireframes" (page "Final UI", built from frames, text and icon components, not pictures) and as editable SVG files in design/final-ui/svg/ that open in Figma, Illustrator or Inkscape. Dark mode uses the same layouts. Figma: https://www.figma.com/design/AjHrrbuxIHezjbj7fkpqSC/Tally-Wireframes?node-id=28-105. draw.io sources (public folder): https://drive.google.com/drive/folders/1oIPQkUAloDjIGMXod70UEST9QJXPJXvj. All links are in Appendix H.'),
  ...figure('ui/final-mobile-1.png', 'Figure 3.3: Final UI on a phone: Home, Review, Pots and Loans (4.2, 4.6, 4.12, 4.16)'),
  ...figure('ui/final-mobile-2.png', 'Figure 3.4: Final UI on a phone: Ask Tally, Can I afford it?, Bills & limits and Email forwarding (4.3, 4.8, 4.9, 4.16)'),
  ...figure('ui/final-desktop.png', 'Figure 3.5: Final UI on a wide screen: Home with the side menu (NFR-QUA-07)'),
  h2('3.2 Hardware Interfaces'),
  p('Tally has no direct hardware interfaces. It runs in a standard web browser on any desktop, laptop or mobile device, and on managed cloud services.'),
  h2('3.3 Software Interfaces'),
  table([2200, 2000, W - 4200], [
    ['Component', 'Version / provider', 'Data exchanged and purpose'],
    ['PostgreSQL', '15+ (Neon or Supabase)', 'All persistent data in production; accessed only by the API through an ORM with migrations.'],
    ['SQLite', '3.x', 'Local development and automated tests.'],
    ['Gmail (ingestion inbox)', 'IMAP over TLS, imap.gmail.com:993', 'Holds the forwarded alerts. The API fetches each message and then deletes it permanently. It signs in with an app password that is kept only in the server\'s environment variables.'],
    ['Scheduler', 'cron-job.org (free)', 'Calls POST /internal/poll-inbox every 5 minutes, with a shared secret in the request header.'],
    ['LLM provider', 'Groq (gpt-oss-120b; gpt-oss-20b backup; Whisper large-v3-turbo for voice), HTTPS', 'Used by Ask Tally (4.16). Tally sends the user\'s message, the earlier messages of the open chat, today\'s date, the names of the user\'s accounts, pots, people and labels, and the user\'s totals. It never sends account numbers, emails or alert text (REQ-AI-05). The model replies with one JSON object holding a reply and a list of actions. Each action is checked before it becomes a draft, and nothing is saved until the user saves it.'],
    ['Web Push services', 'Whichever the browser uses (Google FCM, Apple, Mozilla), HTTPS', 'Used for notifications (4.17). Tally sends a VAPID-signed POST with the notification encrypted for the device (RFC 8291). Each notification carries a title, one line of text and a link. The push service replies with 201, or with 404 or 410 once the device is gone.'],
    ['ML classifier', 'scikit-learn', 'Trained on the user\'s confirmed history; returns the same proposal schema.'],
    ['Vercel', 'Hobby plan', 'Hosts the built React client and runs the FastAPI service as a function, with environment secrets.'],
  ]),
  h2('3.4 Communications Interfaces'),
  ...[
    'Client to API: HTTPS only, JSON request and response bodies, REST-style endpoints; session token sent in a secure, HTTP-only cookie or Authorization header.',
    'The web client calls the API under /api on its own origin, which the hosting forwards to the API, so browsers make no cross-origin calls; cross-origin access to the API itself shall still be allowed only from the Tally web client\'s origin.',
    'Scheduler to API: HTTPS POST with a shared secret in the X-Cron-Secret header, compared in constant time; any other request receives 404.',
    'API to ingestion inbox: IMAP over TLS (port 993). Inbound email reaches the inbox from the user\'s linked inboxes: Gmail forwarding filters, or Outlook and iCloud rules that redirect or forward the alert. Tally sends email only for password-reset codes.',
    'API to LLM provider: HTTPS with an API key held only on the server.',
    'API to Web Push services: HTTPS POST signed with the server\'s VAPID key (RFC 8292), body encrypted with aes128gcm for the receiving device (RFC 8291); sent only after the database change that caused it has committed.',
    'Browser to service worker: the installed app\'s service worker serves the app shell and shows push notifications; it never handles API requests.',
  ].map(t => bullet(t)),
);

// ================= 4. SYSTEM FEATURES =================
C.push(
  h1('4. System Features'),
  p('Requirements are organised by system feature. Features 4.2 and 4.4 to 4.13 correspond to Scope Document features F1 to F11; features 4.1 and 4.3 are introduced by change requests SC-02 and SC-03, feature 4.14 by the alert email analysis, feature 4.15 by change request SC-11, feature 4.16 by SC-15 (revised by SC-16 and SC-19), features 4.17 and 4.18 by SC-17 and SC-18, and features 4.19 and 4.20 by SC-19 (with REQ-REP-07 from SC-21), and feature 4.13 specified by SC-22 (DOC-01 to DOC-03).'),
);
const allReqs = [];
features.forEach((f, idx) => {
  C.push(
    new Paragraph({ heading: HeadingLevel.HEADING_2, pageBreakBefore: idx > 0 && idx % 1 === 0 && false, children: [new TextRun(`${f.id} ${f.name}`)] }),
    h3(`${f.id}.1 Description and Priority`),
    p(f.desc),
    p([{ text: 'Priority: ', bold: true }, f.priority, '    ', { text: 'Traces to: ', bold: true }, f.trace]),
    h3(`${f.id}.2 Stimulus/Response Sequences`),
  );
  const ref = newNumRef();
  f.stim.forEach(s => C.push(num(s, ref)));
  C.push(h3(`${f.id}.3 Functional Requirements`));
  const rows = f.reqs.map((r, i) => {
    const id = `REQ-${f.area}-${String(i + 1).padStart(2, '0')}`;
    allReqs.push({ id, feature: f, source: r[1] });
    return [id, r[0], r[1]];
  });
  C.push(table([1350, 5276, 2400], [['ID', 'Requirement', 'Source'], ...rows]));
});

// ================= 5. NFRs =================
const nfr = (rows) => table([1350, 5276, 2400], [['ID', 'Requirement', 'Source'], ...rows]);
C.push(
  h1('5. Other Nonfunctional Requirements'),
  h2('5.1 Performance Requirements'),
  nfr([
    ['NFR-PRF-01', 'Ledger operations (post, transfer, reallocate, correct) shall complete within 500 ms at the 95th percentile for a user with up to 10,000 transactions, excluding backend cold start.', 'SCP O4; BRN-01'],
    ['NFR-PRF-02', 'A forwarded alert shall appear in Tally (posted or in review) within 30 seconds of reaching the ingestion address through Gmail push, and within 6 minutes when push is unavailable (5-minute scheduler interval plus processing).', 'SCL SC-03; SC-05; SC-07'],
    ['NFR-PRF-03', 'A suggestion shall be returned within 5 seconds at the 95th percentile. If it takes longer, the user shall not be blocked, and the item simply stays in review.', 'SCP O3; FSR 4.1'],
    ['NFR-PRF-04', 'Opening or refreshing the app shall need only one request for Home and the menu, with the session check and reminders sent alongside it, rather than one request per figure. A signed-in user shall see their last figures straight away while the fresh ones load. Every screen other than Home and sign-in shall only load its code when it is first opened.', 'SCL SC-20'],
    ['NFR-PRF-05', 'Dashboard and review screens shall become usable within 3 seconds on a typical mobile connection, excluding backend cold start.', 'BRN-01'],
  ]),
  p('Rationale: free hosting tiers can put the backend to sleep when idle. Cold starts are left out of these targets and recorded separately in testing.', { italics: true }),
  h2('5.2 Safety Requirements'),
  p('In Tally, "safety" means protecting the user from wrong financial records and from acting on wrong information.'),
  nfr([
    ['NFR-SAF-01', 'The ledger invariant (REQ-LED-04) shall be checked automatically after every committed operation in tests, and any violation shall abort the operation in production.', 'SCP O4; FSR R3'],
    ['NFR-SAF-02', 'Tally shall never initiate payments or connect to bank systems.', 'SCP X2'],
    ['NFR-SAF-03', 'Tally shall not give investment, trading, tax or legal advice, or forecasts of markets. Previews and summaries (4.9, 4.20) report only computed figures; Ask Tally may give simple budgeting tips from the user\'s own totals, and the figures on its stat cards come from the ledger (REQ-AI-14, REQ-AI-15).', 'SCP X5; SCL SC-27'],
    ['NFR-SAF-04', 'Any failure of parsing, authentication checks or the suggestion service shall fall back to manual review and never to a guessed posting.', 'SCP 6; FSR R9'],
  ]),
  h2('5.3 Security Requirements'),
  nfr([
    ['NFR-SEC-01', 'All traffic between client, API, email handler and third-party services shall use HTTPS (TLS 1.2 or later).', 'SCL SC-02'],
    ['NFR-SEC-02', 'Data at rest shall be encrypted by the database provider.', 'SCL SC-02'],
    ['NFR-SEC-03', 'Every API endpoint except registration, sign-in and the signed ingestion endpoint shall require authentication; per-user isolation shall be covered by automated tests.', 'SCL SC-02'],
    ['NFR-SEC-04', 'Secrets (database URL, API keys, inbox app password, scheduler secret, VAPID private key) shall be held in environment variables and never committed to the repository.', 'BRN-01; SCP 7'],
    ['NFR-SEC-05', 'Logs shall not contain raw alert content, full account numbers, passwords or session tokens.', 'FSR R5'],
    ['NFR-SEC-06', 'Hosted model calls shall require user opt-in, send minimised context, and use a provider whose data-retention terms have been reviewed.', 'SCP 7; FSR 4.3'],
    ['NFR-SEC-07', 'Real participant data shall be used only with the owner\'s consent, redacted before any sharing, and excluded from the repository, reports and screenshots.', 'SCP 7; FSR 4.3'],
    ['NFR-SEC-08', 'The API shall refuse request bodies larger than 1 MB before parsing them.', 'BRN-02; FSR R9'],
    ['NFR-SEC-09', 'Every API response shall carry security headers. These are no-store caching, nosniff, frame denial, a restrictive Content-Security-Policy and HSTS.', 'BRN-02; SCL SC-02'],
    ['NFR-SEC-10', 'Before each release, automated tests shall send canary one-time codes, in at least 20 formats, through every ingestion path. They shall then confirm that the canary does not appear in any database column, log line or API response.', 'SCL SC-03; docs/security/email-privacy.md'],
  ]),
  h2('5.4 Software Quality Attributes'),
  nfr([
    ['NFR-QUA-01 Correctness', '100 percent of ledger, duplicate-import, idempotency, correction, affordability and protected-pot acceptance tests shall pass before release.', 'SCP 6'],
    ['NFR-QUA-02 Accuracy', 'Parsers shall extract amount, direction and account correctly on a held-out set of at least 50 supported-format alerts; 100 percent of unsupported records shall go to review.', 'SCP O2, 6'],
    ['NFR-QUA-03 Testability', 'Automated test coverage of the ledger and parsing modules shall be at least 80 percent of lines.', 'BRN-01'],
    ['NFR-QUA-04 Usability', 'At least three pilot students shall complete allocation, import and correction tasks after an introduction of no more than 10 minutes.', 'SCP O5'],
    ['NFR-QUA-05 Maintainability', 'Each alert source shall be built as its own parser module behind a common interface. Hence, a new bank can be added without changing any ledger code.', 'BRN-01; FSR R1'],
    ['NFR-QUA-06 Availability', 'Availability is best effort on the free tiers, and there is no formal uptime commitment for release 1.0. Ingestion shall still not lose an email that arrives while the API is asleep, because the handler retries.', 'SCL SC-02, SC-03'],
    ['NFR-QUA-07 Portability', 'The client shall work on the browsers listed in 2.4, at screen widths of 360 px and above.', 'BRN-01'],
    ['NFR-QUA-08 Guided tour', 'On a user\'s first sign-in, the app shall offer a guided tour that highlights each main screen and control one by one and explains it in a short card. The tour shall be skippable at any step, shown only once per device, and available to replay from Settings. This supports NFR-QUA-04.', 'SCP O5'],
    ['NFR-QUA-09 Uncluttered screens', 'Screens shall not carry explanatory captions under headings, fields and controls. Any explanation a user may need shall sit behind an info icon, which opens it in place without leaving the screen. Choices from a short list, such as the pots in Move money, shall be shown as tiles to tap rather than the phone\'s own picker. A sheet shall also not open the keyboard until the user taps a field. This supports NFR-QUA-04.', 'SCL SC-21'],
    ['NFR-QUA-10 Light and dark modes', 'The client shall offer a light and a dark mode, which the user switches in Settings and which is remembered on the device. Motion, such as page transitions, the tab bar shrinking on scroll and press feedback, shall only animate transform and opacity. It shall also be turned off whenever the device asks for reduced motion.', 'SCL SC-26'],
  ]),
  h2('5.5 Business Rules'),
  table([1000, W - 1000], [
    ['ID', 'Rule'],
    ['BR-01', 'A transfer between a user\'s own accounts is never income or spending.'],
    ['BR-02', 'Money leaves a protected pot only with explicit user confirmation.'],
    ['BR-03', 'A loan is never marked repaid from amount matching alone.'],
    ['BR-04', 'Only the user, an approved rule or a user-confirmed suggestion can assign a transaction to a pot; the model only proposes.'],
    ['BR-05', 'Each user has exactly one personal workspace; workspaces are never shared.'],
    ['BR-06', 'All amounts are in PKR.'],
    ['BR-07', 'An alert that cannot be parsed or verified is never posted with guessed values.'],
  ]),
);

// ================= 6. OTHER =================
C.push(
  h1('6. Other Requirements'),
  h2('6.1 Database Requirements'),
  ...[
    'Schema changes shall be applied through versioned migrations, so that development (SQLite) and production (PostgreSQL) stay consistent.',
    'The journal table shall be append-only at the application level, which means entries are only ever added and never edited or deleted.',
    'The database shall be recoverable from the provider\'s restore window wherever one is offered (6 hours on Neon Free). Since Supabase Free has no backups, a weekly encrypted export is recommended (docs/05-deployment).',
  ].map(t => bullet(t)),
  h2('6.2 Legal and Privacy Requirements'),
  ...[
    'At registration, users shall see and accept a short privacy notice that explains what is stored, where it is stored and how to delete it.',
    'Pilot participants shall give informed consent that covers cloud storage and, if it is used, processing by a hosted model.',
    'The licences of all third-party libraries shall be recorded, and any notices they require shall be kept.',
  ].map(t => bullet(t)),
  h2('6.3 Data Retention'),
  p('User data is kept until the user deletes it or deletes their account. Raw alert content is not kept after parsing (REQ-ING-06). The data of pilot participants is also deleted at the end of the course, unless a participant chooses to keep their account.'),
);

// ================= APPENDICES =================
C.push(
  h1('Appendix A: Glossary'),
  table([2300, W - 2300], [
    ['Term', 'Definition'],
    ['Account', 'A recorded bank, wallet or cash balance.'],
    ['Pot', 'Money assigned to a purpose, independent of the account that holds it.'],
    ['Pending', 'System pot holding valid transactions whose purpose has not yet been confirmed.'],
    ['Unallocated', 'System pot holding money not yet assigned to any purpose.'],
    ['Protected pot', 'A pot (for example bills or savings) from which money moves only with explicit confirmation.'],
    ['Commitment', 'A known upcoming expense with an amount, due date and pot.'],
    ['Intent', 'The kind of money movement: purchase, own transfer, income, loan given, loan repayment, other.'],
    ['Journal', 'Append-only record of every balance-changing operation.'],
    ['Ingestion address', 'The per-user email address to which the user forwards bank alerts.'],
    ['Counterparty', 'A person, merchant or service that money was sent to or received from, remembered across transactions.'],
    ['Own transfer', 'Money moved between two of the user\'s own accounts; neither income nor spending (BR-01).'],
    ['OTP', 'One-time password or PIN sent by a bank for login or payment approval. Never stored by Tally.'],
    ['Fail closed', 'Security policy: when unsure whether an email contains a secret, discard it rather than keep it.'],
    ['Reconciliation', 'Comparing the recorded balance with a user-confirmed balance for the same point in time.'],
    ['DKIM / ARC', 'Email authentication standards that let a receiver verify the sender domain of a (forwarded) message.'],
    ['Idempotency', 'Property that repeating the same request has no additional effect.'],
    ['LLM / ML', 'Large language model; machine learning (here, a simpler classifier).'],
    ['PKR / paisa', 'Pakistani rupee; 1 PKR = 100 paisa.'],
    ['SPA / API', 'Single-page application; application programming interface.'],
  ]),
  h1('Appendix B: Analysis Models'),
  h2('B.1 Main Entities (Conceptual Data Model)'),
  p('All 26 tables of the implemented data model (backend/app/models.py, migrations in backend/migrations). Amounts are integer paisa. Figures B.2a and B.2b draw the main ones as UML classes.'),
  table([2000, 4826, 2200], [
    ['Entity', 'Key attributes', 'Relationships'],
    ['User', 'id, email, password_hash, full_name, email_verified, llm_opt_in, sort_mode, income_day, next_income_on, digests, push_off, security_discards (count only), token_version', 'owns all other entities'],
    ['Account', 'id, name, kind (bank/wallet/cash), institution, identifier (last digits), archived', 'User 1..* Account'],
    ['Pot', 'id, name, kind (user/pending/unallocated), protected, archived, account_id (home account)', 'User 1..* Pot; Account 0..1 home of Pot'],
    ['Transaction', 'id, account_id, amount and fee, direction, occurred_at, counterparty, source, external_ref, fingerprint, status (pending/assigned/discarded), intent, pot_id, label_id, rule_id, related_txn_id, parent_id (split part), auto_sorted, pot_move_pending', 'Account 1..* Transaction; Transaction 0..* parts'],
    ['JournalEntry / Posting', 'entry: operation_id, kind, actor (user/rule/suggestion/system), effective_at, transaction_id, reverses_id; posting: account_id or pot_id (exactly one), signed amount', 'JournalEntry 1..* Posting'],
    ['Counterparty / CounterpartyAlias', 'display_name, kind, institution, account_last_digits, is_self, notes, label_id, not_bill; alias: normalized name or acct:<bank>:<digits>', 'Counterparty 1..* Alias, 1..* Transaction'],
    ['ReviewItem', 'reason, detail and raw_text (both redacted), resolved', 'User 1..* ReviewItem'],
    ['Reconciliation', 'account_id, as_of, confirmed_balance, recorded_balance, adjustment_entry_id', 'Account 1..* Reconciliation'],
    ['AccountMove', 'from_account_id, to_account_id, amount, txn_id, done_at (money to move, REQ-LED-15)', 'User 1..* AccountMove'],
    ['Rule', 'priority, enabled, counterparty_text or counterparty_id, account_id, source, direction, min and max amount, intent, pot_id, times_applied', 'User 1..* Rule; Pot 0..1'],
    ['Commitment', 'name, amount, due_date, repeat (month/year), done, pot_id', 'User 1..* Commitment'],
    ['SpendingLimit', 'period (day/week/month), amount, pot_id or label_id', 'User 1..* SpendingLimit'],
    ['Label', 'name, color, archived', 'User 1..* Label; Label 0..* Transaction'],
    ['Person', 'name, name_key, peer_person_id, pair_token', 'User 1..* Person'],
    ['Loan / LoanPayment', 'loan: direction (borrowed/lent), kind (loan/claim), principal, started_at, due_at, pot_id, note, transaction_id, shared, review; payment: amount, paid_at, transaction_id, settlement_group', 'Person 1..* Loan; Loan 1..* LoanPayment (composition)'],
    ['Forwarding / ForwardingSource', 'forwarding: token, status, last_alert_at; source: address, provider, status (confirming/approval/active/blocked), confirmation code and expiry, last_alert_at', 'User 1 Forwarding; User 1..* ForwardingSource (Figure B.18)'],
    ['AlertLog', 'received_at, sender, outcome, transaction_id (no email content)', 'User 1..* AlertLog'],
    ['GmailLink / ProcessedMail', 'link: email, encrypted refresh token, watch expiry; processed: message digest only', 'one per ingestion inbox'],
    ['Notification / PushSubscription', 'notification: kind, title, body, link, key, read_at; subscription: endpoint, keys, device', 'User 1..* Notification; User 0..10 PushSubscription'],
    ['PasswordReset', 'code_hash (keyed), expires_at, attempts', 'User 0..* PasswordReset'],
  ]),
  p('Balances are derived by summing postings per account and per pot; every JournalEntry\'s account postings and pot postings each sum to the same total, which enforces REQ-LED-04.'),
  h2('B.2 Transaction State Model'),
  table([1800, 3600, W - 5400], [
    ['State', 'Entered when', 'Next states'],
    ['Received', 'A forwarded email arrives from an allowed sender', 'Screening; final (duplicate, login alert or failed payment)'],
    ['Screening', 'Text is canonicalised and checked for OTP, PIN or password content', 'Parsing; final (secret suspected: discarded, nothing stored)'],
    ['Parsing', 'The sender\'s parser extracts the fields and the account is matched', 'Pending; In Review'],
    ['In Review', 'Unknown format or no single matching account (redacted review item)', 'Pending (user fixes); final (dismissed)'],
    ['Pending', 'Posted to the account and to the Pending pot', 'Assigned to Pot; Neutral; Discarded'],
    ['Assigned to Pot', 'Moved from Pending to a pot by a rule or the user', 'Assigned to Pot (reassigned); Pending (unassigned by reversing entry); final (account deleted)'],
    ['Neutral', 'Own-transfer leg paired, or reversal linked to its original', 'Pending (either side sent back to Review: both sides return, unlinked); final (account deleted)'],
    ['Discarded', 'The user discards a payment in Review (duplicate, test, not a real payment); its money is reversed off the account, the record is kept so the alert is not added again', 'Pending (restored)'],
  ]),
  p('Figures B.1 to B.11, B.16 to B.18 follow UML 2 notation as taught in the course; Figure B.14 uses Crow\'s Foot notation. Every figure in this appendix, including the data flow diagrams (B.12, B.13, B.13a to B.13e) and the architecture diagram (B.15), has an editable draw.io source in the repository (tools/doc-builders/srs/diagrams/drawio/); open it at app.diagrams.net or in draw.io Desktop, and re-export the PNG after editing.'),
  h2('B.3 Use Case Diagram'),
  ...figure('uml/01-use-case-diagram.png', 'Figure B.1: Use case model (UC-01 to UC-16 are described in Appendix G)'),
  h2('B.4 Class Diagram'),
  p('The domain model is split into two class diagrams to keep it readable. Figure B.2a holds the ledger and alert parsing; Figure B.2b holds planning, loans, linked inboxes and notifications. User, Transaction and Pot appear in both; in B.2b their compartments are suppressed.'),
  ...figure('uml/02-class-diagram.png', 'Figure B.2a: Class diagram, ledger and alert parsing'),
  ...figure('uml/02b-class-diagram-planning.png', 'Figure B.2b: Class diagram, planning, loans, linked inboxes and notifications'),
  h2('B.5 Sequence Diagrams'),
  p('Every sequence diagram separates synchronous and asynchronous interaction (Sommerville, ch. 17). A synchronous call (solid line, filled arrowhead) makes the caller wait, and its result comes back as a return message (dashed line, open arrowhead) labelled with the value returned, for example "alert : ParsedAlert". An asynchronous message (solid line, open arrowhead) is sent without waiting for an answer. Each diagram carries a legend, and its title says which kind of process it is.'),
  p('Lifelines follow the course notation (week 9 and 10): a human actor is a stick figure, every other lifeline is named [instance]:Class, using the class names of Figures B.2a and B.2b and the backend services, with its role in brackets: Boundary (a screen or the inbox the system reads), Control (logic that coordinates the use case), Entity (a stored domain object) or Active Object (one that starts work on its own, such as the scheduler). An object made during the interaction is drawn where the «create» message reaches it (txn:Transaction in SD-01, entry:JournalEntry in SD-03). A loop fragment repeats its messages for each item named in its guard; alt chooses one branch; opt runs only when its guard holds.'),
  table([2600, 2700, 2400, W - 7700], [
    ['Process', 'Kind', 'Who waits', 'Shown in'],
    ['Review and assign a transaction', 'Synchronous', 'The user, for each step', 'SD-02'],
    ['Move money out of a protected pot', 'Synchronous, with a confirmation round trip', 'The user', 'SD-03'],
    ['Sign in, record a loan, check affordability, settle up', 'Synchronous', 'The user', 'UC-02, UC-11, feature 4.15'],
    ['Bank alert email reaches Tally', 'Asynchronous: the bank and the mail provider push the email, and Gmail push or the scheduler (every 5 minutes) picks it up', 'Nobody; the transaction appears in Review later', 'SD-01'],
    ['Repayment reaches a paired friend', 'Synchronous for the payer, asynchronous to the friend', 'The payer only until it is saved', 'SD-04'],
    ['Auto-sort after a day, Gmail watch renewal', 'Asynchronous, run by the scheduler', 'Nobody', 'AD-01'],
    ['Notification reaches the phone', 'Asynchronous: sent after the change commits; the push service delivers when the phone is reachable', 'Nobody', 'feature 4.17'],
    ['Ask Tally message', 'Synchronous: one model call, then the user saves', 'The user, a few seconds', 'feature 4.16'],
  ]),
  ...figure('uml/03-sequence-ingest-alert.png', 'Figure B.3: SD-01 Ingest Alert Email (UC-06), with the linked-inbox check and the secret discard path', 900),
  ...figure('uml/04-sequence-review-assign.png', 'Figure B.4: SD-02 Review and Assign (UC-07, UC-08)', 900),
  ...figure('uml/05-sequence-protected-pot.png', 'Figure B.5: SD-03 Move Money out of a Protected Pot (UC-10)', 900),
  ...figure('uml/13-sequence-loan-sync.png', 'Figure B.6: SD-04 Repayment Reaches a Paired Friend (feature 4.15, REQ-P2P-03, REQ-P2P-04)', 900),
  h2('B.6 Communication Diagrams'),
  ...figure('uml/06-communication-affordability.png', 'Figure B.7: CD-01 Check Affordability (UC-11)'),
  ...figure('uml/07-communication-reconcile.png', 'Figure B.8: CD-02 Reconcile Account (UC-12)'),
  h2('B.7 State Diagrams'),
  ...figure('uml/08-state-transaction.png', 'Figure B.9: Transaction lifecycle, including Discarded and transfers sent back to Review'),
  h2('B.8 Activity Diagrams'),
  ...figure('uml/09-activity-ingest.png', 'Figure B.10: AD-01 Ingest Alert Email, with swimlanes (a new inbox is held for the user to approve)', 900),
  ...figure('uml/10-activity-pair-transfer.png', 'Figure B.11: AD-02 Pair Own Transfer, with swimlanes', 900),
  h2('B.9 Data Flow Diagrams'),
  p('The data flow diagrams are levelled as taught in the course (week 9 and 10). The context diagram (Level 0) shows Tally as the single process 0.0 with its external entities. The Level 1 diagram shows the major processes 1.0 to 9.0 and the data stores D1 to D9. The Level 2 diagrams break the processes that carry most of the system\'s data, 2.0, 3.0, 4.0 and 6.0, into x.1, x.2 and so on; processes 1.0, 5.0, 7.0, 8.0 and 9.0 are simple enough at Level 1. Numbers identify processes and do not show an order. A process is a circle labelled with a verb phrase, an external entity a rectangle, a data store an open box D1, D2 and so on, and every data flow is labelled with the noun for the data it carries. On a Level 2 diagram a process from another part of Level 1 is drawn as a dashed box. D10 Alert log appears only at Level 2, inside process 2.0.'),
  p('The activities the diagrams were built from, grouped by functional area (step 1 of the course method):'),
  table([2300, 5126, 1600], [
    ['Functional area', 'Activities', 'Level 1 process'],
    ['Accounts', 'Register; sign in; sign out', '1.0'],
    ['Alert intake', 'Receive a forwarded email; find whose it is from the address token; hold a new inbox until the user approves it; check that the sender is a supported bank and its signature (DKIM) is valid', '2.0'],
    ['Reading alerts', 'Pick the bank\'s alert format; throw away anything with a one-time code or password; read the amount, direction, time, reference, counterparty and fee; match the account; send unreadable or unmatched alerts to Review', '3.0'],
    ['Recording money', 'Check for a duplicate or a side already added by hand; remember the counterparty; record the transaction; post the journal entry; link a reversal or the other side of an own transfer', '4.0'],
    ['Sorting', 'Apply approved rules; suggest an intent and pot from the user\'s confirmed history', '5.0'],
    ['Review', 'Show the next payment; assign it to a pot; record a loan or repayment; split a payment; reverse a correction; save a rule', '6.0'],
    ['Planning', 'Preview whether a purchase is affordable; show spending summaries', '7.0'],
    ['Checking', 'Compare the real balance with the recorded one and post an adjustment', '8.0'],
    ['Asking', 'Turn a plain-language request into proposed changes for the user to approve', '9.0'],
  ]),
  ...figure('dfd0.png', 'Figure B.12: Context DFD (Level 0), process 0.0'),
  ...figure('dfd1.png', 'Figure B.13: Level 1 DFD. Processes 1.0 to 9.0, data stores D1 to D9', 860),
  ...figure('dfd2-2.png', 'Figure B.13a: Level 2 DFD of process 2.0 Verify forwarded email (processes 2.1 to 2.3)', 760),
  ...figure('dfd2-3.png', 'Figure B.13b: Level 2 DFD of process 3.0 Parse and validate alert (processes 3.1 to 3.5)', 820),
  ...figure('dfd2-4.png', 'Figure B.13c: Level 2 DFD of process 4.0 Post to ledger (processes 4.1 to 4.5)', 820),
  ...figure('dfd2-6.png', 'Figure B.13d: Level 2 DFD of process 6.0 Review and correct (processes 6.1 to 6.5)', 760),
  ...figure('uml/25-dfd-process-decomposition.png', 'Figure B.13e: Process decomposition, from the context level to Level 2', 860),
  h2('B.10 Entity-Relationship Diagram'),
  p('The main tables of the implemented database with their primary and foreign keys. A bar and circle mark one or zero; a crow\'s foot marks many. The remaining ten tables are listed in B.1.'),
  ...figure('uml/16-er-diagram.png', 'Figure B.14: ER diagram of the main tables (backend/app/models.py)', 900),
  h2('B.11 High-Level Architecture'),
  p('Tally is a layered client-server system. The client tier is an installable React web app; the application tier is a FastAPI service split into routers (presentation), services (business logic), alert parsers and data access; the data tier is PostgreSQL. All tiers talk over HTTPS or TLS, and external services are reached only from the application tier, except push messages, which the browser\'s push service delivers to the service worker.'),
  ...figure('uml/17-architecture.png', 'Figure B.15: High-level architecture (layered client-server)', 900),
  h2('B.12 Component Diagram'),
  p('The logical components of the web app and the API, the REST interface the API provides, and the external interfaces it requires. Every feature component changes money only through the Ledger, and only Persistence talks to the database.'),
  ...figure('uml/18-component-diagram.png', 'Figure B.16: Component diagram', 900),
  h2('B.13 Deployment Diagram'),
  p('Where each part runs. Both Vercel projects deploy from the GitHub repository on every push to main; GitHub Actions runs the tests on the same push.'),
  ...figure('uml/19-deployment-diagram.png', 'Figure B.17: Deployment diagram (free tiers)', 900),
  h2('B.14 State Diagram: Linked Inbox'),
  p('A second state machine, for a linked inbox (REQ-ING-16, REQ-ING-17; SC-23). Nothing from an inbox is used until it is Active.'),
  ...figure('uml/20-state-linked-inbox.png', 'Figure B.18: Linked inbox (ForwardingSource) lifecycle'),
);

C.push(
  h1('Appendix C: To Be Determined List'),
  table([1000, 5526, 2500], [
    ['ID', 'Item', 'Owner / due'],
    ['TBD-1', 'Closed 13 Nov 2026: Vercel (frontend and API) with PostgreSQL on Neon or Supabase; limits and measured capacity in docs/05-deployment (SCL SC-05).', 'Done'],
    ['TBD-2', 'Closed 28 Nov 2026 (SC-27). Ask Tally and the Review describe box use Groq (gpt-oss-120b, gpt-oss-20b as backup; SC-15, SC-16). Review suggestions and automatic sorting use the naive Bayes classifier with the payee baseline (REQ-SUG-07); no LLM is used for them.', 'AI and import lead / closed'],
    ['TBD-3', 'Closed for Meezan Bank and NayaPay 14 Nov 2026: real alerts forwarded through Gmail kept a passing DKIM signature and were posted (AS-2 holds for both). Askari Bank: alerts posted from live use. Still to confirm with their first live forwarded alert: HBL and Easypaisa (only manually forwarded samples so far, DOC-04 and DOC-05).', 'AI and import lead / Week 3'],
    ['TBD-4', 'Closed 12 Nov 2026: alerts analysed (DOC-01 to DOC-03); required fields confirmed (AS-1).', 'Done'],
    ['TBD-5', 'Closed 28 Nov 2026. Eight interviews (INT-01 to INT-08) meet the number set by the course instructor (seven to eight) and are applied through SC-08 and SC-22; the questionnaire (QST-01, 64 responses) is applied through SC-22. No further interviews are planned.', 'QA and product lead / closed'],
    ['TBD-6', 'Closed 13 Nov 2026: no domain; a Gmail inbox with plus-addressing replaces the Cloudflare Email Worker (SCL SC-05).', 'Done'],
    ['TBD-7', 'Closed 12 Nov 2026: CSV header date,amount,direction,account,counterparty,reference; times without a timezone are Pakistan time (backend/README.md).', 'Done'],
    ['TBD-8', 'Outlook and iCloud forwarding (SC-23) are built from their documented headers (X-MS-Exchange-Inbox-Rules-Loop, Resent-From) but not yet checked against a real alert forwarded by each; also to check that the bank\'s DKIM signature survives their redirect. Shown to users as Beta until then.', 'Backend and ledger lead / Week 4'],
  ]),
);

// Traceability matrix
const tm = [['Objective / Change', 'Feature', 'Requirements', 'Status (27 Nov)', 'Verified by (backend/tests, frontend/e2e)']];
const verify = {
  AUTH: ['Built and deployed', 'test_api.py (auth, rate limit, delete); test_pentest.py (forged tokens, IDOR)'],
  LED: ['Built and deployed, incl. home accounts (SC-06)', 'test_ledger.py (invariant, purchase, transfers, idempotency); test_pots_transfers_loans.py; e2e flows'],
  ING: ['Built and live: address, confirmation, linked inboxes with approval (SC-23), DKIM, poller, Gmail push (SC-07), screening', 'test_mailbox.py (incl. second Gmail, Outlook approval, blocking, removing, ownership); test_gmail_push.py; test_security_otp.py; test_ingest.py'],
  IMP: ['Built (Meezan, NayaPay incl. wallet to wallet, Askari, HBL, Easypaisa, CSV, JSON)', 'test_parsers.py (incl. HBL and Easypaisa transfers, other subjects ignored); test_ingest.py (duplicates); test_pentest.py (filter file for five banks); test_api.py (CSV)'],
  SUG: ['Built: naive Bayes classifier with payee baseline, incl. only ask when unsure (SC-22); TBD-2 closed (SC-27)', 'test_suggest.py (schema, evidence, chronological evaluation); test_round_two.py (sorted at once only when sure; asks after one payment or mixed history; never in ask mode); e2e: second interviews'],
  REV: ['Built (review inbox UI, undo, split with friends SC-22, discard SC-25, one at a time and describe a payment SC-26)', 'test_ledger.py (reassign, reversal); test_api.py; test_round_two.py (friends\' shares become loans, undone with the split); test_moves.py (discard and restore); e2e flows; e2e: second interviews'],
  RUL: ['Built', 'test_rules.py; e2e (save as rule)'],
  PRT: ['Built (protected pots, commitments, limits; weekly and label limits and repeating bills SC-22)', 'test_ledger.py; test_budget.py; test_round_two.py (weekly label limit, Monday weeks, pot or label, privacy, repeating bills once); e2e (protected pots, bills and limits; second interviews)'],
  AFF: ['Built (preview, summaries, next income date SC-22, unsorted spending SC-26)', 'test_ledger.py (preview writes nothing); test_budget.py; test_round_two.py (date wins until it passes; end of month); e2e (afford check; daily amount)'],
  REC: ['Built', 'test_ledger.py (reconciliation with adjustment); e2e'],
  CPY: ['Built, incl. transfer pot moves (SC-06) and transfer corrections (SC-25)', 'test_ingest.py; test_pots_transfers_loans.py (both sides back together, taking over a wrongly sorted side, transfers counted as spending, old links); test_moves.py (moves use alerts already in Tally, late alert with a fee); e2e (transfer pot question)'],
  CNV: ['Built through the Review describe box (SC-26) and Ask Tally', 'test_describe.py (proposal shown first, applied only on confirm, nothing written by the model); test_assistant_qa.py'],
  AI: ['Built (SC-15, SC-16, SC-19, SC-26, SC-27)', 'test_assistant.py and test_labels_reports.py (22 tests: several actions, questions from the ledger, breakdowns by label and month, last N transactions, labels on drafts, chat history, JSON request); e2e: spending by label and last transactions; a sentence becomes a draft to save; a correction redoes the draft and a question is answered; a voice note becomes a draft'],
  NOT: ['Built (SC-17; clearing itself SC-27)', 'test_notifications.py (13 tests, incl. real RFC 8291 encryption, no push on rollback, once per key); e2e: the bell shows what happened and takes you there'],
  LBL: ['Built (SC-19)', 'test_labels_reports.py (ready-made labels, guessed from the payee, remembered per payee, on typed-in and sorted payments, add/rename/archive, privacy); e2e: labels and the spending review; a new label is offered everywhere'],
  REP: ['Built (SC-19, SC-21)', 'test_labels_reports.py (a week in review, what is not spending, split parts once, digests at 9 pm once, quiet days, headline, Home bundle) and test_exports.py (CSV columns and names, totals by label, pot and month, zip, formula escaping, privacy, bad ranges); e2e: labels and the spending review; spending exported as CSV'],
  PWA: ['Built (SC-18; screens open from saved data SC-27)', 'e2e: manifest, icons and service worker served; checked in Chrome: installable with no errors, opens offline, a push message shows a notification'],
  P2P: ['Built (SC-11)', 'test_peers.py (5 tests); e2e: pair once, then loans and repayments reach the other side'],
  LON: ['Built (SC-06; claims and reminder message SC-22; adding older loans and deleting SC-27)', 'test_pots_transfers_loans.py (register, repayments, owed per pot, sorting as a loan, repayment guesses, older loans); test_round_two.py (claims not spending); e2e (loans; loan details and repayment guess; second interviews)'],
  RCP: ['Built (SC-22)', 'test_round_two.py (three months spotted, amounts all over not, added bill no longer offered, not a bill remembered and private); e2e: second interviews (repeating bill)'],
};
features.forEach(f => {
  const ids = allReqs.filter(r => r.feature === f).map(r => r.id);
  const [st, v] = verify[f.area] || ['', ''];
  tm.push([f.trace, `${f.id} ${f.name}`, `${ids[0]} to ${ids[ids.length - 1]}`, st, v]);
});
tm.push(['NFR', 'Security and privacy', 'NFR-SEC-01 to -10', 'Built; HTTPS from Vercel, encryption at rest from Neon', 'test_security_otp.py; test_pentest.py']);
tm.push(['SCL SC-26', 'Look and motion', 'NFR-QUA-10', 'Built (light and dark mode, reduced motion)', 'e2e flows on mobile and desktop; checked by hand in both modes']);
tm.push(['O5', 'Pilot (all core features)', 'NFR-QUA-04', 'Weeks 4-6', 'Task-based pilot with 3+ students']);
C.push(
  h1('Appendix D: Requirements Traceability Matrix'),
  p('Forward traceability from objectives and change requests to features, requirements, implementation status and the automated tests that verify them. On 27 November 2026 the backend suite has 656 tests, the frontend 20 unit tests and 40 end-to-end flows, each run on mobile and desktop browsers. GitHub Actions runs all of them on every push (the backend tests on SQLite and on PostgreSQL 16). Acceptance test case IDs will be added in the test plan (D6).'),
  table([1500, 2000, 1500, 1726, 2300], tm),
);

// Sources register
C.push(
  h1('Appendix E: Elicitation Sources Register'),
  table([1300, 2200, 3326, 2200], [
    ['Code', 'Technique', 'Description', 'Status'],
    ['SCP', 'Document analysis', 'Project Scope Document v1.0 [2]', 'Complete'],
    ['FSR', 'Document analysis', 'Feasibility Report v1.2 [1]', 'Complete'],
    ['SCL', 'Change control', 'Scope Change Log v2.4 [3] (SC-01 to SC-26). SC-06, SC-07, SC-14 to SC-21 and SC-23 to SC-26 come from team members\' live use of the deployed app (13 to 26 Nov 2026).', 'SC-01 to SC-26 approved or proposed as recorded in the log'],
    ['CMP-01', 'Competitor analysis', 'Goodbudget accounts and envelopes [4]', 'Complete'],
    ['CMP-02', 'Competitor analysis', 'Actual Budget transaction rules [5]', 'Complete'],
    ['CMP-03', 'Competitor analysis', 'Splitwise shared expenses and settlement [6]', 'Complete'],
    ['DOC-01', 'Document analysis', 'Meezan Bank alert emails: about 200 analysed, 6 formats (Appendix F)', 'Complete, 12 Nov 2026'],
    ['DOC-02', 'Document analysis', 'NayaPay alert emails: about 90 analysed, 14 formats (Appendix F)', 'Complete, 12 Nov 2026'],
    ['DOC-03', 'Document analysis', 'Askari Bank alert emails: about 27 analysed, 4 sender addresses (Appendix F)', 'Complete, 12 Nov 2026'],
    ['DOC-04', 'Document analysis', 'HBL alert email (digital.banking@hbl.com), forwarded by a team member: an outgoing transfer to another bank (Appendix F)', 'Complete, 23 Nov 2026'],
    ['DOC-05', 'Document analysis', 'Easypaisa alert email (e.statement@telenorbank.pk), forwarded by a team member: a Raast payment (Appendix F)', 'Complete, 24 Nov 2026'],
    ['INT-01..05', 'Interviews', '15-minute semi-structured interviews with student users', 'Conducted November 2026; synthesis report received 15 Nov 2026'],
    ['INT-06..08', 'Interviews', 'Three further interviews: a freelancing CS student, a commuting scholarship student, a student handling society money', 'Conducted November 2026; synthesis report received 21 Nov 2026 (applied through SC-22)'],
    ['QST-01', 'Questionnaire', 'Online survey of students on accounts, tracking habits and needed features (Google Forms)', 'Complete: 64 responses, 12 to 21 Nov 2026'],
    ['BRN-01', 'Workshop', 'Team requirements workshop on hosting, ingestion, security and data model decisions', 'Complete, 12 Nov 2026'],
    ['BRN-02', 'Security review', 'OTP / credential exposure threat review after DOC-01 to DOC-03 showed OTPs share the transaction sender', 'Complete, 12 Nov 2026'],
  ]),
);

C.push(
  h1('Appendix F: Supported Alert Formats'),
  p('From document analysis DOC-01 to DOC-05. OTP and credential emails share the transaction sender for Meezan and NayaPay, which is why REQ-ING-03 and REQ-ING-08 combine an exact-sender check with content checks; the subject filter lives only in the user\'s Gmail filter.'),
  table([1500, 2600, 1300, 3626], [
    ['Bank / sender', 'Email type', 'Handling', 'Key fields'],
    ['Meezan\nno-reply@meezanbank.com', 'Debit Transaction Alert (some with no subject)', 'Post (out)', 'amount, own account last 4, beneficiary name, date, time, fee'],
    ['', 'Credit Transaction Alert', 'Post (in)', 'amount, own account, sender name and bank (in "Beneficiary" field)'],
    ['', 'Transaction Alert', 'Post (out)', 'amount, time'],
    ['', 'Login Alert', 'Ignore', '-'],
    ['', 'OTP Alert', 'Discard', 'contains a live OTP'],
    ['NayaPay\nservice@nayapay.com', 'You sent / You got', 'Post', 'counterparty name, bank, last 4, transaction ID'],
    ['', 'You sent / You got, NayaPay to NayaPay (wallet to wallet, SC-27)', 'Post', 'Principal Amount; no Source or Destination title, so the name comes from the summary card or the subject; institution NayaPay; transaction ID'],
    ['', 'You spent (card, Raast QR)', 'Post (out)', 'merchant, merchant category, card last 4, fees incl. FX'],
    ['', 'Cash withdrawal, Mobile top-up, Failed int. transaction fee', 'Post (out)', 'amount, fee, ATM bank / operator'],
    ['', 'Reversal, Refund', 'Post (in), linked', 'original transaction ID (reversal)'],
    ['', 'Card authorisation, frozen/unfrozen, failed, declined, limits', 'Ignore', '-'],
    ['', 'OTP to log in', 'Discard', 'contains a live OTP'],
    ['Askari\naskari.inet@askaribank.com.pk', 'Raast Fund Transfer', 'Post (out)', 'sender and beneficiary name, bank, masked IBAN, reference'],
    ['', 'Login, password change, device registration', 'Ignore', '-'],
    ['Askari\naskari.dobapp@ / dobc@ / updates@', 'Account opening (plain-text password), documents, marketing', 'Not accepted / discard', '-'],
    ['HBL\ndigital.banking@hbl.com', 'HBL Mobile | Transfer to Other Bank', 'Post (out)', 'amount, receiver name and bank, own account last 4, date and time, channel, transaction ID'],
    ['', 'Any other email from this sender', 'Ignore', '- (until a sample is analysed)'],
    ['Easypaisa\ne.statement@telenorbank.pk', 'Money Transfer via Raast Payment', 'Post (out)', 'transfer amount, fee, total, payee title, payee bank (IBAN code) and last 4, own mobile number last 4, date and time, transaction ID'],
    ['', 'Monthly e-statement, other emails', 'Ignore', '-'],
  ]),
);

// Use cases
C.push(
  h1('Appendix G: Fully Dressed Use Cases'),
  p('Each use case below matches an oval in Figure B.1 and follows the fully dressed format from the course. The included and extending use cases in the diagram (Screen for Secrets, Parse Alert, Suggest Category, Pair Own Transfer, Save Categorisation Rule, Confirm Protected Pot, Merge Counterparties and Discard Transaction) appear as marked steps and extensions of their base use case. Extensions are numbered by the step they branch from, and *a applies at any step.'),
  table([1300, 4500, 3226], [
    ['ID', 'Use case', 'Primary actor'],
    ...useCases.map(u => [u.id, u.name, u.actor]),
  ]),
);
useCases.forEach(u => {
  C.push(
    h2(`${u.id} ${u.name}`),
    table([2200, W - 2200], [
      ['Field', 'Description'],
      ['Use Case', `${u.id} ${u.name}`],
      ['Scope', 'Tally web application (client, API and inbox poller)'],
      ['Level', u.level],
      ['Primary Actor', u.actor],
      ['Stakeholders and Interests', u.stake.map(([who, what]) => `${who}: ${what}`).join('\n')],
      ['Preconditions', u.pre],
      ['Success Guarantee (Postconditions)', u.success],
      ['Main Success Scenario', u.main.map((m, i) => `${i + 1}. ${m}`).join('\n')],
      ['Extensions', u.ext.join('\n')],
      ['Special Requirements', u.special.map(([t, x]) => `[${t}] ${x}`).join('\n')],
      ['Frequency of Occurrence', u.freq],
      ['Related Requirements', u.reqs],
    ], { rowSplit: true }),
  );
});

C.push(
  h1('Appendix H: Editable Sources and Links'),
  p('Every diagram, wireframe and design in this document can be edited by the team. Paths are relative to the repository root. Edit the source, re-export the picture, then rebuild this document (tools/doc-builders/README.md).'),
  h2('H.1 Quick links'),
  table([2600, 6426], [
    ['Design or diagram', 'Link'],
    ['Figma: final UI (page "Final UI")', 'https://www.figma.com/design/AjHrrbuxIHezjbj7fkpqSC/Tally-Wireframes?node-id=28-105'],
    ['Figma: whole file (Wireframes, Hi-fi design, Final UI)', 'https://www.figma.com/design/AjHrrbuxIHezjbj7fkpqSC/Tally-Wireframes'],
    ['draw.io: all diagrams and wireframes (public folder)', 'https://drive.google.com/drive/folders/1oIPQkUAloDjIGMXod70UEST9QJXPJXvj'],
    ['draw.io: the same files in the repository', 'https://github.com/hamxa296/Tally/tree/main/tools/doc-builders/srs/diagrams/drawio'],
    ['Final UI as editable SVG and PNG', 'https://github.com/hamxa296/Tally/tree/main/design/final-ui'],
    ['How to open a draw.io file', 'Anyone with the link can view the Google Drive folder. Open a diagram with the links below, or download the .drawio file and open it at https://app.diagrams.net (File → Open from → Device) to edit it.'],
  ]),
  p('Each diagram opens directly in the draw.io viewer:'),
  table([2600, 6426], [
    ['Diagram', 'Open in draw.io'],
    ['B.1 Use case model', 'https://viewer.diagrams.net/#G1Y8NwQK5LASrtkrXHWjnmoWT5mSx-SP9c'],
    ['B.2a Class diagram, ledger', 'https://viewer.diagrams.net/#G1FyJG1fpNd1kh-lc0yxFl3QV024z8txJB'],
    ['B.2b Class diagram, planning', 'https://viewer.diagrams.net/#G1WkSpah_FEe-fU__UnU0oDdhBE-JqXd_5'],
    ['SD-01 Ingest alert', 'https://viewer.diagrams.net/#G1aarde1HvDK2oipXcjEFtQSZeGQX9kM94'],
    ['SD-02 Review and assign', 'https://viewer.diagrams.net/#G1PQ6KKYBkWlPUn_uOJz2Et7mmXn1hafJI'],
    ['SD-03 Protected pot', 'https://viewer.diagrams.net/#G1i-Iw-3cULVKHDmAy1vlyY0v296ka9meY'],
    ['CD-01 Affordability', 'https://viewer.diagrams.net/#G1VQkWErDk8L37AyFuI-grSVBZ7o_NI6IP'],
    ['CD-02 Reconcile', 'https://viewer.diagrams.net/#G1ehlMn-MH2F-3SLaT-yqYVnTjz2TfVY5j'],
    ['Transaction states', 'https://viewer.diagrams.net/#G1OewX_vJqd8IzE-lH4oQVjY-4KemZ1IBc'],
    ['AD-01 Ingest', 'https://viewer.diagrams.net/#G1ghwk9RArMIBLqVUt_3zT-ZT1hie9X0Zh'],
    ['AD-02 Pair transfer', 'https://viewer.diagrams.net/#G1PcxX7MdudeQMUxyJ_e4PjhsAK1__jUNy'],
    ['Wireframes WF-01 to WF-03', 'https://viewer.diagrams.net/#G1eU9E-fanydGGi2LLQuIfhGDU6_vdJN5B'],
    ['Wireframes WF-04 to WF-06', 'https://viewer.diagrams.net/#G1LamqBoI-SAvOp43Ts62jz7dbw6nxTtEm'],
    ['SD-04 Loan sync', 'https://viewer.diagrams.net/#G1OAbUvPKWQ73EO2BFPI2G1VZAH5_XakoQ'],
    ['DFD context and level 0', 'https://viewer.diagrams.net/#G1XCqc58YsbLtHxBL4OQ2ZmomT25Hsi2yI'],
    ['DFD level 1', 'https://viewer.diagrams.net/#G1eSY9iLenP-Z1apojk9sdbRlWssLudJgV'],
    ['B.13a to B.13e Level 2 DFDs and process decomposition', 'Files 21 to 25 in https://github.com/hamxa296/Tally/tree/main/tools/doc-builders/srs/diagrams/drawio'],
    ['B.14 ER diagram', 'https://viewer.diagrams.net/#G14AZiV0EBuWOSG48p1op48i_omW4Nam-_'],
    ['B.15 High-level architecture', 'https://viewer.diagrams.net/#G1kxkG3cfV4U9susmg5U-k_4QSbm5fWZk0'],
    ['B.16 Component diagram', 'https://viewer.diagrams.net/#G1kDn1kG5rhesO_hIr4joUDdhXaAUWN2n_'],
    ['B.17 Deployment diagram', 'https://viewer.diagrams.net/#G1VxSgXoQtqx87_0Rsqjy6KPbmpNNjX6pm'],
    ['B.18 Linked inbox states', 'https://viewer.diagrams.net/#G1sZnTdaEGEaAR43ffFacANh0sFmQjpKeJ'],
  ]),
  h2('H.2 All sources'),
  table([2400, 3300, 3326], [
    ['Item', 'What it is', 'Where'],
    ['Source code', 'Backend, frontend and tests', 'https://github.com/hamxa296/Tally'],
    ['Analysis and design models (Figures B.1 to B.18, with B.2a, B.2b and B.13a to B.13e)', 'UML and data flow diagrams as draw.io files, with the scripts that generate them', 'tools/doc-builders/srs/diagrams/drawio/ (open at app.diagrams.net or in draw.io Desktop)'],
    ['Figure images', 'PNG exports that this document embeds', 'tools/doc-builders/srs/diagrams/uml/'],
    ['Low-fidelity wireframes (Figures 3.1 and 3.2)', 'Six mobile screens as draw.io files (11 and 12)', 'tools/doc-builders/srs/diagrams/drawio/'],
    ['Final user interface (Figures 3.3 to 3.5)', 'Figma file "Tally Wireframes", page "Final UI" (editable frames, text and icon components, made-up data); the same eleven screens (nine phone, two desktop) as editable SVG files', 'https://www.figma.com/design/AjHrrbuxIHezjbj7fkpqSC/Tally-Wireframes and design/final-ui/svg/'],
    ['Final UI pictures', 'PNG exports of those screens, used in Figures 3.3 to 3.5', 'tools/doc-builders/srs/diagrams/ui/ and design/final-ui/'],
    ['Earlier hi-fi design', 'Hi-fi screens from the design week (superseded by the final UI)', 'Figma page "Hi-fi design"; design/hifi-svg/'],
    ['Questionnaire responses (QST-01)', '64 responses, respondent emails removed', 'docs/04-elicitation/survey/'],
    ['Document builders', 'Scripts that generate this SRS, the Scope Change Log and the elicitation documents', 'tools/doc-builders/'],
    ['Live application', 'Web app and API', 'https://tally-web-eta.vercel.app and https://tally-api-xi.vercel.app'],
  ]),
);

const doc = new Document({
  creator: 'Group 3', title: 'Tally Software Requirements Specification',
  styles: {
    default: { document: { run: { font: FONT, size: 22 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 32, bold: true, color: '1F3864' }, paragraph: { spacing: { before: 240, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 26, bold: true, color: '2F5496' }, paragraph: { spacing: { before: 260, after: 120 }, keepNext: true, outlineLevel: 1 } },
      { id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 22, bold: true, color: '404040' }, paragraph: { spacing: { before: 160, after: 80 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering: {
    config: [
      { reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      ...numRefs.map(r => ({ reference: r, levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] })),
    ],
  },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } }, titlePage: true },
    headers: { first: new Header({ children: [new Paragraph({ children: [] })] }), default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: 'Software Requirements Specification | Tally', size: 18, color: '808080', font: FONT })] })] }) },
    footers: { first: new Footer({ children: [new Paragraph({ children: [] })] }), default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: 'Tally | ', size: 18, color: '808080', font: FONT }), new TextRun({ children: [PageNumber.CURRENT], size: 18, color: '808080', font: FONT })] })] }) },
    children: C,
  }],
});

const out = path.join(process.env.OUT || '.', 'SRS-v3.7.docx');
Packer.toBuffer(doc).then(buf => { fs.writeFileSync(out, buf); console.log('reqs', allReqs.length); });
