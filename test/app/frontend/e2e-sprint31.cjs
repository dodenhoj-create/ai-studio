// E2E-Verifikation "EAM Reports — 28+ LeanIX-Standard-Reports" (Sprint 3.1, Test-Container 8081).
// Prüft im echten Browser:
//   1) #/reports              → Katalog mit >= 28 Report-Karten
//   2) Katalog-Filter           → Suchfeld filtert Karten
//   3) #/reports/app-landscape  → Report-Viewer öffnet, ECharts-Canvas rendert
//   4) Filter-Header im Viewer  → Time-Travel/Lifecycle-Selects sichtbar
//   5) PNG-Export-Button        → vorhanden
// Aufruf: NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules node e2e-sprint31.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

const TEST_EMAIL = process.env.E2E_EMAIL || 'e2e-sprint42@julyve.local'
const TEST_PASSWORD = process.env.E2E_PASSWORD || 'Test-P4ss!Sprint42'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function ensureLogin(page) {
  // Versuch 1: Login mit dem Test-User (sprint42-Account existiert nach früherem Lauf)
  let r = await page.evaluate(async ({ email, password }) => {
    const r = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    return { code: r.status, body: r.ok ? await r.json() : null }
  }, { email: TEST_EMAIL, password: TEST_PASSWORD })
  if (r.code === 200 && r.body?.token) {
    await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), r.body.token)
    return true
  }
  // Versuch 2: SSO-Auto-Provisioning (julyve_user-Cookie → /api/auth/sso)
  const cookieValue = Buffer.from(JSON.stringify({
    id: 'e2e-sprint42-user',
    email: TEST_EMAIL,
    first_name: 'E2E',
    last_name: 'Sprint42',
  })).toString('base64')
  await page.context().addCookies([{
    name: 'julyve_user', value: cookieValue, url: BASE,
  }])
  const sso = await page.evaluate(async () => {
    const r = await fetch('/api/auth/sso')
    return { code: r.status, body: r.ok ? await r.json() : await r.text() }
  })
  if (sso.code !== 200 || !sso.body?.token) {
    console.log('SSO-FAIL:', sso.code, JSON.stringify(sso.body).slice(0, 200))
    return false
  }
  await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), sso.body.token)
  return true
}

