import { academicExecution, AcademicPlans } from '../components/AcademicExecution'
import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { ApiError } from '../api/client'
import { listJobs } from '../api/services/jobs'
import { listResources } from '../api/services/resources'
import { listVisits } from '../api/services/visits'
import { listEvents } from '../api/services/events'
import { KpiCard, type KpiCardProps } from '../components/KpiCard'
import { TerminalMap } from '../components/terminal/TerminalMap'
import { useApiQuery } from '../hooks/useApiQuery'
import { useResourceStateStream } from '../hooks/useResourceStateStream'
import { formatLocalDateTime } from '../utils/dateTime'
import type { ApiQueryState } from '../hooks/useApiQuery'
import type { JobStatus, OperationalEvent, OperationalJob, Page, PortResource, ResourceStatus, VesselVisit, VisitStatus } from '../types/api'

const RESOURCE_PAGE_SIZE = 100
const METRIC_PAGE_SIZE = 100
const ACTIVITY_PAGE_SIZE = 5
const RESOURCE_PREVIEW_LIMIT = 8
// The backend permits cancellation from these nonterminal visit states; COMPLETED and CANCELLED are terminal.
const ACTIVE_VISIT_STATUSES: readonly VisitStatus[] = ['APPROACHING', 'WAITING', 'DOCKED', 'OPERATING']

function requestError(error: Error, section: string): string {
  if (error instanceof ApiError && error.status === 0) {
    return `Could not reach the PortSync API while loading ${section}. Check the connection and retry.`
  }
  return error.message || `${section} could not be loaded.`
}

function ErrorState({ error, section, onRetry }: { error: Error; section: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-xl border border-rose-400/25 bg-rose-400/[0.04] p-4 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-rose-100">{requestError(error, section)}</p>
      <button
        type="button"
        onClick={onRetry}
        className="self-start rounded-lg border border-rose-300/40 px-3 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200 sm:self-auto"
      >
        Retry
      </button>
    </div>
  )
}

function LoadingState({ children }: { children: string }) {
  return <p role="status" className="rounded-md border border-port-border bg-port-secondary px-4 py-5 text-sm text-port-text-secondary">{children}</p>
}

function SectionHeading({ eyebrow, title, detail, id }: { eyebrow: string; title: string; detail?: string; id: string }) {
  return (
    <div className="mb-5 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <p className="text-[0.68rem] font-semibold uppercase tracking-[0.2em] text-port-teal">{eyebrow}</p>
        <h2 id={id} className="mt-1 text-lg font-semibold tracking-tight text-white">{title}</h2>
      </div>
      {detail && <p className="text-xs text-slate-500">{detail}</p>}
    </div>
  )
}

type StatusTone = 'success' | 'info' | 'attention' | 'critical' | 'neutral'

function StatusBadge({ status, tone }: { status: string; tone: StatusTone }) {
  const toneClass: Record<StatusTone, string> = {
    success: 'border-port-success/30 bg-port-success/10 text-port-success',
    info: 'border-port-cyan/30 bg-port-cyan/10 text-port-cyan',
    attention: 'border-port-warning/30 bg-port-warning/10 text-port-warning',
    critical: 'border-port-critical/30 bg-port-critical/10 text-port-critical',
    neutral: 'border-port-border bg-port-elevated text-port-text-secondary',
  }

  return <span className={`inline-flex w-fit shrink-0 rounded-full border px-2.5 py-1 text-[0.65rem] font-semibold uppercase tracking-wide ${toneClass[tone]}`}>{status}</span>
}

function resourceStatusTone(status: ResourceStatus): StatusTone {
  switch (status) {
    case 'AVAILABLE':
    case 'OPERATING': return 'success'
    case 'RESERVED':
    case 'OCCUPIED': return 'info'
    case 'MAINTENANCE': return 'attention'
    case 'FAULT':
    case 'OFFLINE': return 'critical'
    case 'RELEASED': return 'neutral'
  }
}

function visitStatusTone(status: VisitStatus): StatusTone {
  if (status === 'CANCELLED') return 'critical'
  if (status === 'COMPLETED') return 'neutral'
  return 'info'
}

function jobStatusTone(status: JobStatus): StatusTone {
  switch (status) {
    case 'PENDING':
    case 'HELD': return 'attention'
    case 'PLANNED': return 'info'
    case 'ACTIVE':
    case 'COMPLETED': return 'success'
    case 'CANCELLED': return 'neutral'
  }
}

function eventEntityLabel(event: OperationalEvent): string {
  return `${event.entity_type} ${event.entity_id}`
}

