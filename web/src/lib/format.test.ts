import { describe, expect, it } from 'vitest'
import { addDays, daysUntil, fmtNum, weekStartISO } from './format'

describe('format', () => {
  it('fmtNum: coma decimal, sin separador en 4 cifras y guion si falta el dato', () => {
    expect(fmtNum(77.84, 1)).toBe('77,8')
    expect(fmtNum(2250)).toBe('2250')
    expect(fmtNum(null)).toBe('—')
    expect(fmtNum(undefined, 1)).toBe('—')
  })
  it('fechas ISO sin desfases de zona horaria', () => {
    expect(addDays('2027-03-28', 1)).toBe('2027-03-29') // cambio de hora en Madrid
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(weekStartISO('2026-12-06')).toBe('2026-11-30') // domingo → lunes anterior
    expect(daysUntil('2027-04-25', '2027-04-20')).toBe(5)
  })
})
