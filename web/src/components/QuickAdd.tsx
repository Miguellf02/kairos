import { useEffect, useState, type FormEvent } from 'react'
import { Dumbbell, Scale, Utensils, type LucideIcon } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { todayISO } from '@/lib/format'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/** Evento que avisa a las pantallas de que hay un registro nuevo (comida, peso o entreno). */
export const LOGGED_EVENT = 'kairos:logged'

/** Las pantallas que muestran datos del día se recargan cuando se registra algo desde «+». */
export function useOnLogged(fn: () => void) {
  useEffect(() => {
    window.addEventListener(LOGGED_EVENT, fn)
    return () => window.removeEventListener(LOGGED_EVENT, fn)
  }, [fn])
}

type Kind = 'meal' | 'weight' | 'workout'
const KINDS: { id: Kind; label: string; icon: LucideIcon }[] = [
  { id: 'meal', label: 'Comida', icon: Utensils },
  { id: 'weight', label: 'Peso', icon: Scale },
  { id: 'workout', label: 'Entreno', icon: Dumbbell },
]

/** Registro rápido: lo que antes estaba repartido por tres pantallas, en una hoja. */
export function QuickAdd({ onDone, initial = 'meal' }: { onDone: () => void; initial?: Kind }) {
  const [kind, setKind] = useState<Kind>(initial)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    const day = todayISO()
    const value = text.trim()
    if (!value) return
    setBusy(true)
    try {
      if (kind === 'meal') {
        await api.post('/meals', { text: value, day })
        toast.success('Comida apuntada')
      } else if (kind === 'weight') {
        const kg = Number(value.replace(',', '.'))
        if (!kg || kg < 30 || kg > 300) { toast.error('Peso no válido'); return }
        await api.post('/weights', { kg, day })
        toast.success(`${value.replace('.', ',')} kg apuntado`)
      } else {
        await api.post('/workouts', { text: value, day })
        toast.success('Entreno apuntado')
      }
      setText('')
      window.dispatchEvent(new Event(LOGGED_EVENT))
      onDone()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div role="tablist" aria-label="Qué registrar" className="grid grid-cols-3 gap-2">
        {KINDS.map((k) => (
          <button
            key={k.id}
            type="button"
            role="tab"
            aria-selected={kind === k.id}
            onClick={() => { setKind(k.id); setText('') }}
            className={cn(
              'flex flex-col items-center gap-1.5 rounded-lg border py-3 text-caption transition-colors',
              kind === k.id ? 'border-accent/50 bg-accent/10 text-foreground' : 'text-muted-foreground hover:bg-muted',
            )}
          >
            <k.icon className={cn('size-5', kind === k.id && 'text-accent')} strokeWidth={1.75} aria-hidden />
            {k.label}
          </button>
        ))}
      </div>
      {kind === 'weight' ? (
        <Input
          autoFocus
          aria-label="Peso de hoy (kg)"
          inputMode="decimal"
          placeholder="kg"
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="tabular h-14 text-center text-title"
        />
      ) : (
        <Textarea
          autoFocus
          aria-label={kind === 'meal' ? 'Qué has comido' : 'Qué has entrenado'}
          placeholder={kind === 'meal' ? '2 huevos, tostada y café con leche' : 'Rodaje 5 km en 32 min'}
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={3}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}
        />
      )}
      <Button type="submit" size="lg" className="h-12 w-full text-base" disabled={busy || !text.trim()}>Guardar</Button>
    </form>
  )
}
