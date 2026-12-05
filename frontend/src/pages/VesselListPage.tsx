import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { VesselActions } from '../components/records/VesselActions'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listVessels } from '../api/services/vessels'
import { useApiQuery } from '../hooks/useApiQuery'

const PAGE_SIZE = 20

function pageFrom(value: string | null): number {
  if (!value) return 1
  const page = Number(value)
  return Number.isSafeInteger(page) && page > 0 ? page : 1
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Vessels could not be loaded.'
}

export function VesselListPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const page = pageFrom(searchParams.get('page'))
  const search = searchParams.get('search')?.trim() ?? ''
  const [searchDraft, setSearchDraft] = useState(search)

  useEffect(() => setSearchDraft(search), [search])

  const loadVessels = useCallback((signal: AbortSignal) => listVessels({
    page,
    page_size: PAGE_SIZE,
    ...(search ? { search } : {}),
  }, { signal }), [page, search])
  const { data, loading, error, refetch } = useApiQuery(loadVessels)

  function applySearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = new URLSearchParams(searchParams)
    const value = searchDraft.trim()
    if (value) next.set('search', value)
    else next.delete('search')
    next.delete('page')
    setSearchParams(next)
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
    <section className="space-y-6" aria-labelledby="vessels-heading">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operations</p>
          <h1 id="vessels-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Vessels</h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-300">Browse registered vessels.</p>
        </div>
        <form onSubmit={applySearch} role="search" className="flex w-full gap-2 sm:max-w-md">
          <label htmlFor="vessel-search" className="sr-only">Search vessels by name or IMO</label>
          <input
            id="vessel-search"
            type="search"
            value={searchDraft}
            onChange={(event) => setSearchDraft(event.target.value)}
            placeholder="Search name or IMO"
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20"
          />
          <button type="submit" className="rounded-lg bg-cyan-300 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-200 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-200">Search</button>
        </form>
      </header>

      <VesselActions refresh={refetch} />

      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading vessels…</p>}

      {!loading && error && (
        <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-rose-200">{requestError(error)}</p>
          <button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200 sm:self-auto">Retry</button>
        </div>
      )}

      {!loading && !error && data && data.items.length === 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-10 text-center">
          <h2 className="font-semibold text-white">{data.total === 0 ? 'No vessels found' : 'No vessels on this page'}</h2>
          <p className="mt-2 text-sm text-slate-400">
            {data.total === 0
              ? search ? `No registered vessels match “${search}”.` : 'There are no registered vessels to display.'
              : 'Try another page or adjust the search.'}
          </p>
          {data.total > 0 && (
            <nav aria-label="Vessel list pages" className="mt-5 flex justify-center gap-2">
              <button type="button" onClick={() => goToPage(page - 1)} disabled={!canGoBack || loading} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button>
              <button type="button" onClick={() => goToPage(page + 1)} disabled={!canGoForward || loading} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button>
            </nav>
          )}
        </div>
      )}

      {!loading && !error && data && data.items.length > 0 && (
        <>
          <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60">
            <div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan">
              <table className="w-full min-w-[34rem] text-left text-sm">
                <caption className="sr-only">Registered vessels matching the selected page and search</caption>
                <thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400">
                  <tr>
                    <th scope="col" className="px-5 py-3">ID</th>
                    <th scope="col" className="px-5 py-3">IMO</th>
                    <th scope="col" className="px-5 py-3">Name</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {data.items.map((vessel) => (
                    <tr key={vessel.id} className="text-slate-200 hover:bg-slate-900/70">
                      <td className="whitespace-nowrap px-5 py-4 font-medium text-cyan-200">
                        <Link
                          to={`/vessels/${vessel.id}`}
                          state={{ returnTo: `${location.pathname}${location.search}` }}
                          className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300"
                        >
                          {vessel.id}
                        </Link>
                      </td>
                      <td className="whitespace-nowrap px-5 py-4 font-mono text-xs">{vessel.imo}</td>
                      <td className="px-5 py-4">{vessel.name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-slate-400" aria-live="polite">
              {data.total} {data.total === 1 ? 'vessel' : 'vessels'} · Page {data.page}
            </p>
            <nav aria-label="Vessel list pages" className="flex items-center gap-2">
              <button type="button" onClick={() => goToPage(page - 1)} disabled={!canGoBack || loading} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button>
              <button type="button" onClick={() => goToPage(page + 1)} disabled={!canGoForward || loading} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button>
            </nav>
          </div>
        </>
      )}
    </section>
  )
}
