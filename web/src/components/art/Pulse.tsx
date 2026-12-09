import { useMemo } from 'react'
import { pulse } from '@/art/pulse.ts'
import { daySeed } from '@/art/random.ts'
import { cn } from '@/lib/utils'

type Props = { seed?: number; width?: number; height?: number; className?: string }

/** Una línea en calma con un único latido: el momento. Decorativo: aria-hidden. */
export function Pulse({ seed = daySeed(), width = 400, height = 64, className }: Props) {
  const p = useMemo(() => pulse(width, height, seed), [width, height, seed])
  return (
    <svg aria-hidden viewBox={`0 0 ${width} ${height}`} className={cn('pointer-events-none', className)}>
      <path d={p.d} fill="none" stroke="currentColor" strokeWidth={1} vectorEffect="non-scaling-stroke" opacity={0.6} />
      <circle cx={p.peak.x} cy={p.peak.y} r={3} fill="var(--color-accent)" />
    </svg>
  )
}
