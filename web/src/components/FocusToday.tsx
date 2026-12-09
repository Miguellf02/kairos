import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Check, Lock } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { FocusBlock, FocusStatus, FocusToday } from '@/lib/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Section } from '@/components/ui/page'
import { cn } from '@/lib/utils'

export type Outcome = 'done' | 'partial' | 'missed'

export const STATUS: Record<FocusStatus, { label: string; className: string }> = {
  pending: { label: 'Pendiente', className: 'text-muted-foreground' },
  done: { label: 'Hecho', className: 'text-good' },
  partial: { label: 'A medias', className: 'text-accent' },
  missed: { label: 'No hecho', className: 'text-bad' },
  cut: { label: 'Recortado', className: 'text-subtle line-through' },
}

/** Marca un bloque. Lo que no se hace se reparte solo; los cambios salen en un aviso. */
export async function markBlock(id: number, outcome: Outcome, remaining?: number): Promise<string[]> {
  const r = await api.post<{ changes: string[] }>(`/focus/blocks/${id}/outcome`, { outcome, remaining_min: remaining ?? null })
  if (r.changes.length) toast(r.changes.join(' · '))
  else toast.success(outcome === 'done' ? 'Hecho' : 'Apuntado')
  return r.changes
}

/** Botones Hecho / A medias / No. "A medias" pregunta cuántos minutos faltan. */
export function OutcomeButtons({ block, onDone }: { block: FocusBlock; onDone: () => void }) {
  const [partial, setPartial] = useState(false)
  const [left, setLeft] = useState(String(Math.round(block.minutes / 2)))
  const [busy, setBusy] = useState(false)

  async function go(outcome: Outcome) {
    setBusy(true)
    try {
      await markBlock(block.id, outcome, outcome === 'partial' ? Number(left) || 0 : undefined)
      onDone()
    } catch (e) { toast.error(e instanceof Error ? e.message : 'Error') } finally { setBusy(false) }
  }

  if (partial) {
    return (
      <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); void go('partial') }}>
        <Input aria-label="Minutos que faltan" inputMode="numeric" className="h-9 w-20" value={left} onChange={(e) => setLeft(e.target.value.replace(/\D/g, ''))} autoFocus />
        <span className="text-caption text-muted-foreground">min faltan</span>
        <Button size="sm" disabled={busy}>Guardar</Button>
        <Button size="sm" variant="ghost" type="button" onClick={() => setPartial(false)}>Cancelar</Button>
      </form>
    )
  }
  return (
    <div className="flex gap-2">
      <Button size="sm" disabled={busy} onClick={() => go('done')}><Check />Hecho</Button>
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => setPartial(true)}>A medias</Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => go('missed')}>No</Button>
    </div>
  )
}

export function BlockRow({ block, onClick, children }: { block: FocusBlock; onClick?: () => void; children?: React.ReactNode }) {
  const st = STATUS[block.status]
  const body = (
    <>
      <span className="tabular w-10 shrink-0 font-mono text-caption text-accent">{block.minutes}'</span>
      <span className="min-w-0 flex-1">
        <span className={cn('block text-body font-medium', block.status === 'cut' && 'text-subtle line-through')}>
          {block.title}{block.protected ? <Lock className="ml-1.5 inline size-3 text-subtle" aria-label="Protegido" /> : null}
        </span>
        {block.deliverable ? <span className="mt-0.5 block text-caption text-muted-foreground">{block.deliverable}</span> : null}
        {block.status !== 'pending' ? <span className={cn('mt-0.5 block text-caption', st.className)}>{st.label}{block.note ? ` · ${block.note}` : ''}</span> : null}
        {block.moved_from ? <span className="mt-0.5 block text-caption text-subtle">Movido del {Number(block.moved_from.slice(8))}</span> : null}
      </span>
    </>
  )
  return (
    <div className="py-2">
      {onClick ? <button type="button" onClick={onClick} className="flex w-full items-start gap-3 rounded-md text-left hover:bg-muted/50">{body}</button> : <div className="flex items-start gap-3">{body}</div>}
      {children ? <div className="mt-2 pl-[3.25rem]">{children}</div> : null}
    </div>
  )
}

/** Tarjeta de Hoy: cuenta atrás, bloque del día y marcarlo. */
export function FocusTodayCard({ data, onChange }: { data: FocusToday; onChange: () => void }) {
  return (
    <Section
      title={data.countdown || data.title}
      actions={<Link to="/foco" className="flex items-center gap-1 text-caption text-muted-foreground hover:text-foreground">Foco <ArrowRight className="size-3" aria-hidden /></Link>}
    >
      {data.note ? <p className="text-body">{data.note}</p> : null}
      {data.active && !data.blocks.length && !data.note ? <p className="text-caption text-muted-foreground">Hoy no hay bloque.</p> : null}
      <div className="divide-y">
        {data.blocks.map((b) => (
          <BlockRow key={b.id} block={b}>{b.status === 'pending' ? <OutcomeButtons block={b} onDone={onChange} /> : null}</BlockRow>
        ))}
      </div>
    </Section>
  )
}
