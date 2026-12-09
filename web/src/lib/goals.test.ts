import { describe, expect, it } from 'vitest'
import { goalProgress } from './goals'
import type { Goal } from './types'

const goal = (start: number | null, target: number | null, current: number | null) =>
  ({ metric_start: start, metric_target: target, metric_current: current }) as Goal

describe('goalProgress', () => {
  it('mide el avance en ambos sentidos (bajar peso, subir km)', () => {
    expect(goalProgress(goal(80, 72, 76))).toBe(50)
    expect(goalProgress(goal(0, 40, 10))).toBe(25)
  })
  it('se queda entre 0 y 100', () => {
    expect(goalProgress(goal(80, 72, 82))).toBe(0)
    expect(goalProgress(goal(80, 72, 70))).toBe(100)
  })
  it('sin datos no inventa un porcentaje', () => {
    expect(goalProgress(goal(80, 72, null))).toBeNull()
    expect(goalProgress(goal(null, 72, 75))).toBeNull()
  })
  it('origen igual a meta cuenta como conseguido', () => {
    expect(goalProgress(goal(72, 72, 72))).toBe(100)
  })
})
