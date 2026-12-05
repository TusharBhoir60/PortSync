import { useCallback } from 'react'
import { VisitActions } from '../components/records/VesselActions'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { getVisit } from '../api/services/visits'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatLocalDateTime } from '../utils/dateTime'
import type { VesselVisit } from '../types/api'

interface VisitRouteState {
  returnTo?: unknown
}

function visitListReturnPath(state: unknown): string {
  const returnTo = (state as VisitRouteState | null)?.returnTo
  return typeof returnTo === 'string' && /^\/visits(?:\?.*)?$/.test(returnTo) ? returnTo : '/visits'
}

function VisitTimestamp({ label, value }: { label: string; value: string | null }) {
  const formatted = formatLocalDateTime(value)
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt>
      <dd className="mt-2 text-sm text-slate-100">
        {value === null || formatted === 'Invalid date/time'
          ? formatted
          : <time dateTime={value} title="Displayed in your local time">{formatted}</time>}
      </dd>
    </div>
  )
}

function visitError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Vessel visit details could not be loaded.'
}

export function VisitDetailPage() {
  const { visitId = '' } = useParams()
  const location = useLocation()
  const id = Number(visitId)
  const loadVisit = useCallback((signal: AbortSignal) => getVisit(id, { signal }), [id])
  const { data: visit, loading, error, refetch } = useApiQuery(loadVisit)
  const returnTo = visitListReturnPath(location.state)

  return (
    <section className="space-y-6" aria-labelledby="visit-detail-heading">
      {visit?.id === id && !error && <fieldset disabled={loading} className="min-w-0">
        <VisitActions key={visit.id} record={visit} refresh={refetch} />
      </fieldset>}
      <Link to={returnTo} className="inline-flex rounded-sm text-sm font-medium text-cyan-200 hover:text-cyan-100 hover:underline focus:outline-2 focus:outline-offset-4 focus:outline-cyan-300">
        ← Back to visits
      </Link>

      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading visit details…</p>}

      {!loading && error instanceof ApiError && error.status === 404 && (
        <div role="alert" className="rounded-xl border border-slate-800 bg-slate-950/60 p-6">
          <p className="text-sm font-semibold uppercase tracking-[0.18em] text-amber-300">Visit not found</p>
          <h1 id="visit-detail-heading" className="mt-2 text-2xl font-semibold text-white">No visit record for ID {visitId}</h1>
          <p className="mt-2 text-sm text-slate-400">The record may have been removed or the address may be incorrect.</p>
        </div>
      )}

      {!loading && error instanceof ApiError && error.status === 403 && (
        <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/5 p-6">
          <h1 id="visit-detail-heading" className="text-2xl font-semibold text-white">Access denied</h1>
          <p className="mt-2 text-sm text-rose-200">{error.message}</p>
        </div>
      )}

      {!loading && error && !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && (
        <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-rose-200">{visitError(error)}</p>
          <button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200 sm:self-auto">Retry</button>
        </div>
      )}

      {!loading && !error && visit && <VisitRecord visit={visit} />}
    </section>
  )
}

function VisitRecord({ visit }: { visit: VesselVisit }) {
  return (
    <article className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 sm:p-8">
      <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Vessel visit</p>
      <h1 id="visit-detail-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Visit {visit.id}</h1>
      <dl className="mt-8 grid gap-x-8 gap-y-6 border-t border-slate-800 pt-6 sm:grid-cols-2">
        <div>
          <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Visit ID</dt>
          <dd className="mt-2 font-mono text-sm text-slate-100">{visit.id}</dd>
        </div>
        <div>
          <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Vessel</dt>
          <dd className="mt-2 text-sm">
            <Link to={`/vessels/${visit.vessel_id}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">
              Vessel {visit.vessel_id}
            </Link>
          </dd>
        </div>
        <div>
          <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Status</dt>
          <dd className="mt-2 text-sm text-slate-100">{visit.status}</dd>
        </div>
        <div>
          <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Cargo type</dt>
          <dd className="mt-2 text-sm text-slate-100">{visit.cargo_type ?? 'Not recorded'}</dd>
        </div>
        <VisitTimestamp label="ETA" value={visit.eta} />
        <VisitTimestamp label="ATA" value={visit.ata} />
        <VisitTimestamp label="Departed at" value={visit.departed_at} />
        <div>
          <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Record version</dt>
          <dd className="mt-2 font-mono text-sm text-slate-100">{visit.version}</dd>
        </div>
      </dl>
    </article>
  )
}
