import { AcademicPlans, academicExecution } from '../components/AcademicExecution'
import { useCallback, type ReactNode } from 'react'
import { DispatchActions } from '../components/records/MovementActions'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { getDispatch } from '../api/services/dispatches'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatLocalDateTime } from '../utils/dateTime'
import type { DispatchRecord } from '../types/api'

interface DispatchRouteState {
  returnTo?: unknown
}

function dispatchListReturnPath(state: unknown): string {
  const returnTo = (state as DispatchRouteState | null)?.returnTo
  return typeof returnTo === 'string' && /^\/dispatches(?:\?.*)?$/.test(returnTo) ? returnTo : '/dispatches'
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Dispatch details could not be loaded.'
}

function DispatchTimestamp({ label, value }: { label: string; value: string | null }) {
  const formatted = formatLocalDateTime(value)
  return <DetailField label={label}>{value === null || formatted === 'Invalid date/time' ? formatted : <time dateTime={value} title="Displayed in your local time">{formatted}</time>}</DetailField>
}

export function DispatchDetailPage() {
  const { dispatchId = '' } = useParams()
  const location = useLocation()
  const id = Number(dispatchId)
  const loadDispatch = useCallback((signal: AbortSignal) => getDispatch(id, { signal }), [id])
  const { data: dispatch, loading, error, refetch } = useApiQuery(loadDispatch)
  const returnTo = dispatchListReturnPath(location.state)

  return (
    <section className="space-y-6" aria-labelledby="dispatch-detail-heading">
      {dispatch?.id === id && !error && <fieldset disabled={loading} className="min-w-0">
        <DispatchActions key={dispatch.id} record={dispatch} refresh={refetch} />
      </fieldset>}
      {academicExecution && dispatch?.id === id && !error && <AcademicPlans key={id} dispatch={dispatch} refresh={refetch} />}
      <Link to={returnTo} className="inline-flex rounded-sm text-sm font-medium text-cyan-200 hover:text-cyan-100 hover:underline focus:outline-2 focus:outline-offset-4 focus:outline-cyan-300">← Back to dispatches</Link>
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading dispatch details…</p>}
      {!loading && error instanceof ApiError && error.status === 404 && <div role="alert" className="rounded-xl border border-slate-800 bg-slate-950/60 p-6"><p className="text-sm font-semibold uppercase tracking-[0.18em] text-amber-300">Dispatch not found</p><h1 id="dispatch-detail-heading" className="mt-2 text-2xl font-semibold text-white">No dispatch record for ID {dispatchId}</h1><p className="mt-2 text-sm text-slate-400">The record may have been removed or the address may be incorrect.</p></div>}
      {!loading && error instanceof ApiError && error.status === 403 && <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/5 p-6"><h1 id="dispatch-detail-heading" className="text-2xl font-semibold text-white">Access denied</h1><p className="mt-2 text-sm text-rose-200">{error.message}</p></div>}
      {!loading && error && !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {!loading && !error && dispatch && <DispatchRecordView dispatch={dispatch} />}
    </section>
  )
}

function DispatchRecordView({ dispatch }: { dispatch: DispatchRecord }) {
  return <article className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 sm:p-8"><p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Dispatch record</p><h1 id="dispatch-detail-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Dispatch {dispatch.id}</h1><dl className="mt-8 grid gap-x-8 gap-y-6 border-t border-slate-800 pt-6 sm:grid-cols-2">
    <DetailField label="Dispatch ID"><span className="font-mono">{dispatch.id}</span></DetailField>
    <DetailField label="Status">{dispatch.status}</DetailField>
    <DetailField label="Container"><Link to={`/containers/${encodeURIComponent(dispatch.container_id)}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{dispatch.container_id}</Link></DetailField>
    <DetailField label="Mode">{dispatch.mode}</DetailField>
    <DetailField label="Bay ID">{dispatch.bay_id ?? 'Not recorded'}</DetailField>
    <DetailField label="Destination">{dispatch.destination}</DetailField>
    <DispatchTimestamp label="Planned at" value={dispatch.planned_at} />
    <DispatchTimestamp label="Actual at" value={dispatch.actual_at} />
  </dl></article>
}

function DetailField({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt><dd className="mt-2 text-sm text-slate-100">{children}</dd></div>
}
