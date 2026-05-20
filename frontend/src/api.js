const TOKEN_KEY = 'team-activity-token'
const CONVERSATION_KEY = 'team-activity-conversation-id'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY)
}

export function getConversationId() {
  return localStorage.getItem(CONVERSATION_KEY)
}

export function setConversationId(id) {
  if (id) localStorage.setItem(CONVERSATION_KEY, id)
  else localStorage.removeItem(CONVERSATION_KEY)
}

export async function api(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(path, { ...options, headers })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || data.error || res.statusText)
  return data
}
