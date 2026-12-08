// E2E-Verifikation „Kartenstapel-Modell" (§18.5b) im TEST-Container.
// Aufruf (aus app/frontend):
//   NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules \
//     node test-varianten-ui.cjs
//
// Geprüft wird das Interaktionsmodell direkt am Canvas:
//   1. Vordergrund UND Hintergrund sind voll sichtbar (keine Transparenz)
//   2. Hintergrund: scale(0.96), grauer 1px-Rahmen, z-index 5, 200ms-Transition
//   3. Klick auf HINTERGRUND-Variante → rückt nach vorne, Canvas bleibt
//      (kein Detail-Panel), die alte Vordergrund-Karte fällt nach hinten
//      und liegt exakt (+20, -15) versetzt hinter der neuen Vordergrund-Karte
//   4. Klick auf VORDERGRUND-Variante → Detail-Panel öffnet die Variante
//   5. Token-Badge (🪙) ist auf ALLEN Varianten sichtbar (auch im Hintergrund)
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const IDEE = process.env.IDEE || 'E2E-Varianten-Check'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

/** React-Flow-Wrapper (dort sitzt der translate + z-index) zu einem Knoten. */
const WRAPPER = id => `.react-flow__node[data-id="${id}"]`

/** Canvas-Karte (inneres div mit data-varianten-rolle) zu einem Knoten. */
const KARTE = id => `.react-flow__node[data-id="${id}"] [data-varianten-rolle]`

/** DOM-Klick, der Hit-Testing umgeht — Hintergrund-Karten liegen exakt
 *  übereinander (gleicher Versatz), ein echter Mausklick träfe immer die
 *  oberste. Der React-Handler hängt am Wrapper, ein bubbling click() reicht. */
async function klickKarte(page, id) {
  await page.locator(KARTE(id)).first().evaluate(el => el.click())
}

/** translate(x, y) des Wrappers aus dem Inline-Style lesen. */
async function position(page, id) {
  return page.locator(WRAPPER(id)).evaluate(el => {
    const m = /translate\(([-\d.]+)px,\s*([-\d.]+)px\)/.exec(el.style.transform || '')
    return m ? { x: parseFloat(m[1]), y: parseFloat(m[2]) } : null
  })
}

/** z-index aus dem Inline-Style des Wrappers (React Flow setzt ihn dort). */
async function wrapperZ(page, id) {
  return page.locator(WRAPPER(id)).evaluate(el => el.style.zIndex)
}

