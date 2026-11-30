// e2e/playwright.config.ts
// LeanAI v006 E2E Testsystem — Playwright Basis-Setup (MVP, Phase 1).
//
// Deterministisch, 0 LLM-Tokens während der Ausführung, baseURL zeigt auf
// den Test-Container aistudio-test (Port 8081). NIEMALS gegen :8080
// laufen — der prod-guard in scripts/run_e2e.sh sorgt dafür.
//
// Aufruf lokal (Host):
//   npx playwright test --config=e2e/playwright.config.ts
// Aufruf im playwright_mcp-Container:
//   docker exec -i playwright_mcp npx playwright test --config=/workspace/e2e/playwright.config.ts

import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './journeys',
  outputDir: './results/artifacts',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1, // Mutating-Tests strikt sequenziell (Race-Condition-Schutz)
  reporter: [
    ['list'],
    ['json', { outputFile: './results/latest_report.json' }],
    ['html', { outputFolder: './results/html', open: 'never' }],
  ],
  timeout: 30_000,
  expect: { timeout: 5_000 },

  use: {
    // Test-Container, NICHT Prod (:8080). Prod-Guard in scripts/run_e2e.sh
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:8081',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
    actionTimeout: 10_000,
    navigationTimeout: 20_000,
    // Extra-Header: Mock-Header für Backend-LLM-Fixtures (Phase 2)
    extraHTTPHeaders: {
      'X-E2E-Run': 'true',
    },
  },

  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
