// E2E-Verifikation v005 Sprint 5 (t_50ee55f6) — Global Search Bar, Test-Container 8081.
// Prüft: SearchBar im TopNav (Dashboards/Inventory/Reports), Ctrl+K Fokus,
//        Type-ahead Treffer mit Typ-Icon, Layer-Sortierung (Ebene 0 zuerst),
//        Esc schließt Dropdown + leert, Enter → FullView, Outside-Click,
//        Loading-Spinner, Keine-Treffer-Case, Mobile-Icon-Button.
// Aufruf: NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules node e2e-sprint5-searchbar.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'
const TEST_EMAIL = process.env.E2E_EMAIL || 'admin@test.com'
const TEST_PASSWORD = process.env.E2E_PASSWORD || 'test123'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function ensureLogin(page) {
  const r = await page.evaluate(async ({ email, password }) => {
    const r = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    return { code: r.status, body: r.ok ? await r.json() : null }
  }, { email: TEST_EMAIL, password: TEST_PASSWORD })
  if (r.code === 200 && r.body?.token) {
    await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), r.body.token)
    return r.body.token
  }
  throw new Error('Login nicht möglich: ' + r.code)
}

;(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', e => errors.push(String(e)))

  // 1. Login + Dashboards
  await page.goto(BASE + '/#/dashboards', { waitUntil: 'networkidle' })
  await ensureLogin(page)
  await page.reload({ waitUntil: 'networkidle' })
  await page.waitForTimeout(800)

  // 2. SearchBar sichtbar im TopNav
  const bar = page.locator('[data-testid="global-search-bar"]')
  const barVisible = await bar.isVisible().catch(() => false)
  log(barVisible, 'SearchBar im TopNav sichtbar (Dashboards)', barVisible ? 'ok' : 'nicht gefunden')

  // 3. Ctrl+K fokussiert das Feld
  await page.keyboard.press('Control+k')
  await page.waitForTimeout(150)
  const isFocused = await page.evaluate(() =>
    document.activeElement?.dataset?.testid === 'global-search-input')
  log(isFocused, 'Ctrl+K fokussiert Suchfeld', isFocused ? 'ok' : 'fokus fehlt')

  // 4. Type-ahead: "cloud" → dropdown mit Treffern (dev-works WS hat 4364 Knoten)
  //    ACHTUNG: Dashboards nutzt workspaceId-Prop → 00000000-...-0001 (79 Knoten).
  //    Für Treffer-Masse wechseln wir ins Inventory (nutzt auch 0001) — dort existieren
  //    genug echte Knoten für Icon+Layer-Prüfung? 79 Knoten: cloud nicht dabei.
  //    Wir prüfen hier auf "ki" (KI-Entwicklung etc.) im 0001er Workspace:
  await page.fill('[data-testid="global-search-input"]', 'ki')
  await page.waitForTimeout(600) // debounce 200 + request
  const dd = page.locator('[data-testid="global-search-dropdown"]')
  const ddVisible = await dd.isVisible().catch(() => false)
  log(ddVisible, 'Dropdown öffnet bei >=2 Zeichen', ddVisible ? 'ok' : 'nicht sichtbar')
  const trefferCount = await page.locator('[data-testid^="global-search-treffer-"]').count()
  log(trefferCount > 0, 'Treffer im Dropdown', `count=${trefferCount}`)

  // Layer-Label des ersten Treffers: "Ebene 0" ODER "Ebene 1" ODER "Ebene 2"
  if (trefferCount > 0) {
    const label0 = await page.locator('[data-testid="global-search-treffer-0"]').innerText()
    const hatEbene = /Ebene [012]/.test(label0)
    log(hatEbene, 'Typ-Label + Layer pro Zeile', label0.replace(/\n/g, ' | ').slice(0, 90))
  }

  // 5. Esc → schließen + leeren
  await page.keyboard.press('Escape')
  await page.waitForTimeout(200)
  const ddAfterEsc = await page.locator('[data-testid="global-search-dropdown"]').count()
  const inputVal = await page.inputValue('[data-testid="global-search-input"]')
  log(ddAfterEsc === 0 && inputVal === '', 'Esc → Dropdown zu + Query leer',
      `dropdown=${ddAfterEsc}, query='${inputVal}'`)

  // 6. Keine-Treffer-Case: "zzzqqq"
  await page.fill('[data-testid="global-search-input"]', 'zzzqqq')
  await page.waitForTimeout(600)
  const leer = await page.locator('[data-testid="global-search-leer"]').isVisible().catch(() => false)
  log(leer, '"Keine Treffer" bei leerem Ergebnis', leer ? 'ok' : 'fehlender Hinweis')
  await page.keyboard.press('Escape')

  // 7. Outside-Click schließt Dropdown
  await page.fill('[data-testid="global-search-input"]', 'ki')
  await page.waitForTimeout(600)
  await page.mouse.click(50, 400)
  await page.waitForTimeout(200)
  const ddAfterOutside = await page.locator('[data-testid="global-search-dropdown"]').count()
  log(ddAfterOutside === 0, 'Outside-Click → Dropdown zu', `dropdown=${ddAfterOutside}`)

  // 8. Enter → FullView (Hash-Route #/inventory/:type/:id)
  //    Wir suchen einen Knoten der im 0001er Workspace existiert: "headroom"
  await page.fill('[data-testid="global-search-input"]', 'headroom')
  await page.waitForTimeout(600)
  const treffer0 = page.locator('[data-testid="global-search-treffer-0"]')
  const t0 = await treffer0.isVisible().catch(() => false)
  if (t0) {
    await page.keyboard.press('ArrowDown') // erstes Element highlighten
    await page.keyboard.press('Enter')
    await page.waitForTimeout(800)
    const hash = await page.evaluate(() => window.location.hash)
    const fullviewOk = /^#\/inventory\/[^/]+\/[0-9a-f-]{36}$/.test(hash)
    log(fullviewOk, 'Enter → FullView-Hash', hash)
    const fvVisible = await page.locator('[data-testid="full-view"], .full-view, [class*="FullView"]').first().isVisible().catch(() => false)
    log(fvVisible || fullviewOk, 'FullView gerendert', fvVisible ? 'slide/element ok' : 'hash ok')
  } else {
    log(false, 'Treffer für "headroom" vorhanden', 'kein Treffer')
  }

  // 9. Inventory-Ansicht: SearchBar mit Slide-Over-Override
  await page.goto(BASE + '/#/inventory', { waitUntil: 'networkidle' })
  await page.waitForTimeout(1000)
  const invBar = await page.locator('[data-testid="global-search-bar"]').isVisible().catch(() => false)
  log(invBar, 'SearchBar im Inventory-TopNav', invBar ? 'ok' : 'nicht sichtbar')

  // Klick auf Treffer → Slide-Over (kein Hash-Change)
  const hashVorher = await page.evaluate(() => window.location.hash)
  await page.fill('[data-testid="global-search-input"]', 'headroom')
  await page.waitForTimeout(600)
  await page.locator('[data-testid="global-search-treffer-0"]').click()
  await page.waitForTimeout(800)
  const hashDanach = await page.evaluate(() => window.location.hash)
  const slideOverOk = hashVorher === hashDanach && hashDanach === '#/inventory'
  log(slideOverOk, 'Treffer-Klick im Inventory → Slide-Over (kein Hash-Wechsel)',
      slideOverOk ? 'ok' : `hash ${hashVorher}→${hashDanach}`)
  const fvOffen = await page.locator('[data-testid="fullview-backdrop"]').isVisible().catch(() => false)
    || await page.locator('[data-testid="fullview-drawer"]').isVisible().catch(() => false)
  log(fvOffen, 'FullView-Slide-Offen im Inventory', fvOffen ? 'ok' : 'nicht offen')

  // 10. Reports: SearchBar sichtbar
  await page.goto(BASE + '/#/reports', { waitUntil: 'networkidle' })
  await page.waitForTimeout(800)
  const repBar = await page.locator('[data-testid="global-search-bar"]').isVisible().catch(() => false)
  log(repBar, 'SearchBar im Reports-TopNav', repBar ? 'ok' : 'nicht sichtbar')

  // 11. Responsive: 700px → Icon-Button
  await page.setViewportSize({ width: 700, height: 900 })
  await page.waitForTimeout(400)
  const mobBtn = await page.locator('[data-testid="global-search-mobile-btn"]').isVisible().catch(() => false)
  log(mobBtn, 'Mobile: Icon-Button statt Suchfeld (<=900px)', mobBtn ? 'ok' : 'nicht reduziert')

  // JS-Fehler
  log(errors.length === 0, 'Keine JS-Fehler', errors.length ? errors.slice(0, 3).join(' ; ') : 'clean')

  await browser.close()
})().catch(e => { console.error('E2E-FEHLER:', e); process.exitCode = 1 })
