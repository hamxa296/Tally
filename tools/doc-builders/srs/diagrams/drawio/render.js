// Render .drawio files to PNG using draw.io's own viewer in headless Chrome.
// usage: node render.js out_dir file1.drawio file2.drawio ...
const fs = require('fs'), path = require('path');
const puppeteer = require(process.env.PUPPETEER || 'puppeteer');
(async () => {
  const [outDir, ...files] = process.argv.slice(2);
  const browser = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox', '--allow-file-access-from-files'] });
  const viewer = fs.readFileSync(path.join(__dirname, 'viewer-static.min.js'), 'utf8');
  for (const f of files) {
    const xml = fs.readFileSync(f, 'utf8');
    const page = await browser.newPage(); page.on('console', m => console.log('console:', m.text())); page.on('pageerror', e => console.log('pageerror:', e.message));
    await page.setViewport({ width: 2400, height: 1800, deviceScaleFactor: 2 });
    const cfg = JSON.stringify({ xml, toolbar: '', lightbox: false, nav: false, resize: true, border: 16 }).replace(/&/g, '&amp;').replace(/'/g, '&#39;');
    await page.setContent(`<html><body style="margin:0;background:#fff"><div id="d" class="mxgraph" data-mxgraph='${cfg}'></div></body></html>`);
    await page.addScriptTag({ content: viewer });
    await page.evaluate(() => GraphViewer.processElements());
    await page.waitForSelector('#d svg', { timeout: 20000 });
    await new Promise(r => setTimeout(r, 400));
    const el = await page.$('#d svg');
    const out = path.join(outDir, path.basename(f).replace(/\.drawio$/, '.png'));
    await el.screenshot({ path: out, omitBackground: false });
    console.log('rendered', out);
    await page.close();
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
