import React, { useEffect, useRef, useState } from 'react'
import { ArrowUp, ArrowUpRight, Users, Trophy, TrendingUp, Database, LoaderCircle, Paperclip, ImagePlus, FileText, X } from 'lucide-react'
import MessageBubble from './MessageBubble'

const ideas = [
  [Users, 'Customer count', 'How many customers do we have?'],
  [Trophy, 'Top customers', 'Top 5 customers by total spend'],
  [TrendingUp, 'Revenue trend', 'Revenue by month this year']
]

const MAX_ATTACHMENTS = 5
const MAX_IMAGE_BYTES = 4 * 1024 * 1024
const MAX_FILE_BYTES = 1024 * 1024
const IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif'])

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`))
    reader.readAsDataURL(file)
  })
}

function readFileAsText(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || '').slice(0, 24000))
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`))
    reader.readAsText(file)
  })
}

export default function Chat({ messages, busy, send, draft, setDraft }) {
  const end = useRef(null)
  const input = useRef(null)
  const fileInput = useRef(null)
  const imgInput = useRef(null)
  const [attachments, setAttachments] = useState([])
  const [attachError, setAttachError] = useState('')

  useEffect(() => { if (messages.length) end.current?.scrollIntoView({ block: 'end' }) }, [messages, busy])

  async function addFiles(fileList, forceKind) {
    setAttachError('')
    const incoming = Array.from(fileList || [])
    if (!incoming.length) return
    if (attachments.length + incoming.length > MAX_ATTACHMENTS) {
      setAttachError(`You can attach up to ${MAX_ATTACHMENTS} files or images per message.`)
      return
    }
    const next = []
    for (const file of incoming) {
      const isImage = forceKind === 'image' || IMAGE_TYPES.has(file.type)
      if (isImage) {
        if (!IMAGE_TYPES.has(file.type)) {
          setAttachError(`${file.name}: supported images are PNG, JPG, WEBP, and GIF.`)
          continue
        }
        if (file.size > MAX_IMAGE_BYTES) {
          setAttachError(`${file.name}: image must be 4 MB or smaller.`)
          continue
        }
        try {
          const data_url = await readFileAsDataUrl(file)
          next.push({ name: file.name, mime_type: file.type, kind: 'image', data_url })
        } catch (err) {
          setAttachError(err.message)
        }
      } else {
        if (file.size > MAX_FILE_BYTES) {
          setAttachError(`${file.name}: text/data file must be 1 MB or smaller.`)
          continue
        }
        try {
          const text_content = await readFileAsText(file)
          next.push({ name: file.name, mime_type: file.type || 'text/plain', kind: 'file', text_content })
        } catch (err) {
          setAttachError(err.message)
        }
      }
    }
    if (next.length) setAttachments(prev => [...prev, ...next].slice(0, MAX_ATTACHMENTS))
  }

  function handlePaste(e) {
    const items = Array.from(e.clipboardData?.items || [])
    const pastedImages = items.filter(it => it.kind === 'file' && IMAGE_TYPES.has(it.type)).map(it => it.getAsFile()).filter(Boolean)
    if (pastedImages.length) {
      e.preventDefault()
      addFiles(pastedImages, 'image')
    }
  }

  async function submit(value, items = attachments) {
    const text = value.trim()
    if ((!text && !items.length) || busy) return
    setDraft('')
    setAttachments([])
    setAttachError('')
    const ok = await send(text, items)
    if (!ok) {
      setDraft(value)
      setAttachments(items)
    }
    requestAnimationFrame(() => input.current?.focus())
  }

  return <><section className="chat-area" aria-label="Conversation">
    {!messages.length ? <div className="welcome"><div className="welcome-icon"><Database size={33}/><span/></div>
      <h1>Ask your data<br/><em>a question.</em></h1>
      <p>Explore your database in plain English, or attach CSV, SQL, JSON, or image files.</p>
      <div className="ideas">{ideas.map(([Icon,title,q]) => <button key={q} disabled={busy} onClick={() => submit(q, [])}>
        <div><Icon size={19}/><ArrowUpRight size={14}/></div><strong>{title}</strong><span>{q}</span></button>)}</div>
    </div> : <div className="conversation">{messages.map((entry,i) => <MessageBubble key={i} entry={entry}/>)}
    {busy && <div role="status" className="loading"><LoaderCircle className="spin" size={16}/> Querying your database…</div>}<div ref={end}/></div>}
    </section><div className="composer-wrap"><form className="composer" onSubmit={e => { e.preventDefault(); submit(draft) }}>
      {!!attachments.length && (
        <div className="composer-attachments">
          {attachments.map((att, idx) => (
            <div key={`${att.name}-${idx}`} className="attach-chip">
              {att.kind === 'image' ? <img src={att.data_url} alt={att.name} className="attach-thumb" /> : <FileText size={14} />}
              <span className="attach-name">{att.name}</span>
              <button type="button" className="attach-remove" aria-label={`Remove ${att.name}`} onClick={() => setAttachments(prev => prev.filter((_, i) => i !== idx))}>
                <X size={12} />
              </button>
            </div>
          ))}
        </div>
      )}
      {attachError && <p className="attach-error" role="alert">{attachError}</p>}
      <textarea ref={input} aria-label="Question" placeholder="Ask a question about your data, or attach a file/image…" value={draft} maxLength={4000} disabled={busy}
        onPaste={handlePaste}
        onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(draft) } }}/>
      <input ref={fileInput} type="file" accept=".csv,.tsv,.json,.txt,.md,.sql,.log,.yaml,.yml,.xml" multiple hidden
        onChange={e => { addFiles(e.target.files, 'file'); e.target.value = '' }} />
      <input ref={imgInput} type="file" accept="image/png,image/jpeg,image/webp,image/gif" multiple hidden
        onChange={e => { addFiles(e.target.files, 'image'); e.target.value = '' }} />
      <div className="composer-actions">
        <div className="composer-tools">
          <button type="button" className="attach-btn" title="Attach file (CSV, JSON, SQL, TXT)" aria-label="Attach file" disabled={busy} onClick={() => fileInput.current?.click()}>
            <Paperclip size={16} />
          </button>
          <button type="button" className="attach-btn" title="Attach image (PNG, JPG, WEBP, GIF)" aria-label="Attach image" disabled={busy} onClick={() => imgInput.current?.click()}>
            <ImagePlus size={16} />
          </button>
          <span><span className="key">↵</span> Enter to send</span>
        </div>
        <button className="send-btn" aria-label="Send question" disabled={busy || (!draft.trim() && !attachments.length)}><ArrowUp size={19}/></button>
      </div>
    </form></div></>
}
