// Genera todos los assets de marca desde el SVG fuente (web/src/art/mark.ts) y las
// ilustraciones (web/src/art/*). Reproducible: `node scripts/brand.ts` desde web/.
// Usa Edge/Chrome del sistema vía Playwright para rasterizar (con Geist para el wordmark).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'
import { BRAND } from '../src/brand.ts'
import { contours } from '../src/art/contours.ts'
import { logoSvg, markSvg } from '../src/art/mark.ts'

const here = dirname(fileURLToPath(import.meta.url))
const web = resolve(here, '..')
const root = resolve(web, '..')
const PUBLIC = resolve(web, 'public')
const ICONS = resolve(PUBLIC, 'icons')
const DOCS = resolve(root, 'docs', 'brand')
const EMAIL = resolve(root, 'src', 'kairos', 'services', 'emails', 'assets')
for (const d of [ICONS, DOCS, EMAIL]) mkdirSync(d, { recursive: true })

const FG = '#EDEDED'
const BG = BRAND.background
const geist = readFileSync(resolve(web, 'node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2')).toString('base64')
const FONT = `@font-face{font-family:Geist;src:url(data:font/woff2;base64,${geist}) format('woff2');font-weight:100 900}`

const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || 'msedge', headless: true })
const page = await browser.newPage()

async function png(svg: string, w: number, h: number, path: string, transparent = false): Promise<Buffer> {
  await page.setViewportSize({ width: w, height: h })
  await page.setContent(
    `<html><head><style>${FONT}html,body{margin:0;background:${transparent ? 'transparent' : BG}}svg{display:block;width:${w}px;height:${h}px}</style></head><body>${svg}</body></html>`,
  )
  await page.evaluate(() => document.fonts.ready)
  const buf = await page.screenshot({ omitBackground: transparent, type: 'png' })
  if (path) writeFileSync(path, buf)
  return buf
}

/** ICO con PNGs dentro (soportado desde Windows Vista y por todos los navegadores). */
function ico(images: { size: number; data: Buffer }[]): Buffer {
  const header = Buffer.alloc(6 + 16 * images.length)
  header.writeUInt16LE(0, 0)
  header.writeUInt16LE(1, 2)
  header.writeUInt16LE(images.length, 4)
  let offset = header.length
  images.forEach(({ size, data }, i) => {
    const e = 6 + i * 16
    header.writeUInt8(size >= 256 ? 0 : size, e)
    header.writeUInt8(size >= 256 ? 0 : size, e + 1)
    header.writeUInt16LE(1, e + 4)
    header.writeUInt16LE(32, e + 6)
    header.writeUInt32LE(data.length, e + 8)
    header.writeUInt32LE(offset, e + 12)
    offset += data.length
  })
  return Buffer.concat([header, ...images.map((i) => i.data)])
}

// --- Fuentes SVG (docs/brand) ------------------------------------------------------------
const mark = markSvg({ color: FG })
writeFileSync(resolve(DOCS, 'mark.svg'), mark)
writeFileSync(resolve(DOCS, 'mark-accent.svg'), markSvg({ color: FG, accent: BRAND.accent }))
writeFileSync(resolve(DOCS, 'logo-accent.svg'), logoSvg({ color: FG, accent: BRAND.accent }))
writeFileSync(resolve(DOCS, 'logo.svg'), logoSvg({ color: FG }))

// --- Favicon -----------------------------------------------------------------------------
const favicon = markSvg({ color: FG, background: BG, padding: 2, radius: 6 })
writeFileSync(resolve(PUBLIC, 'favicon.svg'), favicon)
const icoImgs = []
for (const s of [16, 32, 48]) icoImgs.push({ size: s, data: await png(favicon, s, s, '', true) })
writeFileSync(resolve(PUBLIC, 'favicon.ico'), ico(icoImgs))

// --- PWA ---------------------------------------------------------------------------------
const icon = markSvg({ color: FG, background: BG, padding: 5 })
await png(icon, 192, 192, resolve(ICONS, 'icon-192.png'))
await png(icon, 512, 512, resolve(ICONS, 'icon-512.png'))
await png(markSvg({ color: FG, background: BG, padding: 10 }), 512, 512, resolve(ICONS, 'maskable-512.png'))
await png(markSvg({ color: FG, background: BG, padding: 6 }), 180, 180, resolve(ICONS, 'apple-touch-icon.png'))

// Splash (iPhone grande; el resto escala): contornos tenues + símbolo centrado + nombre.
{
  const W = 1290, H = 2796
  const lines = contours({ width: W, height: H, seed: 7, peaks: 2, rings: 9 })
    .map((d) => `<path d="${d}" fill="none" stroke="#2a2a2a" stroke-width="2"/>`).join('')
  const m = markSvg({ color: FG }).replace('<svg ', `<svg x="${W / 2 - 96}" y="${H / 2 - 150}" width="192" height="192" `)
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" fill="${BG}"/>${lines}${m}` +
    `<text x="${W / 2}" y="${H / 2 + 120}" text-anchor="middle" fill="${FG}" font-family="Geist" font-size="76" font-weight="600" letter-spacing="-3">${BRAND.slug}</text></svg>`
  await png(svg, W / 3, H / 3, '') // calentamiento de fuentes
  await page.setViewportSize({ width: W, height: H })
  await png(svg, W, H, resolve(ICONS, 'splash.png'))
}

// --- Email: logo y cabeceras (PNG: muchos clientes no pintan SVG) -------------------------
await png(logoSvg({ color: FG }).replace('viewBox="0 0 148 32"', 'viewBox="-4 -4 156 40"'), 312, 80, resolve(EMAIL, 'logo.png'), false)
for (let i = 0; i < 7; i++) {
  const W = 1200, H = 240
  const lines = contours({ width: W, height: H, seed: 1000 + i, peaks: 2, rings: 9 })
    .map((d) => `<path d="${d}" fill="none" stroke="#3a3a3a" stroke-width="1.5"/>`).join('')
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}"><rect width="${W}" height="${H}" fill="${BG}"/>${lines}</svg>`
  await png(svg, W, H, resolve(EMAIL, `header-${i}.png`))
}

await browser.close()
console.log('assets de marca generados')
