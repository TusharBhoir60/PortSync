import { useAuth } from '../auth/AuthContext'
import { localInput } from '../components/records/RecordAction'
import { academicExecution, ApproveProposal } from '../components/AcademicExecution'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, apiRequest, getValidationIssues } from '../api/client'
import { checkSchedulingEligibility, requestOptimizationProposal } from '../api/services/optimization'
import { listJobs } from '../api/services/jobs'
import type {
  OptimizationApiResponse,
  OptimizationRequest,
  OperationalJob,
  SchedulingEligibilityResponse,
} from '../types/api'

const PAGE_SIZE = 100
const MAX_SELECTED_JOBS = 32
const MAX_HORIZON_MS = 7 * 24 * 60 * 60 * 1000

function errorText(error: unknown, operation: 'jobs' | 'eligibility' | 'optimization'): string {
  if (!(error instanceof ApiError)) return 'PortSync could not be reached. Check the connection and retry manually.'
  if (error.status === 401) return 'Your session is no longer valid. Sign in again.'
  if (error.status === 403) return 'Your account is not authorized to use this optimization operation.'
  if (error.status === 422) {
    const issues = getValidationIssues(error)
    return issues.length ? `${error.message} ${issues.map((issue) => issue.message).join(' ')}` : error.message
  }
  if (error.status === 429) return 'Another optimization is running in this backend process. Wait, then retry manually.'
  if (error.status === 503) return 'Authoritative scheduling data is unavailable. No proposal was produced; retry manually after service recovery.'
  if (error.status >= 500) return 'The request could not be completed. No unvalidated proposal is shown.'
  return operation === 'jobs' ? error.message : error.message
}

function localTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Local time zone'
}

