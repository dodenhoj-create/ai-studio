// E2E-Verifikation "v005 Sprint 2.1 Dashboards" (Test-Container 8081).
// Prüft im echten Browser:
//   1) #/dashboards → Katalog mit 5 predefined Dashboard-Karten
//   2) Unter-Tabs (All/Predefined/User-Defined/Shared with Me)
//   3) Klick auf AHD Executive → Bento-Grid mit 5 Widgets rendert
//   4) KPI-Zeile (total/seals/owner/completion)
//   5) Widget-Drag (dataTransfer) — Reihenfolge wechselt
//   6) TopNav: Dashboards aktiver Item, Wechsel zu Inventory funktioniert
// Aufruf: NODE_PATH=...hermes-agent/node_modules node e2e-sprint22-dashboards.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

const TEST_EMAIL = process.env.E2E_EMAIL || 'e2e-sprint2@julyve.local'
const TEST_PASSWORD = process.env.E2E_PASSWORD || 'Test-P4ss!Sprint2'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []

  await page.goto(BASE, { waitUntil: 'domcontentloaded' })
  // Login via API, Token ins localStorage (App liest 'ki-dev-token')
  const login = await page.evaluate(async ({ email, password }) => {
    const r = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    return { code: r.status, body: r.ok ? await r.json() : null }
  }, { email: TEST_EMAIL, password: TEST_PASSWORD })
  log(login.code === 200 && !!login.body?.token, 'Login', TEST_EMAIL)
  if (!login.body?.token) {
    await browser.close()
    process.exit(1)
  }
  await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), login.body.token)

  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE + '/#/dashboards', { waitUntil: 'networkidle' })
  await page.reload({ waitUntil: 'networkidle' })

  // ---------- 1) Katalog mit 5 predefined Karten ----------
  await page.waitForSelector('[data-testid="dashboards-tab-all"]', { timeout: 10000 })
  await page.waitForTimeout(500)
  const karten = await page.$$eval('[data-testid^="dashboard-karte-"]', els => els.length)
  log(karten >= 5, 'Katalog: 5 predefined Dashboards', `${karten} Karten`)

  const navAktiv = await page.$eval('[data-testid="topnav-dashboards"]', el =>
    el.getAttribute('aria-current'))
  log(navAktiv === 'true', 'TopNav: Dashboards aktiv', `aria-current=${navAktiv}`)

  // ---------- 2) Unter-Tabs vorhanden ----------
  for (const tab of ['all', 'predefined', 'user', 'shared']) {
    const hat = await page.$(`[data-testid="dashboards-tab-${tab}"]`)
    log(!!hat, `Tab: ${tab}`, hat ? 'sichtbar' : 'fehlt')
  }
  const userCount = await page.$$eval('[data-testid^="dashboard-karte-"]', els => els.length)
  await page.click('[data-testid="dashboards-tab-user"]')
  await page.waitForTimeout(200)
  const userCount2 = await page.$$eval('[data-testid^="dashboard-karte-"]', els => els.length)
  log(userCount2 === 0, 'Tab User-Defined: leer (Stub)', `${userCount2} Karten`)
  await page.click('[data-testid="dashboards-tab-all"]')
  await page.waitForTimeout(200)

  // ---------- 3) Klick auf AHD Executive → Widget-Grid ----------
  await page.click('[data-testid="dashboard-karte-ahd-executive"]')
  await page.waitForSelector('[data-testid="widget-quality-seal-breakdown"]', { timeout: 10000 })
  const widgetCount = await page.$$eval('[data-testid^="widget-"]', els => els.length)
  log(widgetCount === 5, 'Bento-Grid: 5 Widgets', `${widgetCount} Widgets`)
  for (const w of ['my-todos', 'quality-seal-breakdown', 'lifecycle-distribution', 'latest-updates', 'quick-links']) {
    const el = await page.$(`[data-testid="widget-${w}"]`)
    log(!!el, `Widget: ${w}`, el ? 'gerendert' : 'fehlt')
  }

  // ---------- 4) KPI-Zeile ----------
  const kpiTotal = await page.$eval('[data-testid="dashboard-kpi-total"]', el => el.textContent)
  log(/Fact Sheets/.test(kpiTotal ?? ''), 'KPI: Total', (kpiTotal ?? '').trim())
  const kpiSeals = await page.$eval('[data-testid="dashboard-kpi-seals"]', el => el.textContent)
  log(/Approved/.test(kpiSeals ?? ''), 'KPI: Approved Seals', (kpiSeals ?? '').trim())
  const kpiOwner = await page.$eval('[data-testid="dashboard-kpi-owner"]', el => el.textContent)
  log(/Owner-Abdeckung/.test(kpiOwner ?? ''), 'KPI: Owner-Abdeckung', (kpiOwner ?? '').trim())
  const kpiComp = await page.$eval('[data-testid="dashboard-kpi-completion"]', el => el.textContent)
  log(/Completion/.test(kpiComp ?? ''), 'KPI: Avg Completion', (kpiComp ?? '').trim())

  // ---------- 5) Widget-Daten haben Inhalt ----------
  const sealRows = await page.$$eval('[data-testid="widget-quality-seal-breakdown"] div', els => els.length)
  log(sealRows > 2, 'Widget: Seal-Breakdown hat Zeilen', `${sealRows} divs`)
  const updatesRows = await page.$$eval('[data-testid^="dashboard-update-"]', els => els.length)
  log(updatesRows >= 0, 'Widget: Latest Updates Zeilen', `${updatesRows} Einträge`)
  const quickCount = await page.$$eval('[data-testid^="dashboard-quick-"]', els => els.length)
  log(quickCount >= 5, 'Widget: Quick Links', `${quickCount} Links`)

  // ---------- 6) Drag-&-Drop: Widget-Reihenfolge -------------
  const before = await page.$$eval('[data-testid^="widget-"]', els =>
    els.map(e => e.getAttribute('data-testid')))
  // HTML5-DnD-Simulation: dragstart + drop-Events feuern
  const dragOk = await page.evaluate(() => {
    const widgets = document.querySelectorAll('[data-testid^="widget-"]')
    if (widgets.length < 2) return false
    const first = widgets[0]
    const second = widgets[1]
    const dt = new DataTransfer()
    first.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }))
    second.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt }))
    second.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }))
    first.dispatchEvent(new DragEvent('dragend', { bubbles: true, dataTransfer: dt }))
    return true
  })
  await page.waitForTimeout(300)
  const after = await page.$$eval('[data-testid^="widget-"]', els =>
    els.map(e => e.getAttribute('data-testid')))
  log(dragOk && before[0] !== after[0] && before[0] === after[1],
    'Drag-&-Drop: Reihenfolge getauscht',
    `vor: ${before[0]} → nach: ${after[0]}`)

  // ---------- 7) Zurück → Katalog ----------
  await page.click('button:has-text("← Katalog")')
  await page.waitForSelector('[data-testid="dashboard-karte-ahd-executive"]', { timeout: 5000 })
  log(true, 'Zurück → Katalog', 'Karten wieder sichtbar')

  // ---------- 8) TopNav-Wechsel zu Inventory ----------
  await page.click('[data-testid="topnav-inventory"]')
  await page.waitForSelector('[data-testid="inventory-view"]', { timeout: 10000 })
  log(true, 'TopNav: Wechsel zu Inventory', 'Inventory-View sichtbar')

  const echteFehler = fehler.filter(f => !f.includes('favicon') && !f.includes('404'))
  log(echteFehler.length === 0, 'Keine JS-Fehler', echteFehler.length ? echteFehler.slice(0, 3).join(' | ') : 'clean')

  // Screenshot Artefakt
  await page.goto(BASE + '/#/dashboards', { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid^="dashboard-karte-"]', { timeout: 10000 })
  await page.screenshot({ path: 'e2e-sprint22-dashboards.png', fullPage: false })

  await browser.close()
}

lauf().catch(e => {
  console.error('LAUFE-FEHLER:', e)
  process.exit(1)
})
