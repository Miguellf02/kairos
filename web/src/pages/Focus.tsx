import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type { Focus, FocusBlock, FocusDay, FocusStatus } from '@/lib/types'
import { fmtDay, todayISO } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { PageHeader, Section } from '@/components/ui/page'
import { Skeleton } from '@/components/ui/skeleton'
import { BlockRow, OutcomeButtons, STATUS, markBlock, type Outcome } from '@/components/FocusToday'

const errMsg = (e: unknown) => (e instanceof Error ? e.message : 'Error')

export default function FocusPage() {
  const { data, reload, loading } = useApi<Focus | null>('/focus')
  const [editing, setEditing] = useState<FocusDraft | null>(null)
  const [block, setBlock] = useState<BlockDraft | null>(null)
  const today = todayISO()

  if (loading) return <Skeleton className="h-96" />

  if (!data) {
    return (
      <div>
        <PageHeader eyebrow="Foco" title="Un plan con fecha" actions={<Button onClick={() => setEditing(newFocus())}><Plus />Nuevo</Button>} />
        <p className="rounded-lg border border-dashed px-4 py-10 text-center text-caption text-subtle">Sin foco activo.</p>
        {editing ? <FocusDialog draft={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload() }} /> : null}
      </div>
    )
  }

  const days = data.calendar
  const upcoming = days.filter((d) => d.date >= today)
  const past = days.filter((d) => d.date < today)

  return (
    <div>
      <PageHeader
        eyebrow="Foco"
        title={data.title}
        subtitle={data.countdown || undefined}
        actions={
          <>
            <Button variant="secondary" size="icon" aria-label="Editar foco" onClick={() => setEditing(fromFocus(data))}><Pencil /></Button>
            <Button onClick={() => setBlock(newBlock(data, upcoming[0]?.date ?? data.start))}><Plus />Bloque</Button>
          </>
        }
      />
      <div className="space-y-3">
        {upcoming.map((d) => <DayCard key={d.date} day={d} today={today} onEdit={(b) => setBlock(fromBlock(b))} onChange={reload} />)}
      </div>
      {past.length ? (
        <details className="mt-6">
          <summary className="cursor-pointer text-caption text-muted-foreground">Días pasados ({past.length})</summary>
          <div className="mt-3 space-y-3">
            {past.map((d) => <DayCard key={d.date} day={d} today={today} onEdit={(b) => setBlock(fromBlock(b))} onChange={reload} />)}
          </div>
        </details>
      ) : null}
      {data.rules ? (
        <Section title="Reglas" className="mt-6">
          <p className="whitespace-pre-line text-body text-muted-foreground">{data.rules}</p>
        </Section>
      ) : null}
      {editing ? <FocusDialog draft={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload() }} /> : null}
      {block ? <BlockDialog draft={block} areas={data.areas} onClose={() => setBlock(null)} onSaved={() => { setBlock(null); reload() }} /> : null}
    </div>
  )
}

function DayCard({ day, today, onEdit, onChange }: { day: FocusDay; today: string; onEdit: (b: FocusBlock) => void; onChange: () => void }) {
  const isToday = day.date === today
  const over = day.used > day.cap
  return (
    <section className={cn('rounded-lg border bg-card px-4 py-3', isToday && 'border-accent/60', day.cap === 0 && 'opacity-80')}>
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-body font-medium first-letter:uppercase">{isToday ? 'Hoy' : fmtDay(day.date, { weekday: 'short', day: 'numeric', month: 'short' })}</h2>
        <span className={cn('tabular font-mono text-caption', over ? 'text-bad' : 'text-subtle')}>{day.cap === 0 ? 'sin plan' : `${day.used}/${day.cap}'`}</span>
      </div>
      {day.note ? <p className="mt-1 text-caption text-muted-foreground">{day.note}</p> : null}
      {day.blocks.length ? (
        <div className="mt-1 divide-y">
          {day.blocks.map((b) => (
            <BlockRow key={b.id} block={b} onClick={() => onEdit(b)}>
              {b.status === 'pending' && day.date <= today ? <OutcomeButtons block={b} onDone={onChange} /> : null}
            </BlockRow>
          ))}
        </div>
      ) : null}
    </section>
  )
}

// ----------------------------------------------------------------------------- bloque

type BlockDraft = Omit<FocusBlock, 'id' | 'moved_from' | 'note' | 'position'> & { id?: number }

function newBlock(f: Focus, day: string): BlockDraft {
  return { focus_id: f.id, day, minutes: 60, title: '', deliverable: '', area: f.areas[0] ?? '', protected: false, status: 'pending' }
}
function fromBlock(b: FocusBlock): BlockDraft {
  return { id: b.id, focus_id: b.focus_id, day: b.day, minutes: b.minutes, title: b.title, deliverable: b.deliverable, area: b.area, protected: b.protected, status: b.status }
}

