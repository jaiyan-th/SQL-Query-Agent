import React, { useEffect, useRef, useState } from 'react'
import { Menu, SquareTerminal, LockKeyhole, X, HelpCircle, Database } from 'lucide-react'
import { ask, deleteDbHistoryApi, disconnectDb, disconnectDbKeepalive, getDbHistory, getMe, getSchema, getToken, reconnectDbApi, reset, setToken, setUnauthorizedHandler } from './api'
import AuthPage from './components/AuthPage'
import HomePage from './components/HomePage'
import ConnectDbModal from './components/ConnectDbModal'
import HowItWorksModal from './components/HowItWorksModal'
import ProfileModal from './components/ProfileModal'
import SchemaModal from './components/SchemaModal'
import Sidebar from './components/Sidebar'
import Chat from './components/Chat'

const HISTORY_KEY_PREFIX = 'sql-agent-history:'
const MAX_HISTORY = 30

function historyKey(user) {
  if (!user?.id || !user?.email) return ''
  return `${HISTORY_KEY_PREFIX}${user.id}:${user.email.toLowerCase()}:${user.created_at || 0}`
}

function loadHistory(user) {
  const key = historyKey(user)
  if (!key) return []
  try {
    const raw = localStorage.getItem(key)
    const parsed = JSON.parse(raw || '[]')
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveHistory(user, items) {
  const key = historyKey(user)
  if (!key) return
  try {
    const compact = items.slice(0, MAX_HISTORY).map(item => ({
      ...item,
      messages: (item.messages || []).map(m =>
        m.attachments?.length
          ? { ...m, attachments: m.attachments.map(({ name, kind, mime_type }) => ({ name, kind, mime_type })) }
          : m
      ),
    }))
    localStorage.setItem(key, JSON.stringify(compact))
  } catch {}
}

function chatTitle(messages) {
  const first = messages.find(m => m.user)?.user?.trim() || 'Untitled query'
  return first.length > 42 ? first.slice(0, 42) + '…' : first
}

export default function App() {
  const session = useRef(crypto.randomUUID())
  const pending = useRef(false)
  const [user, setUser] = useState(null)
  const [authView, setAuthView] = useState(null)
  const [checkingAuth, setCheckingAuth] = useState(() => !!getToken())
  const [messages, setMessages] = useState([])
  const [history, setHistory] = useState([])
  const [dbHistory, setDbHistory] = useState([])
  const [activeChatId, setActiveChatId] = useState(session.current)
  const [tables, setTables] = useState([])
  const [dbInfo, setDbInfo] = useState(null)
  const [connectOpen, setConnectOpen] = useState(false)
  const [reconnectItem, setReconnectItem] = useState(null)
  const [howOpen, setHowOpen] = useState(false)
  const [schemaOpen, setSchemaOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [state, setState] = useState('loading')
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState('')
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')

  function upsertHistory(currentUser, chatId, nextMessages) {
    if (!historyKey(currentUser) || !nextMessages.length) return
    setHistory(prev => {
      const entry = { id: chatId, title: chatTitle(nextMessages), messages: nextMessages, updatedAt: Date.now() }
      const next = [entry, ...prev.filter(item => item.id !== chatId)].slice(0, MAX_HISTORY)
      saveHistory(currentUser, next)
      return next
    })
  }

  function logout(clearUserHistory = false) {
    if (clearUserHistory === true && user) {
      try { localStorage.removeItem(historyKey(user)) } catch {}
    }
    if (getToken()) disconnectDb().catch(() => {})
    setToken('')
    setUser(null)
    setAuthView('login')
    setConnectOpen(false)
    setHowOpen(false)
    setSchemaOpen(false)
    setProfileOpen(false)
    setMessages([])
    setHistory([])
    setDbHistory([])
    setDbInfo({ connected: false, dialect: '', label: 'Disconnected' })
    setTables([])
    setDraft('')
    setOpen(false)
    setError('')
    const id = crypto.randomUUID()
    session.current = id
    setActiveChatId(id)
  }

  const logoutRef = useRef(logout)
  logoutRef.current = logout

  useEffect(() => {
    setUnauthorizedHandler(() => logoutRef.current?.(true))
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    if (!user) return
    let lastChecked = Date.now()
    const verifySession = () => {
      if (document.visibilityState === 'hidden') return
      const now = Date.now()
      if (now - lastChecked < 10_000 || !getToken()) return
      lastChecked = now
      getMe().catch(() => {})
    }
    window.addEventListener('focus', verifySession)
    document.addEventListener('visibilitychange', verifySession)
    return () => {
      window.removeEventListener('focus', verifySession)
      document.removeEventListener('visibilitychange', verifySession)
    }
  }, [user])

  async function reload() {
    setState('loading')
    try {
      const res = await getSchema()
      setTables(res.tables)
      if (res.db) setDbInfo(res.db)
      setState('ready')
    } catch (e) {
      if (e.status === 401) { logout(); return }
      setState('error')
      setError(e.message)
    }
  }

  function handleDbConnected(res) {
    setTables(res.tables || [])
    if (res.db) setDbInfo(res.db)
    if (Array.isArray(res.history)) setDbHistory(res.history)
    setState('ready')
    setMessages([])
    setDraft('')
    setOpen(false)
    reset(session.current).catch(() => {})
    const id = crypto.randomUUID()
    session.current = id
    setActiveChatId(id)
  }

  async function reconnectDb(item) {
    if (pending.current || busy) return
    if (item.requires_password) {
      setError('')
      setReconnectItem(item)
      setConnectOpen(true)
      return
    }
    setBusy(true); setError('')
    try {
      const res = await reconnectDbApi(item.id)
      handleDbConnected(res)
    } catch (e) {
      if (e.status === 401) { logout(); return }
      setError(e.message)
      setReconnectItem(item)
      setConnectOpen(true)
    } finally {
      setBusy(false)
    }
  }

  async function deleteDbHistory(itemId) {
    try {
      const res = await deleteDbHistoryApi(itemId)
      if (Array.isArray(res.history)) setDbHistory(res.history)
    } catch (e) {
      if (e.status === 401) { logout(); return }
      setDbHistory(prev => prev.filter(item => item.id !== itemId))
    }
  }

  useEffect(() => {
    const onLeave = () => {
      if (getToken()) disconnectDbKeepalive()
    }
    window.addEventListener('pagehide', onLeave)
    return () => window.removeEventListener('pagehide', onLeave)
  }, [])

  useEffect(() => {
    if (!user || dbInfo?.connected === false) return
    const IDLE_MS = 30 * 60 * 1000
    let timerId
    const resetIdleTimer = () => {
      clearTimeout(timerId)
      timerId = setTimeout(async () => {
        try {
          const disc = await disconnectDb()
          setDbInfo(disc.db)
          setTables([])
          setError('Database automatically disconnected after 30 minutes of inactivity.')
        } catch {}
      }, IDLE_MS)
    }
    const events = ['mousedown', 'keydown', 'touchstart', 'scroll']
    events.forEach(ev => window.addEventListener(ev, resetIdleTimer, { passive: true }))
    resetIdleTimer()
    return () => {
      clearTimeout(timerId)
      events.forEach(ev => window.removeEventListener(ev, resetIdleTimer))
    }
  }, [user, dbInfo?.connected, messages.length])

  useEffect(() => {
    if (!getToken()) { setCheckingAuth(false); return }
    getMe()
      .then(async res => {
        setUser(res.user)
        setHistory(loadHistory(res.user))
        getDbHistory().then(h => setDbHistory(h.history || [])).catch(() => {})
        try {
          const disc = await disconnectDb()
          setDbInfo(disc.db)
          setTables([])
          setState('ready')
        } catch {
          reload()
        }
      })
      .catch(() => { setToken(''); setUser(null) })
      .finally(() => setCheckingAuth(false))
  }, [])

  async function handleAuth(result) {
    setToken(result.token)
    setUser(result.user)
    setHistory(loadHistory(result.user))
    setError('')
    getDbHistory().then(h => setDbHistory(h.history || [])).catch(() => {})
    try {
      const disc = await disconnectDb()
      setDbInfo(disc.db)
      setTables([])
      setState('ready')
    } catch {
      reload()
    }
  }

  async function send(text, attachments = []) {
    if (pending.current) return false
    pending.current = true
    const chatId = session.current
    const displayAttachments = attachments.map(({ name, kind, mime_type, data_url }) => ({
      name,
      kind,
      mime_type,
      ...(kind === 'image' ? { data_url } : {}),
    }))
    const withUser = [...messages, { user: text, ...(displayAttachments.length ? { attachments: displayAttachments } : {}) }]
    setBusy(true); setError(''); setMessages(withUser)
    try {
      const reply = await ask(chatId, text, attachments)
      const complete = [...withUser, reply]
      setMessages(complete)
      upsertHistory(user, chatId, complete)
      return true
    }
    catch (e) {
      setMessages(m => m.slice(0, -1))
      if (e.status === 401) { logout(); return false }
      setError(e.message); return false
    }
    finally { pending.current = false; setBusy(false) }
  }

  async function newChat() {
    if (pending.current) return
    pending.current = true; setBusy(true)
    try {
      await reset(session.current)
      const id = crypto.randomUUID()
      session.current = id
      setActiveChatId(id)
      setMessages([]); setDraft(''); setOpen(false); setError('')
    }
    catch (e) {
      if (e.status === 401) { logout(); return }
      setError(e.message)
    }
    finally { pending.current = false; setBusy(false) }
  }

  function selectChat(item) {
    if (pending.current || busy) return
    session.current = item.id
    setActiveChatId(item.id)
    setMessages(item.messages || [])
    setDraft('')
    setOpen(false)
    setError('')
  }

  function deleteChat(chatId) {
    setHistory(prev => {
      const next = prev.filter(item => item.id !== chatId)
      saveHistory(user, next)
      return next
    })
    if (activeChatId === chatId) {
      const id = crypto.randomUUID()
      session.current = id
      setActiveChatId(id)
      setMessages([])
    }
  }

  function clearHistory() {
    setHistory([])
    saveHistory(user, [])
    const id = crypto.randomUUID()
    session.current = id
    setActiveChatId(id)
    setMessages([])
  }

  if (checkingAuth) {
    return <div className="shell light auth-page"><p className="plain">Loading workspace…</p></div>
  }

  if (!user) {
    if (authView) {
      return (
        <div className="shell light">
          <AuthPage
            initialMode={authView}
            onAuth={handleAuth}
            onBack={() => setAuthView(null)}
          />
        </div>
      )
    }
    return (
      <div className="shell light home-shell">
        <HomePage onOpenAuth={mode => setAuthView(mode)} />
      </div>
    )
  }

  return <div className="shell light">
    <Sidebar {...{ tables, state, reload, open, newChat, busy, user, dbInfo, dbHistory, history, activeChatId }} onReconnectDb={reconnectDb} onDeleteDbHistory={deleteDbHistory} onSelectChat={selectChat} onDeleteChat={deleteChat} onOpenConnect={() => { setReconnectItem(null); setConnectOpen(true) }} onOpenSchema={() => setSchemaOpen(true)} onOpenHow={() => setHowOpen(true)} onOpenProfile={() => setProfileOpen(true)} onLogout={logout} close={() => setOpen(false)} />
    <main><header><button className="mobile icon" aria-label="Open sidebar" onClick={() => setOpen(true)}><Menu/></button>
      <SquareTerminal size={17}/><strong>Query workspace</strong>
      <button type="button" className="help-btn" onClick={() => setSchemaOpen(true)} title="View full database schema and details">
        <Database size={13}/> Schema{dbInfo?.connected !== false && tables.length ? ` (${tables.length})` : ''}
      </button>
      <button type="button" className="help-btn header-secondary-btn" onClick={() => setHowOpen(true)} title="How to use and how it works">
        <HelpCircle size={13}/> How to use
      </button>
      <button type="button" className="read-only" onClick={() => { setReconnectItem(null); setConnectOpen(true) }} title="Connect or disconnect read-only database">
        <LockKeyhole size={12}/> {dbInfo?.connected === false ? 'Disconnected' : `Read only${dbInfo?.dialect ? ` · ${dbInfo.dialect}` : ''}`}
      </button></header>
      <Chat {...{ messages, busy, send, draft, setDraft }}/></main>
    <ConnectDbModal open={connectOpen} onClose={() => { setConnectOpen(false); setReconnectItem(null) }} onConnected={handleDbConnected} currentDb={dbInfo} reconnectItem={reconnectItem} />
    <SchemaModal open={schemaOpen} onClose={() => setSchemaOpen(false)} tables={tables} dbInfo={dbInfo} state={state} reload={reload} onOpenConnect={() => { setReconnectItem(null); setConnectOpen(true) }} />
    <HowItWorksModal open={howOpen} onClose={() => setHowOpen(false)} />
    <ProfileModal open={profileOpen} onClose={() => setProfileOpen(false)} user={user} dbInfo={dbInfo} historyCount={history.length} onOpenConnect={() => { setReconnectItem(null); setConnectOpen(true) }} onClearHistory={clearHistory} onLogout={logout} />
    {error && <div role="alert" className="toast">{error}<button aria-label="Dismiss error" onClick={() => setError('')}><X size={16}/></button></div>}
  </div>
}