function asIso(value: string): string | null {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

function formatUtc(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : `${date.toISOString().replace('T', ' ').replace('.000Z', 'Z')}`
}

function toRequest(
  jobIds: number[], startsAt: string, endsAt: string,
  configuration: { seconds: string; maxJobs: string; seed: string; workers: string },
): { request: OptimizationRequest | null; error: string | null } {
  if (jobIds.length < 1) return { request: null, error: 'Select at least one eligible job.' }
  if (jobIds.length > MAX_SELECTED_JOBS) return { request: null, error: 'Select no more than 32 jobs.' }
  const start = asIso(startsAt)
  const end = asIso(endsAt)
  if (!start || !end) return { request: null, error: 'Enter both planning horizon times.' }
  const startMs = Date.parse(start)
  const endMs = Date.parse(end)
  if (endMs <= startMs) return { request: null, error: 'The horizon end must be later than its start.' }
  if (endMs - startMs > MAX_HORIZON_MS) return { request: null, error: 'The planning horizon cannot exceed seven days.' }
  const maxTime = Number(configuration.seconds)
  const maxJobs = Number(configuration.maxJobs)
  const randomSeed = Number(configuration.seed)
  const workers = Number(configuration.workers)
  if (!Number.isFinite(maxTime) || maxTime <= 0 || maxTime > 5) return { request: null, error: 'Solver time budget must be greater than 0 and no more than 5 seconds.' }
  if (!Number.isInteger(maxJobs) || maxJobs < 1 || maxJobs > 32 || maxJobs < jobIds.length) return { request: null, error: 'Maximum jobs must be between the selected job count and 32.' }
  if (!Number.isInteger(randomSeed) || randomSeed < 0 || randomSeed > 2_147_483_647) return { request: null, error: 'Random seed must be an integer from 0 to 2,147,483,647.' }
  if (!Number.isInteger(workers) || workers < 1 || workers > 8) return { request: null, error: 'Search workers must be an integer from 1 to 8.' }
  return {
    error: null,
    request: {
      schema_version: '1.1',
      job_ids: jobIds,
      horizon: { starts_at: start, ends_at: end },
      solver_configuration: { max_time_seconds: maxTime, max_jobs: maxJobs, random_seed: randomSeed, num_search_workers: workers },
      objective_configuration: { primary: 'MINIMIZE_UNASSIGNED_JOBS', minimize_resource_idle_time: false },
    },
  }
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="min-w-0 rounded-lg border border-port-border bg-port-panel p-4 sm:p-5"><h3 className="mb-3 text-base font-semibold text-white">{title}</h3>{children}</section>
}

export function ProposalResult({ result }: { result: OptimizationApiResponse }) {
  const statusCopy: Record<OptimizationApiResponse['solver_status'], string> = {
    OPTIMAL: 'Solver status: OPTIMAL — optimal for the configured model objectives; not execution approval.',
    FEASIBLE: 'Solver status: FEASIBLE — a feasible incumbent was found; optimality was not proven.',
    INFEASIBLE: 'Solver status: INFEASIBLE — no solution was found for this model.',
    UNKNOWN: 'Solver status: UNKNOWN — the solver returned no solution. Termination reason is not provided.',
    NOT_RUN: 'Solver status: NOT_RUN — no eligible jobs were available; CP-SAT did not run.',
  }
  return (
    <div className="space-y-4" aria-label="Optimization proposal">
      <div className="sticky top-2 z-10 space-y-2 rounded-lg border-2 border-port-warning bg-port-panel p-4 shadow-lg">
        <p className="font-bold tracking-wide text-port-warning">PROPOSAL ONLY — NOT APPROVED FOR EXECUTION</p>
        <p className="text-sm font-semibold text-white">execution_feasibility: {result.execution_feasibility}</p>
      </div>
      <div role="status" aria-live="polite" className="rounded-lg border border-port-border bg-port-secondary p-4">
        <h3 className="font-semibold text-white">{result.outcome === 'NO_ELIGIBLE_JOBS' ? 'No eligible jobs' : statusCopy[result.solver_status]}</h3>
        <p className="mt-2 text-sm text-port-text-secondary">Independent validation: {result.validation.status === 'NOT_RUN' ? 'Not run' : result.validation.status}</p>
        <p className="mt-2 text-xs text-port-muted">Snapshot: {formatUtc(result.data_snapshot_at)} UTC · Source: {result.solver_metadata.input_provenance}</p>
      </div>

      {result.assignments.length > 0 && <Section title="Proposed assignments">
        <div className="overflow-x-auto" tabIndex={0} aria-label="Scrollable proposed assignments table">
          <table className="w-full min-w-[620px] text-left text-sm"><caption className="sr-only">Proposed job and resource intervals</caption><thead className="text-port-muted"><tr><th className="p-2">Job</th><th className="p-2">Resource</th><th className="p-2">Start (UTC)</th><th className="p-2">Finish (UTC)</th><th className="p-2">Duration profile</th></tr></thead><tbody>{result.assignments.map((item) => <tr key={`${item.job_id}-${item.resource_id}`} className="border-t border-port-border"><td className="p-2">{item.job_id}</td><td className="p-2">{item.resource_id}</td><td className="p-2">{formatUtc(item.starts_at)}</td><td className="p-2">{formatUtc(item.ends_at)}</td><td className="p-2">{item.duration_profile_id} · v{item.duration_profile_version} · {item.duration_provenance}</td></tr>)}</tbody></table>
        </div>
      </Section>}

      {result.unassigned_jobs.length > 0 && <Section title="Unassigned jobs"><ul className="space-y-2">{result.unassigned_jobs.map((item) => <li key={item.job_id} className="text-sm"><span className="font-semibold text-white">Job {item.job_id}:</span> <span className="text-port-text-secondary">{item.reason}</span></li>)}</ul></Section>}
      {result.excluded_jobs.length > 0 && <Section title="Excluded jobs"><ul className="space-y-3">{result.excluded_jobs.map((item) => <li key={item.job_id} className="border-b border-port-border pb-2 text-sm last:border-0"><p className="font-semibold text-white">Job {item.job_id} · {item.validation_status}</p><ul className="ml-5 list-disc text-port-text-secondary">{item.reasons.map((reason, index) => <li key={`${item.job_id}-${index}`}>{reason}</li>)}</ul></li>)}</ul></Section>}

      <Section title="Objective metrics">
        <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries({ eligible: result.objective_metrics.eligible_job_count, assigned: result.objective_metrics.assigned_count, unassigned: result.objective_metrics.unassigned_count, 'total tardiness seconds': result.objective_metrics.total_tardiness_seconds, 'objective value': result.objective_value, 'objective bound': result.objective_metrics.objective_bound, 'primary objective bound': result.objective_metrics.primary_objective_bound }).map(([label, value]) => <div key={label} className="rounded border border-port-border p-3"><dt className="text-port-muted">{label}</dt><dd className="mt-1 font-semibold text-white">{value ?? 'Unavailable'}</dd></div>)}
        </dl>
        <p className="mt-3 text-sm text-port-text-secondary">Lexicographic optimality established: {result.lexicographic_optimality_established ? 'Yes' : 'No'}</p>
      </Section>

      <Section title="Objective stages"><ul className="space-y-3">{result.objective_stages.length ? result.objective_stages.map((stage, index) => <li key={`${stage.stage}-${index}`} className="rounded border border-port-border p-3 text-sm"><p className="font-semibold text-white">{stage.stage} · {stage.solver_status ?? (stage.skipped_reason ? 'SKIPPED' : 'Not reported')}</p><p className="mt-1 text-port-text-secondary">Requested: {stage.requested ? 'Yes' : 'No'} · Value: {stage.objective_value ?? 'Unavailable'} · Bound: {stage.best_bound ?? 'Unavailable'} · Elapsed: {stage.elapsed_ms === null ? 'Unavailable' : `${stage.elapsed_ms} ms`}</p>{stage.skipped_reason && <p className="mt-1 text-port-warning">Skipped: {stage.skipped_reason}</p>}</li>) : <li className="text-sm text-port-text-secondary">No solver stages were run.</li>}</ul></Section>

      <Section title="Timing and input"><dl className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2"><dt className="text-port-muted">Planning horizon (UTC)</dt><dd>{formatUtc(result.horizon.starts_at)} – {formatUtc(result.horizon.ends_at)}</dd><dt className="text-port-muted">Effective solver configuration</dt><dd>{result.solver_configuration.max_time_seconds}s · max {result.solver_configuration.max_jobs} jobs · seed {result.solver_configuration.random_seed} · {result.solver_configuration.num_search_workers} worker(s)</dd><dt className="text-port-muted">Solver elapsed</dt><dd>{result.solver_metadata.elapsed_ms} ms</dd><dt className="text-port-muted">CP-SAT search elapsed</dt><dd>{result.solver_metadata.solver_elapsed_ms} ms</dd><dt className="text-port-muted">Request handler elapsed</dt><dd>{result.solver_metadata.request_elapsed_ms} ms</dd><dt className="text-port-muted">Configured solver budget</dt><dd>{result.solver_metadata.configured_limit_ms} ms</dd><dt className="text-port-muted">OR-Tools version</dt><dd>{result.solver_metadata.ortools_version}</dd></dl></Section>
      {result.validation.findings.length > 0 && <Section title="Independent validation findings"><ul className="space-y-2">{result.validation.findings.map((finding, index) => <li key={`${finding.code}-${index}`} className="text-sm"><span className="font-semibold text-white">{finding.code}</span> · {finding.message}{finding.job_id !== null ? ` · Job ${finding.job_id}` : ''}{finding.resource_id ? ` · Resource ${finding.resource_id}` : ''}</li>)}</ul></Section>}
      {result.unresolved_constraints.length > 0 && <Section title="Unresolved constraints"><ul className="ml-5 list-disc space-y-1 text-sm text-port-text-secondary">{result.unresolved_constraints.map((constraint, index) => <li key={`${index}-${constraint}`}>{constraint}</li>)}</ul></Section>}
    </div>
  )
}

