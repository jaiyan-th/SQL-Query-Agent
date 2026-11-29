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
                  <strong>1. Connect your database (or test with the default one)</strong>
                  <p>Click <em>Connect database</em> in the sidebar and paste your Neon, Supabase, PostgreSQL, or MySQL link. Just want to try it out? Click <em>Use Default DB</em> to test with sample data.</p>
                </div>
              </div>
              <div className="how-step-item">
                <div className="how-step-num"><MessageSquareText size={15} /></div>
                <div>
                  <strong>2. Ask questions in plain English or upload files</strong>
                  <p>Type any question (like &ldquo;How many customers do we have?&rdquo;), or attach CSV, JSON, SQL, TXT files and screenshots using the paperclip and image buttons.</p>
                </div>
              </div>
              <div className="how-step-item">
                <div className="how-step-num"><BarChart3 size={15} /></div>
                <div>
                  <strong>3. Read your answer, charts, and SQL</strong>
                  <p>Get a clear answer in plain English, switch between Table and Chart views, and click <em>Show SQL</em> anytime to see the exact query that ran.</p>
                </div>
              </div>
            </div>
          </div>

          <div className="how-block">
            <h3>How It Works</h3>
            <div className="how-arch-box">
              <ShieldCheck size={16} />
              <ul>
                <li><strong>Looks at your tables first:</strong> Checks your table and column names so it writes accurate queries.</li>
                <li><strong>100% read-only safety:</strong> Only read queries are allowed — it can never edit, delete, or drop your data.</li>
                <li><strong>Runs safely with limits:</strong> Every query runs in read-only mode with a timeout and a 100-row limit so your database stays fast.</li>
                <li><strong>Understands files &amp; images:</strong> Any file or screenshot you attach is read alongside your database to help answer your question.</li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
