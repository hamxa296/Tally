import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests drive the real UI against a real backend.
 * Locally: start the API (`uvicorn app.main:app` in backend/) and `npm run dev`, then `npm run e2e`.
 * CI starts both (see .github/workflows/ci.yml).
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:5173', trace: 'retain-on-failure',
    // A fake microphone for the voice-note test (REQ-AI-07); harmless elsewhere.
    launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] },
  },
  projects: [
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
  ],
});
