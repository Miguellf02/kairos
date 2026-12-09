import { useState } from 'react'
import { ChevronLeft, ChevronRight, Loader2, Plus, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type { CalendarDay, CalendarSession, Goal, PlanDay, PlannedSession, Training } from '@/lib/types'
import { addDays, addMonths, capitalize, daysUntil, fmtDay, fmtNum, monthGrid, monthStartISO, todayISO, weekStartISO } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { SessionCard } from '@/components/Sessions'
import { DayDialog, EventDialog, GoalDialog, Legend, MonthView, SessionDialog, WeekView, newEventDraft, newSessionDraft, sessionDraftFrom, type EventDraft, type ItemRef, type SessionDraft } from '@/components/Calendar'
import { EmptyState, ErrorState, PageHeader, Section, Stat } from '@/components/ui/page'
import { Pulse } from '@/components/art/Pulse'
import { seedFrom } from '@/art/random'
import { cn } from '@/lib/utils'

type View = 'semana' | 'mes' | 'dias'
const VIEW_KEY = 'plan.view.v23'

function initialView(): View {
  const v = localStorage.getItem(VIEW_KEY)
  // Por defecto, la lista de días (como Runna): lo de hoy arriba y cada sesión con su check.
  return v === 'mes' || v === 'semana' ? v : 'dias'
}

export default function PlanPage() {
  const [view, setView] = useState<View>(initialView)
  const [busy, setBusy] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)

  function changeView(v: string) {
    setView(v as View)
    localStorage.setItem(VIEW_KEY, v)
  }

  async function regenerate() {
    setBusy(true)
    try {
      const r = await api.post<{ source: string; violations: string[] }>('/plan/regenerate', { days: 7 })
      toast.success(r.violations.length ? `Plan recalculado. Ajustes: ${r.violations.length}` : 'Plan recalculado')
      setReloadKey((k) => k + 1)
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setBusy(false) }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Plan"
        title="Entreno y calendario"
        subtitle={view === 'dias' ? undefined : 'Arrastra una sesión para moverla.'}
        actions={
          <Button variant="secondary" onClick={regenerate} disabled={busy} title="Recalcula los próximos 7 días con el motor. Los días editados a mano se respetan.">
            {busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}<span className="hidden sm:inline">Recalcular 7 días</span>
          </Button>
        }
      />
      <Tabs value={view} onValueChange={changeView}>
        <TabsList className="mb-4 w-full sm:w-auto">
          <TabsTrigger value="dias" aria-controls={undefined}>Lista</TabsTrigger>
          <TabsTrigger value="semana" aria-controls={undefined}>Semana</TabsTrigger>
          <TabsTrigger value="mes" aria-controls={undefined}>Mes</TabsTrigger>
        </TabsList>
      </Tabs>
      {view === 'dias' ? <DaysList reloadKey={reloadKey} /> : <CalendarView mode={view} reloadKey={reloadKey} />}
      <div className="mt-8"><TrainingPanel reloadKey={reloadKey} /></div>
    </div>
  )
}

// ----------------------------------------------------------------------------- calendario

