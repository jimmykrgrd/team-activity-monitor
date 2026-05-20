import { useEffect, useState } from 'react'
import AuthPanel from './AuthPanel.jsx'
import ChatPanel from './ChatPanel.jsx'
import { api, getToken } from './api'

function LoadingScreen() {
  return (
    <div className="flex h-screen flex-col items-center justify-center gap-4">
      <div className="relative">
        <div className="h-14 w-14 animate-spin rounded-full border-2 border-brand-100 border-t-brand-700" />
        <div className="absolute inset-0 flex items-center justify-center">
          <svg className="h-5 w-5 text-brand-700" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" />
          </svg>
        </div>
      </div>
      <p className="text-sm text-slate-500 animate-pulse-soft">Loading workspace…</p>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState(null)
  const [booting, setBooting] = useState(true)

  useEffect(() => {
    async function boot() {
      if (!getToken()) {
        setBooting(false)
        return
      }
      try {
        const me = await api('/api/auth/me')
        setUser(me)
      } catch {
        setUser(null)
      } finally {
        setBooting(false)
      }
    }
    boot()
  }, [])

  if (booting) return <LoadingScreen />
  if (!user) return <AuthPanel onAuth={setUser} />
  return <ChatPanel user={user} onLogout={() => setUser(null)} />
}
