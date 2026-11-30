// e2e/fixtures/eam-fixture.ts
// LeanAI v006 E2E Fixtures (Phase 1 MVP).
//
// Stellt `authedPage` bereit: ein Playwright Page-Objekt mit
//   - injiziertem JWT-Token (localStorage 'ki-dev-token')
//   - gepinnter aktiveWorkspaceId (localStorage 'ki-dev-active-workspace')
//   - X-Workspace-Id Custom-Header fuer alle Requests
//
// Deterministisch: der Token wird VOR dem ersten Request per REST
// (POST /api/auth/login) geholt; kein UI-Login-Formular noetig.
//
// Bekannte Bugs (test.fail()) werden NICHT hier markiert, sondern in der
// jeweiligen Journey (siehe 03_inventory.spec.ts).

import { test as base, expect, type Page } from '@playwright/test';

// ------------------------------------------------------------ Configuration

const E2E_WORKSPACE_ID =
  process.env.E2E_WORKSPACE_ID ?? '00000000-0000-0000-0000-000000000001';

const E2E_USER_EMAIL =
  process.env.E2E_USER_EMAIL ?? 'admin@test.com';

const E2E_USER_PASSWORD =
  process.env.E2E_USER_PASSWORD ?? 'test123';

interface AuthAntwort {
  token: string;
  user: { id?: string; name: string; email: string; role?: string };
}

// ------------------------------------------------------------ Helpers

/** Login via REST und JWT zurueckgeben. Deterministisch, kein UI. */
async function fetchAuthToken(baseURL: string): Promise<string> {
  const resp = await fetch(`${baseURL}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: E2E_USER_EMAIL, password: E2E_USER_PASSWORD }),
  });
  if (!resp.ok) {
    const body = await resp.text();
    throw new Error(
      `[e2e-fixture] Login fehlgeschlagen (${resp.status}): ${body.slice(0, 200)}`,
    );
  }
  const data = (await resp.json()) as AuthAntwort;
  if (!data?.token) {
    throw new Error('[e2e-fixture] Login-Response enthaelt keinen token.');
  }
  return data.token;
}

/** localStorage-State + Header in eine frische Browser-Page injizieren. */
async function pinWorkspaceAndToken(
  page: Page,
  token: string,
  workspaceId: string,
): Promise<void> {
  // Init-Script: localStorage VOR jeder App-JS-Ausfuehrung setzen.
  await page.addInitScript(
    ([tok, ws]) => {
      try {
        window.localStorage.setItem('ki-dev-token', tok);
        window.localStorage.setItem('ki-dev-active-workspace', ws);
      } catch {
        /* ignore */
      }
    },
    [token, workspaceId],
  );

  // Custom-Header fuer ALLE Requests dieser Page.
  await page.setExtraHTTPHeaders({
    'X-Workspace-Id': workspaceId,
    'X-E2E-Run': 'true',
  });
}

// ------------------------------------------------------------ Fixture

type EamFixtures = {
  /** Authentifizierte + workspace-gepinte Page. Bereit fuer sofortige Navigation. */
  authedPage: Page;
  /** Der E2E-Workspace, gegen den getestet wird. */
  e2eWorkspaceId: string;
};

export const test = base.extend<EamFixtures>({
  e2eWorkspaceId: async ({}, use) => {
    await use(E2E_WORKSPACE_ID);
  },

  authedPage: async ({ page, baseURL }, use) => {
    if (!baseURL) throw new Error('[e2e-fixture] baseURL fehlt in Playwright-Config.');
    const token = await fetchAuthToken(baseURL);
    await pinWorkspaceAndToken(page, token, E2E_WORKSPACE_ID);
    await use(page);
  },
});

export { expect };