function CalendarView({ mode, reloadKey }: { mode: 'semana' | 'mes'; reloadKey: number }) {
  const today = todayISO()
  const [anchor, setAnchor] = useState(today)
  const [draft, setDraft] = useState<EventDraft | null>(null)
  const [session, setSession] = useState<{ draft: SessionDraft; original: SessionDraft | null } | null>(null)
  const [goalId, setGoalId] = useState<number | null>(null)
  const [picked, setPicked] = useState<CalendarDay | null>(null)

  const range = mode === 'semana' ? { start: weekStartISO(anchor), end: addDays(weekStartISO(anchor), 6) } : monthGrid(anchor)
  const { data, reload, loading } = useApi<{ days: CalendarDay[] }>(`/calendar?start=${range.start}&end=${range.end}`, [reloadKey])

  const move = (n: number) => setAnchor(mode === 'semana' ? addDays(anchor, 7 * n) : addMonths(anchor, n))
  const title = mode === 'semana'
    ? `${fmtDay(range.start, { day: 'numeric', month: 'short' })} – ${fmtDay(range.end, { day: 'numeric', month: 'short', year: 'numeric' })}`
    : capitalize(fmtDay(monthStartISO(anchor), { month: 'long', year: 'numeric' }))
  const isCurrent = mode === 'semana' ? weekStartISO(anchor) === weekStartISO(today) : monthStartISO(anchor) === monthStartISO(today)

  const add = (d: string) => setDraft(newEventDraft(d))
  const addSession = (d: string) => { const s = newSessionDraft(d); setSession({ draft: s, original: null }) }

  async function open(r: ItemRef) {
    if (r.type === 'event') return setDraft({ ...r.event })
    if (r.type === 'goal') return setGoalId(r.goal.id)
    let s: CalendarSession | PlannedSession = r.session
    if (r.session.preview || r.session.id === null) {
      // Entreno previsto: se guarda el plan de ese día para poder editarlo.
      try {
        const saved = await api.post<PlannedSession[]>('/plan/ensure', { day: r.date })
        const match = saved.find((x) => x.title === r.session.title && x.time === r.session.time) ?? saved[r.index]
        if (!match) { toast.error('Ese entreno ya no está en el plan'); reload(); return }
        s = match
        reload()
      } catch (e) { toast.error(e instanceof Error ? e.message : 'Error'); return }
    }
    const d = sessionDraftFrom(s, r.date)
    setSession({ draft: d, original: d })
  }

  async function moveTo(r: ItemRef, date: string) {
    const from = r.type === 'event' ? r.event.day : r.date
    if (from === date) return
    try {
      if (r.type === 'event') {
        const e = r.event
        const span = e.end_day ? daysUntil(e.end_day, e.day) : 0
        await api.put(`/events/${e.id}`, { ...e, day: date, end_day: span ? addDays(date, span) : null })
      } else if (r.type === 'session') {
        await api.patch(`/plan/sessions/${r.session.id}`, { day: date })
      } else {
        const goal = (await api.get<Goal[]>('/goals')).find((g) => g.id === r.goal.id)
        if (!goal) throw new Error('Objetivo no encontrado')
        await api.put(`/goals/${goal.id}`, { ...goal, deadline: date })
      }
      toast.success(`Movido al ${fmtDay(date, { weekday: 'long', day: 'numeric', month: 'short' })}`)
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') }
    reload()
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon" aria-label="Anterior" onClick={() => move(-1)}><ChevronLeft /></Button>
          <Button variant="ghost" size="icon" aria-label="Siguiente" onClick={() => move(1)}><ChevronRight /></Button>
          <h2 className="ml-1 text-sm font-medium sm:text-base">{title}</h2>
          {!isCurrent ? <Button variant="outline" size="sm" className="ml-2" onClick={() => setAnchor(today)}>Hoy</Button> : null}
        </div>
        <Button size="sm" onClick={() => add(mode === 'semana' && !isCurrent ? range.start : today)}><Plus />Añadir</Button>
      </div>

      {loading && !data ? (
        <Skeleton className="h-96 w-full" />
      ) : data ? (
        mode === 'semana'
          ? <WeekView days={data.days} today={today} onAdd={add} onOpen={open} onMove={moveTo} />
          : <MonthView days={data.days} month={monthStartISO(anchor)} today={today} onPick={setPicked} onOpen={open} onMove={moveTo} />
      ) : null}

      <Legend />

      <DayDialog day={picked} onClose={() => setPicked(null)} onAdd={add} onOpen={open} />
      <EventDialog draft={draft} onChange={setDraft} onClose={() => setDraft(null)} onSaved={reload} onSwitch={(d) => { setDraft(null); addSession(d) }} />
      <SessionDialog
        draft={session?.draft ?? null}
        original={session?.original ?? null}
        onChange={(d) => setSession((s) => (s ? { ...s, draft: d } : s))}
        onClose={() => setSession(null)}
        onSaved={reload}
        onSwitch={(d) => { setSession(null); add(d) }}
      />
      <GoalDialog goalId={goalId} onClose={() => setGoalId(null)} onSaved={reload} />
    </div>
  )
}

// ----------------------------------------------------------------------------- lista por días

function DaysList({ reloadKey }: { reloadKey: number }) {
  const [days, setDays] = useState(7)
  const { data, setData } = useApi<{ days: PlanDay[] }>(`/plan?days=${days}`, [days, reloadKey])
  const today = todayISO()

  const setSession = (x: PlannedSession) => {
    if (!data) return
    setData({ days: data.days.map((d) => ({ ...d, sessions: d.sessions.map((s) => (s.id === x.id ? x : s)) })) })
  }

  return (
    <div>
      <div className="space-y-3">
        {data?.days.map((d) => (
          <section key={d.date} aria-label={fmtDay(d.date)} className={cn('rounded-lg border bg-card p-4 sm:p-5', d.date === today && 'border-input')}>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-medium">{capitalize(fmtDay(d.date, { weekday: 'long', day: 'numeric', month: 'short' }))}</h2>
                {d.date === today ? <Badge variant="accent">Hoy</Badge> : null}
                {d.source === 'manual' ? <Badge>Editado a mano</Badge> : null}
              </div>
              <span className="tabular text-xs text-muted-foreground">{fmtNum(d.kcal_target)} kcal · {fmtNum(d.protein_target_g)} g prot</span>
            </div>
            {d.focus ? <p className="mt-1 text-xs text-subtle">{d.focus}</p> : null}
            <div className="mt-3 space-y-2.5">
              {d.sessions.length ? d.sessions.map((s) => (
                <SessionCard key={s.id} s={s} onChange={setSession} readOnly={d.date > today} missed={d.date < today} />
              )) : <p className="text-body text-muted-foreground">Descanso.</p>}
            </div>
          </section>
        ))}
      </div>
      <div className="mt-6 flex justify-center">
        {days < 28 ? <Button variant="ghost" onClick={() => setDays(days + 7)}>Ver una semana más</Button> : null}
      </div>
    </div>
  )
}

// ----------------------------------------------------------------------------- ritmos y semana

const ZONES: { key: keyof Training['paces']; label: string; hint: string }[] = [
  { key: 'easy', label: 'Suave', hint: 'Rodajes' },
  { key: 'marathon', label: 'Maratón', hint: 'Carrera' },
  { key: 'threshold', label: 'Umbral', hint: 'Tempo' },
  { key: 'interval', label: 'Series', hint: 'Intervalos' },
]

function TrainingPanel({ reloadKey }: { reloadKey: number }) {
  const { data, error, reload } = useApi<Training>('/training', [reloadKey])
  if (error) return <ErrorState message={error} onRetry={reload} className="mb-6" />
  if (!data) return <Skeleton className="mb-8 h-[33rem] w-full lg:h-[13.5rem]" />
  const { paces, reference, week, changes } = data
  return (
    <div className="mb-8 grid grid-cols-1 gap-6 lg:grid-cols-5">
      <Section
        className="lg:col-span-3"
        title="Ritmos"
        description={reference
          ? `VDOT ${fmtNum(paces.vdot, 1)} · desde ${String(reference.distance_km).replace('.', ',')} km en ${reference.time} (${fmtDay(reference.date, { day: 'numeric', month: 'short', year: 'numeric' })})`
          : `VDOT ${fmtNum(paces.vdot, 1)} · sin marca de referencia`}
      >
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {ZONES.map((z) => (
            <Stat key={z.key} label={z.label} value={<span className="font-mono text-body font-medium">{paces[z.key]}</span>} hint={z.hint} />
          ))}
        </div>
        <p className="mt-4 border-t pt-3 text-caption text-subtle">
          Predicción: media {paces.predicted_half} · maratón {paces.predicted_marathon}
        </p>
      </Section>
      <Section
        className="lg:col-span-2"
        title={week?.number ? `Semana ${week.number}${data.program === 'custom' ? ' de maratón' : ''}` : 'Esta semana'}
        description={week ? `${capitalize(week.phase)}${week.cutback ? ' · semana de descarga' : ''}` : undefined}
      >
        {week ? (
          <>
            <div className="grid grid-cols-2 gap-4">
              <Stat label="Volumen" value={fmtNum(week.volume_km, 1)} unit="km" />
              <Stat label="Tirada larga" value={fmtNum(week.long_km, 1)} unit="km" />
            </div>
            <Pulse seed={seedFrom(week.monday)} className="mt-3 h-10 w-full text-subtle" />
            {week.notes.length ? <ul className="mt-2 space-y-1 text-caption text-muted-foreground">{week.notes.map((n) => <li key={n}>{n}</li>)}</ul> : null}
          </>
        ) : <EmptyState title="Sin plan para esta semana" />}
      </Section>
      {changes.length ? (
        <Section className="lg:col-span-5" title="Cambios automáticos" description="Últimas dos semanas">
          <ul className="divide-y">
            {changes.map((c, i) => (
              <li key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 text-body">
                <span className="tabular font-mono text-caption text-muted-foreground">{fmtDay(c.day, { day: 'numeric', month: 'short' })}</span>
                <span className="font-medium">{c.title}</span>
                <span className="text-muted-foreground">
                  {c.to_day ? `→ ${fmtDay(c.to_day, { weekday: 'short', day: 'numeric' })}${c.to_time ? ` ${c.to_time}` : ''}` : 'quitada'}
                </span>
                <span className="basis-full text-caption text-subtle sm:basis-auto">{c.reason}</span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}
    </div>
  )
}
