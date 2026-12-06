import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { API_BASE_URL, UNAUTHORIZED_EVENT } from '../api/client'
import { clearAccessToken, getAccessToken, hasEvaluatorSession } from '../api/tokenStore'
import { applyResourceStateEvent, parseResourceStateEvent, type LastResourceEvent, type ResourceStateEvent } from '../components/terminal/resourceStateEvents'
import type { ResourceSnapshot } from '../components/terminal/resourceMapping'
import type { PortResource } from '../types/api'

export type ResourceStreamStatus = 'connecting' | 'live' | 'reconnecting' | 'disconnected' | 'snapshot'

interface Overlay {
  resource: PortResource
  basePage: ResourceSnapshot['data']
}

interface SyncState {
  mode: 'none' | 'initial' | 'refresh'
  sawLoading: boolean
  startedAt: number | null
  buffered: ResourceStateEvent[]
}

const MAX_RECONNECT_DELAY_MS = 15_000
const MAX_SEEN_EVENT_IDS = 500

export function buildResourceStateWebSocketUrl(
  apiBase = API_BASE_URL,
  currentHref = typeof window === 'undefined' ? 'http://localhost/' : window.location.href,
): string {
  if (import.meta.env.VITE_RESOURCE_WS_URL) {
    const direct = new URL(import.meta.env.VITE_RESOURCE_WS_URL)
    if (direct.protocol !== 'wss:' || direct.pathname !== '/api/ws/resource-state'
      || direct.username || direct.password || direct.search || direct.hash) {
      throw new Error('Configure a secure PortSync resource WebSocket URL.')
    }
    return direct.href
  }
  const base = new URL(apiBase.endsWith('/') ? apiBase : `${apiBase}/`, currentHref)
  const endpoint = new URL('ws/resource-state', base)
  endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : 'ws:'
  endpoint.search = ''
  endpoint.hash = ''
  return endpoint.toString()
}

