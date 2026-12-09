import { useState, type FormEvent } from 'react'
import { Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type { Dashboard, WeightSeries, Workout } from '@/lib/types'
import { fmtNum, fmtShort, todayISO } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'
import { EmptyState, Section, Stat } from '@/components/ui/page'
import { Skeleton } from '@/components/ui/skeleton'
import { KIND_LABEL, KindIcon } from '@/components/Sessions'

const errMsg = (e: unknown) => (e instanceof Error ? e.message : 'Error')

/** Registro de peso: un número por la mañana. Lo que importa es la media de 7 días. */
export function WeightLog({ onChanged }: { onChanged?: () => void }) {
  const [kg, setKg] = useState('')
  const [day, setDay] = useState(todayISO())
  const { data, reload } = useApi<WeightSeries>('/weights?days=120')

  async function add(e: FormEvent) {
    e.preventDefault()
    const v = Number(kg.replace(',', '.'))
    if (!v) return
    try {
      await api.post('/weights', { kg: v, day })
      setKg('')
      toast.success('Peso guardado')
      reload()
      onChanged?.()
    } catch (err) { toast.error(errMsg(err)) }
  }
  async function remove(d: string) {
    try { await api.del(`/weights/${d}`); reload(); onChanged?.() } catch (err) { toast.error(errMsg(err)) }
  }
  const recent = data ? [...data.points].reverse().slice(0, 5) : []

  return (
    <Section id="peso" title="Peso">
      <form onSubmit={add} className="flex flex-wrap items-end gap-2" aria-label="Registrar peso">
        <Field label="Peso (kg)" className="min-w-28 flex-1">
          <Input inputMode="decimal" value={kg} onChange={(e) => setKg(e.target.value)} placeholder="77,8" className="tabular" />
        </Field>
        <Field label="Día"><Input type="date" value={day} max={todayISO()} onChange={(e) => setDay(e.target.value)} className="w-40" /></Field>
        <Button disabled={!kg}>Guardar</Button>
      </form>
      {/* Mientras carga, el hueco que ocupará la lista: así el resto de la página no salta. */}
      {data === null ? <Skeleton className="mt-5 h-[21rem]" /> : null}
      {data && data.points.length ? (
        <>
          <div className="mt-5 grid grid-cols-2 gap-4 border-t pt-4">
            <Stat label="Media de 7 días" value={fmtNum(data.current_avg7, 1)} unit="kg" />
            <Stat
              label="Ritmo"
              value={data.rate_kg_week === null ? '—' : `${data.rate_kg_week >= 0 ? '−' : '+'}${fmtNum(Math.abs(data.rate_kg_week), 2)}`}
              unit="kg/sem"
            />
          </div>
          <ul className="mt-4 divide-y text-body">
            {recent.map((p) => (
              <li key={p.date} className="tabular flex items-center justify-between gap-2 py-1">
                <span className="text-muted-foreground">{fmtShort(p.date)}</span>
                <span className="flex-1 text-right">{fmtNum(p.kg, 1)} kg <span className="text-subtle">· media {fmtNum(p.avg7, 1)}</span></span>
                <Button variant="ghost" size="icon" aria-label={`Borrar el peso del ${fmtShort(p.date)}`} onClick={() => remove(p.date)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Section>
  )
}

/** Registro de entrenos en texto libre, con atajos para lo que tocaba ese día. */
export function WorkoutLog({ onChanged }: { onChanged?: () => void }) {
  const [text, setText] = useState('')
  const [day, setDay] = useState(todayISO())
  const { data: workouts, reload } = useApi<Workout[]>('/workouts?days=30')
  const more = Math.max(0, (workouts?.length ?? 0) - 6)
  const { data: dash, reload: reloadDash } = useApi<Dashboard>(`/dashboard?day=${day}`, [day])
  const planned = dash?.plan.sessions.filter((s) => s.status === 'planned') ?? []

  async function add(value: string) {
    if (value.trim().length < 2) return
    try {
      const w = await api.post<Workout>('/workouts', { text: value, day })
      toast.success(`Registrado: ${KIND_LABEL[w.kind]}`)
      setText('')
      reload(); reloadDash(); onChanged?.()
    } catch (e) { toast.error(errMsg(e)) }
  }
  async function remove(id: number) {
    try { await api.del(`/workouts/${id}`); reload(); onChanged?.() } catch (e) { toast.error(errMsg(e)) }
  }

  return (
    <Section id="entrenos" title="Entrenos">
      <form onSubmit={(e) => { e.preventDefault(); void add(text) }} className="flex flex-wrap items-end gap-2" aria-label="Registrar entreno">
        <Field label="Qué has hecho" className="min-w-48 flex-1"><Input value={text} onChange={(e) => setText(e.target.value)} placeholder="8 km suaves" /></Field>
        <Field label="Día"><Input type="date" value={day} max={todayISO()} onChange={(e) => setDay(e.target.value)} className="w-40" /></Field>
        <Button disabled={text.trim().length < 2}>Añadir</Button>
      </form>
      {planned.length ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-caption text-subtle">Lo que tocaba:</span>
          {planned.map((s) => (
            <Button key={s.id} variant="secondary" size="sm" onClick={() => add(`${s.title}${s.distance_km ? ` ${s.distance_km} km` : ''} ${s.duration_min} min`)}>
              <KindIcon kind={s.kind} />{s.title}
            </Button>
          ))}
        </div>
      ) : null}
      <div className="mt-5 border-t pt-4">
        {workouts === null ? (
          <Skeleton className="h-[22rem]" />
        ) : !workouts.length ? (
          <EmptyState title="Sin entrenos en los últimos 30 días" />
        ) : (
          <ul className="divide-y">
            {workouts.slice(0, 6).map((w) => (
              <li key={w.id} className="flex items-center gap-3 py-2">
                <div className="flex size-8 shrink-0 items-center justify-center rounded-md border bg-muted/50"><KindIcon kind={w.kind} /></div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-body">{w.text}</p>
                  <p className="tabular text-caption text-muted-foreground">
                    {fmtShort(w.day)} · {KIND_LABEL[w.kind]}
                    {w.distance_km ? ` · ${fmtNum(w.distance_km, 1)} km` : ''}{w.duration_min ? ` · ${w.duration_min} min` : ''}
                  </p>
                </div>
                <Button variant="ghost" size="icon" aria-label={`Borrar ${w.text}`} onClick={() => remove(w.id)}><Trash2 /></Button>
              </li>
            ))}
          </ul>
        )}
        {more ? <p className="mt-2 text-caption text-subtle">Y {more} más en los últimos 30 días.</p> : null}
      </div>
    </Section>
  )
}
