// E2E-Verifikation „Code-Viewer statt JSON-Editor im Daten-Tab" (§18.10) im
// TEST-Container. Aufruf (aus app/frontend):
//   NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules \
//     node e2e-code-viewer.cjs
//
// Geprüft wird die Oberfläche:
//   1. Code-Objekt mit data.pfad  → Daten-Tab zeigt Monospace-Code-Viewer
//      (Sprach-Label, Pfad-Info, echter Dateiinhalt) statt JSON-Editor
//   2. Code-Objekt mit data.code  → Viewer zeigt das Snippet
//   3. Nicht-Code-Objekt          → weiterhin der JSON-Daten-Editor
//   4. „Code speichern" schreibt (Roundtrip über GET /code)
//   5. Kein Konsolenfehler während des Durchlaufs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'
const PROJEKT = 'E2E Code-Viewer §18.10'

const fehler = []
let schritt = 0
function ok(bedingung, text) {
  schritt++
  console.log(`${bedingung ? '  ok  ' : ' FAIL '} ${schritt}. ${text}`)
  if (!bedingung) fehler.push(text)
}

async function api(method, pfad, body) {
  const r = await fetch(BASE + pfad, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  return r.status === 204 ? null : r.json()
}

;(async () => {
  // --- Wegwerf-Projekt aufräumen/anlegen ----------------------------------
  for (const o of (await api('GET', '/api/objekte')).filter(
    o => o.title === PROJEKT && o.parent === null)) {
    await api('DELETE', `/api/objekte/${o.id}`)
  }
  const idee = await api('POST', '/api/objekte', {
    type: 'idee', title: PROJEKT,
    beschreibung: 'Wegwerf-Projekt des E2E-Tests (wird am Ende gelöscht).',
  })
  // 1) Datei-Objekt: verweist auf app/backend/config.py
  const datei = await api('POST', '/api/objekte', {
    type: 'code', title: 'config.py (Datei)', parent: idee.id,
    data: { pfad: 'backend/config.py', sprache: 'python' },
  })
  // 2) Snippet-Objekt
  const snippet = await api('POST', '/api/objekte', {
    type: 'code', title: 'Snippet', parent: idee.id,
    data: { code: "print('hallo snippet')", sprache: 'python' },
  })
  // 3) Nicht-Code-Objekt: Prozess
  const prozess = await api('POST', '/api/objekte', {
    type: 'prozess', title: 'Antrag', parent: idee.id,
    data: { schritt: 1 },
  })

  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1680, height: 1050 } })
  const konsolenfehler = []
  page.on('console', m => { if (m.type() === 'error') konsolenfehler.push(m.text()) })
  page.on('pageerror', e => konsolenfehler.push(String(e)))

  /** Objekt im Canvas anklicken und den Daten-Tab öffnen. */
  async function objektOeffnen(titel) {
    await page.locator('.react-flow__node').filter({ hasText: titel })
      .first().click()
    await page.waitForTimeout(600)
    await page.getByTestId('tab-daten').click()
    await page.waitForTimeout(400)
  }

  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1800)

  // --- Projekt im Dashboard öffnen ----------------------------------------
  const karte = page.locator(`text=${PROJEKT}`).first()
  ok(await karte.count() >= 1, 'Projektkarte im Dashboard vorhanden')
  await karte.click()
  await page.waitForTimeout(1600)
  // Kinder sichtbar machen
  await page.getByRole('button', { name: '⊕ Alles' }).first().click()
  await page.waitForTimeout(1400)
  const knoten = await page.locator('.react-flow__node').allInnerTexts()
  ok(knoten.some(t => t.includes('config.py (Datei)')),
     `Code-Objekt im Canvas sichtbar (${knoten.length} Knoten)`)

  // ---------- 1) Datei-Objekt: Code-Viewer ---------------------------------
  await objektOeffnen('config.py (Datei)')
  const viewer = page.getByTestId('code-viewer')
  await viewer.waitFor({ timeout: 15000 })
  ok(true, 'Code-Viewer erscheint im Daten-Tab (textarea)')

  const inhalt = await viewer.inputValue()
  const erwartet = await (await fetch(BASE + `/api/objekte/${datei.id}/code`)).json()
  ok(inhalt.length > 100 && inhalt === erwartet.code,
     `Viewer zeigt den echten Dateiinhalt (${inhalt.length} Zeichen)`)
  ok(inhalt.includes('APP_DIR') || inhalt.includes('Path'),
     'Dateiinhalt ist der von backend/config.py (APP_DIR/Path enthalten)')

  const sprache = await page.getByTestId('code-sprache').textContent()
  ok(/python/i.test(sprache || ''), `Sprache-Label zeigt python („${(sprache || '').trim()}")`)
  const pfadInfo = await page.getByTestId('code-pfad').textContent()
  ok(/backend\/config\.py/.test(pfadInfo || ''),
     `Pfad-Info sichtbar („${(pfadInfo || '').trim()}")`)
  ok(await page.getByTestId('code-speichern').isVisible(), '„Code speichern"-Button vorhanden')

  // JSON-Editor darf bei Code-Objekten NICHT erscheinen
  const jsonBtn = page.getByText('Daten speichern', { exact: false })
  ok(await jsonBtn.count() === 0, 'JSON-Editor („Daten speichern") ist bei code-Objekten ersetzt')

  // ---------- 2) Snippet-Objekt -------------------------------------------
  await objektOeffnen('Snippet')
  await page.getByTestId('code-viewer').waitFor({ timeout: 15000 })
  const snip = await page.getByTestId('code-viewer').inputValue()
  ok(snip === "print('hallo snippet')", `Snippet-Modus: data.code wird angezeigt („${snip}")`)

  // ---------- 3) Nicht-Code-Objekt: JSON-Editor bleibt ---------------------
  await objektOeffnen('Antrag')
  await page.getByText('Daten speichern', { exact: false }).first().waitFor({ timeout: 15000 })
  ok(await page.getByTestId('code-viewer').count() === 0,
     'Prozess-Objekt zeigt weiterhin den JSON-Daten-Editor (kein Code-Viewer)')

  // ---------- 4) Speichern-Roundtrip --------------------------------------
  await objektOeffnen('config.py (Datei)')
  const v2 = page.getByTestId('code-viewer')
  await v2.waitFor({ timeout: 15000 })
  const original = await v2.inputValue()
  await v2.fill(original + '\n# E2E-MARKER\n')
  await page.getByTestId('code-speichern').click()
  await page.waitForTimeout(1200)
  const nachher = await api('GET', `/api/objekte/${datei.id}/code`)
  ok(nachher.code.endsWith('# E2E-MARKER\n'),
     '„Code speichern" schreibt über PUT /code (Roundtrip bestätigt)')
  // aufräumen: Datei zurückschreiben
  await api('PUT', `/api/objekte/${datei.id}/code`, { code: original })

  ok(konsolenfehler.length === 0,
     `keine Konsolenfehler${konsolenfehler.length ? ': ' + konsolenfehler.join(' | ') : ''}`)

  await browser.close()

  // Wegwerf-Projekt entfernen
  await api('DELETE', `/api/objekte/${idee.id}`)

  console.log(`\n${fehler.length === 0 ? 'ALLE SCHRITTE OK' : 'FEHLER: ' + fehler.length}`)
  process.exit(fehler.length === 0 ? 0 : 1)
})().catch(e => { console.error('ABBRUCH:', e); process.exit(2) })
