import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ContainerActions } from '../components/records/CargoActions'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listContainers } from '../api/services/containers'
import { useApiQuery } from '../hooks/useApiQuery'
import type { ClearanceStatus, ContainerStatus } from '../types/api'

const PAGE_SIZE = 20
const CONTAINER_STATUSES: ContainerStatus[] = ['WAITING', 'ALLOCATED', 'MOVING', 'STORED', 'DISPATCHED']
const CLEARANCE_STATUSES: ClearanceStatus[] = ['PENDING', 'CLEARED', 'HELD']

function positiveInteger(value: string | null): number | undefined {
  if (!value) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : undefined
}

function enumValue<T extends string>(value: string | null, values: readonly T[]): T | undefined {
  return values.find((item) => item === value)
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Containers could not be loaded.'
}

export function ContainerListPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const [searchDraft, setSearchDraft] = useState(searchParams.get('search') ?? '')
  const page = positiveInteger(searchParams.get('page')) ?? 1
  const search = searchParams.get('search')?.trim() || undefined
  const status = enumValue(searchParams.get('status'), CONTAINER_STATUSES)
  const clearance = enumValue(searchParams.get('clearance'), CLEARANCE_STATUSES)
  const visitId = positiveInteger(searchParams.get('visit_id'))
  const yardSlotId = searchParams.get('yard_slot_id')?.trim() || undefined

  const loadContainers = useCallback((signal: AbortSignal) => listContainers({
    page,
    page_size: PAGE_SIZE,
    ...(search ? { search } : {}),
    ...(status ? { status } : {}),
    ...(clearance ? { clearance } : {}),
    ...(visitId ? { visit_id: visitId } : {}),
    ...(yardSlotId ? { yard_slot_id: yardSlotId } : {}),
  }, { signal }), [page, search, status, clearance, visitId, yardSlotId])
  const { data, loading, error, refetch } = useApiQuery(loadContainers)

  useEffect(() => {
    setSearchDraft(searchParams.get('search') ?? '')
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

  function applySearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    updateQuery({ search: searchDraft.trim() })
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
    <section className="space-y-6" aria-labelledby="containers-heading">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operations</p>
        <h1 id="containers-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Containers</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-300">Browse container records and their recorded references.</p>
      </header>

      <ContainerActions refresh={refetch} />

      <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4">
        <form onSubmit={applySearch} role="search" className="flex w-full gap-2 sm:max-w-lg">
          <label htmlFor="container-search" className="sr-only">Search container identifiers</label>
          <input id="container-search" type="search" value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search container ID" maxLength={64} className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
          <button type="submit" className="rounded-lg bg-cyan-300 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-200 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-200">Search</button>
        </form>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div>
            <label htmlFor="container-status-filter" className="mb-2 block text-sm font-medium text-slate-200">Status</label>
            <select id="container-status-filter" value={status ?? ''} onChange={(event) => updateQuery({ status: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20">
              <option value="">All statuses</option>
              {CONTAINER_STATUSES.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="container-clearance-filter" className="mb-2 block text-sm font-medium text-slate-200">Clearance</label>
            <select id="container-clearance-filter" value={clearance ?? ''} onChange={(event) => updateQuery({ clearance: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20">
              <option value="">All clearance values</option>
              {CLEARANCE_STATUSES.map((value) => <option key={value} value={value}>{value}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="container-visit-filter" className="mb-2 block text-sm font-medium text-slate-200">Visit ID</label>
            <input id="container-visit-filter" type="number" min="1" step="1" value={visitId ?? ''} onChange={(event) => updateQuery({ visit_id: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
          </div>
          <div>
            <label htmlFor="container-yard-filter" className="mb-2 block text-sm font-medium text-slate-200">Yard slot ID</label>
            <input id="container-yard-filter" type="text" maxLength={64} value={yardSlotId ?? ''} onChange={(event) => updateQuery({ yard_slot_id: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
          </div>
        </div>
      </div>

      {!loading && error && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading containers…</p>}

      {!loading && !error && data && data.items.length === 0 && <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-10 text-center"><h2 className="font-semibold text-white">{data.total === 0 ? 'No containers found' : 'No containers on this page'}</h2><p className="mt-2 text-sm text-slate-400">{data.total === 0 ? 'No container records match the selected filters.' : 'Try another page or adjust the filters.'}</p>{data.total > 0 && <PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} />}</div>}

      {!loading && !error && data && data.items.length > 0 && <>
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60"><div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><table className="w-full min-w-[64rem] text-left text-sm"><caption className="sr-only">Container records matching the selected filters</caption><thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400"><tr><th scope="col" className="px-4 py-3">Container ID</th><th scope="col" className="px-4 py-3">Type / size</th><th scope="col" className="px-4 py-3">Weight</th><th scope="col" className="px-4 py-3">Status</th><th scope="col" className="px-4 py-3">Clearance</th><th scope="col" className="px-4 py-3">Visit</th><th scope="col" className="px-4 py-3">Yard slot</th></tr></thead><tbody className="divide-y divide-slate-800">{data.items.map((container) => <tr key={container.id} className="text-slate-200 hover:bg-slate-900/70"><td className="whitespace-nowrap px-4 py-4 font-medium text-cyan-200"><Link to={`/containers/${encodeURIComponent(container.id)}`} state={{ returnTo: `${location.pathname}${location.search}` }} className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{container.id}</Link></td><td className="whitespace-nowrap px-4 py-4">{container.type} · {container.size_ft} ft</td><td className="whitespace-nowrap px-4 py-4">{container.weight_kg} kg</td><td className="whitespace-nowrap px-4 py-4">{container.status}</td><td className="whitespace-nowrap px-4 py-4"><ClearanceValue value={container.clearance} /></td><td className="whitespace-nowrap px-4 py-4">{container.visit_id === null ? 'Not linked' : <Link to={`/visits/${container.visit_id}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">Visit {container.visit_id}</Link>}</td><td className="whitespace-nowrap px-4 py-4">{container.yard_slot_id ?? 'Not assigned'}</td></tr>)}</tbody></table></div></div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-slate-400" aria-live="polite">{data.total} {data.total === 1 ? 'container' : 'containers'} · Page {data.page}</p><PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} /></div>
      </>}
    </section>
  )
}

function ClearanceValue({ value }: { value: ClearanceStatus }) {
  const style: Record<ClearanceStatus, string> = {
    PENDING: 'border-slate-500/50 bg-slate-700/30 text-slate-200',
    CLEARED: 'border-cyan-300/30 bg-cyan-300/10 text-cyan-100',
    HELD: 'border-violet-300/30 bg-violet-300/10 text-violet-100',
  }
  return <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-medium ${style[value]}`}>{value}</span>
}

function PageControls({ page, canGoBack, canGoForward, onPage }: { page: number; canGoBack: boolean; canGoForward: boolean; onPage: (page: number) => void }) {
  return <nav aria-label="Container list pages" className="mt-4 flex items-center justify-center gap-2 sm:mt-0"><button type="button" onClick={() => onPage(page - 1)} disabled={!canGoBack} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button><span className="px-2 text-sm text-slate-400">Page {page}</span><button type="button" onClick={() => onPage(page + 1)} disabled={!canGoForward} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button></nav>
}
