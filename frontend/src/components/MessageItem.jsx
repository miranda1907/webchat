import { useState } from 'react'
import { format } from 'date-fns'
import api from '../api'

export default function MessageItem({ msg, currentUser, isAdmin, onReply, onUpdate }) {
  const [editing, setEditing] = useState(false)
  const [editText, setEditText] = useState(msg.content)
  const [loading, setLoading] = useState(false)

  const isMine = msg.sender_id === currentUser?.id
  const canDelete = isMine || isAdmin
  const canEdit = isMine && !msg.is_deleted

  const saveEdit = async () => {
    if (!editText.trim()) return
    setLoading(true)
    try {
      const r = await api.patch(`/messages/${msg.id}`, { content: editText })
      onUpdate(r.data)
      setEditing(false)
    } catch {}
    setLoading(false)
  }

  const deleteMsg = async () => {
    if (!confirm('Delete this message?')) return
    try { await api.delete(`/messages/${msg.id}`) } catch {}
  }

  const initial = (msg.sender_username || '?')[0].toUpperCase()

  return (
    <div className="msg-row">
      <div className="msg-avatar" style={{ background: avatarColor(msg.sender_username) }}>
        {initial}
      </div>
      <div className="msg-body">
        <div className="msg-meta">
          <span className="msg-author">{msg.sender_username || '[deleted]'}</span>
          <span className="msg-time">{format(new Date(msg.created_at), 'HH:mm')}</span>
          {msg.edited_at && <span className="msg-edited">(edited)</span>}
        </div>

        {msg.reply_to_id && !msg.is_deleted && (
          <div className="msg-reply">
            <strong>{msg.reply_to_sender}</strong>: {msg.reply_to_content?.slice(0, 80)}
          </div>
        )}

        {editing ? (
          <div>
            <textarea
              value={editText}
              onChange={e => setEditText(e.target.value)}
              rows={2}
              style={{ width:'100%', background:'var(--bg3)', border:'1px solid var(--border)', borderRadius:'6px', color:'var(--text)', padding:'.4rem', fontFamily:'inherit', fontSize:'.9rem' }}
              onKeyDown={e => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); saveEdit() }
                if (e.key === 'Escape') setEditing(false)
              }}
              autoFocus
            />
            <div style={{ display:'flex', gap:'.4rem', marginTop:'.3rem' }}>
              <button className="btn btn-primary btn-sm" onClick={saveEdit} disabled={loading}>Save</button>
              <button className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
            </div>
          </div>
        ) : (
          // Only show text if it's not blank (file-only messages have content=" ")
          !msg.is_deleted && msg.content?.trim() ? (
            <p className="msg-text">{msg.content}</p>
          ) : msg.is_deleted ? (
            <p className="msg-text deleted">[message deleted]</p>
          ) : null
        )}

        {msg.attachments?.length > 0 && !msg.is_deleted && (
          <div className="attachments">
            {msg.attachments.map(att => (
              <AttachmentView key={att.id} att={att} />
            ))}
          </div>
        )}
      </div>

      {!msg.is_deleted && (
        <div className="msg-actions">
          <button title="Reply" onClick={() => onReply(msg)}>↩</button>
          {canEdit && <button title="Edit" onClick={() => { setEditing(true); setEditText(msg.content) }}>✏️</button>}
          {canDelete && <button title="Delete" onClick={deleteMsg}>🗑️</button>}
        </div>
      )}
    </div>
  )
}

function AttachmentView({ att }) {
  const isImage = att.mime_type?.startsWith('image/')
  // Include token in URL so the browser's native <img> / <a> requests are authenticated
  const token = localStorage.getItem('token')
  const url = `/api/files/${att.id}?token=${encodeURIComponent(token || '')}`

  return (
    <div>
      {isImage ? (
        <img
          src={url}
          alt={att.original_name}
          className="attachment-img"
          onClick={() => window.open(url, '_blank')}
          onError={e => { e.target.style.display = 'none' }}
        />
      ) : (
        <div className="attachment">
          📎 <a href={url} target="_blank" rel="noreferrer">{att.original_name}</a>
          <span className="text-muted text-sm">({formatSize(att.file_size)})</span>
        </div>
      )}
      {att.comment && <p className="text-sm text-muted mt-1">{att.comment}</p>}
    </div>
  )
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`
}

function avatarColor(name) {
  const colors = ['#5865f2','#eb459e','#ed4245','#faa81a','#3ba55c','#00b0f4']
  if (!name) return colors[0]
  let h = 0
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) % colors.length
  return colors[Math.abs(h) % colors.length]
}
