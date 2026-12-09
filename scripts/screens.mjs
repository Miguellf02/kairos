// Capturas de la app (BD demo). Uso: node scripts/screens.mjs <outdir>
// Env: BASE (http://127.0.0.1:8101), PASS (dev), PW (ruta a node_modules con playwright-core)
import { createRequire } from 'node:module'
const require = createRequire(process.env.PW || import.meta.url)
const { chromium } = require('playwright-core')

const BASE = process.env.BASE || 'http://127.0.0.1:8101'
const out = process.argv[2]
const PAGES = (process.env.PAGES || '/,/plan,/nutricion,/progreso,/objetivos,/futuro,/ajustes').split(',')
const VIEWS = [
  { name: 'mobile', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
  { name: 'desktop', viewport: { width: 1440, height: 900 } },
]
const browser = await chromium.launch({ channel: 'msedge', headless: true })
for (const v of VIEWS) {
  const ctx = await browser.newContext({ ...v, deviceScaleFactor: 2, colorScheme: 'dark' })
  const page = await ctx.newPage()
  await page.goto(BASE + '/')
  await page.getByLabel('Usuario').fill(process.env.USER_NAME || 'admin')
  await page.fill('input[type=password]', process.env.PASS || 'dev')
  await page.keyboard.press('Enter')
  await page.waitForTimeout(1500)
  for (const p of PAGES) {
    await page.goto(BASE + p)
    await page.waitForLoadState('networkidle')
    await page.waitForTimeout(900)
    // Los gráficos de Progreso se dibujan al acercarse a la pantalla: se recorre la página antes.
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += 500) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 80)) }
      window.scrollTo(0, 0)
    })
    await page.waitForTimeout(600)
    const name = (p === '/' ? 'hoy' : p.slice(1).replaceAll('/', '-'))
    await page.screenshot({ path: `${out}/${v.name}-${name}.png`, fullPage: v.name === 'mobile' })
  }
  await ctx.close()
}
await browser.close()
console.log('ok')
