import { useEffect, useState, type DragEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Bell, CalendarDays, Dumbbell, FileText, Flag, GraduationCap, Loader2, Plus, Trash2, Trophy, type LucideIcon } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { CalendarDay, CalendarEvent, CalendarSession, EventKind, Goal, PlannedSession, SessionKind } from '@/lib/types'
import { capitalize, fmtDay, parseISO } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Field, Input, Label, Textarea } from '@/components/ui/input'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Switch } from '@/components/ui/switch'
import { KindIcon } from '@/components/Sessions'
import { cn } from '@/lib/utils'

export const EVENT_KINDS: Record<EventKind, { label: string; icon: LucideIcon; tone: string; dot: string }> = {
  reminder: { label: 'Recordatorio', icon: Bell, tone: 'border-border bg-muted text-foreground', dot: 'bg-muted-foreground' },
  exam: { label: 'Examen', icon: GraduationCap, tone: 'border-bad/30 bg-bad/10 text-bad', dot: 'bg-bad' },
  deadline: { label: 'Entrega', icon: FileText, tone: 'border-warn/30 bg-warn/10 text-warn', dot: 'bg-warn' },
  event: { label: 'Evento', icon: CalendarDays, tone: 'border-event/30 bg-event/10 text-event', dot: 'bg-event' },
}

const SESSION_TONE = 'border-input bg-muted text-foreground'

/** A qué apunta cada elemento del calendario (para abrirlo o moverlo). */
export type ItemRef =
  | { type: 'event'; event: CalendarEvent }
  | { type: 'session'; session: CalendarSession; date: string; index: number }
  | { type: 'goal'; goal: { id: number; title: string }; date: string }

interface Item {
  id: string
  time: string | null
  title: string
  sub: string
  tone: string
  dot: string
  icon: ReactNode
  muted?: boolean
  strike?: boolean
  ref?: ItemRef
  draggable?: boolean
}

/** Todo lo de un día, en orden: fechas clave y cosas de todo el día primero, luego por hora. */
export function dayItems(d: CalendarDay): Item[] {
  const allDay: Item[] = []
  const timed: Item[] = []
  if (d.key) allDay.push({ id: 'key', time: null, title: d.key, sub: 'Fecha clave', tone: 'border-accent/40 bg-accent/15 font-medium text-accent', dot: 'bg-accent', icon: <Trophy /> })
  for (const g of d.goals) {
    allDay.push({ id: `g${g.id}`, time: null, title: g.title, sub: 'Fecha límite de objetivo', tone: 'border-goal/30 bg-goal/10 text-goal', dot: 'bg-goal', icon: <Flag />, ref: { type: 'goal', goal: g, date: d.date }, draggable: true })
  }
  for (const e of d.events) {
    const k = EVENT_KINDS[e.kind]
    const Icon = k.icon
    const multi = e.end_day ? ` · hasta ${fmtDay(e.end_day, { day: 'numeric', month: 'short' })}` : ''
    const it: Item = { id: `e${e.id}`, time: e.time, title: e.title, sub: k.label + multi + (e.done ? ' · hecho' : ''), tone: k.tone, dot: k.dot, icon: <Icon />, muted: e.done, strike: e.done, ref: { type: 'event', event: e }, draggable: true }
    ;(e.time ? timed : allDay).push(it)
  }
  d.sessions.forEach((s, i) => {
    timed.push({
      id: `s${s.id ?? `p${i}`}`,
      time: s.time,
      title: s.title,
      sub: `${s.duration_min}'${s.distance_km ? ` · ${s.distance_km} km` : ''}${s.status === 'done' ? ' · hecho' : s.status === 'skipped' ? ' · saltado' : s.preview ? ' · previsto' : ''}`,
      tone: cn(SESSION_TONE, s.preview && 'border-dashed bg-transparent'),
      dot: 'bg-foreground',
      icon: <KindIcon kind={s.kind} />,
      muted: s.status === 'skipped' || s.preview,
      strike: s.status === 'skipped',
      ref: { type: 'session', session: s, date: d.date, index: i },
      draggable: !s.preview && s.id !== null,
    })
  })
  timed.sort((a, b) => (a.time ?? '').localeCompare(b.time ?? ''))
  return [...allDay, ...timed]
}

