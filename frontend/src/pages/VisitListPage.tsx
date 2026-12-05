import { useCallback } from 'react'
import { VisitActions } from '../components/records/VesselActions'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listVisits } from '../api/services/visits'
import { listVessels } from '../api/services/vessels'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatLocalDateTime } from '../utils/dateTime'
import type { Vessel, VisitStatus } from '../types/api'

const PAGE_SIZE = 20
const VESSEL_PAGE_SIZE = 100
const VISIT_STATUSES: VisitStatus[] = ['APPROACHING', 'WAITING', 'DOCKED', 'OPERATING', 'COMPLETED', 'CANCELLED']

function positiveInteger(value: string | null): number | undefined {
  if (!value) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : undefined
}

function visitStatus(value: string | null): VisitStatus | undefined {
  return VISIT_STATUSES.find((status) => status === value)
}

async function loadAllVessels(signal: AbortSignal): Promise<Vessel[]> {
  const firstPage = await listVessels({ page: 1, page_size: VESSEL_PAGE_SIZE }, { signal })
  const pageCount = Math.ceil(firstPage.total / firstPage.page_size)
  if (pageCount <= 1) return firstPage.items

  const remainingPages = await Promise.all(Array.from({ length: pageCount - 1 }, (_, index) =>
    listVessels({ page: index + 2, page_size: VESSEL_PAGE_SIZE }, { signal }),
  ))
  return [firstPage, ...remainingPages].flatMap((page) => page.items)
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Vessel visits could not be loaded.'
}

function VisitTimestamp({ value }: { value: string | null }) {
  const formatted = formatLocalDateTime(value)
  if (value === null || formatted === 'Invalid date/time') return <span>{formatted}</span>
  return <time dateTime={value} title="Displayed in your local time">{formatted}</time>
}

export function VisitListPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const page = positiveInteger(searchParams.get('page')) ?? 1
  const vesselId = positiveInteger(searchParams.get('vessel_id'))
  const status = visitStatus(searchParams.get('status'))

  const loadVisits = useCallback((signal: AbortSignal) => listVisits({
    page,
    page_size: PAGE_SIZE,
    ...(vesselId ? { vessel_id: vesselId } : {}),
    ...(status ? { status } : {}),
  }, { signal }), [page, vesselId, status])
  const { data, loading, error, refetch } = useApiQuery(loadVisits)

  const loadVesselOptions = useCallback((signal: AbortSignal) => loadAllVessels(signal), [])
  const { data: vessels, loading: vesselsLoading, error: vesselsError, refetch: retryVessels } = useApiQuery(loadVesselOptions)

  function updateFilter(key: 'vessel_id' | 'status', value: string) {
    const next = new URLSearchParams(searchParams)
    if (value) next.set(key, value)
    else next.delete(key)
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
    <section className="space-y-6" aria-labelledby="visits-heading">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operations</p>
        <h1 id="visits-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Vessel visits</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-300">Browse vessel arrival and departure records.</p>
      </header>

      <VisitActions refresh={refetch} />

      <div className="grid gap-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4 sm:grid-cols-2">
        <div>
          <label htmlFor="visit-vessel-filter" className="mb-2 block text-sm font-medium text-slate-200">Vessel</label>
          <select
            id="visit-vessel-filter"
            value={vesselId ? String(vesselId) : ''}
            disabled={vesselsLoading || vesselsError !== null}
            onChange={(event) => updateFilter('vessel_id', event.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20 disabled:opacity-60"
          >
            <option value="">All vessels</option>
            {(vessels ?? []).map((vessel) => (
              <option key={vessel.id} value={vessel.id}>{vessel.name} ({vessel.imo})</option>
            ))}
          </select>
          {vesselsLoading && <p role="status" className="mt-1 text-xs text-slate-500">Loading vessel options…</p>}
          {!vesselsLoading && vesselsError && (
            <div className="mt-2 flex items-center gap-3 text-xs text-rose-200">
              <span>Vessel options could not be loaded.</span>
              <button type="button" onClick={retryVessels} className="underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">Retry</button>
            </div>
          )}
        </div>
        <div>
          <label htmlFor="visit-status-filter" className="mb-2 block text-sm font-medium text-slate-200">Visit status</label>
          <select
            id="visit-status-filter"
            value={status ?? ''}
            onChange={(event) => updateFilter('status', event.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20"
          >
            <option value="">All statuses</option>
            {VISIT_STATUSES.map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
        </div>
      </div>

      {!loading && error && (
        <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-rose-200">{requestError(error)}</p>
          <button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200 sm:self-auto">Retry</button>
        </div>
      )}

      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading visits…</p>}

      {!loading && !error && data && data.items.length === 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-10 text-center">
          <h2 className="font-semibold text-white">{data.total === 0 ? 'No visits found' : 'No visits on this page'}</h2>
          <p className="mt-2 text-sm text-slate-400">{data.total === 0 ? 'No vessel visits match the selected filters.' : 'Try another page or adjust the filters.'}</p>
          {data.total > 0 && (
            <nav aria-label="Vessel visit list pages" className="mt-5 flex justify-center gap-2">
              <button type="button" onClick={() => goToPage(page - 1)} disabled={!canGoBack} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button>
              <button type="button" onClick={() => goToPage(page + 1)} disabled={!canGoForward} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button>
            </nav>
          )}
        </div>
      )}

      {!loading && !error && data && data.items.length > 0 && (
        <>
          <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60">
            <div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan">
              <table className="w-full min-w-[60rem] text-left text-sm">
                <caption className="sr-only">Vessel visits matching the selected filters</caption>
                <thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400">
                  <tr>
                    <th scope="col" className="px-4 py-3">Visit ID</th>
                    <th scope="col" className="px-4 py-3">Vessel</th>
                    <th scope="col" className="px-4 py-3">Status</th>
                    <th scope="col" className="px-4 py-3">Cargo type</th>
                    <th scope="col" className="px-4 py-3">ETA</th>
                    <th scope="col" className="px-4 py-3">ATA</th>
                    <th scope="col" className="px-4 py-3">Departed</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {data.items.map((visit) => (
                    <tr key={visit.id} className="text-slate-200 hover:bg-slate-900/70">
                      <td className="whitespace-nowrap px-4 py-4 font-medium text-cyan-200">
                        <Link to={`/visits/${visit.id}`} state={{ returnTo: `${location.pathname}${location.search}` }} className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{visit.id}</Link>
                      </td>
                      <td className="whitespace-nowrap px-4 py-4">
                        <Link to={`/vessels/${visit.vessel_id}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">Vessel {visit.vessel_id}</Link>
                      </td>
                      <td className="whitespace-nowrap px-4 py-4">{visit.status}</td>
                      <td className="whitespace-nowrap px-4 py-4">{visit.cargo_type ?? 'Not recorded'}</td>
                      <td className="whitespace-nowrap px-4 py-4"><VisitTimestamp value={visit.eta} /></td>
                      <td className="whitespace-nowrap px-4 py-4"><VisitTimestamp value={visit.ata} /></td>
                      <td className="whitespace-nowrap px-4 py-4"><VisitTimestamp value={visit.departed_at} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-slate-400" aria-live="polite">{data.total} {data.total === 1 ? 'visit' : 'visits'} · Page {data.page}</p>
            <nav aria-label="Vessel visit list pages" className="flex items-center gap-2">
              <button type="button" onClick={() => goToPage(page - 1)} disabled={!canGoBack || loading} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button>
              <button type="button" onClick={() => goToPage(page + 1)} disabled={!canGoForward || loading} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button>
            </nav>
          </div>
        </>
      )}
    </section>
  )
}
