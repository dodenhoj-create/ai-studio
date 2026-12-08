// Schnelle DOM-Prüfung: "Vollständig verfeinern"-Button im DetailPanel (§10.1a).
// Bewusst OHNE Klick — ein echter Lauf ist mit dem aktuellen Kontrakt
// (organischer Stopp) minutenlang. Aufruf aus app/frontend:
//   NODE_PATH=... node check-verfeinern-btn.cjs
const { chromium } = require('playwright')

const BASE = process.env.BASE || 'http://127.0.0.1:8081'
const CHROME = process.env.CHROME ||
  'C:/Users/dodenhoj/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe'

;(async () => {
  const r = await fetch(BASE + '/api/objekte', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ type: 'idee', title: 'DOM-Check §10.1a' }),
  })
  const wurzel = await r.json()
  const browser = await chromium.launch({ executablePath: CHROME, headless: true })
  const page = await browser.newPage({ viewport: { width: 1680, height: 1050 } })
  const fehler = []
  try {
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.waitForTimeout(1500)
    await page.locator('text=DOM-Check §10.1a').first().click()
    await page.waitForTimeout(1200)
    await page.locator('.react-flow__node').first().click()
    await page.waitForTimeout(800)

    const btn = page.locator('[data-testid="verfeinern-vollstaendig-btn"]')
    const n = await btn.count()
    console.log(n === 1 ? '  ok   Button im DetailPanel gerendert' : ' FAIL  Button fehlt')
    if (n !== 1) fehler.push('button fehlt')
    const text = (await btn.first().textContent() || '').trim()
    console.log(`  ok   Beschriftung: "${text}"`)
    if (!/Vollständig verfeinern/.test(text)) fehler.push(`label: ${text}`)
    const titel = await btn.first().getAttribute('title')
    console.log(`  ok   Tooltip nennt §10.1a: ${/§10\.1a/.test(titel || '')}`)
    const verfeinern = await page.locator('button', { hasText: '↓ Verfeinern' }).count()
    console.log(`  ok   "↓ Verfeinern" daneben vorhanden: ${verfeinern >= 1}`)
    if (verfeinern < 1) fehler.push('verfeinern-btn fehlt')
    console.log(`  ok   nicht deaktiviert im Ruhezustand: ${!(await btn.first().isDisabled())}`)
  } finally {
    await fetch(`${BASE}/api/objekte/${wurzel.id}`, { method: 'DELETE' }).catch(() => {})
    await browser.close()
  }
  console.log(fehler.length ? `\n${fehler.length} FEHLER: ${fehler.join(', ')}` : '\nDOM-Check grün.')
  process.exit(fehler.length ? 1 : 0)
})()
