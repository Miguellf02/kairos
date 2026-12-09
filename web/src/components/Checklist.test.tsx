import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import type { DayCompliance } from '@/lib/types'
import { Checklist, nextState, splitLabel } from './Checklist'

const day: DayCompliance = {
  date: '2026-12-03', done: 0, total: 2, ratio: 0, score: 0, is_done_day: false,
  items: [
    { item_id: 1, label: 'Dormir 7 h', kind: 'manual', done: null, source: 'none', weight: 1 },
    { item_id: 2, label: 'Entreno', kind: 'training', done: true, source: 'manual', weight: 3 },
  ],
}

describe('Checklist', () => {
  it('un toque marca el ítem al momento y guarda lo que devuelve el servidor', async () => {
    const saved: DayCompliance = { ...day, score: 40 }
    const put = vi.spyOn(api, 'put').mockResolvedValue(saved)
    const onChange = vi.fn()
    render(<Checklist data={day} onChange={onChange} />)

    await userEvent.click(screen.getByRole('button', { name: /^Dormir 7 h/ }))

    expect(put).toHaveBeenCalledWith('/check/2026-12-03/1', { done: true })
    const optimistic = onChange.mock.calls[0]?.[0] as DayCompliance
    expect(optimistic.items[0]).toMatchObject({ done: true, source: 'manual' })
    expect(onChange).toHaveBeenLastCalledWith(saved)
  })

  it('tocar otra vez la marca manual la quita', async () => {
    const put = vi.spyOn(api, 'put').mockResolvedValue(day)
    render(<Checklist data={day} onChange={() => {}} />)
    const done = screen.getByRole('button', { name: /^Entreno/ })
    expect(done).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(done)
    expect(put).toHaveBeenCalledWith('/check/2026-12-03/2', { done: null })
  })

  it('un automático hecho pasa a no hecho al tocarlo', () => {
    expect(nextState({ ...day.items[1]!, source: 'auto' })).toBe(false)
    expect(nextState({ ...day.items[1]!, done: false, source: 'auto' })).toBe(true)
  })

  it('si el servidor falla, vuelve al estado anterior', async () => {
    vi.spyOn(api, 'put').mockRejectedValue(new Error('caído'))
    const onChange = vi.fn()
    render(<Checklist data={day} onChange={onChange} />)
    await userEvent.click(screen.getByRole('button', { name: /^Dormir 7 h/ }))
    expect(onChange).toHaveBeenLastCalledWith(day)
  })

  it('muestra la racha y en modo lectura no deja marcar', () => {
    render(<Checklist data={day} onChange={() => {}} readOnly streaks={{ 2: 5 }} />)
    expect(screen.getByText('5d')).toBeInTheDocument()
    for (const b of screen.getAllByRole('button')) expect(b).toBeDisabled()
  })

  it('separa el detalle entre paréntesis', () => {
    expect(splitLabel('Proteína alcanzada (~140-155 g)')).toEqual(['Proteína alcanzada', '~140-155 g'])
    expect(splitLabel('0 alcohol')).toEqual(['0 alcohol', ''])
  })
})
