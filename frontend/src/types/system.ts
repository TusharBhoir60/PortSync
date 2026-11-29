export type DependencyHealth = 'ok' | 'unavailable'

export interface ReadinessResponse {
  status: 'ok' | 'degraded'
  services: Record<string, DependencyHealth>
}

export type BackendConnectionState = 'checking' | 'ready' | 'degraded' | 'unreachable' | 'unknown'

export interface BackendReadinessState {
  connection: BackendConnectionState
  readiness: ReadinessResponse | null
}
