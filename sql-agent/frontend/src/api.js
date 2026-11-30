const TOKEN_KEY = 'sql-agent-token'
let unauthorizedHandler = null

export const setUnauthorizedHandler = fn => {
  unauthorizedHandler = fn
}

export const getToken = () => localStorage.getItem(TOKEN_KEY) || ''
export const setToken = token => {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

async function request(path, data, method) {
  const token = getToken()
  const headers = {}
  if (data) headers['Content-Type'] = 'application/json'
  if (token) headers['Authorization'] = `Bearer ${token}`

  let response
  try {
    response = await fetch('/api/' + path, {
      method: method || (data ? 'POST' : 'GET'),
      headers,
      body: data ? JSON.stringify(data) : undefined,
    })
  } catch {
    throw new Error('Cannot reach the backend. Check that FastAPI is running.')
  }
  const body = await response.json().catch(() => null)
  if (response.status === 401 && path !== 'auth/login' && path !== 'auth/signup') {
    setToken('')
    if (unauthorizedHandler) unauthorizedHandler()
  }
  if (!response.ok || !body) {
    const err = new Error(
      typeof body?.detail === 'string'
        ? body.detail
        : `Server returned ${response.status}. Please retry in a few seconds.`
    )
    err.status = response.status
    throw err
  }
  return body
}

export const signup = (name, email, password) => request('auth/signup', { name, email, password })
export const login = (email, password) => request('auth/login', { email, password })
export const getMe = () => request('auth/me')
export const getSchema = () => request('schema')
export const connectDb = (db_url, password = '', verify_password = '') => request('db/connect', password ? { db_url, password, verify_password } : { db_url })
export const uploadDb = (filename, data_base64) => request('db/upload', { filename, data_base64 })
export const resetDb = () => request('db/reset', {})
export const disconnectDb = () => request('db/disconnect', {})
export const getDbHistory = () => request('db/history')
export const reconnectDbApi = (id, password = '') => request(`db/reconnect/${id}`, password ? { password } : {})
export const deleteDbHistoryApi = id => request(`db/history/${id}/delete`, {})
export function disconnectDbKeepalive() {
  const token = getToken()
  if (!token) return
  try {
    fetch('/api/db/disconnect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: '{}',
      keepalive: true,
    }).catch(() => {})
  } catch {}
}
export const ask = (session_id, message, attachments = []) => request('chat', { session_id, message, attachments })
export const reset = session_id => request('reset', { session_id })
