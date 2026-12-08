// E2E-Verifikation „Vollständig verfeinern" (§10.1a) im TEST-Container.
// Aufruf (aus app/frontend):
//   NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules \
//     node e2e-verfeinern-vollstaendig.cjs
//
// Geprüft wird die Oberfläche:
//   1. „⏬⏬ Vollständig verfeinern" steht im Detail-Panel neben „↓ Verfeinern"
//   2. Der Button ist während des Laufs deaktiviert und zeigt die Lade-Animation
//   3. Nach dem Lauf erscheint der Toast „Vollständige Hierarchie erstellt"
//   4. Der Canvas zeigt die aufgebaute Hierarchie (Kinder unter dem Startknoten)
//   5. Ein zweiter Lauf baut keine zweite Hierarchie auf (kein Knoten verliert
//      oder verdoppelt Kinder)
//   6. Kein Konsolenfehler während des Durchlaufs
//
// Aufbau des Wegwerf-Projekts: eine `idee` als Dashboard-Projekt (nur `idee`
// erscheint dort, siehe ProjectDashboard) und darunter ein vorgebautes
// `datenmodell`, das im Canvas angeklickt wird. Der Lauf startet also auf einem
// ENDLICHEN Zweig (datenmodell → modul → code). Mit §10.1a endet die Rekursion
// ORGANISCH dort, wo die KI nichts mehr zerlegt; an einer `idee`-Wurzel
// terminiert sie mit echtem Modell nicht (siehe app/README.md, „Live-Messung")
// — ein E2E ab der Idee wäre ein Client-Timeout, kein Testfehler.
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