// API-Smoke: Katalog-Endpoint direkt (count + Kategorien pruefen)
async function apiKatalog(page) {
  return page.evaluate(async () => {
    const r = await fetch('/api/eam/reports', {
      headers: { Authorization: `Bearer ${localStorage.getItem('ki-dev-token') ?? ''}` },
    })
    if (!r.ok) return { code: r.status, body: null }
    return { code: 200, body: await r.json() }
  })
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []
  // pageerror/console-Listener werden erst NACH ensureLogin registriert
  // (siehe unten) — Pre-Login-401s (sso/baum-Proben) sind kein Testthema.

  await page.goto(BASE, { waitUntil: 'domcontentloaded' })
  const loginOk = await ensureLogin(page)
  log(loginOk, 'Login', loginOk ? `Token erhalten (${TEST_EMAIL})` : 'kein Token')

  if (!loginOk) {
    await browser.close()
    process.exit(1)
  }

  // Fehleraufnahme erst NACH dem Login aktivieren — die Pre-Login-Proben
  // (/api/auth/sso, /api/baum) liefern bewusst 401 und sind kein Testthema.
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  // Echter Reload, damit die App das Token beim Hochfahren liest
  // (goto auf BASE + '/#/reports' waere nur ein Hash-Wechsel ohne Reload).
  await page.reload({ waitUntil: 'networkidle' })

  // ---------- 0) API-Smoke: Katalog ----------
  const kat = await apiKatalog(page)
  log(kat.code === 200 && kat.body?.total >= 28, 'API /api/eam/reports',
    `code=${kat.code} total=${kat.body?.total ?? 'n/a'} kategorien=${kat.body?.kategorien ? Object.keys(kat.body.kategorien).length : 'n/a'}`)

  // ---------- 1) #/reports → Katalog mit >= 28 Karten ----------
  await page.evaluate(() => { window.location.hash = '#/reports' })
  await page.waitForSelector('[data-testid="report-karte-app-landscape"]', { timeout: 10000 })
  await page.waitForTimeout(300)
  const karten = await page.$$eval('[data-testid^="report-karte-"]', els => els.length)
  log(karten >= 28, 'Katalog: 28+ Report-Karten', `${karten} Karten sichtbar`)

  const totalText = await page.evaluate(() => document.body.innerText.match(/(\d+) Reports verfügbar/)?.[1])
  log(Number(totalText) >= 28, 'Katalog: "N Reports verfügbar"', `${totalText ?? 'n/a'} gezeigt`)

  // ---------- 2) Katalog-Suche filtert ----------
  await page.fill('input[placeholder="Report suchen…"]', 'radar')
  await page.waitForTimeout(300)
  const gefiltert = await page.$$eval('[data-testid^="report-karte-"]', els => els.length)
  log(gefiltert > 0 && gefiltert < karten, 'Katalog: Suche "radar" filtert',
    `${gefiltert} von ${karten} Karten`)
  await page.fill('input[placeholder="Report suchen…"]', '')
  await page.waitForTimeout(200)

  // ---------- 3) Report-Karte klicken → Viewer + ECharts-Canvas ----------
  await page.click('[data-testid="report-karte-app-landscape"]')
  await page.waitForSelector('.echarts-for-react canvas', { timeout: 15000 })
  const canvasSize = await page.$eval('.echarts-for-react canvas', el => ({
    w: el.width, h: el.height,
  }))
  log(canvasSize.w > 100 && canvasSize.h > 100, 'Viewer: ECharts-Canvas rendert',
    `canvas ${canvasSize.w}x${canvasSize.h}`)

  const hashOk = await page.evaluate(() => window.location.hash.startsWith('#/reports/app-landscape'))
  log(hashOk, 'Viewer: Deep-Link-Hash', await page.evaluate(() => window.location.hash))

  // ---------- 4) Filter-Header im Viewer ----------
  await page.waitForSelector('select', { timeout: 5000 })
  const selects = await page.$$eval('select', els => els.length)
  log(selects >= 2, 'Viewer: Filter-Header (Time-Travel + Lifecycle)', `${selects} selects`)

  // Lifecycle-Filter ändern → Viewer refetcht (kein Crash)
  await page.selectOption('select >> nth=1', 'ACTIVE')
  await page.waitForTimeout(1500)
  const stillCanvas = await page.$('.echarts-for-react canvas')
  log(!!stillCanvas, 'Viewer: Lifecycle-Filter ohne Crash', 'Canvas nach Filterwechsel vorhanden')

  // ---------- 5) PNG-Export-Button ----------
  const pngBtn = await page.evaluate(() => document.body.innerText.includes('📥 PNG'))
  log(pngBtn, 'Viewer: PNG-Export-Button', pngBtn ? 'vorhanden' : 'fehlt')

  // ---------- 6) Zurück-Button → Katalog ----------
  await page.click('button:has-text("← Zurück")')
  await page.waitForSelector('[data-testid="report-karte-app-landscape"]', { timeout: 5000 })
  log(true, 'Viewer: Zurück → Katalog', 'Karte wieder sichtbar')

  // ---------- 7) Ein weiterer Report-Typ: generic (pie) ----------
  await page.click('[data-testid="report-karte-project-portfolio"]')
  await page.waitForSelector('.echarts-for-react canvas', { timeout: 15000 })
  log(true, 'Viewer: generic-Report rendert (project-portfolio)', 'Canvas vorhanden')

  // ---------- 8) Keine JS-Fehler ----------
  const echteFehler = fehler.filter(f => !f.includes('favicon') && !f.includes('404'))
  log(echteFehler.length === 0, 'Keine JS-Fehler', echteFehler.length ? echteFehler.slice(0, 3).join(' | ') : 'clean')

  // Screenshot als Artefakt
  await page.goto(BASE + '/#/reports', { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid^="report-karte-"]', { timeout: 10000 })
  await page.screenshot({ path: 'e2e-sprint31-catalog.png', fullPage: false })

  await browser.close()
}

lauf().catch(e => {
  console.error('LAUFE-FEHLER:', e)
  process.exit(1)
})
