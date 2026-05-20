import { describe, it, expect } from 'vitest'
import { getToken, setToken, clearToken } from './api'

describe('api token storage', () => {
  it('stores and retrieves token', () => {
    clearToken()
    expect(getToken()).toBeNull()
    setToken('test-token')
    expect(getToken()).toBe('test-token')
    clearToken()
  })
})
