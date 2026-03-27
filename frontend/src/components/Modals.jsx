import { useState, useEffect } from 'react'
import api from '../api'

export function CreateRoomModal({ onClose, onCreated }) {
  const [form, setForm] = useState({ name: '', description: '', is_public: true })
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    try {
      const r = await api.post('/rooms', form)
      onCreated(r.data)
      onClose()
    } catch (err) {
      setError(err.response?.data?.detail || 'Error creating room')
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>Create Room</h2>
        <form onSubmit={submit}>
          <div className="field">
            <label>Room Name</label>
            <input value={form.name} onChange={e => setForm(f=>({...f, name:e.target.value}))} required />
          </div>
          <div className="field">
            <label>Description</label>
            <input value={form.description} onChange={e => setForm(f=>({...f, description:e.target.value}))} />
          </div>
          <div className="field" style={{flexDirection:'row',alignItems:'center',gap:'.5rem'}}>
            <input type="checkbox" id="pub" checked={form.is_public} onChange={e => setForm(f=>({...f, is_public:e.target.checked}))} />
            <label htmlFor="pub">Public room</label>
          </div>
          {error && <p className="error-msg">{error}</p>}
          <div className="modal-actions">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary">Create</button>
          </div>
        </form>
      </div>
    </div>
  )
}

export function RoomBansModal({ roomId, onClose }) {
  const [bans, setBans] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get(`/rooms/${roomId}/bans`).then(r => setBans(r.data)).finally(() => setLoading(false))
  }, [roomId])

  const unban = async (userId) => {
    await api.delete(`/rooms/${roomId}/ban/${userId}`)
    setBans(b => b.filter(x => x.user_id !== userId))
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>Banned Users</h2>
        {loading && <p className="text-muted">Loading…</p>}
        {!loading && bans.length === 0 && <p className="text-muted">No bans.</p>}
        {bans.map(b => (
          <div key={b.id} className="friend-item">
            <span className="flex-1">{b.username}</span>
            <span className="text-muted text-sm">by {b.banned_by_username || '?'}</span>
            <button className="btn btn-ghost btn-sm" onClick={() => unban(b.user_id)}>Unban</button>
          </div>
        ))}
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  )
}

export function InviteModal({ roomId, onClose }) {
  const [username, setUsername] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await api.post(`/rooms/${roomId}/invite`, { username })
      setMsg(`Invited ${username}!`)
      setUsername('')
    } catch (err) {
      setError(err.response?.data?.detail || 'Error')
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>Invite User</h2>
        <form onSubmit={submit}>
          <div className="field">
            <label>Username</label>
            <input value={username} onChange={e => setUsername(e.target.value)} required />
          </div>
          {msg && <p style={{color:'var(--success)',fontSize:'.85rem'}}>{msg}</p>}
          {error && <p className="error-msg">{error}</p>}
          <div className="modal-actions">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Close</button>
            <button type="submit" className="btn btn-primary">Invite</button>
          </div>
        </form>
      </div>
    </div>
  )
}

export function FriendRequestModal({ onClose }) {
  const [username, setUsername] = useState('')
  const [message, setMessage] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await api.post('/friends/requests', { username, message })
      setMsg(`Friend request sent to ${username}!`)
      setUsername('')
    } catch (err) {
      setError(err.response?.data?.detail || 'Error')
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>Send Friend Request</h2>
        <form onSubmit={submit}>
          <div className="field">
            <label>Username</label>
            <input value={username} onChange={e => setUsername(e.target.value)} required />
          </div>
          <div className="field">
            <label>Message (optional)</label>
            <input value={message} onChange={e => setMessage(e.target.value)} />
          </div>
          {msg && <p style={{color:'var(--success)',fontSize:'.85rem'}}>{msg}</p>}
          {error && <p className="error-msg">{error}</p>}
          <div className="modal-actions">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Close</button>
            <button type="submit" className="btn btn-primary">Send</button>
          </div>
        </form>
      </div>
    </div>
  )
}

