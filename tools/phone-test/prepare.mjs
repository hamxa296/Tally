// Turns a checkout into the phone test app (docs/05-deployment/Phone-Test-App.md).
// Run by .github/workflows/phone-test.yml on a throwaway copy; never commit its output to a normal branch.
//   PHONE_TEST_API_URL=https://... BUILD_ID=<sha> BUILD_LABEL="PR 32: ..." node tools/phone-test/prepare.mjs
import { copyFileSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const web = join(root, 'frontend');
const LIVE_API = 'tally-api-xi.vercel.app';

const api = new URL(process.env.PHONE_TEST_API_URL || '');
if (api.protocol !== 'https:' || api.pathname !== '/' || api.hostname === LIVE_API) {
  throw new Error('PHONE_TEST_API_URL must be the https address of the test API, with no path, and never the live one');
}
const build = process.env.BUILD_ID;
if (!build) throw new Error('BUILD_ID is missing');
const label = process.env.BUILD_LABEL || build.slice(0, 7);

const json = (path, change) => {
  const data = JSON.parse(readFileSync(path, 'utf8'));
  change(data);
  writeFileSync(path, JSON.stringify(data, null, 2) + '\n');
};
/** Replace text that must be there: a silent miss would ship a test app that quietly behaves like the real one. */
const swap = (path, from, to) => {
  const text = readFileSync(path, 'utf8');
  if (!text.includes(from)) throw new Error(`${path} no longer contains ${from}`);
  writeFileSync(path, text.replace(from, () => to));
};

// Only the test projects (where this branch is Production) build it; the normal projects skip it.
const ignoreCommand = '[ "$VERCEL_ENV" != "production" ]';

json(join(web, 'vercel.json'), (c) => {
  const rule = c.rewrites.find((r) => r.source === '/api/:path*');
  if (!rule) throw new Error('frontend/vercel.json has no /api rewrite');
  rule.destination = `${api.origin}/:path*`;
  c.ignoreCommand = ignoreCommand;
  c.headers.push({ source: '/phone-test.json', headers: [{ key: 'Cache-Control', value: 'no-store' }] });
  c.headers.push({ source: '/(.*)', headers: [{ key: 'X-Robots-Tag', value: 'noindex' }] });
});
json(join(root, 'backend', 'vercel.json'), (c) => {
  c.buildCommand = 'python -m scripts.phone_test';
  c.ignoreCommand = ignoreCommand;
});
json(join(web, 'public', 'manifest.webmanifest'), (m) => { m.name = m.short_name = 'Tally Test'; });

swap(join(web, 'public', 'sw.js'), 'const NEWEST_FIRST = false;', 'const NEWEST_FIRST = true;');
const html = join(web, 'index.html');
swap(html, 'name="apple-mobile-web-app-title" content="Tally"', 'name="apple-mobile-web-app-title" content="Tally Test"');
const safe = (v) => JSON.stringify(v).replace(/</g, '\\u003c');
const live = readFileSync(join(here, 'live.js'), 'utf8').replace('__BUILD__', () => safe(build)).replace('__LABEL__', () => safe(label));
swap(html, '</body>', `<script>\n${live}</script>\n  </body>`);
writeFileSync(join(web, 'public', 'phone-test.json'), JSON.stringify({ build, label }) + '\n');
for (const f of readdirSync(join(here, 'icons'))) copyFileSync(join(here, 'icons', f), join(web, 'public', 'icons', f));

// Last check: nothing the app is built from may still point at the live API.
const scan = (dir) => {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (e.name === 'node_modules' || e.name === 'dist' || e.name.endsWith('.md')) continue;
    const path = join(dir, e.name);
    if (e.isDirectory()) scan(path);
    else if (readFileSync(path, 'utf8').includes(LIVE_API)) throw new Error(`${path} still points at the live API`);
  }
};
scan(web);
console.log(`Phone test app ready: ${label} (${build.slice(0, 7)}) on ${api.origin}`);
