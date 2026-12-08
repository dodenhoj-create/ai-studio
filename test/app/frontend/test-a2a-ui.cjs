// E2E-Verifikation "A2A-Routing Projekt-Chat" (Test-Container 8081, Konzept §18.2).
// Prüft im echten Browser: Quelle-Badge, Aktionen, Sidecar-Fallback-Warnung.
// Aufruf: NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules node test-a2a-ui.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const IDEE = process.env.IDEE || 'E2E-A2A-Check'
/** FALLBACK=1 → Sidecar ist absichtlich gestoppt, Fallback wird erwartet. */
const ERWARTE_FALLBACK = process.env.FALLBACK === '1'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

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

  // ---------- 1. Backend-Diagnose ----------
  await page.goto(BASE, { waitUntil: 'networkidle' })
  const status = await page.evaluate(async () => {
    const r = await fetch('/api/a2a/status')
    return { code: r.status, body: await r.json() }
  })
  log(status.code === 200 && status.body.aktiv &&
      (ERWARTE_FALLBACK ? !status.body.erreichbar : status.body.erreichbar),
    `GET /api/a2a/status: aktiv${ERWARTE_FALLBACK ? ' + NICHT erreichbar (Sidecar gestoppt)' : ' + erreichbar'}`,
    JSON.stringify(status.body))

  // ---------- 2. Prüfprojekt + Chat-View ----------
  await page.getByRole('button', { name: /Neues Projekt/ }).first().click()
  await page.getByPlaceholder('z.B. Kreditvergabe-App').fill(IDEE)
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForSelector('.react-flow__node', { timeout: 20000 })
  await page.waitForTimeout(600)

  const ideeId = await page.evaluate(async (titel) => {
    const d = await (await fetch('/api/objekte')).json()
    const o = d.find(x => x.title === titel && x.parent === null)
    return o ? o.id : null
  }, IDEE)
  log(!!ideeId, 'Prüfprojekt-ID ermittelt', String(ideeId))

  await page.getByTestId('desktop-view-kanban').click()
  await page.waitForSelector('[data-testid="projekt-chat"]', { timeout: 15000 })

  // ---------- 3. Frage an den Sidecar ----------
  const frage = process.env.FRAGE || 'Nenne in einem kurzen Satz die IDs der Objekte dieses Projekts.'
  await page.getByTestId('projekt-chat-eingabe').fill(frage)
  const antwortPromise = page.waitForResponse(
    r => r.url().includes('/chat') && r.request().method() === 'POST' &&
         r.url().includes('/api/projekte/'), { timeout: 400000 })
  await page.getByTestId('projekt-chat-senden').click()
  const resp = await antwortPromise
  const json = await resp.json()
  log(resp.status() === 200 && json.antwort.length > 10,
    'Projekt-Chat über Sidecar: Antwort erhalten',
    `status=${resp.status()} quelle=${json.quelle} len=${(json.antwort || '').length}`)
  if (ERWARTE_FALLBACK) {
    log(json.quelle === 'ollama-cloud',
      'Fallback: Response meldet quelle=ollama-cloud (Sidecar gestoppt)',
      `quelle=${json.quelle}`)
    log(/Sidecar nicht verfügbar/.test(json.warnung || ''),
      'Fallback: Response nennt den Grund in warnung',
      JSON.stringify((json.warnung || '').slice(0, 140)))
    log(!json.sidecar, 'Fallback: keine Sidecar-Metadaten', JSON.stringify(json.sidecar || null))
    log(Array.isArray(json.aktionen),
      'Fallback: aktionen[] trotzdem gefüllt (§18.5)',
      `aktionen=${(json.aktionen || []).length} quelle=${(json.aktionen || [])[0]?.quelle}`)
    const badge = await page.getByTestId('chat-quelle-0').innerText()
    log(/LLM direkt/.test(badge), 'Fallback: Quelle-Badge zeigt "LLM direkt"',
      JSON.stringify(badge))
    const warnungBox = await page.getByTestId('chat-warnung-0').innerText()
    log(/Sidecar nicht verfügbar/.test(warnungBox),
      'Fallback: Warnungs-Box im UI sichtbar', JSON.stringify(warnungBox.slice(0, 140)))
  } else {
    log(json.quelle === 'sidecar-a2a',
      'Response meldet quelle=sidecar-a2a', `quelle=${json.quelle} warnung=${json.warnung || '-'}`)
    log(!!json.sidecar && !!json.sidecar.task_id,
      'Response enthält Sidecar-Metadaten (task_id/context_id/agent)',
      JSON.stringify(json.sidecar))
    log(Array.isArray(json.aktionen),
      'Response enthält aktionen[] (§18.5)',
      `aktionen=${(json.aktionen || []).length} vorschlaege=${(json.vorgeschlagene_tasks || []).length}`)
    log((json.aktionen || []).every(a =>
        a.aktion === 'create_task' && a.bestaetigt === false && a.quelle === 'sidecar-a2a'),
      'Aktionen sind create_task, unbestätigt, quelle=sidecar-a2a',
      JSON.stringify((json.aktionen || [])[0] || null))
    log(!json.warnung, 'Kein Fallback-Fallback-Hinweis beim Sidecar-Lauf',
      String(json.warnung || 'keine Warnung'))
  }

  // ---------- 4. Badge + Aktionen im UI ----------
  const quelleBadge = await page.getByTestId('chat-quelle-0').innerText()
  log(ERWARTE_FALLBACK ? /LLM direkt/.test(quelleBadge) : /Sidecar \(A2A\)/.test(quelleBadge),
    `Quelle-Badge zeigt "${ERWARTE_FALLBACK ? 'LLM direkt' : 'Sidecar (A2A)'}"`,
    JSON.stringify(quelleBadge))
  const chatText = await page.locator('[data-testid="projekt-chat"]').innerText()
  log(chatText.includes(frage), 'Chat zeigt die eigene Nachricht',
    JSON.stringify(chatText.slice(0, 80)))
  const aktionenHinweis = /(\d+) Aktion(en)?/.exec(chatText)
  log((json.aktionen || []).length === 0 || !!aktionenHinweis,
    'Aktions-Anzahl im UI sichtbar (falls Aktionen vorhanden)',
    `aktionen=${(json.aktionen || []).length} hinweis=${JSON.stringify(aktionenHinweis && aktionenHinweis[0])}`)
  log(ERWARTE_FALLBACK !== !(await page.getByTestId('chat-warnung-0').count()),
    ERWARTE_FALLBACK ? 'Warnungs-Box im UI vorhanden (Fallback-Lauf)'
                    : 'Keine Fallback-Warnung im UI beim Sidecar-Lauf',
    ERWARTE_FALLBACK ? 'vorhanden' : 'nicht vorhanden')

  // ---------- 5. Übernehmen-Karte erzeugt weiterhin einen Task ----------
  const vorschlagCount = await page.locator('[data-testid^="chat-vorschlag-"]').count()
  if (vorschlagCount > 0) {
    const vorher = await page.evaluate(async (id) =>
      (await (await fetch(`/api/projekte/${id}/kanban`)).json()).length, ideeId)
    await page.locator('[data-testid^="chat-vorschlag-uebernehmen-"]').first().click()
    await page.waitForTimeout(1500)
    const nachher = await page.evaluate(async (id) =>
      (await (await fetch(`/api/projekte/${id}/kanban`)).json()).length, ideeId)
    log(nachher === vorher + 1, 'Sidecar-Vorschlag "Übernehmen" legt Kanban-Task an',
      `vorher=${vorher} nachher=${nachher}`)
  } else {
    log(true, 'Kein Task-Vorschlag in dieser Antwort (legitim)', 'Anzahl=0')
  }

  log(fehler.length === 0, 'Keine JS-Fehler in der Konsole', fehler.slice(0, 3).join(' | '))

  // Aufräumen: Prüfprojekt wieder löschen
  if (ideeId) {
    await page.evaluate(async (id) => {
      await fetch(`/api/objekte/${id}`, { method: 'DELETE' })
    }, ideeId)
  }
  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH:', e.message); process.exitCode = 1 })