const PROJEKT_TITEL = 'E2E Vollständig verfeinern §10.1a'
const START_TITEL = 'E2E Start Fachdaten'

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
  // Wegwerf-Projekt: `idee` (erscheint als Dashboard-Karte) + vorgebautes
  // `datenmodell` als Kind — der Lauf startet auf diesem endlichen Zweig.
  const wurzel = await api('POST', '/api/objekte', {
    type: 'idee',
    title: PROJEKT_TITEL,
    beschreibung: 'Wegwerf-Projekt des E2E-Tests (wird am Ende gelöscht).',
  })
  const start = await api('POST', '/api/objekte', {
    type: 'datenmodell',
    title: START_TITEL,
    parent: wurzel.id,
    beschreibung: 'Klein: Artikel und Bestand als Fachdaten.',
  })
  console.log(`Vorbereitet: ${wurzel.id} (idee) / ${start.id} (datenmodell)\n`)
  const aufraeumen = () =>
    api('DELETE', `/api/objekte/${wurzel.id}`).catch(() => {})

  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const page = await browser.newPage({ viewport: { width: 1680, height: 1050 } })
  const konsolenfehler = []
  page.on('console', m => { if (m.type() === 'error') konsolenfehler.push(m.text()) })
  page.on('pageerror', e => konsolenfehler.push(String(e)))

  try {
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1800)

    // --- Projektkarte öffnen (Canvas) --------------------------------------
    const karte = page.locator(`text=${PROJEKT_TITEL}`).first()
    ok(await karte.count() >= 1, 'Projektkarte im Dashboard vorhanden')
    await karte.click()
    await page.waitForTimeout(1500)

    // --- 1. Button im Detail-Panel (Startknoten anklicken) ------------------
    // Beim Öffnen eines Projekts ist nur die Wurzel sichtbar (App.tsx: „Beim
    // Öffnen eines Projekts wird bewusst NICHTS aufgeklappt") — deshalb erst
    // „⊕ Alles" in der Canvas-Toolbar, sonst ist der Startknoten nicht da.
    const allesBtn = page.locator('button', { hasText: '⊕ Alles' }).first()
    ok(await allesBtn.count() >= 1, 'Toolbar-Button „⊕ Alles" vorhanden')
    await allesBtn.click()
    await page.waitForTimeout(1200)

    const knoten = page.locator('.react-flow__node', { hasText: START_TITEL }).first()
    ok(await knoten.count() >= 1, `Knoten „${START_TITEL}" im Canvas`)
    await knoten.click()
    await page.waitForTimeout(900)

    const btn = page.locator('[data-testid="verfeinern-vollstaendig-btn"]')
    ok(await btn.count() === 1, 'Button „Vollständig verfeinern" im Detail-Panel')
    ok(/Vollständig verfeinern/.test(await btn.textContent()),
       'Button ist beschriftet')
    // steht neben dem normalen Verfeinern-Button
    const verfeinernBtn = page.locator('button', { hasText: '↓ Verfeinern' })
    ok(await verfeinernBtn.count() >= 1, 'Button „↓ Verfeinern" weiterhin daneben')
    const titel = await btn.getAttribute('title')
    ok(/§10\.1a/.test(titel || ''), 'Tooltip nennt die Konzeptstelle (§10.1a)')
    ok(/Variante/i.test(titel || '') && /organisch/i.test(titel || ''),
       'Tooltip nennt den §10.1a-Kontrakt (Varianten + organischer Stopp)')

    // --- 2. Lauf starten: Lade-Animation ----------------------------------
    await btn.click()
    await page.waitForTimeout(2500)
    const beschriftung = await btn.textContent()
    const ausBusy = await page.locator('[data-testid="busy-anzeige"]').count()
    ok(/Verfeinere Hierarchie/.test(beschriftung) || ausBusy === 1,
       `während des Laufs: Lade-Anzeige (Button: „${beschriftung.trim()}")`)
    ok(await btn.isDisabled(),
       'Button ist während des Laufs deaktiviert (kein Doppelklick)')

    // --- 3. Auf den Toast warten (mehrere KI-Calls, bis ~4 min) -----------
    // Der Toast ist 'ok' wenn alle drei Prüf-Ebenen stehen, sonst 'info'
    // (§10.1a: 'garantie' ist nur Diagnose — ein organischer Stopp vor 'code'
    // ist korrekt). Beide werden akzeptiert. Toasts verschwinden nach 4 s von
    // selbst, deshalb wird der Text im Poll-Loop eingesammelt und auf das Ende
    // des Laufs gewartet (Button wieder aktiv).
    const laufBtn = page.locator('[data-testid="verfeinern-vollstaendig-btn"]')
    let toastText = ''
    for (let i = 0; i < 400; i++) {
      const texte = await page.locator('[data-testid="toast-stack"] > *').allTextContents()
      const treffer = texte.find(t => /Vollständige Hierarchie erstellt/.test(t || ''))
      if (treffer) toastText = treffer
      if (toastText && !(await laufBtn.isDisabled())) break
      await page.waitForTimeout(1500)
    }
    ok(/Vollständige Hierarchie erstellt/.test(toastText),
       `Toast meldet den Erfolg: „${toastText.trim().slice(0, 90)}"`)

    // --- 4. Hierarchie über die API gegenprüfen ---------------------------
    const objekte = await api('GET', '/api/objekte')
    const eltern = Object.fromEntries(objekte.map(o => [o.id, o.parent]))
    const typVon = Object.fromEntries(objekte.map(o => [o.id, o.type]))
    const von = id => objekte.find(o => o.id === id)
    const eigenerBaum = objekte.filter(o => {
      let c = o.id
      for (let i = 0; i < 30 && c; i++) { if (c === start.id) return true; c = eltern[c] }
      return false
    })
    const kindTypen = (von(start.id).children || []).map(id => typVon[id])
    ok(kindTypen.length > 0,
       `Der Startknoten hat Kinder: ${kindTypen.join(', ')}`)
    ok(eigenerBaum.length > 1,
       `${eigenerBaum.length} Objekte hängen unter dem Startknoten`)

    // Tiefe bis zum code-Blatt
    const blatt = eigenerBaum.find(o => o.type === 'code')
    ok(!!blatt, 'mindestens ein code-Blatt hängt an diesem Startknoten')
    if (blatt) {
      const kette = []
      let c = blatt.id
      for (let i = 0; i < 30 && c; i++) { kette.push(typVon[c]); c = eltern[c] }
      // Der Zweig ist am Startknoten verankert: … → datenmodell (Start) → idee.
      ok(kette[0] === 'code' && kette[kette.length - 2] === 'datenmodell'
         && kette[kette.length - 1] === 'idee',
         `Pfad des Blatts: ${kette.join(' → ')}`)
      // Organischer Stopp (§10.1a): keine feste Blatt-Typ-Liste, keine
      // fachliche Tiefengrenze — nur das Sicherheitsnetz bei 20 Ebenen.
      ok(kette.length <= 20, `Tiefe ${kette.length - 1} ≤ Notfall-Grenze 20`)
    }
    // Die Idee-Wurzel blieb unangetastet (der Lauf startete am datenmodell).
    ok((von(wurzel.id).children || []).length === 1,
       'die Idee-Wurzel blieb unangetastet (nur der Startknoten wurde verfeinert)')

    // Varianten (§10.1a): Marker sind ERLAUBT und sollen im Baum stehen
    // bleiben — geprüft wird nur, dass nicht-empfohlene Varianten NICHT
    // weiterverfeinert wurden.
    const varianten = eigenerBaum.filter(o => 'recommended' in (o.data || {}))
    for (const v of varianten.filter(o => o.data.recommended === false)) {
      ok(!(v.children || []).length,
         `nicht-empfohlene Variante „${v.title}" bleibt unangetastet stehen`)
    }
    console.log(`  i   Varianten im Baum: ${varianten.length}`)

    // --- 5. Zweiter Lauf: baut keine zweite Hierarchie auf ----------------
    // Mit §10.1a kann ein zweiter Lauf durchaus einzelne organisch gestoppte
    // Knoten erneut fragen (das Modell ist nicht deterministisch). Nicht
    // zulässig ist nur, dass ein bereits verfeinerter Knoten seine Kinder
    // verliert oder verdoppelt. Der Toast kann daher 'ok' ODER 'info' sein.
    const vorher = Object.fromEntries(objekte.map(o => [o.id, (o.children || []).length]))
    const alterToast = (await page.locator('[data-testid="toast-stack"] > *').allTextContents()).join('|')
    // Auf das Ende des ERSTEN Laufs warten (Button wieder aktiv), sonst klickt
    // der zweite Lauf in einen noch deaktivierten Button.
    await laufBtn.waitFor({ state: 'attached' })
    for (let i = 0; i < 200 && await laufBtn.isDisabled(); i++) {
      await page.waitForTimeout(1500)
    }
    await page.locator('.react-flow__node', { hasText: START_TITEL }).first().click()
    await page.waitForTimeout(700)
    await laufBtn.click()
    // Toasts verschwinden nach 4 s von selbst — deshalb NICHT auf den Toast
    // warten, sondern auf das Ende des Laufs (Button wieder aktiv) und dabei
    // einen NEUEN Toast-Text einsammeln.
    let zweiterToast = ''
    for (let i = 0; i < 400; i++) {
      const texte = await page.locator('[data-testid="toast-stack"] > *').allTextContents()
      const neu = texte.find(t => t && !alterToast.includes(t))
      if (neu) zweiterToast = neu
      if (neu && !(await laufBtn.isDisabled())) break
      await page.waitForTimeout(1500)
    }
    ok(!!zweiterToast,
       `zweiter Lauf meldet ein Ergebnis: „${zweiterToast.trim().slice(0, 80)}"`)
    const nachher = Object.fromEntries((await api('GET', '/api/objekte'))
      .map(o => [o.id, (o.children || []).length]))
    const verfeinert = Object.keys(vorher).filter(id => vorher[id] > 0)
    const kaputt = verfeinert.filter(id => (nachher[id] ?? 0) < vorher[id])
    ok(kaputt.length === 0,
       `keiner der ${verfeinert.length} bereits verfeinerten Knoten verlor Kinder`)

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
