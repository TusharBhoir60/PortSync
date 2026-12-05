import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError, apiRequest } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'
import { getJob, listJobs } from '../api/services/jobs'
import type { JobStatus, OperationalJob, Page } from '../types/api'
import { formatLocalDateTime } from '../utils/dateTime'

vi.mock('../api/services/jobs', () => ({
  getJob: vi.fn(),
  listJobs: vi.fn(),
  createJob: vi.fn(),
  updateJob: vi.fn(),
  cancelJob: vi.fn(),
}))

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: 'OK',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

function job(id = 51, changes: Partial<OperationalJob> = {}): OperationalJob {
  return {
    id,
    container_id: 'CNT-JOB-51',
    origin: 'YARD-A',
    destination: 'GATE-1',
    release_at: '2026-06-01T10:00:00Z',
    deadline_at: '2026-06-01T11:00:00Z',
    ready_at: null,
    completed_at: null,
    status: 'PENDING',
    version: 2,
    ...changes,
  }
}

function page(items: OperationalJob[], total = items.length, current = 1): Page<OperationalJob> {
  return { items, page: current, page_size: 20, total }
}

function renderApp(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

vi.mock(import('../api/services/schedulingData'), async importOriginal => ({
  ...await importOriginal(),
  listJobRequirements: vi.fn(async () => ({ items: [], page: 1, page_size: 100, total: 0 })),
}))

describe('job pages', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('job-page-test-token')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
          ? response({ items: [], page: 1, page_size: 1, total: 0 })
          : response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    )))
    vi.mocked(listJobs).mockReset().mockResolvedValue(page([]))
    vi.mocked(getJob).mockReset()
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('loads actual job fields, container link, and role-neutral navigation', async () => {
    vi.mocked(listJobs).mockResolvedValue(page([job()]))
    renderApp('/jobs')

    expect(await screen.findByRole('heading', { name: 'Jobs' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: '51' })).toHaveAttribute('href', '/jobs/51')
    expect(screen.getByRole('link', { name: 'CNT-JOB-51' })).toHaveAttribute('href', '/containers/CNT-JOB-51')
    expect(screen.getByText('YARD-A')).toBeInTheDocument()
    expect(screen.getByText('GATE-1')).toBeInTheDocument()
    const displayedRelease = screen.getByText(formatLocalDateTime('2026-06-01T10:00:00Z'))
    expect(displayedRelease).toBeInTheDocument()
    expect(displayedRelease.closest('time')).toHaveAttribute('datetime', '2026-06-01T10:00:00Z')
    expect(screen.getAllByText('PENDING').length).toBeGreaterThan(0)
    expect(listJobs).toHaveBeenCalledWith({ page: 1, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.getByRole('link', { name: 'Jobs' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create job' })).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    renderApp('/jobs')
    expect(await screen.findByRole('heading', { name: 'No jobs found' })).toBeInTheDocument()
  })

  it('shows loading while the job list request is pending', async () => {
    let resolveList!: (result: Page<OperationalJob>) => void
    vi.mocked(listJobs).mockReturnValue(new Promise((resolve) => { resolveList = resolve }))
    renderApp('/jobs')

    expect(await screen.findByText('Loading jobs…')).toBeInTheDocument()
    resolveList(page([job(52)]))
    expect(await screen.findByRole('link', { name: '52' })).toBeInTheDocument()
  })

  it('paginates using the backend page metadata', async () => {
    const user = userEvent.setup()
    vi.mocked(listJobs).mockResolvedValueOnce(page([job(53)], 21, 1)).mockResolvedValueOnce(page([job(54)], 21, 2))
    renderApp('/jobs')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('link', { name: '54' })).toBeInTheDocument()
    expect(listJobs).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each([
    ['status', 'Status', 'ACTIVE' as JobStatus, { status: 'ACTIVE' }],
  ])('filters jobs by status', async (_key, label, value, expected) => {
    const user = userEvent.setup()
    vi.mocked(listJobs).mockResolvedValue(page([job()]))
    renderApp('/jobs')
    await screen.findByRole('heading', { name: 'Jobs' })

    await user.selectOptions(screen.getByLabelText(label), value)
    expect(await screen.findByRole('link', { name: '51' })).toBeInTheDocument()
    expect(listJobs).toHaveBeenLastCalledWith({ page: 1, page_size: 20, ...expected }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('filters by exact container ID', async () => {
    const user = userEvent.setup()
    vi.mocked(listJobs).mockResolvedValue(page([job()]))
    renderApp('/jobs')
    await screen.findByRole('heading', { name: 'Jobs' })

    await user.type(screen.getByLabelText('Container ID'), 'CNT-JOB-51')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(await screen.findByRole('link', { name: '51' })).toBeInTheDocument()
    expect(listJobs).toHaveBeenLastCalledWith({ page: 1, page_size: 20, container_id: 'CNT-JOB-51' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each([
    ['Release from', 'release_from'],
    ['Release to', 'release_to'],
  ])('filters by the %s UTC timestamp parameter', async (label, parameter) => {
    vi.mocked(listJobs).mockResolvedValue(page([job()]))
    renderApp('/jobs')
    await screen.findByRole('heading', { name: 'Jobs' })

    fireEvent.change(screen.getByLabelText(label), { target: { value: '2026-06-01T10:30' } })
    const expected = new Date('2026-06-01T10:30').toISOString()
    await waitFor(() => expect(listJobs).toHaveBeenLastCalledWith({ page: 1, page_size: 20, [parameter]: expected }, expect.objectContaining({ signal: expect.any(AbortSignal) })))
  })

  it('shows API failures and retries', async () => {
    const user = userEvent.setup()
    vi.mocked(listJobs).mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Job service unavailable', details: {} }, 500)).mockResolvedValueOnce(page([job(55)]))
    renderApp('/jobs')

    expect(await screen.findByRole('alert')).toHaveTextContent('Job service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('link', { name: '55' })).toBeInTheDocument()
  })

  it('cancels obsolete list requests and ignores stale responses', async () => {
    let resolveOld!: (result: Page<OperationalJob>) => void
    vi.mocked(listJobs).mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve })).mockResolvedValueOnce(page([job(57)]))
    renderApp('/jobs')
    await screen.findByRole('heading', { name: 'Jobs' })
    const oldSignal = vi.mocked(listJobs).mock.calls[0]?.[1]?.signal

    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'ACTIVE' } })
    expect(await screen.findByRole('link', { name: '57' })).toBeInTheDocument()
    expect(oldSignal?.aborted).toBe(true)
    resolveOld(page([job(56)]))
    await waitFor(() => expect(screen.queryByRole('link', { name: '56' })).not.toBeInTheDocument())
  })

  it('loads all detail fields, nullable timestamps, and the container relationship', async () => {
    vi.mocked(getJob).mockResolvedValue(job(61))
    renderApp('/jobs/61')

    expect(await screen.findByRole('heading', { name: 'Job 61' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'CNT-JOB-51' })).toHaveAttribute('href', '/containers/CNT-JOB-51')
    expect(screen.getByText('YARD-A')).toBeInTheDocument()
    expect(screen.getByText('GATE-1')).toBeInTheDocument()
    expect(screen.getByText('PENDING')).toBeInTheDocument()
    expect(screen.getByText(formatLocalDateTime('2026-06-01T10:00:00Z'))).toBeInTheDocument()
    expect(screen.getByText('Record version').nextElementSibling).toHaveTextContent('2')
    expect(screen.getAllByText('Not recorded')).toHaveLength(2)
    expect(screen.getByText('Resource assignment and plan details are not available through the current job API.')).toBeInTheDocument()
    expect(getJob).toHaveBeenCalledWith(61, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.getByRole('button', { name: 'Edit job' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /approve|start job|complete job/i })).not.toBeInTheDocument()
  })

  it('shows missing and forbidden job details', async () => {
    vi.mocked(getJob).mockRejectedValueOnce(new ApiError({ code: 'NOT_FOUND', message: 'Job not found', details: {} }, 404))
    const missing = renderApp('/jobs/404')
    expect(await screen.findByRole('heading', { name: 'No job record for ID 404' })).toBeInTheDocument()
    missing.unmount()

    vi.mocked(getJob).mockRejectedValueOnce(new ApiError({ code: 'FORBIDDEN', message: 'Job access is forbidden', details: {} }, 403))
    renderApp('/jobs/62')
    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(getAccessToken()).toBe('job-page-test-token')
  })

  it('redirects to login and clears the token on a real 401 response', async () => {
    vi.mocked(getJob).mockImplementation((id, options) => apiRequest(`/jobs/${id}`, options))
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : response({ code: 'UNAUTHORIZED', message: 'Session expired', details: {} }, 401),
    ))
    renderApp('/jobs/63')

    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
  })

  it('preserves URL filters and pagination when returning from detail', async () => {
    const user = userEvent.setup()
    const releaseFrom = '2026-06-01T10:30:00.000Z'
    vi.mocked(listJobs).mockResolvedValue(page([job(64)]))
    vi.mocked(getJob).mockResolvedValue(job(64))
    renderApp(`/jobs?page=2&status=PLANNED&container_id=CNT-JOB-51&release_from=${encodeURIComponent(releaseFrom)}`)

    await user.click(await screen.findByRole('link', { name: '64' }))
    expect(await screen.findByRole('heading', { name: 'Job 64' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: '← Back to jobs' }))
    expect(await screen.findByRole('heading', { name: 'Jobs' })).toBeInTheDocument()
    expect(listJobs).toHaveBeenLastCalledWith({ page: 2, page_size: 20, status: 'PLANNED', container_id: 'CNT-JOB-51', release_from: releaseFrom }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })
})
