import { useState, useRef } from 'react'
import EmojiPicker from 'emoji-picker-react'
import api from '../api'

const MAX_FILE_BYTES  = 20 * 1024 * 1024
const MAX_IMAGE_BYTES =  3 * 1024 * 1024
const IMAGE_TYPES = ['image/jpeg','image/png','image/gif','image/webp']

export default function MessageInput({ onSend, replyTo, onCancelReply, disabled }) {
  const [text, setText]         = useState('')
  const [showEmoji, setShowEmoji] = useState(false)
  const [files, setFiles]       = useState([])   // [{file, comment}]
  const [sending, setSending]   = useState(false)
  const fileRef = useRef()
  const textRef = useRef()

  const addFiles = (newFiles) => {
    const validated = []
    for (const f of newFiles) {
      const isImage = IMAGE_TYPES.includes(f.type)
      const limit   = isImage ? MAX_IMAGE_BYTES : MAX_FILE_BYTES
      if (f.size > limit) {
        alert(`"${f.name}" is too large (max ${isImage ? '3' : '20'} MB)`)
        continue
      }
      validated.push({ file: f, comment: '' })
    }
    setFiles(prev => [...prev, ...validated])
  }

  const submit = async () => {
    const content = text.trim()
    if (!content && files.length === 0) return
    if (sending) return
    setSending(true)
    try {
      const sentMsg = await onSend(content || '', replyTo?.id)
      if (!sentMsg) return
      for (const { file, comment } of files) {
        const fd = new FormData()
        fd.append('file', file)
        fd.append('message_id', sentMsg.id)
        fd.append('comment', comment)
        try { await api.post('/files/upload', fd) }
        catch (e) { console.error('Upload failed:', e?.response?.data?.detail || e.message) }
      }
      setText(''); setFiles([])
      if (onCancelReply) onCancelReply()
      textRef.current?.focus()
    } finally { setSending(false) }
  }

  const keyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() }
  }

  const onPaste = (e) => {
    const items = e.clipboardData?.items
    if (!items) return
    const pasted = []
    for (const item of items) {
      if (item.kind === 'file') { const f = item.getAsFile(); if (f) pasted.push(f) }
    }
    if (pasted.length) addFiles(pasted)
  }

  return (
    <div className="input-area" style={{ position:'relative' }}>
      {replyTo && (
        <div className="reply-preview">
          <span>↩ Replying to <strong>{replyTo.sender_username}</strong>: {replyTo.content?.slice(0,60)}</span>
          <button onClick={onCancelReply}>✕</button>
        </div>
      )}

      {/* File previews with comment field (§2.6.3) */}
      {files.length > 0 && (
        <div style={{ display:'flex', flexDirection:'column', gap:'.3rem', marginBottom:'.4rem' }}>
          {files.map((entry, i) => (
            <div key={i} style={{ display:'flex', alignItems:'center', gap:'.4rem', background:'var(--bg3)', border:'1px solid var(--border)', borderRadius:'6px', padding:'.3rem .5rem' }}>
              <span style={{ fontSize:'.8rem', flexShrink:0 }}>📎 {entry.file.name}</span>
              <input
                placeholder="Add a comment…"
                value={entry.comment}
                onChange={e => setFiles(prev => prev.map((f,j) => j===i ? {...f, comment: e.target.value} : f))}
                style={{ flex:1, background:'none', border:'none', color:'var(--text)', fontSize:'.8rem', outline:'none', minWidth:0 }}
              />
              <button onClick={() => setFiles(prev => prev.filter((_,j) => j!==i))}
                style={{ background:'none', border:'none', cursor:'pointer', color:'var(--text2)', fontSize:'.9rem', flexShrink:0 }}>✕</button>
            </div>
          ))}
        </div>
      )}

      <div className="input-row">
        <button className="input-btn" onClick={() => fileRef.current?.click()} title="Attach file">📎</button>
        <input ref={fileRef} type="file" multiple hidden
          onChange={e => { addFiles(Array.from(e.target.files)); e.target.value='' }} />
        <textarea ref={textRef} rows={1}
          placeholder={disabled ? 'You cannot send messages here' : 'Type a message… (Enter to send, Shift+Enter for newline)'}
          value={text}
          onChange={e => { setText(e.target.value); autoResize(e.target) }}
          onKeyDown={keyDown} onPaste={onPaste} disabled={disabled||sending} />
        <button className="input-btn" onClick={() => setShowEmoji(s => !s)} title="Emoji">😊</button>
        <button className="input-btn" onClick={submit} title="Send" disabled={disabled||sending}>
          {sending ? '…' : '➤'}
        </button>
      </div>

      {showEmoji && (
        <div className="emoji-picker-wrap">
          <EmojiPicker onEmojiClick={d => { setText(t => t+d.emoji); setShowEmoji(false); textRef.current?.focus() }}
            theme="dark" height={380} />
        </div>
      )}
    </div>
  )
}

function autoResize(el) {
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 120)+'px'
}
