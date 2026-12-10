import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  timeout: 90000,
  expect: { timeout: 20000 },
  use: {
    baseURL: 'http://127.0.0.1:8765',
    locale: 'tr-TR', // the tests read the Turkish UI; one test switches to English
    viewport: { width: 1440, height: 900 },
    channel: 'chrome',
    launchOptions: { args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader'] },
    screenshot: 'only-on-failure', trace: 'retain-on-failure',
  },
  webServer: {
    command: '..\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir .. --host 127.0.0.1 --port 8765',
    url: 'http://127.0.0.1:8765/api/health',
    env: { MOCK_LLM: '1', WIREWISE_LEARNED: '0' },
    reuseExistingServer: false,
  },
});
