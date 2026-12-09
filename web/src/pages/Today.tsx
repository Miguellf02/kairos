import { addTransitionType, startTransition, useRef, useState, type FormEvent, type TouchEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowRight, Check, ChevronLeft, ChevronRight } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { primeApi, useApi } from '@/lib/hooks'
import { goalProgress } from '@/lib/goals'
import type { CalendarEvent, Dashboard, DayCompliance, Deviation, FocusToday, Goal, PlannedSession } from '@/lib/types'
import { addDays, capitalize, daysUntil, fmtDay, fmtNum, weekdayLetter } from '@/lib/format'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ErrorState, Section } from '@/components/ui/page'
import { Checklist } from '@/components/Checklist'
import { KIND_TONE, KindIcon, SessionCard, SessionRow } from '@/components/Sessions'
import { Ring } from '@/components/Ring'
import { useOnLogged } from '@/components/QuickAdd'
import { EVENT_KINDS } from '@/components/Calendar'
import { FocusTodayCard } from '@/components/FocusToday'
import { Sparkline } from '@/components/Sparkline'
import { AiUnavailableNote } from '@/components/AiStatus'
import { cn } from '@/lib/utils'

export default function TodayPage() {
  const params = useParams()
  const navigate = useNavigate()
  const { data, setData, loading, error, reload } = useApi<Dashboard>(`/dashboard${params.date ? `?day=${params.date}` : ''}`, [params.date])
  const streaks = useApi<{ days: number; items: Record<string, number> }>('/streaks', [data?.checklist.score])
  useOnLogged(reload)
  const [moving, setMoving] = useState(false)
  const touch = useRef<{ x: number; y: number; t: number } | null>(null)

  if (error) return <ErrorState message={error} onRetry={reload} />
  // Al cambiar de día se mantiene el anterior hasta que llega el nuevo: sin parpadeo de esqueleto.
  if (!data) return <TodaySkeleton />

  const isToday = data.date === data.today
  const isFuture = data.date > data.today
  const isTomorrow = data.date === addDays(data.today, 1)
  // Cambio de día: primero se pide el día nuevo y después se navega dentro de una transición con
  // dirección, para que la View Transition deslice el día completo (index.css, «day-next/prev»).
  async function go(d: string) {
    if (!data || d === data.date || moving) return
    const path = d === data.today ? '' : `?day=${d}`
    setMoving(true)
    try {
      const next = await api.get<Dashboard>(`/dashboard${path}`)
      primeApi(`/dashboard${path}`, next)
      startTransition(() => {
        addTransitionType(d > data.date ? 'day-next' : 'day-prev')
        setData(next)
        navigate(d === data.today ? '/' : `/dia/${d}`)
      })
    } catch {
      navigate(d === data.today ? '/' : `/dia/${d}`)
    } finally {
      setMoving(false)
    }
  }
  // Deslizar el dedo en horizontal cambia de día, como pasar páginas.
  function onTouchStart(e: TouchEvent) {
    const t = e.touches[0]
    touch.current = t && e.touches.length === 1 ? { x: t.clientX, y: t.clientY, t: Date.now() } : null
  }
  function onTouchEnd(e: TouchEvent) {
    const s = touch.current
    const t = e.changedTouches[0]
    touch.current = null
    if (!s || !t || !data) return
    const dx = t.clientX - s.x
    const dy = t.clientY - s.y
    if (Math.abs(dx) > 70 && Math.abs(dy) < Math.abs(dx) / 2 && Date.now() - s.t < 700) void go(addDays(data.date, dx < 0 ? 1 : -1))
  }
  const setChecklist = (c: DayCompliance) => setData({ ...data, checklist: c })
  const eyebrow = isToday ? 'Hoy' : isTomorrow ? 'Mañana' : isFuture ? 'Más adelante' : 'Día pasado'
  const raceLine = raceText(data)

  const setSession = (x: PlannedSession) => {
    setData({ ...data, plan: { ...data.plan, sessions: data.plan.sessions.map((s) => (s.id === x.id ? x : s)) } })
    void reload() // la checklist (entreno automático) y la semana dependen de las sesiones
  }
  const sessions = data.plan.sessions
  const doneSessions = sessions.filter((s) => s.status === 'done').length
  const habits = data.checklist.items
  const habitsDone = habits.filter((i) => i.done === true).length
  const isPast = data.date < data.today

  return (
    <div className="space-y-5" aria-busy={loading || moving} onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
      <header className="flex items-end justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-caption uppercase tracking-[0.08em] text-accent">{eyebrow}</p>
          <h1 className="mt-0.5 text-2xl font-semibold tracking-[-0.03em] sm:text-display">{capitalize(fmtDay(data.date))}</h1>
          <p className="mt-0.5 truncate text-caption text-muted-foreground">{[phaseText(data), raceLine].filter(Boolean).join(' · ')}</p>
        </div>
        <nav aria-label="Cambiar de día" className="flex shrink-0 items-center gap-1">
          {!isToday ? <Button variant="outline" size="sm" onClick={() => go(data.today)}>Hoy</Button> : null}
          <Button variant="ghost" size="icon" aria-label="Día anterior" onClick={() => go(addDays(data.date, -1))}><ChevronLeft /></Button>
          <Button variant="ghost" size="icon" aria-label="Día siguiente" onClick={() => go(addDays(data.date, 1))}><ChevronRight /></Button>
        </nav>
      </header>

      <WeekStrip data={data} onPick={go} />

      <AiUnavailableNote />

      <TodayFocus day={data.date} />

      {!isFuture ? (
        <div className="grid grid-cols-3 gap-2 rounded-lg border bg-card px-2 py-4" data-testid="rings">
          <Ring label="Entreno" value={sessions.length ? doneSessions : 1} max={sessions.length || 1} tone="run" onClick={() => document.getElementById('toca')?.scrollIntoView({ behavior: 'smooth' })}>
            {sessions.length ? `${doneSessions}/${sessions.length}` : <Check className="size-5" aria-hidden />}
          </Ring>
          <Ring label="Hábitos" value={habitsDone} max={habits.length} tone="accent" onClick={() => document.getElementById('habitos')?.scrollIntoView({ behavior: 'smooth' })}>
            {habitsDone}/{habits.length}
          </Ring>
          <Ring label="Proteína" value={data.intake.protein_g} max={data.plan.protein_target_g ?? 0} tone="protein" onClick={() => navigate('/nutricion')}>
            <span>{fmtNum(data.intake.protein_g)}<span className="text-caption font-normal text-muted-foreground">g</span></span>
          </Ring>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
        <div className="min-w-0 space-y-5 lg:col-span-3">
          <section id="toca" aria-labelledby="toca-title" className="space-y-2.5">
            <div className="flex items-baseline justify-between gap-3 px-1">
              <h2 id="toca-title" className="text-lead font-semibold">{isToday ? 'Entrenos de hoy' : 'Entrenos'}</h2>
              {data.plan.source === 'manual' ? <Badge>Editado a mano</Badge> : null}
            </div>
            {data.plan.focus ? <p className="line-clamp-2 px-1 text-caption text-muted-foreground">{data.plan.focus}</p> : null}
            {sessions.length ? (
              sessions.map((s) => <SessionCard key={s.id} s={s} onChange={setSession} readOnly={isFuture} missed={isPast} />)
            ) : (
              <div className="rounded-lg border border-dashed px-4 py-6 text-center text-body text-muted-foreground">Descanso</div>
            )}
            {(data.workouts ?? []).map((w) => (
              <div key={w.id} className="flex items-center gap-3 rounded-lg border bg-card px-4 py-3" data-testid="workout-row">
                <span className={cn('flex size-8 shrink-0 items-center justify-center rounded-md', KIND_TONE[w.kind].bg, KIND_TONE[w.kind].text)}><KindIcon kind={w.kind} /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-body">{w.text}</span>
                  <span className="tabular block text-caption text-muted-foreground">
                    Registrado{w.duration_min ? ` · ${w.duration_min} min` : ''}{w.distance_km ? ` · ${fmtNum(w.distance_km, 1)} km` : ''}
                  </span>
                </span>
                <Check className="size-4 shrink-0 text-good" aria-hidden />
              </div>
            ))}
          </section>

          {isFuture ? (
            <Section title="Objetivos del día"><Targets kcal={data.plan.kcal_target} protein={data.plan.protein_target_g} /></Section>
          ) : (
            <FuelCard data={data} />
          )}

          {!isFuture ? (
            <Section
              id="habitos"
              title="Hábitos"
              actions={<span className="tabular text-caption text-muted-foreground">Nota <span className="text-lead font-semibold text-foreground" data-testid="score">{data.checklist.score}</span></span>}
            >
              <Checklist data={data.checklist} onChange={setChecklist} streaks={streaks.data?.items} />
            </Section>
          ) : null}
        </div>

        <div className="min-w-0 space-y-5 lg:col-span-2">
          <DeviationsCard deviations={data.deviations} />
          {!isFuture ? <WeightCard data={data} onSaved={reload} /> : null}
          <AgendaCard data={data} onToggle={(e) => setData({ ...data, agenda: { ...data.agenda, today: data.agenda.today.map((x) => (x.id === e.id ? e : x)) } })} />
          {!isFuture ? <NextDayCard next={data.next} today={data.today} onOpen={() => go(data.next.date)} /> : null}
          <GoalsCard goals={data.goals} />
        </div>
      </div>
    </div>
  )
}

/** «Recuperar base (dic 2026)» → «Recuperar base»: la fecha ya se ve en Plan. */
function shortPhase(label: string): string {
  return label.replace(/\s*\([^)]*\)/g, '')
}

/** Fase del día; la semana solo si la etiqueta no la lleva ya (plan general). */
export function phaseText(data: Pick<Dashboard, 'phase'>): string {
  const label = shortPhase(data.phase.label)
  return data.phase.week && !/semana/i.test(label) ? `${label} · sem. ${data.phase.week}` : label
}

/** Cuenta atrás a la carrera objetivo de cada cuenta (sin carrera, nada). */
export function raceText(data: Pick<Dashboard, 'days_to_race' | 'race' | 'program'>): string {
  const n = data.days_to_race
  if (n == null) return ''
  if (n === 0) return 'hoy es la carrera'
  const days = `${n} ${n === 1 ? 'día' : 'días'}`
  if (data.program === 'custom') return `${days} al maratón`
  // Plan general: la fase ya nombra la carrera; basta la cuenta atrás.
  return days
}

/** Energía restante como cifra grande y proteína como barra: lo que sirve para decidir qué comer. */
function FuelCard({ data }: { data: Dashboard }) {
  const { intake, plan } = data
  const left = plan.kcal_target !== null ? Math.round(plan.kcal_target - intake.kcal) : null
  const protLeft = plan.protein_target_g !== null ? Math.max(0, Math.round(plan.protein_target_g - intake.protein_g)) : null
  return (
    <Section
      id="comida"
      title="Comida"
      actions={<Link to="/nutricion" className="flex items-center gap-1 text-caption text-muted-foreground hover:text-foreground">Detalle <ArrowRight className="size-3" aria-hidden /></Link>}
    >
      <div className="flex items-end justify-between gap-4">
        <div>
          <p className="text-caption text-muted-foreground">{left !== null && left < 0 ? 'Por encima' : 'Quedan'}</p>
          <p className={cn('tabular text-display font-semibold tracking-[-0.04em]', left !== null && left < -100 && 'text-warn')}>
            {fmtNum(left === null ? null : Math.abs(left))}<span className="ml-1 text-body font-normal text-muted-foreground">kcal</span>
          </p>
        </div>
        <p className="tabular pb-1.5 text-right text-caption text-muted-foreground">
          {fmtNum(intake.kcal)} de {fmtNum(plan.kcal_target)}
          {intake.pending ? <><br />{intake.pending} por estimar</> : null}
        </p>
      </div>
      <div className="mt-4 space-y-1.5">
        <div className="flex justify-between text-caption">
          <span className="text-muted-foreground">Proteína</span>
          <span className="tabular">{protLeft ? `faltan ${fmtNum(protLeft)} g` : <span className="text-good">hecho</span>}</span>
        </div>
        <Progress value={plan.protein_target_g ? (intake.protein_g / plan.protein_target_g) * 100 : 0} tone={protLeft ? 'default' : 'good'} label="Proteína" />
      </div>
    </Section>
  )
}

/** Franja de la semana: cada día con su letra, número y un punto de estado de las sesiones. */
function WeekStrip({ data, onPick }: { data: Dashboard; onPick: (d: string) => void }) {
  return (
    <div className="grid grid-cols-7 gap-1" role="list" aria-label="Semana">
      {data.week.days.map((d) => {
        const selected = d.date === data.date
        const past = d.date < data.today
        const isToday = d.date === data.today
        const state = d.sessions_planned === 0 ? 'rest' : d.sessions_done >= d.sessions_planned ? 'done' : past ? 'missed' : d.sessions_done > 0 ? 'partial' : 'planned'
        return (
          <button
            key={d.date}
            type="button"
            role="listitem"
            onClick={() => onPick(d.date)}
            aria-current={selected ? 'date' : undefined}
            aria-label={`${fmtDay(d.date)}: ${{ rest: 'descanso', done: 'hecho', missed: 'sin hacer', partial: 'a medias', planned: 'pendiente' }[state]}`}
            className={cn(
              'flex flex-col items-center gap-1 rounded-lg py-2 transition-colors',
              selected ? 'bg-foreground text-background' : 'hover:bg-muted',
            )}
          >
            <span className={cn('text-caption', selected ? 'text-background/70' : 'text-subtle')}>{weekdayLetter(d.date)}</span>
            <span className={cn('tabular text-body font-semibold', isToday && !selected && 'text-accent')}>{Number(d.date.slice(8))}</span>
            <span
              className={cn(
                'size-1.5 rounded-full',
                state === 'done' && 'bg-good',
                state === 'missed' && 'bg-bad',
                state === 'partial' && 'bg-warn',
                state === 'planned' && (selected ? 'border border-background/60' : 'border border-muted-foreground'),
                state === 'rest' && 'bg-transparent',
              )}
              aria-hidden
            />
          </button>
        )
      })}
    </div>
  )
}

function Targets({ kcal, protein }: { kcal: number | null; protein: number | null }) {
  return (
    <dl className="grid grid-cols-2 gap-4">
      <div>
        <dt className="text-caption text-muted-foreground">Objetivo de energía</dt>
        <dd className="tabular text-lead font-semibold">{fmtNum(kcal)} kcal</dd>
      </div>
      <div>
        <dt className="text-caption text-muted-foreground">Objetivo de proteína</dt>
        <dd className="tabular text-lead font-semibold">{fmtNum(protein)} g</dd>
      </div>
    </dl>
  )
}

const SEVERITY: Record<Deviation['severity'], { label: string; className: string }> = {
  alert: { label: 'Importante', className: 'bg-bad' },
  warn: { label: 'Atención', className: 'bg-warn' },
  info: { label: 'Aviso', className: 'bg-muted-foreground' },
}

function DeviationsCard({ deviations }: { deviations: Deviation[] }) {
  if (!deviations.length) return null
  return (
    <Section id="desviaciones" title="Avisos">
      <ul className="space-y-3">
        {deviations.map((d) => (
          <li key={d.rule} className="flex items-start gap-3">
            <span className={cn('mt-1.5 size-2 shrink-0 rounded-full', SEVERITY[d.severity].className)} aria-hidden />
            <p className="text-body"><span className="sr-only">{SEVERITY[d.severity].label}: </span>{d.message}</p>
          </li>
        ))}
      </ul>
    </Section>
  )
}

function NextDayCard({ next, today, onOpen }: { next: Dashboard['next']; today: string; onOpen: () => void }) {
  return (
    <Section
      id="manana"
      title={next.date === addDays(today, 1) ? 'Mañana toca' : 'Al día siguiente'}
      description={capitalize(fmtDay(next.date))}
      actions={
        <button type="button" onClick={onOpen} className="flex items-center gap-1 text-caption text-muted-foreground hover:text-foreground">
          Ver día <ArrowRight className="size-3" aria-hidden />
        </button>
      }
    >
      {next.sessions.length ? (
        <div className="space-y-4">{next.sessions.map((s) => <SessionRow key={s.id} s={s} compact />)}</div>
      ) : (
        <p className="text-body text-muted-foreground">Descanso.</p>
      )}
      <p className="tabular mt-4 border-t pt-3 text-caption text-subtle">
        {fmtNum(next.kcal_target)} kcal · {fmtNum(next.protein_target_g)} g de proteína
      </p>
    </Section>
  )
}

function AgendaCard({ data, onToggle }: { data: Dashboard; onToggle: (e: CalendarEvent) => void }) {
  const { today, upcoming } = data.agenda
  if (!today.length && !upcoming.length) return null
  async function toggle(e: CalendarEvent) {
    try { onToggle(await api.put<CalendarEvent>(`/events/${e.id}`, { ...e, done: !e.done })) }
    catch (err) { toast.error(err instanceof Error ? err.message : 'Error') }
  }
  return (
    <Section
      id="agenda"
      title="Agenda"
      actions={<Link to="/plan" className="flex items-center gap-1 text-caption text-muted-foreground hover:text-foreground">Calendario <ArrowRight className="size-3" aria-hidden /></Link>}
    >
      {today.length ? (
        <ul className="space-y-2">
          {today.map((e) => {
            const K = EVENT_KINDS[e.kind]
            return (
              <li key={e.id} className="flex items-center gap-3">
                <button type="button" onClick={() => toggle(e)} aria-label={`${e.title}: ${e.done ? 'marcar pendiente' : 'marcar hecho'}`} aria-pressed={e.done}
                  className={cn('flex size-5 shrink-0 items-center justify-center rounded-full border transition-colors', e.done ? 'border-good bg-good text-background' : 'border-input hover:border-foreground')}>
                  {e.done ? <Check className="size-3" strokeWidth={3} aria-hidden /> : null}
                </button>
                <span className={cn('min-w-0 flex-1 text-body', e.done && 'text-muted-foreground line-through')}>{e.title}</span>
                <span className="tabular shrink-0 font-mono text-caption text-muted-foreground">{e.time ?? ''}</span>
                <span className={cn('size-2 shrink-0 rounded-full', K.dot)} title={K.label} aria-hidden />
              </li>
            )
          })}
        </ul>
      ) : <p className="text-body text-muted-foreground">Nada apuntado para este día.</p>}
      {upcoming.length ? (
        <div className="mt-4 space-y-2 border-t pt-4">
          <p className="text-caption text-subtle">Próximas fechas</p>
          {upcoming.map((e) => {
            const left = daysUntil(e.day, data.date)
            return (
              <div key={e.id} className="flex items-center gap-2 text-body">
                <span className={cn('size-2 shrink-0 rounded-full', EVENT_KINDS[e.kind].dot)} aria-hidden />
                <span className="min-w-0 flex-1 truncate">{e.title}</span>
                <span className={cn('tabular shrink-0 text-caption', left <= 3 ? 'text-warn' : 'text-muted-foreground')}>{left === 1 ? 'mañana' : `en ${left} días`}</span>
              </div>
            )
          })}
        </div>
      ) : null}
    </Section>
  )
}

function WeightCard({ data, onSaved }: { data: Dashboard; onSaved: () => void }) {
  const wgt = data.weight
  const rate = wgt.rate_kg_week
  const rateTone = rate === null ? 'default' : rate > 0.75 ? 'warn' : rate >= 0.2 ? 'good' : 'default'
  const logged = wgt.points.find((p) => p.date === data.date)
  const last = wgt.points.at(-1)
  const [kg, setKg] = useState('')
  const [busy, setBusy] = useState(false)

  async function save(e: FormEvent) {
    e.preventDefault()
    const v = Number(kg.replace(',', '.'))
    if (!v || v < 30 || v > 300) { toast.error('Peso no válido'); return }
    setBusy(true)
    try {
      await api.post('/weights', { kg: v, day: data.date })
      setKg('')
      toast.success(`${fmtNum(v, 1)} kg apuntado`)
      onSaved()
    } catch (err) { toast.error(err instanceof Error ? err.message : 'Error') } finally { setBusy(false) }
  }

  return (
    <Section
      id="peso"
      title="Peso"
      actions={rate !== null ? <Badge variant={rateTone}>{rate >= 0 ? '−' : '+'}{fmtNum(Math.abs(rate), 2)} kg/sem</Badge> : null}
    >
      <div className="flex flex-wrap items-end justify-between gap-4">
        {wgt.points.length ? (
          <div className="flex items-baseline gap-2">
            <span className="tabular text-display font-semibold tracking-[-0.04em]">{fmtNum(wgt.current_avg7 ?? wgt.start_kg, 1)}</span>
            <span className="text-body text-muted-foreground">kg · media 7 días · meta {fmtNum(wgt.target_kg)}</span>
          </div>
        ) : <p className="text-body text-muted-foreground">Sin pesos todavía.</p>}
        <form onSubmit={save} className="flex items-center gap-2">
          <Input
            aria-label={data.date === data.today ? 'Peso de hoy (kg)' : 'Peso de ese día (kg)'}
            inputMode="decimal"
            value={kg}
            onChange={(e) => setKg(e.target.value)}
            placeholder={logged ? fmtNum(logged.kg, 1) : last ? fmtNum(last.kg, 1) : 'kg'}
            className="tabular h-9 w-24 text-right"
          />
          <Button type="submit" variant={logged ? 'secondary' : 'default'} disabled={busy || !kg.trim()}>{logged ? 'Cambiar' : 'Apuntar'}</Button>
        </form>
      </div>
      {logged ? <p className="tabular mt-2 text-caption text-muted-foreground"><Check className="mr-1 inline size-3 text-good" aria-hidden />{fmtNum(logged.kg, 1)} kg {data.date === data.today ? 'hoy' : 'ese día'}</p> : null}
      {wgt.points.length > 1 ? <div className="mt-3"><Sparkline data={wgt} /></div> : null}
    </Section>
  )
}

function GoalsCard({ goals }: { goals: Dashboard['goals'] }) {
  if (!goals.main.length && !goals.long.length) return null
  return (
    <Section
      id="objetivos"
      title="Objetivos"
      actions={<Link to="/objetivos" className="text-caption text-muted-foreground hover:text-foreground">Editar</Link>}
    >
      <div className="space-y-4">
        {goals.main.slice(0, 3).map((g, i) => <GoalLine key={g.id} g={g} n={i + 1} />)}
      </div>
      {goals.long.length ? (
        <div className="mt-4 border-t pt-4">
          <p className="mb-2 text-caption text-subtle">Largo plazo</p>
          <ul className="space-y-1.5">
            {goals.long.map((g) => (
              <li key={g.id} className="flex items-baseline justify-between gap-3 text-body text-muted-foreground">
                <span>{g.title}</span>
                {g.deadline ? <span className="tabular shrink-0 text-caption text-subtle">{g.deadline.slice(0, 4)}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Section>
  )
}

function GoalLine({ g, n }: { g: Goal; n: number }) {
  const p = goalProgress(g)
  const left = g.deadline ? daysUntil(g.deadline) : null
  return (
    <div className="space-y-1.5">
      <div className="flex items-start gap-3">
        <span className="tabular mt-0.5 font-mono text-caption text-subtle">{n}</span>
        <div className="min-w-0 flex-1">
          <p className="text-body font-medium">{g.title}</p>
          <p className="text-caption text-muted-foreground">
            {left !== null ? (left >= 0 ? `${left} días` : 'Fecha pasada') : 'Sin fecha'}
            {p !== null ? ` · ${fmtNum(g.metric_current, 1)} ${g.metric_unit ?? ''} (${Math.round(p)} %)` : ''}
          </p>
        </div>
      </div>
      {p !== null ? <Progress value={p} className="ml-6 w-[calc(100%-1.5rem)]" label={`${g.title}: ${Math.round(p)} %`} /> : null}
    </div>
  )
}

function TodaySkeleton() {
  return (
    <div aria-busy="true" aria-label="Cargando el día" className="space-y-6">
      <div className="space-y-2 py-6"><Skeleton className="h-3 w-16" /><Skeleton className="h-9 w-72" /><Skeleton className="h-4 w-56" /></div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <div className="min-w-0 space-y-6 lg:col-span-3"><Skeleton className="h-64" /><Skeleton className="h-96" /></div>
        <div className="min-w-0 space-y-6 lg:col-span-2"><Skeleton className="h-48" /><Skeleton className="h-40" /></div>
      </div>
    </div>
  )
}

/** El foco del día (si hay uno): cuenta atrás, bloque y marcarlo. */
function TodayFocus({ day }: { day: string }) {
  const { data, reload } = useApi<FocusToday | null>(`/focus/today?day=${day}`)
  if (!data || (!data.active && !data.countdown)) return null
  return <FocusTodayCard data={data} onChange={reload} />
}
