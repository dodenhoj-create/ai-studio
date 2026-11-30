// e2e/journeys/09_settings.spec.ts
// Journey 9: ProfilePage & ApiKeys (Key erstellen & widerrufen).
//
// Deterministische Assertions:
//   - ProfilePage rendert mit Profilkarte
//   - ApiKeys-Tabelle sichtbar
//   - Neuer API-Key Dialog oeffnet, Erstellen zeigt Key einmalig an
//   - Loeschen entfernt den Key aus DOM

import { test, expect } from '../fixtures/eam-fixture';

test.describe('Journey 9: Settings', () => {
  test('ProfilePage rendert mit Profil-Daten', async ({ authedPage }) => {
    await authedPage.goto('/#/settings/profile');
    await authedPage.waitForLoadState('domcontentloaded');

    // Profilseite hat eine Kopfzeile mit Zurueck-Button
    // Use first() to avoid strict mode violation (multiple matches)
    const header = authedPage.locator('div:has-text("👤 Profil")').first();
    await expect(header).toBeVisible({ timeout: 10_000 });

    // Profilkarte sollte Name/E-Mail enthalten (Test-User: admin@test.com)
    const profileText = authedPage.locator('[style*="max-width"]:has(#div)');
    // Fallback: pruefe ob E-Mail auf der Seite steht
    const body = authedPage.locator('body');
    await expect(body).toContainText('admin@test.com');
  });

  test('ApiKeys: erstellen + anzeigen + widerrufen', async ({ authedPage }) => {
    await authedPage.goto('/#/settings/api-keys');
    await authedPage.waitForLoadState('domcontentloaded');

    // Tabelle sichtbar
    const tabelle = authedPage.getByTestId('api-keys-tabelle');
    await expect(tabelle).toBeVisible({ timeout: 10_000 });

    // Neuer Key Dialog oeffnen
    const neuerBtn = authedPage.getByTestId('neuer-api-key-btn');
    await neuerBtn.click();
    const dialog = authedPage.getByTestId('neuer-api-key-dialog');
    await expect(dialog).toBeVisible();

    // Eindeutiger Name pro Lauf (idempotent, keine Kollisionen)
    const keyName = `E2E-Key-${Date.now()}`;

    // Name eingeben
    const nameInput = dialog.locator('input[type="text"]');
    await nameInput.fill(keyName);

    // Erstellen abschicken
    const erstellenBtn = dialog.locator('button:has-text("Key erstellen")');
    await erstellenBtn.click();

    // Show-Once Dialog mit Klartext-Key
    const showOnce = authedPage.getByTestId('api-key-show-once');
    await expect(showOnce).toBeVisible({ timeout: 15_000 });
    const klartext = authedPage.getByTestId('api-key-klartext');
    await expect(klartext).toBeVisible();
    const keyValue = await klartext.inputValue();
    expect(keyValue.length).toBeGreaterThan(10);

    // Key in Tabelle finden
    await authedPage.locator('button:has-text("Fertig")').click();
    await expect(showOnce).toBeHidden();

    // Warten bis Tabelle aktualisiert
    await authedPage.waitForTimeout(500);
    const tabelleAkt = authedPage.getByTestId('api-keys-tabelle');
    await expect(tabelleAkt).toContainText(keyName);

    // Key loeschen (widerrufen) - suche nach dem 'Löschen' Button in der Zeile des Keys
    const zeile = tabelleAkt.locator(`tr:has-text("${keyName}")`).first();
    const loeschBtn = zeile.locator('button:has-text("Löschen")');
    await expect(loeschBtn).toBeVisible({ timeout: 5_000 });
    await loeschBtn.click();

    const loeschDialog = authedPage.getByTestId('api-key-loeschen-dialog');
    await expect(loeschDialog).toBeVisible();
    const endgueltigBtn = loeschDialog.locator(
      'button:has-text("Endgültig löschen")',
    );
    await endgueltigBtn.click();

    // Warte bis Dialog sich geschlossen hat und Tabelle neu geladen wurde
    await expect(loeschDialog).toBeHidden({ timeout: 5_000 });
    await authedPage.waitForTimeout(1_000);

    // Key muss aus DOM entfernt sein
    const tabelleNach = authedPage.getByTestId('api-keys-tabelle');
    await expect(tabelleNach).not.toContainText(keyName, {
      timeout: 5_000,
    });
  });
});
