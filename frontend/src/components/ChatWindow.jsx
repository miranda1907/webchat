import { useState, useEffect, useRef, useCallback } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useWs } from '../contexts/WsContext'
import MessageItem from './MessageItem'
import MessageInput from './MessageInput'
import api from '../api'

export default function ChatWindow({ roomId, personalChatId, isAdmin, isRoomOwner, readOnly, blockedIds = new Set() }) {
  const { user } = useAuth()
  const { on } = useWs()
  const [messages, setMessages] = useState([])
  const [hasMore, setHasMore] = useState(true)
  const [loading, setLoading] = useState(false)
  const [replyTo, setReplyTo] = useState(null)
  const bottomRef = useRef()
  const topSentinelRef = useRef()
  const containerRef = useRef()
  const atBottomRef = useRef(true)
  const loadedRef = useRef(false)
  // Use a ref for loading to avoid stale closures in useCallback
  const loadingRef = useRef(false)

  // Load initial messages whenever room/DM changes
  useEffect(() => {
    setMessages([])
    setHasMore(true)
    loadedRef.current = false
    loadingRef.current = false
    loadMessages()
  }, [roomId, personalChatId])

  const loadMessages = useCallback(async (beforeId) => {
    // Guard via ref, not state, to avoid stale-closure false negatives
    if (loadingRef.current) return
    loadingRef.current = true
    setLoading(true)
    try {
      const params = {}
      if (roomId) params.room_id = roomId
      else params.personal_chat_id = personalChatId
      if (beforeId) params.before_id = beforeId

      const r = await api.get('/messages', { params })
      const msgs = r.data
      if (msgs.length < 50) setHasMore(false)

      setMessages(prev => {
        const existing = new Set(prev.map(m => m.id))
        const unique = msgs.filter(m => !existing.has(m.id))
        return beforeId ? [...unique, ...prev] : msgs
      })

      if (!beforeId) {
        loadedRef.current = true
        // Scroll to bottom after initial load
        requestAnimationFrame(() => {
          bottomRef.current?.scrollIntoView({ behavior: 'instant' })
        })
      }

      // Mark as read
      if (roomId) api.post(`/rooms/${roomId}/read`).catch(() => {})
      else if (personalChatId) api.post(`/friends/chats/${personalChatId}/read`).catch(() => {})
    } catch {}

    loadingRef.current = false
    setLoading(false)
  }, [roomId, personalChatId])

  // Infinite scroll — load older messages when sentinel hits the top
  useEffect(() => {
    if (!topSentinelRef.current) return
    const obs = new IntersectionObserver((entries) => {
      if (entries[0].isIntersecting && hasMore && !loadingRef.current && loadedRef.current) {
        const oldest = messages[0]?.id
        if (oldest) loadMessages(oldest)
      }
    }, { threshold: 1.0 })
    obs.observe(topSentinelRef.current)
    return () => obs.disconnect()
  }, [hasMore, messages, loadMessages])

  // Track whether user is at the bottom
  const onScroll = () => {
    const el = containerRef.current
    if (!el) return
    atBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120
  }

  // WebSocket: new message arrives
  useEffect(() => {
    const off = on('new_message', (data) => {
      const msg = data.message
      const isForUs = (roomId && msg.room_id === roomId) ||
                      (personalChatId && msg.personal_chat_id === personalChatId)
      if (!isForUs) return

      setMessages(prev => {
        if (prev.find(m => m.id === msg.id)) return prev
        return [...prev, msg]
      })

      if (atBottomRef.current) {
        requestAnimationFrame(() => bottomRef.current?.scrollIntoView({ behavior: 'smooth' }))
      }

      if (document.hasFocus()) {
        if (roomId) api.post(`/rooms/${roomId}/read`).catch(() => {})
        else if (personalChatId) api.post(`/friends/chats/${personalChatId}/read`).catch(() => {})
      }
    })
    return off
  }, [on, roomId, personalChatId])

  // WebSocket: message edited
  useEffect(() => {
    const off = on('message_edited', (data) => {
      setMessages(prev => prev.map(m => m.id === data.message.id ? data.message : m))
    })
    return off
  }, [on])

  // WebSocket: message deleted
  useEffect(() => {
    const off = on('message_deleted', (data) => {
      setMessages(prev => prev.map(m =>
        m.id === data.message_id ? { ...m, is_deleted: true, content: '' } : m
      ))
    })
    return off
  }, [on])

  // WebSocket: message updated (e.g. attachment added after upload)
  useEffect(() => {
    const off = on('message_updated', (data) => {
      setMessages(prev => prev.map(m => m.id === data.message.id ? data.message : m))
    })
    return off
  }, [on])

  const sendMessage = async (content, replyToId) => {
    if (readOnly) return null
    try {
      const body = { content, reply_to_id: replyToId || null }
      if (roomId) body.room_id = roomId
      else body.personal_chat_id = personalChatId
      const r = await api.post('/messages', body)
      return r.data
    } catch (err) {
      const detail = err.response?.data?.detail || 'Send failed'
      // §2.3.6 — if blocked by the other person, show a clear UI notice
      if (err.response?.status === 403 && detail.includes('ban')) {
        alert('You cannot message this person — one of you has blocked the other.')
      } else {
        alert(detail)
      }
      return null
    }
  }

  return (
    <>
      <div className="messages-area" ref={containerRef} onScroll={onScroll}>
        <div ref={topSentinelRef} className="load-more-sentinel" />
        {loading && (
          <p style={{ textAlign: 'center', color: 'var(--text2)', fontSize: '.8rem', padding: '.5rem' }}>
            Loading…
          </p>
        )}
        {messages.filter(msg => !blockedIds.has(msg.sender_id)).map((msg) => (
          <MessageItem
            key={msg.id}
            msg={msg}
            currentUser={user}
            isAdmin={isAdmin}
            isRoomOwner={isRoomOwner}
            onReply={setReplyTo}
            onUpdate={(updated) => setMessages(prev => prev.map(m => m.id === updated.id ? updated : m))}
          />
        ))}
        <div ref={bottomRef} />
      </div>
      <MessageInput
        onSend={sendMessage}
        replyTo={replyTo}
        onCancelReply={() => setReplyTo(null)}
        disabled={readOnly}
      />
    </>
  )
}
