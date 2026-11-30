// Ad-hoc Phase-2-Verifikation: ECharts-Canvas in Widgets + ReportWidgets eingebettet.
// Läuft NICHT in der CI-Journey — dient nur der Abnahme von Phase 2.
import { test, expect } from '../fixtures/eam-fixture';

test('Phase 2: ECharts-Canvas + Report-Widgets sichtbar, kein Console-Error', async ({ authedPage }) => {
  const consoleErrors: string[] = [];
  authedPage.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });
  authedPage.on('pageerror', (err) => consoleErrors.push(`pageerror: ${err.message}`));

  // ---------- Dashboard 1: ahd-executive (bc-map Report + seal-donut + lifecycle) ----------
  // Response-Listener VOR dem Klick registrieren (der Report-Call feuert beim Mount).
  const bcRespPromise = authedPage.waitForResponse(
    (r) => r.url().includes('/api/eam/reports/bc-map'),
    { timeout: 20_000 },
  );

  await authedPage.goto('/#/dashboards');
  await authedPage.waitForLoadState('domcontentloaded');
  await authedPage.getByTestId('dashboards-tab-predefined').click();
  await authedPage.waitForSelector('[data-testid^="dashboard-karte-"]', { timeout: 15_000 });
  await authedPage.getByTestId('dashboard-karte-ahd-executive').click();
  await authedPage.waitForSelector('[data-testid^="widget-"]', { timeout: 15_000 });

  // ... restliche Assertions für seal/lifecycle laufen parallel, Report-Call kommt dabei an

  // Seal-Breakdown → ECharts Donut-Canvas im Widget
  const sealWidget = authedPage.getByTestId('widget-quality-seal-breakdown');
  await expect(sealWidget).toBeVisible();
  const sealCanvas = sealWidget.locator('canvas');
  await expect(sealCanvas.first()).toBeVisible({ timeout: 10_000 });
  const sealBox = await sealCanvas.first().boundingBox();
  expect(sealBox && sealBox.width > 0 && sealBox.height > 0).toBeTruthy();

  // Lifecycle → ECharts StackedBar-Canvas
  const lifecycleWidget = authedPage.getByTestId('widget-lifecycle-distribution');
  await expect(lifecycleWidget).toBeVisible();
  const lcCanvas = lifecycleWidget.locator('canvas');
  await expect(lcCanvas.first()).toBeVisible({ timeout: 10_000 });

  // Report-Widget bc-map eingebettet (AHD Executive, Konzept §6.1 Row 2)
  const bcReport = authedPage.getByTestId('widget-report-bc-map');
  await expect(bcReport).toBeVisible();
  // Der Listener wurde vor dem Klick registriert — jetzt auf die echte Response warten.
  const bcResp = await bcRespPromise;
  expect(bcResp.status(), 'bc-map Report-Response muss 200 sein').toBe(200);
  const bcCanvas = bcReport.locator('canvas');
  await expect(bcCanvas.first()).toBeVisible({ timeout: 15_000 });
  const bcBox = await bcCanvas.first().boundingBox();
  expect(bcBox && bcBox.width > 0 && bcBox.height > 0).toBeTruthy();
  // Vollansicht-Link vorhanden
  await expect(authedPage.getByTestId('report-widget-bc-map-fullview')).toBeVisible();

  // Zurück zum Katalog
  await authedPage.locator('button:has-text("← Katalog")').click();
  await authedPage.waitForSelector('[data-testid^="dashboard-karte-"]');

  // ---------- Dashboard 2: gehe-app-dataflow (app-portfolio-time Report) ----------
  await authedPage.getByTestId('dashboard-karte-gehe-app-dataflow').click();
  await authedPage.waitForSelector('[data-testid^="widget-"]', { timeout: 15_000 });
  const timeReport = authedPage.getByTestId('widget-report-app-portfolio-time');
  await expect(timeReport).toBeVisible();
  const timeCanvas = timeReport.locator('canvas');
  await expect(timeCanvas.first()).toBeVisible({ timeout: 15_000 });

  // Bento-Grid: 12-Spalten-Layout verifizieren (Desktop >=1440px erwartet 12)
  const grid = authedPage.locator('[data-testid="dashboards-detail-view"] > div[style*="grid-template-columns"]');
  const style = await grid.first().getAttribute('style');
  expect(style).toContain('repeat(');
  const viewport = authedPage.viewportSize();
  if (viewport && viewport.width >= 1440) {
    expect(style).toContain('repeat(12');
  }

  // ---------- Dashboard 4: eu-ai-act-grc (Funnel/Pyramide ECharts) ----------
  await authedPage.locator('button:has-text("← Katalog")').click();
  await authedPage.waitForSelector('[data-testid^="dashboard-karte-"]');
  await authedPage.getByTestId('dashboard-karte-eu-ai-act-grc').click();
  await authedPage.waitForSelector('[data-testid^="widget-"]', { timeout: 15_000 });
  const funnel = authedPage.getByTestId('widget-ai-act-triage-funnel');
  await expect(funnel).toBeVisible();
  const funnelCanvas = funnel.locator('canvas');
  await expect(funnelCanvas.first()).toBeVisible({ timeout: 10_000 });

  // Kein unerwarteter Console-Error (ResizeObserver-Warnungen sind unerheblich)
  const kritisch = consoleErrors.filter(
    e => !/ResizeObserver|favicon|Deprecat/i.test(e),
  );
  expect(kritisch, `Console-Errors: ${kritisch.join(' | ')}`).toHaveLength(0);
});
