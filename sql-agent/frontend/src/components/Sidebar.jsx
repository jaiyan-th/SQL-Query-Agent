import React from 'react'
import { Layers3, Plus, X, LogOut, PlugZap, MessageSquare, Trash2, History, HelpCircle, ChevronRight, Database, RotateCw } from 'lucide-react'

export function Mark() {
  return <span className="brand-mark" aria-hidden="true"><Layers3 size={23} strokeWidth={2.4}/></span>
}

function initials(name) {
  const parts = (name || 'Analyst').trim().split(/\s+/)
  return parts.slice(0, 2).map(p => p[0]?.toUpperCase() || '').join('') || 'A'
}

export default function Sidebar({ open, close, newChat, busy, user, dbInfo, dbHistory = [], onReconnectDb, onDeleteDbHistory, onLogout, onOpenConnect, onOpenHow, onOpenProfile, history = [], activeChatId, onSelectChat, onDeleteChat }) {
  return <>
    {open && <button aria-label="Close sidebar" className="scrim" onClick={close}/>}
    <aside className={'rail ' + (open ? 'opened' : '')}>
      <div className="brand"><Mark/><span>SQL Query Agent</span><button onClick={close} className="mobile icon" aria-label="Close sidebar"><X/></button></div>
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
    </aside>
  </>
}
