// Símbolo de Kairos: dos curvas de nivel que se cierran hacia una cima, y en la cima un punto: el
// momento. El anillo exterior va centrado; el interior, desplazado arriba a la derecha hasta casi
// tocarlo (como las líneas de contorno de un mapa, las mismas de las ilustraciones). Rejilla de 32.
// Monocromo por defecto; dentro de la app el punto va en el color de acento. El mismo dibujo vale
// de 16 px (favicon) a 512 px.

export const MARK_VIEWBOX = 32

export type Ring = { cx: number; cy: number; r: number }

export const MARK_STROKE = 2.5
export const MARK_RINGS: readonly Ring[] = [
  { cx: 16, cy: 16, r: 13.5 },
  { cx: 18, cy: 14, r: 8 },
]
/** La cima: el momento. */
export const MARK_MOMENT: Ring = { cx: 19.75, cy: 12.25, r: 3 }

type MarkOptions = {
  color?: string
  background?: string | null
  /** Margen interior en unidades de la rejilla (iconos maskable: zona segura). */
  padding?: number
  radius?: number
  /** Color del punto; por defecto, el mismo que los anillos (monocromo). */
  accent?: string | null
}

function body(color: string, accent: string | null, dx = 0, dy = 0): string {
  const m = MARK_MOMENT
  const circles = MARK_RINGS
    .map((c) => `<circle cx="${c.cx + dx}" cy="${c.cy + dy}" r="${c.r}" fill="none" stroke="${color}" stroke-width="${MARK_STROKE}"/>`)
    .join('')
  return `${circles}<circle cx="${m.cx + dx}" cy="${m.cy + dy}" r="${m.r}" fill="${accent ?? color}"/>`
}

export function markSvg({ color = '#EDEDED', background = null, padding = 0, radius = 0, accent = null }: MarkOptions = {}): string {
  const s = MARK_VIEWBOX + padding * 2
  const bg = background ? `<rect width="${s}" height="${s}" rx="${radius}" fill="${background}"/>` : ''
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${s} ${s}">${bg}${body(color, accent, padding, padding)}</svg>`
}

/** Logo horizontal: símbolo + "kairos" en Geist, minúsculas, tracking ajustado. */
export function logoSvg({ color = '#EDEDED', accent = null as string | null } = {}): string {
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 148 32">${body(color, accent)}` +
    `<text x="40" y="24" fill="${color}" font-family="Geist, 'Geist Variable', Inter, system-ui, sans-serif" ` +
    `font-size="25" font-weight="600" letter-spacing="-1.1">kairos</text></svg>`
  )
}
