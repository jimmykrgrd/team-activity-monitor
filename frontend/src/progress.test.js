import { describe, it, expect } from 'vitest'
import { friendlyStatusByElapsed } from './progress'

describe('friendlyStatusByElapsed', () => {
  it('starts with Thinking', () => {
    expect(friendlyStatusByElapsed(0)).toBe('Thinking')
  })

  it('rotates to Processing your query', () => {
    expect(friendlyStatusByElapsed(3000)).toBe('Processing your query')
  })
})
