// Marca en un solo sitio (espejo de src/kairos/brand.py; un test comprueba que coinciden).
// Cambiar de marca = cambiar este archivo + brand.py y volver a generar los assets
// (`node scripts/brand.ts`).
export const BRAND = {
  name: 'Kairos',
  slug: 'kairos',
  tagline: 'Hoy toca.',
  description: 'Objetivos, entreno y nutrición: lo que toca hoy para llegar a lo que quieres.',
  accent: '#E8A33D',
  background: '#0A0A0A',
} as const
