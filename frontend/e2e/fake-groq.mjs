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
};
http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => (body += c));
  req.on('end', () => {
    res.setHeader('Content-Type', 'application/json');
    if (req.url.endsWith('/audio/transcriptions')) {
      res.end(JSON.stringify({ text: 'lent hassan 500 from meezan' }));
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
    // A follow-up that corrects the last draft: the whole list comes back, fixed.
    if (!actions && said === 'actually it was from nayapay' && msgs.length > 2) {
      actions = [{ type: 'spend', amount: 350, account: 'nayapay', payee: 'Chai', pot: 'mess' }];
    }
    const content = JSON.stringify(actions ? { reply: '', actions } : { reply: 'I can record spending, loans and moves, or answer questions about your money.', actions: [] });
    res.end(JSON.stringify({ choices: [{ message: { content } }] }));
  });
}).listen(8099, '127.0.0.1');
