// e2e/journeys/01_auth_search.spec.ts
// Journey 1: Login -> Workspace-Pin -> Ctrl+Shift+K Command-Palette -> Suche "SAP"
//
// Deterministische Assertions:
//   - JWT liegt in localStorage['ki-dev-token']
//   - aktiveWorkspaceId liegt in localStorage['ki-dev-active-workspace']
//   - Command-Palette oeffnet sich und findet >0 Treffer fuer 'SAP'
//
// Hinweis (Doc 12 §2.3): Ctrl+Shift+K ist der tatsaechlich implementierte
// Hotkey (siehe App.tsx ~L1794). Ctrl+K allein belegt die Palette NICHT.

import { test, expect } from '../fixtures/eam-fixture';

test.describe('Journey 1: Auth & Search', () => {
  test('Login + Workspace-Pin + Command-Palette findet SAP-Treffer', async ({
    authedPage,
    e2eWorkspaceId,
  }) => {
    // --- localStorage-Pinning validieren (vor erster Navigation)
    await authedPage.goto('/');
    await authedPage.waitForLoadState('domcontentloaded');

    const token = await authedPage.evaluate(() =>
      window.localStorage.getItem('ki-dev-token'),
    );
    expect(token, 'JWT Token muss in localStorage liegen').toBeTruthy();
    expect(token!.length).toBeGreaterThan(20);

    const ws = await authedPage.evaluate(() =>
      window.localStorage.getItem('ki-dev-active-workspace'),
    );
    expect(ws).toBe(e2eWorkspaceId);

    // --- Command-Palette oeffnen (Ctrl+Shift+K)
    await authedPage.keyboard.press('Control+Shift+K');
    const palette = authedPage.getByTestId('command-palette');
    await expect(palette).toBeVisible();

    // --- Suche nach 'SAP'
    const input = authedPage.getByTestId('command-palette-input');
    await input.fill('SAP');

    // Warte, bis Treffer-Liste re-rendered (Hybrid-Search ist async/netzwerk)
    // Warte auf erstes Treffer-Element oder Timeout
    try {
      await authedPage.waitForSelector('[data-testid^="palette-treffer-"]', {
        timeout: 10_000,
      });
    } catch {
      // Fallback: warte noch etwas laenger
      await authedPage.waitForTimeout(2_000);
    }

    const treffer = authedPage.locator('[data-testid^="palette-treffer-"]');
    const anzahl = await treffer.count();
    expect(
      anzahl,
      'Command-Palette sollte mindestens 1 Treffer fuer "SAP" haben',
    ).toBeGreaterThan(0);

    // ESC schliesst Palette
    await authedPage.keyboard.press('Escape');
    await expect(palette).toBeHidden();
  });
});
