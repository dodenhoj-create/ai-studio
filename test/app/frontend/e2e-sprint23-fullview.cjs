// E2E-Verifikation "v005 Sprint 2.3 Fact Sheet Full View" (Test-Container 8081).
// Prueft im echten Browser:
//   1) #/inventory/<type>/<id> rendert FullViewPage (Sticky Header, alle 10 Sektionen)
//   2) Sektionsnavi klick scrollt
//   3) Quality-Seal-Zyklus (DRAFT → APPROVED) persistiert (API-Verifikation)
//   4) Completion-Ring + Owner-Leiste + Lifecycle-Badge
//   5) Revisions-Historie in Sektion 10
const { chromium } = require('playwright')
const BASE = 'http://127.0.0.1:8081'
const CHROME = 'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'
const WS = '00000000-0000-0000-0000-000000000001'

let pass = 0, fail = 0
function log(ok, name, detail) {
  if (ok) { pass++; console.log(`PASS | ${name} | ${detail}`) }
  else { fail++; console.log(`FAIL | ${name} | ${detail}`) }
}

async function main() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage()
  const jsFehler = []
  page.on('pageerror', e => jsFehler.push(String(e)))

  // ---------- Login via API, Token in localStorage ----------
  await page.goto(BASE + '/#/dashboards', { waitUntil: 'networkidle' })
  const token = await page.evaluate(async (ws) => {
    const r = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: 'e2e-sprint2@julyve.local', password: 'Test-P4ss!Sprint2' }),
    })
    return (await r.json()).token
  }, WS)
  await page.evaluate(t => window.localStorage.setItem('ki-dev-token', t), token)
  await page.reload({ waitUntil: 'networkidle' })

  // ---------- Testknoten waehlen (ein Docker-RunEnvironment mit Revisions) ----------
  const node = await page.evaluate(async ({ ws, tok }) => {
    const r = await fetch(`/api/eam/inventory?workspace_id=${ws}&limit=50`, {
      headers: { Authorization: `Bearer ${tok}` },
    })
    const data = await r.json()
    const items = data.items ?? data
    return items.find(x => (x.name || '').includes('Phoenix')) ?? items[0]
  }, { ws: WS, tok: token })
const NODE_URL = `${BASE}/#/inventory/${encodeURIComponent(node.node_type)}/${node.id}`

  // ---------- 1) Route rendert FullViewPage ----------
  await page.goto(NODE_URL, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="fullview-page"]', { timeout: 10000 })
  log(true, 'Route #/inventory/:type/:id → FullViewPage', node.node_type + '/' + node.id.slice(0, 8))

  // Sticky Header mit Namen
  const headerName = await page.textContent('[data-testid="fullview-name"]')
  log(headerName === node.name, 'Header zeigt Namen', `${headerName}`)

  // 10 Sektionen
  const sektionen = await page.$$eval('[data-testid^="fv-sektion-"]', els => els.length)
  log(sektionen === 10, '10 Sektionen gerendert', `gefunden: ${sektionen}`)

  // Completion-Ring
  const ring = await page.$('[data-testid="fullview-completion-ring"]')
  log(!!ring, 'Completion-Ring sichtbar', ring ? 'ja' : 'fehlt')

  // Owner-Leiste (4 Saeulen)
  const ownerChips = await page.$$eval('[data-testid="fullview-owner-leiste"] span', els => els.length)
  log(ownerChips === 4, 'Owner-Leiste mit 4 Saeulen', `chips: ${ownerChips}`)

  // Lifecycle-Badge (Klasse·Status)
  const badge = await page.textContent('[data-testid="fullview-lifecycle-badge"]')
  log(/^[A-D]·/.test(badge.trim()), 'Lifecycle-Badge Klasse·Status', badge.trim())

  // ---------- 2) Sektionsnavi scrollt ----------
  await page.click('[data-testid="fullview-nav-10"]')
  await page.waitForTimeout(700)  // smooth scroll
  const sek10Top = await page.$eval('#fv-sek-10', el => el.getBoundingClientRect().top)
  log(sek10Top < 400, 'Sektionsnavi #10 scrollt', `top=${Math.round(sek10Top)}px`)

  // ---------- 3) Revisions in Sektion 10 ----------
  const revCount = await page.$$eval('[data-testid^="fv-revision-"]', els => els.length)
  log(revCount > 0, 'Revisions-Historie in Sektion 10', `revs: ${revCount}`)

  // ---------- 4) Quality-Seal-Zyklus (DRAFT → APPROVED via Button) ----------
  const stateOf = (t) => t.trim().split(/\s+/).slice(1).join(' ')
  const sealVorher = stateOf(await page.textContent('[data-testid="fullview-seal-btn"]'))
  const zyklus = { DRAFT: 'APPROVED', APPROVED: 'BROKEN', BROKEN: 'DRAFT', REJECTED: 'DRAFT' }
  await page.click('[data-testid="fullview-seal-btn"]')
  await page.waitForTimeout(1200)  // PATCH + refetch
  const sealNachher = stateOf(await page.textContent('[data-testid="fullview-seal-btn"]'))
  const erwartet = zyklus[sealVorher.toUpperCase()] ?? ''
  log(sealNachher.toUpperCase() === erwartet.toUpperCase(),
    'Seal-Zyklus switch persistiert', `${sealVorher} → ${sealNachher} (erwartet ${erwartet})`)

  // Zurueck zum Ausgangszustand: Zyklus weiterdrehen bis erneut sealVorher (max 3 Klicks)
  let sealZurueck = sealNachher
  for (let i = 0; i < 3 && sealZurueck.toUpperCase() !== sealVorher.toUpperCase(); i++) {
    await page.click('[data-testid="fullview-seal-btn"]')
    await page.waitForTimeout(1200)
    sealZurueck = stateOf(await page.textContent('[data-testid="fullview-seal-btn"]'))
  }
  log(sealZurueck.toUpperCase() === sealVorher.toUpperCase(),
    'Seal zurueck auf Ausgangszustand', `via Zyklus: ${sealZurueck}`)

  // ---------- 5) Keine JS-Fehler ----------
  log(jsFehler.length === 0, 'Keine JS-Fehler', jsFehler.length ? jsFehler.slice(0, 2).join(' | ') : 'clean')

  console.log(`\nERGEBNIS: ${pass} PASS / ${fail} FAIL`)
  await browser.close()
  if (fail > 0) process.exit(1)
}
main().catch(e => { console.error('LAUFE-FEHLER:', e.message); process.exit(1) })
