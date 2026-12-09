import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Sparkline } from './Sparkline'

const series = (avgs: number[]) => ({
  points: avgs.map((avg7, i) => ({ date: `2026-12-0${i + 1}`, kg: avg7, avg7 })),
  current_avg7: avgs.at(-1) ?? null, rate_kg_week: null, start_kg: 80, target_kg: 72,
})

describe('Sparkline', () => {
  it('con menos de dos puntos no dibuja nada', () => {
    expect(render(<Sparkline data={series([78])} />).container).toBeEmptyDOMElement()
  })
  it('dibuja la tendencia con un punto por día, del más alto al más bajo', () => {
    const { container } = render(<Sparkline data={series([79, 78.5, 78])} height={48} />)
    const d = container.querySelector('path')?.getAttribute('d') ?? ''
    const ys = [...d.matchAll(/[ML][\d.]+,([\d.]+)/g)].map((m) => Number(m[1]))
    expect(ys).toHaveLength(3)
    expect(ys[0]).toBeLessThan(ys[2]!) // más peso = más arriba en el SVG
  })
})
