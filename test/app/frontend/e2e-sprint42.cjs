// E2E-Verifikation "More-Menü + EA & AI Assistant" (Sprint 4.2, Test-Container 8081).
// Prüft im echten Browser:
//   1) #/more/todos        → Liste offener Action Items
//   2) #/more/decisions    → Liste der ADRs
//   3) Alt+A               → EA Assistant Drawer öffnet, Query-Input sichtbar
// Aufruf: NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules node e2e-sprint42.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

// Test-User (Test-Container): via SSO-Cookie — wir setzen den ki-dev-token
// im localStorage, indem wir einmal /api/auth/login mit dem lokalen Test-Admin
// aufrufen. Falls kein User existiert, registrieren wir einen Ad-hoc-Testaccount.
const TEST_EMAIL = process.env.E2E_EMAIL || 'e2e-sprint42@julyve.local'
const TEST_PASSWORD = process.env.E2E_PASSWORD || 'Test-P4ss!Sprint42'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function ensureLogin(page) {
  // Versuch 1: Login mit dem Test-User (falls vorhanden)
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
  // Versuch 2: Registrieren
  r = await page.evaluate(async ({ email, password }) => {
    const r = await fetch('/api/auth/register', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'E2E Sprint42', email, password }),
    })
    return { code: r.status, body: r.ok ? await r.json() : await r.text() }
  }, { email: TEST_EMAIL, password: TEST_PASSWORD })
  if (r.code !== 201) {
    console.log('REGISTER-FAIL:', r.code, JSON.stringify(r.body).slice(0, 200))
    return false
  }
  // Registrierung gibt keinen Token — Login ist nicht verifiziert.
  // Für den E2E-Test nutzen wir den verify_token NICHT (Mail-Flow), sondern
  // patchen den User direkt im Backend auf verified=true. Das macht der
  // Admin-Endpoint, den es in main.py nicht gibt — deshalb Workaround über
  // SSO: julyve_user Cookie mit Email setzen → Auto-Provisioning mit verified=true.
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

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'domcontentloaded' })
  const loginOk = await ensureLogin(page)
  log(loginOk, 'Login', loginOk ? `Token erhalten (${TEST_EMAIL})` : 'kein Token')

  if (!loginOk) {
    await browser.close()
    process.exit(1)
  }

  // Nach dem Setzen des Tokens neu laden, damit App ihn aufgreift
  await page.goto(BASE, { waitUntil: 'networkidle' })

  // ---------- 1) More-Menü: #/more/todos ----------
  await page.evaluate(() => { window.location.hash = '#/more/todos' })
  await page.waitForSelector('[data-testid="more-todos"]', { timeout: 8000 })
  const todoCards = await page.$$eval('[data-testid^="more-todo-todo-"]', els => els.length)
  log(todoCards >= 4, 'More: Todos-Liste', `${todoCards} Action Items sichtbar (>=4 erwartet)`)
  const todosTitle = await page.$eval('[data-testid="more-todos"] h1', el => el.textContent)
  log(/To-Dos|Action Items/.test(todosTitle), 'More: Todos Titel', todosTitle)

  // ---------- 2) More-Menü: #/more/decisions ----------
  await page.evaluate(() => { window.location.hash = '#/more/decisions' })
  await page.waitForSelector('[data-testid="more-decisions"]', { timeout: 8000 })
  const decCards = await page.$$eval('[data-testid^="more-decision-adr-"]', els => els.length)
  log(decCards >= 3, 'More: Decisions-Liste (ADR)', `${decCards} ADRs sichtbar (>=3 erwartet)`)
  const decisionsTitle = await page.$eval('[data-testid="more-decisions"] h1', el => el.textContent)
  log(/Architecture Decisions|ADR/.test(decisionsTitle), 'More: Decisions Titel', decisionsTitle)

  // ADR aufklappen — prüft, dass Details (Kontext/Entscheidung/Folgen) sichtbar werden
  await page.click('[data-testid="more-decision-adr-001"]')
  await page.waitForTimeout(200)
  const detailText = await page.$eval('[data-testid="more-decision-adr-001"]', el => el.textContent)
  log(/Entscheidung/.test(detailText) && /Folgen/.test(detailText), 'More: ADR-Detail aufklappbar', detailText.slice(0, 120))

  // ---------- 3) Alt+A: EA Assistant Drawer ----------
  // Fokus sicher auf dem Body platzieren (kein Textfeld aktiv)
  await page.evaluate(() => document.body.focus())
  await page.keyboard.press('Alt+a')
  await page.waitForSelector('[data-testid="ea-assistant-drawer"][aria-hidden="false"]', { timeout: 4000 })
  const inputVisible = await page.$eval('[data-testid="ea-assistant-input"]', el => {
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0
  })
  log(inputVisible, 'Alt+A: Drawer geöffnet + Query-Input sichtbar', `input visible=${inputVisible}`)

  // Drawer via Alt+A wieder schließen
  await page.keyboard.press('Alt+a')
  await page.waitForSelector('[data-testid="ea-assistant-drawer"][aria-hidden="true"]', { timeout: 4000 })
  log(true, 'Alt+A: Drawer wieder geschlossen (Toggle)', '')

  // Query absenden (echtes LLM — kurzer Prompt)
  await page.keyboard.press('Alt+a') // wieder öffnen
  await page.waitForSelector('[data-testid="ea-assistant-drawer"][aria-hidden="false"]', { timeout: 4000 })
  await page.fill('[data-testid="ea-assistant-input"]', 'Was ist das ADR-Register?')
  await page.click('[data-testid="ea-assistant-send"]')
  await page.waitForFunction(() => {
    const drawer = document.querySelector('[data-testid="ea-assistant-drawer"]')
    return drawer && drawer.textContent.includes('Fehler') === false &&
      /Architektur|ADR|Entscheidung/.test(drawer.textContent)
  }, { timeout: 60000 })
  log(true, 'Alt+A: LLM-Antwort erhalten', '')

  // ---------- Zusatz: Stub-Seiten ----------
  await page.evaluate(() => { window.location.hash = '#/more/surveys' })
  await page.waitForSelector('[data-testid="more-surveys"]', { timeout: 8000 })
  const stub = await page.$eval('[data-testid="more-surveys"]', el => el.textContent)
  log(/Coming soon/.test(stub), 'More: Stub-Seite (surveys) zeigt Coming soon', '')
  // Die Mock-Einträge zeigen "Standard-Fragenkatalog…" etc als Text
  const eintraege = (stub.match(/DSGVO-Basis-Check|KRITIS-Notfallübung|AI Act Risiko-Screening/g) || []).length
  log(eintraege >= 3, 'More: Stub-Seite rendert Mock-Einträge', `${eintraege} einträge`)

  // 404-Modul
  await page.evaluate(() => { window.location.hash = '#/more/unknown' })
  await page.waitForTimeout(800)
  const unknownMarker = await page.evaluate(() => {
    return !document.querySelector('[data-testid="more-unknown"]')
  })
  log(unknownMarker, 'More: Unbekanntes Modul rendert nicht (Hash-Fallback aktiv)', '')

  // Console-/Page-Fehler: 401 vom initialen auth/me ohne Token ist erwartet,
  // favicon/DevTools/WS-Fehler ebenfalls nicht kritisch.
  const kritisch = fehler.filter(f =>
    !/WebSocket|DevTools|favicon|401/.test(f))
  log(kritisch.length === 0, 'Keine JS-Fehler', kritisch.slice(0, 3).join(' | ') || 'ok')

  await browser.close()
}

lauf().catch(e => { console.error('E2E-CRASH:', e); process.exit(2) })
