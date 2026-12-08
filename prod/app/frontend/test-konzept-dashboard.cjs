// Verifikation: Ein 'konzept'-Objekt mit parent=null ist backend-seitig eine
// Wurzel, erscheint aber NICHT als Projektkarte im Dashboard (nur Ideen sind
// Projekte). Legt seinen Prüfgegenstand selbst an und räumt ihn wieder weg.
// Aufruf: NODE_PATH=<hermes>/node_modules node test-konzept-dashboard.cjs
const { chromium } = require('playwright')
const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const TITEL = process.env.TITEL || 'E2E-Waisen-Konzept'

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
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'networkidle' })

  // Prüfgegenstand selbst anlegen: konzept ohne Parent (technisch eine Wurzel)
  const angelegt = await page.evaluate(async (titel) => {
    const r = await fetch('/api/objekte', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ type: 'konzept', title: titel, parent: null }),
    })
    return r.json()
  }, TITEL)
  log(angelegt.type === 'konzept' && angelegt.parent === null,
    'Waisen-Konzept (type=konzept, parent=null) angelegt',
    `${angelegt.id} type=${angelegt.type} parent=${angelegt.parent}`)

  await page.reload({ waitUntil: 'networkidle' })
  await page.waitForTimeout(1200)

  const kartenTitel = await page.locator('.projekt-grid > div').allInnerTexts()
  const alleText = (await page.locator('body').innerText())
  log(!alleText.includes(TITEL),
    'Waisen-Konzept (parent=null) erscheint NICHT im Dashboard',
    `${kartenTitel.length} Projektkarten`)
  log(kartenTitel.every(t => !t.includes(TITEL)),
    'Keine Projektkarte mit dem Waisen-Konzept',
    kartenTitel.map(t => (t.split('\n')[0] || '').slice(0, 40)).join(' | '))
  // Jede Karte muss eine Idee sein (Icons der Projektkarten)
  const icons = await page.locator('.projekt-grid > div').evaluateAll(
    els => els.map(e => (e.querySelector('span')?.textContent || '').trim()))
  log(icons.length > 0 && icons.every(i => i === '💡'),
    'Alle Projektkarten haben das Idee-Icon 💡', icons.join(' '))

  // Gegenprobe: das Waisen-Konzept ist backend-seitig eine Wurzel
  const info = await page.evaluate(async (id) => {
    const b = await (await fetch('/api/baum')).json()
    return { istWurzel: b.wurzeln.some(w => w.id === id) }
  }, angelegt.id)
  log(info.istWurzel === true,
    'Backend-seitig ist das Waisen-Konzept eine Wurzel (Filter greift im UI)',
    JSON.stringify(info))

  log(fehler.length === 0, 'Keine JS-Fehler', fehler.join(' | ') || 'keine')

  // Aufräumen
  const weg = await page.evaluate(async (id) => {
    const r = await fetch('/api/objekte/' + id, { method: 'DELETE' })
    return r.json()
  }, angelegt.id)
  log(weg.geloescht >= 1, 'Prüfgegenstand wieder gelöscht', JSON.stringify(weg))

  await browser.close()
}
lauf().catch(e => { console.error('ABBRUCH', e); process.exit(1) })
