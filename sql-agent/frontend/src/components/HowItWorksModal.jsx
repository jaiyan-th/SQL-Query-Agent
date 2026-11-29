import React from 'react'
import { X, HelpCircle, PlugZap, MessageSquareText, BarChart3, ShieldCheck } from 'lucide-react'

export default function HowItWorksModal({ open, onClose }) {
  if (!open) return null

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="how-it-works-title">
      <div className="modal-card how-modal-card">
        <div className="modal-head">
          <div className="modal-title">
            <HelpCircle size={18} />
            <h2 id="how-it-works-title">How to Use &amp; How It Works</h2>
          </div>
          <button type="button" className="icon" aria-label="Close modal" onClick={onClose}><X size={18} /></button>
        </div>

        <div className="how-modal-body">
          <div className="how-block">
            <h3>How to Use</h3>
            <div className="how-steps-list">
              <div className="how-step-item">
                <div className="how-step-num"><PlugZap size={15} /></div>
                <div>
                  <strong>1. Connect a Database (or Test with Default)</strong>
                  <p>Click <em>Connect database</em> in the sidebar and paste your Neon, Supabase, PostgreSQL, or MySQL URL. Want to try it first? Use the default demo database anytime via <em>Use Default DB</em>.</p>
                </div>
              </div>
              <div className="how-step-item">
                <div className="how-step-num"><MessageSquareText size={15} /></div>
                <div>
                  <strong>2. Ask in Plain English or Attach Files &amp; Images</strong>
                  <p>Type any question about your data, or attach CSV, JSON, SQL, TXT files or screenshots/charts using the paperclip and image buttons in the chat box.</p>
                </div>
              </div>
              <div className="how-step-item">
                <div className="how-step-num"><BarChart3 size={15} /></div>
                <div>
                  <strong>3. Inspect Results, Charts &amp; Source SQL</strong>
                  <p>View the plain-English answer, toggle between interactive Table and Chart tabs, and expand <em>Show SQL</em> to verify the exact query that ran.</p>
                </div>
              </div>
            </div>
          </div>

          <div className="how-block">
            <h3>How It Works</h3>
            <div className="how-arch-box">
              <ShieldCheck size={16} />
              <ul>
                <li><strong>Schema Discovery:</strong> Inspects available tables, views, and column types in read-only mode before generating a query.</li>
                <li><strong>AST Safety Gate:</strong> Every generated SQL statement is parsed by <code>sqlglot</code> — only single <code>SELECT</code> / <code>WITH … SELECT</code> queries are permitted.</li>
                <li><strong>Read-Only Transactions:</strong> Database connections are locked to <code>READ ONLY</code> transactions with query timeouts and a 100-row cap.</li>
                <li><strong>Multimodal Context:</strong> Attached files and images are analyzed alongside your live database schema without modifying any records.</li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
