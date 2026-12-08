// E2E-Verifikation "Objekt-Typ konzept" (Test-Container 8081).
// Aufruf: NODE_PATH=<hermes>/node_modules node test-konzept-ui.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const IDEE = process.env.IDEE || 'E2E-Konzept-Check'

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function lauf() {
  // Der hermes-eigene Playwright-Cache hat keine Revision 1234; wir nutzen den
  // vorhandenen Chromium-Build direkt über executablePath.
  const browser = await chromium.launch({
    executablePath: process.env.CHROME ||
      'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe',
  })
  const page = await browser.newPage({ viewport: { width: 1400, height: 950 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))
  page.on('console', m => { if (m.type() === 'error') fehler.push('console: ' + m.text()) })

  await page.goto(BASE, { waitUntil: 'networkidle' })

  // ---------- 1. Neue Idee über das Dashboard anlegen ----------
  await page.getByRole('button', { name: /Neues Projekt/ }).first().click()
  await page.getByPlaceholder('z.B. Kreditvergabe-App').fill(IDEE)
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForSelector('.react-flow__node', { timeout: 20000 })
  await page.waitForTimeout(1000)
  // E2E-Prüfprojekt merken (für das Aufräumen am Ende) — über die API,
  // damit der Test den Datenbestand selbst wieder sauber hinterlässt.
  const ideeId = await page.evaluate(async (titel) => {
    const d = await (await fetch('/api/objekte')).json()
    const o = d.find(x => x.title === titel && x.parent === null)
    return o ? o.id : null
  }, IDEE)
  log(!!ideeId, 'Prüfprojekt-ID ermittelt', String(ideeId))
  const wurzelText = await page.locator('.react-flow__node').first().innerText()
  log(wurzelText.includes(IDEE), 'Neue Idee erstellt und geöffnet', JSON.stringify(wurzelText.replace(/\n/g, ' ')))

  // ---------- 2. Kind-Objekt-Dialog: 'konzept' muss im Typ-Dropdown stehen ----------
  await page.locator('.objekt-add-child').first().click()
  await page.waitForSelector('h3', { timeout: 10000 })
  // Nur den Typ-Select im Dialog greifen (auf der Seite gibt es weitere Selects)
  const typSelect = page.getByLabel(/Typ \*/)
  await typSelect.waitFor({ timeout: 10000 })
  // Der Select rendert zuerst mit Fallback ['attribut'] und füllt sich, sobald
  // api.typen() geantwortet hat — darauf warten, sonst prüft man den Fallback.
  await page.waitForFunction(() => {
    const s = Array.from(document.querySelectorAll('select'))
      .find(el => Array.from(el.options).some(o => o.value === 'konzept'))
    return !!s
  }, { timeout: 10000 })
  const optionen = await typSelect.locator('option').allInnerTexts()
  log(optionen.some(o => o.includes('konzept')), 'Dropdown bei parent=idee enthält "konzept"',
    optionen.join(' / '))
  log(optionen.some(o => o.includes('design')), 'Dropdown enthält weiterhin "design" (HLD)',
    optionen.join(' / '))

  // ---------- 3. Konzept-Kind anlegen ----------
  await page.getByPlaceholder('z.B. Docker-Setup').fill('Wiki-Dokumentation')
  await typSelect.selectOption('konzept')
  await page.getByPlaceholder('Wozu dient dieses Objekt?').fill(
    'Konzept = was die App tun soll. Use Cases, Anforderungen und Zielgruppe.')
  await page.getByRole('button', { name: 'Erstellen' }).first().click()
  await page.waitForTimeout(1800)
  const dialogZu = await page.locator('h3').filter({ hasText: 'Kind-Objekt hinzufügen' }).count()
  log(dialogZu === 0, 'Konzept-Kind wurde erstellt (Dialog geschlossen)', `offene Dialoge=${dialogZu}`)

  // Baum: Wurzel aufklappen und Konzept-Zeile prüfen
  await page.locator('.baum-zeile span').filter({ hasText: '▶' }).first().click()
  await page.waitForTimeout(900)
  const zeilen = await page.locator('.baum-zeile').allInnerTexts()
  const konzeptZeile = zeilen.find(z => z.includes('Wiki-Dokumentation'))
  log(!!konzeptZeile && konzeptZeile.includes('📝'), 'Baum zeigt Konzept mit 📝-Icon',
    JSON.stringify(konzeptZeile))

  // Canvas: Konzept-Karte mit Typ-Aufschrift
  await page.getByRole('button', { name: '⊕ Alles' }).first().click()
  await page.waitForTimeout(1200)
  const nodeTexte = await page.locator('.react-flow__node').allInnerTexts()
  const konzeptNode = nodeTexte.find(t => t.includes('Wiki-Dokumentation'))
  log(!!konzeptNode && konzeptNode.includes('konzept'), 'Canvas-Karte zeigt Typ "konzept"',
    JSON.stringify((konzeptNode || '').replace(/\n/g, ' ')))

  // ---------- 4. Detail-Panel: Typ-Badge + Verfeinern-Button ----------
  await page.locator('.react-flow__node').filter({ hasText: 'Wiki-Dokumentation' }).first().click()
  await page.waitForTimeout(1200)
  const detail = await page.locator('body').innerText()
  const panel = detail.split('Beschreibung')[0] || detail
  log(/📝\s*Konzept \(was\?\)/.test(detail) || detail.includes('Konzept (was?)'),
    'Detail-Panel zeigt Typ-Badge "📝 Konzept (was?)"',
    JSON.stringify(panel.replace(/\n+/g, ' | ').slice(-220)))
  log(detail.includes('↓ Verfeinern'), 'Detail-Panel hat Verfeinern-Button', 'gefunden')

  // Aufräumen: die angelegte E2E-Idee (inkl. Konzept-Kind) wieder entfernen
  const weg = await page.evaluate(async (id) => {
    const r = await fetch('/api/objekte/' + id, { method: 'DELETE' })
    return r.json()
  }, ideeId)
  log(weg.geloescht >= 2, 'E2E-Prüfprojekt wieder gelöscht (Idee + Konzept)',
    JSON.stringify(weg))

  log(fehler.length === 0, 'Keine JS-Fehler', fehler.join(' | ') || 'keine')

  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH', e); process.exit(1) })
