import { useCallback, type ReactNode } from 'react'
import { YardActions } from '../components/records/CargoActions'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listContainers } from '../api/services/containers'
import { getYardSlot } from '../api/services/yard'
import { useApiQuery } from '../hooks/useApiQuery'
import type { ContainerRecord, YardSlot } from '../types/api'

const CONTAINER_PAGE_SIZE = 20

interface YardRouteState {
  returnTo?: unknown
}

function yardListReturnPath(state: unknown): string {
  const returnTo = (state as YardRouteState | null)?.returnTo
  return typeof returnTo === 'string' && /^\/yard(?:\?.*)?$/.test(returnTo) ? returnTo : '/yard'
}

function positiveInteger(value: string | null): number | undefined {
  if (!value) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : undefined
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Yard-slot details could not be loaded.'
}

function formatPosition(position: YardSlot['position']): string {
  return position === null ? 'Not recorded' : JSON.stringify(position, null, 2)
}

export function YardDetailPage() {
  const { slotId = '' } = useParams()
  const location = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  const containerPage = positiveInteger(searchParams.get('container_page')) ?? 1
  const loadSlot = useCallback((signal: AbortSignal) => getYardSlot(slotId, { signal }), [slotId])
  const { data: slot, loading, error, refetch } = useApiQuery(loadSlot)
  const relatedSlotId = slot?.id
  const loadContainers = useCallback((signal: AbortSignal) => relatedSlotId
    ? listContainers({ page: containerPage, page_size: CONTAINER_PAGE_SIZE, yard_slot_id: relatedSlotId }, { signal })
    : Promise.resolve(null), [relatedSlotId, containerPage])
  const { data: containers, loading: containersLoading, error: containersError, refetch: retryContainers } = useApiQuery(loadContainers)
  const returnTo = yardListReturnPath(location.state)

  function goToContainerPage(page: number) {
    const next = new URLSearchParams(searchParams)
    if (page === 1) next.delete('container_page')
    else next.set('container_page', String(page))
    setSearchParams(next)
  }

  return (
    <section className="space-y-6" aria-labelledby="yard-detail-heading">
      {slot?.id === slotId && !error && <fieldset disabled={loading} className="min-w-0">
        <YardActions key={slot.id} record={slot} refresh={refetch} returnTo={returnTo} />
      </fieldset>}
      <Link to={returnTo} className="inline-flex rounded-sm text-sm font-medium text-cyan-200 hover:text-cyan-100 hover:underline focus:outline-2 focus:outline-offset-4 focus:outline-cyan-300">← Back to yard slots</Link>
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading yard-slot details…</p>}
      {!loading && error instanceof ApiError && error.status === 404 && <div role="alert" className="rounded-xl border border-slate-800 bg-slate-950/60 p-6"><p className="text-sm font-semibold uppercase tracking-[0.18em] text-amber-300">Yard slot not found</p><h1 id="yard-detail-heading" className="mt-2 text-2xl font-semibold text-white">No yard-slot record for ID {slotId}</h1><p className="mt-2 text-sm text-slate-400">The record may have been removed or the address may be incorrect.</p></div>}
      {!loading && error instanceof ApiError && error.status === 403 && <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/5 p-6"><h1 id="yard-detail-heading" className="text-2xl font-semibold text-white">Access denied</h1><p className="mt-2 text-sm text-rose-200">{error.message}</p></div>}
      {!loading && error && !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {!loading && !error && slot && <>
        <YardSlotRecord slot={slot} />
        <section className="space-y-4" aria-labelledby="assigned-containers-heading">
          <div><p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Related records</p><h2 id="assigned-containers-heading" className="mt-2 text-xl font-semibold text-white">Containers assigned to this slot</h2><p className="mt-1 text-sm text-slate-400">Container records are loaded from the container list API using its yard-slot filter.</p></div>
          {containersLoading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading assigned containers…</p>}
          {!containersLoading && containersError && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(containersError)}</p><button type="button" onClick={retryContainers} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
          {!containersLoading && !containersError && containers && containers.items.length === 0 && <p className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-8 text-center text-sm text-slate-400">No containers are returned for this yard slot.</p>}
          {!containersLoading && !containersError && containers && containers.items.length > 0 && <>
            <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60"><div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><table className="w-full min-w-[32rem] text-left text-sm"><caption className="sr-only">Containers assigned to yard slot {slot.id}</caption><thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400"><tr><th scope="col" className="px-4 py-3">Container ID</th><th scope="col" className="px-4 py-3">Type</th><th scope="col" className="px-4 py-3">Size</th><th scope="col" className="px-4 py-3">Status</th></tr></thead><tbody className="divide-y divide-slate-800">{containers.items.map((container) => <ContainerRow key={container.id} container={container} />)}</tbody></table></div></div>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-slate-400" aria-live="polite">{containers.total} {containers.total === 1 ? 'container' : 'containers'} · Page {containers.page}</p><PageControls page={containerPage} canGoBack={containerPage > 1} canGoForward={containerPage * containers.page_size < containers.total} onPage={goToContainerPage} /></div>
          </>}
        </section>
      </>}
    </section>
  )
}

function YardSlotRecord({ slot }: { slot: YardSlot }) {
  return <article className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 sm:p-8"><p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Yard slot</p><h1 id="yard-detail-heading" className="mt-2 break-all text-3xl font-semibold tracking-tight text-white">{slot.id}</h1><dl className="mt-8 grid gap-x-8 gap-y-6 border-t border-slate-800 pt-6 sm:grid-cols-2"><DetailField label="Slot ID"><span className="font-mono">{slot.id}</span></DetailField><DetailField label="Block">{slot.block}</DetailField><DetailField label="Occupied">{slot.occupied}</DetailField><DetailField label="Capacity">{slot.capacity}</DetailField><div className="sm:col-span-2"><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">Position</dt><dd className="mt-2">{slot.position === null ? <span className="text-sm text-slate-100">Not recorded</span> : <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-4 font-mono text-xs leading-5 text-slate-200">{formatPosition(slot.position)}</pre>}</dd></div></dl></article>
}

function ContainerRow({ container }: { container: ContainerRecord }) {
  return <tr className="text-slate-200 hover:bg-slate-900/70"><td className="whitespace-nowrap px-4 py-4 font-medium text-cyan-200"><Link to={`/containers/${encodeURIComponent(container.id)}`} className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{container.id}</Link></td><td className="whitespace-nowrap px-4 py-4">{container.type}</td><td className="whitespace-nowrap px-4 py-4">{container.size_ft} ft</td><td className="whitespace-nowrap px-4 py-4">{container.status}</td></tr>
}

function DetailField({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt><dd className="mt-2 text-sm text-slate-100">{children}</dd></div>
}

function PageControls({ page, canGoBack, canGoForward, onPage }: { page: number; canGoBack: boolean; canGoForward: boolean; onPage: (page: number) => void }) {
  return <nav aria-label="Assigned container pages" className="flex items-center gap-2"><button type="button" onClick={() => onPage(page - 1)} disabled={!canGoBack} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button><span className="px-2 text-sm text-slate-400">Page {page}</span><button type="button" onClick={() => onPage(page + 1)} disabled={!canGoForward} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button></nav>
}
