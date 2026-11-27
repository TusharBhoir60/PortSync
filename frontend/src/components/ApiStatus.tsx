import { useEffect, useState } from 'react'
import { ApiError, apiRequest } from '../api/client'
import type { ReadinessResponse } from '../types/system'

function readinessFromError(error: unknown): ReadinessResponse | null {
  if (!(error instanceof ApiError) || error.status !== 503) return null
  const { status, services } = error.details
  if (status !== 'degraded' || typeof services !== 'object' || services === null) return null
  return { status, services: services as ReadinessResponse['services'] }
}

export function ApiStatus() {
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    apiRequest<ReadinessResponse>('/health/ready', { signal: controller.signal, auth: false })
      .then(setReadiness)
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setReadiness(readinessFromError(error))
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [])

  return (
    <section aria-labelledby="service-status-heading" className="rounded-xl border border-slate-700 bg-slate-950/70 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 id="service-status-heading" className="font-semibold text-white">Backend connectivity</h3>
          <p className="mt-1 text-sm text-slate-400">Live readiness check through the configured API route.</p>
        </div>
        <span role="status" className="rounded-full bg-slate-800 px-3 py-1 text-xs text-slate-200">
          {loading ? 'Checking…' : readiness?.status === 'ok' ? 'Connected' : 'Unavailable'}
        </span>
      </div>
      {readiness && (
        <ul className="mt-5 grid gap-3 sm:grid-cols-3">
          {Object.entries(readiness.services).map(([name, state]) => (
            <li key={name} className="flex items-center justify-between rounded-lg bg-slate-900 px-4 py-3 text-sm">
              <span className="capitalize text-slate-300">{name}</span>
              <span className={state === 'ok' ? 'text-emerald-300' : 'text-rose-300'}>{state}</span>
            </li>
          ))}
        </ul>
      )}
      {!loading && !readiness && <p className="mt-4 text-sm text-rose-300">Could not reach the PortSync API.</p>}
    </section>
  )
}
