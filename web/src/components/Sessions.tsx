import { useState } from 'react'
import { Bike, Check, Dumbbell, Footprints, Leaf, Route, Swords } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { PlannedSession, SessionKind } from '@/lib/types'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

export const KIND_LABEL: Record<SessionKind, string> = {
  run: 'Carrera',
  long_run: 'Tirada larga',
  strength: 'Fuerza',
  mma: 'MMA',
  mobility: 'Movilidad',
  other: 'Otro',
}

export function KindIcon({ kind, className }: { kind: SessionKind; className?: string }) {
  const Icon = { run: Footprints, long_run: Route, strength: Dumbbell, mma: Swords, mobility: Leaf, other: Bike }[kind]
  return <Icon className={cn('size-4', className)} strokeWidth={1.75} aria-hidden />
}

function pace(minutes: number, km: number): string {
  const s = Math.round((minutes * 60) / km)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Duración, distancia y ritmo medio derivado (≈: es la división, no un ritmo objetivo). */
export function sessionMeta(s: Pick<PlannedSession, 'duration_min' | 'distance_km' | 'kind'>): string {
  const parts = [`${s.duration_min} min`]
  if (s.distance_km) parts.push(`${String(s.distance_km).replace('.', ',')} km`)
  if (s.distance_km && (s.kind === 'run' || s.kind === 'long_run')) parts.push(`≈${pace(s.duration_min, s.distance_km)}/km`)
  return parts.join(' · ')
}

/** Descripción de la sesión: dos líneas; el resto, al tocar. */
function Details({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  return (
    <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="mt-1 block w-full text-left text-caption text-subtle transition-colors hover:text-muted-foreground">
      <span className={cn(!open && 'line-clamp-2')}>{text}</span>
    </button>
  )
}

export function SessionRow({ s, compact }: { s: PlannedSession; compact?: boolean }) {
  return (
    <div className={cn('flex items-start gap-3', s.status === 'skipped' && 'opacity-60')}>
      <div className="tabular w-11 shrink-0 pt-0.5 font-mono text-caption text-muted-foreground">{s.time}</div>
      <div className="flex size-8 shrink-0 items-center justify-center rounded-md border bg-muted/50">
        <KindIcon kind={s.kind} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className={cn('text-body font-medium', s.status === 'skipped' && 'line-through')}>{s.title}</p>
          {s.status === 'done' ? <Badge variant="good">Hecho</Badge> : null}
          {s.status === 'skipped' ? <Badge>Saltado</Badge> : null}
        </div>
        <p className="tabular text-caption text-muted-foreground">{sessionMeta(s)} · {KIND_LABEL[s.kind]}</p>
        {!compact && s.description ? <Details text={s.description} /> : null}
      </div>
    </div>
  )
}

/** Color de cada tipo de sesión (index.css): el mismo en tarjetas, semana y gráficas. */
export const KIND_TONE: Record<SessionKind, { text: string; bg: string; bar: string }> = {
  run: { text: 'text-run', bg: 'bg-run/15', bar: 'bg-run' },
  long_run: { text: 'text-run', bg: 'bg-run/15', bar: 'bg-run' },
  strength: { text: 'text-strength', bg: 'bg-strength/15', bar: 'bg-strength' },
  mma: { text: 'text-mma', bg: 'bg-mma/15', bar: 'bg-mma' },
  mobility: { text: 'text-protein', bg: 'bg-protein/15', bar: 'bg-protein' },
  other: { text: 'text-protein', bg: 'bg-protein/15', bar: 'bg-protein' },
}

/** Tarjeta de sesión con check redondo: un toque la marca hecha, otro la devuelve a pendiente.
 *  Tocar el resto de la tarjeta despliega la descripción. */
export function SessionCard({ s, onChange, readOnly, missed }: {
  s: PlannedSession
  onChange: (s: PlannedSession) => void
  readOnly?: boolean
  missed?: boolean
}) {
  const [open, setOpen] = useState(false)
  const tone = KIND_TONE[s.kind]
  const done = s.status === 'done'
  const skipped = s.status === 'skipped' || (missed && s.status === 'planned')

  async function setStatus(status: PlannedSession['status']) {
    const prev = s
    onChange({ ...s, status })
    try {
      onChange(await api.patch<PlannedSession>(`/plan/sessions/${s.id}`, { status }))
      if (status === 'done') {
        toast.success(`${s.title}: hecho`, { action: { label: 'Deshacer', onClick: () => void setStatus(prev.status) }, duration: 5000 })
      }
    } catch (e) {
      onChange(prev)
      toast.error(e instanceof Error ? e.message : 'No se pudo guardar')
    }
  }

  return (
    <div className={cn('animate-enter relative flex items-stretch overflow-hidden rounded-lg border bg-card', done && 'border-good/30')} data-testid="session-card">
      <span className={cn('w-1 shrink-0', done ? 'bg-good' : skipped ? 'bg-bad/60' : tone.bar)} aria-hidden />
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex min-w-0 flex-1 items-start gap-3 p-4 text-left">
        <span className={cn('flex size-10 shrink-0 items-center justify-center rounded-md', tone.bg, tone.text)}>
          <KindIcon kind={s.kind} className="size-5" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2 text-caption text-muted-foreground">
            <span className="tabular font-mono">{s.time}</span>
            <span>{KIND_LABEL[s.kind]}</span>
            {skipped ? <Badge className="border-bad/40 bg-bad/15 text-[#ff9592]">{s.status === 'skipped' ? 'Saltada' : 'Sin marcar'}</Badge> : null}
          </span>
          <span className={cn('mt-0.5 block text-lead font-medium', done && 'text-muted-foreground')}>{s.title}</span>
          <span className="tabular mt-0.5 block text-caption text-muted-foreground">{sessionMeta(s)}</span>
          {open && s.description ? <span className="mt-2 block text-body text-subtle">{s.description}</span> : null}
        </span>
      </button>
      <div className="flex shrink-0 items-center pr-4">
        <button
          type="button"
          disabled={readOnly}
          onClick={() => void setStatus(done ? 'planned' : 'done')}
          aria-label={`${s.title}: ${done ? 'desmarcar' : 'marcar hecho'}`}
          aria-pressed={done}
          className={cn(
            'flex size-11 items-center justify-center rounded-full border-2 transition-[background-color,border-color,transform] duration-150 active:scale-90 disabled:opacity-40',
            done ? 'border-good bg-good text-background' : 'border-input text-transparent hover:border-good/60 hover:text-good/60',
          )}
        >
          <span key={String(done)} className={cn('flex', done && 'pop')}><Check className="size-5" strokeWidth={3} aria-hidden /></span>
        </button>
      </div>
    </div>
  )
}
