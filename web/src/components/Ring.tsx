import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** Anillo de progreso: se cierra al 100 %. La cifra va dentro; la etiqueta, debajo. */
export function Ring({ value, max, label, children, tone = 'accent', size = 84, onClick }: {
  value: number
  max: number
  label: string
  children: ReactNode
  tone?: 'accent' | 'good' | 'run' | 'protein'
  size?: number
  onClick?: () => void
}) {
  const stroke = 7
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const pct = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0
  const color = { accent: 'text-accent', good: 'text-good', run: 'text-run', protein: 'text-protein' }[tone]
  const done = max > 0 && value >= max
  const Tag = onClick ? 'button' : 'div'
  return (
    <Tag
      {...(onClick ? { type: 'button' as const, onClick } : {})}
      className={cn('flex flex-col items-center gap-2', onClick && 'transition-transform active:scale-95')}
    >
      <span className="relative grid place-items-center" style={{ width: size, height: size }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" aria-hidden>
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-muted" />
          <circle
            cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} strokeLinecap="round"
            stroke="currentColor" className={cn(done ? 'text-good' : color, 'transition-[stroke-dashoffset] duration-700 ease-out')}
            strokeDasharray={c} strokeDashoffset={c * (1 - pct)}
          />
        </svg>
        <span className="tabular absolute inset-0 grid place-items-center text-lead font-semibold leading-none">{children}</span>
      </span>
      <span className="text-caption text-muted-foreground">{label}</span>
    </Tag>
  )
}
