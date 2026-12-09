import { useId, useMemo } from 'react'
import { gridGlow } from '@/art/grid.ts'
import { daySeed } from '@/art/random.ts'
import { cn } from '@/lib/utils'

type Props = { seed?: number; width?: number; height?: number; cell?: number; className?: string }

/** Rejilla fina con un punto de luz en un cruce. Decorativo: aria-hidden. */
export function GridGlow({ seed = daySeed(), width = 800, height = 320, cell = 24, className }: Props) {
  const id = useId().replace(/:/g, '')
  const g = useMemo(() => gridGlow(width, height, seed, cell), [width, height, seed, cell])
  return (
    <svg aria-hidden viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMid slice" className={cn('pointer-events-none', className)}>
      <defs>
        <pattern id={`grid-${id}`} width={g.cell} height={g.cell} patternUnits="userSpaceOnUse">
          <path d={`M${g.cell} 0H0V${g.cell}`} fill="none" stroke="currentColor" strokeWidth={0.5} opacity={0.5} />
        </pattern>
        <radialGradient id={`glow-${id}`} cx={g.glow.x} cy={g.glow.y} r={g.glow.r} gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="var(--color-accent)" stopOpacity={0.16} />
          <stop offset="1" stopColor="var(--color-accent)" stopOpacity={0} />
        </radialGradient>
        <radialGradient id={`fade-${id}`} cx={g.glow.x} cy={g.glow.y} r={g.glow.r * 1.4} gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fff" stopOpacity={1} />
          <stop offset="1" stopColor="#fff" stopOpacity={0} />
        </radialGradient>
        <mask id={`mask-${id}`}>
          <rect width={width} height={height} fill={`url(#fade-${id})`} />
        </mask>
      </defs>
      <rect width={width} height={height} fill={`url(#grid-${id})`} mask={`url(#mask-${id})`} />
      <rect width={width} height={height} fill={`url(#glow-${id})`} />
      <rect x={g.dot.x - 2} y={g.dot.y - 2} width={4} height={4} fill="var(--color-accent)" />
    </svg>
  )
}
