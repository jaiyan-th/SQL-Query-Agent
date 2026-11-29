import React from 'react'
import { X, User, Database, MessageSquare, LogOut, PlugZap, Trash2 } from 'lucide-react'

function initials(name) {
  const parts = (name || 'Analyst').trim().split(/\s+/)
  return parts.slice(0, 2).map(p => p[0]?.toUpperCase() || '').join('') || 'A'
}

export default function ProfileModal({ open, onClose, user, dbInfo, historyCount, onOpenConnect, onClearHistory, onLogout }) {
  if (!open) return null

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="profile-modal-title">
      <div className="modal-card profile-modal-card">
        <div className="modal-head">
          <div className="modal-title">
            <User size={18} />
            <h2 id="profile-modal-title">Profile &amp; Workspace</h2>
          </div>
          <button type="button" className="icon" aria-label="Close modal" onClick={onClose}><X size={18} /></button>
        </div>

        <div className="profile-hero">
          <div className="profile-avatar">{initials(user?.name)}</div>
          <div className="profile-identity">
            <strong>{user?.name || 'Analyst'}</strong>
            <span>{user?.email || 'No email'}</span>
          </div>
        </div>

        <div className="profile-stats">
          <div className="profile-stat-card">
            <Database size={16} />
            <div>
              <small>Active Database</small>
              <strong>
                {dbInfo?.connected === false
                  ? 'Disconnected'
                  : `${dbInfo?.dialect || 'default'} · ${dbInfo?.label || 'default'}`}
              </strong>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => { onClose(); onOpenConnect() }}
            >
              <PlugZap size={14} /> Manage
            </button>
          </div>

          <div className="profile-stat-card">
            <MessageSquare size={16} />
            <div>
              <small>Saved Conversations</small>
              <strong>{historyCount} {historyCount === 1 ? 'chat' : 'chats'}</strong>
            </div>
            {historyCount > 0 && (
              <button
                type="button"
                className="btn-secondary"
                onClick={onClearHistory}
              >
                <Trash2 size={14} /> Clear
              </button>
            )}
          </div>
        </div>

        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onClose}>Close</button>
          <button type="button" className="auth-submit" onClick={() => { onClose(); onLogout() }}>
            <LogOut size={15} /> Sign out
          </button>
        </div>
      </div>
    </div>
  )
}
