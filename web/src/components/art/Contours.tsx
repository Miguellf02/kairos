import { useMemo } from 'react'
import { contours } from '@/art/contours.ts'
import { daySeed } from '@/art/random.ts'
import { cn } from '@/lib/utils'

type Props = { seed?: number; width?: number; height?: number; className?: string; peaks?: number; rings?: number }

/** Líneas de contorno (guiño al running). Decorativo: aria-hidden. */
export function Contours({ seed = daySeed(), width = 800, height = 400, className, peaks, rings }: Props) {
  const paths = useMemo(() => contours({ width, height, seed, peaks, rings }), [width, height, seed, peaks, rings])
  return (
    <svg aria-hidden viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMid slice" className={cn('pointer-events-none', className)}>
      <g fill="none" stroke="currentColor" strokeWidth={1} vectorEffect="non-scaling-stroke">
        {paths.map((d, i) => (
          <path key={i} d={d} vectorEffect="non-scaling-stroke" opacity={0.35 + (i % 8) * 0.06} />
        ))}
      </g>
    </svg>
  )
}
