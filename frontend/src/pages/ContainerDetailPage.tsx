import { useCallback, type ReactNode } from 'react'
import { ContainerActions } from '../components/records/CargoActions'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { getContainer } from '../api/services/containers'
import { useApiQuery } from '../hooks/useApiQuery'
import type { ContainerRecord } from '../types/api'

interface ContainerRouteState {
  returnTo?: unknown
}

function containerListReturnPath(state: unknown): string {
  const returnTo = (state as ContainerRouteState | null)?.returnTo
  return typeof returnTo === 'string' && /^\/containers(?:\?.*)?$/.test(returnTo) ? returnTo : '/containers'
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Container details could not be loaded.'
}

export function ContainerDetailPage() {
  const { containerId = '' } = useParams()
  const location = useLocation()
  const loadContainer = useCallback((signal: AbortSignal) => getContainer(containerId, { signal }), [containerId])
  const { data: container, loading, error, refetch } = useApiQuery(loadContainer)
  const returnTo = containerListReturnPath(location.state)

  return (
    <section className="space-y-6" aria-labelledby="container-detail-heading">
      {container?.id === containerId && !error && <fieldset disabled={loading} className="min-w-0">
        <ContainerActions key={container.id} record={container} refresh={refetch} />
      </fieldset>}
      <Link to={returnTo} className="inline-flex rounded-sm text-sm font-medium text-cyan-200 hover:text-cyan-100 hover:underline focus:outline-2 focus:outline-offset-4 focus:outline-cyan-300">← Back to containers</Link>
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading container details…</p>}
      {!loading && error instanceof ApiError && error.status === 404 && <div role="alert" className="rounded-xl border border-slate-800 bg-slate-950/60 p-6"><p className="text-sm font-semibold uppercase tracking-[0.18em] text-amber-300">Container not found</p><h1 id="container-detail-heading" className="mt-2 text-2xl font-semibold text-white">No container record for ID {containerId}</h1><p className="mt-2 text-sm text-slate-400">The record may have been removed or the address may be incorrect.</p></div>}
      {!loading && error instanceof ApiError && error.status === 403 && <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/5 p-6"><h1 id="container-detail-heading" className="text-2xl font-semibold text-white">Access denied</h1><p className="mt-2 text-sm text-rose-200">{error.message}</p></div>}
      {!loading && error && !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {!loading && !error && container && <ContainerRecordView container={container} />}
    </section>
  )
}

function ContainerRecordView({ container }: { container: ContainerRecord }) {
  return <article className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 sm:p-8"><p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Container record</p><h1 id="container-detail-heading" className="mt-2 break-all text-3xl font-semibold tracking-tight text-white">{container.id}</h1><dl className="mt-8 grid gap-x-8 gap-y-6 border-t border-slate-800 pt-6 sm:grid-cols-2">
    <DetailField label="Container ID"><span className="font-mono">{container.id}</span></DetailField>
    <DetailField label="Type">{container.type}</DetailField>
    <DetailField label="Size">{container.size_ft} ft</DetailField>
    <DetailField label="Weight">{container.weight_kg} kg</DetailField>
    <DetailField label="Status">{container.status}</DetailField>
    <DetailField label="Clearance"><ClearanceValue value={container.clearance} /></DetailField>
    <DetailField label="Visit">{container.visit_id === null ? 'Not linked' : <Link to={`/visits/${container.visit_id}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">Visit {container.visit_id}</Link>}</DetailField>
    <DetailField label="Yard slot">{container.yard_slot_id ?? 'Not assigned'}</DetailField>
    <DetailField label="Cargo category">{container.cargo_category ?? 'Not recorded'}</DetailField>
    <DetailField label="Origin">{container.origin ?? 'Not recorded'}</DetailField>
    <DetailField label="Destination">{container.destination ?? 'Not recorded'}</DetailField>
    <DetailField label="Record version"><span className="font-mono">{container.version}</span></DetailField>
  </dl></article>
}

function DetailField({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt><dd className="mt-2 text-sm text-slate-100">{children}</dd></div>
}

function ClearanceValue({ value }: { value: ContainerRecord['clearance'] }) {
  const style = {
    PENDING: 'border-slate-500/50 bg-slate-700/30 text-slate-200',
    CLEARED: 'border-cyan-300/30 bg-cyan-300/10 text-cyan-100',
    HELD: 'border-violet-300/30 bg-violet-300/10 text-violet-100',
  }[value]
  return <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-medium ${style}`}>{value}</span>
}
