// Zusatz-Check: Drag & Drop zwischen den Kanban-Spalten (HTML5-DnD).
// Aufruf: NODE_PATH=<hermes>/node_modules node test-kanban-dnd.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const IDEE = process.env.IDEE || 'E2E-Kanban-DnD'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function lauf() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME ||
      'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe',
  })
  const page = await browser.newPage({ viewport: { width: 1400, height: 950 } })
  await page.goto(BASE, { waitUntil: 'networkidle' })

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

  await page.getByTestId('desktop-view-kanban').click()
  await page.waitForSelector('[data-testid="kanban-board"]', { timeout: 10000 })

  await page.getByTestId('kanban-neuer-task').first().click()
  await page.getByPlaceholder('z.B. Login-Formular bauen').fill('DnD-Task')
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForTimeout(1200)

  const taskId = await page.evaluate(async (titel) => {
    const alle = await (await fetch('/api/kanban')).json()
    const t = alle.find(x => x.titel === titel)
    return t ? t.id : null
  }, 'DnD-Task')
  log(!!taskId, 'DnD-Task angelegt', String(taskId))

  // HTML5-DnD: dragstart/dragover/drop mit gemeinsamem DataTransfer feuern.
  // Die Karte setzt ihre ID selbst in den DataTransfer, deshalb hier keine
  // Zustandsabhängigkeit — genau das ist auch der echte Browser-Pfad.
  const gezogen = await page.evaluate(({ tid, ziel }) => {
    const karte = document.querySelector(`[data-testid="kanban-task-${tid}"]`)
    const spalte = document.querySelector(`[data-testid="kanban-spalte-${ziel}"]`)
    if (!karte || !spalte) return 'elemente fehlen'
    const dt = new DataTransfer()
    karte.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }))
    spalte.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: dt }))
    spalte.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }))
    return 'ok'
  }, { tid: taskId, ziel: 'running' })
  log(gezogen === 'ok', 'Drag-Events auf Spalte "running" gefeuert', gezogen)
  await page.waitForTimeout(1200)

  const status = await page.evaluate(async (tid) => {
    const alle = await (await fetch('/api/kanban')).json()
    return (alle.find(x => x.id === tid) || {}).status
  }, taskId)
  const runningInhalt = await page.locator('[data-testid="kanban-spalte-running"]').innerText()
  log(status === 'running' && runningInhalt.includes('DnD-Task'),
    'Drag & Drop: Task wandert von Todo nach Running',
    `status=${status} imBoard=${runningInhalt.includes('DnD-Task')}`)

  // Aufräumen
  await page.evaluate(async (id) => {
    const alle = await (await fetch('/api/kanban')).json()
    for (const t of alle.filter(t => t.projekt_id === id)) {
      await fetch('/api/kanban/' + t.id, { method: 'DELETE' })
    }
    await fetch('/api/objekte/' + id, { method: 'DELETE' })
  }, ideeId)
  const aufgeraeumt = await page.evaluate(async (id) => {
    const r = await fetch(`/api/projekte/${id}/kanban`)
    return r.status
  }, ideeId)
  log(aufgeraeumt === 404, 'Prüfprojekt aufgeräumt', `status=${aufgeraeumt}`)

  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH', e); process.exit(1) })
