import { useState, type ReactNode } from 'react'
import { AlertTriangle, RotateCw } from 'lucide-react'
import { GridGlow } from '@/components/art/GridGlow'
import { Contours } from '@/components/art/Contours'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import type { FoodSource } from '@/lib/types'
import { cn } from '@/lib/utils'

type Art = 'grid' | 'contours' | 'none'

/** Cabecera de página: antetítulo en mono, título y acciones. El arte es decorativo y de fondo. */
export function PageHeader({ eyebrow, title, subtitle, actions, art = 'none', seed }: {
  eyebrow?: ReactNode
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
  art?: Art
  seed?: number
}) {
  return (
    <header className="relative mb-8 overflow-hidden">
      {art !== 'none' ? (
        <div className="absolute inset-0 -z-10 [mask-image:radial-gradient(closest-side,#000_35%,transparent)]" aria-hidden>
          {art === 'grid' ? <GridGlow seed={seed} className="h-full w-full text-border" /> : <Contours seed={seed} className="h-full w-full text-border" />}
        </div>
      ) : null}
      <div className={cn('flex flex-wrap items-end justify-between gap-4', art !== 'none' && 'py-6')}>
        <div className="min-w-0">
          {eyebrow ? <p className="font-mono text-caption uppercase tracking-[0.08em] text-subtle">{eyebrow}</p> : null}
          <h1 className="mt-1 text-2xl font-semibold tracking-[-0.03em] text-balance sm:text-display sm:tracking-[-0.04em]">{title}</h1>
          {subtitle ? <p className="mt-2 max-w-prose text-body text-muted-foreground">{subtitle}</p> : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </div>
    </header>
  )
}

/** Bloque con borde: título corto, descripción opcional y acciones a la derecha. */
export function Section({ title, description, actions, children, className, bodyClassName, id }: {
  title?: ReactNode
  description?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
  bodyClassName?: string
  id?: string
}) {
  const headingId = id ? `${id}-title` : undefined
  return (
    <section id={id} aria-labelledby={headingId} className={cn('animate-enter rounded-lg border bg-card', className)}>
      {title || actions ? (
        <div className="flex items-start justify-between gap-3 px-5 pb-3 pt-4">
          <div className="min-w-0 flex-1">
            {title ? <h2 id={headingId} className="text-body font-medium">{title}</h2> : null}
            {description ? <p className="mt-0.5 text-caption text-muted-foreground">{description}</p> : null}
          </div>
          {actions ? <div className="flex max-w-[55%] shrink-0 items-center justify-end gap-1 text-right">{actions}</div> : null}
        </div>
      ) : null}
      <div className={cn('px-5 pb-5', !title && !actions && 'pt-5', bodyClassName)}>{children}</div>
    </section>
  )
}

/** Cifra con etiqueta. `hint` va en gris debajo. */
export function Stat({ label, value, unit, hint, className }: { label: ReactNode; value: ReactNode; unit?: string; hint?: ReactNode; className?: string }) {
  return (
    <div className={cn('min-w-0', className)}>
      <p className="text-caption text-muted-foreground">{label}</p>
      <p className="tabular mt-1 text-title font-semibold tracking-[-0.02em]">
        {value}
        {unit ? <span className="ml-1 text-body font-normal text-muted-foreground">{unit}</span> : null}
      </p>
      {hint ? <p className="mt-0.5 text-caption text-subtle">{hint}</p> : null}
    </div>
  )
}

/** Estado vacío: qué falta y qué hacer. Nunca datos inventados. */
export function EmptyState({ title, children, action, className }: { title: string; children?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn('animate-enter flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center', className)}>
      <p className="text-body font-medium">{title}</p>
      {children ? <p className="max-w-sm text-caption text-muted-foreground">{children}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  )
}

export function ErrorState({ message, onRetry, className }: { message: string; onRetry?: () => void; className?: string }) {
  return (
    <div role="alert" className={cn('flex items-start gap-3 rounded-lg border border-bad/30 bg-bad/5 px-4 py-3', className)}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-bad" strokeWidth={1.75} aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="text-body">No se ha podido cargar.</p>
        <p className="mt-0.5 break-words text-caption text-muted-foreground">{message}</p>
      </div>
      {onRetry ? (
        <Button variant="ghost" size="sm" onClick={onRetry}><RotateCw />Reintentar</Button>
      ) : null}
    </div>
  )
}

/** Esqueleto de página genérico: cabecera y N bloques. */
export function PageSkeleton({ blocks = 3 }: { blocks?: number }) {
  return (
    <div aria-busy="true" aria-label="Cargando" className="space-y-6">
      <div className="space-y-2">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-9 w-64" />
      </div>
      {Array.from({ length: blocks }, (_, i) => <Skeleton key={i} className={cn('w-full', i === 0 ? 'h-48' : 'h-32')} />)}
    </div>
  )
}

const SOURCE_LABEL: Record<FoodSource, string> = {
  db: 'BD · estimado',
  personal: 'Tuyo',
  ai: 'IA · estimado',
}

/** Origen de una cifra de comida, en gris: nunca se presenta una estimación como dato exacto. */
export function SourceTag({ source, className }: { source: FoodSource | undefined; className?: string }) {
  if (!source) return null
  return <span className={cn('font-mono text-caption text-subtle', className)}>{SOURCE_LABEL[source]}</span>
}

/** Medidor de puntuación 0-100. El tramo ≥80 (día hecho) se marca con una muesca. */
export function ScoreMeter({ score, className, label = 'Puntuación del día' }: { score: number; className?: string; label?: string }) {
  const pct = Math.max(0, Math.min(100, score))
  return (
    <div className={cn('relative h-2 w-full rounded-full bg-muted', className)} role="meter" aria-label={label} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn('h-full rounded-full transition-[width] duration-700', pct >= 80 ? 'bg-foreground' : 'bg-foreground/50')} style={{ width: `${pct}%` }} />
      <span className="absolute -top-1 h-4 w-px bg-accent" style={{ left: '80%' }} aria-hidden />
    </div>
  )
}

/** Hueco vacío de un gráfico: misma altura aproximada para que la tarjeta no cambie de tamaño. */
export function ChartEmpty({ children = 'Aún no hay datos en este rango.' }: { children?: ReactNode }) {
  return <div className="flex h-40 items-center justify-center text-center text-sm text-subtle">{children}</div>
}

/** Texto largo recortado a `lines` líneas; al tocarlo se abre entero. Para lo que escribe la IA. */
export function Clamp({ children, lines = 3, className }: { children: string; lines?: 2 | 3 | 4; className?: string }) {
  const [open, setOpen] = useState(false)
  const clamp = { 2: 'line-clamp-2', 3: 'line-clamp-3', 4: 'line-clamp-4' }[lines]
  if (children.length < lines * 45) return <span className={className}>{children}</span>
  return (
    <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className={cn('block w-full text-left', className)}>
      <span className={cn('block', !open && clamp)}>{children}</span>
      {!open ? <span className="mt-0.5 block text-caption text-subtle">Ver más</span> : null}
    </button>
  )
}
