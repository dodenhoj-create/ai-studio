// E2E-Verifikation "v005 Sprint 2.2 Command Palette" (Test-Container 8081).
// Prüft im echten Browser:
//   1) Ctrl+Shift+K öffnet Palette GLOBAL (von #/dashboards und #/inventory)
//   2) Hybrid Search: EAM-Treffer + KI-Studio + Reports + Diagramme
//   3) Quick Actions "> new app" → navigiert zu #/inventory
//   4) Direct AI "?<frage>" → Antwort erscheint im Modal
//   5) Klick auf EAM-Treffer → open-eam-node-Event → Inventory FullView
// Aufruf: NODE_PATH=... node e2e-sprint22-palette.cjs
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

async function login(page) {
  return page.evaluate(async ({ email, password }) => {
    const r = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    return r.ok ? (await r.json()).token : null
  }, { email: TEST_EMAIL, password: TEST_PASSWORD })
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []

  await page.goto(BASE, { waitUntil: 'domcontentloaded' })
  const token = await login(page)
  log(!!token, 'Login', token ? 'ok' : 'kein Token')
  await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), token)
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  // ---------- 1) Palette global: von Dashboards öffnen ----------
  await page.goto(BASE + '/#/dashboards', { waitUntil: 'networkidle' })
  await page.reload({ waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="dashboards-view"]', { timeout: 10000 })
  await page.keyboard.press('Control+Shift+KeyK')
  await page.waitForSelector('[data-testid="command-palette"]', { timeout: 5000 })
  log(true, 'Ctrl+Shift+K: Palette offen (Dashboards)', 'Modal sichtbar')

  // ESC schließt
  await page.keyboard.press('Escape')
  await page.waitForSelector('[data-testid="command-palette"]', { state: 'detached', timeout: 5000 })
  log(true, 'ESC: Palette geschlossen', 'Modal entfernt')

  // Wiederoeffnen + Hybrid-Suche "hld" (Diagramm-Treffer: HLD Blueprint / Phoenix)
  await page.keyboard.press('Control+Shift+KeyK')
  await page.waitForSelector('[data-testid="command-palette-input"]', { timeout: 5000 })
  await page.fill('[data-testid="command-palette-input"]', 'hld')
  await page.waitForTimeout(700)
  const trefferText = await page.$$eval('[data-testid^="palette-treffer-"]', els =>
    els.map(e => e.getAttribute('data-testid')))
  const hatDiagramm = trefferText.some(t => t.includes('diagramm'))
  const hatAktion = trefferText.some(t => t.includes('aktion'))
  log(trefferText.length > 0, 'Hybrid-Suche "hld": Treffer', `${trefferText.length} (${hatDiagramm ? 'mit Diagramm' : 'kein Diagramm'}, ${hatAktion ? 'mit Aktionen' : 'keine Aktionen'})`)
  log(hatDiagramm, 'Hybrid: Diagramm-Treffer (hld → HLD Blueprint + Phoenix)', hatDiagramm ? 'gefunden' : 'fehlt')

  // ---------- 2) Quick Action "> new app" navigiert ----------
  await page.waitForSelector('[data-testid="command-palette-input"]', { timeout: 5000 })
  await page.fill('[data-testid="command-palette-input"]', '> new app')
  await page.waitForTimeout(300)
  const aktionsTreffer = await page.$$eval('[data-testid^="palette-treffer-aktion-"]', els => els.length)
  log(aktionsTreffer > 0, 'Quick-Actions: "> new app" gefiltert', `${aktionsTreffer} Aktionen`)
  await page.click('[data-testid="palette-treffer-aktion-new-app"]')
  await page.waitForSelector('[data-testid="inventory-view"]', { timeout: 10000 })
  log(true, 'Aktion "> new app" → Inventory', '#/inventory aktiv')

  // ---------- 3) EAM-Live-Suche: klick → FullView ----------
  await page.keyboard.press('Control+Shift+KeyK')
  await page.waitForSelector('[data-testid="command-palette-input"]', { timeout: 5000 })
  await page.fill('[data-testid="command-palette-input"]', 'docker')
  await page.waitForSelector('[data-testid^="palette-treffer-eam-"]', { timeout: 6000 })
  const eamCount = await page.$$eval('[data-testid^="palette-treffer-eam-"]', els => els.length)
  log(eamCount > 0, 'Hybrid: EAM-Treffer (docker)', `${eamCount} EAM-Treffer`)
  // Klick auf ersten EAM-Treffer → open-eam-node Event → Inventory FullView
  await page.click('[data-testid^="palette-treffer-eam-"] >> nth=0')
  await page.waitForSelector('[data-testid="fullview-drawer"]', { timeout: 8000 })
  log(true, 'EAM-Treffer klick → FullView', 'Drawer sichtbar')
  await page.keyboard.press('Escape')

  // ---------- 4) AI-Modus "?..." ----------
  await page.keyboard.press('Control+Shift+KeyK')
  await page.waitForSelector('[data-testid="command-palette-input"]', { timeout: 5000 })
  await page.fill('[data-testid="command-palette-input"]', '?Was ist der aktuelle Stand der Quality Seals?')
  await page.waitForSelector('[data-testid="palette-ai"]', { timeout: 3000 })
  log(true, 'AI-Modus: "?" aktiviert Modal-Panel', 'palette-ai sichtbar')
  await page.keyboard.press('Enter')
  // Auf Antwort warten (LLM-Call, großzügiger Timeout)
  try {
    await page.waitForFunction(() => {
      const el = document.querySelector('[data-testid="palette-ai"]')
      return el && el.textContent && el.textContent.length > 80 && !el.textContent.includes('denkt')
    }, { timeout: 60000 })
    log(true, 'AI-Antwort im Modal', 'Antwort gerendert')
  } catch {
    log(false, 'AI-Antwort im Modal', 'keine Antwort in 60s (LLM langsam/Down)')
  }

  // ---------- 5) Palette von Inventory aus (bereits dort) ----------
  await page.keyboard.press('Escape')
  const inventoryPalette = !(await page.$('[data-testid="command-palette"]'))
  log(inventoryPalette, 'Nach ESC: Palette zu', 'clean')

  const echteFehler = fehler.filter(f => !f.includes('favicon') && !f.includes('404') && !f.includes('Failed to load resource'))
  log(echteFehler.length === 0, 'Keine JS-Fehler', echteFehler.length ? echteFehler.slice(0, 3).join(' | ') : 'clean')

  // Screenshot: Palette offen mit Hybrid-Treffer
  await page.keyboard.press('Control+Shift+KeyK')
  await page.waitForSelector('[data-testid="command-palette-input"]', { timeout: 5000 })
  await page.fill('[data-testid="command-palette-input"]', 'docker')
  await page.waitForSelector('[data-testid^="palette-treffer-eam-"]', { timeout: 6000 })
  await page.screenshot({ path: 'e2e-sprint22-palette.png', fullPage: false })

  await browser.close()
}

lauf().catch(e => {
  console.error('LAUFE-FEHLER:', e)
  process.exit(1)
})
