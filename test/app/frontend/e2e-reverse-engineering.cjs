// E2E-Verifikation „Reverse Engineering" (§18.9) im TEST-Container.
// Aufruf (aus app/frontend):
//   NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules \
//     node e2e-reverse-engineering.cjs
//
// Geprüft wird die Oberfläche:
//   1. Import-Button im Header öffnet den Upload-Dialog
//   2. Dialog nennt erlaubte Endungen, lehnt fremde Typen ab, nimmt eine Datei an
//   3. Projektkarte öffnet den Canvas
//   4. „⬆ Abstrahieren"-Button steht im Detail-Panel neben „↓ Verfeinern"
//   5. Links-Tab zeigt die Traceability-Box 🔄 und die Link-Typ-Auswahl
//   6. Kein Konsolenfehler während des Durchlaufs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

const fehler = []
let schritt = 0
function ok(bedingung, text) {
  schritt++
  console.log(`${bedingung ? '  ok  ' : ' FAIL '} ${schritt}. ${text}`)
  if (!bedingung) fehler.push(text)
}

/** Kleiner API-Helfer (der Test bereitet seine Traceability-Daten selbst vor). */
async function api(method, pfad, body) {
  const r = await fetch(BASE + pfad, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  return r.status === 204 ? null : r.json()
}

/** Wegwerf-Projekt mit `ersetzt`-Link anlegen — macht den Test wiederholbar. */
async function vorbereiten() {
  const wurzel = await api('POST', '/api/objekte', {
    type: 'idee', title: 'E2E-Traceability §18.9',
    beschreibung: 'Wegwerf-Projekt des E2E-Tests (wird am Ende gelöscht)',
  })
  const alt = await api('POST', '/api/objekte', {
    type: 'code', title: 'modAlt (VBA)', parent: wurzel.id,
    beschreibung: 'Legacy-Modul',
  })
  // Das "neue" Objekt ersetzt das Legacy-Modul (Traceability §18.9.3)
  const neu = await api('POST', '/api/objekte', {
    type: 'datenmodell', title: 'E2E-Neues-Datenmodell', parent: wurzel.id,
    beschreibung: 'Abstraktion aus dem Legacy-Modul',
  })
  await api('POST', `/api/objekte/${neu.id}/links`, {
    ziel_id: alt.id, typ: 'ersetzt',
    beschreibung: 'E2E: neues Modell ersetzt VBA-Modul',
  })
  return { wurzel, alt, neu }
}

;(async () => {
  const { wurzel, neu } = await vorbereiten()
  globalThis.__wurzelId = wurzel.id   // für das Aufräumen im catch-Zweig
  console.log(`Vorbereitet: ${wurzel.id} / ${neu.id}\n`)

  // Aufräumen muss auch bei einem Abbruch passieren, sonst sammeln sich
  // Wegwerf-Projekte in den Seed-Daten des Containers.
  const aufraeumen = () =>
    api('DELETE', `/api/objekte/${wurzel.id}`).catch(() => {})

  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const page = await browser.newPage({ viewport: { width: 1680, height: 1050 } })
  const konsolenfehler = []
  page.on('console', m => { if (m.type() === 'error') konsolenfehler.push(m.text()) })
  page.on('pageerror', e => konsolenfehler.push(String(e)))

  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1800)

  // --- 1. Import-Button im Dashboard-Header -------------------------------
  const importBtn = page.locator('[data-testid="import-btn"]')
  ok(await importBtn.count() === 1, 'Import-Button im Header vorhanden')
  ok(/Import/.test(await importBtn.textContent()), 'Import-Button beschriftet')

  await importBtn.click()
  await page.waitForTimeout(500)
  const dialog = page.locator('[data-testid="import-dialog"]')
  ok(await dialog.count() === 1, 'Klick öffnet den Import-Dialog')

  // --- 2. Dialog-Inhalt --------------------------------------------------
  const dialogText = await dialog.textContent()
  for (const endung of ['.zip', '.accdb', '.mdb']) {
    ok(dialogText.includes(endung), `Dialog nennt erlaubte Endung ${endung}`)
  }
  ok(/Hermes-Sidecar/.test(dialogText),
     'Dialog erklärt die Sidecar-Arbeitsteilung (§18.9.1)')
  ok(await page.locator('[data-testid="import-dropzone"]').count() === 1,
     'Drag-&-Drop-Zone vorhanden')

  const dateiInput = page.locator('[data-testid="import-datei-input"]')
  const akzeptiert = await dateiInput.getAttribute('accept')
  ok(akzeptiert?.includes('.accdb') && akzeptiert?.includes('.zip'),
     `Datei-Input filtert auf erlaubte Typen (${akzeptiert})`)

  // Fremder Dateityp muss abgelehnt werden
  await dateiInput.setInputFiles({
    name: 'schaedlich.exe', mimeType: 'application/octet-stream',
    buffer: Buffer.from('MZ'),
  })
  await page.waitForTimeout(400)
  ok(await page.locator('[data-testid="import-fehler"]').count() === 1,
     'fremder Dateityp (.exe) wird abgelehnt')

  // Gültige Datei wird angenommen
  await dateiInput.setInputFiles({
    name: 'legacy_kreditvergabe.zip', mimeType: 'application/zip',
    buffer: Buffer.from('PK\x03\x04 E2E-Testarchiv'),
  })
  await page.waitForTimeout(400)
  const nachDatei = await dialog.textContent()
  ok(nachDatei.includes('legacy_kreditvergabe.zip'), 'gültige Datei wird angezeigt')
  ok(await page.locator('[data-testid="import-fehler"]').count() === 0,
     'Fehlermeldung verschwindet nach gültiger Auswahl')

  await page.locator('[data-testid="import-abbruch"]').click()
  await page.waitForTimeout(400)
  ok(await dialog.count() === 0, 'Abbrechen schließt den Dialog')

  // --- 3. Projekt öffnen (Canvas + Detail-Panel) -------------------------
  const karte = page.locator('.projekt-grid div:has-text("E2E-Traceability")').last()
  ok(await karte.count() >= 1, 'Wegwerf-Projekt erscheint als Karte im Dashboard')
  await karte.click()
  await page.waitForTimeout(2500)
  ok(await page.locator('.react-flow__node').count() > 0,
     'Klick auf Projektkarte öffnet den Canvas mit Objekten')

  /**
   * Objekt im Baum-Panel (links) auswählen. Der Baum ist das verlässliche
   * Auswahl-Werkzeug: `BaumBaum` hängt `onClick={() => waehlen(n.id)}` an die
   * Zeile, während Canvas-Klicks im React-Flow-Wrapper hängen bleiben können.
   */
  const baumWaehlen = async (seite, text) => {
    const zeile = seite.locator(`.baum-zeile:has-text("${text}")`).first()
    await zeile.waitFor({ state: 'visible', timeout: 20000 })
    await zeile.click()
    await seite.waitForTimeout(1300)
    return zeile
  }

  /** Baumzeile aufklappen (▶ → ▼), damit die Kinder sichtbar werden. */
  const baumAufklappen = async (seite, text) => {
    const zeile = seite.locator(`.baum-zeile:has-text("${text}")`).first()
    await zeile.waitFor({ state: 'visible', timeout: 20000 })
    const pfeil = zeile.locator('span').first()
    if ((await pfeil.textContent() ?? '').trim() === '▶') {
      await pfeil.click()
      await seite.waitForTimeout(700)
    }
  }

  // --- 4. Abstrahieren-Button --------------------------------------------
  // Canvas zeigt beim Öffnen nur die Wurzel (§ „nichts aufgeklappt"); zur
  // Prüfung „Kinder erscheinen beim Aufklappen" wird die Wurzel expandiert.
  const wurzelCanvas = page.locator('.react-flow__node').first()
  await wurzelCanvas.click()
  await page.waitForTimeout(1200)
  const aufklappen = page.locator('.react-flow__node [title*="ufklappen"], .react-flow__node span:has-text("＋")').first()
  if (await aufklappen.count() >= 1) {
    await aufklappen.click()
    await page.waitForTimeout(1500)
  }
  ok(await page.locator('.react-flow__node:has-text("E2E-Neues-Datenmodell")').count() >= 1,
     'aufgeklappte Wurzel zeigt das neue datenmodell als Kind')

  await baumAufklappen(page, 'E2E-Traceability')
  await baumWaehlen(page, 'E2E-Neues-Datenmodell')

  const abstrahieren = page.locator('[data-testid="abstrahieren-btn"]')
  ok(await abstrahieren.count() === 1, '„Abstrahieren"-Button im Detail-Panel')
  const label = (await abstrahieren.textContent()).trim()
  ok(/Abstrahieren/.test(label) && /↑/.test(label),
     `Button-Label ist „⬆ Abstrahieren" (ist: ${label})`)
  ok(await page.locator('button:has-text("Verfeinern")').count() >= 1,
     'steht neben dem „↓ Verfeinern"-Button')

  // --- 4b. „Vollständig abstrahieren" (§18.9.5b) -------------------------
  // Der Button erscheint nur an Objekten MIT Kindern (§18.9.5b) — geprüft wird
  // deshalb die Wurzel (sie hat den code `modAlt` und das neue datenmodell).
  await baumWaehlen(page, 'E2E-Traceability')

  const voll = page.locator('[data-testid="abstrahieren-vollstaendig-btn"]')
  ok(await voll.count() === 1,
     '„⏫⏫ Vollständig abstrahieren"-Button bei Objekten mit Kindern')
  const vollLabel = (await voll.textContent()).trim()
  ok(/Vollständig abstrahieren/.test(vollLabel),
     `Button-Label ist „⏫⏫ Vollständig abstrahieren" (ist: ${vollLabel})`)
  ok(/code → datenmodell/.test(await voll.getAttribute('title') ?? ''),
     'Tooltip erklärt die Ebenen-Leiter (§18.9.5b)')

  // Der kinderlose Knoten hat den Button NICHT — geprüft in einer eigenen
  // Seite, damit die Auswahl der laufenden Seite unangetastet bleibt.
  const leeresProjekt = await api('POST', '/api/objekte', {
    type: 'idee', title: 'E2E-ohne-Kinder §18.9.5b',
  })
  globalThis.__leerId = leeresProjekt.id
  const seite2 = await browser.newPage({ viewport: { width: 1680, height: 1050 } })
  await seite2.goto(BASE, { waitUntil: 'networkidle' })
  await seite2.waitForTimeout(1800)
  const karte2 = seite2.locator('.projekt-grid div:has-text("E2E-ohne-Kinder")').last()
  ok(await karte2.count() >= 1, 'kinderloses Wegwerf-Projekt erscheint als Karte')
  await karte2.click()
  await seite2.waitForTimeout(2200)
  await baumWaehlen(seite2, 'E2E-ohne-Kinder')
  ok(await seite2.locator('h2:has-text("E2E-ohne-Kinder")').count() === 1,
     'kinderloses Projekt ist im Detail-Panel ausgewählt')
  ok(await seite2.locator('[data-testid="abstrahieren-vollstaendig-btn"]').count() === 0,
     'Button fehlt bei Objekten ohne Kinder')
  ok(await seite2.locator('[data-testid="abstrahieren-btn"]').count() === 1,
     '„↑ Abstrahieren" bleibt unabhängig von Kindern sichtbar')
  await seite2.close()
  await api('DELETE', `/api/objekte/${leeresProjekt.id}`).catch(() => {})

  // --- 5. Links-Tab: Traceability ----------------------------------------
  // Für die Traceability-Box muss wieder das abstrahierte Objekt ausgewählt
  // sein (4b hat zuletzt die Wurzel selektiert).
  await baumWaehlen(page, 'E2E-Neues-Datenmodell')
  const linksTab = page.locator('[data-testid="tab-links"]')
  ok(await linksTab.count() === 1, 'Links-Tab im Detail-Panel vorhanden')
  await linksTab.click()
  await page.waitForTimeout(900)

  ok(await page.locator('[data-testid="link-typ"]').count() === 1,
     'Link-Typ-Auswahl (Verweis/Ersetzt) vorhanden')
  const typOptionen = await page.locator('[data-testid="link-typ"] option').allTextContents()
  ok(typOptionen.some(t => /Ersetzt/.test(t)), 'Option „🔄 Ersetzt" wählbar')
  ok(typOptionen.some(t => /Verweis/.test(t)), 'Option „🔗 Verweis" wählbar')
  ok(await page.locator('[data-testid="link-beschreibung"]').count() === 1,
     'Beschreibungs-Feld für Links vorhanden')
  ok(await page.locator('[data-testid="link-ziel"]').count() === 1,
     'Ziel-Auswahl für Links vorhanden')

  const box = page.locator('[data-testid="traceability-box"]')
  ok(await box.count() === 1, 'Traceability-Box 🔄 erscheint am abstrahierten Objekt')
  const boxText = await box.textContent()
  ok(/Traceability/.test(boxText), 'Traceability-Box ist beschriftet')
  const aus = page.locator('[data-testid="traceability-ausgehend"]')
  ok(await aus.count() === 1, 'ausgehender „Ersetzt"-Verweis aufgeführt')
  ok(/Ersetzt/.test(await aus.first().textContent()),
     'Richtung als „Ersetzt" ausgewiesen')
  ok(/modAlt/.test(boxText), 'Ziel des Verweises wird benannt (modAlt (VBA))')

  // --- 6. Vollständige Abstraktion end-to-end (§18.9.5b) ------------------
  // Wegwerf-Projekt mit code-Kindern (Schema + Logik) — der Button wird
  // wirklich geklickt und die entstandene Hierarchie über die API geprüft.
  const revWurzel = await api('POST', '/api/objekte', {
    type: 'idee', title: 'E2E-Vollstaendig §18.9.5b',
  })
  globalThis.__revWurzelId = revWurzel.id
  await api('POST', '/api/objekte', {
    type: 'code', title: 'tblKredit.sql', parent: revWurzel.id,
    beschreibung: 'Tabelle Kredit (Import)',
  })
  await api('POST', '/api/objekte', {
    type: 'code', title: 'modBerechnung.bas', parent: revWurzel.id,
    beschreibung: 'VBA-Modul Kreditberechnung (Import)',
  })
  await page.reload({ waitUntil: 'networkidle' })
  await page.waitForTimeout(1800)

  const karteRev = page.locator('.projekt-grid div:has-text("E2E-Vollstaendig")').last()
  ok(await karteRev.count() >= 1, 'Wegwerf-Projekt §18.9.5b erscheint im Dashboard')
  await karteRev.click()
  await page.waitForTimeout(2200)
  await baumWaehlen(page, 'E2E-Vollstaendig')

  const vollBtn = page.locator('[data-testid="abstrahieren-vollstaendig-btn"]')
  ok(await vollBtn.count() === 1, '„Vollständig abstrahieren" an der Import-Wurzel')
  await vollBtn.click()
  // Mehrere KI-Calls (30-60 s): auf die Lade-Anzeige und den Toast warten.
  ok(await page.locator('[data-testid="busy-anzeige"]').count() >= 1 ||
     await page.locator('[data-testid="toast-stack"]').count() >= 1,
     'Klick startet die mehrstufige Abstraktion (Lade-Anzeige/Toast)')
  await page.locator('[data-testid="toast-ok"], [data-testid="toast-info"]')
    .first().waitFor({ state: 'visible', timeout: 180_000 })
  const toastText = await page.locator('[data-testid="toast-ok"], [data-testid="toast-info"]')
    .first().textContent()
  ok(/Vollständige Hierarchie erstellt/.test(toastText),
     `Toast meldet die fertige Hierarchie (ist: ${toastText?.trim()})`)
  ok(/datenmodell/.test(toastText) && /konzept/.test(toastText),
     'Toast nennt die aufgebauten Ebenen (datenmodell … konzept)')

  // Hierarchie + Traceability über die API verifizieren
  const kinderRev = await api('GET', `/api/objekte/${revWurzel.id}`)
  const typenDerKinder = []
  for (const kid of kinderRev.children) {
    typenDerKinder.push((await api('GET', `/api/objekte/${kid}`)).type)
  }
  ok(typenDerKinder.includes('konzept'),
     `Wurzel hat konzept-Kinder (ist: ${typenDerKinder.join(', ')})`)

  // Von jedem code-Blatt bis zur Wurzel die Ebenen-Kette prüfen
  const alleRev = []
  const sammeln = async (id) => {
    const o = await api('GET', `/api/objekte/${id}`)
    alleRev.push(o)
    for (const k of o.children) await sammeln(k)
  }
  await sammeln(revWurzel.id)
  const revTypen = new Set(alleRev.map(o => o.type))
  for (const ebene of ['idee', 'konzept', 'design']) {
    ok(revTypen.has(ebene), `Ebene ${ebene} in der Hierarchie vorhanden`)
  }
  ok(revTypen.has('datenmodell') && revTypen.has('prozess'),
     'Beide Zwischenebenen datenmodell UND prozess entstanden')
  ok(revTypen.has('code'), 'code-Blätter erhalten')

  const codeKnoten = alleRev.find(o => o.type === 'code')
  const pfad = []
  let cursor = codeKnoten
  while (cursor) {
    pfad.push(cursor.type)
    cursor = cursor.parent ? await api('GET', `/api/objekte/${cursor.parent}`) : null
  }
  ok(pfad.join(' → ') === 'code → datenmodell → design → konzept → idee' ||
     pfad.join(' → ') === 'code → prozess → design → konzept → idee',
     `Ebenen-Kette des code-Blattes ist idee → konzept → design → datenmodell/prozess → code (ist: ${pfad.join(' → ')})`)

  // Traceability: abstrahiert_von auf jeder erzeugten Ebene
  const erzeugte = alleRev.filter(o => o.type !== 'code' && o.type !== 'idee')
  ok(erzeugte.length >= 3 &&
     erzeugte.every(o => o.data?.abstrahiert_von),
     `abstrahiert_von auf jeder erzeugten Ebene (${erzeugte.length} Objekte)`)

  // --- 7. Keine Konsolenfehler -------------------------------------------
  ok(konsolenfehler.length === 0,
     `keine Konsolenfehler (${konsolenfehler.length})` +
     (konsolenfehler.length ? ': ' + konsolenfehler.slice(0, 3).join(' | ') : ''))

  await browser.close()

  // Wegwerf-Projekte wieder entfernen
  await aufraeumen()
  await api('DELETE', `/api/objekte/${revWurzel.id}`).catch(() => {})

  console.log('\n' + '='.repeat(60))
  if (fehler.length) {
    console.log(`ERGEBNIS: ${fehler.length} von ${schritt} Prüfungen FEHLGESCHLAGEN`)
    fehler.forEach(f => console.log('  - ' + f))
    process.exit(1)
  }
  console.log(`ERGEBNIS: alle ${schritt} Prüfungen bestanden`)
})().catch(async e => {
  // Auch bei Abbruch aufräumen — das Wegwerf-Projekt darf nicht liegenbleiben.
  console.error('ABBRUCH:', e)
  if (globalThis.__wurzelId) {
    await fetch(`${BASE}/api/objekte/${globalThis.__wurzelId}`, { method: 'DELETE' })
      .catch(() => {})
  }
  if (globalThis.__revWurzelId) {
    await fetch(`${BASE}/api/objekte/${globalThis.__revWurzelId}`, { method: 'DELETE' })
      .catch(() => {})
  }
  process.exit(2)
})

