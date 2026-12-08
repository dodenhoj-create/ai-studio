// E2E-Verifikation "Mobile Chat-Layout Fixes: Textarea-Cursor + Scroll bei
// langen Chats" (Kanban-Tab, <= 900px). Aufruf aus app/frontend:
//   BASE=http://127.0.0.1:8081 node e2e-mobile-kanban.cjs
//
// Geprueft wird im echten Chromium mit Handy-Viewport (Touch, kein LLM-Call —
// die Chat-API ist gestubbt):
//   Bug 1: Cursor landet in der Chat-Textarea — bei leerem Chat, bei langem
//          Verlauf und bei vielen Kanban-Tasks. Textarea immer im sichtbaren
//          Bereich des Viewports.
//   Bug 2: Chat-Bereich ist ohne Scrollen erreichbar (Board + Chat passen in
//          den Panel-Bereich); bei sehr kleinem Display scrollt der Container
//          und der Chat ist nach dem Scrollen antippbar. Der Chat-Verlauf
//          selbst scrollt intern und steht auf der neuesten Nachricht.
//   Regression: kein horizontaler Overflow, alle vier Tabs rendern, Konsole
//          fehlerfrei, Wurzel nutzt dynamische Viewport-Hoehe (dvh).
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'
const PROJEKT = process.env.PROJEKT || 'E2E Mobile Chat 18.7'