async function kartenStil(page, id) {
  return page.locator(KARTE(id)).first().evaluate(el => {
    const s = getComputedStyle(el)
    return {
      opacity: s.opacity,
      transform: s.transform,
      borderTop: s.borderTopWidth + ' ' + s.borderTopStyle + ' ' + s.borderTopColor,
      transition: s.transition,
      rolle: el.getAttribute('data-varianten-rolle'),
    }
  })
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'networkidle' })

  // ---------- 0. Reste früherer (abgebrochener) Läufe entfernen ----------
  const alte = await page.evaluate(async (titel) => {
    const d = await (await fetch('/api/objekte')).json()
    const alt = d.filter(o => o.title === titel && o.parent === null)
    for (const o of alt) await fetch('/api/objekte/' + o.id, { method: 'DELETE' })
    return alt.length
  }, IDEE)
  if (alte > 0) log(true, 'Reste früherer Läufe entfernt', `projekte=${alte}`)

  // ---------- 1. Prüfprojekt mit 3 Varianten anlegen ----------
  // Idee als Wurzel, darunter drei Geschwister mit `recommended`:
  // A empfohlen (→ initial im Vordergrund), B und C nicht empfohlen.
  const angelegt = await page.evaluate(async (titel) => {
    const post = async (body) => {
      const r = await fetch('/api/objekte', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      return r.json()
    }
    const root = await post({ type: 'idee', title: titel, beschreibung: 'E2E Kartenstapel' })
    const a = await post({
      type: 'konzept', title: 'Variante A', parent: root.id,
      data: { recommended: true, begruendung: 'geringster Aufwand' },
    })
    const b = await post({
      type: 'konzept', title: 'Variante B', parent: root.id,
      data: { recommended: false, begruendung: 'mehr Kontrolle' },
    })
    const c = await post({
      type: 'konzept', title: 'Variante C', parent: root.id,
      data: { recommended: false, begruendung: 'höchste Skalierung' },
    })
    return { root: root.id, a: a.id, b: b.id, c: c.id }
  }, IDEE)
  log(!!(angelegt.root && angelegt.a && angelegt.b && angelegt.c),
    'Prüfprojekt + 3 Varianten angelegt', JSON.stringify(angelegt))

  // ---------- 2. Projekt öffnen und Baum aufklappen ----------
  await page.reload({ waitUntil: 'networkidle' })
  await page.waitForSelector('.projekt-grid', { timeout: 20000 })
  await page.locator('.projekt-grid > div', { hasText: IDEE }).first()
    .getByRole('button', { name: 'Öffnen' }).click()
  await page.waitForSelector(`.react-flow__node[data-id="${angelegt.root}"]`, { timeout: 20000 })
  // ⊕ Alles: die Varianten sind Kinder der Wurzel und sonst zugeklappt.
  await page.getByRole('button', { name: '⊕ Alles' }).first().click()
  await page.waitForSelector(KARTE(angelegt.b), { timeout: 20000 })
  await page.waitForTimeout(600)

  const rollen = async () => ({
    a: await page.locator(KARTE(angelegt.a)).first().getAttribute('data-varianten-rolle'),
    b: await page.locator(KARTE(angelegt.b)).first().getAttribute('data-varianten-rolle'),
    c: await page.locator(KARTE(angelegt.c)).first().getAttribute('data-varianten-rolle'),
  })

  // ---------- 3. Initialzustand: A vorne (recommended), B/C im Hintergrund ---
  const r0 = await rollen()
  log(r0.a === 'aktiv' && r0.b === 'inaktiv' && r0.c === 'inaktiv',
    'Initial: empfohlene Variante A im Vordergrund', JSON.stringify(r0))

  // ---------- 4. Beide voll sichtbar (keine Transparenz) ----------
  const stilVorn = await kartenStil(page, angelegt.a)
  const stilHinten = await kartenStil(page, angelegt.b)
  log(stilVorn.opacity === '1' && stilHinten.opacity === '1',
    'Keine Transparenz: opacity 1 auf Vorder- UND Hintergrund',
    `vorn=${stilVorn.opacity} hinten=${stilHinten.opacity}`)
  log(stilHinten.transform === 'matrix(0.96, 0, 0, 0.96, 0, 0)',
    'Hintergrund-Karte auf scale(0.96)', stilHinten.transform)
  log(stilVorn.transform === 'matrix(1, 0, 0, 1, 0, 0)' ||
      stilVorn.transform === 'none',
    'Vordergrund-Karte auf scale(1)', stilVorn.transform)
  log(/1px solid rgb\(85, 85, 85\)/.test(stilHinten.borderTop),
    'Hintergrund: grauer 1px-Rahmen (#555)', stilHinten.borderTop)
  // Browser normalisiert 200ms zu 0.2s — beide Schreibweisen zählen.
  const dauer200 = (s) => s.includes('200ms') || s.includes('0.2s')
  log(stilHinten.transition.includes('transform') &&
      dauer200(stilHinten.transition) &&
      (stilHinten.transition.match(/border[^,]*/)?.[0] || '').includes('0.2s'),
    'Hintergrund: 200ms-Transition für transform (und border)',
    stilHinten.transition)
  log(await wrapperZ(page, angelegt.b) === '5' && await wrapperZ(page, angelegt.a) === '10',
    'z-index: Hintergrund 5, Vordergrund 10',
    `hinten=${await wrapperZ(page, angelegt.b)} vorn=${await wrapperZ(page, angelegt.a)}`)

  // ---------- 5. Token-Badge auf ALLEN Varianten sichtbar ----------
  const badges = await page.evaluate(([a, b, c]) => {
    const ids = [a, b, c]
    return ids.map(id => {
      const el = document.querySelector(`.react-flow__node[data-id="${id}"] .objekt-token-badge`)
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { text: el.textContent.trim(), sichtbar: r.width > 0 && r.height > 0 }
    })
  }, [angelegt.a, angelegt.b, angelegt.c])
  log(badges.every(b => b && b.sichtbar),
    'Token-Badge (🪙) auf allen Varianten sichtbar', JSON.stringify(badges))

  // Details-Button nur auf der aktiven Karte
  const btnVorn = await page.locator(`${KARTE(angelegt.a)} ~ .objekt-details-btn`).count()
    + await page.locator(`.react-flow__node[data-id="${angelegt.a}"] .objekt-details-btn`).count()
  const btnHinten = await page.locator(`.react-flow__node[data-id="${angelegt.b}"] .objekt-details-btn`).count()
  log(btnVorn === 1 && btnHinten === 0,
    'Details-Button nur auf der Vordergrund-Karte', `vorn=${btnVorn} hinten=${btnHinten}`)

  // ---------- 6. Klick auf HINTERGRUND → nach vorne, Canvas bleibt ----------
  await klickKarte(page, angelegt.b)
  await page.waitForTimeout(400)
  const r1 = await rollen()
  log(r1.b === 'aktiv' && r1.a === 'inaktiv' && r1.c === 'inaktiv',
    'Klick Hintergrund: B rückt in den Vordergrund, A nach hinten', JSON.stringify(r1))

  // Canvas bleibt: kein Detail-Panel mit der Varianten-Überschrift.
  const panelTitel = (await page.locator('.panel-detail-mobile h2, h2').allTextContents())
    .map(t => t.trim())
  log(!panelTitel.includes('Variante B'),
    'Canvas bleibt: Klick auf Hintergrund öffnet KEINE Details',
    `detail-titel=${JSON.stringify(panelTitel)}`)
  log(await page.locator('.react-flow__node').count() >= 4,
    'Canvas bleibt gerendert (Knoten weiterhin vorhanden)',
    `knoten=${await page.locator('.react-flow__node').count()}`)

  // Positionen getauscht: A liegt jetzt (+20, -15) hinter B.
  const pB = await position(page, angelegt.b)
  const pA = await position(page, angelegt.a)
  const dx = pA.x - pB.x
  const dy = pA.y - pB.y
  log(!!pA && !!pB && Math.abs(dx - 20) < 0.6 && Math.abs(dy + 15) < 0.6,
    'Positionen getauscht: alte Vordergrund-Karte liegt (+20, -15) versetzt',
    `B=(${pB && pB.x},${pB && pB.y}) A=(${pA && pA.x},${pA && pA.y}) d=(${dx},${dy})`)

  // Neuer Vordergrund trägt den farbigen Status-Rahmen, hinten bleibt grau.
  const stilB = await kartenStil(page, angelegt.b)
  const stilA = await kartenStil(page, angelegt.a)
  log(stilB.transform === 'matrix(1, 0, 0, 1, 0, 0)' || stilB.transform === 'none',
    'Neue Vordergrund-Karte auf scale(1)', stilB.transform)
  log(/1px solid rgb\(85, 85, 85\)/.test(stilA.borderTop) && stilA.opacity === '1',
    'Alte Vordergrund-Karte jetzt grau umrandet und voll sichtbar', stilA.borderTop)

  // ---------- 7. Klick auf VORDERGRUND → Details öffnen ----------
  await klickKarte(page, angelegt.b)
  await page.waitForTimeout(500)
  const titelNach = (await page.locator('h2').allTextContents()).map(t => t.trim())
  log(titelNach.includes('Variante B'),
    'Klick Vordergrund: Detail-Panel öffnet die Variante', JSON.stringify(titelNach))

  // ---------- 8. Keine JS-Fehler ----------
  log(fehler.length === 0, 'Keine JS-/Konsolen-Fehler', fehler.slice(0, 3).join(' | ') || 'keine')

  // ---------- 9. Aufräumen ----------
  await page.evaluate(async (id) => {
    await fetch('/api/objekte/' + id, { method: 'DELETE' })
  }, angelegt.root)

  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH', e); process.exitCode = 1 })