// ----------------------------------------------------------------------------- arrastrar y soltar

let dragging: ItemRef | null = null // HTML5 DnD: el dato viaja aquí, no en dataTransfer

function useDropTarget(date: string, onMove?: (ref: ItemRef, date: string) => void) {
  const [over, setOver] = useState(false)
  return {
    over,
    props: onMove ? {
      onDragOver: (e: DragEvent) => { if (dragging) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setOver(true) } },
      onDragLeave: () => setOver(false),
      onDrop: (e: DragEvent) => { e.preventDefault(); setOver(false); const r = dragging; dragging = null; if (r) onMove(r, date) },
    } : {},
  }
}

function Chip({ it, size = 'md', onOpen }: { it: Item; size?: 'sm' | 'md'; onOpen?: (r: ItemRef) => void }) {
  const clickable = !!(it.ref && onOpen)
  const cls = cn(
    'flex w-full min-w-0 items-start gap-1.5 rounded-md border text-left [&_svg]:shrink-0',
    size === 'sm' ? 'px-1.5 py-0.5 text-[11px] leading-tight [&_svg]:mt-px [&_svg]:size-3' : 'px-2 py-1.5 text-xs [&_svg]:mt-0.5 [&_svg]:size-3.5',
    it.tone,
    it.muted && 'opacity-55',
    clickable && 'cursor-pointer transition-opacity hover:opacity-80',
    it.draggable && 'active:cursor-grabbing',
  )
  const body = (
    <>
      {it.icon}
      <span className="min-w-0 flex-1">
        {size === 'sm' ? (
          <span className={cn('block truncate', it.strike && 'line-through')}>
            {it.time ? <span className="tabular mr-1 font-mono opacity-80">{it.time}</span> : null}
            {it.title}
          </span>
        ) : (
          <>
            <span className={cn('block font-medium', it.strike && 'line-through')}>{it.title}</span>
            <span className="mt-0.5 block text-[11px] opacity-70">
              {it.time ? <span className="tabular font-mono">{it.time} · </span> : null}{it.sub}
            </span>
          </>
        )}
      </span>
    </>
  )
  if (!clickable) return <div className={cls} title={`${it.title} · ${it.sub}`}>{body}</div>
  return (
    <button
      type="button"
      className={cls}
      title={`${it.title} · ${it.sub}${it.draggable ? ' · arrastra para cambiar de día' : ''}`}
      draggable={it.draggable}
      data-kind={it.ref?.type}
      onDragStart={(e) => { dragging = it.ref!; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', it.id) }}
      onDragEnd={() => { dragging = null }}
      onClick={(ev) => { ev.stopPropagation(); onOpen!(it.ref!) }}
    >
      {body}
    </button>
  )
}

function DayNumber({ date, today, className }: { date: string; today: string; className?: string }) {
  return (
    <span className={cn('tabular inline-flex size-6 items-center justify-center rounded-full text-xs font-semibold', date === today && 'bg-accent text-accent-foreground', className)}>
      {Number(date.slice(8))}
    </span>
  )
}

interface ViewProps {
  days: CalendarDay[]
  today: string
  onOpen: (r: ItemRef) => void
  onMove: (r: ItemRef, date: string) => void
}

// ----------------------------------------------------------------------------- semana

export function WeekView({ days, today, onAdd, onOpen, onMove }: ViewProps & { onAdd: (d: string) => void }) {
  return (
    <div className="grid grid-cols-1 gap-2 md:grid-cols-7">
      {days.map((d) => <WeekDay key={d.date} d={d} today={today} onAdd={onAdd} onOpen={onOpen} onMove={onMove} />)}
    </div>
  )
}

function WeekDay({ d, today, onAdd, onOpen, onMove }: { d: CalendarDay; today: string; onAdd: (d: string) => void; onOpen: (r: ItemRef) => void; onMove: (r: ItemRef, date: string) => void }) {
  const items = dayItems(d)
  const drop = useDropTarget(d.date, onMove)
  return (
    <div {...drop.props} role="group" aria-label={fmtDay(d.date)} data-date={d.date} className={cn('group flex flex-col rounded-lg border bg-card p-2 transition-colors md:min-h-72', d.date === today && 'border-accent/60', drop.over && 'border-accent bg-accent/5')}>
      <div className="mb-2 flex items-center justify-between">
        <div className="flex items-center gap-1">
          <span className="font-mono text-caption uppercase text-subtle">{fmtDay(d.date, { weekday: 'short' }).replace('.', '')}</span>
          <DayNumber date={d.date} today={today} />
        </div>
        <Button variant="ghost" size="icon" className="size-7 md:opacity-0 md:group-hover:opacity-100" aria-label={`Añadir el ${fmtDay(d.date, { weekday: 'long', day: 'numeric' })}`} onClick={() => onAdd(d.date)}><Plus /></Button>
      </div>
      <div className="space-y-1">
        {items.length ? items.map((it) => <Chip key={it.id} it={it} onOpen={onOpen} />) : <p className="px-1 text-xs text-subtle">Libre</p>}
      </div>
    </div>
  )
}

// ----------------------------------------------------------------------------- mes

const WEEKDAYS = ['L', 'M', 'X', 'J', 'V', 'S', 'D']

export function MonthView({ days, month, today, onPick, onOpen, onMove }: ViewProps & { month: string; onPick: (d: CalendarDay) => void }) {
  return (
    <div className="overflow-hidden rounded-lg border bg-card">
      <div className="grid grid-cols-7 border-b">
        {WEEKDAYS.map((w) => <div key={w} className="py-2 text-center text-caption font-medium text-subtle">{w}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {days.map((d, i) => (
          <MonthCell key={d.date} d={d} i={i} last={i >= days.length - 7} inMonth={d.date.slice(0, 7) === month.slice(0, 7)} today={today} onPick={onPick} onOpen={onOpen} onMove={onMove} />
        ))}
      </div>
    </div>
  )
}

function MonthCell({ d, i, last, inMonth, today, onPick, onOpen, onMove }: { d: CalendarDay; i: number; last: boolean; inMonth: boolean; today: string; onPick: (d: CalendarDay) => void; onOpen: (r: ItemRef) => void; onMove: (r: ItemRef, date: string) => void }) {
  const items = dayItems(d)
  const more = items.length - 3
  const drop = useDropTarget(d.date, onMove)
  return (
    <div
      {...drop.props}
      role="button"
      tabIndex={0}
      onClick={() => onPick(d)}
      onKeyDown={(e) => { if (e.key === 'Enter') onPick(d) }}
      className={cn(
        'flex min-h-16 min-w-0 cursor-pointer flex-col gap-1 border-b border-r p-1 transition-colors hover:bg-muted/40 sm:min-h-28',
        i % 7 === 6 && 'border-r-0',
        last && 'border-b-0',
        !inMonth && 'bg-background/60 [&>*]:opacity-45',
        drop.over && 'bg-accent/10 ring-1 ring-inset ring-accent',
      )}
    >
      <DayNumber date={d.date} today={today} className="self-center sm:self-start" />
      <div className="hidden min-w-0 flex-col gap-0.5 sm:flex">
        {items.slice(0, 3).map((it) => <Chip key={it.id} it={it} size="sm" onOpen={onOpen} />)}
        {more > 0 ? <span className="px-1 text-caption text-subtle">+{more} más</span> : null}
      </div>
      <div className="flex flex-wrap justify-center gap-0.5 sm:hidden">
        {items.slice(0, 6).map((it) => <span key={it.id} className={cn('size-1.5 rounded-full', it.dot, it.muted && 'opacity-50')} />)}
      </div>
    </div>
  )
}

export function Legend() {
  const entries: [string, string][] = [
    ['Entreno', 'bg-foreground'],
    ...Object.values(EVENT_KINDS).map((k) => [k.label, k.dot] as [string, string]),
    ['Objetivo', 'bg-goal rounded-[2px]'],
  ]
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-x-4 gap-y-1.5 text-caption text-muted-foreground">
        {entries.map(([label, dot]) => <span key={label} className="flex items-center gap-1.5"><span className={cn('size-2 rounded-full', dot)} />{label}</span>)}
        <span className="flex items-center gap-1.5"><span className="size-2 rounded-full border border-dashed border-foreground" />Entreno previsto (aún sin plan)</span>
      </div>
      <p className="hidden text-caption text-subtle md:block">Toca cualquier cosa para editarla. Arrástrala a otro día para moverla.</p>
    </div>
  )
}

// ----------------------------------------------------------------------------- diálogo del día

export function DayDialog({ day, onClose, onAdd, onOpen }: { day: CalendarDay | null; onClose: () => void; onAdd: (d: string) => void; onOpen: (r: ItemRef) => void }) {
  const items = day ? dayItems(day) : []
  return (
    <Dialog open={!!day} onOpenChange={(o) => !o && onClose()}>
      {day ? (
        <DialogContent title={capitalize(fmtDay(day.date))} description={day.phase}>
          <div className="space-y-1.5">
            {items.length ? items.map((it) => <Chip key={it.id} it={it} onOpen={(r) => { onClose(); onOpen(r) }} />) : <p className="text-sm text-muted-foreground">Nada apuntado.</p>}
          </div>
          <Button className="mt-4 w-full" onClick={() => { onClose(); onAdd(day.date) }}><Plus />Añadir</Button>
        </DialogContent>
      ) : null}
    </Dialog>
  )
}

/** "Agenda | Entreno" arriba del diálogo de añadir. */
function AddSwitch({ value, onSwitch }: { value: 'agenda' | 'entreno'; onSwitch: () => void }) {
  return (
    <div className="mb-4 grid grid-cols-2 gap-1 rounded-lg border p-1">
      {(['agenda', 'entreno'] as const).map((v) => (
        <button key={v} type="button" onClick={() => v !== value && onSwitch()}
          className={cn('flex items-center justify-center gap-1.5 rounded-md py-1.5 text-sm [&_svg]:size-4', v === value ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground')}>
          {v === 'agenda' ? <><CalendarDays />Agenda</> : <><Dumbbell />Entreno</>}
        </button>
      ))}
    </div>
  )
}

// ----------------------------------------------------------------------------- eventos

export type EventDraft = Omit<CalendarEvent, 'id' | 'created_at'> & { id?: number }

export function newEventDraft(day: string): EventDraft {
  return { title: '', kind: 'reminder', day, end_day: null, time: null, notes: '', done: false }
}

export function EventDialog({ draft, onChange, onClose, onSaved, onSwitch }: { draft: EventDraft | null; onChange: (d: EventDraft) => void; onClose: () => void; onSaved: () => void; onSwitch?: (day: string) => void }) {
  const [busy, setBusy] = useState(false)

  async function save() {
    if (!draft) return
    setBusy(true)
    try {
      const body = { ...draft, title: draft.title.trim(), end_day: draft.end_day && draft.end_day > draft.day ? draft.end_day : null }
      if (draft.id) await api.put(`/events/${draft.id}`, body)
      else await api.post('/events', body)
      toast.success(draft.id ? 'Guardado' : 'Añadido al calendario')
      onClose()
      onSaved()
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setBusy(false) }
  }

  async function remove() {
    if (!draft?.id || !confirm(`¿Borrar "${draft.title}"?`)) return
    await api.del(`/events/${draft.id}`)
    toast.success('Borrado')
    onClose()
    onSaved()
  }

  return (
    <Dialog open={!!draft} onOpenChange={(o) => !o && onClose()}>
      {draft ? (
        <DialogContent title={draft.id ? 'Editar' : 'Añadir al calendario'}>
          {!draft.id && onSwitch ? <AddSwitch value="agenda" onSwitch={() => onSwitch(draft.day)} /> : null}
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void save() }}>
            <Field label="Qué"><Input autoFocus value={draft.title} onChange={(e) => onChange({ ...draft, title: e.target.value })} placeholder="Examen, entrega, cita médica…" /></Field>
            <div role="group" aria-labelledby="event-kind-label" className="space-y-1.5">
              <Label id="event-kind-label">Tipo</Label>
              <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                {(Object.keys(EVENT_KINDS) as EventKind[]).map((k) => {
                  const K = EVENT_KINDS[k]
                  const Icon = K.icon
                  return (
                    <button key={k} type="button" aria-pressed={draft.kind === k} onClick={() => onChange({ ...draft, kind: k })}
                      className={cn('flex items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-xs transition-colors [&_svg]:size-3.5', draft.kind === k ? K.tone : 'text-muted-foreground hover:bg-muted')}>
                      <Icon />{K.label}
                    </button>
                  )
                })}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Fecha"><Input type="date" required value={draft.day} onChange={(e) => onChange({ ...draft, day: e.target.value })} /></Field>
              <Field label="Hora (vacío = todo el día)"><Input type="time" value={draft.time ?? ''} onChange={(e) => onChange({ ...draft, time: e.target.value || null })} /></Field>
            </div>
            <details className="rounded-md border px-3 py-2" open={!!draft.end_day}>
              <summary className="cursor-pointer text-xs text-muted-foreground">Varios días (opcional)</summary>
              <div className="mt-3 space-y-1.5 pb-1">
                <Label htmlFor="event-end-day">Hasta</Label>
                <Input id="event-end-day" type="date" min={draft.day} value={draft.end_day ?? ''} onChange={(e) => onChange({ ...draft, end_day: e.target.value || null })} />
              </div>
            </details>
            <Field label="Notas"><Textarea value={draft.notes} onChange={(e) => onChange({ ...draft, notes: e.target.value })} /></Field>
            {draft.id ? (
              <label className="flex items-center justify-between text-sm">
                <span>Hecho</span>
                <Switch checked={draft.done} onCheckedChange={(v) => onChange({ ...draft, done: v })} />
              </label>
            ) : null}
            {(draft.kind === 'exam' || draft.kind === 'deadline') ? (
              <p className="text-xs text-subtle">Los exámenes y entregas pasan a ser el foco del día en el plan los 10 días anteriores y salen en el email de la mañana.</p>
            ) : null}
            <div className="flex gap-2">
              {draft.id ? <Button type="button" variant="ghost" size="icon" aria-label="Borrar" onClick={remove}><Trash2 /></Button> : null}
              <Button type="submit" className="flex-1" disabled={busy || !draft.title.trim() || !draft.day}>
                {busy ? <Loader2 className="animate-spin" /> : null}Guardar
              </Button>
            </div>
          </form>
        </DialogContent>
      ) : null}
    </Dialog>
  )
}

// ----------------------------------------------------------------------------- entrenos

type EditableKind = Extract<SessionKind, 'run' | 'long_run' | 'strength' | 'mma'>
const SESSION_KINDS: { kind: EditableKind; label: string }[] = [
  { kind: 'strength', label: 'Fuerza' },
  { kind: 'run', label: 'Carrera' },
  { kind: 'long_run', label: 'Tirada larga' },
  { kind: 'mma', label: 'MMA' },
]
const STRENGTH_PRESETS = ['Push: pecho, hombro y tríceps', 'Pull: espalda y bíceps', 'Legs: pierna + core']

export interface SessionDraft {
  id?: number
  day: string
  time: string
  kind: EditableKind
  title: string
  description: string
  duration_min: number
  distance_km: number | null
  status: PlannedSession['status']
}

export function newSessionDraft(day: string): SessionDraft {
  const weekend = parseISO(day).getUTCDay() % 6 === 0
  return { day, time: weekend ? '09:30' : '07:00', kind: 'strength', title: STRENGTH_PRESETS[0], description: '', duration_min: 45, distance_km: null, status: 'planned' }
}

export function sessionDraftFrom(s: CalendarSession | PlannedSession, day: string): SessionDraft {
  const kind: EditableKind = s.kind === 'run' || s.kind === 'long_run' || s.kind === 'mma' ? s.kind : 'strength'
  return { id: s.id ?? undefined, day, time: s.time, kind, title: s.title, description: s.description ?? '', duration_min: s.duration_min, distance_km: s.distance_km, status: s.status }
}

export function SessionDialog({ draft, original, onChange, onClose, onSaved, onSwitch }: { draft: SessionDraft | null; original: SessionDraft | null; onChange: (d: SessionDraft) => void; onClose: () => void; onSaved: () => void; onSwitch?: (day: string) => void }) {
  const [busy, setBusy] = useState(false)
  const isRun = draft?.kind === 'run' || draft?.kind === 'long_run'

  async function save() {
    if (!draft) return
    setBusy(true)
    try {
      const body = { ...draft, title: draft.title.trim(), distance_km: isRun ? draft.distance_km : null }
      if (draft.id && original) {
        // Solo lo que ha cambiado: marcar hecho/saltado no convierte el día en "manual".
        const changed = Object.fromEntries(Object.entries(body).filter(([k, v]) => k !== 'id' && v !== original[k as keyof SessionDraft]))
        if (Object.keys(changed).length) await api.patch(`/plan/sessions/${draft.id}`, changed)
      } else {
        const { status: _status, id: _id, ...create } = body
        await api.post('/plan/sessions', create)
      }
      toast.success(draft.id ? 'Entreno actualizado' : 'Entreno añadido')
      onClose()
      onSaved()
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setBusy(false) }
  }

  async function remove() {
    if (!draft?.id || !confirm(`¿Quitar "${draft.title}" del plan?`)) return
    await api.del(`/plan/sessions/${draft.id}`)
    toast.success('Entreno quitado')
    onClose()
    onSaved()
  }

  return (
    <Dialog open={!!draft} onOpenChange={(o) => !o && onClose()}>
      {draft ? (
        <DialogContent title={draft.id ? 'Editar entreno' : 'Añadir entreno'}>
          {!draft.id && onSwitch ? <AddSwitch value="entreno" onSwitch={() => onSwitch(draft.day)} /> : null}
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); void save() }}>
            <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
              {SESSION_KINDS.map(({ kind, label }) => (
                <button key={kind} type="button" aria-pressed={draft.kind === kind}
                  onClick={() => onChange({ ...draft, kind, title: draft.id ? draft.title : kind === 'strength' ? STRENGTH_PRESETS[0] : kind === 'run' ? 'Rodaje suave' : kind === 'mma' ? 'MMA' : 'Tirada larga', time: draft.id || kind !== 'mma' ? draft.time : '08:00', duration_min: draft.id ? draft.duration_min : kind === 'long_run' ? 70 : kind === 'run' ? 35 : kind === 'mma' ? 60 : 45 })}
                  className={cn('flex items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-xs transition-colors [&_svg]:size-3.5', draft.kind === kind ? SESSION_TONE : 'text-muted-foreground hover:bg-muted')}>
                  <KindIcon kind={kind} />{label}
                </button>
              ))}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="session-title">Título</Label>
              <Input id="session-title" value={draft.title} onChange={(e) => onChange({ ...draft, title: e.target.value })} />
              {draft.kind === 'strength' ? (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {STRENGTH_PRESETS.map((p) => (
                    <button key={p} type="button" onClick={() => onChange({ ...draft, title: p })}
                      className={cn('rounded-full border px-2.5 py-0.5 text-caption', draft.title === p ? SESSION_TONE : 'text-muted-foreground hover:bg-muted')}>
                      {p.split(':')[0]}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Fecha"><Input type="date" required value={draft.day} onChange={(e) => onChange({ ...draft, day: e.target.value })} /></Field>
              <Field label="Hora"><Input type="time" required value={draft.time} onChange={(e) => onChange({ ...draft, time: e.target.value })} /></Field>
              <Field label="Duración (min)"><Input inputMode="numeric" value={draft.duration_min || ''} onChange={(e) => onChange({ ...draft, duration_min: Number(e.target.value.replace(/\D/g, '')) || 0 })} /></Field>
              {isRun ? (
                <Field label="Distancia (km)"><Input inputMode="decimal" value={draft.distance_km ?? ''} onChange={(e) => { const v = e.target.value.replace(',', '.'); onChange({ ...draft, distance_km: v === '' || isNaN(Number(v)) ? null : Number(v) }) }} /></Field>
              ) : null}
            </div>
            <Field label="Notas"><Textarea value={draft.description} onChange={(e) => onChange({ ...draft, description: e.target.value })} placeholder="Ejercicios, ritmos…" /></Field>
            {draft.id ? (
              <div className="grid grid-cols-3 gap-1.5">
                {([['planned', 'Pendiente'], ['done', 'Hecho'], ['skipped', 'Saltado']] as const).map(([st, label]) => (
                  <button key={st} type="button" onClick={() => onChange({ ...draft, status: st })}
                    className={cn('rounded-md border py-1.5 text-xs', draft.status === st ? (st === 'done' ? 'border-good/40 bg-good/10 text-good' : st === 'skipped' ? 'border-warn/40 bg-warn/10 text-warn' : 'bg-muted text-foreground') : 'text-muted-foreground hover:bg-muted')}>
                    {label}
                  </button>
                ))}
              </div>
            ) : null}
            <div className="flex gap-2">
              {draft.id ? <Button type="button" variant="ghost" size="icon" aria-label="Quitar del plan" onClick={remove}><Trash2 /></Button> : null}
              <Button type="submit" className="flex-1" disabled={busy || !draft.title.trim() || !draft.day || !draft.time || draft.duration_min < 10}>
                {busy ? <Loader2 className="animate-spin" /> : null}Guardar
              </Button>
            </div>
          </form>
        </DialogContent>
      ) : null}
    </Dialog>
  )
}

// ----------------------------------------------------------------------------- objetivos

export function GoalDialog({ goalId, onClose, onSaved }: { goalId: number | null; onClose: () => void; onSaved: () => void }) {
  const [goal, setGoal] = useState<Goal | null>(null)
  const [deadline, setDeadline] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (goalId === null) return
    let alive = true
    api.get<Goal[]>('/goals').then((gs) => {
      const g = gs.find((x) => x.id === goalId) ?? null
      if (alive) { setGoal(g); setDeadline(g?.deadline ?? '') }
    }).catch(() => toast.error('No se pudo cargar el objetivo'))
    return () => { alive = false }
  }, [goalId])

  function close() { setGoal(null); onClose() }

  async function put(changes: Partial<Goal>, msg: string) {
    if (!goal) return
    setBusy(true)
    try {
      await api.put(`/goals/${goal.id}`, { ...goal, ...changes })
      toast.success(msg)
      close()
      onSaved()
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setBusy(false) }
  }

  async function remove() {
    if (!goal || !confirm(`¿Borrar el objetivo "${goal.title}"? Se borra del todo, no solo del calendario.`)) return
    await api.del(`/goals/${goal.id}`)
    toast.success('Objetivo borrado')
    close()
    onSaved()
  }

  return (
    <Dialog open={goalId !== null} onOpenChange={(o) => !o && close()}>
      {goalId !== null ? (
        <DialogContent title={goal?.title ?? 'Objetivo'}>
          {!goal ? <Loader2 className="mx-auto size-5 animate-spin text-muted-foreground" /> : (
            <div className="space-y-4">
              <Field label="Fecha límite"><Input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></Field>
              <Button className="w-full" disabled={busy || !deadline || deadline === goal.deadline} onClick={() => put({ deadline }, 'Fecha movida')}>Guardar fecha</Button>
              <div className="grid grid-cols-2 gap-2">
                <Button variant="secondary" disabled={busy} onClick={() => put({ deadline: null }, 'Quitado del calendario')}>Quitar fecha</Button>
                <Button variant="secondary" disabled={busy} onClick={() => put({ archived: true }, 'Objetivo archivado')}>Archivar</Button>
              </div>
              <div className="flex items-center justify-between border-t pt-3">
                <Link to="/objetivos" className="text-xs text-muted-foreground hover:text-foreground">Editar el objetivo completo →</Link>
                <Button variant="ghost" size="sm" className="text-bad hover:text-bad" onClick={remove}><Trash2 />Borrar</Button>
              </div>
            </div>
          )}
        </DialogContent>
      ) : null}
    </Dialog>
  )
}
