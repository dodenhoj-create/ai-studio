// E2E-Verifikation "Kanban-Board + Projekt-Chat" (Test-Container 8081).
// Aufruf: NODE_PATH=C:/Users/dodenhoj/AppData/Local/hermes/hermes-agent/node_modules node test-kanban-ui.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const IDEE = process.env.IDEE || 'E2E-Kanban-Check'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function lauf() {
  const browser = await chromium.launch({ executablePath: CHROME })
  const page = await browser.newPage({ viewport: { width: 1400, height: 950 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'networkidle' })

  // ---------- 1. Prüfprojekt anlegen ----------
  await page.getByRole('button', { name: /Neues Projekt/ }).first().click()
  await page.getByPlaceholder('z.B. Kreditvergabe-App').fill(IDEE)
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForSelector('.react-flow__node', { timeout: 20000 })
  await page.waitForTimeout(800)

  const ideeId = await page.evaluate(async (titel) => {
    const d = await (await fetch('/api/objekte')).json()
    const o = d.find(x => x.title === titel && x.parent === null)
    return o ? o.id : null
  }, IDEE)
  log(!!ideeId, 'Prüfprojekt-ID ermittelt', String(ideeId))

  // Kind-Objekt für den Objekt-Link (über den "+"-Dialog am Wurzel-Node)
  await page.locator('.objekt-add-child').first().click()
  await page.getByLabel(/Typ \*/).waitFor({ timeout: 10000 })
  await page.getByPlaceholder('z.B. Docker-Setup').fill('Login-Modul')
  await page.waitForTimeout(600)
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForTimeout(1500)

  // ---------- 2. Kanban-View sichtbar + vier Spalten ----------
  const kanbanTab = page.getByTestId('desktop-view-kanban')
  log(await kanbanTab.count() > 0, 'Desktop: Kanban-View-Umschalter vorhanden',
    `count=${await kanbanTab.count()}`)
  await kanbanTab.click()
  await page.waitForSelector('[data-testid="kanban-board"]', { timeout: 10000 })
  const spalten = ['todo', 'ready', 'running', 'done']
  const gefunden = []
  for (const s of spalten) {
    gefunden.push(await page.locator(`[data-testid="kanban-spalte-${s}"]`).count())
  }
  log(gefunden.every(n => n === 1), 'Vier Spalten Todo|Ready|Running|Done sichtbar',
    `gefunden=${JSON.stringify(gefunden)}`)
  log(await page.locator('[data-testid="projekt-chat"]').count() === 1,
    'Projekt-Chat rechts vom Board sichtbar',
    (await page.locator('[data-testid="projekt-chat-kontext"]').innerText()))

  // ---------- 3. Task erstellen → erscheint in Todo ----------
  await page.getByTestId('kanban-neuer-task').first().click()
  await page.getByPlaceholder('z.B. Login-Formular bauen').fill('Login-Formular bauen')
  await page.getByPlaceholder('Was ist zu tun?').fill('Formular + Session-Handling')
  // Objekt-Link direkt beim Anlegen setzen
  const linkSelect = page.locator('select').filter({ has: page.locator('option', { hasText: 'Login-Modul' }) }).first()
  const wert = await linkSelect.locator('option', { hasText: 'Login-Modul' }).first().getAttribute('value')
  await linkSelect.selectOption(wert)
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForTimeout(1200)

  const todoTexte = await page.locator('[data-testid="kanban-spalte-todo"]').innerText()
  log(todoTexte.includes('Login-Formular bauen'), 'Task erscheint in Todo-Spalte',
    JSON.stringify(todoTexte.replace(/\n+/g, ' | ').slice(0, 160)))

  const taskId = await page.evaluate(async (titel) => {
    const alle = await (await fetch('/api/kanban')).json()
    const t = alle.find(x => x.titel === titel)
    return t ? t.id : null
  }, 'Login-Formular bauen')
  log(!!taskId, 'Task-ID über API gefunden', String(taskId))

  // ---------- 4. Status ändern → Task wandert in andere Spalte ----------
  // ▶-Button = eine Spalte weiter; der Task hat einen Objekt-Link, also existiert
  // genau ein ▶ in der Todo-Spalte.
  await page.locator('[data-testid="kanban-spalte-todo"] [data-testid^="kanban-vor-"]').first().click()
  await page.waitForTimeout(900)
  const readyTexte = await page.locator('[data-testid="kanban-spalte-ready"]').innerText()
  const todoNach = await page.locator('[data-testid="kanban-spalte-todo"]').innerText()
  log(readyTexte.includes('Login-Formular bauen') && !todoNach.includes('Login-Formular bauen'),
    'Statuswechsel: Task wandert Todo → Ready',
    `ready=${JSON.stringify(readyTexte.replace(/\n+/g, ' | ').slice(0, 80))}`)

  await page.locator('[data-testid="kanban-spalte-ready"] [data-testid^="kanban-vor-"]').first().click()
  await page.waitForTimeout(900)
  const runningTexte = await page.locator('[data-testid="kanban-spalte-running"]').innerText()
  log(runningTexte.includes('Login-Formular bauen'), 'Statuswechsel: Ready → Running',
    JSON.stringify(runningTexte.replace(/\n+/g, ' | ').slice(0, 80)))

  // Status über die API gegenprüfen (Badge muss mitgezogen sein)
  const apiStatus = await page.evaluate(async (id) => {
    const alle = await (await fetch('/api/kanban')).json()
    return (alle.find(x => x.id === id) || {}).status
  }, taskId)
  log(apiStatus === 'running', 'Backend-Status = running', String(apiStatus))

  // ---------- 5. Objekt-Link → Klick navigiert zu Canvas + selektiert ----------
  await page.locator(`[data-testid="kanban-objektlink-${taskId}"]`).click()
  await page.waitForTimeout(2000)
  const zurueckImCanvas = await page.locator('[data-testid="kanban-board"]').count() === 0
  const detailText = await page.locator('body').innerText()
  log(zurueckImCanvas, 'Objekt-Link: zurück in die Split-/Canvas-View',
    `boardWeg=${zurueckImCanvas}`)
  log(detailText.includes('Login-Modul'), 'Objekt-Link: Objekt ist ausgewählt (Detail-Panel)',
    JSON.stringify(detailText.split('Login-Modul')[0].slice(-60)))
  // Der verlinkte Node liegt unter der Wurzel — er muss im Canvas sichtbar sein
  // (Vorfahren werden durch den Link-Klick mit aufgeklappt).
  const selektiert = await page.locator('.react-flow__node').filter({ hasText: 'Login-Modul' }).count()
  log(selektiert > 0, 'Objekt im Canvas sichtbar (Vorfahren aufgeklappt)', `nodes=${selektiert}`)

  // ---------- 6. Projekt-Chat: Nachricht senden → Antwort + Kontext ----------
  await page.getByTestId('desktop-view-kanban').click()
  await page.waitForSelector('[data-testid="projekt-chat"]', { timeout: 10000 })
  const kontextSel = '[data-testid="projekt-chat-kontext"]'
  await page.waitForFunction(
    (sel) => /KI sieht: \d+ Objekte, \d+ Tasks, ~[\d.k]+ Token gesamt/.test(
      document.querySelector(sel)?.textContent || ''),
    kontextSel, { timeout: 20000 })
  const kontextVorher = await page.locator(kontextSel).innerText()
  log(/KI sieht: \d+ Objekte, \d+ Tasks, ~[\d.k]+ Token gesamt/.test(kontextVorher),
    'Kontext-Anzeige "KI sieht: N Objekte, M Tasks, ~X Token gesamt"', kontextVorher)

  await page.getByTestId('projekt-chat-eingabe').fill(
    'Was fehlt in diesem Projekt? Antworte in einem Satz.')
  const antwortPromise = page.waitForResponse(
    r => r.url().includes('/chat') && r.request().method() === 'POST' &&
         r.url().includes('/api/projekte/'), { timeout: 300000 })
  await page.getByTestId('projekt-chat-senden').click()
  const antwortResp = await antwortPromise
  const antwortJson = await antwortResp.json()
  log(antwortResp.status() === 200 && antwortJson.antwort.length > 20,
    'Projekt-Chat: Nachricht gesendet, Antwort erhalten',
    `status=${antwortResp.status()} antwort=${JSON.stringify(antwortJson.antwort.slice(0, 120))}`)

  const chatText = await page.locator('[data-testid="projekt-chat"]').innerText()
  log(chatText.includes('Was fehlt in diesem Projekt?'),
    'Chat zeigt die eigene Nachricht', JSON.stringify(chatText.slice(0, 100)))

  // ---------- 7. KI-Task-Vorschlag übernehmen ----------
  const vorschlagCount = await page.locator('[data-testid^="chat-vorschlag-"]').count()
  if (vorschlagCount > 0) {
    const vorher = await page.evaluate(async (id) => {
      const r = await fetch(`/api/projekte/${id}/kanban`)
      return (await r.json()).length
    }, ideeId)
    await page.locator('[data-testid^="chat-vorschlag-uebernehmen-"]').first().click()
    await page.waitForTimeout(1800)
    // Übernommener Vorschlag landet in Todo — per API und in der Board-UI prüfen.
    // Achtung: die API liefert nach Spaltenrang sortiert (todo zuerst), der neue
    // Task ist also der erste Todo-Eintrag — nicht einfach der letzte.
    const neu = await page.evaluate(async (id) => {
      const r = await fetch(`/api/projekte/${id}/kanban`)
      const alle = await r.json()
      const todo = alle.filter(t => t.status === 'todo')
      const letzter = todo[todo.length - 1]
      return { n: alle.length, nTodo: todo.length, titel: letzter && letzter.titel }
    }, ideeId)
    const todoInhalt = await page.locator('[data-testid="kanban-spalte-todo"]').innerText()
    log(neu.n === vorher + 1 && neu.nTodo === 1 && !!neu.titel && todoInhalt.includes(neu.titel),
      'KI-Vorschlag "Übernehmen" legt Task in Todo an (Board aktualisiert)',
      `vorher=${vorher} nachher=${neu.n} todo=${neu.nTodo} titel=${JSON.stringify(neu.titel)}`)
    const uebernommen = await page.locator('[data-testid^="chat-vorschlag-uebernehmen-"]').first().innerText()
    log(uebernommen.includes('übernommen'), 'Vorschlag-Karte zeigt "übernommen"', uebernommen)
  } else {
    log(true, 'KI hat keine Tasks vorgeschlagen (zulässig)', `vorschlaege=${vorschlagCount}`)
  }

  // ---------- 8. Task löschen ----------
  const vorLoeschen = await page.locator(`[data-testid="kanban-loeschen-${taskId}"]`).count()
  if (vorLoeschen > 0) {
    page.once('dialog', d => d.accept())
    await page.locator(`[data-testid="kanban-loeschen-${taskId}"]`).click()
    await page.waitForTimeout(1200)
    const weg = await page.locator(`[data-testid="kanban-task-${taskId}"]`).count()
    log(weg === 0, 'Task löschen (Bestätigungsdialog) entfernt die Karte', `karten=${weg}`)
  } else {
    log(false, 'Task löschen', 'Löschen-Button nicht gefunden')
  }

  // ---------- 9. Mobile: 4 Tabs sichtbar, Kanban nutzbar ----------
  const mobile = await browser.newPage({
    viewport: { width: 430, height: 900 }, isMobile: true, hasTouch: true,
  })
  const mobileFehler = []
  mobile.on('pageerror', e => mobileFehler.push(String(e)))
  await mobile.goto(BASE, { waitUntil: 'networkidle' })
  await mobile.waitForTimeout(800)
  // Prüfprojekt öffnen (Karte im Dashboard — nicht der Header-Titel)
  await mobile.locator('.projekt-grid').getByText(IDEE, { exact: false }).first().click()
  await mobile.waitForTimeout(1800)
  const tabs = ['baum', 'canvas', 'detail', 'kanban']
  const tabCounts = []
  for (const t of tabs) tabCounts.push(await mobile.getByTestId(`mobile-tab-${t}`).count())
  log(tabCounts.every(n => n === 1), 'Mobile: vier Tabs Baum|Canvas|Detail|Kanban sichtbar',
    `gefunden=${JSON.stringify(tabCounts)}`)
  await mobile.getByTestId('mobile-tab-kanban').click()
  await mobile.waitForSelector('[data-testid="kanban-board"]', { timeout: 10000 })
  const mobileSpalten = []
  for (const s of spalten) mobileSpalten.push(await mobile.locator(`[data-testid="kanban-spalte-${s}"]`).count())
  log(mobileSpalten.every(n => n === 1), 'Mobile: Kanban-Board mit vier Spalten nutzbar',
    `gefunden=${JSON.stringify(mobileSpalten)}`)
  log(await mobile.getByTestId('projekt-chat').count() === 1,
    'Mobile: Projekt-Chat im Kanban-Tab erreichbar', 'gefunden')
  log(mobileFehler.length === 0, 'Mobile: keine JS-Fehler', mobileFehler.join(' | ') || 'keine')
  await mobile.close()

  // ---------- 10. Aufräumen ----------
  const weg = await page.evaluate(async (id) => {
    const alle = await (await fetch('/api/kanban')).json()
    for (const t of alle.filter(t => t.projekt_id === id)) {
      await fetch('/api/kanban/' + t.id, { method: 'DELETE' })
    }
    const r = await fetch('/api/objekte/' + id, { method: 'DELETE' })
    return r.json()
  }, ideeId)
  log(weg.geloescht >= 2, 'E2E-Prüfprojekt (Idee + Kind) gelöscht', JSON.stringify(weg))

  // Nach dem Löschen darf kein Board-Request mehr 404 werfen, der als
  // JS-Fehler gezählt würde — wir prüfen den Status direkt gegen die API.
  const boardWeg = await page.evaluate(async (id) => {
    const r = await fetch(`/api/projekte/${id}/kanban`)
    return r.status
  }, ideeId)
  log(boardWeg === 404, 'Tasks des gelöschten Projekts weg (API 404)', `status=${boardWeg}`)
  // Der 404 stammt aus dieser Prüfung selbst (erwartet) — bekannte Konsolen-
  // meldung herausfiltern, damit echte JS-Fehler sichtbar bleiben.
  const echteFehler = fehler.filter(f => !/404 \(Not Found\)/.test(f))
  log(echteFehler.length === 0, 'Keine JS-Fehler (Desktop)',
    echteFehler.join(' | ') || `keine (gefiltert: ${fehler.length - echteFehler.length} erwartete 404)`)

  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH', e); process.exit(1) })
