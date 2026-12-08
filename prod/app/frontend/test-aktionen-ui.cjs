// E2E-Verifikation "Agentic Actions — Chat steuert Canvas" (§18.5, Schritt 3).
// Aufruf: NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules node test-aktionen-ui.cjs
//
// Aufbau: Die Wirkung der Aktionen wird mit GESTUBBTEN Chat-Antworten geprüft
// (page.route) — nur so ist deterministisch, welche Aktion wann läuft. Am Ende
// läuft ein ECHTER Chat-Durchlauf (Sidecar/LLM) gegen das Backend, um die
// Validierung und die Aktions-Erzeugung im Live-Pfad zu belegen.
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const IDEE = process.env.IDEE || 'E2E-Aktion-Check'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'
/** ECHT=0 → der reale Sidecar-Durchlauf wird übersprungen (schnelle Läufe). */
const ECHTER_LAUF = process.env.ECHT !== '0'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

/** Chat-URL-Muster (POST) — für Stub und waitForResponse. */
const CHAT_URL = '**/api/projekte/*/chat'

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'networkidle' })

  // ---------- 0. Reste früherer (abgebrochener) Läufe entfernen ----------
  // Der Chat-Verlauf liegt seit Schritt 3 in der App, ein abgebrochener Lauf
  // lässt also ggf. ein Prüfprojekt stehen — sonst gibt es zwei Projekte mit
  // demselben Titel und die Objekt-Suche wird mehrdeutig.
  const alte = await page.evaluate(async (titel) => {
    const d = await (await fetch('/api/objekte')).json()
    const alt = d.filter(o => o.title === titel && o.parent === null)
    for (const o of alt) await fetch('/api/objekte/' + o.id, { method: 'DELETE' })
    return alt.length
  }, IDEE)
  if (alte > 0) log(true, 'Reste früherer Läufe entfernt', `projekte=${alte}`)

  // ---------- 1. Prüfprojekt anlegen (Idee + Konzept-Kind) ----------
  await page.getByRole('button', { name: /Neues Projekt/ }).first().click()
  await page.getByPlaceholder('z.B. Kreditvergabe-App').fill(IDEE)
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForSelector('.react-flow__node', { timeout: 20000 })
  await page.waitForTimeout(700)

  const ideeId = await page.evaluate(async (titel) => {
    const d = await (await fetch('/api/objekte')).json()
    const o = d.find(x => x.title === titel && x.parent === null)
    return o ? o.id : null
  }, IDEE)
  log(!!ideeId, 'Prüfprojekt-ID ermittelt', String(ideeId))

  const konzept = await page.evaluate(async (parent) => {
    const r = await fetch('/api/objekte', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'konzept', title: 'Login-Konzept', parent }),
    })
    return r.json()
  }, ideeId)
  log(!!konzept.id, 'Kind-Objekt „Login-Konzept“ angelegt', String(konzept.id))

  // ---------- 2. Kanban-View: Chat + Toasts ----------
  await page.getByTestId('desktop-view-kanban').click()
  await page.waitForSelector('[data-testid="projekt-chat"]', { timeout: 15000 })
  log(await page.getByTestId('toast-stack').count() === 0,
    'Toast-Stack: vor der ersten Aktion leer', 'count=0')

  // Auto-Execute-Toggle vorhanden und standardmäßig AUS
  const autoBox = page.getByTestId('chat-auto-ausfuehren')
  log(await autoBox.count() === 1, 'Auto-Execute-Toggle vorhanden', `count=${await autoBox.count()}`)
  log(await autoBox.isChecked() === false,
    'Auto-Execute standardmäßig AUS (Aktionen brauchen einen Klick)', 'checked=false')

  // ---------- 3. Gestubbte Antwort: alle Aktionsarten ----------
  const stub = {
    antwort: 'Das Login-Konzept ist noch nicht verfeinert.',
    vorgeschlagene_tasks: [
      { titel: 'Stubbed-Task', beschreibung: 'Konzept verfeinern', objekt_id: konzept.id },
    ],
    aktionen: [
      // Aus dem Vorschlag entsteht serverseitig eine create_task-Aktion —
      // hier simuliert, damit die Karten-Deduplizierung geprüft wird.
      { aktion: 'create_task', titel: 'Stubbed-Task', beschreibung: 'Konzept verfeinern',
        objekt_id: konzept.id, quelle: 'sidecar-a2a', bestaetigt: false },
      { aktion: 'create_child', parent: ideeId, type: 'prozess',
        titel: 'Chat-Prozess', beschreibung: 'vom Chat angelegt',
        quelle: 'sidecar-a2a', bestaetigt: false },
      { aktion: 'expand', node: ideeId, quelle: 'sidecar-a2a', bestaetigt: false },
      { aktion: 'highlight', nodes: [konzept.id], reason: 'noch nicht verfeinert',
        quelle: 'sidecar-a2a', bestaetigt: false },
      { aktion: 'navigate', node: konzept.id, quelle: 'sidecar-a2a', bestaetigt: false },
    ],
    aktionen_verworfen: ['navigate: unbekannter node \'idee-fremd\''],
    kontext: { anzahl_objekte: 2, anzahl_tasks: 0, tokens: 900 },
    quelle: 'sidecar-a2a',
  }
  const stubRoute = async route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify(stub),
  })
  await page.route(CHAT_URL, stubRoute)

  const chatSenden = async (text) => {
    await page.getByTestId('projekt-chat-eingabe').fill(text)
    const p = page.waitForResponse(
      r => r.url().includes('/chat') && r.request().method() === 'POST' &&
           r.url().includes('/api/projekte/'), { timeout: 60000 })
    await page.getByTestId('projekt-chat-senden').click()
    return p
  }

  await chatSenden('Zeig mir die unvollständigen Objekte.')
  await page.waitForSelector('[data-testid="chat-aktionen-0"]', { timeout: 10000 })

  // Karten: 1 Vorschlag + 3 freie Aktionen (die create_task-Aktion des
  // Vorschlags wird auf die Vorschlag-Karte abgebildet — sonst gäbe es zwei
  // Karten für denselben Task). Wichtig: nur Karten-Wrapper zählen, nicht die
  // Buttons darin (deren testid beginnt ebenfalls mit "chat-aktion-").
  const KARTEN = '[data-testid^="chat-aktion-"][data-aktion]'
  const vorschlagKarten = await page.locator('[data-testid^="chat-vorschlag-"][data-aktion]').count()
  const aktionKarten = await page.locator(KARTEN).count()
  log(vorschlagKarten === 1 && aktionKarten === 4,
    'Aktions-Karten erscheinen unter der Antwort (1 Vorschlag + 4 Aktionen)',
    `vorschlaege=${vorschlagKarten} aktionen=${aktionKarten}`)

  const badge = await page.getByTestId('chat-aktionen-anzahl-0').innerText()
  log(/5 Aktionen/.test(badge), 'Aktions-Anzahl im Chat sichtbar', JSON.stringify(badge))

  const verworfen = await page.getByTestId('chat-verworfen-0').innerText()
  log(/1 ungültige Aktion/.test(verworfen),
    'Gefilterte Aktionen werden ausgewiesen (Backend-Diagnose, kein Fehler)',
    JSON.stringify(verworfen))

  const typen = await page.locator(KARTEN).evaluateAll(
    els => els.map(e => e.getAttribute('data-aktion')))
  log(['create_child', 'expand', 'highlight', 'navigate'].every(t => typen.includes(t)),
    'Alle Aktionsarten als Karten gerendert', JSON.stringify(typen))

  // ---------- 4. create_child: Klick legt Objekt an ----------
  const kindKarte = page.locator('[data-aktion="create_child"]').first()
  await kindKarte.getByRole('button').click()
  await page.waitForTimeout(1600)
  const kindStatus = await kindKarte.getAttribute('data-status')
  const kinder = await page.evaluate(async (parent) => {
    const d = await (await fetch('/api/objekte')).json()
    return d.filter(o => o.parent === parent).map(o => ({ id: o.id, title: o.title, type: o.type }))
  }, ideeId)
  log(kindStatus === 'ok' && kinder.some(k => k.title === 'Chat-Prozess' && k.type === 'prozess'),
    'create_child: Objekt im Backend angelegt und Karte auf „ausgeführt“',
    `status=${kindStatus} kinder=${JSON.stringify(kinder.map(k => k.title))}`)
  const kindToast = await page.locator('[data-testid="toast-ok"]').last().innerText()
  log(/Chat-Prozess/.test(kindToast), 'create_child: Bestätigungs-Toast sichtbar',
    JSON.stringify(kindToast))

  // ---------- 5. expand + highlight + navigate: Canvas reagiert ----------
  await page.locator('[data-aktion="expand"]').first().getByRole('button').click()
  await page.waitForTimeout(500)
  // highlight VOR der Navigation auslösen (3s-Fenster) — der Canvas ist nur in
  // der Arbeit-View sichtbar, die navigate-Aktion wechselt dorthin.
  await page.locator('[data-aktion="highlight"]').first().getByRole('button').click()
  await page.waitForTimeout(400)
  await page.locator('[data-aktion="navigate"]').first().getByRole('button').click()
  await page.waitForTimeout(1600)

  log(await page.locator('[data-testid="kanban-board"]').count() === 0,
    'navigate: wechselt aus dem Board in die Arbeit-View', 'board weg')

  const nodeTitel = await page.locator('.react-flow__node').allInnerTexts()
  log(nodeTitel.some(t => t.includes('Login-Konzept')) &&
      nodeTitel.some(t => t.includes('Chat-Prozess')),
    'expand: Zweig ist aufgeklappt (Kind- und Enkel-Objekt im Canvas sichtbar)',
    JSON.stringify(nodeTitel.map(t => t.split('\n')[0])))

  const hervor = await page.locator('.objekt-hervorgehoben').count()
  const hervorTitel = await page.locator('.objekt-hervorgehoben').allInnerTexts()
  log(hervor >= 1 && hervorTitel.join(' ').includes('Login-Konzept'),
    'highlight: Objekt trägt die gelbe Hervorhebung (Klasse + Border)', `count=${hervor}`)
  const highlightBorder = await page.locator('.objekt-hervorgehoben').first()
    .evaluate(el => getComputedStyle(el).borderColor)
  log(highlightBorder === 'rgb(251, 191, 36)',
    'highlight: Border ist #fbbf24 (2px)', highlightBorder)

  // Abbau nach 3 Sekunden
  await page.waitForTimeout(3200)
  log(await page.locator('.objekt-hervorgehoben').count() === 0,
    'highlight: läuft nach 3 Sekunden automatisch ab', 'count=0')

  // ---------- 6. create_task über die Vorschlag-Karte ----------
  await page.getByTestId('desktop-view-kanban').click()
  await page.waitForSelector('[data-testid="projekt-chat"]', { timeout: 10000 })
  const vorher = await page.evaluate(async (id) =>
    (await (await fetch(`/api/projekte/${id}/kanban`)).json()).length, ideeId)
  await page.locator('[data-testid^="chat-vorschlag-uebernehmen-"]').first().click()
  await page.waitForTimeout(1600)
  const nachher = await page.evaluate(async (id) =>
    (await (await fetch(`/api/projekte/${id}/kanban`)).json()).length, ideeId)
  const vorschlagStatus = await page.locator('[data-testid^="chat-vorschlag-"]').first()
    .getAttribute('data-status')
  log(nachher === vorher + 1, 'create_task: Vorschlag-Karte legt Kanban-Task an',
    `vorher=${vorher} nachher=${nachher}`)
  log(vorschlagStatus === 'ok', 'create_task: Karte zeigt Status „ausgeführt“',
    String(vorschlagStatus))

  // ---------- 7. Auto-Execute: Toggle führt alle Aktionen selbst aus ----------
  const autoStub = {
    antwort: 'Ich hebe die Lücke hervor und springe hin.',
    vorgeschlagene_tasks: [],
    aktionen: [
      { aktion: 'highlight', nodes: [konzept.id], reason: 'Auto-Lauf',
        quelle: 'sidecar-a2a', bestaetigt: false },
      { aktion: 'navigate', node: konzept.id, quelle: 'sidecar-a2a', bestaetigt: false },
    ],
    kontext: { anzahl_objekte: 3, anzahl_tasks: 1, tokens: 900 },
    quelle: 'sidecar-a2a',
  }
  await page.unroute(CHAT_URL)
  await page.route(CHAT_URL, async route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify(autoStub),
  }))
  await page.getByTestId('chat-auto-ausfuehren').check()
  log(await page.getByTestId('chat-auto-ausfuehren').isChecked(),
    'Auto-Execute-Toggle lässt sich einschalten', 'checked=true')
  await chatSenden('Hebe die Lücke hervor.')
  await page.waitForTimeout(2500)

  const autoToast = await page.locator('[data-testid="toast-ok"]').last().innerText()
  log(/Auto-Execute: 2\/2/.test(autoToast),
    'Auto-Execute: alle Aktionen der Antwort automatisch ausgeführt',
    JSON.stringify(autoToast))
  // Der Auto-Lauf endet mit navigate → Arbeit-View. Der Aktions-Status lebt in
  // App, der Chat wird beim Zurückwechseln also mit den Badges neu gerendert —
  // genau das wird hier geprüft (kein Verlust des Status über den View-Wechsel).
  log(await page.locator('.objekt-hervorgehoben').count() >= 1,
    'Auto-Execute: highlight wirkt im Canvas (navigate ist mitgelaufen)',
    `hervor=${await page.locator('.objekt-hervorgehoben').count()}`)

  await page.getByTestId('desktop-view-kanban').click()
  await page.waitForSelector('[data-testid="projekt-chat"]', { timeout: 10000 })
  const autoStatus = await page.locator('[data-aktion="highlight"]').last().getAttribute('data-status')
  log(autoStatus === 'ok',
    'Auto-Execute: Karten-Status überlebt den View-Wechsel (Chat-Verlauf in App)',
    String(autoStatus))
  // Beide Chat-Einträge müssen nach dem View-Wechsel noch da sein: Eintrag 0
  // (4 Aktionen) + Eintrag 1 (2 Aktionen). Genau das wäre ohne Auslagerung des
  // Verlaufs in App verloren gegangen — daher hier die Anzahl-Kontrolle.
  const verlaufKarten = await page.locator(KARTEN).count()
  const frageBubbles = await page.locator('[data-testid="projekt-chat"]').innerText()
  log(verlaufKarten === 6 && frageBubbles.includes('Zeig mir die unvollständigen Objekte'),
    'Auto-Execute: Chat-Verlauf bleibt nach navigate erhalten (alte Karten sichtbar)',
    `karten=${verlaufKarten} alterFrage=${frageBubbles.includes('Zeig mir die unvollständigen Objekte')}`)

  // Toggle wieder aus (der echte Lauf prüft die manuelle Bestätigung)
  await page.getByTestId('chat-auto-ausfuehren').uncheck()

  // ---------- 8. Echter Lauf: Backend erzeugt + validiert Aktionen ----------
  if (ECHTER_LAUF) {
    await page.unroute(CHAT_URL)
    // Prompt mit expliziter Aktions-Aufforderung: nur so liefert das Modell
    // zuverlässig Aktionen (sonst ist der Check leer-positiv).
    const resp = await chatSenden(
      'Nutze deine Aktionen: hebe das Login-Konzept mit highlight hervor ' +
      '(reason: fehlt noch), klappe die Idee auf (expand) und navigiere dann ' +
      'zum Login-Konzept (navigate).')
    const json = await resp.json()
    const anzahl = (json.aktionen || []).length
    log(Array.isArray(json.aktionen) && anzahl > 0,
      'Echter Lauf: Response enthält aktionen[] (§18.5)',
      `quelle=${json.quelle} aktionen=${anzahl} ` +
      `typen=${JSON.stringify((json.aktionen || []).map(a => a.aktion))}`)
    log(anzahl > 0 && (json.aktionen || []).every(a =>
        a.quelle === json.quelle && a.bestaetigt === false),
      'Echter Lauf: alle Aktionen tragen quelle und sind unbestätigt',
      JSON.stringify((json.aktionen || [])[0] || null))
    const gueltigeIds = new Set([ideeId, konzept.id])
    const ziele = []
    ;(json.aktionen || []).forEach(a => {
      if (a.node) ziele.push(a.node)
      ;(a.nodes || []).forEach(n => ziele.push(n))
      if (a.parent) ziele.push(a.parent)
      if (a.objekt_id) ziele.push(a.objekt_id)
    })
    log(ziele.every(z => gueltigeIds.has(z)),
      'Echter Lauf: alle Aktions-Ziele sind Objekte DIESES Projekts (Validierung griff)',
      JSON.stringify(ziele))
    if (anzahl > 0) {
      // Nur die Karten DIESER Antwort zählen: der Verlauf enthält die Karten
      // aller früheren Nachrichten. Der Eintrag-Index steckt in der testid.
      const ei = await page.locator('[data-testid^="chat-quelle-"]').count() - 1
      const karten = await page.locator(
        `[data-testid^="chat-aktion-${ei}-"][data-aktion], ` +
        `[data-testid^="chat-vorschlag-${ei}-"][data-aktion]`
      ).count()
      log(karten === anzahl,
        'Echter Lauf: jede Aktion hat genau eine Karte im UI (Vorschläge eingerechnet)',
        `ei=${ei} karten=${karten} aktionen=${anzahl} ` +
        `vorschlaege=${(json.vorgeschlagene_tasks || []).length}`)
    }
  } else {
    log(true, 'Echter Lauf: übersprungen (ECHT=0)', '-')
    await page.unroute(CHAT_URL)
  }

  // ---------- 9. Mobile: Aktions-Karten als antippbare Liste ----------
  const mobile = await browser.newPage({
    viewport: { width: 430, height: 900 }, isMobile: true, hasTouch: true,
  })
  const mobileFehler = []
  mobile.on('pageerror', e => mobileFehler.push(String(e)))
  await mobile.goto(BASE, { waitUntil: 'networkidle' })
  await mobile.waitForTimeout(800)
  await mobile.locator('.projekt-grid').getByText(IDEE, { exact: false }).first().click()
  await mobile.waitForTimeout(1800)
  await mobile.getByTestId('mobile-tab-kanban').click()
  await mobile.waitForSelector('[data-testid="projekt-chat"]', { timeout: 15000 })
  await mobile.route(CHAT_URL, async route => route.fulfill({
    status: 200, contentType: 'application/json', body: JSON.stringify(autoStub),
  }))
  await mobile.getByTestId('projekt-chat-eingabe').fill('Hebe die Lücke hervor.')
  await mobile.getByTestId('projekt-chat-senden').click()
  await mobile.waitForSelector('[data-testid="chat-aktionen-0"]', { timeout: 30000 })

  const mKarten = await mobile.locator('[data-testid^="chat-aktion-"][data-aktion]').count()
  log(mKarten === 2, 'Mobile: Aktions-Karten als Liste sichtbar', `karten=${mKarten}`)
  const mHoehe = await mobile.locator('[data-testid^="chat-aktion-ausfuehren-"]').first()
    .evaluate(el => el.getBoundingClientRect().height)
  log(mHoehe >= 34, 'Mobile: Ausführen-Button ist ein 34px+-Touch-Target', `hoehe=${mHoehe}`)
  // Antippen führt die Aktion aus: der Tab bleibt (Mobile schaltet bei navigate
  // NICHT weg), der Toast belegt den Klick.
  await mobile.locator('[data-testid^="chat-aktion-ausfuehren-"]').first().click()
  await mobile.waitForTimeout(1200)
  const mStatus = await mobile.locator('[data-aktion="highlight"]').first().getAttribute('data-status')
  const mToast = await mobile.locator('[data-testid="toast-info"]').last().innerText()
  log(mStatus === 'ok' && /hervorgehoben/.test(mToast),
    'Mobile: Tippen auf die Karte führt die Aktion aus',
    `status=${mStatus} toast=${JSON.stringify(mToast)}`)
  log(mobileFehler.length === 0, 'Mobile: keine JS-Fehler', mobileFehler.join(' | ') || 'keine')
  await mobile.close()

  // ---------- 10. Aufräumen ----------
  const weg = await page.evaluate(async (id) => {
    const alle = await (await fetch('/api/kanban')).json()
    for (const t of alle.filter(t => t.projekt_id === id)) {
      await fetch('/api/kanban/' + t.id, { method: 'DELETE' })
    }
    return (await (await fetch('/api/objekte/' + id, { method: 'DELETE' })).json())
  }, ideeId)
  log(weg.geloescht >= 3, 'E2E-Prüfprojekt (Idee + 2 Kinder) gelöscht', JSON.stringify(weg))

  const echteFehler = fehler.filter(f => !/404 \(Not Found\)/.test(f))
  log(echteFehler.length === 0, 'Keine JS-Fehler (Desktop)',
    echteFehler.slice(0, 3).join(' | ') || `keine (gefiltert: ${fehler.length - echteFehler.length} erwartete 404)`)

  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH:', e.message); process.exitCode = 1 })
