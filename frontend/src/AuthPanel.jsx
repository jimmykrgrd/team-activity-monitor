import { useState } from 'react'
import { api, setToken } from './api'

export default function AuthPanel({ onAuth }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      if (mode === 'register') {
        await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) })
      }
      const { access_token } = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      })
      setToken(access_token)
      const me = await api('/api/auth/me')
      onAuth(me)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen">
      <aside className="relative hidden w-[44%] overflow-hidden lg:flex lg:flex-col lg:justify-between bg-gradient-to-br from-slate-900 via-brand-900 to-slate-900 p-10">
        <div className="absolute -left-20 top-20 h-64 w-64 rounded-full bg-brand-500/20 blur-3xl animate-float" />
        <div className="absolute bottom-20 right-0 h-48 w-48 rounded-full bg-sky-400/10 blur-3xl animate-float [animation-delay:2s]" />
        <div className="relative z-10">
          <div className="mb-2 inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1 text-xs font-medium text-blue-100">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
            Jira + Bitbucket + AI
          </div>
          <h1 className="font-display mt-6 text-4xl font-bold tracking-tight text-white">
            Team Activity
            <span className="block text-blue-200">Monitor</span>
          </h1>
          <p className="mt-4 max-w-sm text-base leading-relaxed text-slate-300">
            Ask natural-language questions about who is working on what — across Jira tickets, pull requests, and commits.
          </p>
        </div>
        <div className="relative z-10 grid gap-3">
          {[
            { title: 'Live integrations', desc: 'Jira Cloud & Bitbucket Cloud' },
            { title: 'Smart routing', desc: 'AI interprets intent & filters' },
            { title: 'Streaming answers', desc: 'Real-time Markdown responses' },
          ].map((item) => (
            <div key={item.title} className="rounded-xl border border-white/10 bg-white/5 p-4 backdrop-blur-sm transition-transform hover:translate-x-1">
              <p className="font-medium text-white">{item.title}</p>
              <p className="text-sm text-slate-300">{item.desc}</p>
            </div>
          ))}
        </div>
      </aside>

      <main className="flex flex-1 items-center justify-center p-6">
        <div className="glass-panel w-full max-w-md animate-slide-up rounded-2xl p-8 shadow-elevated">
          <div className="mb-8 lg:hidden">
            <h1 className="font-display text-2xl font-bold text-slate-900">Team Activity Monitor</h1>
          </div>
          <h2 className="font-display text-xl font-semibold text-slate-900">
            {mode === 'login' ? 'Welcome back' : 'Create your account'}
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            {mode === 'login' ? 'Sign in to continue to your workspace.' : 'Get started in under a minute.'}
          </p>

          <form onSubmit={submit} className="mt-6 space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-slate-500">Email</label>
              <input
                type="email"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="input-field"
                required
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-slate-500">Password</label>
              <input
                type="password"
                placeholder="Minimum 8 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="input-field"
                minLength={8}
                required
              />
            </div>
            {error && (
              <div className="animate-fade-in rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </div>
            )}
            <button type="submit" disabled={loading} className="btn-primary w-full py-3">
              {loading ? (
                <>
                  <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                  Please wait…
                </>
              ) : mode === 'login' ? (
                'Sign in'
              ) : (
                'Create account'
              )}
            </button>
          </form>

          <button
            type="button"
            onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError('') }}
            className="mt-5 w-full text-center text-sm text-brand-700 transition-colors hover:text-brand-800"
          >
            {mode === 'login' ? 'Need an account? Register' : 'Already have an account? Sign in'}
          </button>
        </div>
      </main>
    </div>
  )
}
