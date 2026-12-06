import { useEffect, useState } from 'react'
import { ApiError, apiRequest } from '../api/client'
import { hasEvaluatorSession } from '../api/tokenStore'
import type { BackendReadinessState, ReadinessResponse } from '../types/system'

const initialState: BackendReadinessState = { connection: 'checking', readiness: null }
const READINESS_POLL_INTERVAL_MS = 30_000
const READINESS_REQUEST_TIMEOUT_MS = 5_000

function isReadinessResponse(value: unknown): value is ReadinessResponse {
  if (typeof value !== 'object' || value === null) return false
  const response = value as Record<string, unknown>
  if (response.status !== 'ok' && response.status !== 'degraded') return false
  if (typeof response.services !== 'object' || response.services === null || Array.isArray(response.services)) return false
  return Object.values(response.services).every((state) => state === 'ok' || state === 'unavailable')
}

function readinessFromError(error: unknown): ReadinessResponse | null {
  if (!(error instanceof ApiError) || error.status !== 503) return null
  const { status, services } = error.details
  const readiness = { status, services }
  return isReadinessResponse(readiness) && readiness.status === 'degraded' ? readiness : null
}

export function useBackendReadiness(): BackendReadinessState {
  const [state, setState] = useState<BackendReadinessState>(initialState)

  useEffect(() => {
    const evaluator = hasEvaluatorSession()
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let controller: AbortController | undefined

    const checkReadiness = async () => {
      controller = new AbortController()
      try {
        const result = await apiRequest<unknown>('/health/ready', {
          signal: controller.signal,
          timeoutMs: READINESS_REQUEST_TIMEOUT_MS,
          auth: false,
        })
        if (stopped) return
        if (!isReadinessResponse(result)) {
          setState({ connection: 'unknown', readiness: null })
        } else {
          setState({ connection: result.status === 'ok' ? 'ready' : 'degraded', readiness: result })
        }
      } catch (error: unknown) {
        if (stopped) return
        const readiness = readinessFromError(error)
        if (readiness) {
          setState({ connection: 'degraded', readiness })
        } else if (error instanceof ApiError && error.status === 0) {
          setState({ connection: 'unreachable', readiness: null })
        } else {
          setState({ connection: 'unknown', readiness: null })
        }
      } finally {
        if (!stopped && !evaluator) {
          timer = window.setTimeout(() => void checkReadiness(), READINESS_POLL_INTERVAL_MS)
        }
      }
    }

    void checkReadiness()

    return () => {
      stopped = true
      if (timer !== undefined) window.clearTimeout(timer)
      controller?.abort()
    }
  }, [])

  return state
}
