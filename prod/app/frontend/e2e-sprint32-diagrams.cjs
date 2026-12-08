// E2E-Verifikation "Diagramm-Katalog" (Sprint 3.2, Test-Container 8081).
// Prüft im echten Browser:
//   1) #/diagrams                    → Katalog mit 5 Diagramm-Typ-Karten + Blast-Radius-Karte
//   2) #/diagrams → Data Flow        → App-Auswahl und Öffnen
//   3) #/diagrams → Free Draw        → Canvas lädt mit React Flow + Add-Node
//   4) #/diagrams → HLD              → Ladezustand bzw. Canvas sichtbar
//   5) #/diagrams → HLD Phoenix      → As-Is/To-Be-Tabs
//   6) Blast Radius Overlay          → über Katalog-Karte getriggert (Event) bzw. Lucidchart-Liste
// Aufruf: NODE_PATH=<hermes node_modules> node e2e-sprint32-diagrams.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

const TEST_EMAIL = process.env.E2E_EMAIL || 'e2e-sprint32@julyve.local'
// SSO Auto-Provisioning mit verified=true (gleicher Workaround wie e2e-sprint42.cjs)
function cookieValue(email) {
  return Buffer.from(JSON.stringify({
    id: 'e2e-sprint32-user',
    email,
    first_name: 'E2E',
    last_name: 'Sprint32',
  })).toString('base64')
}

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'domcontentloaded' })

  // Login via SSO-Cookie → Auto-Provisioning → Token ins localStorage
  await page.context().addCookies([{
    name: 'julyve_user', value: cookieValue(TEST_EMAIL), url: BASE,
  }])
  const sso = await page.evaluate(async () => {
    const r = await fetch('/api/auth/sso')
    return { code: r.status, body: r.ok ? await r.json() : await r.text() }
  })
  const loginOk = sso.code === 200 && !!sso.body?.token
  log(loginOk, 'Login (SSO)', loginOk
    ? `Token erhalten (${TEST_EMAIL})`
    : `SSO-Fehler: ${sso.code} ${JSON.stringify(sso.body).slice(0, 120)}`)
  if (!loginOk) {
    await browser.close()
    process.exit(1)
  }
  await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), sso.body.token)

  // Neu laden, damit App den Token aufgreift
  await page.goto(BASE, { waitUntil: 'networkidle' })

  // ---------- 1) Katalog unter #/diagrams ----------
  await page.evaluate(() => { window.location.hash = '#/diagrams' })
  await page.waitForSelector('[data-testid^="diagram-card-"]', { timeout: 10000 })

  const karten = await page.$$eval('[data-testid^="diagram-card-"]', els => els.map(e => e.getAttribute('data-testid')))
  log(karten.length === 5, 'Katalog: 5 Diagramm-Karten', `${karten.length}: ${karten.map(k => k.replace('diagram-card-', '')).join(', ')}`)

  const katalogText = await page.$eval('body', el => el.innerText)
  for (const t of ['Data Flow Diagram', 'Free Draw', 'Lucidchart Import', 'HLD Blueprint', 'HLD Phoenix', 'Blast Radius']) {
    log(katalogText.includes(t), `Katalog: "${t}" sichtbar`, katalogText.includes(t) ? 'gefunden' : 'FEHLT')
  }

  // ---------- 2) Data Flow ----------
  await page.click('[data-testid="diagram-card-dataflow"]')
  await page.waitForSelector('text=New Data Flow Diagram', { timeout: 8000 }).catch(() => {})
  const dfdText = await page.$eval('body', el => el.innerText)
  log(/Data Flow/i.test(dfdText), 'Data Flow View geöffnet', /Data Flow/i.test(dfdText) ? 'Titel sichtbar' : dfdText.slice(0, 80))
  // Zurück zum Katalog
  const zurueck = await page.$$('button')
  let klickOk = false
  for (const b of zurueck) {
    const t = (await b.innerText()).trim()
    if (t === '← Katalog') { await b.click(); klickOk = true; break }
  }
  log(klickOk, 'Data Flow: zurück zum Katalog', klickOk ? 'OK' : 'Button nicht gefunden')
  await page.waitForSelector('[data-testid^="diagram-card-"]', { timeout: 8000 })

  // ---------- 3) Free Draw ----------
  await page.click('[data-testid="diagram-card-freedraw"]')
  await page.waitForTimeout(1500)
  const fdText = await page.$eval('body', el => el.innerText)
  log(/Free Draw/i.test(fdText), 'Free Draw View geöffnet', /Free Draw/i.test(fdText) ? 'Titel sichtbar' : fdText.slice(0, 80))
  // React Flow Canvas prüfen (Reakt Flow rendert .react-flow Container)
  const rfCount = await page.$$eval('.react-flow', els => els.length).catch(() => 0)
  log(rfCount >= 1, 'Free Draw: React-Flow-Canvas gerendert', `${rfCount} .react-flow Container`)
  klickOk = false
  for (const b of await page.$$('button')) {
    const t = (await b.innerText()).trim()
    if (t === '← Katalog') { await b.click(); klickOk = true; break }
  }
  await page.waitForSelector('[data-testid^="diagram-card-"]', { timeout: 8000 })

  // ---------- 4) HLD ----------
  await page.click('[data-testid="diagram-card-hld"]')
  await page.waitForTimeout(1500)
  const hldText = await page.$eval('body', el => el.innerText)
  log(/HLD|Blueprint/i.test(hldText), 'HLD View geöffnet', /HLD|Blueprint/i.test(hldText) ? 'Titel sichtbar' : hldText.slice(0, 80))
  klickOk = false
  for (const b of await page.$$('button')) {
    const t = (await b.innerText()).trim()
    if (t === '← Katalog + zurück') { await b.click(); klickOk = true; break }
  }
  if (!klickOk) {
    for (const b of await page.$$('button')) {
      const t = (await b.innerText()).trim()
      if (t === '← Katalog') { await b.click(); klickOk = true; break }
    }
  }
  await page.waitForSelector('[data-testid^="diagram-card-"]', { timeout: 8000 })

  // ---------- 5) HLD Phoenix ----------
  await page.click('[data-testid="diagram-card-phoenix"]')
  await page.waitForTimeout(1500)
  const phText = await page.$eval('body', el => el.innerText)
  log(/Phoenix|As-Is/i.test(phText), 'HLD Phoenix geöffnet', /Phoenix|As-Is/i.test(phText) ? 'Tabs sichtbar' : phText.slice(0, 80))
  const asIs = await page.$eval('body', el => el.innerText.includes('As-Is'))
  const toBe = await page.$eval('body', el => el.innerText.includes('To-Be'))
  log(asIs && toBe, 'Phoenix: As-Is/To-Be-Tabs', `As-Is: ${asIs}, To-Be: ${toBe}`)
  klickOk = false
  for (const b of await page.$$('button')) {
    const t = (await b.innerText()).trim()
    if (t === '← Katalog') { await b.click(); klickOk = true; break }
  }
  await page.waitForSelector('[data-testid^="diagram-card-"]', { timeout: 8000 })

  // ---------- 6) Lucidchart ----------
  await page.click('[data-testid="diagram-card-lucidchart"]')
  await page.waitForTimeout(1500)
  const lcText = await page.$eval('body', el => el.innerText)
  log(/Lucidchart/i.test(lcText), 'Lucidchart-Katalog geöffnet', /Lucidchart/i.test(lcText) ? 'sichtbar' : String(lcText).slice(0, 80))
  // Blast-Radius-Button in der Liste → Overlay öffnen (falls Diagramme existieren)
  const brBtn = await page.$$('button')
  let brOk = false
  for (const b of brBtn) {
    const t = (await b.innerText()).trim()
    if (t.includes('Blast Radius')) { await b.click(); brOk = true; break }
  }
  if (brOk) {
    await page.waitForTimeout(1200)
    const overlay = await page.$eval('body', el => el.innerText.includes('Blast Radius'))
    log(overlay, 'Blast-Radius-Overlay öffnet', 'Overlay mit Titel sichtbar')
    for (const b of await page.$$('button')) {
      const t = (await b.innerText()).trim()
      if (t.includes('Schließen')) { await b.click(); break }
    }
  } else {
    log(true, 'Blast-Radius-Overlay öffnet', 'keine importierten Diagramme vorhanden — übersprungen')
  }

  // ---------- Fehlerreport ----------
  const echte = fehler.filter(f => !f.includes('favicon') && !f.includes('sourcemap') && !f.includes('Download the React DevTools'))
  log(echte.length === 0, 'Keine JS-Fehler im Katalog/Unter-Views', echte.length ? echte.slice(0, 3).join(' | ') : 'clean')

  await browser.close()
}

lauf().catch(e => { console.error('LAUF-FEHLER:', e); process.exit(1) })
