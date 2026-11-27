export type DependencyHealth = 'ok' | 'unavailable'

export interface ReadinessResponse {
  status: 'ok' | 'degraded'
  services: Record<string, DependencyHealth>
}
