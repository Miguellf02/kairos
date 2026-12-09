import { splitLabel } from '@/components/Checklist'
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react'
import { Trophy, TriangleAlert } from 'lucide-react'
import { useApi } from '@/lib/hooks'
import type { WeightSeries } from '@/lib/types'
import { fmtDay, fmtNum, fmtShort } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { PageHeader } from '@/components/ui/page'
import { WeightLog, WorkoutLog } from '@/components/Logs'
import type { Day, Week } from '@/components/ProgressCharts'
import { ChartEmpty as Empty } from '@/components/ui/page'

// Los gráficos (recharts, ~470 KB) llegan después del texto: los indicadores se pintan en cuanto
// llegan los datos y cada gráfico ocupa su hueco con un esqueleto de la misma altura.
const charts = () => import('@/components/ProgressCharts')
const WeightChart = lazy(() => import('@/components/WeightChart').then((m) => ({ default: m.WeightChart })))
const WeeklyCompliance = lazy(() => charts().then((m) => ({ default: m.WeeklyCompliance })))
const TrainingStack = lazy(() => charts().then((m) => ({ default: m.TrainingStack })))
const SimpleBars = lazy(() => charts().then((m) => ({ default: m.SimpleBars })))
const Nutrition = lazy(() => charts().then((m) => ({ default: m.Nutrition })))

// ---------------------------------------------------------------- tipos de /api/stats

interface Kpis {
  days_tracked: number; since: string
  weight_now: number | null; weight_start: number; weight_target: number
  weight_change_total: number | null; weight_change_range: number | null; weight_to_target: number | null
  weight_rate_kg_week: number | null; weigh_ins: number
  compliance_avg: number | null; perfect_days: number; streak: number; best_streak: number
  sessions_planned: number; sessions_done: number; adherence: number | null
  workouts: number; runs: number; strength: number; mma: number; km: number; minutes: number
  nutrition_days: number; kcal_avg: number | null; protein_avg: number | null
  protein_hit_rate: number | null; kcal_in_range_rate: number | null; days_to_race: number | null; race_date: string | null
}
interface Stats {
  today: string; range_days: number; kpis: Kpis
  weight: Pick<WeightSeries, 'points' | 'target_kg'>
  daily: Day[]; weekly: Week[]; best_week: Week | null; worst_week: Week | null
  items: { label: string; done: number; total: number; rate: number }[]
  weekday: { weekday: number; compliance: number | null; days: number }[]
}

// ---------------------------------------------------------------- paleta (validada con dataviz sobre #0f0f0f, modo oscuro)

const S1 = '#338ced' // serie principal (mismo azul que en los gráficos)

const RANGES = [
  { days: 30, label: '30D' },
  { days: 90, label: '90D' },
  { days: 180, label: '6M' },
  { days: 365, label: '1A' },
]
const WEEKDAYS = ['L', 'M', 'X', 'J', 'V', 'S', 'D']

const score = (r: number | null | undefined) => (r === null || r === undefined ? '—' : String(Math.round(r * 100)))
const pct = (r: number | null | undefined) => (r === null || r === undefined ? '—' : `${Math.round(r * 100)}%`)
const signed = (n: number | null | undefined, digits = 1) =>
  n === null || n === undefined ? '—' : `${n > 0 ? '+' : ''}${fmtNum(n, digits)}`
const weekLabel = (ws: string) => `Sem ${fmtShort(ws)}`

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

// ---------------------------------------------------------------- página

