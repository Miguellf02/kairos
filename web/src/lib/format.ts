const TZ = 'Europe/Madrid'

export function todayISO(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: TZ }).format(new Date())
}

export function parseISO(d: string): Date {
  const [y, m, day] = d.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, day, 12))
}

export function addDays(d: string, n: number): string {
  const dt = parseISO(d)
  dt.setUTCDate(dt.getUTCDate() + n)
  return dt.toISOString().slice(0, 10)
}

export function fmtDay(d: string, opts: Intl.DateTimeFormatOptions = { weekday: 'long', day: 'numeric', month: 'long' }): string {
  return new Intl.DateTimeFormat('es-ES', { ...opts, timeZone: 'UTC' }).format(parseISO(d))
}

export function fmtShort(d: string): string {
  return fmtDay(d, { day: 'numeric', month: 'short' })
}

export function weekdayLetter(d: string): string {
  return fmtDay(d, { weekday: 'narrow' }).toUpperCase()
}

export function fmtNum(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined) return '—'
  return new Intl.NumberFormat('es-ES', { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(n)
}

export function daysUntil(d: string, from = todayISO()): number {
  return Math.round((parseISO(d).getTime() - parseISO(from).getTime()) / 86400000)
}

export function capitalize(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** Lunes de la semana de `d` (YYYY-MM-DD). */
export function weekStartISO(d: string): string {
  return addDays(d, -((parseISO(d).getUTCDay() + 6) % 7))
}

export function monthStartISO(d: string): string {
  return d.slice(0, 8) + '01'
}

export function addMonths(d: string, n: number): string {
  const dt = parseISO(monthStartISO(d))
  dt.setUTCMonth(dt.getUTCMonth() + n)
  return dt.toISOString().slice(0, 10)
}

/** Primer lunes y último domingo de la cuadrícula del mes de `d`. */
export function monthGrid(d: string): { start: string; end: string } {
  const first = monthStartISO(d)
  const last = addDays(addMonths(first, 1), -1)
  return { start: weekStartISO(first), end: addDays(weekStartISO(last), 6) }
}
