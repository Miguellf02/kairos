import { Check, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { CheckItem, DayCompliance } from '@/lib/types'
import { cn } from '@/lib/utils'

/** Siguiente estado al tocar la fila: pendiente → hecho → (si era manual) pendiente.
 *  Un automático en «hecho» pasa a «no hecho» manual: así se corrige lo que el motor dio por bueno. */
export function nextState(item: CheckItem): boolean | null {
  if (item.done === true) return item.source === 'manual' ? null : false
  if (item.done === false && item.source === 'manual') return null
  return true
}

/** «Proteína alcanzada (~140-155 g)» → [«Proteína alcanzada», «~140-155 g»]: el detalle va debajo, pequeño. */
export function splitLabel(label: string): [string, string] {
  const m = /^(.*?)\s*\(([^)]*)\)\s*$/.exec(label)
  return m && m[1] ? [m[1], m[2] ?? ''] : [label, '']
}

export function Checklist({ data, onChange, readOnly, streaks }: {
  data: DayCompliance
  onChange: (d: DayCompliance) => void
  readOnly?: boolean
  streaks?: Record<string, number>
}) {
  async function set(item: CheckItem) {
    const next = nextState(item)
    const optimistic: DayCompliance = {
      ...data,
      items: data.items.map((i) => (i.item_id === item.item_id ? { ...i, done: next, source: next === null ? 'none' : 'manual' } : i)),
    }
    onChange(optimistic)
    try {
      onChange(await api.put<DayCompliance>(`/check/${data.date}/${item.item_id}`, { done: next }))
    } catch (e) {
      onChange(data)
      toast.error(e instanceof Error ? e.message : 'No se pudo guardar')
    }
  }

  return (
    <ul className="space-y-1.5">
      {data.items.map((item) => {
        const streak = streaks?.[String(item.item_id)] ?? 0
        return (
          <li key={item.item_id} data-testid="check-item">
            <button
              type="button"
              disabled={readOnly}
              onClick={() => void set(item)}
              aria-pressed={item.done === true}
              data-state={item.done === true ? 'done' : item.done === false ? 'missed' : 'pending'}
              className={cn(
                'flex min-h-12 w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-[background-color,transform] duration-150 active:scale-[0.99] disabled:opacity-60',
                item.done === true ? 'bg-good/10' : 'bg-muted/60 hover:bg-muted',
              )}
            >
              <span
                className={cn(
                  'flex size-7 shrink-0 items-center justify-center rounded-full border-2 transition-colors',
                  item.done === true ? 'border-good bg-good text-background' : item.done === false ? 'border-bad/60 text-bad' : 'border-input',
                )}
                aria-hidden
              >
                <span key={String(item.done)} className={cn('flex', item.done !== null && 'pop')}>
                  {item.done === true ? <Check className="size-4" strokeWidth={3} /> : item.done === false ? <X className="size-4" strokeWidth={3} /> : null}
                </span>
              </span>
              <span className="min-w-0 flex-1">
                <span className={cn('block text-body', item.done === true && 'text-muted-foreground')} data-testid="check-label">{splitLabel(item.label)[0]}</span>
                {splitLabel(item.label)[1] ? <span className="block text-caption text-subtle">{splitLabel(item.label)[1]}</span> : null}
              </span>
              {item.source === 'auto' ? <span className="text-caption text-subtle">auto</span> : null}
              {streak > 1 ? <span className="tabular shrink-0 font-mono text-caption text-accent" title="Días seguidos">{streak}d</span> : null}
            </button>
          </li>
        )
      })}
    </ul>
  )
}
