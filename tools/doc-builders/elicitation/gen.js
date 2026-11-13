const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType,
  ShadingType, AlignmentType, HeadingLevel, Header, Footer, PageNumber, LevelFormat, BorderStyle,
} = require('docx');
const { Q, FORM } = require('./elicit');

const FONT = 'Calibri', W = 9026;
const R = (t, b = {}) => (Array.isArray(t) ? t : [t]).map(r => typeof r === 'string' ? new TextRun({ text: r, font: FONT, ...b }) : new TextRun({ font: FONT, ...b, ...r }));
const p = (t, o = {}) => new Paragraph({ spacing: { after: 120 }, alignment: o.align, children: R(t, { italics: o.italics, bold: o.bold, size: o.size }) });
const h1 = t => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = t => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const bl = t => new Paragraph({ numbering: { reference: 'b', level: 0 }, spacing: { after: 60 }, children: R(t) });
const bd = { style: BorderStyle.SINGLE, size: 4, color: '808080' };
const borders = { top: bd, bottom: bd, left: bd, right: bd };
const table = (w, rows) => new Table({
  width: { size: w.reduce((a, c) => a + c, 0), type: WidthType.DXA }, columnWidths: w,
  rows: rows.map((r, i) => new TableRow({ tableHeader: i === 0, cantSplit: true, children: r.map((c, j) => new TableCell({
    width: { size: w[j], type: WidthType.DXA }, borders, margins: { top: 50, bottom: 50, left: 90, right: 90 },
    shading: i === 0 ? { type: ShadingType.CLEAR, color: 'auto', fill: 'D9E2F3' } : undefined,
    children: String(c).split('\n').map(l => new Paragraph({ children: [new TextRun({ text: l, bold: i === 0, size: 19, font: FONT })] })),
  })) })),
});
const cover = (title, sub) => [
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 60 }, children: R('Ghulam Ishaq Khan Institute of Engineering Sciences and Technology', { bold: true, size: 24 }) }),
  p('Software Engineering | BS Artificial Intelligence, 5th Semester | Group 3', { align: AlignmentType.CENTER }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 200, after: 60 }, children: R(title, { bold: true, size: 40 }) }),
  p(sub, { align: AlignmentType.CENTER, italics: true }),
];
const mkDoc = (title, children, nums = []) => new Document({
  creator: 'Group 3', title,
  styles: { default: { document: { run: { font: FONT, size: 22 } } }, paragraphStyles: [
    { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 30, bold: true, color: '1F3864' }, paragraph: { spacing: { before: 300, after: 140 }, keepNext: true, outlineLevel: 0 } },
    { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: { font: FONT, size: 24, bold: true, color: '2F5496' }, paragraph: { spacing: { before: 220, after: 100 }, keepNext: true, outlineLevel: 1 } },
  ] },
  numbering: { config: [
    { reference: 'b', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
    ...nums.map(r => ({ reference: r, levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] })),
  ] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1300, bottom: 1300, left: 1440, right: 1440 } } },
    headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: R(`${title} | Tally`, { size: 18, color: '808080' }) })] }) },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [...R('Tally | ', { size: 18, color: '808080' }), new TextRun({ children: [PageNumber.CURRENT], size: 18, color: '808080', font: FONT })] })] }) },
    children,
  }],
});

