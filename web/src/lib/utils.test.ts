import { describe, expect, it } from 'vitest'
import { cn } from './utils'

describe('cn', () => {
  it('conserva el tamaño propio al juntarlo con un color', () => {
    expect(cn('text-body', 'text-muted-foreground')).toBe('text-body text-muted-foreground')
    expect(cn('text-caption text-subtle', 'text-good')).toBe('text-caption text-good')
  })
  it('un tamaño sustituye a otro', () => {
    expect(cn('text-body', 'text-lead')).toBe('text-lead')
  })
})