function ResourceCount(resources: PortResource[], statuses: ResourceStatus[]): number {
  return resources.filter((resource) => statuses.includes(resource.status)).length
}

function isCompletePage<T>(page: Page<T> | null): boolean {
  return page !== null
    && page.page === 1
    && page.items.length === page.total
    && page.items.length <= page.page_size
}

function kpiFromPage<T>(
  query: ApiQueryState<Page<T>>,
  label: string,
  detail: string,
  count: (items: T[]) => number,
): KpiCardProps {
  if (query.loading) return { label, value: null, detail: 'Loading API records…', state: 'loading' }
  if (query.error) return { label, value: null, detail: 'Source request failed. Retry in the related panel.', state: 'error' }
  const page = query.data
  if (!page || !isCompletePage(page)) {
    const received = page?.items.length ?? 0
    const total = page?.total
    const paginationDetail = total === undefined
      ? 'Complete API data is unavailable.'
      : `Partial page (${received} of ${total} records); total unavailable.`
    return { label, value: null, detail: paginationDetail, state: 'incomplete' }
  }
  return { label, value: count(page.items), detail, state: 'ready' }
}

function OperationsKpis({
  resources,
  visits,
  jobs,
}: {
  resources: ApiQueryState<Page<PortResource>>
  visits: ApiQueryState<Page<VesselVisit>>
  jobs: ApiQueryState<Page<OperationalJob>>
}) {
  const metrics = [
    kpiFromPage(resources, 'Available cranes', 'CRANE resources with AVAILABLE status.', (items) => items.filter((item) => item.type === 'CRANE' && item.status === 'AVAILABLE').length),
    kpiFromPage(resources, 'Operating trucks', 'TRUCK resources with OPERATING status.', (items) => items.filter((item) => item.type === 'TRUCK' && item.status === 'OPERATING').length),
    kpiFromPage(resources, 'Equipment faults', 'Resources with FAULT status only.', (items) => items.filter((item) => item.status === 'FAULT').length),
    kpiFromPage(visits, 'Active vessel visits', 'APPROACHING, WAITING, DOCKED, or OPERATING visits.', (items) => items.filter((item) => ACTIVE_VISIT_STATUSES.includes(item.status)).length),
    kpiFromPage(jobs, 'Pending jobs', 'Jobs with PENDING status only.', (items) => items.filter((item) => item.status === 'PENDING').length),
  ]

  return (
    <section aria-labelledby="operations-kpis-heading" className="space-y-3">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[0.68rem] font-semibold uppercase tracking-[0.2em] text-port-teal">Operational metrics</p>
          <h2 id="operations-kpis-heading" className="mt-1 text-lg font-semibold tracking-tight text-white">Current counts</h2>
        </div>
        <p className="text-xs text-port-muted">Calculated from complete API record pages.</p>
      </div>
      <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">
        {metrics.map((metric) => <KpiCard key={metric.label} {...metric} />)}
      </div>
    </section>
  )
}

function StatusMetric({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="min-w-0 border-l border-port-border pl-4 first:border-0 first:pl-0">
      <dt className="text-xs font-medium text-port-text-secondary">{label}</dt>
      <dd className="mt-2 font-mono text-2xl font-semibold tabular-nums text-white">{value ?? '—'}</dd>
    </div>
  )
}

