import type { WeightSeries } from '@/lib/types'

// SVG plano en vez de recharts: Hoy es la primera pantalla y no debe cargar la librería de
// gráficos (470 KB). Mismo color que la media de 7 días en Progreso.
const AVG = '#338ced'

export function Sparkline({ data, height = 48 }: { data: WeightSeries; height?: number }) {
  const pts = data.points
  if (pts.length < 2) return null
  const w = 100
  const vals = pts.map((p) => p.avg7)
  const lo = Math.min(...vals) - 0.3
  const hi = Math.max(...vals) + 0.3
  const y = (v: number) => 4 + (1 - (v - lo) / (hi - lo)) * (height - 8)
  const d = vals.map((v, i) => `${i ? 'L' : 'M'}${((i / (vals.length - 1)) * w).toFixed(2)},${y(v).toFixed(2)}`).join('')
  return (
    <svg viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" width="100%" height={height} aria-hidden>
      <path d={d} fill="none" stroke={AVG} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  )
}
