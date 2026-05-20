import { useEffect, useRef, useState } from 'react'
import { api, clearToken, getConversationId, setConversationId } from './api'
import AssistantMessage from './AssistantMessage.jsx'
import { IntegrationStatus, TypingIndicator } from './components'
import { startFriendlyProgress } from './progress'

const SUGGESTIONS = [
  { icon: '👤', label: 'Self', text: 'What am I working on lately?' },
  { icon: '🔍', label: 'Teammate', text: 'What is Kumar Shubham working on these days?' },
  { icon: '🔀', label: 'Pull requests', text: 'Show merged PRs in sympai-healthqna last 30 days' },
  { icon: '📋', label: 'Jira', text: 'What Jira tickets is Ankush Patel working on?' },
  { icon: '📦', label: 'Repository', text: 'What has the team been working on in sympai-skinbot lately?' },
]

function UserAvatar({ email }) {
  const initial = (email?.[0] || '?').toUpperCase()
  return (
    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-700 text-xs font-bold text-white ring-2 ring-white">
      {initial}
    </div>
  )
}

function BotAvatar() {
  return (
    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-700 shadow-sm">
      <svg className="h-4 w-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" />
      </svg>
    </div>
  )
}

export default function ChatPanel({ user, onLogout }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [progress, setProgress] = useState('')
  const [verifyStatus, setVerifyStatus] = useState(null)
  const [verifying, setVerifying] = useState(false)
  const bottomRef = useRef(null)
  const inputRef = useRef(null)
  const sessionRef = useRef(0)
  const stopProgressRef = useRef(null)
  const streamingMsgAtRef = useRef(null)
  const scrollInstantRef = useRef(false)

  useEffect(() => {
    if (messages.length === 0 && !progress) return
    const behavior = scrollInstantRef.current ? 'auto' : 'smooth'
    scrollInstantRef.current = false
    const frame = requestAnimationFrame(() => {
      bottomRef.current?.scrollIntoView({ behavior, block: 'end' })
    })
    return () => cancelAnimationFrame(frame)
  }, [messages, progress])

  useEffect(() => {
    const convId = getConversationId()
    if (!convId) return
    let cancelled = false
    api(`/api/conversations/${convId}/messages`)
      .then((rows) => {
        if (cancelled || !Array.isArray(rows) || rows.length === 0) return
        scrollInstantRef.current = true
        setMessages(
          rows.map((row) => ({
            role: row.role,
            content: row.content,
            at: new Date(row.created_at).getTime(),
            suggestions:
              row.role === 'assistant' && Array.isArray(row.suggested_questions)
                ? row.suggested_questions.filter((q) => typeof q === 'string' && q.trim()).slice(0, 5)
                : undefined,
          }))
        )
      })
      .catch(() => {
        if (!cancelled) setConversationId(null)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => () => stopProgressRef.current?.(), [])

  function stopProgressTicker() {
    stopProgressRef.current?.()
    stopProgressRef.current = null
    setProgress('')
  }

  function startProgressTicker() {
    stopProgressTicker()
    stopProgressRef.current = startFriendlyProgress(setProgress)
  }

  function beginStreamingAnswer(session, initialToken = '') {
    if (session !== sessionRef.current) return
    stopProgressTicker()
    if (streamingMsgAtRef.current != null) return
    const at = Date.now()
    streamingMsgAtRef.current = at
    setMessages((m) => [...m, { role: 'assistant', content: initialToken, at, streaming: true }])
  }

  function appendStreamToken(session, token) {
    if (session !== sessionRef.current || !token) return
    const at = streamingMsgAtRef.current
    if (at == null) {
      beginStreamingAnswer(session, token)
      return
    }
    setMessages((m) =>
      m.map((msg) => (msg.at === at ? { ...msg, content: msg.content + token } : msg))
    )
  }

  function finalizeAssistantAnswer(session, answer, suggestedQuestions = []) {
    if (session !== sessionRef.current) return
    stopProgressTicker()
    const text = answer || '(No answer)'
    const suggestions = Array.isArray(suggestedQuestions)
      ? suggestedQuestions.filter((q) => typeof q === 'string' && q.trim()).slice(0, 5)
      : []
    const streamAt = streamingMsgAtRef.current
    if (streamAt != null) {
      setMessages((m) =>
        m.map((msg) =>
          msg.at === streamAt
            ? { ...msg, content: text, streaming: false, suggestions }
            : msg
        )
      )
    } else {
      setMessages((m) => [
        ...m,
        { role: 'assistant', content: text, at: Date.now(), suggestions },
      ])
    }
    streamingMsgAtRef.current = null
  }

  function FollowUpSuggestions({ items, onSelect, disabled }) {
    if (!items?.length) return null
    return (
      <div className="mt-3 border-t border-slate-200/80 pt-3">
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
          Try next
        </p>
        <div className="flex flex-wrap gap-2">
          {items.map((text) => (
            <button
              key={text}
              type="button"
              disabled={disabled}
              onClick={() => onSelect(text)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-left text-xs text-slate-700 shadow-sm transition hover:border-brand-300 hover:bg-brand-50 hover:text-slate-900 disabled:opacity-50"
            >
              {text}
            </button>
          ))}
        </div>
      </div>
    )
  }

  async function verifyConnections() {
    setVerifying(true)
    setVerifyStatus(null)
    try {
      const data = await api('/api/verify')
      setVerifyStatus(data)
    } catch (err) {
      setVerifyStatus({ all_ok: false, jira: { ok: false }, bitbucket: { ok: false }, openai: { ok: false }, error: err.message })
    } finally {
      setVerifying(false)
    }
  }

  async function sendQuestion(question) {
    const q = question.trim()
    if (!q || loading) return
    const session = sessionRef.current
    streamingMsgAtRef.current = null
    setLoading(true)
    startProgressTicker()
    setMessages((m) => [...m, { role: 'user', content: q, at: Date.now() }])

    const conversationId = getConversationId()
    const body = { question: q, conversation_id: conversationId }
    let streamedAnswer = ''

    try {
      const res = await fetch('/api/ask/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${localStorage.getItem('team-activity-token') || ''}`,
        },
        body: JSON.stringify(body),
      })
      if (!res.ok || !res.body) throw new Error('Stream failed')
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''
        for (const line of lines) {
          if (!line.trim()) continue
          const evt = JSON.parse(line)
          if (evt.type === 'answer_token') {
            streamedAnswer += evt.token || ''
            appendStreamToken(session, evt.token || '')
          }
          if (evt.type === 'result') {
            if (session === sessionRef.current && evt.data?.conversation_id) {
              setConversationId(evt.data.conversation_id)
            }
            finalizeAssistantAnswer(
              session,
              evt.data?.answer || streamedAnswer,
              evt.data?.suggested_questions
            )
          }
        }
      }
    } catch {
      try {
        const data = await api('/api/ask', { method: 'POST', body: JSON.stringify(body) })
        if (session !== sessionRef.current) return
        if (data.conversation_id) setConversationId(data.conversation_id)
        finalizeAssistantAnswer(session, data.answer, data.suggested_questions)
      } catch (err) {
        if (session !== sessionRef.current) return
        finalizeAssistantAnswer(session, `Error: ${err.message}`)
      }
    } finally {
      if (session !== sessionRef.current) return
      stopProgressTicker()
      streamingMsgAtRef.current = null
      setLoading(false)
      inputRef.current?.focus()
    }
  }

  function handleSubmit(e) {
    e.preventDefault()
    const q = input.trim()
    if (!q || loading) return
    setInput('')
    sendQuestion(q)
  }

  /** Hide Try next chips while the user is drafting or a question is in flight. */
  const showFollowUpChips = !input.trim() && !loading

  function goHome() {
    sessionRef.current += 1
    stopProgressTicker()
    streamingMsgAtRef.current = null
    setMessages([])
    setInput('')
    setLoading(false)
    setVerifyStatus(null)
    setConversationId(null)
    inputRef.current?.focus()
  }

  return (
    <div className="flex h-screen flex-col">
      <header className="glass-header sticky top-0 z-20 px-4 py-3">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4">
          <button
            type="button"
            onClick={goHome}
            className="group flex items-center gap-3 rounded-xl text-left transition-opacity hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40"
            aria-label="Back to home"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-700 shadow-sm transition-transform group-hover:scale-105">
              <svg className="h-5 w-5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
              </svg>
            </div>
            <div>
              <h1 className="font-display text-base font-semibold text-slate-900">Team Activity Monitor</h1>
              <p className="text-xs text-slate-500">{user.email}</p>
            </div>
          </button>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={verifyConnections}
              disabled={verifying}
              className="btn-secondary"
            >
              {verifying ? (
                <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-slate-200 border-t-brand-600" />
              ) : (
                <svg className="h-4 w-4 text-emerald-600" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" />
                </svg>
              )}
              Verify
            </button>
            <button type="button" onClick={() => { clearToken(); onLogout() }} className="btn-secondary">
              Sign out
            </button>
          </div>
        </div>
      </header>

      <IntegrationStatus status={verifyStatus} />

      <main className="scrollbar-thin mx-auto w-full max-w-5xl flex-1 overflow-y-auto px-4 py-6">
        {messages.length === 0 && (
          <div className="animate-fade-in py-8 text-center">
            <div className="mx-auto mb-6 flex h-16 w-16 items-center justify-center rounded-2xl bg-brand-50 ring-1 ring-brand-200">
              <svg className="h-8 w-8 text-brand-700" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" />
              </svg>
            </div>
            <h2 className="font-display text-2xl font-bold text-slate-900">What would you like to know?</h2>
            <p className="mx-auto mt-2 max-w-lg text-sm text-slate-500">
              Ask about teammates, Jira tickets, pull requests, or commits — in plain English.
            </p>
            <div className="mx-auto mt-8 grid max-w-2xl gap-3 sm:grid-cols-2">
              {SUGGESTIONS.map((s, i) => (
                <button
                  key={s.text}
                  type="button"
                  onClick={() => sendQuestion(s.text)}
                  disabled={loading}
                  className="group suggestion-chip animate-slide-up"
                  style={{ animationDelay: `${i * 60}ms` }}
                >
                  <span className="text-xl">{s.icon}</span>
                  <span>
                    <span className="block text-xs font-medium uppercase tracking-wide text-brand-600">{s.label}</span>
                    <span className="mt-0.5 block text-sm text-slate-700 group-hover:text-slate-900">{s.text}</span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-5">
          {messages.map((msg, i) => (
            <div
              key={`${msg.at}-${i}`}
              className={`flex animate-slide-up gap-3 ${msg.role === 'user' ? 'flex-row-reverse' : ''}`}
            >
              {msg.role === 'user' ? <UserAvatar email={user.email} /> : <BotAvatar />}
              <div
                className={`max-w-[80%] rounded-2xl px-4 py-3 ${
                  msg.role === 'user'
                    ? 'rounded-tr-md bg-brand-700 text-white shadow-sm'
                    : 'glass-panel rounded-tl-md'
                }`}
              >
                {msg.role === 'assistant' ? (
                  <>
                    <AssistantMessage content={msg.content} streaming={Boolean(msg.streaming)} />
                    {!msg.streaming && showFollowUpChips && (
                      <FollowUpSuggestions
                        items={msg.suggestions}
                        disabled={loading}
                        onSelect={sendQuestion}
                      />
                    )}
                  </>
                ) : (
                  <p className="text-sm leading-relaxed">{msg.content}</p>
                )}
              </div>
            </div>
          ))}
          {progress && <TypingIndicator message={progress} />}
        </div>
        <div ref={bottomRef} className="h-4" />
      </main>

      <form onSubmit={handleSubmit} className="glass-header px-4 py-4">
        <div className="mx-auto flex max-w-5xl gap-3">
          <div className="relative flex-1">
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                loading
                  ? 'Type your next question — send unlocks when the answer finishes'
                  : 'Ask anything — e.g. What am I working on lately?'
              }
              aria-busy={loading}
              className="input-field pr-20"
            />
            <kbd className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] text-slate-400 sm:inline">
              Enter ↵
            </kbd>
          </div>
          <button
            type="submit"
            disabled={loading || !input.trim()}
            aria-label={loading ? 'Send (waiting for current answer)' : 'Send'}
            className="btn-primary shrink-0 px-6"
          >
            {loading ? (
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
            ) : (
              <>
                Send
                <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14 5l7 7m0 0l-7 7m7-7H3" />
                </svg>
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  )
}
