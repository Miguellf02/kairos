import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ScoreMeter, SourceTag } from './page'

describe('SourceTag', () => {
  it('dice de dónde sale cada cifra', () => {
    const { rerender } = render(<SourceTag source="db" />)
    expect(screen.getByText('BD · estimado')).toBeInTheDocument()
    rerender(<SourceTag source="personal" />)
    expect(screen.getByText('Tuyo')).toBeInTheDocument()
    rerender(<SourceTag source="ai" />)
    expect(screen.getByText('IA · estimado')).toBeInTheDocument()
  })
  it('sin origen no pinta nada', () => {
    const { container } = render(<SourceTag source={undefined} />)
    expect(container).toBeEmptyDOMElement()
  })
})

describe('ScoreMeter', () => {
  it('expone la puntuación a lectores de pantalla y la limita a 0-100', () => {
    render(<ScoreMeter score={112} />)
    const meter = screen.getByRole('meter', { name: 'Puntuación del día' })
    expect(meter).toHaveAttribute('aria-valuenow', '100')
  })
})
