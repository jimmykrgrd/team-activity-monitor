import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import AuthPanel from './AuthPanel'

vi.mock('./api', () => ({
  api: vi.fn(),
  setToken: vi.fn(),
}))

import { api, setToken } from './api'

describe('AuthPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders sign in form by default', () => {
    render(<AuthPanel onAuth={() => {}} />)
    expect(screen.getByText(/Team Activity Monitor/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Sign in/i })).toBeInTheDocument()
  })

  it('toggles to register mode', () => {
    render(<AuthPanel onAuth={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: /Need an account/i }))
    expect(screen.getByRole('button', { name: /Create account/i })).toBeInTheDocument()
  })

  it('calls onAuth after successful login', async () => {
    const onAuth = vi.fn()
    api.mockResolvedValueOnce({ access_token: 'tok' }).mockResolvedValueOnce({ id: '1', email: 'a@b.com' })

    render(<AuthPanel onAuth={onAuth} />)
    fireEvent.change(screen.getByPlaceholderText('you@company.com'), { target: { value: 'a@b.com' } })
    fireEvent.change(screen.getByPlaceholderText(/Minimum 8 characters/), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))

    await waitFor(() => {
      expect(setToken).toHaveBeenCalledWith('tok')
      expect(onAuth).toHaveBeenCalledWith({ id: '1', email: 'a@b.com' })
    })
  })
})
