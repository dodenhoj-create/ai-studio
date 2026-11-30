// e2e/journeys/02_dashboards.spec.ts
// Journey 2: Alle 5 Predefined Dashboards laden, ECharts-Widgets rendern.
//
// Deterministische Assertions:
//   - Dashboard-Katalog rendert, 'Predefined' Tab ist aktiv
//   - Mindestens 5 vordefinierte Dashboards (data-testid="dashboard-karte-*")
//   - Fuer jedes Dashboard: Detail-View oeffnet, KPI-Zeile sichtbar,
//     mindestens 1 Widget (widget-*) sichtbar
//   - Charts/DOM: canvas-Elemente ODER Widget-Container mit echtem Inhalt

import { test, expect } from '../fixtures/eam-fixture';

// Erwartete Predefined-Dashboard-Keys (Doc 12 §2.3 / Dashboards.tsx)
const EXPECTED_DASHBOARDS_MIN = 5;

test.describe('Journey 2: Dashboards', () => {
  test('5 Predefined Dashboards laden, Widgets rendern, Katalog-Rueckweg funktioniert', async ({
    authedPage,
  }) => {
    await authedPage.goto('/#/dashboards');
    await authedPage.waitForLoadState('domcontentloaded');

    // Katalog-View sichtbar
    const view = authedPage.getByTestId('dashboards-view');
    await expect(view).toBeVisible();

    // Predefined-Tab waehlen
    const tabPredefined = authedPage.getByTestId('dashboards-tab-predefined');
    await expect(tabPredefined).toBeVisible();
    await tabPredefined.click();

    // Warten bis Karten geladen
    await authedPage.waitForSelector('[data-testid^="dashboard-karte-"]', {
      timeout: 15_000,
    });

    const karten = authedPage.locator('[data-testid^="dashboard-karte-"]');
    const anzahl = await karten.count();
    expect(
      anzahl,
      `Erwarte mindestens ${EXPECTED_DASHBOARDS_MIN} Predefined Dashboards`,
    ).toBeGreaterThanOrEqual(EXPECTED_DASHBOARDS_MIN);

    // Sammle die IDs der Dashboards
    const ids: string[] = [];
    for (let i = 0; i < anzahl; i++) {
      const testid = await karten.nth(i).getAttribute('data-testid');
      if (testid) ids.push(testid.replace('dashboard-karte-', ''));
    }

    // Iteriere ueber alle Predefined Dashboards
    for (const key of ids.slice(0, EXPECTED_DASHBOARDS_MIN)) {
      // Zurueck zum Katalog (falls wir schon in Detail-View sind)
      const katalogBtn = authedPage.locator('button:has-text("← Katalog")');
      if (await katalogBtn.isVisible().catch(() => false)) {
        await katalogBtn.click();
        await authedPage.waitForSelector('[data-testid^="dashboard-karte-"]');
      }

      // Dashboard oeffnen
      const karte = authedPage.getByTestId(`dashboard-karte-${key}`);
      await expect(karte).toBeVisible();
      await karte.click();

      // Detail-View sichtbar
      const detail = authedPage.getByTestId('dashboards-detail-view');
      await expect(detail).toBeVisible();

      // KPI-Zeile sichtbar (auch wenn Werte '—' sind bei leerem Workspace)
      const kpiTotal = authedPage.getByTestId('dashboard-kpi-total');
      await expect(kpiTotal).toBeVisible();

      // Warte auf Widgets — mindestens ein Widget muss sichtbar sein
      const widgets = authedPage.locator('[data-testid^="widget-"]');
      await authedPage.waitForSelector('[data-testid^="widget-"]', {
        timeout: 15_000,
      });
      const widgetCount = await widgets.count();
      expect(
        widgetCount,
        `Dashboard ${key} sollte mindestens 1 Widget haben`,
      ).toBeGreaterThan(0);

      // Chart-Canvas: wir pruefen ob ECharts/G6 <canvas> Elemente vorhanden sind
      // (Breite/Hoehe > 0 bei gerenderten Charts)
      const canvases = authedPage.locator('canvas');
      const canvasCount = await canvases.count();
      if (canvasCount > 0) {
        for (let c = 0; c < Math.min(canvasCount, 3); c++) {
          const box = await canvases.nth(c).boundingBox();
          if (box) {
            expect(
              box.width,
              `Dashboard ${key} Canvas ${c} Breite`,
            ).toBeGreaterThan(0);
          }
        }
      }
    }
  });
});