export function SettingsModal({ user, onClose, onLogout, onProfileUpdate }) {
  const [tab, setTab] = useState('profile')
  const [pwd, setPwd] = useState({ old_password: '', new_password: '' })
  const [pwdMsg, setPwdMsg] = useState('')
  const [pwdErr, setPwdErr] = useState('')
  const [sessions, setSessions] = useState([])
  const [blocked, setBlocked] = useState([])

  // Profile state
  const [displayName, setDisplayName] = useState(user?.display_name || '')
  const [bio, setBio] = useState(user?.bio || '')
  const [statusMessage, setStatusMessage] = useState(user?.status_message || '')
  const [manualStatus, setManualStatus] = useState(user?.manual_status || '')
  const [avatarFile, setAvatarFile] = useState(null)
  const [avatarPreview, setAvatarPreview] = useState(
    user?.avatar_url ? `${user.avatar_url}?token=${encodeURIComponent(localStorage.getItem('token') || '')}` : null
  )
  const [profileMsg, setProfileMsg] = useState('')
  const [profileErr, setProfileErr] = useState('')

  useEffect(() => {
    if (tab === 'sessions') api.get('/auth/sessions').then(r => setSessions(r.data))
    if (tab === 'blocked')  api.get('/friends/bans/mine').then(r => setBlocked(r.data))
  }, [tab])

  const saveProfile = async () => {
    setProfileMsg(''); setProfileErr('')
    try {
      // Upload avatar if changed
      if (avatarFile) {
        const fd = new FormData()
        fd.append('file', avatarFile)
        await api.post('/files/avatar', fd)
      }
      // Update text fields
      await api.patch('/auth/profile', {
        display_name: displayName,
        bio,
        status_message: statusMessage,
        manual_status: manualStatus || null,
      })
      setProfileMsg('Profile saved!')
      if (onProfileUpdate) onProfileUpdate()
    } catch (err) {
      setProfileErr(err.response?.data?.detail || 'Error saving profile')
    }
  }

  const changePassword = async (e) => {
    e.preventDefault()
    setPwdErr(''); setPwdMsg('')
    try {
      await api.post('/auth/change-password', pwd)
      setPwdMsg('Password changed!')
      setPwd({ old_password: '', new_password: '' })
    } catch (err) {
      setPwdErr(err.response?.data?.detail || 'Error')
    }
  }

  const revokeSession = async (id) => {
    await api.delete(`/auth/sessions/${id}`)
    setSessions(s => s.filter(x => x.id !== id))
  }

  const unblockUser = async (userId) => {
    await api.delete(`/friends/ban/${userId}`)
    setBlocked(b => b.filter(x => x.user_id !== userId))
  }

  const deleteAccount = async () => {
    if (!confirm('Delete your account? This cannot be undone!')) return
    try {
      await api.delete('/auth/account')
      onLogout()
    } catch {}
  }

  const STATUSES = [
    { value: '', label: 'Auto (online/afk/offline)' },
    { value: 'online', label: '🟢 Online' },
    { value: 'away', label: '🟡 Away' },
    { value: 'busy', label: '🔴 Busy' },
    { value: 'invisible', label: '⚫ Invisible' },
  ]

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 540 }} onClick={e => e.stopPropagation()}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'.75rem' }}>
          <h2 style={{ margin:0 }}>Settings — {user?.username}</h2>
          <button onClick={onClose} style={{ background:'none', border:'none', color:'var(--text2)', cursor:'pointer', fontSize:'1.2rem', lineHeight:1, padding:'2px 6px', borderRadius:4 }} title="Close">✕</button>
        </div>
        <div className="tabs">
          {['profile', 'password', 'sessions', 'blocked', 'danger'].map(t => (
            <button key={t} className={`tab${tab === t ? ' active' : ''}`} onClick={() => setTab(t)}>
              {t.charAt(0).toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>

        {tab === 'profile' && (
          <div>
            {/* Avatar */}
            <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', marginBottom: '1rem' }}>
              <div style={{ width: 64, height: 64, borderRadius: '50%', background: 'var(--bg3)', border: '2px solid var(--border)', overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '1.5rem', flexShrink: 0 }}>
                {avatarPreview
                  ? <img src={avatarPreview} alt="avatar" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                  : (user?.username?.[0] || '?').toUpperCase()
                }
              </div>
              <div>
                <label className="btn btn-ghost btn-sm" style={{ cursor: 'pointer' }}>
                  Upload Photo
                  <input type="file" accept="image/*" hidden onChange={e => {
                    const f = e.target.files[0]
                    if (!f) return
                    setAvatarFile(f)
                    setAvatarPreview(URL.createObjectURL(f))
                  }} />
                </label>
                <p style={{ fontSize: '.75rem', color: 'var(--text2)', marginTop: '.25rem' }}>Max 3 MB. JPG, PNG, GIF, WebP.</p>
              </div>
            </div>

            <div className="field">
              <label>Display Name</label>
              <input value={displayName} onChange={e => setDisplayName(e.target.value)} maxLength={100} placeholder={user?.username} />
            </div>
            <div className="field">
              <label>Bio</label>
              <input value={bio} onChange={e => setBio(e.target.value)} maxLength={300} placeholder="A short bio…" />
            </div>
            <div className="field">
              <label>Status Message</label>
              <input value={statusMessage} onChange={e => setStatusMessage(e.target.value)} maxLength={150} placeholder="What are you up to?" />
            </div>
            <div className="field">
              <label>Status</label>
              <select value={manualStatus} onChange={e => setManualStatus(e.target.value)}
                style={{ background: 'var(--bg3)', border: '1px solid var(--border)', borderRadius: 'var(--radius)', color: 'var(--text)', padding: '.4rem .6rem' }}>
                {STATUSES.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
              </select>
            </div>

            {profileMsg && <p style={{ color: 'var(--success)', fontSize: '.85rem' }}>{profileMsg}</p>}
            {profileErr && <p className="error-msg">{profileErr}</p>}

            <div className="modal-actions">
              <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
              <button className="btn btn-primary" onClick={saveProfile}>Save Profile</button>
            </div>
          </div>
        )}

        {tab === 'password' && (
          <form onSubmit={changePassword}>
            <div className="field">
              <label>Current Password</label>
              <input type="password" value={pwd.old_password} onChange={e => setPwd(p => ({ ...p, old_password: e.target.value }))} required />
            </div>
            <div className="field">
              <label>New Password</label>
              <input type="password" value={pwd.new_password} onChange={e => setPwd(p => ({ ...p, new_password: e.target.value }))} required minLength={6} />
            </div>
            {pwdMsg && <p style={{ color: 'var(--success)', fontSize: '.85rem' }}>{pwdMsg}</p>}
            {pwdErr && <p className="error-msg">{pwdErr}</p>}
            <div className="modal-actions">
              <button type="button" className="btn btn-ghost" onClick={onClose}>Close</button>
              <button type="submit" className="btn btn-primary">Change Password</button>
            </div>
          </form>
        )}

        {tab === 'sessions' && (
          <div>
            {sessions.length === 0 && <p className="text-muted text-sm mt-2">No active sessions.</p>}
            {sessions.map(s => (
              <div key={s.id} className="friend-item" style={{ flexDirection: 'column', alignItems: 'flex-start', gap: '.2rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', alignItems: 'center' }}>
                  <span className="text-sm">{s.ip_address} {s.is_current && <strong>(current)</strong>}</span>
                  <button className="btn btn-danger btn-sm" onClick={() => revokeSession(s.id)}>Revoke</button>
                </div>
                <span className="text-muted" style={{ fontSize: '.75rem' }}>{s.user_agent?.slice(0, 60)}</span>
              </div>
            ))}
            <div className="modal-actions">
              <button className="btn btn-ghost" onClick={onClose}>Close</button>
            </div>
          </div>
        )}

        {tab === 'blocked' && (
          <div>
            {blocked.length === 0 && <p className="text-muted text-sm mt-2">No blocked users.</p>}
            {blocked.map(b => (
              <div key={b.user_id} className="friend-item">
                <span style={{ flex: 1 }}>{b.username}</span>
                <button className="btn btn-ghost btn-sm" onClick={() => unblockUser(b.user_id)}>Unblock</button>
              </div>
            ))}
            <div className="modal-actions">
              <button className="btn btn-ghost" onClick={onClose}>Close</button>
            </div>
          </div>
        )}

        {tab === 'danger' && (
          <div>
            <p className="text-muted text-sm mt-2">Deleting your account will remove all your owned rooms and their messages permanently.</p>
            <div className="modal-actions">
              <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
              <button className="btn btn-danger" onClick={deleteAccount}>Delete Account</button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

// ── ConfirmModal — replaces browser confirm() (§4.5) ──────
export function ConfirmModal({ message, onConfirm, onClose }) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 360 }} onClick={e => e.stopPropagation()}>
        <h2>Confirm</h2>
        <p style={{ fontSize: '.9rem', color: 'var(--text2)', marginBottom: '1rem' }}>{message}</p>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-danger" onClick={onConfirm}>Confirm</button>
        </div>
      </div>
    </div>
  )
}

// ── ManageAdminsModal (§2.4.7 — promote/demote admins) ────
export function ManageAdminsModal({ roomId, ownerId, currentUserId, onClose, onChanged }) {
  const [members, setMembers] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get(`/rooms/${roomId}/members`)
      .then(r => setMembers(r.data))
      .finally(() => setLoading(false))
  }, [roomId])

  const promote = async (userId) => {
    setError('')
    try {
      await api.post(`/rooms/${roomId}/admin/${userId}`)
      setMembers(ms => ms.map(m => m.user_id === userId ? { ...m, is_admin: true } : m))
      onChanged()
    } catch (err) { setError(err.response?.data?.detail || 'Error') }
  }

  const demote = async (userId) => {
    setError('')
    try {
      await api.delete(`/rooms/${roomId}/admin/${userId}`)
      setMembers(ms => ms.map(m => m.user_id === userId ? { ...m, is_admin: false } : m))
      onChanged()
    } catch (err) { setError(err.response?.data?.detail || 'Error') }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 420 }} onClick={e => e.stopPropagation()}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:'1rem' }}>
          <h2 style={{ margin:0 }}>Manage Admins</h2>
          <button onClick={onClose} style={{ background:'none', border:'none', color:'var(--text2)', cursor:'pointer', fontSize:'1.2rem' }}>✕</button>
        </div>
        {loading && <p className="text-muted">Loading…</p>}
        {error && <p className="error-msg">{error}</p>}
        {members.filter(m => m.user_id !== currentUserId).map(m => (
          <div key={m.user_id} className="friend-item">
            <div style={{ flex:1 }}>
              <div style={{ fontWeight: m.is_admin ? 600 : 400 }}>{m.display_name || m.username}</div>
              <div style={{ fontSize:'.75rem', color:'var(--text2)' }}>
                {m.user_id === ownerId ? 'Owner' : m.is_admin ? 'Admin' : 'Member'}
              </div>
            </div>
            {m.user_id !== ownerId && (
              m.is_admin
                ? <button className="btn btn-ghost btn-sm" onClick={() => demote(m.user_id)}>Remove Admin</button>
                : <button className="btn btn-primary btn-sm" onClick={() => promote(m.user_id)}>Make Admin</button>
            )}
          </div>
        ))}
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  )
}
