import { createContext, useContext, useEffect, useRef, useState, useCallback } from 'react'
import { useAuth } from './AuthContext'

const WsContext = createContext(null)

export function WsProvider({ children }) {
  const { user } = useAuth()
  const wsRef = useRef(null)
  // type -> Set of handler functions (supports multiple listeners per event)
  const listenersRef = useRef({})
  const lastActivityRef = useRef(Date.now())
  const [connected, setConnected] = useState(false)

  // Register a handler for an event type. Returns an unsubscribe function.
  const on = useCallback((type, handler) => {
    if (!listenersRef.current[type]) {
      listenersRef.current[type] = new Set()
    }
    listenersRef.current[type].add(handler)
    return () => {
      listenersRef.current[type]?.delete(handler)
    }
  }, [])

  // Activity tracking for AFK
  useEffect(() => {
    const touch = () => {
      lastActivityRef.current = Date.now()
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'activity' }))
      }
    }
    const events = ['mousemove', 'keydown', 'click', 'scroll', 'touchstart']
    events.forEach((e) => window.addEventListener(e, touch, { passive: true }))

    // §2.2.2 — when user switches back to this tab, immediately reset AFK
    const onVisibility = () => { if (!document.hidden) touch() }
    document.addEventListener('visibilitychange', onVisibility)

    return () => {
      events.forEach((e) => window.removeEventListener(e, touch))
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])

  useEffect(() => {
    if (!user) return

    const token = localStorage.getItem('token')
    if (!token) return

    let reconnectTimer = null
    let pingInterval = null
    let closed = false

    function connect() {
      const protocol = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${protocol}://${location.host}/ws?token=${token}`)
      wsRef.current = ws

      ws.onopen = () => {
        setConnected(true)
        pingInterval = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'ping', timestamp: Date.now() }))
          }
        }, 25000)
      }

      ws.onmessage = (e) => {
        try {
          const data = JSON.parse(e.data)
          // Fire all handlers registered for this event type
          const handlers = listenersRef.current[data.type]
          if (handlers) handlers.forEach((h) => h(data))
          // Fire wildcard handlers too
          const wildcards = listenersRef.current['*']
          if (wildcards) wildcards.forEach((h) => h(data))
        } catch {}
      }

      ws.onclose = () => {
        setConnected(false)
        clearInterval(pingInterval)
        if (!closed) {
          reconnectTimer = setTimeout(connect, 3000)
        }
      }

      ws.onerror = () => ws.close()
    }

    connect()

    return () => {
      closed = true
      clearTimeout(reconnectTimer)
      clearInterval(pingInterval)
      wsRef.current?.close()
    }
  }, [user])

  const send = (data) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(data))
    }
  }

  return (
    <WsContext.Provider value={{ on, connected, send }}>
      {children}
    </WsContext.Provider>
  )
}

export const useWs = () => useContext(WsContext)