export function useResourceStateStream(snapshot: ResourceSnapshot): {
  snapshot: ResourceSnapshot
  status: ResourceStreamStatus
} {
  const snapshotRef = useRef(snapshot)
  snapshotRef.current = snapshot
  const [status, setStatus] = useState<ResourceStreamStatus>('connecting')
  const [overlays, setOverlays] = useState<Map<string, Overlay>>(() => new Map())
  const overlaysRef = useRef(overlays)
  const latestEventsRef = useRef(new Map<string, LastResourceEvent>())
  const seenEventIdsRef = useRef(new Set<string>())
  const socketRef = useRef<WebSocket | null>(null)
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const reconnectAttemptRef = useRef(0)
  const everReadyRef = useRef(false)
  const socketReadyRef = useRef(false)
  const stoppedRef = useRef(false)
  const mountedRef = useRef(false)
  const syncRef = useRef<SyncState>({ mode: 'none', sawLoading: false, startedAt: null, buffered: [] })
  const beginResyncRef = useRef<() => void>(() => undefined)
  const handleEventRef = useRef<(event: ResourceStateEvent) => void>(() => undefined)

  const currentPage = useCallback(() => {
    const page = snapshotRef.current.data
    if (!page) return null
    const activeOverlays = overlaysRef.current
    if (activeOverlays.size === 0) return page
    return {
      ...page,
      items: page.items.map((resource) => {
        const overlay = activeOverlays.get(resource.id)
        return overlay?.basePage === page ? overlay.resource : resource
      }),
    }
  }, [])

  const applyEvent = useCallback((event: ResourceStateEvent) => {
    if (seenEventIdsRef.current.has(event.event_id)) return
    const page = currentPage()
    if (!page) return
    const previous = latestEventsRef.current.get(event.data.resource_id)
    const result = applyResourceStateEvent(page, event, previous)
    seenEventIdsRef.current.add(event.event_id)
    if (seenEventIdsRef.current.size > MAX_SEEN_EVENT_IDS) {
      const oldest = seenEventIdsRef.current.values().next().value
      if (oldest) seenEventIdsRef.current.delete(oldest)
    }
    if (!result.accepted || !result.lastEvent) return

    latestEventsRef.current.set(event.data.resource_id, result.lastEvent)
    const changedResource = result.page.items.find((resource) => resource.id === event.data.resource_id)
    if (!changedResource) return
    const next = new Map(overlaysRef.current)
    next.set(event.data.resource_id, { resource: changedResource, basePage: snapshotRef.current.data })
    overlaysRef.current = next
    setOverlays(next)
  }, [currentPage])

  const flushBufferedEvents = useCallback((startedAt: number | null) => {
    const buffered = [...syncRef.current.buffered].sort((first, second) => Date.parse(first.ts) - Date.parse(second.ts))
    syncRef.current.buffered = []
    const page = snapshotRef.current.data
    if (startedAt !== null && page) {
      for (const event of buffered) {
        const resource = page.items.find((item) => item.id === event.data.resource_id)
        if (resource && event.data.version <= resource.version && Date.parse(event.ts) < startedAt) continue
        applyEvent(event)
      }
    } else {
      buffered.forEach(applyEvent)
    }
  }, [applyEvent])

  const completeResync = useCallback(() => {
    const current = snapshotRef.current
    if (current.error || !current.data) {
      syncRef.current.mode = 'none'
      syncRef.current.buffered = []
      setStatus('disconnected')
      socketRef.current?.close(1011, 'Resource snapshot refresh failed')
      return
    }

    const startedAt = syncRef.current.startedAt
    syncRef.current.mode = 'none'
    syncRef.current.startedAt = null
    overlaysRef.current = new Map()
    setOverlays(overlaysRef.current)
    latestEventsRef.current.clear()
    flushBufferedEvents(startedAt)
    setStatus(socketReadyRef.current ? 'live' : 'reconnecting')
  }, [flushBufferedEvents])

  const beginResync = useCallback((requestRefresh: boolean) => {
    syncRef.current = {
      mode: 'refresh',
      sawLoading: snapshotRef.current.loading,
      startedAt: Date.now(),
      buffered: [],
    }
    setStatus('reconnecting')
    if (requestRefresh) snapshotRef.current.refetch()
  }, [])
  beginResyncRef.current = () => beginResync(true)

  handleEventRef.current = (event) => {
    if (!socketReadyRef.current) return
    if (syncRef.current.mode !== 'none') {
      syncRef.current.buffered.push(event)
      return
    }
    applyEvent(event)
  }

  useEffect(() => {
    const sync = syncRef.current
    if (sync.mode === 'none') return
    if (snapshot.loading) {
      sync.sawLoading = true
      return
    }
    if (sync.sawLoading) completeResync()
  }, [snapshot.loading, snapshot.data, snapshot.error, completeResync])

  useEffect(() => {
    mountedRef.current = true
    stoppedRef.current = false
    let socketGeneration = 0

    const scheduleReconnect = () => {
      if (!mountedRef.current || stoppedRef.current || retryTimerRef.current !== null) return
      setStatus('reconnecting')
      const delay = Math.min(500 * (2 ** reconnectAttemptRef.current), MAX_RECONNECT_DELAY_MS)
      reconnectAttemptRef.current += 1
      retryTimerRef.current = setTimeout(() => {
        retryTimerRef.current = null
        connect()
      }, delay)
    }

    const connect = () => {
      if (!mountedRef.current || stoppedRef.current) return
      const token = getAccessToken()
      if (!token || hasEvaluatorSession() || typeof WebSocket === 'undefined') {
        setStatus('disconnected')
        return
      }

      setStatus(everReadyRef.current ? 'reconnecting' : 'connecting')
      let socket: WebSocket
      try {
        socket = new WebSocket(buildResourceStateWebSocketUrl())
      } catch {
        scheduleReconnect()
        return
      }
      socketRef.current = socket
      const generation = ++socketGeneration
      let readyOnThisSocket = false

      socket.onopen = () => {
        if (generation !== socketGeneration || stoppedRef.current) return
        const currentToken = getAccessToken()
        if (currentToken !== token || hasEvaluatorSession()) {
          stoppedRef.current = true
          setStatus('disconnected')
          socket.close(1000, 'No active session')
          return
        }
        // The token is sent as the first protocol frame, never as a URL query.
        socket.send(JSON.stringify({ type: 'authenticate', access_token: currentToken }))
      }

      socket.onmessage = (message) => {
        if (generation !== socketGeneration || stoppedRef.current || typeof message.data !== 'string') return
        let decoded: unknown
        try {
          decoded = JSON.parse(message.data) as unknown
        } catch {
          return
        }
        if (decoded && typeof decoded === 'object' && 'type' in decoded
          && decoded.type === 'connection.reconnecting'
          && 'schema_version' in decoded && decoded.schema_version === 1) {
          socketReadyRef.current = false
          setStatus('reconnecting')
          return
        }
        if (decoded && typeof decoded === 'object' && 'type' in decoded
          && decoded.type === 'connection.ready'
          && 'schema_version' in decoded && decoded.schema_version === 1) {
          if (readyOnThisSocket) {
            socketReadyRef.current = true
            beginResync(true)
            return
          }
          readyOnThisSocket = true
          socketReadyRef.current = true
          reconnectAttemptRef.current = 0
          if (everReadyRef.current) {
            everReadyRef.current = true
            beginResync(true)
          } else {
            everReadyRef.current = true
            const current = snapshotRef.current
            if (current.loading) {
              syncRef.current = { mode: 'initial', sawLoading: true, startedAt: null, buffered: syncRef.current.buffered }
            } else if (current.data && !current.error) {
              syncRef.current.mode = 'none'
              flushBufferedEvents(null)
              setStatus('live')
            } else {
              syncRef.current = { mode: 'initial', sawLoading: false, startedAt: null, buffered: syncRef.current.buffered }
              if (current.error || !current.data) {
                setStatus('reconnecting')
                socket.close(1011, 'Initial resource snapshot unavailable')
              }
            }
          }
          return
        }
        const event = parseResourceStateEvent(decoded)
        if (event) handleEventRef.current(event)
      }

      socket.onerror = () => {
        if (generation === socketGeneration && mountedRef.current && !stoppedRef.current) {
          setStatus('reconnecting')
        }
      }

      socket.onclose = (event) => {
        if (generation !== socketGeneration) return
        socketReadyRef.current = false
        socketRef.current = null
        if (!mountedRef.current || stoppedRef.current) return
        if (event.code === 4401) {
          stoppedRef.current = true
          if (token === getAccessToken() && !hasEvaluatorSession()) {
            clearAccessToken()
            window.dispatchEvent(new window.Event(UNAUTHORIZED_EVENT))
          }
          setStatus('disconnected')
          return
        }
        if (event.code === 4403) {
          stoppedRef.current = true
          setStatus('disconnected')
          return
        }
        scheduleReconnect()
      }
    }

    connect()
    return () => {
      mountedRef.current = false
      stoppedRef.current = true
      socketReadyRef.current = false
      if (retryTimerRef.current !== null) {
        clearTimeout(retryTimerRef.current)
        retryTimerRef.current = null
      }
      const socket = socketRef.current
      socketRef.current = null
      if (socket) {
        socket.onopen = null
        socket.onmessage = null
        socket.onerror = null
        socket.onclose = null
        socket.close(1000, 'Digital twin unmounted')
      }
    }
  }, [beginResync, flushBufferedEvents])

  const refetch = useCallback(() => {
    if (hasEvaluatorSession()) snapshotRef.current.refetch()
    else beginResync(true)
  }, [beginResync])

  const streamedSnapshot = useMemo<ResourceSnapshot>(() => {
    const page = snapshot.data
    if (!page || overlays.size === 0) return { ...snapshot, refetch }
    return {
      ...snapshot,
      data: {
        ...page,
        items: page.items.map((resource) => {
          const overlay = overlays.get(resource.id)
          return overlay?.basePage === page ? overlay.resource : resource
        }),
      },
      refetch,
    }
  }, [snapshot, overlays, refetch])

  return { snapshot: streamedSnapshot, status: hasEvaluatorSession() ? 'snapshot' : status }
}
