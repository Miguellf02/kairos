// Pulso: una línea en calma con un único latido (el momento). Determinista por semilla.
import { mulberry32, round } from './random.ts'

export type PulseSpec = { d: string; peak: { x: number; y: number } }

export function pulse(width: number, height: number, seed: number): PulseSpec {
  const rnd = mulberry32(seed)
  const mid = height / 2
  const x0 = width * (0.35 + rnd() * 0.3)
  const amp = height * (0.32 + rnd() * 0.1)
  const w = Math.max(18, width * 0.06)
  const pts: [number, number][] = [
    [0, mid],
    [x0 - w, mid],
    [x0 - w * 0.6, mid + amp * 0.18],
    [x0 - w * 0.2, mid - amp],
    [x0 + w * 0.25, mid + amp * 0.55],
    [x0 + w * 0.6, mid],
    [width, mid],
  ]
  const d = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${round(x)} ${round(y)}`).join('')
  return { d, peak: { x: round(x0 - w * 0.2), y: round(mid - amp) } }
}