export function OptimizationWorkspace() {
  const evaluator = useAuth().hasRole('DEMO_VIEWER')
  const [jobs, setJobs] = useState<OperationalJob[]>([])
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [jobsLoading, setJobsLoading] = useState(true)
  const [jobsError, setJobsError] = useState<string | null>(null)
  const [jobsRefresh, setJobsRefresh] = useState(0)
  const [candidateIds, setCandidateIds] = useState<number[]>([])
  const [proposalIds, setProposalIds] = useState<number[]>([])
  const [eligibility, setEligibility] = useState<SchedulingEligibilityResponse | null>(null)
  const [eligibilityLoading, setEligibilityLoading] = useState(false)
  const [eligibilityError, setEligibilityError] = useState<string | null>(null)
  const [optimizationError, setOptimizationError] = useState<string | null>(null)
  const [optimizationLoading, setOptimizationLoading] = useState(false)
  const [result, setResult] = useState<OptimizationApiResponse | null>(null)
  const [startsAt, setStartsAt] = useState('')
  const [endsAt, setEndsAt] = useState('')
  const [seconds, setSeconds] = useState('2')
  const [maxJobs, setMaxJobs] = useState('32')
  const [seed, setSeed] = useState('0')
  const [workers, setWorkers] = useState('1')
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setJobsLoading(true)
    setJobsError(null)
    void listJobs({ page, page_size: PAGE_SIZE }, { signal: controller.signal }).then((response) => {
      if (!active) return
      setJobs(response.items)
      setTotal(response.total)
    }).catch((error: unknown) => {
      if (!active || (error instanceof DOMException && error.name === 'AbortError')) return
      setJobsError(errorText(error, 'jobs'))
    }).finally(() => { if (active) setJobsLoading(false) })
    return () => { active = false; controller.abort() }
  }, [page, jobsRefresh])

  useEffect(() => {
    if (!evaluator) return
    const controller = new AbortController()
    void apiRequest<{ starts_at: string; ends_at: string }>('/operations/scheduling/demo-window', {
      signal: controller.signal,
    }).then(window => {
      if (controller.signal.aborted) return
      const start = Math.ceil(Date.parse(window.starts_at) / 60_000) * 60_000
      const end = Math.min(start + 3_600_000, Date.parse(window.ends_at))
      setStartsAt(value => value || localInput(new Date(start).toISOString()).slice(0, 16))
      setEndsAt(value => value || localInput(new Date(end).toISOString()).slice(0, 16))
    }).catch(() => {
      if (!controller.signal.aborted) setFormError('Could not load the demo planning window. Reload the page to retry.')
    })
    return () => controller.abort()
  }, [evaluator])

  const eligibleIds = useMemo(() => new Set(eligibility?.items.filter((item) => item.status === 'ELIGIBLE').map((item) => item.job_id) ?? []), [eligibility])
  const startIso = asIso(startsAt)
  const endIso = asIso(endsAt)
  const horizonReady = Boolean(startIso && endIso && Date.parse(endIso) > Date.parse(startIso) && Date.parse(endIso) - Date.parse(startIso) <= MAX_HORIZON_MS)
  const horizonError = !startsAt || !endsAt ? 'Enter both planning horizon times.' : !startIso || !endIso ? 'Enter valid planning horizon times.' : Date.parse(endIso) <= Date.parse(startIso) ? 'The horizon end must be later than its start.' : Date.parse(endIso) - Date.parse(startIso) > MAX_HORIZON_MS ? 'The planning horizon cannot exceed seven days.' : null

  function invalidateEligibility() {
    setEligibility(null)
    setProposalIds([])
    setEligibilityError(null)
    setOptimizationError(null)
    setResult(null)
  }

  function toggleCandidate(id: number, checked: boolean) {
    const next = checked ? [...candidateIds, id] : candidateIds.filter((candidate) => candidate !== id)
    if (next.length > MAX_SELECTED_JOBS) {
      setFormError('The API accepts at most 32 job IDs per request.')
      return
    }
    invalidateEligibility()
    setCandidateIds(next)
    setFormError(null)
  }

  function toggleProposalId(id: number, checked: boolean) {
    const next = checked ? [...proposalIds, id] : proposalIds.filter((candidate) => candidate !== id)
    if (next.length > MAX_SELECTED_JOBS) return
    setProposalIds(next)
    setResult(null)
    setOptimizationError(null)
  }

  async function runEligibility() {
    if (!candidateIds.length || !startIso || !endIso || !horizonReady) {
      setFormError('Select jobs and enter a valid horizon no longer than seven days.')
      return
    }
    setEligibilityLoading(true)
    invalidateEligibility()
    setFormError(null)
    try {
      const response = await checkSchedulingEligibility({ job_ids: candidateIds, starts_at: startIso, ends_at: endIso })
      setEligibility(response)
    } catch (error) {
      setEligibilityError(errorText(error, 'eligibility'))
    } finally {
      setEligibilityLoading(false)
    }
  }

  async function runOptimization() {
    const { request, error } = toRequest(proposalIds, startsAt, endsAt, { seconds, maxJobs, seed, workers })
    if (!request) { setFormError(error); return }
    if (proposalIds.some((id) => !eligibleIds.has(id))) { setFormError('Refresh eligibility before requesting a proposal.'); return }
    setOptimizationLoading(true)
    setOptimizationError(null)
    setResult(null)
    setFormError(null)
    try {
      const response = await requestOptimizationProposal(request)
      if (response.schema_version !== '1.1') throw new Error('Unsupported optimization response version.')
      setResult(response)
    } catch (error) {
      setOptimizationError(errorText(error, 'optimization'))
    } finally {
      setOptimizationLoading(false)
    }
  }

  const currentPageSelectedCount = candidateIds.length
  return (
    <main className="mx-auto w-full max-w-[1500px] min-w-0 space-y-5 px-4 py-5 sm:px-6 lg:px-8" aria-labelledby="optimization-title">
      <header><p className="text-xs font-semibold uppercase tracking-[0.18em] text-port-teal">Planning</p><h1 id="optimization-title" className="mt-1 text-2xl font-bold text-white">Optimization proposal</h1><p className="mt-2 max-w-3xl text-sm text-port-text-secondary">Request a read-only resource scheduling proposal from the backend. Eligibility and scheduling outcomes are supplied by authoritative APIs.</p></header>
      {formError && <p role="alert" className="rounded border border-port-warning bg-port-panel p-3 text-sm text-port-warning">{formError}</p>}

      <Section title="Select jobs">
        <p className="mb-3 text-sm text-port-text-secondary">Choose up to 32 persisted jobs for server-side eligibility review. Eligibility is not inferred from job fields.</p>
        {jobsLoading && <p role="status" className="py-4 text-sm text-port-text-secondary">Loading jobs…</p>}
        {jobsError && <div role="alert" className="rounded border border-port-critical p-3 text-sm"><p>{jobsError}</p><button className="mt-2 rounded border border-port-border px-3 py-2 focus-visible:outline-2" onClick={() => setJobsRefresh((value) => value + 1)}>Retry job list</button></div>}
        {!jobsLoading && !jobsError && total === 0 && <p className="py-4 text-sm text-port-text-secondary">No jobs are available in the backend.</p>}
        {!jobsLoading && jobs.length > 0 && <>
          <div className="overflow-x-auto" tabIndex={0} aria-label="Scrollable job selection table"><table className="w-full min-w-[620px] text-left text-sm"><caption className="sr-only">Choose jobs for eligibility review</caption><thead className="text-port-muted"><tr><th className="p-2">Select</th><th className="p-2">Job</th><th className="p-2">Container</th><th className="p-2">Status</th><th className="p-2">Deadline (UTC)</th></tr></thead><tbody>{jobs.map((job) => <tr key={job.id} className="border-t border-port-border"><td className="p-2"><input aria-label={`Select job ${job.id} for eligibility`} type="checkbox" checked={candidateIds.includes(job.id)} disabled={eligibilityLoading || optimizationLoading} onChange={(event) => toggleCandidate(job.id, event.target.checked)} className="size-5 accent-cyan-400 focus-visible:outline-2" /></td><td className="p-2 text-white">{job.id}</td><td className="p-2">{job.container_id}</td><td className="p-2">{job.status}</td><td className="p-2">{formatUtc(job.deadline_at)}</td></tr>)}</tbody></table></div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 text-sm"><p aria-live="polite">Selected for eligibility: {currentPageSelectedCount} / {MAX_SELECTED_JOBS} · Backend total: {total}</p><div className="flex gap-2"><button type="button" disabled={page <= 1 || jobsLoading || eligibilityLoading || optimizationLoading} onClick={() => setPage((value) => value - 1)} className="rounded border border-port-border px-3 py-2 disabled:opacity-50 focus-visible:outline-2">Previous</button><span className="self-center">Page {page} of {Math.max(1, Math.ceil(total / PAGE_SIZE))}</span><button type="button" disabled={page * PAGE_SIZE >= total || jobsLoading || eligibilityLoading || optimizationLoading} onClick={() => setPage((value) => value + 1)} className="rounded border border-port-border px-3 py-2 disabled:opacity-50 focus-visible:outline-2">Next</button></div></div>
        </>}
      </Section>

      <Section title="Planning horizon and eligibility">
        {evaluator && <p className="mb-2 text-sm text-port-text-secondary">The default dates replay the synthetic fixture’s original planning window.</p>}
        <p className="mb-3 text-sm text-port-text-secondary">Times are entered in your local zone ({localTimeZone()}) and submitted as explicit UTC timestamps.</p>
        <div className="grid min-w-0 gap-4 sm:grid-cols-2"><label className="min-w-0 text-sm">Starts at<input required type="datetime-local" value={startsAt} disabled={eligibilityLoading || optimizationLoading} onChange={(event) => { setStartsAt(event.target.value); invalidateEligibility() }} className="mt-1 block min-h-11 w-full min-w-0 rounded border border-port-border bg-port-secondary px-3 text-white focus-visible:outline-2 disabled:opacity-60" /></label><label className="min-w-0 text-sm">Ends at<input required type="datetime-local" value={endsAt} disabled={eligibilityLoading || optimizationLoading} onChange={(event) => { setEndsAt(event.target.value); invalidateEligibility() }} className="mt-1 block min-h-11 w-full min-w-0 rounded border border-port-border bg-port-secondary px-3 text-white focus-visible:outline-2 disabled:opacity-60" /></label></div>
        <p aria-live="polite" className={`mt-2 text-sm ${horizonError ? 'text-port-warning' : 'text-port-muted'}`}>{horizonError ?? 'Horizon is within the seven-day API limit.'}</p>
        <button type="button" onClick={() => void runEligibility()} disabled={eligibilityLoading || optimizationLoading || candidateIds.length === 0 || !horizonReady} className="mt-4 min-h-11 rounded bg-port-teal px-4 font-semibold text-port-bg disabled:opacity-50 focus-visible:outline-2">{eligibilityLoading ? 'Checking eligibility…' : 'Check eligibility'}</button>
        {eligibilityLoading && <p role="status" aria-live="polite" className="mt-3 text-sm">Checking selected jobs against current backend scheduling data…</p>}
        {eligibilityError && <div role="alert" className="mt-3 rounded border border-port-critical p-3 text-sm"><p>{eligibilityError}</p><button type="button" className="mt-2 rounded border border-port-border px-3 py-2 focus-visible:outline-2" onClick={() => void runEligibility()}>Retry eligibility check</button></div>}
        {eligibility && <div className="mt-4 space-y-3"><p className="text-xs text-port-muted">Eligibility snapshot: {formatUtc(eligibility.data_snapshot_at)} UTC. This is separate from the optimization snapshot.</p>{eligibility.items.map((item) => {
          const job = jobs.find((record) => record.id === item.job_id)
          return <div key={item.job_id} className="flex flex-col gap-3 rounded border border-port-border p-3 sm:flex-row sm:items-start"><div className="flex min-w-0 items-start gap-3">{item.status === 'ELIGIBLE' && <input aria-label={`Include eligible job ${item.job_id} in proposal`} type="checkbox" checked={proposalIds.includes(item.job_id)} onChange={(event) => toggleProposalId(item.job_id, event.target.checked)} className="mt-1 size-5 accent-cyan-400 focus-visible:outline-2" />}<div><p className="font-semibold text-white">Job {item.job_id}{job ? ` · ${job.container_id}` : ''} — {item.status}</p>{item.reasons.length > 0 && <ul className="ml-5 mt-1 list-disc text-sm text-port-text-secondary">{item.reasons.map((reason, index) => <li key={`${item.job_id}-${index}`}>{reason}</li>)}</ul>}</div></div><p className="text-xs text-port-muted">{item.status === 'ELIGIBLE' ? `Candidates: ${item.candidate_resource_ids.join(', ') || 'not listed'}` : 'Not selectable for proposal'}</p></div>
        })}</div>}
      </Section>

      {eligibility && <Section title="Solver configuration">
        <p className="mb-3 text-sm text-port-text-secondary">Soft-deadline optimization is disabled. The API objective is fixed to minimize unassigned eligible jobs.</p>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="text-sm">Solver time budget (seconds)<input type="number" min="0.001" max="5" step="0.1" value={seconds} disabled={optimizationLoading || evaluator} onChange={(event) => setSeconds(event.target.value)} className="mt-1 block min-h-11 w-full rounded border border-port-border bg-port-secondary px-3 text-white focus-visible:outline-2 disabled:opacity-60" /></label>
          <label className="text-sm">Maximum jobs<input type="number" min="1" max="32" step="1" value={maxJobs} disabled={optimizationLoading} onChange={(event) => setMaxJobs(event.target.value)} className="mt-1 block min-h-11 w-full rounded border border-port-border bg-port-secondary px-3 text-white focus-visible:outline-2 disabled:opacity-60" /></label>
          <label className="text-sm">Random seed<input type="number" min="0" max="2147483647" step="1" value={seed} disabled={optimizationLoading} onChange={(event) => setSeed(event.target.value)} className="mt-1 block min-h-11 w-full rounded border border-port-border bg-port-secondary px-3 text-white focus-visible:outline-2 disabled:opacity-60" /></label>
          <label className="text-sm">Search workers<input type="number" min="1" max="8" step="1" value={workers} disabled={optimizationLoading || evaluator} onChange={(event) => setWorkers(event.target.value)} className="mt-1 block min-h-11 w-full rounded border border-port-border bg-port-secondary px-3 text-white focus-visible:outline-2 disabled:opacity-60" /></label>
        </div>
        <p className="mt-3 text-xs text-port-muted">{evaluator ? 'Academic proposals use one worker and a two-second budget.' : 'Maximum 5 seconds. Defaults are 2 seconds, seed 0, and one worker.'}</p>
        <button type="button" onClick={() => void runOptimization()} disabled={optimizationLoading || proposalIds.length === 0 || proposalIds.length > 32} className="mt-4 min-h-11 rounded bg-port-teal px-4 font-semibold text-port-bg disabled:opacity-50 focus-visible:outline-2">{optimizationLoading ? 'Requesting proposal…' : 'Request optimization proposal'}</button>
        {optimizationLoading && <p role="status" aria-live="polite" className="mt-3 text-sm">Optimization request submitted. The request is not automatically retried.</p>}
        {optimizationError && <div role="alert" className="mt-3 rounded border border-port-critical p-3 text-sm"><p>{optimizationError}</p><button type="button" disabled={optimizationLoading} className="mt-2 rounded border border-port-border px-3 py-2 focus-visible:outline-2" onClick={() => void runOptimization()}>Retry manually</button></div>}
      </Section>}

      {result && <ProposalResult result={result} />}
      {academicExecution && result?.approvalToken && <ApproveProposal key={result.approvalToken} token={result.approvalToken} />}
      {eligibility && eligibleIds.size === 0 && <p role="status" className="rounded border border-port-border bg-port-secondary p-4 text-sm">No selected jobs are eligible according to the backend preview. No proposal has been requested.</p>}
    </main>
  )
}

export { toRequest as buildOptimizationRequest }
