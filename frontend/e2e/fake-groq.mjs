// A stand-in for Groq in e2e tests: any voice note 'says' one fixed sentence, and a few known sentences become tool calls.
import http from 'node:http';

const replies = {
  'spent 350 on chai from meezan, mess': [['record_spending', { amount: 350, account: 'meezan', payee: 'Chai', pot: 'mess' }]],
  'lent hassan 500 from meezan': [['record_loan', { direction: 'lent', person: 'Hassan', amount: 500, account: 'Meezan' }]],
};
http.createServer((req, res) => {
  let body = '';
  req.on('data', (c) => (body += c));
  req.on('end', () => {
    if (req.url.endsWith('/audio/transcriptions')) {
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({ text: 'lent hassan 500 from meezan' }));
      return;
    }
    const msgs = JSON.parse(body || '{}').messages ?? [];
    const said = (msgs.at(-1)?.content ?? '').toLowerCase().trim();
    const calls = replies[said] ?? [];
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify({ choices: [{ message: {
      content: calls.length ? null : 'Nothing to record.',
      tool_calls: calls.map(([name, args], i) => ({ id: `c${i}`, type: 'function', function: { name, arguments: JSON.stringify(args) } })),
    } }] }));
  });
}).listen(8099, '127.0.0.1');
