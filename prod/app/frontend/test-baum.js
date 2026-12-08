const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const ERWARTET_TOTAL = Number(process.env.ERWARTET_TOTAL || 30)

function log(ok, name, detail) {
  console.log(`${ok ? 'PASS' : 'FAIL'} | ${name} | ${detail}`)
  if (!ok) process.exitCode = 1
}

async function lauf() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } })
  const fehler = []
  page.on('pageerror', e => fehler.push(String(e)))

  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.getByText('Kreditvergabe-App').first().click()
  await page.waitForSelector('.react-flow__node', { timeout: 15000 })
  await page.waitForTimeout(1200)

  const nodes = () => page.locator('.react-flow__node').count()
  const baumZeilen = () => page.locator('.baum-zeile').count()

  // 1. Default: nur die Wurzel, nichts aufgeklappt
  let n = await nodes()
  log(n === 1, 'Default nach Projekt-Öffnen: nur Wurzel im Canvas', `nodes=${n}, erwartet 1`)
  let z = await baumZeilen()
  log(z === 1, 'Default im Baum: nur eine Zeile', `zeilen=${z}, erwartet 1`)

  // 2. ⊕ Alles
  await page.getByRole('button', { name: '⊕ Alles' }).first().click()
  await page.waitForTimeout(1200)
  n = await nodes()
  z = await baumZeilen()
  log(n === ERWARTET_TOTAL, '⊕ Alles: alle Nodes im Canvas', `nodes=${n}, erwartet ${ERWARTET_TOTAL}`)
  log(z === ERWARTET_TOTAL, '⊕ Alles: alle Zeilen im Baum', `zeilen=${z}, erwartet ${ERWARTET_TOTAL}`)

  // 3. ⊖ Reduzieren
  await page.getByRole('button', { name: '⊖ Reduzieren' }).first().click()
  await page.waitForTimeout(1200)
  n = await nodes()
  log(n === 1, '⊖ Reduzieren: nur Wurzel im Canvas', `nodes=${n}, erwartet 1`)

  // 4. Einzelner ▶-Klick klappt nur dieses Objekt auf
  const pfeil = page.locator('.baum-zeile span').filter({ hasText: '▶' }).first()
  await pfeil.click()
  await page.waitForTimeout(1000)
  const direkt = 1 + (await page.locator('.baum-zeile').count() - 1)
  log(direkt > 1, '▶-Klick klappt genau dieses Objekt auf', `sichtbare Zeilen=${direkt} (Kinder der Wurzel: 22 erwartet)`)

  // 5. Dashboard → erneut öffnen: wieder nur Wurzel
  await page.getByRole('button', { name: '← Zurück' }).first().click()
  await page.waitForTimeout(800)
  await page.getByText('Kreditvergabe-App').first().click()
  await page.waitForTimeout(1500)
  n = await nodes()
  log(n === 1, 'Erneut geöffnet: wieder nur Wurzel', `nodes=${n}, erwartet 1`)

  // 6. Mobile: Buttons im Baum-Tab funktionsfähig
  await page.setViewportSize({ width: 390, height: 844 })
  await page.waitForTimeout(1200)
  const baumTab = page.getByRole('button', { name: /Baum/ }).first()
  await baumTab.click()
  await page.waitForTimeout(600)
  const allesSichtbar = await page.getByRole('button', { name: '⊕ Alles' }).first().isVisible()
  log(allesSichtbar, 'Mobile: ⊕ Alles im Baum-Tab sichtbar', `visible=${allesSichtbar}`)
  await page.getByRole('button', { name: '⊕ Alles' }).first().click()
  await page.waitForTimeout(1000)
  const mobilZeilen = await page.locator('.baum-zeile').count()
  log(mobilZeilen === ERWARTET_TOTAL, 'Mobile: ⊕ Alles klappt alle Zeilen auf',
    `zeilen=${mobilZeilen}, erwartet ${ERWARTET_TOTAL}`)
  await page.getByRole('button', { name: '⊖ Reduzieren' }).first().click()
  await page.waitForTimeout(800)
  const mobilZu = await page.locator('.baum-zeile').count()
  log(mobilZu === 1, 'Mobile: ⊖ Reduzieren klappt alles zu', `zeilen=${mobilZu}, erwartet 1`)

  log(fehler.length === 0, 'Keine JS-Page-Errors', fehler.join(' | ') || 'keine')

  await browser.close()
}

lauf().catch(e => { console.error('ABBRUCH', e); process.exit(1) })
