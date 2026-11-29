import React, { useEffect, useRef, useState } from 'react'
import { Menu, SquareTerminal, LockKeyhole, X, HelpCircle } from 'lucide-react'
import { ask, connectDb, disconnectDb, disconnectDbKeepalive, getMe, getSchema, getToken, reset, resetDb, setToken } from './api'
import AuthPage from './components/AuthPage'
import HomePage from './components/HomePage'
import ConnectDbModal from './components/ConnectDbModal'
import HowItWorksModal from './components/HowItWorksModal'
import ProfileModal from './components/ProfileModal'
import Sidebar from './components/Sidebar'
import Chat from './components/Chat'

const HISTORY_KEY_PREFIX = 'sql-agent-history:'
const DB_HISTORY_KEY_PREFIX = 'sql-agent-db-history:'
const MAX_HISTORY = 30
const MAX_DB_HISTORY = 8

function loadDbHistory(userId) {
  if (!userId) return []
  try {
    const parsed = JSON.parse(localStorage.getItem(DB_HISTORY_KEY_PREFIX + userId) || '[]')
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveDbHistory(userId, items) {
  if (!userId) return
  try {
    localStorage.setItem(DB_HISTORY_KEY_PREFIX + userId, JSON.stringify(items.slice(0, MAX_DB_HISTORY)))
  } catch {}
}

function loadHistory(userId) {
  if (!userId) return []
  try {
    const raw = localStorage.getItem(HISTORY_KEY_PREFIX + userId)
    const parsed = JSON.parse(raw || '[]')
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveHistory(userId, items) {
  if (!userId) return
  try {
    const compact = items.slice(0, MAX_HISTORY).map(item => ({
      ...item,
      messages: (item.messages || []).map(m =>
        m.attachments?.length
          ? { ...m, attachments: m.attachments.map(({ name, kind, mime_type }) => ({ name, kind, mime_type })) }
          : m
      ),
    }))
    localStorage.setItem(HISTORY_KEY_PREFIX + userId, JSON.stringify(compact))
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
  const [howOpen, setHowOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [state, setState] = useState('loading')
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState('')
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')

  function upsertHistory(userId, chatId, nextMessages) {
    if (!userId || !nextMessages.length) return
    setHistory(prev => {
      const entry = { id: chatId, title: chatTitle(nextMessages), messages: nextMessages, updatedAt: Date.now() }
      const next = [entry, ...prev.filter(item => item.id !== chatId)].slice(0, MAX_HISTORY)
      saveHistory(userId, next)
      return next
    })
  }

  function logout() {
    disconnectDb().catch(() => {})
    setToken('')
    setUser(null)
    setAuthView('login')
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

  function recordDbConnection(userId, db, meta) {
    if (!userId || !db?.connected || !db?.label || !meta) return
    setDbHistory(prev => {
      const id = `${db.dialect}:${db.label}`
      const entry = {
        id,
        dialect: db.dialect,
        label: db.label,
        dbUrl: meta.dbUrl || '',
        isDefault: !!meta.isDefault,
        connectedAt: Date.now(),
      }
      const next = [entry, ...prev.filter(item => item.id !== id)].slice(0, MAX_DB_HISTORY)
      saveDbHistory(userId, next)
      return next
    })
  }

  function handleDbConnected(res) {
    setTables(res.tables || [])
    if (res.db) {
      setDbInfo(res.db)
      if (res._meta) recordDbConnection(user?.id, res.db, res._meta)
    }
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
    setBusy(true); setError('')
    try {
      const res = item.isDefault ? await resetDb() : await connectDb(item.dbUrl)
      handleDbConnected({ ...res, _meta: { dbUrl: item.dbUrl, isDefault: item.isDefault } })
    } catch (e) {
      if (e.status === 401) { logout(); return }
      setError(e.message)
      setConnectOpen(true)
    } finally {
      setBusy(false)
    }
  }

  function deleteDbHistory(itemId) {
    setDbHistory(prev => {
      const next = prev.filter(item => item.id !== itemId)
      saveDbHistory(user?.id, next)
      return next
    })
  }

  useEffect(() => {
    const onLeave = () => {
      if (getToken()) disconnectDbKeepalive()
    }
    window.addEventListener('pagehide', onLeave)
    return () => window.removeEventListener('pagehide', onLeave)
  }, [])

  useEffect(() => {
    if (!getToken()) { setCheckingAuth(false); return }
    getMe()
      .then(async res => {
        setUser(res.user)
        setHistory(loadHistory(res.user?.id))
        setDbHistory(loadDbHistory(res.user?.id))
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
    setHistory(loadHistory(result.user?.id))
    setDbHistory(loadDbHistory(result.user?.id))
    setError('')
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
      upsertHistory(user?.id, chatId, complete)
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
      saveHistory(user?.id, next)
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
    saveHistory(user?.id, [])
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
    <Sidebar {...{ tables, state, reload, open, newChat, busy, user, dbInfo, dbHistory, history, activeChatId }} onReconnectDb={reconnectDb} onDeleteDbHistory={deleteDbHistory} onSelectChat={selectChat} onDeleteChat={deleteChat} onOpenConnect={() => setConnectOpen(true)} onOpenHow={() => setHowOpen(true)} onOpenProfile={() => setProfileOpen(true)} onLogout={logout} close={() => setOpen(false)} />
    <main><header><button className="mobile icon" aria-label="Open sidebar" onClick={() => setOpen(true)}><Menu/></button>
      <SquareTerminal size={17}/><strong>Query workspace</strong>
      <button type="button" className="help-btn" onClick={() => setHowOpen(true)} title="How to use and how it works">
        <HelpCircle size={13}/> How to use
      </button>
      <button type="button" className="read-only" onClick={() => setConnectOpen(true)} title="Connect or disconnect read-only database">
        <LockKeyhole size={12}/> {dbInfo?.connected === false ? 'Disconnected' : `Read only${dbInfo?.dialect ? ` · ${dbInfo.dialect}` : ''}`}
      </button></header>
      <Chat {...{ messages, busy, send, draft, setDraft }}/></main>
    <ConnectDbModal open={connectOpen} onClose={() => setConnectOpen(false)} onConnected={handleDbConnected} currentDb={dbInfo} />
    <HowItWorksModal open={howOpen} onClose={() => setHowOpen(false)} />
    <ProfileModal open={profileOpen} onClose={() => setProfileOpen(false)} user={user} dbInfo={dbInfo} historyCount={history.length} onOpenConnect={() => setConnectOpen(true)} onClearHistory={clearHistory} onLogout={logout} />
    {error && <div role="alert" className="toast">{error}<button aria-label="Dismiss error" onClick={() => setError('')}><X size={16}/></button></div>}
  </div>
}
