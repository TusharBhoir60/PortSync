import { useCallback } from 'react'
import { VesselActions } from '../components/records/VesselActions'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { getVessel } from '../api/services/vessels'
import { useApiQuery } from '../hooks/useApiQuery'

interface VesselRouteState {
  returnTo?: unknown
}

function vesselListReturnPath(state: unknown): string {
  const returnTo = (state as VesselRouteState | null)?.returnTo
  return typeof returnTo === 'string' && /^\/vessels(?:\?.*)?$/.test(returnTo) ? returnTo : '/vessels'
}

function vesselError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Vessel details could not be loaded.'
}

export function VesselDetailPage() {
  const { vesselId = '' } = useParams()
  const location = useLocation()
  const id = Number(vesselId)
  const loadVessel = useCallback((signal: AbortSignal) => getVessel(id, { signal }), [id])
  const { data: vessel, loading, error, refetch } = useApiQuery(loadVessel)
  const returnTo = vesselListReturnPath(location.state)

  return (
    <section className="space-y-6" aria-labelledby="vessel-detail-heading">
      {vessel?.id === id && !error && <fieldset disabled={loading} className="min-w-0">
        <VesselActions key={vessel.id} record={vessel} refresh={refetch} returnTo={returnTo} />
      </fieldset>}
      <Link to={returnTo} className="inline-flex rounded-sm text-sm font-medium text-cyan-200 hover:text-cyan-100 hover:underline focus:outline-2 focus:outline-offset-4 focus:outline-cyan-300">
        ← Back to vessels
      </Link>

      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading vessel details…</p>}

      {!loading && error instanceof ApiError && error.status === 404 && (
        <div role="alert" className="rounded-xl border border-slate-800 bg-slate-950/60 p-6">
          <p className="text-sm font-semibold uppercase tracking-[0.18em] text-amber-300">Vessel not found</p>
          <h1 id="vessel-detail-heading" className="mt-2 text-2xl font-semibold text-white">No vessel record for ID {vesselId}</h1>
          <p className="mt-2 text-sm text-slate-400">The record may have been removed or the address may be incorrect.</p>
        </div>
      )}

      {!loading && error instanceof ApiError && error.status === 403 && (
        <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/5 p-6">
          <h1 id="vessel-detail-heading" className="text-2xl font-semibold text-white">Access denied</h1>
          <p className="mt-2 text-sm text-rose-200">{error.message}</p>
        </div>
      )}

      {!loading && error && !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && (
        <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-rose-200">{vesselError(error)}</p>
          <button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200 sm:self-auto">Retry</button>
        </div>
      )}

      {!loading && !error && vessel && (
        <article className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 sm:p-8">
          <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Vessel record</p>
          <h1 id="vessel-detail-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">{vessel.name}</h1>
          <dl className="mt-8 grid gap-5 border-t border-slate-800 pt-6 sm:grid-cols-2">
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Vessel ID</dt>
              <dd className="mt-2 font-mono text-sm text-slate-100">{vessel.id}</dd>
            </div>
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">IMO number</dt>
              <dd className="mt-2 font-mono text-sm text-slate-100">{vessel.imo}</dd>
            </div>
          </dl>
        </article>
      )}
    </section>
  )
}
