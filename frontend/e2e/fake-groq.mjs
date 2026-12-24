// A stand-in for Groq in e2e tests: any voice note 'says' one fixed sentence, and a few known sentences
// become actions in the JSON format Tally asks for (REQ-AI-08).
import http from 'node:http';

const replies = {
  'spent 350 on chai from meezan, mess': [{ type: 'spend', amount: 350, account: 'meezan', payee: 'Chai', pot: 'mess' }],
  'lent hassan 500 from meezan': [{ type: 'loan', direction: 'lent', person: 'Hassan', amount: 500, account: 'Meezan' }],
  'chai 120 and lent ali 300': [
    { type: 'spend', amount: 120, payee: 'Chai' },
    { type: 'loan', direction: 'lent', person: 'Ali', amount: 300 },
  ],
  'how much is in mess?': [{ type: 'ask', question: 'pot', pot: 'Mess' }],
  'how did i spend this week': [{ type: 'ask', question: 'breakdown', period: 'week' }],
  'last 2 transactions': [{ type: 'ask', question: 'recent', count: 2 }],
  'put my last payment back in review': [{ type: 'unsort', which: { last: true } }],
  'put the careem one back': [{ type: 'unsort', which: { payee: 'Careem' } }],
  'that should be from savings': [{ type: 'sort', which: { last: true }, pot: 'Savings' }],
  'make a trip pot and move 1000 from mess into it': [
    { type: 'pot', do: 'new', name: 'Trip', account: 'Meezan' },
    { type: 'move', from_pot: 'Mess', to_pot: 'Trip', amount: 1000 },
  ],
  'delete the loan with hassan': [{ type: 'loan_edit', do: 'delete', person: 'Hassan' }],
  'open my pots': [{ type: 'open', page: 'pots' }],
};
/** Half a second of a quiet tone: what the natural voice sends back (8 kHz, 8-bit WAV). */
function tone() {
  const n = 4000, b = Buffer.alloc(44 + n, 128);
  b.write('RIFF', 0); b.writeUInt32LE(36 + n, 4); b.write('WAVEfmt ', 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22);
  b.writeUInt32LE(8000, 24); b.writeUInt32LE(8000, 28); b.writeUInt16LE(1, 32); b.writeUInt16LE(8, 34); b.write('data', 36); b.writeUInt32LE(n, 40);
  for (let i = 0; i < n; i++) b[44 + i] = 128 + Math.round(20 * Math.sin(i / 6));
  return b;
}
http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => (body += c));
  req.on('end', () => {
    res.setHeader('Content-Type', 'application/json');
    if (req.url.endsWith('/audio/transcriptions')) {
      res.end(JSON.stringify({ text: 'lent hassan 500 from meezan' }));
      return;
    }
    if (req.url.endsWith('/audio/speech')) {
      res.setHeader('Content-Type', 'audio/wav');
      res.end(tone());
      return;
    }
    const msgs = JSON.parse(body || '{}').messages ?? [];
    const said = (msgs.at(-1)?.content ?? '').toLowerCase().trim();
    // Review: describing one payment ("sorting ONE bank payment" is in that prompt).
    if ((msgs[0]?.content ?? '').includes('sorting ONE bank payment')) {
      const parts = said.includes('split') ? [
        { type: 'spend', share: 0.5, label: 'Food', pot: 'Mess' },
        { type: 'lent', share: 0.5, person: 'Ali' },
      ] : said.includes('mess') ? [{ type: 'spend', pot: 'Mess', label: 'Food' }] : [];
      res.end(JSON.stringify({ choices: [{ message: { content: JSON.stringify({ reply: '', parts }) } }] }));
      return;
    }
    let actions = replies[said];
    // A follow-up that corrects what is waiting: the whole list comes back, fixed. Tally tells the model what waits.
    if (!actions && said === 'make it 800' && (msgs[0]?.content ?? '').includes("Waiting for the user's yes")) {
      actions = [{ type: 'loan', direction: 'lent', person: 'Hassan', amount: 800, account: 'Meezan', pot: 'Mess' }];
    }
    const content = JSON.stringify(actions ? { reply: '', actions } : { reply: 'I can record spending, loans and moves, or answer questions about your money.', actions: [] });
    res.end(JSON.stringify({ choices: [{ message: { content } }] }));
  });
}).listen(8099, '127.0.0.1');