function ResourceStatusSection({
  data,
  loading,
  error,
  onRetry,
}: {
  data: Page<PortResource> | null
  loading: boolean
  error: Error | null
  onRetry: () => void
}) {
  const complete = isCompletePage(data)
  const available = complete && data ? ResourceCount(data.items, ['AVAILABLE']) : null
  const operating = complete && data ? ResourceCount(data.items, ['OPERATING']) : null
  const attention = complete && data ? ResourceCount(data.items, ['FAULT', 'OFFLINE', 'MAINTENANCE']) : null
  const visibleResources = data?.items.slice(0, RESOURCE_PREVIEW_LIMIT) ?? []

  return (
    <section aria-labelledby="resource-status-heading" className="min-w-0 rounded-md border border-port-border bg-port-panel p-5 sm:p-6">
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-[0.68rem] font-semibold uppercase tracking-[0.2em] text-port-teal">Equipment</p>
          <h2 id="resource-status-heading" className="mt-1 text-lg font-semibold text-white">Resource status</h2>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-port-text-secondary">API-recorded resource states and readings. These are not real-time device telemetry.</p>
        </div>
        {data && <span className="inline-flex w-fit items-center rounded-full border border-port-border bg-port-elevated px-3 py-1 text-[0.65rem] font-semibold uppercase tracking-[0.16em] text-port-text-secondary">{data.total} total records</span>}
      </div>

      {loading && <LoadingState>Loading port resource status…</LoadingState>}
      {!loading && error && <ErrorState error={error} section="resource status" onRetry={onRetry} />}
      {!loading && !error && data && (
        <>
          <dl className="grid gap-x-6 gap-y-4 border-b border-port-border pb-5 sm:grid-cols-2 xl:grid-cols-4">
            <StatusMetric label="Available" value={available} />
            <StatusMetric label="Operating" value={operating} />
            <StatusMetric label="Fault / offline / maintenance" value={attention} />
            <StatusMetric label="Records in loaded page" value={data.items.length} />
          </dl>
          {!complete && <p className="mt-3 text-xs text-port-warning">Status totals are unavailable because page 1 is incomplete ({data.items.length} of {data.total} total records). The resource API orders records by ID.</p>}
          {data.total === 0 && <p className="mt-4 rounded-md border border-port-border bg-port-secondary px-4 py-5 text-sm text-port-text-secondary">No resource records are available.</p>}
          {data.total > 0 && visibleResources.length === 0 && <p role="status" className="mt-4 rounded-md border border-port-warning/30 bg-port-warning/5 px-4 py-5 text-sm text-port-warning">No resource rows were returned on page 1, although the API reports {data.total} records.</p>}
          {visibleResources.length > 0 && (
            <>
              <ul className="mt-4 divide-y divide-port-border" aria-label="Resource records">
                {visibleResources.map((resource) => (
                  <li key={resource.id} className="grid min-w-0 gap-3 py-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                    <div className="min-w-0">
                      <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
                        <span className="break-all font-mono text-sm font-semibold text-port-primary">{resource.id}</span>
                        <span className="text-xs uppercase tracking-wide text-port-muted">{resource.type.replaceAll('_', ' ')}</span>
                      </div>
                      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-port-text-secondary">
                        <span>Health: {resource.health_pct === null ? 'Not recorded' : `${resource.health_pct}%`}</span>
                        <span>Fuel: {resource.fuel_pct === null ? 'Not recorded' : `${resource.fuel_pct}%`}</span>
                      </div>
                    </div>
                    <StatusBadge status={resource.status} tone={resourceStatusTone(resource.status)} />
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-port-muted">Showing {visibleResources.length} of {data.items.length} loaded records from page 1; records are ordered by resource ID.</p>
            </>
          )}
        </>
      )}
    </section>
  )
}

function Timestamp({ value }: { value: string | null }) {
  const formatted = formatLocalDateTime(value)
  if (value === null || formatted === 'Invalid date/time') return <span>{formatted}</span>
  return <time dateTime={value} title="Displayed in your local time">{formatted}</time>
}

function VesselActivity({
  data,
  loading,
  error,
  onRetry,
}: {
  data: Awaited<ReturnType<typeof listVisits>> | null
  loading: boolean
  error: Error | null
  onRetry: () => void
}) {
  const visibleVisits = data?.items.slice(0, ACTIVITY_PAGE_SIZE) ?? []
  return (
    <section aria-labelledby="vessel-activity-heading" className="min-w-0 rounded-md border border-port-border bg-port-panel p-5 sm:p-6">
      <SectionHeading id="vessel-activity-heading" eyebrow="Marine traffic" title="Vessel visits" detail={data ? `${data.total} total visits` : undefined} />
      {loading && <LoadingState>Loading vessel activity…</LoadingState>}
      {!loading && error && <ErrorState error={error} section="vessel activity" onRetry={onRetry} />}
      {!loading && !error && data && data.total === 0 && (
        <p className="rounded-md border border-port-border bg-port-secondary px-4 py-6 text-sm text-port-text-secondary">No vessel visit records are available.</p>
      )}
      {!loading && !error && data && data.total > 0 && data.items.length === 0 && (
        <p role="status" className="rounded-md border border-port-warning/30 bg-port-warning/5 px-4 py-5 text-sm text-port-warning">No visit rows were returned on page 1, although the API reports {data.total} total visits.</p>
      )}
      {!loading && !error && data && visibleVisits.length > 0 && (
        <>
          <ul className="divide-y divide-port-border" aria-label="Vessel visit records">
            {visibleVisits.map((visit) => (
              <li key={visit.id} className="grid gap-2 py-4 first:pt-0 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                <div className="min-w-0">
                  <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
                    <Link to={`/visits/${visit.id}`} className="font-mono text-sm font-semibold text-port-teal hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-port-cyan">Visit {visit.id}</Link>
                    <span className="text-xs text-port-text-secondary">Vessel ID {visit.vessel_id}</span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-port-text-secondary">
                    <span>ETA <Timestamp value={visit.eta} /></span>
                    {visit.ata !== null && <span>ATA <Timestamp value={visit.ata} /></span>}
                    {visit.departed_at !== null && <span>Departed <Timestamp value={visit.departed_at} /></span>}
                  </div>
                </div>
                <StatusBadge status={visit.status} tone={visitStatusTone(visit.status)} />
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-port-muted">Showing {visibleVisits.length} of {data.total} visits; backend order is ETA ascending.</p>
        </>
      )}
    </section>
  )
}

function JobActivity({
  data,
  loading,
  error,
  onRetry,
}: {
  data: Awaited<ReturnType<typeof listJobs>> | null
  loading: boolean
  error: Error | null
  onRetry: () => void
}) {
  const visibleJobs = data?.items.slice(0, ACTIVITY_PAGE_SIZE) ?? []
  return (
    <section aria-labelledby="job-activity-heading" className="min-w-0 rounded-md border border-port-border bg-port-panel p-5 sm:p-6">
      <SectionHeading id="job-activity-heading" eyebrow="Container movement" title="Job activity" detail={data ? `${data.total} total jobs` : undefined} />
      {loading && <LoadingState>Loading job activity…</LoadingState>}
      {!loading && error && <ErrorState error={error} section="job activity" onRetry={onRetry} />}
      {!loading && !error && data && data.total === 0 && (
        <p className="rounded-md border border-port-border bg-port-secondary px-4 py-6 text-sm text-port-text-secondary">No job records are available.</p>
      )}
      {!loading && !error && data && data.total > 0 && data.items.length === 0 && (
        <p role="status" className="rounded-md border border-port-warning/30 bg-port-warning/5 px-4 py-5 text-sm text-port-warning">No job rows were returned on page 1, although the API reports {data.total} total jobs.</p>
      )}
      {!loading && !error && data && visibleJobs.length > 0 && (
        <>
          <ul className="divide-y divide-port-border" aria-label="Job records">
            {visibleJobs.map((job) => (
              <li key={job.id} className="grid gap-2 py-4 first:pt-0 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                <div className="min-w-0">
                  <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
                    <Link to={`/jobs/${job.id}`} className="font-mono text-sm font-semibold text-port-teal hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-port-cyan">Job {job.id}</Link>
                    <span className="min-w-0 break-all text-xs text-port-text-secondary">Container {job.container_id}</span>
                  </div>
                  <p className="mt-1 break-words text-xs text-port-text-secondary">{job.origin} → {job.destination}</p>
                  <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-port-muted">
                    <span>Release <Timestamp value={job.release_at} /></span>
                    <span>Deadline <Timestamp value={job.deadline_at} /></span>
                    {job.ready_at !== null && <span>Ready <Timestamp value={job.ready_at} /></span>}
                    {job.completed_at !== null && <span>Completed <Timestamp value={job.completed_at} /></span>}
                  </div>
                </div>
                <StatusBadge status={job.status} tone={jobStatusTone(job.status)} />
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-port-muted">Showing {visibleJobs.length} of {data.total} jobs; backend order is release time ascending.</p>
        </>
      )}
    </section>
  )
}

function RecentEvents({
  data,
  loading,
  error,
  onRetry,
}: {
  data: Page<OperationalEvent> | null
  loading: boolean
  error: Error | null
  onRetry: () => void
}) {
  const visibleEvents = data?.items?.slice(0, ACTIVITY_PAGE_SIZE) ?? []

  return (
    <section aria-labelledby="recent-events-heading" className="min-w-0 rounded-md border border-port-border bg-port-panel p-5 sm:p-6">
      <SectionHeading id="recent-events-heading" eyebrow="Audit history" title="Recent events" detail={data ? `${data.total} total events` : undefined} />
      <p className="-mt-2 mb-4 text-xs leading-5 text-port-muted">Historical API events ordered newest first. This log does not represent currently active alerts.</p>
      {loading && <LoadingState>Loading recent events…</LoadingState>}
      {!loading && error && <ErrorState error={error} section="event history" onRetry={onRetry} />}
      {!loading && !error && data && data.total === 0 && (
        <p className="rounded-md border border-port-border bg-port-secondary px-4 py-6 text-sm text-port-text-secondary">No events have been recorded.</p>
      )}
      {!loading && !error && data && data.total > 0 && data.items.length === 0 && (
        <p role="status" className="rounded-md border border-port-warning/30 bg-port-warning/5 px-4 py-5 text-sm text-port-warning">No event rows were returned on page 1, although the API reports {data.total} total events.</p>
      )}
      {!loading && !error && data && visibleEvents.length > 0 && (
        <>
          <ul className="divide-y divide-port-border" aria-label="Historical event records">
            {visibleEvents.map((event) => (
              <li key={event.id} className="grid min-w-0 gap-2 py-3 first:pt-0 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                <div className="min-w-0">
                  <p className="break-words font-mono text-xs font-semibold tracking-wide text-port-primary">{event.type}</p>
                  <p className="mt-1 break-all text-xs text-port-text-secondary">{eventEntityLabel(event)}</p>
                </div>
                <time className="text-xs text-port-muted sm:text-right" dateTime={event.occurred_at} title="Displayed in your local time">
                  {formatLocalDateTime(event.occurred_at)}
                </time>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-port-muted">Showing {visibleEvents.length} of {data.total} historical events, newest first.</p>
        </>
      )}
    </section>
  )
}

export function OperationsCenter() {
  const loadResources = useCallback((signal: AbortSignal) =>
    listResources({ page: 1, page_size: RESOURCE_PAGE_SIZE }, { signal }), [])
  const loadVisits = useCallback((signal: AbortSignal) =>
    listVisits({ page: 1, page_size: METRIC_PAGE_SIZE }, { signal }), [])
  const loadJobs = useCallback((signal: AbortSignal) =>
    listJobs({ page: 1, page_size: METRIC_PAGE_SIZE }, { signal }), [])
  const loadEvents = useCallback((signal: AbortSignal) =>
    listEvents({ page: 1, page_size: ACTIVITY_PAGE_SIZE }, { signal }), [])

  const resources = useApiQuery(loadResources)
  const resourceStream = useResourceStateStream(resources)
  const visits = useApiQuery(loadVisits)
  const jobs = useApiQuery(loadJobs)
  const events = useApiQuery(loadEvents)

  return (
    <section className="space-y-8" aria-labelledby="operations-center-heading">
      <header className="border-b border-slate-800 pb-6">
        <p className="text-[0.68rem] font-semibold uppercase tracking-[0.24em] text-port-teal">PortSync / Operations</p>
        <h1 id="operations-center-heading" className="mt-3 text-2xl font-semibold tracking-[0.06em] text-white sm:text-3xl">PORT OPERATIONS CENTER</h1>
        <p className="mt-3 max-w-3xl text-sm leading-6 text-slate-300">A consolidated view of recorded port resources, vessel visits, and container jobs. Counts and activity below come from the PortSync API; they are not real-time device telemetry.</p>
      </header>

      <OperationsKpis resources={resources} visits={visits} jobs={jobs} />
      {academicExecution && <AcademicPlans />}

      <section aria-labelledby="terminal-layout-heading" className="min-w-0 space-y-3">
        <div>
          <p className="text-[0.68rem] font-semibold uppercase tracking-[0.2em] text-port-teal">Digital twin foundation</p>
          <h2 id="terminal-layout-heading" className="mt-1 text-lg font-semibold tracking-tight text-white">Terminal schematic</h2>
          <p className="mt-2 text-sm leading-6 text-port-text-secondary">{resourceStream.status === 'snapshot'
            ? 'Select a crane or truck to explore its synthetic academic record. Refresh the page to reload the stored fixture.'
            : 'Equipment state starts from the Resource API and may receive persisted resource-state updates over the authenticated event stream. Reading provenance is not provided; raw telemetry is not displayed. Schematic layout positions remain fixed, not georeferenced or live.'}</p>
        </div>
        <TerminalMap resourceSnapshot={resourceStream.snapshot} resourceConnectionStatus={resourceStream.status} />
      </section>

      <div className="grid min-w-0 gap-5 xl:grid-cols-2">
        <ResourceStatusSection data={resources.data} loading={resources.loading} error={resources.error} onRetry={resourceStream.snapshot.refetch} />
        <VesselActivity data={visits.data} loading={visits.loading} error={visits.error} onRetry={visits.refetch} />
        <JobActivity data={jobs.data} loading={jobs.loading} error={jobs.error} onRetry={jobs.refetch} />
        <RecentEvents data={events.data} loading={events.loading} error={events.error} onRetry={events.refetch} />
      </div>
    </section>
  )
}
