import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { YardActions } from '../components/records/CargoActions'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listYardSlots } from '../api/services/yard'
import { useApiQuery } from '../hooks/useApiQuery'
import type { YardSlot } from '../types/api'

const PAGE_SIZE = 20

function positiveInteger(value: string | null): number | undefined {
  if (!value) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : undefined
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Yard slots could not be loaded.'
}

function formatPosition(position: YardSlot['position']): string {
  return position === null ? 'Not recorded' : JSON.stringify(position, null, 2)
}

export function YardListPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const [searchDraft, setSearchDraft] = useState(searchParams.get('search') ?? '')
  const page = positiveInteger(searchParams.get('page')) ?? 1
  const block = searchParams.get('block')?.trim() || undefined
  const search = searchParams.get('search')?.trim() || undefined

  const loadYardSlots = useCallback((signal: AbortSignal) => listYardSlots({
    page,
    page_size: PAGE_SIZE,
    ...(block ? { block } : {}),
    ...(search ? { search } : {}),
  }, { signal }), [page, block, search])
  const { data, loading, error, refetch } = useApiQuery(loadYardSlots)

  useEffect(() => {
    setSearchDraft(searchParams.get('search') ?? '')
  }, [searchParams])

  function updateQuery(changes: Record<string, string>) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(changes)) {
      if (value.trim()) next.set(key, value.trim())
      else next.delete(key)
    }
    next.delete('page')
    setSearchParams(next)
  }

  function applySearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    updateQuery({ search: searchDraft })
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
    <section className="space-y-6" aria-labelledby="yard-heading">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operations</p>
        <h1 id="yard-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Yard slots</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-300">Browse yard-slot records and recorded occupancy.</p>
      </header>

      <YardActions refresh={refetch} />

      <div className="grid gap-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4 sm:grid-cols-2">
        <div>
          <label htmlFor="yard-block-filter" className="mb-2 block text-sm font-medium text-slate-200">Block</label>
          <input id="yard-block-filter" type="text" maxLength={64} value={block ?? ''} onChange={(event) => updateQuery({ block: event.target.value })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
        </div>
        <form onSubmit={applySearch} role="search">
          <label htmlFor="yard-search" className="mb-2 block text-sm font-medium text-slate-200">Search slot ID</label>
          <div className="flex w-full gap-2">
            <input id="yard-search" type="search" value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search yard-slot ID" maxLength={64} className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
            <button type="submit" className="rounded-lg bg-cyan-300 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-200 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-200">Search</button>
          </div>
        </form>
      </div>

      {!loading && error && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading yard slots…</p>}
      {!loading && !error && data && data.items.length === 0 && <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-10 text-center"><h2 className="font-semibold text-white">{data.total === 0 ? 'No yard slots found' : 'No yard slots on this page'}</h2><p className="mt-2 text-sm text-slate-400">{data.total === 0 ? 'No yard-slot records match the selected filters.' : 'Try another page or adjust the filters.'}</p>{data.total > 0 && <PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} />}</div>}

      {!loading && !error && data && data.items.length > 0 && <>
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60"><div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><table className="w-full min-w-[42rem] text-left text-sm"><caption className="sr-only">Yard slots matching the selected filters</caption><thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400"><tr><th scope="col" className="px-4 py-3">Slot ID</th><th scope="col" className="px-4 py-3">Block</th><th scope="col" className="px-4 py-3">Position</th><th scope="col" className="px-4 py-3">Occupied</th><th scope="col" className="px-4 py-3">Capacity</th></tr></thead><tbody className="divide-y divide-slate-800">{data.items.map((slot) => <tr key={slot.id} className="text-slate-200 hover:bg-slate-900/70"><td className="whitespace-nowrap px-4 py-4 font-medium text-cyan-200"><Link to={`/yard/${encodeURIComponent(slot.id)}`} state={{ returnTo: `${location.pathname}${location.search}` }} className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{slot.id}</Link></td><td className="whitespace-nowrap px-4 py-4">{slot.block}</td><td className="max-w-xs truncate px-4 py-4 font-mono text-xs" title={formatPosition(slot.position)}>{slot.position === null ? 'Not recorded' : JSON.stringify(slot.position)}</td><td className="whitespace-nowrap px-4 py-4">{slot.occupied}</td><td className="whitespace-nowrap px-4 py-4">{slot.capacity}</td></tr>)}</tbody></table></div></div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-slate-400" aria-live="polite">{data.total} {data.total === 1 ? 'yard slot' : 'yard slots'} · Page {data.page}</p><PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} /></div>
      </>}
    </section>
  )
}

function PageControls({ page, canGoBack, canGoForward, onPage }: { page: number; canGoBack: boolean; canGoForward: boolean; onPage: (page: number) => void }) {
  return <nav aria-label="Yard-slot list pages" className="mt-4 flex items-center justify-center gap-2 sm:mt-0"><button type="button" onClick={() => onPage(page - 1)} disabled={!canGoBack} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button><span className="px-2 text-sm text-slate-400">Page {page}</span><button type="button" onClick={() => onPage(page + 1)} disabled={!canGoForward} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button></nav>
}
