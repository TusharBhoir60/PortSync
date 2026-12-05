import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { DispatchActions } from '../components/records/MovementActions'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listDispatches } from '../api/services/dispatches'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatLocalDateTime } from '../utils/dateTime'
import type { DispatchMode, DispatchStatus } from '../types/api'

const PAGE_SIZE = 20
const MODES: DispatchMode[] = ['RAIL', 'ROAD']
const STATUSES: DispatchStatus[] = ['PENDING', 'DISPATCHED', 'CANCELLED']

function positiveInteger(value: string | null): number | undefined {
  if (!value) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : undefined
}

function enumValue<T extends string>(value: string | null, values: readonly T[]): T | undefined {
  return values.find((option) => option === value)
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Dispatches could not be loaded.'
}

function DispatchTimestamp({ value }: { value: string | null }) {
  const formatted = formatLocalDateTime(value)
  return value === null || formatted === 'Invalid date/time' ? <span>{formatted}</span> : <time dateTime={value} title="Displayed in your local time">{formatted}</time>
}

export function DispatchListPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const [containerDraft, setContainerDraft] = useState(searchParams.get('container_id') ?? '')
  const [bayDraft, setBayDraft] = useState(searchParams.get('bay_id') ?? '')
  const page = positiveInteger(searchParams.get('page')) ?? 1
  const status = enumValue(searchParams.get('status'), STATUSES)
  const mode = enumValue(searchParams.get('mode'), MODES)
  const containerId = searchParams.get('container_id')?.trim() || undefined
  const bayId = searchParams.get('bay_id')?.trim() || undefined

  const loadDispatches = useCallback((signal: AbortSignal) => listDispatches({
    page,
    page_size: PAGE_SIZE,
    ...(status ? { status } : {}),
    ...(mode ? { mode } : {}),
    ...(containerId ? { container_id: containerId } : {}),
    ...(bayId ? { bay_id: bayId } : {}),
  }, { signal }), [page, status, mode, containerId, bayId])
  const { data, loading, error, refetch } = useApiQuery(loadDispatches)

  useEffect(() => {
    setContainerDraft(searchParams.get('container_id') ?? '')
    setBayDraft(searchParams.get('bay_id') ?? '')
  }, [searchParams])

  function updateQuery(changes: Record<string, string>) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    next.delete('page')
    setSearchParams(next)
  }

  function applyReferenceFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    updateQuery({ container_id: containerDraft.trim(), bay_id: bayDraft.trim() })
  }

  function goToPage(nextPage: number) {
    const next = new URLSearchParams(searchParams)
    if (nextPage === 1) next.delete('page')
    else next.set('page', String(nextPage))
    setSearchParams(next)
  }

  const canGoBack = page > 1
  const canGoForward = data !== null && page * data.page_size < data.total

  return (
    <section className="space-y-6" aria-labelledby="dispatches-heading">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operations</p>
        <h1 id="dispatches-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Dispatches</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-300">Browse dispatch records and their recorded references. Timestamps are displayed in your local time.</p>
      </header>

      <DispatchActions refresh={refetch} />

      <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div><label htmlFor="dispatch-status-filter" className="mb-2 block text-sm font-medium text-slate-200">Status</label><select id="dispatch-status-filter" value={status ?? ''} onChange={(event) => updateQuery({ status: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20"><option value="">All statuses</option>{STATUSES.map((value) => <option key={value} value={value}>{value}</option>)}</select></div>
          <div><label htmlFor="dispatch-mode-filter" className="mb-2 block text-sm font-medium text-slate-200">Mode</label><select id="dispatch-mode-filter" value={mode ?? ''} onChange={(event) => updateQuery({ mode: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20"><option value="">All modes</option>{MODES.map((value) => <option key={value} value={value}>{value}</option>)}</select></div>
        </div>
        <form onSubmit={applyReferenceFilters} className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <div><label htmlFor="dispatch-container-filter" className="mb-2 block text-sm font-medium text-slate-200">Container ID</label><input id="dispatch-container-filter" type="text" maxLength={64} value={containerDraft} onChange={(event) => setContainerDraft(event.target.value)} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" /></div>
          <div><label htmlFor="dispatch-bay-filter" className="mb-2 block text-sm font-medium text-slate-200">Bay ID</label><input id="dispatch-bay-filter" type="text" maxLength={64} value={bayDraft} onChange={(event) => setBayDraft(event.target.value)} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" /></div>
          <button type="submit" className="rounded-lg bg-cyan-300 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-200 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-200">Apply reference filters</button>
        </form>
      </div>

      {!loading && error && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading dispatches…</p>}
      {!loading && !error && data && data.items.length === 0 && <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-10 text-center"><h2 className="font-semibold text-white">{data.total === 0 ? 'No dispatches found' : 'No dispatches on this page'}</h2><p className="mt-2 text-sm text-slate-400">{data.total === 0 ? 'No dispatch records match the selected filters.' : 'Try another page or adjust the filters.'}</p>{data.total > 0 && <PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} />}</div>}

      {!loading && !error && data && data.items.length > 0 && <>
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60"><div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><table className="w-full min-w-[64rem] text-left text-sm"><caption className="sr-only">Dispatch records matching the selected filters</caption><thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400"><tr><th scope="col" className="px-4 py-3">Dispatch ID</th><th scope="col" className="px-4 py-3">Container</th><th scope="col" className="px-4 py-3">Mode</th><th scope="col" className="px-4 py-3">Bay ID</th><th scope="col" className="px-4 py-3">Destination</th><th scope="col" className="px-4 py-3">Planned</th><th scope="col" className="px-4 py-3">Actual</th><th scope="col" className="px-4 py-3">Status</th></tr></thead><tbody className="divide-y divide-slate-800">{data.items.map((dispatch) => <tr key={dispatch.id} className="text-slate-200 hover:bg-slate-900/70"><td className="whitespace-nowrap px-4 py-4 font-medium text-cyan-200"><Link to={`/dispatches/${dispatch.id}`} state={{ returnTo: `${location.pathname}${location.search}` }} className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{dispatch.id}</Link></td><td className="whitespace-nowrap px-4 py-4"><Link to={`/containers/${encodeURIComponent(dispatch.container_id)}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{dispatch.container_id}</Link></td><td className="whitespace-nowrap px-4 py-4">{dispatch.mode}</td><td className="whitespace-nowrap px-4 py-4">{dispatch.bay_id ?? 'Not recorded'}</td><td className="whitespace-nowrap px-4 py-4">{dispatch.destination}</td><td className="whitespace-nowrap px-4 py-4"><DispatchTimestamp value={dispatch.planned_at} /></td><td className="whitespace-nowrap px-4 py-4"><DispatchTimestamp value={dispatch.actual_at} /></td><td className="whitespace-nowrap px-4 py-4">{dispatch.status}</td></tr>)}</tbody></table></div></div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-slate-400" aria-live="polite">{data.total} {data.total === 1 ? 'dispatch' : 'dispatches'} · Page {data.page}</p><PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} /></div>
      </>}
    </section>
  )
}

function PageControls({ page, canGoBack, canGoForward, onPage }: { page: number; canGoBack: boolean; canGoForward: boolean; onPage: (page: number) => void }) {
  return <nav aria-label="Dispatch list pages" className="mt-4 flex items-center justify-center gap-2 sm:mt-0"><button type="button" onClick={() => onPage(page - 1)} disabled={!canGoBack} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button><span className="px-2 text-sm text-slate-400">Page {page}</span><button type="button" onClick={() => onPage(page + 1)} disabled={!canGoForward} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button></nav>
}
