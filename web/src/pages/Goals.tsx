import { useState } from 'react'
import { Archive, Pencil, Plus, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type { Goal, Horizon } from '@/lib/types'
import { daysUntil, fmtNum, fmtShort } from '@/lib/format'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Progress } from '@/components/ui/progress'
import { PageHeader } from '@/components/ui/page'
import { goalProgress } from '@/lib/goals'

const HORIZONS: { key: Horizon; label: string; hint: string }[] = [
  { key: 'main', label: 'Principales', hint: 'Los 3 que mandan ahora mismo' },
  { key: 'short', label: 'Corto plazo', hint: 'Semanas' },
  { key: 'long', label: 'Largo plazo', hint: 'Años' },
]

type Draft = Omit<Goal, 'id' | 'position' | 'archived'> & { id?: number }
const EMPTY: Draft = { title: '', description: '', horizon: 'main', deadline: null, metric_name: null, metric_unit: null, metric_start: null, metric_target: null, metric_current: null }

export default function GoalsPage() {
  const { data, reload } = useApi<Goal[]>('/goals')
  const [draft, setDraft] = useState<Draft | null>(null)

  async function save() {
    if (!draft) return
    const body = { ...draft, archived: false }
    try {
      if (draft.id) await api.put(`/goals/${draft.id}`, body)
      else await api.post('/goals', body)
      setDraft(null)
      reload()
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') }
  }
  async function archive(g: Goal) {
    await api.put(`/goals/${g.id}`, { ...g, archived: true })
    toast.success('Objetivo archivado')
    reload()
  }
  async function remove(g: Goal) {
    if (!confirm(`¿Borrar "${g.title}"?`)) return
    await api.del(`/goals/${g.id}`)
    reload()
  }

  return (
    <div>
      <PageHeader eyebrow="Objetivos" title="Lo que persigues" actions={<Button onClick={() => setDraft({ ...EMPTY })}><Plus />Nuevo</Button>} />
      <div className="space-y-10">
        {HORIZONS.map((h) => {
          const goals = (data ?? []).filter((g) => g.horizon === h.key)
          return (
            <section key={h.key}>
              <div className="mb-3 flex items-baseline gap-2">
                <h2 className="text-sm font-medium">{h.label}</h2>
                <span className="text-xs text-subtle">{h.hint}</span>
              </div>
              {goals.length === 0 ? <p className="rounded-lg border border-dashed px-4 py-6 text-center text-caption text-subtle">Nada aquí todavía.</p> : (
                <div className="grid gap-3 sm:grid-cols-2">
                  {goals.map((g) => {
                    const p = goalProgress(g)
                    const left = g.deadline ? daysUntil(g.deadline) : null
                    return (
                      <Card key={g.id} className="group flex flex-col p-4">
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="text-sm font-medium leading-snug">{g.title}</h3>
                          <div className="flex shrink-0">
                            <Button variant="ghost" size="icon" aria-label={`Editar ${g.title}`} onClick={() => setDraft({ ...g })}><Pencil /></Button>
                            <Button variant="ghost" size="icon" aria-label={`Archivar ${g.title}`} onClick={() => archive(g)}><Archive /></Button>
                            <Button variant="ghost" size="icon" aria-label={`Borrar ${g.title}`} onClick={() => remove(g)}><Trash2 /></Button>
                          </div>
                        </div>
                        {g.description ? <p className="mt-1 text-xs text-muted-foreground">{g.description}</p> : null}
                        <div className="mt-auto space-y-2 pt-3">
                          {p !== null ? (
                            <>
                              <div className="tabular flex justify-between text-xs text-muted-foreground">
                                <span>{g.metric_name}: {fmtNum(g.metric_current, 1)} {g.metric_unit}</span>
                                <span>{fmtNum(g.metric_start, 1)} → {fmtNum(g.metric_target, 1)}</span>
                              </div>
                              <Progress value={p} label={`${g.title}: ${Math.round(p)} %`} />
                            </>
                          ) : null}
                          {g.deadline ? (
                            <p className="text-xs text-subtle">{fmtShort(g.deadline)} · {left !== null && left >= 0 ? `quedan ${left} días` : 'fecha pasada'}</p>
                          ) : null}
                        </div>
                      </Card>
                    )
                  })}
                </div>
              )}
            </section>
          )
        })}
      </div>

      <Dialog open={!!draft} onOpenChange={(o) => !o && setDraft(null)}>
        {draft ? (
          <DialogContent title={draft.id ? 'Editar objetivo' : 'Nuevo objetivo'}>
            <div className="space-y-4">
              <Field label="Título"><Input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></Field>
              <Field label="Descripción"><Textarea value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Horizonte">
                  <Select value={draft.horizon} onChange={(e) => setDraft({ ...draft, horizon: e.target.value as Horizon })}>
                    <option value="main">Principal</option><option value="short">Corto plazo</option><option value="long">Largo plazo</option>
                  </Select>
                </Field>
                <Field label="Fecha límite"><Input type="date" value={draft.deadline ?? ''} onChange={(e) => setDraft({ ...draft, deadline: e.target.value || null })} /></Field>
              </div>
              <details className="rounded-md border px-3 py-2" open={draft.metric_name !== null}>
                <summary className="cursor-pointer text-xs text-muted-foreground">Métrica (opcional)</summary>
                <div className="mt-3 grid grid-cols-2 gap-3 pb-1">
                  <Field label="Nombre"><Input value={draft.metric_name ?? ''} onChange={(e) => setDraft({ ...draft, metric_name: e.target.value || null })} placeholder="Peso" /></Field>
                  <Field label="Unidad"><Input value={draft.metric_unit ?? ''} onChange={(e) => setDraft({ ...draft, metric_unit: e.target.value || null })} placeholder="kg" /></Field>
                  <Field label="Inicio"><NumInput v={draft.metric_start} on={(v) => setDraft({ ...draft, metric_start: v })} /></Field>
                  <Field label="Objetivo"><NumInput v={draft.metric_target} on={(v) => setDraft({ ...draft, metric_target: v })} /></Field>
                  <Field label="Actual"><NumInput v={draft.metric_current} on={(v) => setDraft({ ...draft, metric_current: v })} /></Field>
                </div>
              </details>
              <Button className="w-full" onClick={save} disabled={!draft.title.trim()}>Guardar</Button>
            </div>
          </DialogContent>
        ) : null}
      </Dialog>
    </div>
  )
}

function NumInput({ v, on }: { v: number | null; on: (v: number | null) => void }) {
  return <Input inputMode="decimal" value={v ?? ''} onChange={(e) => { const s = e.target.value.replace(',', '.'); on(s === '' || isNaN(Number(s)) ? null : Number(s)) }} />
}
