import { useEffect, useState } from 'react'
import { ApiError, apiRequest } from '../api/client'
import type { BackendReadinessState, ReadinessResponse } from '../types/system'

const initialState: BackendReadinessState = { connection: 'checking', readiness: null }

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
    const controller = new AbortController()

    apiRequest<unknown>('/health/ready', { signal: controller.signal, auth: false })
      .then((result) => {
        if (controller.signal.aborted) return
        if (!isReadinessResponse(result)) {
          setState({ connection: 'unknown', readiness: null })
          return
        }
        setState({ connection: result.status === 'ok' ? 'ready' : 'degraded', readiness: result })
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        const readiness = readinessFromError(error)
        if (readiness) {
          setState({ connection: 'degraded', readiness })
        } else if (error instanceof ApiError && error.status === 0) {
          setState({ connection: 'unreachable', readiness: null })
        } else {
          setState({ connection: 'unknown', readiness: null })
        }
      })

    return () => controller.abort()
  }, [])

  return state
}
