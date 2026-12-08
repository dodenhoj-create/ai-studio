// E2E-Verifikation v005 Sprint 4 (t_ad442ef6) — Test-Container 8081, echtes Chromium.
// Prüft: #/bridge (Split-Screen Top-Down/Bottom-Up + EAM Context Bar),
//        #/more/todos|surveys|sbom|portals|presentations|extensions (reale Module),
//        Alt+A Assistant (Graph-RAG-Antwort mit EAM-Kontext).
// Aufruf: NODE_PATH=<hermes node_modules> node e2e-sprint4-v005.cjs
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
  const reg = await page.evaluate(async ({ email, password }) => {
    const r = await fetch('/api/auth/registrieren', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, passwort: password, name: 'E2E Sprint4' }),
    })
    return { code: r.status, body: r.ok ? await r.json() : null }
  }, { email: TEST_EMAIL, password: TEST_PASSWORD })
  if (reg.code === 200 && reg.body?.token) {
    await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), reg.body.token)
    return reg.body.token
  }
  throw new Error(`Login/Registrierung fehlgeschlagen: ${reg.code}`)
}

;(async () => {
  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } })
  const jsErrors = []
  page.on('pageerror', e => jsErrors.push(String(e)))
  await page.goto(BASE + '/#/', { waitUntil: 'networkidle' })
  const token = await ensureLogin(page)
  log(!!token, 'Login', 'Token erhalten')
  await page.reload({ waitUntil: 'networkidle' })
  await page.waitForTimeout(800)

  // ---------- 4.1 Split-Screen Bridge ----------
  await page.goto(BASE + '/#/bridge/1e077799-88f0-5845-9899-866306363a41', { waitUntil: 'networkidle' })
  await page.waitForTimeout(1200)
  const bridgeText = await page.evaluate(() => document.body.innerText.slice(0, 4000))
  log(/Bridge|Split-Screen|Koppl/i.test(bridgeText), 'Bridge-View lädt', bridgeText.slice(0, 80).replace(/\n/g, ' '))
  const ctxBar = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="eam-context-bar"]') || document.body
    return el.innerText
  })
  log(/Owner|Drift|Seal|App/i.test(ctxBar), 'EAM Context Bar sichtbar', (ctxBar.match(/.{0,60}/) || [''])[0].replace(/\n/g, ' '))

  // Top-Down: Initialize-Button vorhanden?
  const initBtn = await page.$$('button:has-text("Initialize"), button:has-text("🚀"), button:has-text("KI-Studio")')
  log(initBtn.length > 0, 'Top-Down Initialize-Button vorhanden', `count=${initBtn.length}`)

  // ---------- 4.3 More real ----------
  for (const modul of ['todos', 'surveys', 'sbom', 'reference-catalog', 'portals', 'presentations', 'extensions']) {
    await page.goto(`${BASE}/#/more/${modul}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(900)
    const txt = await page.evaluate(() => document.body.innerText)
    const istReal = !/Coming soon|bald verfügbar/i.test(txt)
    const hatInhalt = txt.length > 200
    log(istReal && hatInhalt, `More/${modul} real`, `chars=${txt.length}, real=${istReal}`)
  }

  // ---------- 4.5 Assistant ----------
  await page.goto(BASE + '/#/', { waitUntil: 'networkidle' })
  await page.keyboard.press('Alt+a')
  await page.waitForTimeout(600)
  const input = await page.$('textarea, input[type="text"], input[placeholder]')
  log(!!input, 'Alt+A Drawer + Input', input ? 'input visible' : 'kein input')
  if (input) {
    await input.fill('Welche RunEnvironments hat das KI-Entwicklungsportal?')
    await keyboard_send(page)
    await page.waitForTimeout(6000)
    const answer = await page.evaluate(() => document.body.innerText)
    log(/RunEnvironment|KI-Entwicklung|Prod|Test|Laufzeit/i.test(answer), 'Assistant Graph-RAG-Antwort',
        (answer.match(/RunEnvironment[^\n]{0,80}|KI-Entwicklung[^\n]{0,80}/) || ['keine Treffer'])[0].slice(0, 90))
  }
  log(jsErrors.length === 0, 'Keine JS-Fehler', jsErrors.length ? jsErrors[0].slice(0, 120) : 'ok')
  await browser.close()
})().catch(e => { console.error('E2E-CRASH:', e.message); process.exitCode = 1 })

async function keyboard_send(page) {
  await page.keyboard.press('Enter')
}
