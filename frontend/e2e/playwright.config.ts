import { existsSync } from 'node:fs';
import { defineConfig } from '@playwright/test';

const candidates = process.platform === 'win32'
  ? [
      'C:/Program Files/Google/Chrome/Application/chrome.exe',
      'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    ]
  : [
      '/usr/bin/google-chrome',
      '/usr/bin/chromium',
      '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ];
const executablePath = process.env.PLANTSELECT_E2E_BROWSER || candidates.find(
  (candidate) => existsSync(candidate),
);

export default defineConfig({
  testDir: '.',
  testMatch: '**/*.spec.ts',
  fullyParallel: false,
  workers: 1,
  timeout: 45_000,
  reporter: 'list',
  outputDir: '../node_modules/.cache/plantselect-e2e',
  use: {
    baseURL: process.env.PLANTSELECT_E2E_BASE_URL,
    browserName: 'chromium',
    launchOptions: { executablePath },
    viewport: { width: 1440, height: 900 },
  },
});
