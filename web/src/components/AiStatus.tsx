import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import type { AiStatus } from '@/lib/types'
import { cn } from '@/lib/utils'

let cache: { at: number; data: AiStatus } | null = null

export function useAiStatus() {
  const [status, setStatus] = useState<AiStatus | null>(cache?.data ?? null)
  useEffect(() => {
    if (cache && Date.now() - cache.at < 60_000) return
    api.get<AiStatus>('/ai/status').then((d) => { cache = { at: Date.now(), data: d }; setStatus(d) }).catch(() => {})
  }, [])
  return status
}

export function AiStatusDot() {
  const s = useAiStatus()
  if (!s) return null
  const ok = s.enabled && s.available
  return (
    <span
      className="flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-caption text-muted-foreground"
      title={ok ? 'IA disponible' : `IA no disponible: ${s.detail}`}
    >
      <span className={cn('size-1.5 rounded-full', ok ? 'bg-good' : 'bg-warn')} aria-hidden />
      {ok ? 'IA' : 'Sin IA'}
    </span>
  )
}

export function AiUnavailableNote({ className }: { className?: string }) {
  const s = useAiStatus()
  if (!s || (s.enabled && s.available)) return null
  return (
    <div role="status" className={cn('flex items-start gap-2 rounded-md border px-3 py-2 text-caption text-muted-foreground', className)}>
      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-warn" aria-hidden />
      <span title={s.detail}>Sin IA ahora mismo. El plan funciona igual.</span>
    </div>
  )
}
