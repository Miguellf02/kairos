import { MARK_MOMENT, MARK_RINGS, MARK_STROKE, MARK_VIEWBOX } from '@/art/mark.ts'
import { BRAND } from '@/brand.ts'
import { cn } from '@/lib/utils'

/** Símbolo: dos curvas de nivel hacia una cima, con el momento (en acento dentro de la app). */
export function Mark({ className, title, mono = false }: { className?: string; title?: string; mono?: boolean }) {
  const m = MARK_MOMENT
  return (
    <svg viewBox={`0 0 ${MARK_VIEWBOX} ${MARK_VIEWBOX}`} className={cn('size-6', className)} role={title ? 'img' : undefined} aria-hidden={title ? undefined : true}>
      {title && <title>{title}</title>}
      {MARK_RINGS.map((c) => (
        <circle key={c.r} cx={c.cx} cy={c.cy} r={c.r} fill="none" stroke="currentColor" strokeWidth={MARK_STROKE} />
      ))}
      <circle cx={m.cx} cy={m.cy} r={m.r} className={mono ? 'fill-current' : 'fill-accent'} />
    </svg>
  )
}

/** Símbolo + nombre en minúsculas. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2 text-foreground', className)}>
      <Mark className="size-5" />
      <span className="text-[17px] font-semibold leading-none tracking-[-0.045em] lowercase">{BRAND.name}</span>
    </span>
  )
}
