import { useState, useEffect, useRef } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useWs } from '../contexts/WsContext'
import ChatWindow from '../components/ChatWindow'
import {
  CreateRoomModal, RoomBansModal, InviteModal,
  FriendRequestModal, SettingsModal, ConfirmModal, ManageAdminsModal
} from '../components/Modals'
import api from '../api'

export default function ChatPage() {
  const { user, setUser, logout } = useAuth()
  const { on, connected, send } = useWs()

  const [activeRoom, setActiveRoom] = useState(null)
  const [activeDm, setActiveDm]     = useState(null)
  const activeRoomRef = useRef(null)
  const activeDmRef   = useRef(null)

  const [myRooms,         setMyRooms]         = useState([])
  const [friends,         setFriends]         = useState([])
  const [blockedUsers,    setBlockedUsers]     = useState([])
  const [personalChats,   setPersonalChats]   = useState([])
  const [presence,        setPresence]        = useState({})
  const [pendingRequests, setPendingRequests] = useState([])
  const [pendingInvites,  setPendingInvites]  = useState([])
  const [members,         setMembers]         = useState([])
  const [sentRequests,    setSentRequests]    = useState(new Set())

  const [modal,    setModal]    = useState(null)
  const [confirmCfg, setConfirmCfg] = useState(null) // { message, onConfirm }
  const [sideTab,  setSideTab]  = useState('rooms')
  const [catalog,  setCatalog]  = useState([])
  const [catalogQ, setCatalogQ] = useState('')

  useEffect(() => { activeRoomRef.current = activeRoom }, [activeRoom])
  useEffect(() => { activeDmRef.current   = activeDm   }, [activeDm])

  const refreshFriends = () => {
    api.get('/friends').then(r => setFriends(r.data))
    api.get('/friends/bans/mine').then(r => setBlockedUsers(r.data))
    api.get('/friends/chats').then(r => setPersonalChats(r.data))
  }
  const refreshUser = () => api.get('/auth/me').then(r => setUser(r.data))

  // Helper: show modal confirm instead of browser confirm()
  const confirm = (message, onConfirm) => setConfirmCfg({ message, onConfirm })

  useEffect(() => {
    Promise.all([
      api.get('/rooms/mine'),
      api.get('/friends'),
      api.get('/friends/bans/mine'),
      api.get('/friends/chats'),
      api.get('/friends/requests/incoming'),
      api.get('/rooms/invites/mine'),
    ]).then(([rooms, frds, bans, chats, reqs, invs]) => {
      setMyRooms(rooms.data)
      setFriends(frds.data)
      setBlockedUsers(bans.data)
      setPersonalChats(chats.data)
      setPendingRequests(reqs.data)
      setPendingInvites(invs.data)
      const p = {}
      frds.data.forEach(f => { p[f.id] = f.status })
      chats.data.forEach(c => { p[c.other_user_id] = c.other_status })
      setPresence(p)
    })
  }, [])

  useEffect(() => {
    if (!activeRoom) { setMembers([]); return }
    setSentRequests(new Set())
    api.get(`/rooms/${activeRoom.id}/members`).then(r => setMembers(r.data)).catch(() => setMembers([]))
  }, [activeRoom])

  useEffect(() => {
    setSentRequests(prev => { const n = new Set(prev); friends.forEach(f => n.delete(f.id)); return n })
  }, [friends])

  // WS handlers
  useEffect(() => on('presence_update', d => {
    setPresence(p => ({ ...p, [d.user_id]: d.status }))
    setFriends(fs => fs.map(f => f.id === d.user_id ? { ...f, status: d.status } : f))
    setPersonalChats(cs => cs.map(c => c.other_user_id === d.user_id ? { ...c, other_status: d.status } : c))
    setMembers(ms => ms.map(m => m.user_id === d.user_id ? { ...m, status: d.status } : m))
  }), [on])
  useEffect(() => on('friend_request', d => setPendingRequests(r => [...r, d.request])), [on])
  useEffect(() => on('friend_request_accepted', () => refreshFriends()), [on])
  useEffect(() => on('room_invite', d => {
    setPendingInvites(prev => prev.find(i => i.id === d.room.id) ? prev : [...prev, d.room])
  }), [on])
  useEffect(() => on('new_message', d => {
    const msg = d.message
    if (msg.sender_id === user?.id) return
    if (msg.room_id && activeRoomRef.current?.id !== msg.room_id)
      setMyRooms(rs => rs.map(r => r.id === msg.room_id ? { ...r, unread_count: (r.unread_count||0)+1 } : r))
    if (msg.personal_chat_id && activeDmRef.current?.id !== msg.personal_chat_id)
      setPersonalChats(cs => cs.map(c => c.id === msg.personal_chat_id ? { ...c, unread_count: (c.unread_count||0)+1 } : c))
  }), [on, user?.id])

  const openRoom = (room) => {
    setActiveRoom(room); setActiveDm(null)
    setMyRooms(rs => rs.map(r => r.id === room.id ? { ...r, unread_count: 0 } : r))
    send({ type: 'subscribe_room', room_id: room.id })
  }
  const openDm = (chat) => {
    setActiveDm(chat); setActiveRoom(null)
    setPersonalChats(cs => cs.map(c => c.id === chat.id ? { ...c, unread_count: 0 } : c))
    send({ type: 'subscribe_dm', chat_id: chat.id })
  }

  const acceptFR = async (id) => {
    await api.post(`/friends/requests/${id}/accept`)
    setPendingRequests(r => r.filter(x => x.id !== id)); refreshFriends()
  }
  const rejectFR = async (id) => {
    await api.post(`/friends/requests/${id}/reject`)
    setPendingRequests(r => r.filter(x => x.id !== id))
  }
  const acceptInvite = async (roomId) => {
    await api.post(`/rooms/${roomId}/invite/accept`)
    setPendingInvites(i => i.filter(x => x.id !== roomId))
    api.get('/rooms/mine').then(r => { setMyRooms(r.data); const j = r.data.find(x => x.id === roomId); if (j) openRoom(j) })
  }
  const declineInvite = async (roomId) => {
    await api.post(`/rooms/${roomId}/invite/decline`)
    setPendingInvites(i => i.filter(x => x.id !== roomId))
  }

  useEffect(() => {
    if (modal !== 'catalog') return
    api.get('/rooms/catalog', { params: { q: catalogQ } }).then(r => setCatalog(r.data))
  }, [modal, catalogQ])

  const kickMember = async (userId) => {
    if (!activeRoom) return
    await api.post(`/rooms/${activeRoom.id}/ban/${userId}`)
    setMembers(ms => ms.filter(m => m.user_id !== userId))
    setSentRequests(s => { const n = new Set(s); n.delete(userId); return n })
  }
  const sendFriendRequest = async (username, userId) => {
    try { await api.post('/friends/requests', { username, message: '' }); setSentRequests(s => new Set([...s, userId])) }
    catch (err) { alert(err.response?.data?.detail || 'Could not send request') }
  }

  const isBlocked = (userId) => blockedUsers.some(b => b.user_id === userId)

  const removeFriend = async (userId, username) => {
    setConfirmCfg({
      message: `Remove ${username} from your friends?`,
      onConfirm: async () => {
        try {
          await api.delete(`/friends/${userId}`)
          setFriends(prev => prev.filter(f => f.id !== userId))
        } catch (err) {
          alert(err.response?.data?.detail || 'Could not remove friend')
        }
      }
    })
  }

  const blockUser = async (userId) => {
    await api.post(`/friends/ban/${userId}`)
    setBlockedUsers(prev => [...prev.filter(b => b.user_id !== userId), { user_id: userId }])
    setFriends(prev => prev.filter(f => f.id !== userId))
  }
  const unblockUser = async (userId) => {
    await api.delete(`/friends/ban/${userId}`)
    setBlockedUsers(prev => prev.filter(b => b.user_id !== userId))
  }

  const myMembership = activeRoom ? members.find(m => m.user_id === user?.id) : null
  const isAdmin = activeDm ? false : (myMembership?.is_admin || false)
  const isOwner = activeRoom?.owner_id === user?.id
  const chatTitle = activeRoom ? `# ${activeRoom.name}` : activeDm ? `@ ${activeDm.other_username}` : null
  const blockedIds = new Set(blockedUsers.map(b => b.user_id))
  const token = localStorage.getItem('token') || ''
  const userStatus = user?.manual_status || (connected ? 'online' : 'offline')

  return (
    <div style={{ display:'flex', flexDirection:'column', height:'100dvh' }}>

      {/* ── Top menu bar (§4.1) ── */}
      <header className="top-menu">
        <span className="top-menu-brand">💬 WebChat</span>

        <div style={{ display:'flex', gap:'.5rem', alignItems:'center' }}>
          <button className="btn btn-ghost btn-sm" onClick={() => setModal('catalog')}>🔍 Rooms</button>
          <button className="btn btn-primary btn-sm" onClick={() => setModal('createRoom')}>+ New Room</button>
          <button className="btn btn-ghost btn-sm" onClick={() => setModal('friendRequest')}>+ Friend</button>
        </div>

        <div className="top-menu-spacer" />

        {/* Pending notifications in top bar */}
        {(pendingRequests.length > 0 || pendingInvites.length > 0) && (
          <div style={{ display:'flex', gap:'.4rem', alignItems:'center' }}>
            {pendingRequests.length > 0 && (
              <span style={{ fontSize:'.8rem', color:'var(--text2)' }}>
                🔔 {pendingRequests.length} friend request{pendingRequests.length > 1 ? 's' : ''}
              </span>
            )}
            {pendingInvites.length > 0 && (
              <span style={{ fontSize:'.8rem', color:'var(--text2)' }}>
                📨 {pendingInvites.length} room invite{pendingInvites.length > 1 ? 's' : ''}
              </span>
            )}
          </div>
        )}

        <div style={{ display:'flex', alignItems:'center', gap:'.5rem' }}>
          <div className="top-menu-user" onClick={() => setModal('settings')}
            title="Profile & Settings">
            {user?.avatar_stored_name
              ? <img src={`/api/files/avatar/${user.id}?token=${encodeURIComponent(token)}`} alt="" style={{ width:24, height:24, borderRadius:'50%', objectFit:'cover' }} />
              : <div className={`presence ${userStatus}`} />
            }
            <span>{user?.display_name || user?.username}</span>
            <span style={{ fontSize:'.75rem', color:'var(--text2)' }}>⚙️</span>
          </div>
          <button
            className="btn btn-ghost btn-sm"
            title="Sign out"
            onClick={() => confirm('Sign out of WebChat?', logout)}
            style={{ flexShrink:0 }}
          >Sign out</button>
        </div>
      </header>

      {/* ── Main area ── */}
      <div className="chat-layout">

        {/* ── Center: chat messages ── */}
        <main className="chat-main">
          {chatTitle ? (
            <>
              <div className="chat-header">
                <h2>{chatTitle}</h2>
                {activeRoom && (
                  <div style={{ display:'flex', gap:'.4rem', marginLeft:'auto' }}>
                    {isAdmin && <>
                      <button className="btn btn-ghost btn-sm" onClick={() => setModal('invite')}>Invite</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => setModal('bans')}>Bans</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => setModal('admins')}>Admins</button>
                    </>}
                    {isOwner
                      ? <button className="btn btn-danger btn-sm" onClick={() => confirm('Delete this room? All messages and files will be permanently removed.', async () => {
                          await api.delete(`/rooms/${activeRoom.id}`)
                          setMyRooms(rs => rs.filter(r => r.id !== activeRoom.id)); setActiveRoom(null)
                        })}>Delete Room</button>
                      : <button className="btn btn-ghost btn-sm" onClick={() => confirm('Leave this room?', async () => {
                          await api.post(`/rooms/${activeRoom.id}/leave`)
                          setMyRooms(rs => rs.filter(r => r.id !== activeRoom.id)); setActiveRoom(null)
                        })}>Leave</button>
                    }
                  </div>
                )}
                {activeDm && (
                  <div style={{ display:'flex', gap:'.4rem', marginLeft:'auto', alignItems:'center' }}>
                    {isBlocked(activeDm.other_user_id) ? (
                      <>
                        <span style={{ fontSize:'.8rem', color:'var(--danger)' }}>🚫 Blocked</span>
                        <button className="btn btn-ghost btn-sm" onClick={() => unblockUser(activeDm.other_user_id)}>Unblock</button>
                      </>
                    ) : (
                      <button className="btn btn-danger btn-sm" onClick={() => confirm(`Block ${activeDm.other_username}? This will end your friendship.`, () => blockUser(activeDm.other_user_id))}>Block</button>
                    )}
                  </div>
                )}
              </div>
              <ChatWindow
                roomId={activeRoom?.id}
                personalChatId={activeDm?.id}
                isAdmin={isAdmin}
                isRoomOwner={isOwner}
                readOnly={activeDm ? isBlocked(activeDm.other_user_id) : false}
                blockedIds={blockedIds}
              />
            </>
          ) : (
            <div style={{ display:'grid', placeItems:'center', flex:1, color:'var(--text2)' }}>
              <div style={{ textAlign:'center' }}>
                <div style={{ fontSize:'3rem', marginBottom:'1rem' }}>💬</div>
                <p>Select a room or conversation to start chatting</p>
              </div>
            </div>
          )}
        </main>

        {/* ── Members panel (center-right) ── */}
        <aside className="members-panel">
          {activeRoom && (
            <>
              <div className="members-panel-title">Members — {members.length}</div>
              {['online','afk','busy','away','offline'].map(status => {
                const group = members.filter(m => (presence[m.user_id] || m.status) === status)
                if (!group.length) return null
                return (
                  <div key={status}>
                    <div style={{ fontSize:'.68rem', fontWeight:700, color:'var(--text2)', textTransform:'uppercase', letterSpacing:'.05em', padding:'.5rem .75rem .2rem' }}>
                      {status} — {group.length}
                    </div>
                    {group.map(m => {
                      const isSelf = m.user_id === user?.id
                      const alreadyFriend = friends.some(f => f.id === m.user_id)
                      const alreadySent   = sentRequests.has(m.user_id)
                      return (
                        <div key={m.user_id} className="member-item">
                          {m.avatar_url
                            ? <img src={`${m.avatar_url}?token=${encodeURIComponent(token)}`} alt="" style={{ width:24, height:24, borderRadius:'50%', objectFit:'cover', flexShrink:0 }} />
                            : <div className={`presence ${presence[m.user_id] || m.status}`} />
                          }
                          <div style={{ flex:1, minWidth:0 }}>
                            <div className="member-name">{m.display_name || m.username}</div>
                            {m.status_message && <div style={{ fontSize:'.7rem', color:'var(--text2)', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{m.status_message}</div>}
                          </div>
                          {m.is_admin && <span className="member-badge">MOD</span>}
                          <div style={{ display:'flex', gap:'.2rem', flexShrink:0 }}>
                            {!isSelf && !alreadyFriend && !alreadySent && (
                              <button className="btn btn-ghost btn-sm" title="Add friend" onClick={() => sendFriendRequest(m.username, m.user_id)}>+</button>
                            )}
                            {!isSelf && alreadySent && !alreadyFriend && <span style={{ fontSize:'.7rem', color:'var(--text2)' }}>sent</span>}
                            {isAdmin && !isSelf && m.user_id !== activeRoom.owner_id && (
                              <button className="btn btn-danger btn-sm" title="Remove from room"
                                onClick={() => confirm(`Remove ${m.username} from this room?`, () => kickMember(m.user_id))}>✕</button>
                            )}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )
              })}
            </>
          )}
          {activeDm && (
            <div style={{ padding:'.75rem' }}>
              <div className="members-panel-title">Chat with</div>
              <div className="member-item">
                <div className={`presence ${presence[activeDm.other_user_id] || 'offline'}`} />
                <span className="member-name">{activeDm.other_username}</span>
              </div>
            </div>
          )}
        </aside>

        {/* ── Sidebar RIGHT (§4.1.1) ── */}
        <aside className="sidebar">
          <div className="sidebar-top">
            <h2>Chats</h2>
          </div>

          <div style={{ display:'flex', borderBottom:'1px solid var(--border)' }}>
            {[['rooms','🏠'],['dms','💬'],['friends','👥']].map(([t, icon]) => (
              <button key={t} onClick={() => setSideTab(t)} style={{
                flex:1, background:'none', border:'none',
                color: sideTab===t ? 'var(--text)' : 'var(--text2)',
                padding:'.4rem', cursor:'pointer', fontSize:'.85rem',
                borderBottom: sideTab===t ? '2px solid var(--accent)' : '2px solid transparent',
              }}>{icon}</button>
            ))}
          </div>

          <div className="sidebar-scroll">
            {/* Pending requests in sidebar */}
            {pendingRequests.length > 0 && (
              <div className="sidebar-section">
                <div className="sidebar-section-title">Friend Requests ({pendingRequests.length})</div>
                {pendingRequests.map(r => (
                  <div key={r.id} style={{ padding:'.3rem .5rem', fontSize:'.82rem' }}>
                    <strong>{r.sender_username}</strong>{r.message ? `: "${r.message}"` : ''}
                    <div style={{ display:'flex', gap:'.3rem', marginTop:'.2rem' }}>
                      <button className="btn btn-primary btn-sm" onClick={() => acceptFR(r.id)}>Accept</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => rejectFR(r.id)}>Reject</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
            {pendingInvites.length > 0 && (
              <div className="sidebar-section">
                <div className="sidebar-section-title">Room Invites ({pendingInvites.length})</div>
                {pendingInvites.map(inv => (
                  <div key={inv.id} style={{ padding:'.3rem .5rem', fontSize:'.82rem' }}>
                    <strong>{inv.name}</strong>
                    <div style={{ display:'flex', gap:'.3rem', marginTop:'.2rem' }}>
                      <button className="btn btn-primary btn-sm" onClick={() => acceptInvite(inv.id)}>Join</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => declineInvite(inv.id)}>Decline</button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {sideTab === 'rooms' && (
              <div className="sidebar-section">
                <div className="sidebar-section-title">Rooms</div>
                {/* Accordion: active room shown first, others compacted below */}
                {activeRoom && (
                  <>
                    <div className="sidebar-item active">
                      <span style={{ fontSize:'.8rem' }}>{activeRoom.is_public ? '🌐' : '🔒'}</span>
                      <span className="item-name" style={{ fontWeight:600 }}>{activeRoom.name}</span>
                    </div>
                    <div style={{ borderTop:'1px solid var(--border)', marginTop:'.2rem', paddingTop:'.2rem' }}>
                      {myRooms.filter(r => r.id !== activeRoom.id).map(room => (
                        <div key={room.id} className="sidebar-item" style={{ padding:'.2rem .4rem' }} onClick={() => openRoom(room)}>
                          <span style={{ fontSize:'.75rem', color:'var(--text2)' }}>{room.is_public ? '🌐' : '🔒'}</span>
                          <span style={{ fontSize:'.8rem', flex:1, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap', color:'var(--text2)' }}>{room.name}</span>
                          {(room.unread_count||0) > 0 && <span className="item-badge">{room.unread_count}</span>}
                        </div>
                      ))}
                    </div>
                  </>
                )}
                {!activeRoom && myRooms.map(room => (
                  <div key={room.id} className="sidebar-item" onClick={() => openRoom(room)}>
                    <span style={{ fontSize:'.8rem' }}>{room.is_public ? '🌐' : '🔒'}</span>
                    <span className="item-name">{room.name}</span>
                    {(room.unread_count||0) > 0 && <span className="item-badge">{room.unread_count}</span>}
                  </div>
                ))}
              </div>
            )}

            {sideTab === 'dms' && (
              <div className="sidebar-section">
                <div className="sidebar-section-title">Direct Messages</div>
                {personalChats.map(chat => (
                  <div key={chat.id} className={`sidebar-item${activeDm?.id===chat.id?' active':''}`} onClick={() => openDm(chat)}>
                    <div className={`presence ${presence[chat.other_user_id] || chat.other_status || 'offline'}`} />
                    <span className="item-name">{chat.other_username}</span>
                    {(chat.unread_count||0) > 0 && <span className="item-badge">{chat.unread_count}</span>}
                  </div>
                ))}
              </div>
            )}

            {sideTab === 'friends' && (
              <div className="sidebar-section">
                <div className="sidebar-section-title">Friends</div>
                {friends.map(f => (
                  <div key={f.id} className="sidebar-item" style={{ paddingRight: '.25rem' }}>
                    <div
                      style={{ display:'flex', alignItems:'center', gap:'.5rem', flex:1, minWidth:0, cursor:'pointer' }}
                      onClick={() => {
                        const chat = personalChats.find(c => c.other_user_id === f.id)
                        if (chat) { setSideTab('dms'); openDm(chat) }
                      }}
                    >
                      <div className={`presence ${presence[f.id] || f.status || 'offline'}`} />
                      <span className="item-name">{f.display_name || f.username}</span>
                    </div>
                    <button
                      className="btn btn-ghost btn-sm"
                      title="Remove friend"
                      style={{ opacity: 0.6, flexShrink: 0, fontSize: '.75rem', padding: '2px 6px' }}
                      onClick={e => { e.stopPropagation(); removeFriend(f.id, f.username) }}
                    >✕</button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* ── Modals ── */}
      {confirmCfg && (
        <ConfirmModal
          message={confirmCfg.message}
          onConfirm={() => { confirmCfg.onConfirm(); setConfirmCfg(null) }}
          onClose={() => setConfirmCfg(null)}
        />
      )}
      {modal==='createRoom' && <CreateRoomModal onClose={() => setModal(null)} onCreated={room => { setMyRooms(rs => [...rs, room]); openRoom(room) }} />}
      {modal==='bans' && activeRoom && <RoomBansModal roomId={activeRoom.id} onClose={() => setModal(null)} />}
      {modal==='admins' && activeRoom && <ManageAdminsModal roomId={activeRoom.id} ownerId={activeRoom.owner_id} currentUserId={user?.id} onClose={() => setModal(null)} onChanged={() => api.get(`/rooms/${activeRoom.id}/members`).then(r => setMembers(r.data))} />}
      {modal==='invite' && activeRoom && <InviteModal roomId={activeRoom.id} onClose={() => setModal(null)} />}
      {modal==='friendRequest' && <FriendRequestModal onClose={() => setModal(null)} />}
      {modal==='settings' && <SettingsModal user={user} onClose={() => setModal(null)} onLogout={logout} onProfileUpdate={refreshUser} />}
      {modal==='catalog' && (
        <div className="modal-overlay" onClick={() => setModal(null)}>
          <div className="modal" style={{ maxWidth:540, maxHeight:'80dvh' }} onClick={e => e.stopPropagation()}>
            <h2>Public Rooms</h2>
            <input placeholder="Search rooms…" value={catalogQ} onChange={e => setCatalogQ(e.target.value)}
              style={{ width:'100%', background:'var(--bg3)', border:'1px solid var(--border)', borderRadius:'var(--radius)', color:'var(--text)', padding:'.4rem .6rem', marginBottom:'.75rem' }} />
            <div style={{ overflowY:'auto', maxHeight:'50dvh' }}>
              {catalog.map(room => {
                const joined = myRooms.some(r => r.id === room.id)
                return (
                  <div key={room.id} style={{ display:'flex', alignItems:'center', gap:'.5rem', padding:'.4rem 0', borderBottom:'1px solid var(--border)' }}>
                    <div style={{ flex:1 }}>
                      <div style={{ fontWeight:600, fontSize:'.9rem' }}>{room.name}</div>
                      {room.description && <div style={{ fontSize:'.8rem', color:'var(--text2)' }}>{room.description}</div>}
                      <div style={{ fontSize:'.75rem', color:'var(--text2)' }}>{room.member_count} members</div>
                    </div>
                    {joined
                      ? <button className="btn btn-ghost btn-sm" onClick={() => { openRoom(myRooms.find(r=>r.id===room.id)); setModal(null) }}>Open</button>
                      : <button className="btn btn-primary btn-sm" onClick={async () => {
                          await api.post(`/rooms/${room.id}/join`)
                          const r = await api.get('/rooms/mine'); setMyRooms(r.data)
                          const j = r.data.find(x => x.id === room.id); if (j) openRoom(j)
                          setModal(null)
                        }}>Join</button>
                    }
                  </div>
                )
              })}
            </div>
            <div className="modal-actions"><button className="btn btn-ghost" onClick={() => setModal(null)}>Close</button></div>
          </div>
        </div>
      )}
    </div>
  )
}
