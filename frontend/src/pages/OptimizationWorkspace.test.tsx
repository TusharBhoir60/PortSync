import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import * as jobsApi from '../api/services/jobs'
import * as optimizationApi from '../api/services/optimization'
import { clearAccessToken, setAccessToken } from '../api/tokenStore'
import { AuthProvider } from '../auth/AuthContext'
import type { OptimizationApiResponse, OperationalJob, SchedulingEligibilityResponse } from '../types/api'
import { buildOptimizationRequest, OptimizationWorkspace, ProposalResult } from './OptimizationWorkspace'

function response(payload: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, statusText: '', headers: { get: () => 'application/json' }, text: async () => JSON.stringify(payload) } as unknown as Response
}

function job(id: number): OperationalJob {
  return { id, container_id: `CONT-${id}`, origin: 'GATE', destination: 'YARD-A', release_at: '2026-11-30T00:00:00Z', deadline_at: '2026-11-30T08:00:00Z', ready_at: null, completed_at: null, status: 'PENDING', version: 1 }
}

function eligibility(status: SchedulingEligibilityResponse['items'][number]['status'] = 'ELIGIBLE', ids = [1]): SchedulingEligibilityResponse {
  return { data_snapshot_at: '2026-11-30T00:00:00Z', horizon_starts_at: '2026-11-30T01:00:00Z', horizon_ends_at: '2026-11-30T03:00:00Z', items: ids.map((job_id) => ({ job_id, status, reasons: status === 'ELIGIBLE' ? [] : ['Backend rule reason'], requirement_role_count: 1, candidate_resource_ids: status === 'ELIGIBLE' ? ['T01'] : [], duration_profile_id: status === 'ELIGIBLE' ? 4 : null, duration_profile_version: status === 'ELIGIBLE' ? 2 : null })) }
}

function proposal(status: OptimizationApiResponse['solver_status'] = 'OPTIMAL'): OptimizationApiResponse {
  const noEligible = status === 'NOT_RUN'
  return {
    schema_version: '1.1', outcome: noEligible ? 'NO_ELIGIBLE_JOBS' : 'SOLVER_RESULT',
    result_status: noEligible ? 'NO_ELIGIBLE_JOBS' : status === 'INFEASIBLE' || status === 'UNKNOWN' ? 'NO_SOLUTION' : 'PROPOSAL',
    solver_status: status, execution_feasibility: 'NOT_EVALUATED', data_snapshot_at: '2026-11-30T00:00:00Z',
    horizon: { starts_at: '2026-11-30T01:00:00Z', ends_at: '2026-11-30T03:00:00Z' },
    assignments: status === 'OPTIMAL' || status === 'FEASIBLE' ? [{ job_id: 1, resource_id: 'T01', starts_at: '2026-11-30T01:00:00Z', ends_at: '2026-11-30T01:30:00Z', duration_profile_id: 4, duration_profile_version: 2, duration_provenance: 'SYNTHETIC' }] : [],
    unassigned_jobs: status === 'OPTIMAL' ? [{ job_id: 2, reason: 'No compatible interval was selected.' }] : [],
    excluded_jobs: noEligible || status === 'INFEASIBLE' ? [{ job_id: 3, reasons: ['Required capability unavailable.'], validation_status: 'INELIGIBLE' }] : [],
    objective_value: status === 'OPTIMAL' ? 1 : null,
    objective_configuration: { primary: 'MINIMIZE_UNASSIGNED_JOBS', soft_deadline_policy: null, minimize_resource_idle_time: false },
    objective_stages: noEligible ? [] : [{ stage: 'MINIMIZE_UNASSIGNED_JOBS', requested: true, solver_status: status as Exclude<OptimizationApiResponse['solver_status'], 'NOT_RUN'>, objective_value: 1, best_bound: 1, elapsed_ms: 12, model_validation_ms: 1, remaining_budget_ms: 1988, skipped_reason: null }],
    lexicographic_optimality_established: status === 'OPTIMAL',
    objective_metrics: { eligible_job_count: noEligible ? 0 : 2, assigned_count: status === 'OPTIMAL' || status === 'FEASIBLE' ? 1 : 0, unassigned_count: status === 'OPTIMAL' ? 1 : null, total_tardiness_seconds: null, tardiness_objective_value: null, resource_idle_time_value: null, objective_bound: 1, primary_objective_bound: 1, deadline_objective_policy: null, deadline_policy_approval_reference: null, deadline_policy_approval_verified: false },
    solver_configuration: { max_time_seconds: 2, max_jobs: 32, random_seed: 0, num_search_workers: 1 },
    solver_metadata: { ortools_version: 'test-only', configured_limit_ms: 2000, request_elapsed_ms: 21, elapsed_ms: 17, solver_elapsed_ms: 12, model_build_elapsed_ms: 2, model_validation_elapsed_ms: 1, validation_elapsed_ms: 1, snapshot_preparation_ms: 3, num_search_workers: 1, random_seed: 0, max_jobs: 32, input_provenance: 'ACADEMIC_SNAPSHOT' },
    unresolved_constraints: ['Execution feasibility is not evaluated.'],
    validation: { status: noEligible ? 'NOT_RUN' : 'VALID', findings: [] },
  }
}

