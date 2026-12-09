import { CartesianGrid, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis, ComposedChart } from 'recharts'
import type { WeightSeries } from '@/lib/types'
import { fmtNum, fmtShort } from '@/lib/format'

// Colores validados con el validador de dataviz sobre #0a0a0a: media 7d en azul (la tendencia
// es lo importante); pesadas diarias en gris neutro como contexto (se distinguen además por la forma).
const AVG = '#338ced'
const RAW = '#8f8f8f'
const GRID = '#1f1f1f'
const AXIS = '#737373'

export function WeightChart({ data, height = 220 }: { data: WeightSeries; height?: number }) {
  if (data.points.length === 0) {
    return <div className="flex h-40 items-center justify-center text-sm text-subtle">Aún no hay pesos. Registra el primero.</div>
  }
  const kgs = data.points.flatMap((p) => [p.kg, p.avg7])
  const lo = Math.floor(Math.min(...kgs, data.target_kg) - 0.5)
  const hi = Math.ceil(Math.max(...kgs) + 0.5)
  const step = hi - lo > 6 ? 2 : 1
  const ticks = Array.from({ length: Math.floor((hi - lo) / step) + 1 }, (_, i) => lo + i * step)
  return (
    <div>
      <div className="mb-2 flex items-center gap-4 text-caption text-muted-foreground">
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded-full" style={{ background: AVG }} />Media 7 días</span>
        <span className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: RAW }} />Pesada diaria</span>
        <span className="flex items-center gap-1.5"><span className="w-4 border-t border-dashed" style={{ borderColor: AXIS }} />Objetivo {fmtNum(data.target_kg)} kg</span>
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={data.points} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="date" tickFormatter={fmtShort} stroke={AXIS} tickLine={false} axisLine={false} fontSize={11} minTickGap={24} />
          <YAxis domain={[lo, hi]} ticks={ticks} stroke={AXIS} tickLine={false} axisLine={false} fontSize={11} />
          <ReferenceLine y={data.target_kg} stroke={AXIS} strokeDasharray="4 4" />
          <Tooltip
            cursor={{ stroke: '#3a3a3a' }}
            contentStyle={{ background: '#0f0f0f', border: '1px solid #232323', borderRadius: 8, fontSize: 12 }}
            labelStyle={{ color: '#a1a1a1' }}
            itemStyle={{ color: '#ededed' }}
            labelFormatter={(l) => fmtShort(String(l))}
            formatter={(v, name) => [`${fmtNum(Number(v), 1)} kg`, name === 'avg7' ? 'Media 7d' : 'Pesada']}
          />
          <Scatter dataKey="kg" fill={RAW} shape={(p: { cx?: number; cy?: number }) => <circle cx={p.cx} cy={p.cy} r={3} fill={RAW} stroke="#0a0a0a" strokeWidth={2} />} isAnimationActive={false} />
          <Line type="monotone" dataKey="avg7" stroke={AVG} strokeWidth={2} dot={false} activeDot={{ r: 4, stroke: '#0a0a0a', strokeWidth: 2 }} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}
