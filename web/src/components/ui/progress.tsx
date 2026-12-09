import { cn } from '@/lib/utils'

export function Progress({ value, className, tone = 'default', label }: { value: number; className?: string; tone?: 'default' | 'good' | 'warn' | 'bad'; label?: string }) {
  const pct = Math.max(0, Math.min(100, value))
  const color = { default: 'bg-foreground', good: 'bg-good', warn: 'bg-warn', bad: 'bg-bad' }[tone]
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-muted', className)} role="progressbar" aria-label={label} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn('h-full rounded-full transition-[width] duration-700', color)} style={{ width: `${pct}%` }} />
    </div>
  )
}