function renderWorkspace() {
  setAccessToken('opaque-test-token')
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(String(input).includes('/auth/me')
    ? response({ id: 9, name: 'Operator', role: 'PORT_OPERATOR' })
    : response({ items: [job(1), job(2)], page: 1, page_size: 100, total: 2 }))))
  return render(<MemoryRouter><AuthProvider><OptimizationWorkspace /></AuthProvider></MemoryRouter>)
}

async function prepareProposalRequest() {
  renderWorkspace()
  const user = userEvent.setup()
  await user.click(await screen.findByRole('checkbox', { name: 'Select job 1 for eligibility' }))
  fireEvent.change(screen.getByLabelText('Starts at'), { target: { value: '2026-11-30T01:00' } })
  fireEvent.change(screen.getByLabelText('Ends at'), { target: { value: '2026-11-30T03:00' } })
  await user.click(screen.getByRole('button', { name: 'Check eligibility' }))
  await screen.findByText(/Job 1.*ELIGIBLE/)
  await user.click(screen.getByRole('checkbox', { name: 'Include eligible job 1 in proposal' }))
  return user
}

describe('OptimizationWorkspace', () => {
  beforeEach(() => {
    clearAccessToken()
    vi.spyOn(jobsApi, 'listJobs').mockResolvedValue({ items: [job(1), job(2)], page: 1, page_size: 100, total: 2 })
    vi.spyOn(optimizationApi, 'checkSchedulingEligibility').mockResolvedValue(eligibility('ELIGIBLE', [1]))
    vi.spyOn(optimizationApi, 'requestOptimizationProposal').mockResolvedValue(proposal())
  })
  afterEach(() => { cleanup(); clearAccessToken(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('loads authoritative jobs and displays server eligibility with reasons', async () => {
    vi.mocked(optimizationApi.checkSchedulingEligibility).mockResolvedValue(eligibility('INDETERMINATE'))
    const user = userEvent.setup()
    renderWorkspace()
    expect(await screen.findByText('CONT-1')).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: 'Select job 1 for eligibility' }))
    fireEvent.change(screen.getByLabelText('Starts at'), { target: { value: '2026-11-30T01:00' } })
    fireEvent.change(screen.getByLabelText('Ends at'), { target: { value: '2026-11-30T03:00' } })
    await user.click(screen.getByRole('button', { name: 'Check eligibility' }))
    expect(await screen.findByText(/INDETERMINATE/)).toBeInTheDocument()
    expect(screen.getByText('Backend rule reason')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Include eligible job 1 in proposal' })).not.toBeInTheDocument()
  })

  it('supports paginated jobs while preserving selections and checks max selection', async () => {
    const user = userEvent.setup()
    vi.mocked(jobsApi.listJobs).mockImplementation(async ({ page = 1 } = {}) => ({ items: [job(page)], page, page_size: 100, total: 101 }))
    renderWorkspace()
    await user.click(await screen.findByRole('checkbox', { name: 'Select job 1 for eligibility' }))
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('checkbox', { name: 'Select job 2 for eligibility' })).toBeInTheDocument()
    expect(jobsApi.listJobs).toHaveBeenCalledWith({ page: 2, page_size: 100 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))

    vi.mocked(jobsApi.listJobs).mockResolvedValue({ items: Array.from({ length: 33 }, (_, index) => job(index + 1)), page: 1, page_size: 100, total: 33 })
    await user.click(screen.getByRole('button', { name: 'Previous' }))
    await screen.findByRole('checkbox', { name: 'Select job 1 for eligibility' })
    await user.click(screen.getByRole('checkbox', { name: 'Select job 1 for eligibility' }))
    const rowChecks = await screen.findAllByRole('checkbox', { name: /Select job/ })
    for (const checkbox of rowChecks.slice(0, 32)) await user.click(checkbox)
    await user.click(rowChecks[32])
    expect(screen.getByRole('alert')).toHaveTextContent('at most 32')
    expect(screen.getByText(/Selected for eligibility: 32/)).toBeInTheDocument()
  })

  it('builds bounded requests using only selected IDs and fixed supported objective settings', () => {
    const built = buildOptimizationRequest([1, 2], '2026-11-30T01:00', '2026-11-30T03:00', { seconds: '2', maxJobs: '32', seed: '0', workers: '1' })
    expect(built.error).toBeNull()
    expect(built.request?.job_ids).toEqual([1, 2])
    expect(built.request?.objective_configuration).toEqual({ primary: 'MINIMIZE_UNASSIGNED_JOBS', minimize_resource_idle_time: false })
    expect(built.request?.horizon.starts_at).toMatch(/Z$/)
    expect(buildOptimizationRequest([1], '2026-01-01T00:00', '2026-01-08T00:01', { seconds: '2', maxJobs: '32', seed: '0', workers: '1' }).error).toContain('seven days')
    expect(buildOptimizationRequest([1], '2026-01-01T00:00', '2026-01-02T00:00', { seconds: '6', maxJobs: '32', seed: '0', workers: '1' }).error).toContain('5 seconds')
    expect(buildOptimizationRequest([1, 2], '2026-01-01T00:00', '2026-01-02T00:00', { seconds: '2', maxJobs: '1', seed: '0', workers: '1' }).error).toContain('selected job count')
  })

  it('submits once, prevents a second submission while pending, and renders a proposal-only result', async () => {
    let resolveProposal!: (value: OptimizationApiResponse) => void
    vi.mocked(optimizationApi.requestOptimizationProposal).mockReturnValue(new Promise((resolve) => { resolveProposal = resolve }))
    const user = await prepareProposalRequest()
    const submit = screen.getByRole('button', { name: 'Request optimization proposal' })
    await user.click(submit)
    expect(screen.getByRole('button', { name: 'Requesting proposal…' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Requesting proposal…' }))
    expect(optimizationApi.requestOptimizationProposal).toHaveBeenCalledTimes(1)
    resolveProposal(proposal('OPTIMAL'))
    await screen.findByText('PROPOSAL ONLY — NOT APPROVED FOR EXECUTION')
    expect((await screen.findAllByRole('status')).some((element) => /Solver status: OPTIMAL/.test(element.textContent ?? ''))).toBe(true)
    expect(screen.getByText('PROPOSAL ONLY — NOT APPROVED FOR EXECUTION')).toBeInTheDocument()
    expect(screen.getByText('execution_feasibility: NOT_EVALUATED')).toBeInTheDocument()
    expect(screen.getByText('Independent validation: VALID')).toBeInTheDocument()
    expect(screen.getByText('T01')).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: /SYNTHETIC/ })).toBeInTheDocument()
    expect(screen.getByText(/Unassigned jobs/)).toBeInTheDocument()
    expect(optimizationApi.requestOptimizationProposal).toHaveBeenCalledWith(expect.objectContaining({ job_ids: [1], objective_configuration: { primary: 'MINIMIZE_UNASSIGNED_JOBS', minimize_resource_idle_time: false } }))
  })

  it.each(['OPTIMAL', 'FEASIBLE', 'INFEASIBLE', 'UNKNOWN'] as const)('presents solver status %s without claiming feasibility approval', (status) => {
    const item = proposal(status)
    render(<ProposalResult result={item} />)
    expect(screen.getByRole('status')).toHaveTextContent(status)
    expect(screen.getByText('PROPOSAL ONLY — NOT APPROVED FOR EXECUTION')).toBeInTheDocument()
    expect(screen.getByText('execution_feasibility: NOT_EVALUATED')).toBeInTheDocument()
    if (status === 'FEASIBLE') expect(screen.getByRole('status')).toHaveTextContent(/optimality was not proven/i)
    if (status === 'OPTIMAL') expect(screen.getByRole('status')).toHaveTextContent(/not execution approval/i)
  })

  it('renders the documented no-eligible result and exclusions without a fabricated assignment', () => {
    render(<ProposalResult result={proposal('NOT_RUN')} />)
    expect(screen.getByRole('heading', { name: 'No eligible jobs' })).toBeInTheDocument()
    expect(screen.getByText('Independent validation: Not run')).toBeInTheDocument()
    expect(screen.getByText('No solver stages were run.')).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Proposed job and resource intervals' })).not.toBeInTheDocument()
    expect(screen.getByText('Required capability unavailable.')).toBeInTheDocument()
  })

  it('clears a prior proposal and its eligible selections when the recheck fails', async () => {
    const user = await prepareProposalRequest()
    await user.click(screen.getByRole('button', { name: 'Request optimization proposal' }))
    await screen.findByRole('table', { name: 'Proposed job and resource intervals' })

    vi.mocked(optimizationApi.checkSchedulingEligibility).mockRejectedValueOnce(new ApiError({
      code: 'SERVICE_UNAVAILABLE', message: 'Unavailable', details: {},
    }, 503))
    await user.click(screen.getByRole('button', { name: 'Check eligibility' }))

    expect(await screen.findByRole('button', { name: 'Retry eligibility check' })).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Proposed job and resource intervals' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: 'Include eligible job 1 in proposal' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Request optimization proposal' })).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Select job 1 for eligibility' })).toBeChecked()
  })

  it.each([
    [401, 'Your session is no longer valid'], [403, 'not authorized'], [422, 'invalid'], [429, 'Another optimization'], [500, 'could not be completed'], [503, 'Authoritative scheduling data is unavailable'],
  ])('shows a manual retryable error for HTTP %s', async (status, expected) => {
    vi.mocked(optimizationApi.requestOptimizationProposal).mockRejectedValue(new ApiError({ code: `HTTP_${status}`, message: 'Request rejected', details: { errors: [{ loc: ['body'], msg: 'invalid' }] } }, status))
    const user = await prepareProposalRequest()
    await user.click(screen.getByRole('button', { name: 'Request optimization proposal' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(expected)
    if (status !== 401) expect(screen.getByRole('button', { name: 'Retry manually' })).toBeInTheDocument()
  })

  it('reports network failures without automatic retry and renders accessible controls', async () => {
    vi.mocked(optimizationApi.requestOptimizationProposal).mockRejectedValue(new TypeError('offline'))
    const user = await prepareProposalRequest()
    await user.click(screen.getByRole('button', { name: 'Request optimization proposal' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be reached')
    expect(optimizationApi.requestOptimizationProposal).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('main', { name: 'Optimization proposal' })).toBeInTheDocument()
    expect(screen.getByLabelText('Starts at')).toBeRequired()
    expect(screen.getByLabelText('Ends at')).toBeRequired()
    expect(screen.getByLabelText('Scrollable job selection table')).toHaveAttribute('tabindex', '0')
    expect(screen.getByRole('main')).toHaveClass('min-w-0')
  })

  it('does not send assignment, reservation, dispatch, or approval requests', async () => {
    const user = await prepareProposalRequest()
    await user.click(screen.getByRole('button', { name: 'Request optimization proposal' }))
    expect(await screen.findByRole('status')).toHaveTextContent(/Solver status: OPTIMAL/)
    expect(optimizationApi.requestOptimizationProposal).toHaveBeenCalledTimes(1)
    expect(jobsApi.listJobs).toHaveBeenCalled()
    expect(within(screen.getByRole('main')).queryByRole('button', { name: /approve|reserve|dispatch|execute/i })).not.toBeInTheDocument()
  })
})
