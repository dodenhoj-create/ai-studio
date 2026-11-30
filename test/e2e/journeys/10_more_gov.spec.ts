// e2e/journeys/10_more_gov.spec.ts
// Journey 10: More-Module rendern ohne Console-Error oder Uncaught PageError.
//
// Deterministische Assertions:
//   - TopNav 'More' Dropdown oeffnet
//   - Alle Sub-Module (To-Dos, Decisions, SBOM, Presentations, Surveys, Reference Catalog)
//     rendern ihre Route ohne JavaScript-Error
//   - Keine Console-Errors, keine Uncaught PageErrors

import { test, expect } from '../fixtures/eam-fixture';

const MORE_MODULES = [
  { key: 'todos', label: 'To-Dos & Action Items', hash: '#/more/todos' },
  { key: 'decisions', label: 'Architecture Decisions', hash: '#/more/decisions' },
  { key: 'sbom', label: 'Software Bill of Materials', hash: '#/more/sbom' },
  { key: 'presentations', label: 'Presentations', hash: '#/more/presentations' },
  { key: 'surveys', label: 'Surveys', hash: '#/more/surveys' },
  { key: 'reference-catalog', label: 'Reference Catalog', hash: '#/more/reference-catalog' },
] as const;

test.describe('Journey 10: More & Governance', () => {
  test('More-Dropdown oeffnet und alle Sub-Module rendern fehlerfrei', async ({
    authedPage,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];

    // Error-Listener registrieren
    authedPage.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    authedPage.on('pageerror', (err) => {
      pageErrors.push(err.message);
    });

    await authedPage.goto('/#/dashboards');
    await authedPage.waitForLoadState('domcontentloaded');

    // More-Dropdown oeffnen
    const moreBtn = authedPage.getByTestId('topnav-more');
    await moreBtn.click();
    const dropdown = authedPage.getByTestId('more-dropdown');
    await expect(dropdown).toBeVisible();

    // Alle Sub-Module nacheinander durchklicken
    for (const mod of MORE_MODULES) {
      const btn = authedPage.getByTestId(`more-${mod.key}`);
      await expect(btn).toBeVisible();
      await btn.click();

      // URL-Hash pruefen
      await expect(authedPage).toHaveURL(new RegExp(`.*${mod.hash.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`));

      // Warte kurz, damit die Route rendern kann
      await authedPage.waitForTimeout(800);

      // Pruefe, ob die Seite nicht leer ist (body hat Inhalt)
      const bodyText = await authedPage.locator('body').textContent();
      expect(bodyText?.length ?? 0).toBeGreaterThan(10);

      // Zurueck zum Dashboard fuer naechsten Klick (nur wenn naechster kommt)
      if (mod !== MORE_MODULES[MORE_MODULES.length - 1]) {
        await authedPage.goto('/#/dashboards');
        await authedPage.waitForLoadState('domcontentloaded');
        await moreBtn.click();
      }
    }

    // Console-Errors und PageErrors duerfen nicht aufgetreten sein
    expect(
      consoleErrors,
      `Console-Errors aufgetreten: ${consoleErrors.join('; ')}`,
    ).toHaveLength(0);
    expect(
      pageErrors,
      `Uncaught PageErrors aufgetreten: ${pageErrors.join('; ')}`,
    ).toHaveLength(0);
  });
});
