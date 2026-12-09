// Aleatoriedad determinista para las ilustraciones: misma semilla, mismo dibujo.

/** PRNG mulberry32: rápido, 32 bits, suficiente para dibujar. */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Hash FNV-1a de un texto (p. ej. la fecha) → semilla. */
export function seedFrom(text: string): number {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return h >>> 0
}

/** Semilla del día (hora local): cada día el dibujo cambia un poco. */
export function daySeed(d: Date = new Date()): number {
  const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  return seedFrom(iso)
}

export const round = (x: number, p = 1): number => Math.round(x * 10 ** p) / 10 ** p
