import { useEffect, useState } from 'react'
import { Loader2, Telescope } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useApi } from '@/lib/hooks'
import type { Goal, StrategyReview } from '@/lib/types'
import { seedFrom } from '@/art/random'
import { fmtDay } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Clamp, EmptyState, PageHeader, Section } from '@/components/ui/page'

const STATUS: Record<string, [string, 'good' | 'warn' | 'bad' | 'default']> = {
  on_track: ['En camino', 'good'],
  at_risk: ['En riesgo', 'warn'],
  off_track: ['Desviado', 'bad'],
  unknown: ['Sin datos', 'default'],
}

export default function FuturePage() {
  const { data, reload } = useApi<{ vision: string; reviews: StrategyReview[]; goals: Goal[] }>('/future')
  const [vision, setVision] = useState('')
  const [saving, setSaving] = useState(false)
  const [running, setRunning] = useState(false)
  useEffect(() => { if (data) setVision(data.vision) }, [data])

  async function save() {
    setSaving(true)
    try { await api.put('/future/vision', { vision }); toast.success('Visión guardada'); reload() }
    catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setSaving(false) }
  }
  async function run() {
    setRunning(true)
    try { await api.post('/agents/strategist/run'); toast.success('Revisión semanal lista'); reload() }
    catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setRunning(false) }
  }

  const latest = data?.reviews[0]
  return (
    <div>
      <PageHeader
        art="contours"
        seed={seedFrom('futuro')}
        eyebrow="Futuro"
        title="Hacia dónde vas"
        actions={<Button variant="secondary" onClick={run} disabled={running} aria-label="Revisar ahora">{running ? <Loader2 className="animate-spin" /> : <Telescope />}<span className="hidden sm:inline">Revisar ahora</span></Button>}
      />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <Section className="order-2 self-start lg:order-none lg:col-span-2" title="Tu visión" description="1, 3 y 5 años">
          <div className="space-y-3">
            <Textarea aria-label="Tu visión" rows={6} value={vision} onChange={(e) => setVision(e.target.value)} placeholder="Dónde quieres estar en unos años: trabajo, carreras, salud…" />
            <Button onClick={save} disabled={saving || vision === data?.vision} className="w-full">Guardar visión</Button>
            {data?.goals.length ? (
              <div className="border-t pt-3">
                <p className="mb-2 text-caption text-subtle">Objetivos a largo plazo</p>
                <ul className="space-y-1 text-body text-muted-foreground">{data.goals.map((g) => <li key={g.id}>{g.title}</li>)}</ul>
              </div>
            ) : null}
          </div>
        </Section>
        <div className="order-1 space-y-6 lg:order-none lg:col-span-3">
          {!latest ? (
            <EmptyState title="Aún no hay revisiones">La primera llega el domingo. También puedes pulsar «Revisar ahora».</EmptyState>
          ) : (
            <Section
              title="Revisión semanal"
              description={`Semana del ${fmtDay(latest.week_start, { day: 'numeric', month: 'short' })} · ${latest.content.author === 'ai' ? 'IA, cifras verificadas' : 'plantilla'}`}
            >
              <div className="space-y-5 text-body">
                {latest.content.summary ? <Clamp lines={4} className="leading-relaxed">{latest.content.summary}</Clamp> : null}
                <ReviewList title="Carrera" items={latest.content.career} />
                {latest.content.goals_review?.length ? (
                  <div>
                    <p className="mb-2 text-caption font-medium text-muted-foreground">Objetivos</p>
                    <ul className="space-y-2">
                      {latest.content.goals_review.map((g, i) => (
                        <li key={i} className="rounded-md border p-3">
                          <div className="flex items-center justify-between gap-2"><span className="min-w-0 font-medium">{g.goal}</span><Badge className="shrink-0" variant={STATUS[g.status]?.[1] ?? 'default'}>{STATUS[g.status]?.[0] ?? g.status}</Badge></div>
                          <Clamp lines={2} className="mt-1 text-caption text-muted-foreground">{g.comment}</Clamp>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                <ReviewList title="Próximos pasos" items={latest.content.next_steps} />
                <ReviewList title="Riesgos" items={latest.content.risks} />
                <ReviewList title="Preguntas para ti" items={latest.content.questions} />
              </div>
            </Section>
          )}
          {data && data.reviews.length > 1 ? (
            <details className="text-body">
              <summary className="cursor-pointer text-caption text-muted-foreground">Revisiones anteriores</summary>
              <ul className="mt-3 space-y-3">
                {data.reviews.slice(1).map((r) => (
                  <li key={r.id} className="rounded-md border p-3"><p className="text-caption text-subtle">{fmtDay(r.week_start, { day: 'numeric', month: 'long' })}</p><Clamp lines={3} className="mt-1 text-muted-foreground">{r.content.summary ?? ''}</Clamp></li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      </div>
    </div>
  )
}

function ReviewList({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null
  return (
    <div>
      <p className="mb-2 text-caption font-medium text-muted-foreground">{title}</p>
      <ul className="space-y-1.5">{items.map((t, i) => <li key={i} className="flex gap-2"><span className="text-subtle">—</span><Clamp lines={2} className="min-w-0 flex-1">{t}</Clamp></li>)}</ul>
    </div>
  )
}
