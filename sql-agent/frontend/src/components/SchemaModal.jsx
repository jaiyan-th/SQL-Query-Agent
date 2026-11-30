import React, { useMemo, useState } from 'react'
import { X, Database, Table2, KeyRound, RefreshCw, FolderTree, Search, PlugZap, ChevronRight, ChevronDown } from 'lucide-react'

export default function SchemaModal({ open, onClose, tables = [], dbInfo, state, reload, onOpenConnect }) {
  const [query, setQuery] = useState('')
  const [expanded, setExpanded] = useState({})
  const isConnected = dbInfo?.connected !== false && !!dbInfo?.dialect
  const defaultSchemaLabel = dbInfo?.dialect === 'postgresql' ? 'public' : (dbInfo?.label || 'tables')

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase()
    const list = []
    const bySchema = new Map()
    for (const tbl of tables) {
      const dotIdx = tbl.name.indexOf('.')
      const schemaName = dotIdx > 0 ? tbl.name.slice(0, dotIdx) : defaultSchemaLabel
      const shortName = dotIdx > 0 ? tbl.name.slice(dotIdx + 1) : tbl.name
      const cols = tbl.columns || []
      const matches = !q ||
        tbl.name.toLowerCase().includes(q) ||
        schemaName.toLowerCase().includes(q) ||
        cols.some(c => c.name.toLowerCase().includes(q) || (c.type || '').toLowerCase().includes(q))
      if (!matches) continue
      if (!bySchema.has(schemaName)) {
        const entry = { schemaName, tables: [] }
        bySchema.set(schemaName, entry)
        list.push(entry)
      }
      bySchema.get(schemaName).tables.push({ ...tbl, shortName })
    }
    return list
  }, [tables, query, defaultSchemaLabel])

  if (!open) return null

  const toggleTable = name => setExpanded(prev => ({ ...prev, [name]: !prev[name] }))

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="schema-modal-title">
      <div className="modal-card schema-modal-card">
        <div className="modal-head">
          <div className="modal-title">
            <Database size={18} />
            <h2 id="schema-modal-title">Database Schema</h2>
          </div>
          <button type="button" className="icon" aria-label="Close modal" onClick={onClose}><X size={18} /></button>
        </div>

        <div className="schema-modal-bar">
          <div className="schema-modal-meta">
            {isConnected ? (
              <>
                <span className="db-dot live" />
                <strong>{dbInfo.dialect}</strong>
                <span>·</span>
                <code>{dbInfo.label}</code>
                <span>·</span>
                <span>{tables.length} {tables.length === 1 ? 'table' : 'tables'}</span>
              </>
            ) : (
              <span>No database connected</span>
            )}
          </div>
          <div className="schema-modal-actions">
            {isConnected && (
              <button type="button" className="btn-secondary" onClick={reload} disabled={state === 'loading'}>
                <RefreshCw size={14} className={state === 'loading' ? 'spin' : ''} /> Refresh
              </button>
            )}
            <button type="button" className="btn-secondary" onClick={() => { onClose(); onOpenConnect() }}>
              <PlugZap size={14} /> {isConnected ? 'Switch DB' : 'Connect'}
            </button>
          </div>
        </div>

        {isConnected && tables.length > 0 && (
          <div className="schema-search-wrap">
            <Search size={14} />
            <input
              type="search"
              placeholder="Search tables or columns..."
              value={query}
              onChange={e => setQuery(e.target.value)}
            />
          </div>
        )}

        <div className="schema-modal-body">
          {!isConnected && (
            <p className="history-empty">Connect a database to view its schemas and tables.</p>
          )}
          {isConnected && state === 'loading' && (
            <p className="history-empty">Loading schema…</p>
          )}
          {isConnected && state === 'error' && (
            <p className="history-empty">Unable to load schema. Click Refresh to retry.</p>
          )}
          {isConnected && state !== 'loading' && state !== 'error' && !groups.length && (
            <p className="history-empty">{query ? 'No matching tables or columns.' : 'No tables found.'}</p>
          )}

          {isConnected && state !== 'loading' && groups.map(group => (
            <section key={group.schemaName} className="schema-modal-section">
              <h3 className="schema-modal-group-title">
                <FolderTree size={14} />
                <span>{group.schemaName}</span>
                <small>{group.tables.length}</small>
              </h3>
              <div className="schema-clean-list">
                {group.tables.map(tbl => {
                  const isOpen = !!expanded[tbl.name] || !!query.trim()
                  const pkSet = new Set(tbl.primary_key || [])
                  const fkCols = new Set((tbl.foreign_keys || []).flatMap(fk => fk.columns || []))
                  const cols = tbl.columns || []
                  return (
                    <div key={tbl.name} className="schema-card">
                      <button
                        type="button"
                        className="schema-card-head schema-card-toggle"
                        onClick={() => toggleTable(tbl.name)}
                        aria-expanded={isOpen}
                      >
                        <div className="schema-card-title">
                          {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          <Table2 size={14} />
                          <strong>{tbl.shortName}</strong>
                        </div>
                        <span className="schema-card-stats">
                          {tbl.row_count != null ? `${tbl.row_count} rows · ` : ''}{cols.length} cols
                        </span>
                      </button>
                      {isOpen && (
                        <>
                          <div className="schema-card-table-wrap">
                            <table className="schema-card-table">
                              <thead>
                                <tr>
                                  <th>Column</th>
                                  <th>Type</th>
                                  <th>Key</th>
                                </tr>
                              </thead>
                              <tbody>
                                {cols.map(col => (
                                  <tr key={col.name}>
                                    <td><code>{col.name}</code></td>
                                    <td>{col.type}</td>
                                    <td>
                                      {pkSet.has(col.name) && <span className="schema-key-pill"><KeyRound size={10} /> PK</span>}
                                      {fkCols.has(col.name) && <span className="schema-key-pill">FK</span>}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                          {(tbl.foreign_keys || []).length > 0 && (
                            <div className="schema-card-fks">
                              {(tbl.foreign_keys || []).map((fk, idx) => (
                                <span key={idx}>{(fk.columns || []).join(', ')} → {fk.table} ({(fk.target_columns || []).join(', ')})</span>
                              ))}
                            </div>
                          )}
                        </>
                      )}
                    </div>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
      </div>
    </div>
  )
}