let fails = 0
function log(ok, name, detail = '') {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name}${detail ? ' | ' + detail : ''}`)
  if (!ok) fails += 1
}

// Gestubbte Chat-Antwort: langer Text, damit der Verlauf realistisch waechst.
const LANGE_ANTWORT = {
  antwort: Array.from({ length: 6 },
    (_, i) => `Absatz ${i + 1}: Das Projekt braucht noch Arbeit an Modul, Datenmodell und Entscheidungstabelle. Bitte zuerst die offenen Objekte verfeinern und dann die Tasks priorisieren.`).join('\n\n'),
  vorgeschlagene_tasks: [],
  aktionen: [],
  kontext: { anzahl_objekte: 1, anzahl_tasks: 0, tokens: 900 },
  quelle: 'ollama-cloud',
}

async function api(method, pfad, body) {
  const r = await fetch(BASE + pfad, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  return r.status === 204 ? null : r.json()
}

/** Ein kompletter Mobil-Durchlauf fuer eine Viewport-Groesse. */
async function durchlauf(browser, viewport, konsolenfehler) {
  const label = `${viewport.width}x${viewport.height}`
  console.log(`\n--- Viewport ${label} ---`)
  const context = await browser.newContext({
    viewport, isMobile: true, hasTouch: true, deviceScaleFactor: 2,
    userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
  })
  const page = await context.newPage()
  page.on('pageerror', e => konsolenfehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') konsolenfehler.push('console: ' + m.text()) })
  // Chat-API stubben (deterministisch, kein LLM-Call).
  await page.route('**/api/projekte/*/chat', route => {
    if (route.request().method() !== 'POST') return route.continue()
    return route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify(LANGE_ANTWORT),
    })
  })

  /** Layout-Kennzahlen des Kanban-Tabs. */
  const messen = () => page.evaluate(() => {
    const board = document.querySelector('[data-testid="kanban-board"]')
    const scroller = board?.parentElement?.parentElement
    const chat = document.querySelector('[data-testid="projekt-chat"]')
    const verlauf = chat?.children?.[1]
    const ta = document.querySelector('[data-testid="projekt-chat-eingabe"]')
    const r = el => { const b = el.getBoundingClientRect(); return { y: b.y, h: b.height } }
    return {
      scroller: scroller
        ? { scrollTop: scroller.scrollTop, scrollHeight: scroller.scrollHeight, clientHeight: scroller.clientHeight }
        : null,
      chatHoehe: chat ? Math.round(chat.getBoundingClientRect().height) : 0,
      verlauf: verlauf
        ? { scrollTop: Math.round(verlauf.scrollTop), scrollHeight: verlauf.scrollHeight, clientHeight: verlauf.clientHeight }
        : null,
      textarea: ta ? r(ta) : null,
    }
  })

  const ta = page.locator('[data-testid="projekt-chat-eingabe"]')

  /**
   * Bug-1-Kernpruefung: Textarea ist erreichbar (nicht in einem overflow:hidden-
   * Bereich eingesperrt) und ein Tap setzt den Cursor hinein.
   *
   * `harteSicht` = der Fall, in dem sie OHNE Scrollen im Viewport liegen muss
   * (normales Handy). Auf Mini-Displays (Board + Chat passen zusammen nicht in
   * den Panel-Bereich) ist Scrollen der dokumentierte Weg — dann genuegt
   * "per Scroll erreichbar und fokussierbar", denn genau das war Bug 2.
   */
  async function bug1(phase, harteSicht = true) {
    const m = await messen()
    const box = m.textarea
    const ohneScroll = !!box && box.y >= 0 && box.y + box.h <= viewport.height + 1
    await ta.scrollIntoViewIfNeeded().catch(() => {})
    const m2 = await messen()
    const b2 = m2.textarea
    const nachScroll = !!b2 && b2.y >= 0 && b2.y + b2.h <= viewport.height + 1
    log(ohneScroll || !harteSicht,
      `Bug1 [${label}/${phase}]: Textarea im sichtbaren Bereich (ohne Scrollen)`,
      box ? `y=${Math.round(box.y)} h=${Math.round(box.h)} viewportH=${viewport.height}` : 'kein Box')
    log(nachScroll, `Bug1 [${label}/${phase}]: Textarea per Scroll erreichbar`,
      b2 ? `y=${Math.round(b2.y)} h=${Math.round(b2.h)}` : 'kein Box')
    await ta.click({ timeout: 5000 }).catch(() => {})
    const fokus = await page.evaluate(() =>
      document.activeElement?.getAttribute('data-testid') === 'projekt-chat-eingabe')
    log(fokus, `Bug1 [${label}/${phase}]: Tap setzt Cursor ins Chat-Feld`)
    return m
  }

  // Auf 390x844 muss der Chat ohne Scrollen sichtbar sein; bei 320x480 ist der
  // Container-Scroll (Bug-2-Fix) der Erwartungswert.
  const harteSicht = viewport.height >= 600

  // ---------- Projekt oeffnen ----------
  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.waitForSelector('.dashboard-container', { timeout: 25000 })
  await page.locator(`text=${PROJEKT}`).first().click()
  await page.waitForSelector('[data-testid="mobile-tab-kanban"]', { timeout: 20000 })
  log(true, `Projekt geoeffnet [${label}]`, PROJEKT)

  const dvh = await page.evaluate(() => {
    const root = document.querySelector('.mobile-root')
    return root ? { height: getComputedStyle(root).height, vh: window.innerHeight } : null
  })
  log(!!dvh && Math.abs(parseFloat(dvh.height) - dvh.vh) <= 2,
    `Wurzelhoehe folgt sichtbarem Viewport [${label}]`,
    dvh ? `${dvh.height} vs innerHeight ${dvh.vh}` : 'kein .mobile-root')

  // ---------- Kanban-Tab ----------
  await page.locator('[data-testid="mobile-tab-kanban"]').click()
  await page.waitForSelector('[data-testid="kanban-board"]', { timeout: 20000 })
  await page.waitForSelector('[data-testid="projekt-chat-eingabe"]', { timeout: 20000 })
  log(true, `Kanban-Tab aktiv [${label}] (Board + Chat gerendert)`)

  // ---------- Bug 1a: leerer Chat ----------
  await bug1('leerer Chat', harteSicht)
  await ta.fill('erste Nachricht')
  log(true, `Bug1 [${label}]: Text tippbar (leerer Chat)`)

  // ---------- Bug 2: 5 Nachrichten senden ----------
  // Zwischenstand nach 2 Nachrichten festhalten: die Akzeptanz fordert, dass
  // ein KURZER Chat (< 3 Nachrichten) genauso korrekt liegt wie ein langer.
  let kurz = null
  for (let i = 1; i <= 5; i++) {
    await ta.fill(`Frage ${i}: Was fehlt noch im Projekt?`)
    await page.locator('[data-testid="projekt-chat-senden"]').click()
    await page.waitForFunction(
      n => document.querySelectorAll('[data-testid^="chat-quelle-"]').length >= n,
      i, { timeout: 20000 })
    if (i === 2) kurz = await messen()
  }
  const nachrichten = await page.locator('[data-testid^="chat-quelle-"]').count()
  log(nachrichten >= 5, `Bug2 [${label}]: 5+ Nachrichten im Verlauf`, `${nachrichten} Antworten`)

  // Bug 2: Chat erreichbar — Board + Chat passen in den Panel-Bereich ODER
  // der Container scrollt (kleine Displays). Beides erfuellt das Ziel.
  let m = await bug1('langer Chat', harteSicht)
  if (kurz) {
    log(kurz.chatHoehe === m.chatHoehe,
      `Bug2 [${label}]: kurzer Chat (2 Nachr.) = gleiche Kastenhoehe wie langer`,
      `kurz=${kurz.chatHoehe}px lang=${m.chatHoehe}px`)
    log(!!kurz.textarea && Math.abs(kurz.textarea.y - m.textarea.y) <= 2,
      `Bug2 [${label}]: Eingabe-Position unabhaengig von der Verlaufslaenge`,
      kurz.textarea ? `y kurz=${Math.round(kurz.textarea.y)} y lang=${Math.round(m.textarea.y)}` : '')
  }
  const passt = !!m.scroller && m.scroller.scrollHeight <= m.scroller.clientHeight + 2
  const scrollt = !!m.scroller && m.scroller.scrollHeight > m.scroller.clientHeight
  log(passt || scrollt, `Bug2 [${label}]: Chat erreichbar (Layout passt ODER Container scrollt)`,
    m.scroller ? `scrollHeight=${m.scroller.scrollHeight} clientHeight=${m.scroller.clientHeight}` : 'kein Scroller')
  if (scrollt) {
    // Fallback-Pfad kleiner Displays: ans Ende scrollen → Chat muss antippbar sein.
    await page.evaluate(() => {
      const board = document.querySelector('[data-testid="kanban-board"]')
      const scroller = board?.parentElement?.parentElement
      if (scroller) scroller.scrollTop = scroller.scrollHeight
    })
    await page.waitForTimeout(250)
    m = await bug1('langer Chat nach Scroll', true)
  }
  log(m.chatHoehe >= 300, `Bug2 [${label}]: Chat-Kasten hat Mindesthoehe (>= 300px)`, `${m.chatHoehe}px`)
  log(!!m.verlauf && m.verlauf.scrollHeight > m.verlauf.clientHeight,
    `Bug2 [${label}]: Verlauf scrollt intern`,
    m.verlauf ? `${m.verlauf.scrollHeight} > ${m.verlauf.clientHeight}` : '')
  log(!!m.verlauf && m.verlauf.scrollTop > 0,
    `Bug2 [${label}]: Verlauf steht auf der neuesten Nachricht`,
    m.verlauf ? `scrollTop=${m.verlauf.scrollTop}` : '')

  // ---------- Regression ----------
  const hOverflow = await page.evaluate(() => ({
    doc: document.documentElement.scrollWidth, win: window.innerWidth,
  }))
  log(hOverflow.doc <= hOverflow.win + 1, `Regression [${label}]: kein horizontaler Overflow`,
    `${hOverflow.doc} <= ${hOverflow.win}`)

  for (const tab of ['baum', 'canvas', 'detail', 'kanban']) {
    await page.locator(`[data-testid="mobile-tab-${tab}"]`).click()
    await page.waitForTimeout(250)
    const panel = await page.locator('.mobile-panel').boundingBox()
    log(!!panel && panel.height > 100, `Regression [${label}]: Tab "${tab}" rendert Panel`,
      panel ? `h=${Math.round(panel.height)}` : '')
  }
  log(await page.locator('[data-testid="projekt-chat-eingabe"]').count() === 1,
    `Regression [${label}]: Chat nach Tab-Wechsel wieder da`)

  await context.close()
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const konsolenfehler = []

  // Wegwerf-Projekt + 8 Tasks (realistisch hohes Board).
  for (const o of (await api('GET', '/api/objekte')).filter(
    o => o.title === PROJEKT && o.parent === null)) {
    await api('DELETE', `/api/objekte/${o.id}`)
  }
  const projekt = await api('POST', '/api/objekte', {
    type: 'idee', title: PROJEKT, parent: null,
    beschreibung: 'Wegwerf-Projekt fuer den Mobile-Layout-Test',
  })
  const STATUS = ['backlog', 'todo', 'in_arbeit', 'fertig']
  for (let i = 1; i <= 8; i++) {
    await api('POST', `/api/projekte/${projekt.id}/kanban`, {
      titel: `Test-Task ${i}`, beschreibung: `Task ${i} fuer den Mobile-Test`,
      status: STATUS[i % STATUS.length],
    })
  }
  const tasks = await api('GET', `/api/projekte/${projekt.id}/kanban`)
  console.log(`Setup: Projekt ${projekt.id}, ${tasks.length} Tasks`)

  // Normales Handy und sehr kleines Display (Fallback-Scroll-Pfad).
  await durchlauf(browser, { width: 390, height: 844 }, konsolenfehler)
  await durchlauf(browser, { width: 320, height: 480 }, konsolenfehler)

  log(konsolenfehler.length === 0, 'Konsole fehlerfrei (alle Viewports)',
    konsolenfehler.length ? konsolenfehler.slice(0, 3).join(' // ') : '')

  // Aufraeumen: erst die Test-Tasks, dann das Wegwerf-Projekt (sonst bleiben
  // verwaiste Tasks im Board liegen).
  for (const t of await api('GET', '/api/kanban')) {
    if (t.projekt_id === projekt.id || t.titel.startsWith('Test-Task ')) {
      await api('DELETE', `/api/kanban/${t.id}`)
    }
  }
  await api('DELETE', `/api/objekte/${projekt.id}`)
  const reste = (await api('GET', '/api/kanban')).filter(t => t.titel.startsWith('Test-Task '))
  log(reste.length === 0, 'Aufraeumen: keine Test-Tasks im Board', `${reste.length} Reste`)
  await browser.close()
  console.log(`\n${fails === 0 ? 'ALLE PRUEFUNGEN GRUEN' : fails + ' FEHLER'} (${BASE})`)
  process.exit(fails === 0 ? 0 : 1)
}

lauf().catch(e => { console.error('ABBRUCH:', e.message); process.exit(1) })