// ================= INTERVIEW GUIDE =================
const sections = [
  ['A. Warm-up and background', '2 min', '2.3 User classes', [
    'What year are you in, and do you live in the hostel or at home?',
    'Which bank accounts, wallets or cash do you use day to day? Why more than one?',
    'Where does your money come from each month (family, allowance, job, scholarship)? (Skip if they hesitate.)',
  ]],
  ['B. How you track money now', '3 min', '4.2 Ledger; O1', [
    'Walk me through the last time you checked how much money you had. What did you open, in what order?',
    'How do you work out how much you can actually spend this week?',
    'Have you ever used a notes app, spreadsheet or budgeting app for this? What made you stop (or keep going)?',
    'When you move money between your own accounts, how do you keep that from confusing your records?',
  ]],
  ['C. Reserving money', '2 min', '4.2 Pots; 4.8 Protected pots and commitments', [
    'Do you keep money aside for specific things like mess, fees or savings? How do you remember what is reserved?',
    'Tell me about a time you spent money that was meant for something else. What happened?',
    'If an app locked your savings and asked you to confirm before spending from it, would that help or annoy you?',
  ]],
  ['D. Alerts and capturing transactions', '2 min', '4.3 Email ingestion; 4.4 Import', [
    'Which of your accounts send you email alerts? SMS? App notifications only?',
    'Would you set up a Gmail filter that forwards only your bank alert emails to an app? What would worry you about it?',
    'How many small purchases (under PKR 500) do you think you make in a week?',
  ]],
  ['E. Categorizing and AI suggestions', '3 min', '4.5 Suggestions; 4.6 Review; 4.7 Rules', [
    'If you saw "PKR 500 sent to Ali" in your history, how would you know what it was for?',
    'Do you pay the same people or shops repeatedly? Who or what, roughly?',
    'If the app guessed what each transaction was for, when would you want it to ask you first, and when could it just apply the guess?',
    'How would you feel about an AI model reading the amount, payee and date of your transactions to make those guesses?',
  ]],
  ['F. Friends, loans and limits', '2 min', '4.12 Loans; 4.8 Limits; 4.9 Affordability', [
    'How often do you lend to or borrow from friends? How do you keep track today?',
    'Before a bigger purchase, do you check whether you can afford it? How?',
    'If you went over a spending limit, should the app just warn you, or ask you to confirm?',
  ]],
  ['G. Wrap-up', '1 min', 'Prioritisation; DP-3 pilot', [
    'If Tally could do only one thing really well for you, what should it be?',
    'Would you be willing to try an early version for 15 minutes in the next few weeks?',
  ]],
];
const ig = [...cover('Interview Guide', 'Semi-structured user interviews for requirements elicitation (INT-01 to INT-05)')];
ig.push(
  h1('1. Purpose and Logistics'),
  p('These interviews provide the INT sources cited in the SRS. They check whether the problems and features in the Scope Document are real for students, and uncover requirements we missed.'),
  table([2400, W - 2400], [
    ['Item', 'Plan'],
    ['Participants', '4 to 5 students who use 2 or more accounts or wallets; mix of years and hostel/home'],
    ['Duration', 'About 15 minutes each'],
    ['Format', 'In person or call; one interviewer asks, one takes notes'],
    ['IDs', 'INT-01, INT-02, ... in order of interview (no names in notes)'],
    ['When', 'Week 2, before the SRS is finalised'],
  ]),
  h2('Interviewer tips'),
  ...[
    'Ask about what they actually did last time, not what they would do in theory.',
    'Do not pitch Tally or describe features before section E; it biases answers.',
    'Follow up with "why?" or "can you give an example?" when an answer is short.',
    'Never ask for balances, account numbers or screenshots of real transactions.',
    'Urdu or English is fine; note answers in English.',
  ].map(bl),
  h1('2. Consent Script (read aloud)'),
  p('"We are a GIKI Software Engineering group building Tally, an app that helps students track money across accounts. This 15-minute interview helps us decide what to build. We will not record your name, account details or balances, and you can skip any question or stop at any time. Notes will only be used for our course project. Is that okay with you?"', { italics: true }),
  p('Proceed only if the participant agrees, and tick consent on the note sheet.'),
  h1('3. Questions'),
);
const nums = [];
sections.forEach(([title, time, maps, qs], i) => {
  const ref = 'q' + i; nums.push(ref);
  ig.push(h2(`${title}  (${time})`), p([{ text: 'Feeds: ', bold: true }, maps], { italics: true }));
  qs.forEach(q => ig.push(new Paragraph({ numbering: { reference: ref, level: 0 }, spacing: { after: 60 }, children: R(q) })));
});
ig.push(
  h1('4. Note Sheet (one per interview)'),
  table([2600, W - 2600], [
    ['Field', 'Entry'],
    ['Interview ID', 'INT-0_'],
    ['Date / interviewer / note-taker', ''],
    ['Consent given', 'Yes / No'],
    ['Year; hostel or home', ''],
    ['Accounts and wallets used', ''],
    ['Current tracking method', ''],
    ['Top 3 pain points (their words)', '1.\n2.\n3.'],
    ['Reactions to auto email capture', ''],
    ['Reactions to AI suggestions', ''],
    ['Notable quotes', ''],
    ['Willing to join pilot', 'Yes / No'],
  ]),
  h2('Requirements impact (fill in after the interview)'),
  table([2000, 2200, W - 4200], [
    ['SRS ID', 'Confirms / Changes / New', 'Evidence (short)'],
    ['', '', ''], ['', '', ''], ['', '', ''], ['', '', ''],
  ]),
  p('After all interviews, add each INT ID to the Source column of the SRS requirements it confirms, and log any new or changed requirement.', { italics: true }),
);

