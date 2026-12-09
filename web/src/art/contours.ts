// Líneas de contorno (topográficas): anillos irregulares alrededor de 1-3 "cimas".
// Deterministas por semilla. Devuelve paths SVG suaves (Catmull-Rom → Bézier cúbica).
import { mulberry32, round } from './random.ts'

export type ContoursOptions = {
  width: number
  height: number
  seed: number
  peaks?: number
  rings?: number
}

function smoothClosed(points: [number, number][]): string {
  const n = points.length
  const p = (i: number) => points[(i + n) % n]
  let d = `M${round(p(0)[0])} ${round(p(0)[1])}`
  for (let i = 0; i < n; i++) {
    const [x0, y0] = p(i - 1)
    const [x1, y1] = p(i)
    const [x2, y2] = p(i + 1)
    const [x3, y3] = p(i + 2)
    const c1 = [x1 + (x2 - x0) / 6, y1 + (y2 - y0) / 6]
    const c2 = [x2 - (x3 - x1) / 6, y2 - (y3 - y1) / 6]
    d += `C${round(c1[0])} ${round(c1[1])} ${round(c2[0])} ${round(c2[1])} ${round(x2)} ${round(y2)}`
  }
  return d + 'Z'
}

export function contours({ width, height, seed, peaks = 2, rings = 8 }: ContoursOptions): string[] {
  const rnd = mulberry32(seed)
  const out: string[] = []
  const unit = Math.min(width, height)
  for (let k = 0; k < peaks; k++) {
    const cx = width * (0.15 + rnd() * 0.7)
    const cy = height * (0.2 + rnd() * 0.6)
    const harmonics = [1, 2, 3, 5].map((h) => ({ h, a: (rnd() * 0.12) / h, phase: rnd() * Math.PI * 2 }))
    const stretch = 0.7 + rnd() * 0.9
    for (let r = 1; r <= rings; r++) {
      const base = (r / rings) * unit * (0.45 + rnd() * 0.08)
      const pts: [number, number][] = []
      const N = 36
      for (let i = 0; i < N; i++) {
        const t = (i / N) * Math.PI * 2
        const wobble = harmonics.reduce((acc, { h, a, phase }) => acc + a * Math.sin(h * t + phase + r * 0.35), 0)
        const rad = base * (1 + wobble)
        pts.push([cx + Math.cos(t) * rad * stretch, cy + Math.sin(t) * rad])
      }
      out.push(smoothClosed(pts))
    }
  }
  return out
}
