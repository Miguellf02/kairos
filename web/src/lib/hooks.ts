import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

// Datos ya pedidos para una ruta a la que se va a navegar (Hoy los pide antes de cambiar de día para
// que la transición anime el día nuevo, no un salto). useApi los usa una vez en vez de volver a pedirlos.
const primed = new Map<string, unknown>()
export function primeApi(path: string, data: unknown) { primed.set(path, data) }

export function useApi<T>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const seq = useRef(0)

  const reload = useCallback(async () => {
    if (!path) return
    const id = ++seq.current
    if (primed.has(path)) {
      setData(primed.get(path) as T); setError(null); setLoading(false)
      primed.delete(path)
      return
    }
    try {
      const d = await api.get<T>(path)
      if (id === seq.current) { setData(d); setError(null) }
    } catch (e) {
      if (id === seq.current) setError(e instanceof Error ? e.message : String(e))
    } finally {
      if (id === seq.current) setLoading(false)
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps])

  useEffect(() => { setLoading(true); void reload() }, [reload])
  return { data, setData, error, loading, reload }
}

export function usePolling(active: boolean, fn: () => void, ms = 2500) {
  const ref = useRef(fn)
  ref.current = fn
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => ref.current(), ms)
    return () => clearInterval(t)
  }, [active, ms])
}
