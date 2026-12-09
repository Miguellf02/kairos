// Rejilla fina con un punto de luz. Determinista por semilla.
import { mulberry32, round } from './random.ts'

export type GridGlowSpec = { cell: number; glow: { x: number; y: number; r: number }; dot: { x: number; y: number } }

export function gridGlow(width: number, height: number, seed: number, cell = 24): GridGlowSpec {
  const rnd = mulberry32(seed)
  const cols = Math.floor(width / cell)
  const rows = Math.floor(height / cell)
  // El punto cae en un cruce de la rejilla.
  const dot = { x: (1 + Math.floor(rnd() * Math.max(1, cols - 2))) * cell, y: (1 + Math.floor(rnd() * Math.max(1, rows - 2))) * cell }
  return { cell, dot, glow: { x: dot.x, y: dot.y, r: round(Math.max(width, height) * (0.35 + rnd() * 0.2)) } }
}