// ================= QUESTIONNAIRE DOC =================
const typeName = { top3: 'Checkboxes (max 3)', mc: 'Multiple choice', cb: 'Checkboxes', scale: 'Linear scale 1 to 5', grid: 'Multiple-choice grid', para: 'Paragraph', text: 'Short answer' };
const qd = [...cover('Student Questionnaire', 'Google Form for requirements elicitation (QST-01)')];
qd.push(
  h1('1. How to Publish'),
  table([2400, W - 2400], [
    ['Item', 'Plan'],
    ['Audience', '20 to 30+ students (class groups, hostel groups, society channels)'],
    ['Time to complete', 'About 1 minute, 14 questions (2 optional), 2 pages'],
    ['Open for', 'Week 2 (3 to 4 days)'],
    ['Source ID', 'QST-01; cite as QST-01 (Q<n>) in the SRS'],
  ]),
  p([{ text: 'Fastest way: ', bold: true }, 'open script.google.com, create a new project, paste the contents of "Tally Questionnaire - Google Apps Script.gs" (in the same folder), click Run, and approve the permission prompt. The form is created in your Google Drive and its links are printed in the execution log. Alternatively, type the questions below into Google Forms by hand.']),
  p('After creating it: in Settings, turn off "Collect email addresses" (the last question collects them optionally), and link responses to a Google Sheet for analysis.'),
  h1('2. Questions'),
);
let n = 0; const qrows = [['#', 'Question', 'Type and options', 'Feeds SRS']];
Q.forEach(x => {
  if (x.sec) { qrows.push(['', `Section: ${x.sec}`, x.secDesc || '', '']); return; }
  n++;
  let opts = '';
  if (x.opts) opts = x.opts.join(' / ') + (x.other ? ' / Other' : '');
  if (x.t === 'scale') opts = `1 = ${x.lo} ... 5 = ${x.hi}`;
  if (x.t === 'grid') opts = `Rows:\n- ${x.rows.join('\n- ')}\nColumns: ${x.cols.join(' / ')}`;
  qrows.push([`Q${n}`, x.q + (x.req ? ' *' : '') + (x.help ? `\n(${x.help})` : ''), `${typeName[x.t]}\n${opts}`, x.map]);
});
qd.push(table([600, 3600, 3026, 1800], qrows), p('* = required', { italics: true }));
qd.push(
  h1('3. Analysing Results'),
  ...[
    'Percentages per option for multiple-choice and checkbox questions; median for scales.',
    'Top-3 question: rank features by how many respondents picked them; compare with SRS priorities and record any mismatch.',
    'Cite as QST-01 (Q<n>) next to each requirement the data supports, e.g. "QST-01 (Q8): 72% said it is hard to see their total across accounts" (use your real numbers).',
    'Keep the raw responses sheet private; the optional email column must not appear in reports.',
  ].map(bl),
);

// ================= APPS SCRIPT =================
let first = true;
const js = s => JSON.stringify(s);
const ht = x => x.help ? `.setHelpText(${js(x.help)})` : '';
let gs = `/**
 * Tally - Student Questionnaire (QST-01)
 * Creates the Google Form in your Drive.
 * How to use: script.google.com > New project > paste this file > save (Ctrl+S) > Run createTallyForm > approve permissions.
 * The form's edit and share links appear in the Execution log.
 * Styling (theme colour, header image, font) is set by hand: open the form > palette icon.
 */
function createTallyForm() {
  var form = FormApp.create(${js(FORM.title)});
  form.setDescription(${js(FORM.desc)});
  form.setCollectEmail(false);
  form.setProgressBar(true);
  form.setConfirmationMessage(${js(FORM.confirm)});
  form.setShowLinkToRespondAgain(false);
  form.setAllowResponseEdits(false);
`;
Q.forEach(x => {
  if (x.sec) {
    const d = x.secDesc ? `.setHelpText(${js(x.secDesc)})` : '';
    gs += first ? `  form.addSectionHeaderItem().setTitle(${js(x.sec)})${d};\n` : `  form.addPageBreakItem().setTitle(${js(x.sec)})${d};\n`;
    first = false; return;
  }
  const rq = `${ht(x)}.setRequired(${!!x.req})`;
  const oth = x.other ? '.showOtherOption(true)' : '';
  if (x.t === 'mc') gs += `  form.addMultipleChoiceItem().setTitle(${js(x.q)}).setChoiceValues(${js(x.opts)})${oth}${rq};\n`;
  else if (x.t === 'top3') gs += `  form.addCheckboxItem().setTitle(${js(x.q)}).setChoiceValues(${js(x.opts)}).setValidation(FormApp.createCheckboxValidation().setHelpText('Pick up to 3 please').requireSelectAtMost(3).build())${rq};\n`;
  else if (x.t === 'cb') gs += `  form.addCheckboxItem().setTitle(${js(x.q)}).setChoiceValues(${js(x.opts)})${oth}${rq};\n`;
  else if (x.t === 'scale') gs += `  form.addScaleItem().setTitle(${js(x.q)}).setBounds(1, 5).setLabels(${js(x.lo)}, ${js(x.hi)})${rq};\n`;
  else if (x.t === 'grid') gs += `  form.addGridItem().setTitle(${js(x.q)}).setRows(${js(x.rows)}).setColumns(${js(x.cols)})${rq};\n`;
  else if (x.t === 'para') gs += `  form.addParagraphTextItem().setTitle(${js(x.q)})${rq};\n`;
  else if (x.t === 'text') gs += `  form.addTextItem().setTitle(${js(x.q)})${rq};\n`;
});
gs += `  Logger.log('Edit link: ' + form.getEditUrl());
  Logger.log('Share link: ' + form.getPublishedUrl());
}
`;

const out = (process.env.OUT || '.') + '/';
fs.writeFileSync(out + 'Tally Questionnaire - Google Apps Script.gs', gs);
Promise.all([
  Packer.toBuffer(mkDoc('Interview Guide', ig, nums)).then(b => fs.writeFileSync(out + 'Tally Interview Guide.docx', b)),
  Packer.toBuffer(mkDoc('Student Questionnaire', qd)).then(b => fs.writeFileSync(out + 'Tally Student Questionnaire.docx', b)),
]).then(() => console.log('done, questions:', n));
