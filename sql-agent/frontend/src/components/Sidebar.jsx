import React, { useEffect, useState } from 'react'
import { Layers3, Plus, X, LogOut, PlugZap, MessageSquare, Trash2, History, HelpCircle, ChevronRight, Database, RotateCw, Minus } from 'lucide-react'

const SIDEBAR_WIDTH_KEY = 'sql-agent-sidebar-width'
const DEFAULT_WIDTH = 265
const MIN_WIDTH = 220
const MAX_WIDTH = 520

function clampWidth(w) {
  return Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, w))
}

export function Mark() {
  return <span className="brand-mark" aria-hidden="true"><Layers3 size={23} strokeWidth={2.4}/></span>
}

function initials(name) {
  const parts = (name || 'Analyst').trim().split(/\s+/)
  return parts.slice(0, 2).map(p => p[0]?.toUpperCase() || '').join('') || 'A'
}

export default function Sidebar({ open, close, newChat, busy, user, dbInfo, dbHistory = [], onReconnectDb, onDeleteDbHistory, onLogout, onOpenConnect, onOpenHow, onOpenProfile, history = [], activeChatId, onSelectChat, onDeleteChat }) {
  const [width, setWidth] = useState(() => {
    try {
      const saved = Number(localStorage.getItem(SIDEBAR_WIDTH_KEY))
      return Number.isFinite(saved) && saved >= MIN_WIDTH ? clampWidth(saved) : DEFAULT_WIDTH
    } catch {
      return DEFAULT_WIDTH
    }
  })

  useEffect(() => {
    try { localStorage.setItem(SIDEBAR_WIDTH_KEY, String(width)) } catch {}
  }, [width])

  const startResize = e => {
    e.preventDefault()
    const startX = e.clientX
    const startWidth = width
    const onMove = ev => setWidth(clampWidth(startWidth + (ev.clientX - startX)))
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  return <>
    {open && <button aria-label="Close sidebar" className="scrim" onClick={close}/>}
    <aside className={'rail ' + (open ? 'opened' : '')} style={{ '--rail-width': `${width}px` }}>
      <div className="brand">
        <Mark/>
        <span>SQL Query Agent</span>
        <div className="rail-size-controls" title="Adjust sidebar width">
          <button type="button" onClick={() => setWidth(w => clampWidth(w - 30))} disabled={width <= MIN_WIDTH} aria-label="Decrease sidebar width" title="Reduce sidebar width"><Minus size={12}/></button>
          <button type="button" onClick={() => setWidth(w => clampWidth(w + 30))} disabled={width >= MAX_WIDTH} aria-label="Increase sidebar width" title="Increase sidebar width"><Plus size={12}/></button>
        </div>
        <button onClick={close} className="mobile icon" aria-label="Close sidebar"><X/></button>
      </div>
      <div className="rail-actions">
        <button className="new-chat" disabled={busy} onClick={newChat}><Plus size={17}/> New chat</button>
        <button className="connect-db-btn" disabled={busy} onClick={onOpenConnect}><PlugZap size={16}/> Connect database</button>
        <button className="connect-db-btn" type="button" onClick={() => { close(); onOpenHow() }}><HelpCircle size={16}/> How to use &amp; works</button>
      </div>
      <div className="schema-head"><span>PREVIOUS DATABASES</span><Database size={14}/></div>
      <div className="db-history-list">
        {!dbHistory.length && <p className="history-empty">No previous databases.</p>}
        {dbHistory.map(item => {
          const isActive = dbInfo?.connected !== false && dbInfo?.label === item.label && dbInfo?.dialect === item.dialect
          return (
            <div key={item.id} className={'history-row' + (isActive ? ' active' : '')}>
              <button
                type="button"
                className="history-select"
                disabled={busy}
                onClick={() => onReconnectDb(item)}
                title={isActive ? `Connected: ${item.label}` : `Reconnect ${item.dialect} · ${item.label}`}
              >
                <span className={'db-dot' + (isActive ? ' live' : '')} />
                <span className="db-hist-text">
                  <strong>{item.is_default ? 'Default DB' : item.label}</strong>
                  <small>{item.dialect}{isActive ? ' · connected' : ' · click to reconnect'}</small>
                </span>
                {!isActive && <RotateCw size={12} className="db-reconn-icon" />}
              </button>
              <button
                type="button"
                className="history-del"
                disabled={busy}
                aria-label={`Remove ${item.label}`}
                title="Remove from list"
                onClick={() => onDeleteDbHistory(item.id)}
              >
                <Trash2 size={13}/>
              </button>
            </div>
          )
        })}
      </div>
      <div className="schema-head"><span>HISTORY</span><History size={14}/></div>
      <div className="history-list">
        {!history.length && <p className="history-empty">No recent chats.</p>}
        {history.map(item => (
          <div key={item.id} className={'history-row' + (item.id === activeChatId ? ' active' : '')}>
            <button type="button" className="history-select" disabled={busy} onClick={() => onSelectChat(item)} title={item.title}>
              <MessageSquare size={14}/>
              <span>{item.title}</span>
            </button>
            <button type="button" className="history-del" disabled={busy} aria-label={`Delete ${item.title}`} title="Delete chat" onClick={() => onDeleteChat(item.id)}>
              <Trash2 size={13}/>
            </button>
          </div>
        ))}
      </div>
      <div className="user-bar">
        <button type="button" className="profile-trigger" onClick={() => { close(); onOpenProfile() }} title="Open profile">
          <span className="profile-mini-avatar">{initials(user?.name)}</span>
          <span className="user-meta">
            <strong>{user?.name || 'Analyst'}</strong>
            <span>{user?.email || ''}</span>
          </span>
          <ChevronRight size={14} className="profile-chevron"/>
        </button>
        <button className="sign-out" onClick={onLogout} aria-label="Sign out" title="Sign out">
          <LogOut size={16}/>
        </button>
      </div>
      <div
        className="rail-resizer"
        onMouseDown={startResize}
        onDoubleClick={() => setWidth(DEFAULT_WIDTH)}
        title="Drag to resize sidebar (double-click to reset)"
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize sidebar"
      />
    </aside>
  </>
}
