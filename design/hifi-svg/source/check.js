// Render SVGs with the real fonts to PNG for visual checks: node check.js out/*.svg
const puppeteer = require(process.env.PUPPETEER || 'puppeteer');
const fs = require('fs'), path = require('path');
const fd = path.resolve('node_modules/@fontsource');
const faces = [400, 500, 600, 700, 800].map(w =>
  `@font-face{font-family:'Plus Jakarta Sans';font-weight:${w};src:url(file://${fd}/plus-jakarta-sans/files/plus-jakarta-sans-latin-${w}-normal.woff2)}`).join('') +
  `@font-face{font-family:'JetBrains Mono';font-weight:400;src:url(file://${fd}/jetbrains-mono/files/jetbrains-mono-latin-400-normal.woff2)}`;
(async () => {
  const b = await puppeteer.launch({ args: ['--no-sandbox', '--allow-file-access-from-files'] });
  const p = await b.newPage();
  for (const f of process.argv.slice(2)) {
    const svg = fs.readFileSync(f, 'utf8');
    const html = `<html><head><style>${faces} body{margin:0;background:#ddd}</style></head><body><div id="d">${svg}</div></body></html>`;
    const tmp = path.resolve('tmp.html'); fs.writeFileSync(tmp, html);
    await p.goto('file://' + tmp); await p.evaluate(() => document.fonts.ready);
    const el = await p.$('#d svg');
    await el.screenshot({ path: f.replace(/\.svg$/, '.png') });
    console.log('ok', f);
  }
  await b.close();
})();