export default function ProgressPage() {
  const [days, setDays] = useState(90)
  const { data, loading, reload } = useApi<Stats>(`/stats?days=${days}`)

  return (
    <div>
      <PageHeader
        art="contours"
        eyebrow="Progreso"
        title="Tendencias"
        subtitle={data ? `Desde el ${fmtShort(data.kpis.since)} · ${plural(data.kpis.days_tracked, 'día', 'días')} registrados` : 'Peso, entrenos y puntuación'}
      />

      <div className="mb-8 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <WeightLog onChanged={reload} />
        <WorkoutLog onChanged={reload} />
      </div>

      <div role="radiogroup" aria-label="Rango" className="mb-6 inline-flex rounded-lg border bg-card p-0.5">
        {RANGES.map((r) => (
          <button
            key={r.days}
            role="radio"
            aria-checked={days === r.days}
            onClick={() => setDays(r.days)}
            className={cn(
              'rounded-md px-3 py-1 font-mono text-caption transition-colors',
              days === r.days ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {r.label}
          </button>
        ))}
      </div>

      {!data || loading ? <StatsSkeleton /> : <StatsBody s={data} />}
    </div>
  )
}

function StatsBody({ s }: { s: Stats }) {
  const k = s.kpis
  const early = k.days_tracked < 7
  return (
    <div className="space-y-6">
      {early ? (
        <p className="border-l-2 border-accent pl-3 text-caption text-muted-foreground">
          {plural(k.days_tracked, 'día', 'días')} registrados de momento.
        </p>
      ) : null}

      {/* -------------------------------------------------------- KPIs */}
      <section aria-label="Indicadores" className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border lg:grid-cols-4">
        <Tile label="Peso (media 7d)" value={k.weight_now !== null ? fmtNum(k.weight_now, 1) : '—'} unit="kg"
          sub={k.weight_change_total !== null ? `${signed(k.weight_change_total)} kg desde ${fmtNum(k.weight_start, 0)}` : 'Registra tu peso'} />
        <Tile label="Al objetivo" value={k.weight_to_target !== null ? fmtNum(Math.max(0, k.weight_to_target), 1) : '—'} unit="kg"
          sub={`Meta ${fmtNum(k.weight_target, 0)} kg`} />
        <Tile label="Ritmo" value={k.weight_rate_kg_week !== null ? signed(-k.weight_rate_kg_week, 2) : '—'} unit="kg/sem"
          sub="Banda sana: −0,2 a −0,75" />
        {k.days_to_race != null && k.race_date ? (
          <Tile label="Carrera" value={String(k.days_to_race)} unit="días" sub={fmtDay(k.race_date, { day: 'numeric', month: 'short', year: 'numeric' })} />
        ) : null}

        <Tile label="Puntuación media" value={score(k.compliance_avg)} sub={`${plural(k.perfect_days, 'día hecho', 'días hechos')} (80 o más)`} />
        <Tile label="Racha" value={String(k.streak)} unit={k.streak === 1 ? 'día' : 'días'} sub={`Mejor: ${k.best_streak}`} />
        <Tile label="Entrenos" value={`${k.sessions_done}/${k.sessions_planned}`} sub={`Adherencia ${pct(k.adherence)}`} />
        <Tile label="Corriendo" value={fmtNum(k.km, 1)} unit="km" sub={`${plural(k.runs, 'salida', 'salidas')} · ${k.strength} fuerza · ${k.mma} MMA`} />

        <Tile label="Energía media" value={k.kcal_avg !== null ? fmtNum(k.kcal_avg) : '—'} sub={`En rango ${pct(k.kcal_in_range_rate)} de los días`} />
        <Tile label="Proteína media" value={k.protein_avg !== null ? fmtNum(k.protein_avg) : '—'} unit="g" sub={`Objetivo cumplido ${pct(k.protein_hit_rate)}`} />
        <Tile label="Pesadas" value={String(k.weigh_ins)} sub={`${plural(k.nutrition_days, 'día', 'días')} con comidas`} />
        <Tile label="Minutos" value={fmtNum(k.minutes)} unit="min" sub={plural(k.workouts, 'entreno registrado', 'entrenos registrados')} />
      </section>

      {/* -------------------------------------------------------- mejor / peor semana */}
      {s.best_week ? (
        <section className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border bg-border sm:grid-cols-2" aria-label="Mejor y peor semana">
          <WeekCallout kind="best" w={s.best_week} />
          {s.worst_week && s.worst_week.week_start !== s.best_week.week_start ? <WeekCallout kind="worst" w={s.worst_week} /> : (
            <div className="bg-card p-5 text-xs text-muted-foreground">La peor semana aparecerá cuando lleves al menos dos.</div>
          )}
        </section>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Peso" desc="Media de 7 días">
          <WeightChart data={{ ...s.weight, start_kg: k.weight_start, current_avg7: k.weight_now, rate_kg_week: k.weight_rate_kg_week } as WeightSeries} height={220} />
        </ChartCard>

        <ChartCard title="Puntuación por semana" desc="0-100">
          <WeeklyCompliance weeks={s.weekly} best={s.best_week?.week_start} worst={s.worst_week?.week_start} />
        </ChartCard>

        <ChartCard title="Entrenos por semana">
          <TrainingStack weeks={s.weekly} />
        </ChartCard>

        <ChartCard title="Km por semana">
          <SimpleBars data={s.weekly.map((w) => ({ x: w.week_start, y: w.km }))} unit="km" color={S1} xFormat={fmtShort} labelFormat={(t) => weekLabel(String(t))} digits={1} />
        </ChartCard>

        <ChartCard title="Energía diaria">
          <Nutrition daily={s.daily} field="kcal" target="kcal_target" unit="kcal" />
        </ChartCard>

        <ChartCard title="Proteína diaria">
          <Nutrition daily={s.daily} field="protein_g" target="protein_target_g" unit="g" />
        </ChartCard>

        <ChartCard title="Hábitos">
          <Habits items={s.items} />
        </ChartCard>

        <ChartCard title="Por día de la semana">
          <SimpleBars
            data={s.weekday.map((d) => ({ x: WEEKDAYS[d.weekday], y: d.compliance === null ? null : Math.round(d.compliance * 100) }))}
            unit="" color={S1} domain={[0, 100]} labelFormat={(t) => String(t)}
          />
        </ChartCard>
      </div>

      <WeeklyTable weeks={s.weekly} />
    </div>
  )
}

// ---------------------------------------------------------------- piezas

function Tile({ label, value, unit, sub, icon }: { label: string; value: string; unit?: string; sub?: string; icon?: ReactNode }) {
  return (
    <div className="bg-card p-4 sm:p-5">
      <div className="flex items-center justify-between">
        <p className="text-caption text-muted-foreground">{label}</p>
        {icon}
      </div>
      <p className="tabular mt-2 text-display font-semibold tracking-[-0.04em]">
        {value}
        {unit ? <span className="ml-1 text-body font-normal text-muted-foreground">{unit}</span> : null}
      </p>
      {sub ? <p className="mt-1 text-caption text-subtle">{sub}</p> : null}
    </div>
  )
}

function WeekCallout({ kind, w }: { kind: 'best' | 'worst'; w: Week }) {
  const best = kind === 'best'
  const Icon = best ? Trophy : TriangleAlert
  return (
    <div className="bg-card p-5">
      <div className="flex items-center gap-2">
        <Icon className={cn('size-4', best ? 'text-good' : 'text-warn')} />
        <p className="text-caption text-muted-foreground">{best ? 'Mejor semana' : 'Semana a mejorar'}</p>
      </div>
      <p className="tabular mt-2 text-title font-semibold">{score(w.compliance)} <span className="text-body font-normal text-muted-foreground">· {weekLabel(w.week_start)}</span></p>
      <p className="mt-1 text-caption text-subtle">
        {w.sessions_done}/{w.sessions_planned} sesiones · {w.runs} carreras · {fmtNum(w.km, 1)} km · {plural(w.perfect_days, 'día hecho', 'días hechos')}
      </p>
    </div>
  )
}

function ChartCard({ title, desc, children, height = 228 }: { title: string; desc?: string; children: ReactNode; height?: number }) {
  // Un gráfico fuera de pantalla no se dibuja hasta que se acerca: en móvil casi todos lo están.
  const ref = useRef<HTMLDivElement>(null)
  const [shown, setShown] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof IntersectionObserver === 'undefined') { setShown(true); return }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { setShown(true); io.disconnect() }
    }, { rootMargin: '200px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  return (
    <Card className="min-w-0">
      <CardHeader>
        <div>
          <CardTitle>{title}</CardTitle>
          <CardDescription>{desc}</CardDescription>
        </div>
      </CardHeader>
      <CardContent>
        <div ref={ref}>
          {shown ? <Suspense fallback={<Skeleton style={{ height }} />}>{children}</Suspense> : <Skeleton style={{ height }} />}
        </div>
      </CardContent>
    </Card>
  )
}

function Habits({ items }: { items: Stats['items'] }) {
  if (!items.length) return <Empty>Marca tu checklist en «Hoy».</Empty>
  return (
    <ul className="space-y-2.5">
      {items.map((it) => (
        <li key={it.label} className="grid grid-cols-[minmax(0,1fr)_3rem] items-center gap-3" title={`${it.done}/${it.total} días`}>
          <div className="min-w-0">
            <p className="truncate text-caption" title={it.label}>{splitLabel(it.label)[0]}</p>
            <div className="mt-1 h-1.5 w-full bg-muted">
              <div className="h-full rounded-r-[4px]" style={{ width: `${Math.max(2, it.rate * 100)}%`, background: S1 }} />
            </div>
          </div>
          <span className="tabular text-right text-xs font-medium">{pct(it.rate)}</span>
        </li>
      ))}
    </ul>
  )
}

function WeeklyTable({ weeks }: { weeks: Week[] }) {
  const [open, setOpen] = useState(false)
  if (!weeks.length) return null
  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Tabla semanal</CardTitle>
          <CardDescription>Todos los números por semana</CardDescription>
        </div>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="text-caption text-muted-foreground hover:text-foreground">
          {open ? 'Ocultar' : 'Ver tabla'}
        </button>
      </CardHeader>
      {open ? (
        <CardContent className="overflow-x-auto">
          <table className="tabular w-full min-w-[34rem] text-xs">
            <thead>
              <tr className="text-left text-caption text-muted-foreground">
                {['Semana', 'Puntuación', 'Días hechos', 'Sesiones', 'Carreras', 'Fuerza', 'MMA', 'Km', 'Peso 7d'].map((h) => <th key={h} scope="col" className="pb-2 pr-3 font-medium">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {[...weeks].reverse().map((w) => (
                <tr key={w.week_start} className="border-t">
                  <td className="py-2 pr-3">{fmtShort(w.week_start)}</td>
                  <td className="pr-3">{score(w.compliance)}</td>
                  <td className="pr-3">{w.perfect_days}/{w.days}</td>
                  <td className="pr-3">{w.sessions_done}/{w.sessions_planned}</td>
                  <td className="pr-3">{w.runs}</td>
                  <td className="pr-3">{w.strength}</td>
                  <td className="pr-3">{w.mma}</td>
                  <td className="pr-3">{fmtNum(w.km, 1)}</td>
                  <td className="pr-3">{w.weight_avg7 !== null ? fmtNum(w.weight_avg7, 1) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      ) : null}
    </Card>
  )
}

function StatsSkeleton() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-64" />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2"><Skeleton className="h-72" /><Skeleton className="h-72" /></div>
    </div>
  )
}

