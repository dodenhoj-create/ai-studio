// E2E-Verifikation „ET Auto-Zusammenfassung im Beschreibungs-Tab" (§3.5) im
// TEST-Container. Aufruf (aus app/frontend):
//   NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules \
//     node e2e-et-zusammenfassung.cjs
//
// Geprüft wird die Oberfläche:
//   1. ET mit 5 Regeln  → Kopfzeile + 5 Vorschau-Zeilen, KEIN „weitere"
//   2. ET mit 7 Regeln  → Kopfzeile + 5 Zeilen + „… 2 weitere"
//   3. ET mit data:{}   → „⚠️ Keine Regeln — Daten leer"
//   4. ET in Spaltenform (Bestands-Format) → ebenfalls gefüllte Vorschau
//   5. Die Zusammenfassung steht UNTER der Beschreibung (inhalt-Tab), das
//      daten-Tab bleibt ausschließlich zum Bearbeiten
//   6. Kein Konsolenfehler während des Durchlaufs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'
const PROJEKT = 'E2E ET-Zusammenfassung §3.5'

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

/** Regeln im Zeilen-Format (so, wie sie der Verfeinerungs-Prompt verlangt). */
function regeln(n) {
  const werte = [['< 21', 'Absage'], ['>= 21', 'Zusage'], ['< 21', 'Absage'],
                 ['>= 21', 'Zusage'], ['< 21', 'Absage'], ['>= 21', 'Zusage'],
                 ['< 21', 'Absage']]
  return Array.from({ length: n }, (_, i) => ({
    id: `R${i + 1}`,
    bedingungen: { alter: werte[i % werte.length][0] },
    aktionen: { entscheidung: werte[i % werte.length][1] },
  }))
}

const ET_ZEILENFORM = {
  bedingungen: [{ name: 'alter', werte: ['< 21', '>= 21'] }],
  aktionen: [{ name: 'entscheidung', werte: ['Absage', 'Zusage'] }],
  regeln: regeln(5),
  else_aktion: { entscheidung: 'Pruefung' },
}
const ET_SIEBEN = { ...ET_ZEILENFORM, regeln: regeln(7) }
const ET_LEER = {}
// Bestands-Format: spaltenweise Regeln + sonstige_regel statt else_aktion
const ET_SPALTENFORM = {
  bedingungen: [{ name: 'alter', spalten: ['< 21', '>= 21'] },
                { name: 'bonitaet', spalten: ['*', 'schlecht'] }],
  aktionen: [{ name: 'entscheidung', spalten: ['Absage', 'Absage'] }],
  sonstige_regel: { entscheidung: 'Zusage' },
}

