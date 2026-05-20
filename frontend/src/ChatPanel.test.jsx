import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import ChatPanel from './ChatPanel'

vi.mock('./api', () => ({
  getConversationId: vi.fn(() => null),
  setConversationId: vi.fn(),
  clearToken: vi.fn(),
  getToken: () => 'test-token',
  api: vi.fn(),
}))

import { api, getConversationId, setConversationId } from './api'

describe('ChatPanel', () => {
  const user = { id: '1', email: 'demo@example.com' }

  beforeEach(() => {
    vi.mocked(getConversationId).mockReturnValue(null)
    vi.mocked(api).mockResolvedValue([])
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        body: {
          getReader: () => ({
            read: async () => ({ done: true, value: undefined }),
          }),
        },
      })
    )
  })

  it('renders header and verify button', () => {
    render(<ChatPanel user={user} onLogout={() => {}} />)
    expect(screen.getByText('demo@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Verify/i })).toBeInTheDocument()
  })

  it('shows welcome suggestions when empty', () => {
    render(<ChatPanel user={user} onLogout={() => {}} />)
    expect(screen.getByText(/What would you like to know/i)).toBeInTheDocument()
  })

  it('calls onLogout when sign out clicked', () => {
    const onLogout = vi.fn()
    render(<ChatPanel user={user} onLogout={onLogout} />)
    fireEvent.click(screen.getByRole('button', { name: /Sign out/i }))
    expect(onLogout).toHaveBeenCalled()
  })

  it('loads prior messages when a conversation id is stored', async () => {
    vi.mocked(getConversationId).mockReturnValue('conv-1')
    const { api } = await import('./api')
    vi.mocked(api).mockResolvedValueOnce([
      { id: 'm1', role: 'user', content: 'Hello', created_at: '2026-01-01T00:00:00Z' },
      {
        id: 'm2',
        role: 'assistant',
        content: 'Hi there',
        created_at: '2026-01-01T00:00:01Z',
        suggested_questions: ['What am I working on lately?'],
      },
    ])
    render(<ChatPanel user={user} onLogout={() => {}} />)
    await waitFor(() => {
      expect(screen.getByText('Hello')).toBeInTheDocument()
      expect(screen.getByText('Hi there')).toBeInTheDocument()
      expect(screen.getByText('Try next')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'What am I working on lately?' })).toBeInTheDocument()
    })
  })

  it('allows typing in the input while a question is processing', async () => {
    let releaseRead
    const holdStream = new Promise((resolve) => {
      releaseRead = resolve
    })
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        body: {
          getReader: () => ({
            read: async () => {
              await holdStream
              return { done: true, value: undefined }
            },
          }),
        },
      })
    )

    render(<ChatPanel user={user} onLogout={() => {}} />)
    const input = screen.getByRole('textbox')
    fireEvent.change(input, { target: { value: 'First question' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Send \(waiting/i })).toBeDisabled()
    })
    expect(input).not.toBeDisabled()
    fireEvent.change(input, { target: { value: 'Draft while waiting' } })
    expect(input).toHaveValue('Draft while waiting')
    fireEvent.submit(input.closest('form'))
    expect(input).toHaveValue('Draft while waiting')

    releaseRead()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Send' })).not.toBeDisabled()
    })
  })

  it('hides Try next chips when the user types in the composer', async () => {
    vi.mocked(getConversationId).mockReturnValue('conv-1')
    vi.mocked(api).mockResolvedValueOnce([
      { id: 'm1', role: 'user', content: 'Hello', created_at: '2026-01-01T00:00:00Z' },
      {
        id: 'm2',
        role: 'assistant',
        content: 'Hi there',
        created_at: '2026-01-01T00:00:01Z',
        suggested_questions: ['What am I working on lately?'],
      },
    ])
    render(<ChatPanel user={user} onLogout={() => {}} />)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'What am I working on lately?' })).toBeInTheDocument()
    })

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'draft' } })
    expect(screen.queryByText('Try next')).not.toBeInTheDocument()

    fireEvent.change(screen.getByRole('textbox'), { target: { value: '' } })
    await waitFor(() => {
      expect(screen.getByText('Try next')).toBeInTheDocument()
    })
  })

  it('hides Try next chips when a suggestion chip is clicked', async () => {
    vi.mocked(getConversationId).mockReturnValue('conv-1')
    vi.mocked(api).mockResolvedValueOnce([
      { id: 'm1', role: 'assistant', content: 'Done', created_at: '2026-01-01T00:00:00Z', suggested_questions: ['Next question?'] },
    ])
    let releaseRead
    const holdStream = new Promise((resolve) => {
      releaseRead = resolve
    })
    global.fetch = vi.fn(() =>
      Promise.resolve({
        ok: true,
        body: {
          getReader: () => ({
            read: async () => {
              await holdStream
              return { done: true, value: undefined }
            },
          }),
        },
      })
    )

    render(<ChatPanel user={user} onLogout={() => {}} />)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Next question?' })).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Next question?' }))
    await waitFor(() => {
      expect(screen.queryByText('Try next')).not.toBeInTheDocument()
    })

    releaseRead()
  })

  it('returns to home when logo or title is clicked', async () => {
    render(<ChatPanel user={user} onLogout={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: /What am I working on lately/i }))
    expect(screen.queryByText(/What would you like to know/i)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Back to home/i }))
    await waitFor(() => {
      expect(screen.getByText(/What would you like to know/i)).toBeInTheDocument()
    })
    expect(setConversationId).toHaveBeenCalledWith(null)
  })
})
