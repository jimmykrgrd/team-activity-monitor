export function TypingIndicator({ message }) {
  return (
    <div className="flex items-center gap-3 animate-fade-in" aria-live="polite">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-700 shadow-sm">
        <svg className="h-4 w-4 animate-pulse-soft text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" />
        </svg>
      </div>
      <div className="glass-panel rounded-2xl rounded-tl-md px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="flex gap-1">
            <span className="h-2 w-2 rounded-full bg-brand-500 animate-bounce [animation-delay:0ms]" />
            <span className="h-2 w-2 rounded-full bg-brand-500 animate-bounce [animation-delay:150ms]" />
            <span className="h-2 w-2 rounded-full bg-brand-500 animate-bounce [animation-delay:300ms]" />
          </span>
          <span className="text-sm text-slate-500">{message}</span>
        </div>
      </div>
    </div>
  )
}

export function IntegrationStatus({ status }) {
  if (!status) return null
  const ok = status.all_ok
  const items = [
    { key: 'jira', label: 'Jira', ok: status.jira?.ok },
    { key: 'bitbucket', label: 'Bitbucket', ok: status.bitbucket?.ok },
    { key: 'openai', label: 'OpenAI', ok: status.openai?.ok },
  ]
  return (
    <div className={`animate-slide-up border-b px-4 py-2.5 text-sm ${ok ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-amber-200 bg-amber-50 text-amber-900'}`}>
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3">
        <span className="font-medium">{ok ? 'All integrations connected' : 'Some integrations need attention'}</span>
        <div className="flex flex-wrap gap-2">
          {items.map(({ key, label, ok: itemOk }) => (
            <span
              key={key}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
                itemOk ? 'bg-emerald-100 text-emerald-800 ring-1 ring-emerald-200' : 'bg-red-100 text-red-800 ring-1 ring-red-200'
              }`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${itemOk ? 'bg-emerald-500' : 'bg-red-500'}`} />
              {label}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