;(async () => {
  // --- Wegwerf-Projekt aufräumen/anlegen ----------------------------------
  const alte = (await api('GET', '/api/objekte')).filter(
    o => o.title === PROJEKT && o.parent === null)
  for (const o of alte) await api('DELETE', `/api/objekte/${o.id}`)

  const idee = await api('POST', '/api/objekte', {
    type: 'idee', title: PROJEKT,
    beschreibung: 'Wegwerf-Projekt des E2E-Tests (wird am Ende gelöscht).',
  })
  const prozess = await api('POST', '/api/objekte', {
    type: 'prozess', title: 'Kreditantrag', parent: idee.id,
  })
  const anlegen = (title, data) => api('POST', '/api/objekte', {
    type: 'entscheidungstabelle', title, parent: prozess.id, data,
    beschreibung: 'Prüft Alter und Bonität und leitet daraus eine Entscheidung ab.',
  })
  const etFuenf = await anlegen('ET-Fuenf-Regeln', ET_ZEILENFORM)
  const etSieben = await anlegen('ET-Sieben-Regeln', ET_SIEBEN)
  const etLeer = await anlegen('ET-Leer', ET_LEER)
  const etSpalten = await anlegen('ET-Spaltenform', ET_SPALTENFORM)
  console.log(`Vorbereitet: ${idee.id} (Prozess ${prozess.id})\n`)
  const aufraeumen = () => api('DELETE', `/api/objekte/${idee.id}`).catch(() => {})

  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const page = await browser.newPage({ viewport: { width: 1680, height: 1050 } })
  const konsolenfehler = []
  page.on('console', m => { if (m.type() === 'error') konsolenfehler.push(m.text()) })
  page.on('pageerror', e => konsolenfehler.push(String(e)))

  /** ET im Canvas anklicken und den Beschreibungs-Tab auswerten. */
  async function etOeffnen(titel) {
    await page.locator('.react-flow__node').filter({ hasText: titel })
      .first().click()
    await page.waitForTimeout(700)
    await page.getByTestId('tab-inhalt').click()
    await page.waitForTimeout(300)
  }

  try {
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1800)

    // --- Projekt öffnen ----------------------------------------------------
    const karte = page.locator(`text=${PROJEKT}`).first()
    ok(await karte.count() >= 1, 'Projektkarte im Dashboard vorhanden')
    await karte.click()
    await page.waitForTimeout(1600)

    const knotenTitel = await page.locator('.react-flow__node').allInnerTexts()
    ok(knotenTitel.some(t => t.includes(PROJEKT)),
       `Projekt im Canvas geöffnet (${knotenTitel.length} Knoten)`)
    // Die Kinder stehen erst nach „⊕ Alles" sichtbar im Canvas.
    await page.getByRole('button', { name: '⊕ Alles' }).first().click()
    await page.waitForTimeout(1400)
    const alleTitel = await page.locator('.react-flow__node').allInnerTexts()
    ok(alleTitel.some(t => t.includes('ET-Leer')) &&
       alleTitel.some(t => t.includes('ET-Fuenf-Regeln')),
       `alle ETs stehen im Canvas (${alleTitel.length} Knoten)`)

    // --- 1. Fünf Regeln → vollständige Vorschau ----------------------------
    await etOeffnen('ET-Fuenf-Regeln')
    const box = page.getByTestId('et-zusammenfassung')
    ok(await box.count() === 1, 'Zusammenfassung erscheint im Beschreibungs-Tab')
    ok(await box.getAttribute('data-leer') === 'false', 'data-leer = false')
    const kopf = await page.getByTestId('et-zusammenfassung-kopf').innerText()
    ok(/📋 Entscheidungstabelle: 5 Regeln, 1 Bedingung, 1 Aktion, Else: ja/
        .test(kopf), `Kopfzeile: „${kopf.trim()}"`)

    const zeilen = await page.locator('[data-testid^="et-regel-"]').allInnerTexts()
    const vorschau = zeilen.filter(z => !z.startsWith('…'))
    ok(vorschau.length === 5, `5 Regel-Zeilen in der Vorschau (${vorschau.length})`)
    ok(/^R1: wenn alter=< 21 → entscheidung=Absage$/.test(vorschau[0].trim()),
       `Format „R1: wenn … → …": „${vorschau[0].trim()}"`)
    ok(vorschau[4].trim().startsWith('R5: wenn'),
       `letzte Zeile ist R5: „${vorschau[4].trim()}"`)
    ok(await page.getByTestId('et-regel-weitere').count() === 0,
       'kein „… N weitere" bei genau 5 Regeln')

    // Die Beschreibung bleibt darüber stehen (Reihenfolge im Panel)
    const panelText = await page.locator('.detail-tabs').locator('..').innerText()
    ok(panelText.indexOf('Prüft Alter und Bonität') <
       panelText.indexOf('📋 Entscheidungstabelle:'),
       'Zusammenfassung steht UNTER der Beschreibung')

    // --- 2. Sieben Regeln → Rest wird gezählt ------------------------------
    await etOeffnen('ET-Sieben-Regeln')
    const kopf7 = await page.getByTestId('et-zusammenfassung-kopf').innerText()
    ok(/7 Regeln/.test(kopf7), `Kopfzeile zählt 7 Regeln: „${kopf7.trim()}"`)
    const weitere = await page.getByTestId('et-regel-weitere').innerText()
    ok(/… 2 weitere/.test(weitere), `Rest wird ausgewiesen: „${weitere.trim()}"`)

    // --- 3. Leere Daten → Warnung -----------------------------------------
    await etOeffnen('ET-Leer')
    const leerBox = page.getByTestId('et-zusammenfassung')
    ok(await leerBox.getAttribute('data-leer') === 'true', 'data-leer = true')
    const leerText = await page.getByTestId('et-zusammenfassung-leer').innerText()
    ok(/⚠️ Keine Regeln — Daten leer/.test(leerText),
       `Warnung bei leerer Tabelle: „${leerText.trim()}"`)
    ok(await page.getByTestId('et-zusammenfassung-kopf').count() === 0,
       'keine Regel-Vorschau bei leerer Tabelle')

    // --- 4. Bestandsformat (spaltenweise) ---------------------------------
    await etOeffnen('ET-Spaltenform')
    const kopfS = await page.getByTestId('et-zusammenfassung-kopf').innerText()
    ok(/2 Regeln, 2 Bedingungen, 1 Aktion, Else: ja/.test(kopfS),
       `Spaltenform wird gelesen: „${kopfS.trim()}"`)
    const zeilenS = await page.locator('[data-testid^="et-regel-"]').allInnerTexts()
    ok(zeilenS.some(z => /alter=.*Absage/.test(z)) &&
       zeilenS.some(z => /bonitaet=schlecht/.test(z)),
       `Spaltenform-Regeln mit Werten: ${JSON.stringify(zeilenS.map(z => z.trim()))}`)

    // --- 5. daten-Tab bleibt der Editor -----------------------------------
    await page.getByTestId('tab-daten').click()
    await page.waitForTimeout(400)
    ok(await page.getByTestId('et-zusammenfassung').count() === 0,
       'im Tab „Daten (JSON)" steht keine Zusammenfassung (nur Bearbeitung)')
    const tabelle = await page.locator('table').count()
    ok(tabelle >= 1, 'ET-Editor (Tabelle) ist weiterhin im daten-Tab')
    await page.getByTestId('tab-inhalt').click()
    await page.waitForTimeout(300)
    ok(await page.getByTestId('et-zusammenfassung').count() === 1,
       'Zurück im Beschreibungs-Tab ist die Zusammenfassung wieder da')

    // --- 6. Konsolenfehler -------------------------------------------------
    const echte = konsolenfehler.filter(t => !/favicon|404 \(Not Found\)/i.test(t))
    ok(echte.length === 0,
       `keine Konsolenfehler${echte.length ? ': ' + echte.slice(0, 3).join(' | ') : ''}`)
  } finally {
    await aufraeumen()
    await browser.close()
    console.log('\nWegwerf-Projekt gelöscht.')
  }

  console.log(`\n${'='.repeat(60)}`)
  if (fehler.length) {
    console.log(`${fehler.length} von ${schritt} Prüfungen FEHLGESCHLAGEN:`)
    fehler.forEach(f => console.log(`  - ${f}`))
    process.exit(1)
  }
  console.log(`ALLE ${schritt} Prüfungen grün.`)
})()
