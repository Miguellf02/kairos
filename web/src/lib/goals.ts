import type { Goal } from './types'

/** Progreso 0-100 de un objetivo con métrica; null si le falta algún dato. */
export function goalProgress(g: Goal): number | null {
  if (g.metric_start == null || g.metric_target == null || g.metric_current == null) return null
  const total = g.metric_target - g.metric_start
  if (total === 0) return 100
  return Math.max(0, Math.min(100, ((g.metric_current - g.metric_start) / total) * 100))
}
