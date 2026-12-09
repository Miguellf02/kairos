import {
  Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { fmtNum, fmtShort } from '@/lib/format'
import { ChartEmpty as Empty } from '@/components/ui/page'

// Gráficos de Progreso, en un módulo aparte para cargarlos en diferido (recharts pesa).

export interface Week {
  week_start: string; days: number; compliance: number; perfect_days: number
  sessions_planned: number; sessions_done: number; runs: number; strength: number; mma: number; other: number
  km: number; weight_avg7: number | null
}
export interface Day {
  date: string; ratio: number; done_day: boolean
  kcal: number | null; protein_g: number | null; kcal_target: number | null; protein_target_g: number | null
}
// ---------------------------------------------------------------- paleta (validada con dataviz sobre #0f0f0f, modo oscuro)

const S1 = '#338ced' // carrera / serie principal
const S2 = '#e76624' // fuerza
const S3 = '#00a888' // otros
const S4 = '#d28e05' // MMA (validado: paleta oscura de 4, pares adyacentes)
const GRID = '#1f1f1f'
const AXIS = '#737373'
const SURFACE = '#0f0f0f'
const MUTED_BAR = '#3a3a3a'

const weekLabel = (ws: string) => `Sem ${fmtShort(ws)}`

const tooltipProps = {
  cursor: { fill: 'rgba(255,255,255,0.04)' },
  contentStyle: { background: SURFACE, border: '1px solid #232323', borderRadius: 4, fontSize: 12 },
  labelStyle: { color: '#a1a1a1' },
  itemStyle: { color: '#ededed' },
} as const

export function WeeklyCompliance({ weeks, best, worst }: { weeks: Week[]; best?: string; worst?: string }) {
  if (!weeks.length) return <Empty />
  const data = weeks.map((w) => ({ ...w, pct: Math.round(w.compliance * 100) }))
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 18, right: 4, left: -22, bottom: 0 }} barCategoryGap={2}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="week_start" tickFormatter={fmtShort} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} minTickGap={16} />
        <YAxis domain={[0, 100]} ticks={[0, 50, 80, 100]} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} />
        <Tooltip {...tooltipProps} labelFormatter={(l) => weekLabel(String(l))} formatter={(v) => [String(v), 'Puntuación']} />
        <Bar dataKey="pct" radius={[4, 4, 0, 0]} maxBarSize={40} isAnimationActive={false}>
          {data.map((w) => (
            <Cell key={w.week_start} fill={w.week_start === worst && worst !== best ? MUTED_BAR : S1} />
          ))}
          <LabelList
            dataKey="week_start"
            position="top"
            content={(p) => {
              const { x, y, width, value } = p as { x: number; y: number; width: number; value: string }
              const tag = value === best ? 'MEJOR' : value === worst && worst !== best ? 'PEOR' : ''
              return tag ? <text x={x + width / 2} y={y - 6} textAnchor="middle" fontSize={9} fontWeight={700} letterSpacing="0.12em" fill="#a1a1a1">{tag}</text> : null
            }}
          />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function TrainingStack({ weeks }: { weeks: Week[] }) {
  if (!weeks.some((w) => w.runs + w.strength + w.mma + w.other > 0)) return <Empty>Registra entrenos arriba y aparecerán aquí.</Empty>
  const series = [
    { key: 'runs', label: 'Carrera', color: S1 },
    { key: 'strength', label: 'Fuerza', color: S2 },
    { key: 'other', label: 'Otros', color: S3 },
    { key: 'mma', label: 'MMA', color: S4 },
  ] as const
  return (
    <div>
      <Legend items={series.map((x) => ({ label: x.label, color: x.color }))} />
      <ResponsiveContainer width="100%" height={200}>
        <BarChart data={weeks} margin={{ top: 8, right: 4, left: -26, bottom: 0 }} barCategoryGap={2}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="week_start" tickFormatter={fmtShort} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} minTickGap={16} />
          <YAxis allowDecimals={false} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} />
          <Tooltip {...tooltipProps} labelFormatter={(l) => weekLabel(String(l))}
            formatter={(v, name) => [v, series.find((x) => x.key === name)?.label ?? name]} />
          {series.map((x, i) => (
            <Bar key={x.key} dataKey={x.key} stackId="t" fill={x.color} stroke={SURFACE} strokeWidth={2} maxBarSize={40}
              radius={i === series.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export function SimpleBars({ data, unit, color, domain, xFormat, labelFormat, digits = 0, yUnit }: {
  data: { x: string; y: number | null }[]; unit: string; color: string; domain?: [number, number]
  xFormat?: (v: string) => string; labelFormat: (v: unknown) => string; digits?: number; yUnit?: string
}) {
  if (!data.some((d) => d.y)) return <Empty />
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 8, right: 4, left: -22, bottom: 0 }} barCategoryGap={2}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="x" tickFormatter={xFormat} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} minTickGap={12} />
        <YAxis domain={domain ?? [0, 'auto']} unit={yUnit} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} />
        <Tooltip {...tooltipProps} labelFormatter={labelFormat} formatter={(v) => [`${fmtNum(Number(v), digits)} ${unit}`, '']} separator="" />
        <Bar dataKey="y" fill={color} radius={[4, 4, 0, 0]} maxBarSize={40} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  )
}

export function Nutrition({ daily, field, target, unit }: { daily: Day[]; field: 'kcal' | 'protein_g'; target: 'kcal_target' | 'protein_target_g'; unit: string }) {
  if (!daily.some((d) => d[field] !== null)) return <Empty>Registra comidas en Nutrición y aparecerán aquí.</Empty>
  return (
    <div>
      <Legend items={[{ label: unit === 'g' ? 'Proteína' : 'Kcal', color: S1 }, { label: 'Objetivo', color: AXIS, dashed: true }]} />
      <ResponsiveContainer width="100%" height={200}>
        <ComposedChart data={daily} margin={{ top: 8, right: 4, left: -14, bottom: 0 }} barCategoryGap={2}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="date" tickFormatter={fmtShort} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} minTickGap={20} />
          <YAxis domain={[0, 'auto']} stroke={AXIS} tickLine={false} axisLine={false} fontSize={12} />
          <Tooltip {...tooltipProps} labelFormatter={(l) => fmtShort(String(l))}
            formatter={(v, name) => [v === null || v === undefined ? '—' : `${fmtNum(Number(v))} ${unit}`, name === target ? 'Objetivo' : 'Ingesta']} />
          <Bar dataKey={field} fill={S1} radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
          <Line dataKey={target} stroke={AXIS} strokeDasharray="4 4" strokeWidth={2} dot={false} type="stepAfter" isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}

function Legend({ items }: { items: { label: string; color: string; dashed?: boolean }[] }) {
  return (
    <div className="mb-2 flex flex-wrap items-center gap-4 text-caption text-muted-foreground">
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1.5">
          {i.dashed ? <span className="w-4 border-t-2 border-dashed" style={{ borderColor: i.color }} /> : <span className="size-2.5 rounded-[2px]" style={{ background: i.color }} />}
          {i.label}
        </span>
      ))}
    </div>
  )
}
