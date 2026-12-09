import { useState, type FormEvent } from 'react'
import { ChevronLeft, ChevronRight, Loader2, RotateCw, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi, usePolling } from '@/lib/hooks'
import type { Dashboard, Food, FoodSource, Meal } from '@/lib/types'
import { addDays, capitalize, fmtDay, fmtNum, todayISO } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Field, Input, Textarea } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Progress } from '@/components/ui/progress'
import { Skeleton } from '@/components/ui/skeleton'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { EmptyState, ErrorState, PageHeader, Section, SourceTag } from '@/components/ui/page'
import { AiUnavailableNote } from '@/components/AiStatus'

export default function NutritionPage() {
  const today = todayISO()
  const [day, setDay] = useState(today)
  const [open, setOpen] = useState<Meal | null>(null)
  const meals = useApi<Meal[]>(`/meals?day=${day}`, [day])
  const dash = useApi<Dashboard>(`/dashboard?day=${day}`, [day, meals.data?.map((m) => `${m.id}:${m.status}`).join()])
  const pending = (meals.data ?? []).some((m) => m.status === 'pending')
  usePolling(pending, meals.reload)

  const counted = (meals.data ?? []).filter((m) => m.status === 'estimated' || m.status === 'corrected')
  const kcal = counted.reduce((a, m) => a + (m.kcal ?? 0), 0)
  const prot = counted.reduce((a, m) => a + (m.protein_g ?? 0), 0)
  const plan = dash.data?.plan

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Nutrición"
        title={capitalize(fmtDay(day))}
        subtitle="Escribe lo que comes, como lo dirías."
        actions={
          <nav aria-label="Cambiar de día" className="flex items-center gap-1">
            {day !== today ? <Button variant="outline" size="sm" onClick={() => setDay(today)}>Hoy</Button> : null}
            <Button variant="ghost" size="icon" aria-label="Día anterior" onClick={() => setDay(addDays(day, -1))}><ChevronLeft /></Button>
            <Button variant="ghost" size="icon" aria-label="Día siguiente" disabled={day >= today} onClick={() => setDay(addDays(day, 1))}><ChevronRight /></Button>
          </nav>
        }
      />
      <AiUnavailableNote />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <div className="min-w-0 space-y-6 lg:col-span-2">
          <MealForm day={day} onAdded={meals.reload} />
          <Section title="Total del día">
            <div className="space-y-4">
              <Bar label="Energía" value={kcal} target={plan?.kcal_target ?? null} unit="kcal" />
              <Bar label="Proteína" value={prot} target={plan?.protein_target_g ?? null} unit="g" />
            </div>
          </Section>
        </div>

        <Section className="lg:col-span-3" title="Comidas">
          {meals.error ? <ErrorState message={meals.error} onRetry={meals.reload} /> : meals.loading && !meals.data ? (
            <div className="space-y-3" aria-busy="true"><Skeleton className="h-12" /><Skeleton className="h-12" /></div>
          ) : !meals.data?.length ? (
            <EmptyState title="Sin comidas este día">Por ejemplo: «tostada con aceite y un café con leche».</EmptyState>
          ) : (
            <ul className="divide-y" data-testid="meal-list">
              {meals.data.map((m) => (
                <li key={m.id}>
                  <button type="button" onClick={() => setOpen(m)} className="flex w-full items-start gap-3 py-3 text-left">
                    <div className="min-w-0 flex-1">
                      <p className="text-body">{m.text}</p>
                      <p className="mt-1"><MealStatus meal={m} /></p>
                    </div>
                    {m.kcal !== null ? (
                      <div className="tabular shrink-0 text-right">
                        <p className="text-body font-medium">{fmtNum(m.kcal)} kcal</p>
                        <p className="text-caption text-muted-foreground">{fmtNum(m.protein_g)} g prot.</p>
                      </div>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <PersonalFoods />
      <MealDialog meal={open} onClose={() => setOpen(null)} onChanged={meals.reload} />
    </div>
  )
}

function MealForm({ day, onAdded }: { day: string; onAdded: () => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  async function add(e?: FormEvent) {
    e?.preventDefault()
    if (text.trim().length < 2) return
    setBusy(true)
    try {
      await api.post<Meal>('/meals', { text, day })
      setText('')
      onAdded()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form onSubmit={add} className="space-y-3" aria-label="Registrar comida">
      <Field label="Qué has comido">
        <Textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="bocadillo de pollo y una coca zero"
          rows={3}
          onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) void add() }}
        />
      </Field>
      <Button className="w-full" disabled={busy || text.trim().length < 2}>
        {busy ? <Loader2 className="animate-spin" /> : null}Añadir
      </Button>
    </form>
  )
}

/** Fuente de la comida si todos sus ítems coinciden; si mezcla BD e IA, undefined. */
function mainSource(m: Meal): FoodSource | undefined {
  const sources = new Set(m.items.map((i) => i.source).filter(Boolean))
  if (sources.size > 1) return undefined
  return m.items[0]?.source
}

function MealStatus({ meal }: { meal: Meal }) {
  if (meal.status === 'pending') {
    return <span className="flex items-center gap-1.5 text-caption text-muted-foreground"><Loader2 className="size-3 animate-spin" aria-hidden />Estimando lo que la base de datos no reconoce</span>
  }
  if (meal.status === 'failed') return <Badge variant="warn">Sin estimar</Badge>
  if (meal.status === 'corrected') return <span className="font-mono text-caption text-subtle">Corregida por ti</span>
  const src = mainSource(meal)
  if (src) return <SourceTag source={src} />
  const mixed = new Set(meal.items.map((i) => i.source).filter(Boolean)).size > 1
  return <span className="font-mono text-caption text-subtle">{mixed ? 'BD + IA · estimado' : 'estimado'}</span>
}

function Bar({ label, value, target, unit }: { label: string; value: number; target: number | null; unit: string }) {
  return (
    <div className="space-y-2">
      <div className="flex items-baseline justify-between">
        <span className="text-caption text-muted-foreground">{label}</span>
        <span className="tabular text-body"><span className="font-medium">{fmtNum(value)}</span><span className="text-muted-foreground"> / {fmtNum(target)} {unit}</span></span>
      </div>
      <Progress value={target ? (value / target) * 100 : 0} label={`${label}: ${fmtNum(value)} de ${fmtNum(target)} ${unit}`} />
    </div>
  )
}

function MealDialog({ meal, onClose, onChanged }: { meal: Meal | null; onClose: () => void; onChanged: () => void }) {
  const [kcal, setKcal] = useState('')
  const [prot, setProt] = useState('')
  const [last, setLast] = useState<number | null>(null)
  if (meal && meal.id !== last) {
    setLast(meal.id)
    setKcal(meal.kcal !== null ? String(Math.round(meal.kcal)) : '')
    setProt(meal.protein_g !== null ? String(Math.round(meal.protein_g)) : '')
  }

  async function run(fn: () => Promise<unknown>, ok?: string) {
    try {
      await fn()
      if (ok) toast.success(ok)
      onChanged()
      onClose()
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') }
  }
  const valid = kcal !== '' && prot !== '' && !isNaN(Number(kcal)) && !isNaN(Number(prot))

  return (
    <Dialog open={!!meal} onOpenChange={(o) => { if (!o) onClose() }}>
      {meal ? (
        <DialogContent title={meal.text} description={meal.notes || undefined}>
          {meal.items.length ? (
            <ul className="mb-5 divide-y rounded-md border">
              {meal.items.map((it, i) => (
                <li key={i} className="flex items-baseline justify-between gap-3 px-3 py-2 text-body">
                  <span className="min-w-0">
                    {it.name}{it.quantity ? <span className="text-muted-foreground"> · {it.quantity}</span> : null}
                    <SourceTag source={it.source} className="ml-2" />
                  </span>
                  <span className="tabular shrink-0 text-caption text-muted-foreground">{fmtNum(it.kcal)} kcal · {fmtNum(it.protein_g)} g</span>
                </li>
              ))}
            </ul>
          ) : null}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Energía (kcal)"><Input inputMode="numeric" value={kcal} onChange={(e) => setKcal(e.target.value)} /></Field>
            <Field label="Proteína (g)"><Input inputMode="numeric" value={prot} onChange={(e) => setProt(e.target.value)} /></Field>
          </div>
          <p className="mt-2 text-caption text-subtle">Al corregirla, ese texto pasa a ser un alimento tuyo: la próxima vez sale con tus cifras.</p>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button onClick={() => run(() => api.put(`/meals/${meal.id}`, { kcal: Number(kcal), protein_g: Number(prot) }), 'Corrección guardada')} disabled={!valid} className="flex-1">Guardar corrección</Button>
            <Button variant="secondary" onClick={() => run(() => api.post(`/meals/${meal.id}/estimate`))}><RotateCw />Reestimar</Button>
            <Button variant="ghost" size="icon" aria-label="Borrar comida" onClick={() => run(() => api.del(`/meals/${meal.id}`))}><Trash2 /></Button>
          </div>
        </DialogContent>
      ) : null}
    </Dialog>
  )
}

function PersonalFoods() {
  const { data, reload } = useApi<Food[]>('/foods?personal=true')
  if (!data?.length) return null
  async function remove(f: Food) {
    try { await api.del(`/foods/${f.id}`); reload() } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') }
  }
  return (
    <Section title="Tus alimentos">
      <ul className="divide-y">
        {data.map((f) => (
          <li key={f.id} className="flex items-center gap-3 py-2">
            <span className="min-w-0 flex-1 truncate text-body">{f.name}</span>
            <span className="tabular shrink-0 text-caption text-muted-foreground">{fmtNum(f.kcal)} kcal · {fmtNum(f.protein_g)} g</span>
            <Button variant="ghost" size="icon" aria-label={`Borrar ${f.name}`} onClick={() => remove(f)}><Trash2 /></Button>
          </li>
        ))}
      </ul>
    </Section>
  )
}