function BlockDialog({ draft: initial, areas, onClose, onSaved }: { draft: BlockDraft; areas: string[]; onClose: () => void; onSaved: () => void }) {
  const [d, setD] = useState(initial)
  const [busy, setBusy] = useState(false)
  const body = { day: d.day, minutes: d.minutes, title: d.title.trim(), deliverable: d.deliverable.trim(), area: d.area, protected: d.protected, status: d.status }

  async function save() {
    setBusy(true)
    try {
      if (d.id) await api.put(`/focus/blocks/${d.id}`, body)
      else await api.post(`/focus/${d.focus_id}/blocks`, body)
      onSaved()
    } catch (e) { toast.error(errMsg(e)) } finally { setBusy(false) }
  }
  async function remove() {
    if (!d.id || !confirm(`¿Borrar "${d.title}"?`)) return
    await api.del(`/focus/blocks/${d.id}`)
    onSaved()
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={d.id ? 'Editar bloque' : 'Nuevo bloque'}>
        <div className="space-y-4">
          <Field label="Qué"><Input value={d.title} maxLength={160} onChange={(e) => setD({ ...d, title: e.target.value })} /></Field>
          <Field label="Entregable"><Textarea value={d.deliverable} maxLength={1000} onChange={(e) => setD({ ...d, deliverable: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Día"><Input type="date" value={d.day} onChange={(e) => setD({ ...d, day: e.target.value })} /></Field>
            <Field label="Minutos"><Input inputMode="numeric" value={d.minutes || ''} onChange={(e) => setD({ ...d, minutes: Number(e.target.value.replace(/\D/g, '')) })} /></Field>
            {areas.length ? (
              <Field label="Área">
                <Select value={d.area} onChange={(e) => setD({ ...d, area: e.target.value })}>
                  {areas.map((a) => <option key={a} value={a}>{a}</option>)}
                </Select>
              </Field>
            ) : null}
            {d.id ? (
              <Field label="Estado">
                <Select value={d.status} onChange={(e) => setD({ ...d, status: e.target.value as FocusStatus })}>
                  {(Object.keys(STATUS) as FocusStatus[]).map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}
                </Select>
              </Field>
            ) : null}
          </div>
          <label className="flex items-center justify-between gap-3 text-body">
            Protegido (no se mueve ni se recorta)
            <Switch checked={d.protected} onCheckedChange={(v) => setD({ ...d, protected: v })} />
          </label>
          <div className="flex gap-2">
            {d.id ? <Button variant="ghost" size="icon" aria-label="Borrar bloque" onClick={remove}><Trash2 /></Button> : null}
            <Button className="flex-1" onClick={save} disabled={busy || !body.title || d.minutes < 5}>Guardar</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}

// ----------------------------------------------------------------------------- foco

interface FocusDraft {
  id?: number
  title: string
  target_label: string
  target_date: string
  start: string
  end: string
  weekday_cap_min: number
  weekend_cap_min: number
  areas: string
  days: string
  rules: string
}

function newFocus(): FocusDraft {
  const t = todayISO()
  return { title: '', target_label: '', target_date: t, start: t, end: t, weekday_cap_min: 90, weekend_cap_min: 240, areas: '', days: '', rules: '' }
}

function fromFocus(f: Focus): FocusDraft {
  return {
    id: f.id, title: f.title, target_label: f.target_label, target_date: f.target_date, start: f.start, end: f.end,
    weekday_cap_min: f.weekday_cap_min, weekend_cap_min: f.weekend_cap_min,
    areas: f.areas.join('\n'),
    days: Object.entries(f.days).sort().map(([d, r]) => [d, r.cap ?? '', r.note].join(' ').trim()).join('\n'),
    rules: f.rules,
  }
}

/** "2026-12-17 0 Examen" → { "2026-12-17": { cap: 0, note: "Examen" } } */
export function parseDays(text: string): Record<string, { cap: number | null; note: string }> {
  const out: Record<string, { cap: number | null; note: string }> = {}
  for (const line of text.split('\n')) {
    const m = line.trim().match(/^(\d{4}-\d{2}-\d{2})\s*(\d+)?\s*(.*)$/)
    if (m) out[m[1]] = { cap: m[2] !== undefined ? Number(m[2]) : null, note: m[3].trim() }
  }
  return out
}

function FocusDialog({ draft: initial, onClose, onSaved }: { draft: FocusDraft; onClose: () => void; onSaved: () => void }) {
  const [d, setD] = useState(initial)
  const [busy, setBusy] = useState(false)
  const valid = d.title.trim() && d.start && d.end && d.end >= d.start && d.target_date

  async function save() {
    setBusy(true)
    const body = {
      title: d.title.trim(), target_label: d.target_label.trim(), target_date: d.target_date, start: d.start, end: d.end,
      weekday_cap_min: d.weekday_cap_min, weekend_cap_min: d.weekend_cap_min,
      areas: d.areas.split('\n').map((a) => a.trim()).filter(Boolean),
      days: parseDays(d.days), rules: d.rules.trim(), archived: false,
    }
    try {
      if (d.id) await api.put(`/focus/${d.id}`, body)
      else await api.post('/focus', body)
      onSaved()
    } catch (e) { toast.error(errMsg(e)) } finally { setBusy(false) }
  }
  async function remove() {
    if (!d.id || !confirm(`¿Borrar el foco "${d.title}" y todos sus bloques?`)) return
    await api.del(`/focus/${d.id}`)
    onSaved()
  }
  const num = (v: string) => Number(v.replace(/\D/g, '')) || 0

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={d.id ? 'Editar foco' : 'Nuevo foco'}>
        <div className="space-y-4">
          <Field label="Nombre"><Input value={d.title} maxLength={120} onChange={(e) => setD({ ...d, title: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Cuenta atrás hacia"><Input value={d.target_label} maxLength={60} placeholder={d.title} onChange={(e) => setD({ ...d, target_label: e.target.value })} /></Field>
            <Field label="Fecha"><Input type="date" value={d.target_date} onChange={(e) => setD({ ...d, target_date: e.target.value })} /></Field>
            <Field label="Primer día"><Input type="date" value={d.start} onChange={(e) => setD({ ...d, start: e.target.value })} /></Field>
            <Field label="Último día"><Input type="date" value={d.end} onChange={(e) => setD({ ...d, end: e.target.value })} /></Field>
            <Field label="Máx. entre semana (min)"><Input inputMode="numeric" value={d.weekday_cap_min} onChange={(e) => setD({ ...d, weekday_cap_min: num(e.target.value) })} /></Field>
            <Field label="Máx. fin de semana (min)"><Input inputMode="numeric" value={d.weekend_cap_min} onChange={(e) => setD({ ...d, weekend_cap_min: num(e.target.value) })} /></Field>
          </div>
          <Field label="Prioridades (una por línea, la primera manda)"><Textarea rows={4} value={d.areas} onChange={(e) => setD({ ...d, areas: e.target.value })} /></Field>
          <Field label="Días especiales (fecha, minutos, nota)"><Textarea rows={3} value={d.days} placeholder="2026-12-17 0 Examen" onChange={(e) => setD({ ...d, days: e.target.value })} /></Field>
          <Field label="Reglas"><Textarea rows={4} value={d.rules} maxLength={4000} onChange={(e) => setD({ ...d, rules: e.target.value })} /></Field>
          <div className="flex gap-2">
            {d.id ? <Button variant="ghost" size="icon" aria-label="Borrar foco" onClick={remove}><Trash2 /></Button> : null}
            <Button className="flex-1" onClick={save} disabled={busy || !valid}>Guardar</Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}

// ----------------------------------------------------------------------------- desde el email

/** /foco/marcar/:id/:outcome: el link del email de la noche. "A medias" pregunta cuánto falta. */
export function FocusMarkPage() {
  const { id, outcome } = useParams()
  const navigate = useNavigate()
  const [left, setLeft] = useState('')
  const [result, setResult] = useState<string[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const o = (['done', 'partial', 'missed'].includes(outcome ?? '') ? outcome : 'done') as Outcome

  useEffect(() => {
    if (o === 'partial' || !id) return
    markBlock(Number(id), o).then(setResult, (e) => setError(errMsg(e)))
  }, [id, o])

  async function savePartial() {
    try { setResult(await markBlock(Number(id), 'partial', Number(left) || 0)) } catch (e) { setError(errMsg(e)) }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader eyebrow="Foco" title={o === 'done' ? 'Hecho' : o === 'partial' ? 'A medias' : 'No hecho'} />
      {error ? <p className="text-body text-bad">{error}</p> : null}
      {o === 'partial' && result === null && !error ? (
        <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); void savePartial() }}>
          <Field label="¿Cuántos minutos faltan?" className="flex-1"><Input inputMode="numeric" value={left} autoFocus onChange={(e) => setLeft(e.target.value.replace(/\D/g, ''))} /></Field>
          <Button disabled={!left}>Guardar</Button>
        </form>
      ) : null}
      {result ? (
        <div className="space-y-2">
          {result.length ? result.map((c) => <p key={c} className="text-body">{c}</p>) : <p className="text-body text-muted-foreground">Apuntado.</p>}
        </div>
      ) : null}
      <div className="mt-6 flex gap-2">
        <Button variant="secondary" onClick={() => navigate('/foco')}>Ver el foco</Button>
        <Button variant="ghost" asChild><Link to="/">Hoy</Link></Button>
      </div>
    </div>
  )
}
