import React, { useState } from 'react'
import { Database, Link2, RotateCcw, Unplug, X, Loader2, ShieldCheck, Copy, Check, ChevronDown } from 'lucide-react'
import { connectDb, disconnectDb, resetDb } from '../api'

const PRESETS = [
  { label: 'Supabase', url: 'postgresql+psycopg2://sql_agent_reader:PASSWORD@db.PROJECT_REF.supabase.co:5432/postgres?sslmode=require' },
  { label: 'Neon', url: 'postgresql+psycopg2://sql_agent_reader:PASSWORD@ep-ENDPOINT.REGION.aws.neon.tech/neondb?sslmode=require' },
  { label: 'MySQL', url: 'mysql+pymysql://sql_agent_reader:PASSWORD@localhost:3306/analytics' },
]

const READONLY_SQL = `CREATE ROLE sql_agent_reader WITH LOGIN PASSWORD 'CHANGE_ME_STRONG_PASSWORD';
GRANT USAGE ON SCHEMA public TO sql_agent_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO sql_agent_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT ON TABLES TO sql_agent_reader;`

export default function ConnectDbModal({ open, onClose, onConnected, currentDb }) {
  const [dbUrl, setDbUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  if (!open) return null

  async function copySql() {
    try {
      await navigator.clipboard.writeText(READONLY_SQL)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {}
  }

  async function handleConnectUrl(e) {
    e.preventDefault()
    if (busy || !dbUrl.trim()) return
    setBusy(true); setError('')
    try {
      const url = dbUrl.trim()
      const res = await connectDb(url)
      onConnected({ ...res, _meta: { dbUrl: url, isDefault: false } })
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleResetDemo() {
    if (busy) return
    setBusy(true); setError('')
    try {
      const res = await resetDb()
      onConnected({ ...res, _meta: { isDefault: true } })
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleDisconnect() {
    if (busy) return
    setBusy(true); setError('')
    try {
      const res = await disconnectDb()
      onConnected(res)
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="connect-db-title">
      <div className="modal-card">
        <div className="modal-head">
          <div className="modal-title">
            <Database size={18} />
            <h2 id="connect-db-title">Connect Read-Only Database</h2>
          </div>
          <button type="button" className="icon" aria-label="Close modal" onClick={onClose}><X size={18} /></button>
        </div>

        <p className="modal-sub">
          Active: {currentDb?.connected === false ? (
            <strong>Disconnected</strong>
          ) : (
            <><strong>{currentDb?.dialect || 'default'}</strong> · <code>{currentDb?.label || 'default database'}</code></>
          )}
        </p>

        <form className="auth-form" onSubmit={handleConnectUrl}>
          <div className="preset-row">
            <span>Templates:</span>
            {PRESETS.map(p => (
              <button key={p.label} type="button" className="preset-chip" onClick={() => setDbUrl(p.url)}>{p.label}</button>
            ))}
          </div>
          <label>
            <span><Link2 size={13} style={{ display: 'inline', verticalAlign: '-2px', marginRight: 5 }} />SQLAlchemy Read-Only Connection URL</span>
            <input
              type="text"
              placeholder="postgresql+psycopg2://sql_agent_reader:pass@host:5432/neondb?sslmode=require"
              value={dbUrl}
              onChange={e => setDbUrl(e.target.value)}
              required
            />
          </label>
          <div className="ro-note">
            <ShieldCheck size={15} />
            <span><strong>Automatic read-only:</strong> Just paste any PostgreSQL or MySQL URL — the backend locks the session to <code>READ ONLY</code> transactions and <code>sqlglot</code> blocks all non-<code>SELECT</code> queries.</span>
          </div>

          <details className="db-guide">
            <summary>
              <span>Optional: Create a dedicated read-only user in Supabase or Neon</span>
              <ChevronDown size={14} />
            </summary>
            <div className="db-guide-body">
              <ol>
                <li>Open the <strong>SQL Editor</strong> in your Supabase or Neon dashboard and run:</li>
              </ol>
              <div className="guide-code-wrap">
                <button type="button" className="copy-sql-btn" onClick={copySql} aria-label="Copy SQL">
                  {copied ? <Check size={13} /> : <Copy size={13} />}
                  <span>{copied ? 'Copied' : 'Copy'}</span>
                </button>
                <pre className="guide-code">{READONLY_SQL}</pre>
              </div>
              <ol start={2}>
                <li>Click the <strong>Supabase</strong> or <strong>Neon</strong> template above, replace <code>PASSWORD</code> and host details, and keep <code>?sslmode=require</code>.</li>
                <li>URL-encode special characters in your password (e.g. <code>@</code> → <code>%40</code>).</li>
              </ol>
            </div>
          </details>

          {error && <div role="alert" className="auth-error">{error}</div>}
          <div className="modal-actions">
            {currentDb?.connected !== false && (
              <button type="button" className="btn-secondary" disabled={busy} onClick={handleDisconnect}><Unplug size={14} /> Disconnect</button>
            )}
            <button type="button" className="btn-secondary" disabled={busy} onClick={handleResetDemo}><RotateCcw size={14} /> Use Default DB</button>
            <button type="submit" className="auth-submit" disabled={busy || !dbUrl.trim()}>
              {busy && <Loader2 size={15} className="spin" />} Connect Read-Only
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
