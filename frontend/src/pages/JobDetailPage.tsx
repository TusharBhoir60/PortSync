import { AcademicPlans, academicExecution } from '../components/AcademicExecution'
import { useCallback, type ReactNode } from 'react'
import { JobActions, JobRequirements } from '../components/records/MovementActions'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { getJob } from '../api/services/jobs'
import { useApiQuery } from '../hooks/useApiQuery'
import { formatLocalDateTime } from '../utils/dateTime'
import type { OperationalJob } from '../types/api'

interface JobRouteState {
  returnTo?: unknown
}

function jobListReturnPath(state: unknown): string {
  const returnTo = (state as JobRouteState | null)?.returnTo
  return typeof returnTo === 'string' && /^\/jobs(?:\?.*)?$/.test(returnTo) ? returnTo : '/jobs'
}

function requestError(error: Error): string {
  if (error instanceof ApiError && error.status === 0) return 'Could not reach the PortSync API. Check your connection and retry.'
  return error.message || 'Job details could not be loaded.'
}

function JobTimestamp({ label, value }: { label: string; value: string | null }) {
  const formatted = formatLocalDateTime(value)
  return <DetailField label={label}>{value === null || formatted === 'Invalid date/time' ? formatted : <time dateTime={value} title="Displayed in your local time">{formatted}</time>}</DetailField>
}

export function JobDetailPage() {
  const { jobId = '' } = useParams()
  const location = useLocation()
  const id = Number(jobId)
  const loadJob = useCallback((signal: AbortSignal) => getJob(id, { signal }), [id])
  const { data: job, loading, error, refetch } = useApiQuery(loadJob)
  const returnTo = jobListReturnPath(location.state)

  return (
    <section className="space-y-6" aria-labelledby="job-detail-heading">
      {job?.id === id && !error && <fieldset disabled={loading} className="min-w-0">
        <JobActions key={job.id} record={job} refresh={refetch} />
      </fieldset>}
      {academicExecution && job?.id === id && !error && <AcademicPlans key={id} jobId={id} refresh={refetch} />}
      <Link to={returnTo} className="inline-flex rounded-sm text-sm font-medium text-cyan-200 hover:text-cyan-100 hover:underline focus:outline-2 focus:outline-offset-4 focus:outline-cyan-300">← Back to jobs</Link>
      {loading && <p role="status" className="rounded-lg border border-slate-800 bg-slate-950/60 px-4 py-5 text-sm text-slate-300">Loading job details…</p>}
      {!loading && error instanceof ApiError && error.status === 404 && <div role="alert" className="rounded-xl border border-slate-800 bg-slate-950/60 p-6"><p className="text-sm font-semibold uppercase tracking-[0.18em] text-amber-300">Job not found</p><h1 id="job-detail-heading" className="mt-2 text-2xl font-semibold text-white">No job record for ID {jobId}</h1><p className="mt-2 text-sm text-slate-400">The record may have been removed or the address may be incorrect.</p></div>}
      {!loading && error instanceof ApiError && error.status === 403 && <div role="alert" className="rounded-xl border border-rose-400/30 bg-rose-400/5 p-6"><h1 id="job-detail-heading" className="text-2xl font-semibold text-white">Access denied</h1><p className="mt-2 text-sm text-rose-200">{error.message}</p></div>}
      {!loading && error && !(error instanceof ApiError && (error.status === 404 || error.status === 403)) && <div role="alert" className="flex flex-col gap-4 rounded-xl border border-rose-400/30 bg-rose-400/5 p-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-sm text-rose-200">{requestError(error)}</p><button type="button" onClick={refetch} className="self-start rounded-lg border border-rose-300/40 px-4 py-2 text-sm font-medium text-rose-100 hover:bg-rose-400/10 focus:outline-2 focus:outline-offset-2 focus:outline-rose-200">Retry</button></div>}
      {!loading && !error && job && <JobRecordView job={job} />}
      {job?.id === id && !error && <fieldset disabled={loading} className="min-w-0">
        <JobRequirements key={job.id} record={job} refresh={refetch} />
      </fieldset>}
    </section>
  )
}

function JobRecordView({ job }: { job: OperationalJob }) {
  return <article className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 sm:p-8"><p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-300">Operational job</p><h1 id="job-detail-heading" className="mt-2 text-3xl font-semibold tracking-tight text-white">Job {job.id}</h1><dl className="mt-8 grid gap-x-8 gap-y-6 border-t border-slate-800 pt-6 sm:grid-cols-2">
    <DetailField label="Job ID"><span className="font-mono">{job.id}</span></DetailField>
    <DetailField label="Status">{job.status}</DetailField>
    <DetailField label="Container"><Link to={`/containers/${encodeURIComponent(job.container_id)}`} className="rounded-sm text-cyan-200 hover:underline focus:outline-2 focus:outline-offset-2 focus:outline-cyan-300">{job.container_id}</Link></DetailField>
    <DetailField label="Origin">{job.origin}</DetailField>
    <DetailField label="Destination">{job.destination}</DetailField>
    <JobTimestamp label="Release at" value={job.release_at} />
    <JobTimestamp label="Deadline at" value={job.deadline_at} />
    <JobTimestamp label="Ready at" value={job.ready_at} />
    <JobTimestamp label="Completed at" value={job.completed_at} />
    <DetailField label="Record version"><span className="font-mono">{job.version}</span></DetailField>
  </dl><p className="mt-6 border-t border-slate-800 pt-5 text-sm text-slate-400">Resource assignment and plan details are not available through the current job API.</p></article>
}

function DetailField({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt><dd className="mt-2 text-sm text-slate-100">{children}</dd></div>
}
