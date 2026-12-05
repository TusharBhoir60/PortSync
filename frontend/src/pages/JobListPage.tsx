import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { JobActions } from '../components/records/MovementActions'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listJobs } from '../api/services/jobs'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatLocalDateTime } from '../utils/dateTime'
import type { JobStatus } from '../types/api'

const PAGE_SIZE = 20
const JOB_STATUSES: JobStatus[] = ['PENDING', 'PLANNED', 'ACTIVE', 'HELD', 'COMPLETED', 'CANCELLED']

function positiveInteger(value: string | null): number | undefined {
  if (!value) return undefined
  const number = Number(value)
  return Number.isSafeInteger(number) && number > 0 ? number : undefined
}

function jobStatus(value: string | null): JobStatus | undefined {
  return JOB_STATUSES.find((status) => status === value)
}

function validDateTime(value: string | null): string | undefined {
  if (!value || Number.isNaN(new Date(value).getTime())) return undefined
  return new Date(value).toISOString()
}

function localDateTimeInput(value: string | null): string {
  const timestamp = validDateTime(value)
  if (!timestamp) return ''
  const date = new Date(timestamp)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

function utcDateTime(value: string): string | undefined {
  if (!value) return undefined
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString()
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Jobs could not be loaded.'
}

function JobTimestamp({ value }: { value: string }) {
  const formatted = formatLocalDateTime(value)
  return formatted === 'Invalid date/time' ? <span>{formatted}</span> : <time dateTime={value} title="Displayed in your local time">{formatted}</time>
}

export function JobListPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const [containerDraft, setContainerDraft] = useState(searchParams.get('container_id') ?? '')
  const page = positiveInteger(searchParams.get('page')) ?? 1
  const status = jobStatus(searchParams.get('status'))
  const containerId = searchParams.get('container_id')?.trim() || undefined
  const releaseFrom = validDateTime(searchParams.get('release_from'))
  const releaseTo = validDateTime(searchParams.get('release_to'))

  const loadJobs = useCallback((signal: AbortSignal) => listJobs({
    page,
    page_size: PAGE_SIZE,
    ...(status ? { status } : {}),
    ...(containerId ? { container_id: containerId } : {}),
    ...(releaseFrom ? { release_from: releaseFrom } : {}),
    ...(releaseTo ? { release_to: releaseTo } : {}),
  }, { signal }), [page, status, containerId, releaseFrom, releaseTo])
  const { data, loading, error, refetch } = useApiQuery(loadJobs)

  useEffect(() => {
    setContainerDraft(searchParams.get('container_id') ?? '')
  }, [searchParams])

  function updateQuery(changes: Record<string, string | undefined>) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    next.delete('page')
    setSearchParams(next)
  }

  function applyContainerFilter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    updateQuery({ container_id: containerDraft.trim() })
  }

  function updateLocalDateFilter(key: 'release_from' | 'release_to', value: string) {
    updateQuery({ [key]: utcDateTime(value) })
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
    <section className="space-y-6" aria-labelledby="jobs-heading">
      <header>
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operations</p>
        <h1 id="jobs-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Jobs</h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-300">Browse operational job records. Timestamps are displayed in your local time.</p>
      </header>

      <JobActions refresh={refetch} />

      <div className="grid gap-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4 sm:grid-cols-2 xl:grid-cols-4">
        <div>
          <label htmlFor="job-status-filter" className="mb-2 block text-sm font-medium text-slate-200">Status</label>
          <select id="job-status-filter" value={status ?? ''} onChange={(event) => updateQuery({ status: event.target.value || undefined })} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20"><option value="">All statuses</option>{JOB_STATUSES.map((value) => <option key={value} value={value}>{value}</option>)}</select>
        </div>
        <form onSubmit={applyContainerFilter}>
          <label htmlFor="job-container-filter" className="mb-2 block text-sm font-medium text-slate-200">Container ID</label>
          <div className="flex gap-2"><input id="job-container-filter" type="text" maxLength={64} value={containerDraft} onChange={(event) => setContainerDraft(event.target.value)} className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" /><button type="submit" className="rounded-lg bg-cyan-300 px-3 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-200 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-200">Apply</button></div>
        </form>
        <div>
          <label htmlFor="job-release-from" className="mb-2 block text-sm font-medium text-slate-200">Release from</label>
          <input id="job-release-from" type="datetime-local" value={localDateTimeInput(searchParams.get('release_from'))} onChange={(event) => updateLocalDateFilter('release_from', event.target.value)} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
        </div>
        <div>
          <label htmlFor="job-release-to" className="mb-2 block text-sm font-medium text-slate-200">Release to</label>
          <input id="job-release-to" type="datetime-local" value={localDateTimeInput(searchParams.get('release_to'))} onChange={(event) => updateLocalDateFilter('release_to', event.target.value)} className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-300 focus:outline-none focus:ring-2 focus:ring-cyan-300/20" />
        </div>
      </div>

      {!loading && error && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading jobs…</p>}
      {!loading && !error && data && data.items.length === 0 && <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-5 py-10 text-center"><h2 className="font-semibold text-white">{data.total === 0 ? 'No jobs found' : 'No jobs on this page'}</h2><p className="mt-2 text-sm text-slate-400">{data.total === 0 ? 'No job records match the selected filters.' : 'Try another page or adjust the filters.'}</p>{data.total > 0 && <PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} />}</div>}

      {!loading && !error && data && data.items.length > 0 && <>
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950/60"><div role="region" aria-label="Scrollable data table. Use horizontal scrolling to view all columns." tabIndex={0} className="overflow-x-auto focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"><table className="w-full min-w-[64rem] text-left text-sm"><caption className="sr-only">Jobs matching the selected filters</caption><thead className="border-b border-slate-800 bg-slate-950 text-xs uppercase tracking-wider text-slate-400"><tr><th scope="col" className="px-4 py-3">Job ID</th><th scope="col" className="px-4 py-3">Container</th><th scope="col" className="px-4 py-3">Status</th><th scope="col" className="px-4 py-3">Origin</th><th scope="col" className="px-4 py-3">Destination</th><th scope="col" className="px-4 py-3">Release</th><th scope="col" className="px-4 py-3">Deadline</th></tr></thead><tbody className="divide-y divide-slate-800">{data.items.map((job) => <tr key={job.id} className="text-slate-200 hover:bg-slate-900/70"><td className="whitespace-nowrap px-4 py-4 font-medium text-cyan-200"><Link to={`/jobs/${job.id}`} state={{ returnTo: `${location.pathname}${location.search}` }} className="rounded-sm hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{job.id}</Link></td><td className="whitespace-nowrap px-4 py-4"><Link to={`/containers/${encodeURIComponent(job.container_id)}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{job.container_id}</Link></td><td className="whitespace-nowrap px-4 py-4">{job.status}</td><td className="whitespace-nowrap px-4 py-4">{job.origin}</td><td className="whitespace-nowrap px-4 py-4">{job.destination}</td><td className="whitespace-nowrap px-4 py-4"><JobTimestamp value={job.release_at} /></td><td className="whitespace-nowrap px-4 py-4"><JobTimestamp value={job.deadline_at} /></td></tr>)}</tbody></table></div></div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-slate-400" aria-live="polite">{data.total} {data.total === 1 ? 'job' : 'jobs'} · Page {data.page}</p><PageControls page={page} canGoBack={canGoBack} canGoForward={canGoForward} onPage={goToPage} /></div>
      </>}
    </section>
  )
}

function PageControls({ page, canGoBack, canGoForward, onPage }: { page: number; canGoBack: boolean; canGoForward: boolean; onPage: (page: number) => void }) {
  return <nav aria-label="Job list pages" className="mt-4 flex items-center justify-center gap-2 sm:mt-0"><button type="button" onClick={() => onPage(page - 1)} disabled={!canGoBack} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Previous</button><span className="px-2 text-sm text-slate-400">Page {page}</span><button type="button" onClick={() => onPage(page + 1)} disabled={!canGoForward} className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-900 focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300 disabled:cursor-not-allowed disabled:opacity-40">Next</button></nav>
}
