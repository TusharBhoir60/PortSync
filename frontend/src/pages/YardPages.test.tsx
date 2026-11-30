import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError, apiRequest } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'
import { listContainers } from '../api/services/containers'
import { getYardSlot, listYardSlots } from '../api/services/yard'
import type { ContainerRecord, Page, YardSlot } from '../types/api'

vi.mock('../api/services/yard', () => ({
  getYardSlot: vi.fn(),
  listYardSlots: vi.fn(),
  createYardSlot: vi.fn(),
  updateYardSlot: vi.fn(),
  deleteYardSlot: vi.fn(),
}))

vi.mock('../api/services/containers', () => ({
  getContainer: vi.fn(),
  listContainers: vi.fn(),
  createContainer: vi.fn(),
  updateContainer: vi.fn(),
  deleteContainer: vi.fn(),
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

function yardSlot(id = 'Y-C-01', changes: Partial<YardSlot> = {}): YardSlot {
  return { id, block: 'YARD-C', position: { row: 2, bay: 8, tier: 1 }, capacity: 6, occupied: 3, ...changes }
}

function container(id = 'CNT-YARD-01', changes: Partial<ContainerRecord> = {}): ContainerRecord {
  return {
    id,
    visit_id: 41,
    type: 'DRY',
    size_ft: 20,
    weight_kg: '1200',
    cargo_category: null,
    origin: null,
    destination: null,
    yard_slot_id: 'Y-C-01',
    status: 'STORED',
    clearance: 'PENDING',
    version: 1,
    ...changes,
  }
}

function page<T>(items: T[], total = items.length, current = 1, pageSize = 20): Page<T> {
  return { items, page: current, page_size: pageSize, total }
}

function renderApp(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

describe('read-only yard-slot pages', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('yard-page-test-token')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
          ? response({ items: [], page: 1, page_size: 1, total: 0 })
          : response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    )))
    vi.mocked(listYardSlots).mockReset().mockResolvedValue(page([]))
    vi.mocked(getYardSlot).mockReset()
    vi.mocked(listContainers).mockReset().mockResolvedValue(page([]))
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('loads actual yard-slot fields and adds role-neutral navigation', async () => {
    vi.mocked(listYardSlots).mockResolvedValue(page([yardSlot()]))
    renderApp('/yard')

    expect(await screen.findByRole('heading', { name: 'Yard slots' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Y-C-01' })).toHaveAttribute('href', '/yard/Y-C-01')
    expect(screen.getByText('YARD-C')).toBeInTheDocument()
    expect(screen.getByText('{"row":2,"bay":8,"tier":1}')).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument()
    expect(screen.getByText('6')).toBeInTheDocument()
    expect(listYardSlots).toHaveBeenCalledWith({ page: 1, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.getByRole('link', { name: 'Yard' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create|edit|delete|assign|move/i })).not.toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    renderApp('/yard')
    expect(await screen.findByRole('heading', { name: 'No yard slots found' })).toBeInTheDocument()
  })

  it('shows loading while yard slots are being fetched', async () => {
    let resolveList!: (result: Page<YardSlot>) => void
    vi.mocked(listYardSlots).mockReturnValue(new Promise((resolve) => { resolveList = resolve }))
    renderApp('/yard')

    expect(await screen.findByText('Loading yard slots…')).toBeInTheDocument()
    resolveList(page([yardSlot('YARD-LOADED')]))
    expect(await screen.findByRole('link', { name: 'YARD-LOADED' })).toBeInTheDocument()
  })

  it('uses the backend pagination contract', async () => {
    const user = userEvent.setup()
    vi.mocked(listYardSlots).mockResolvedValueOnce(page([yardSlot('YARD-01')], 21)).mockResolvedValueOnce(page([yardSlot('YARD-21')], 21, 2))
    renderApp('/yard')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('link', { name: 'YARD-21' })).toBeInTheDocument()
    expect(listYardSlots).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('filters by exact block', async () => {
    vi.mocked(listYardSlots).mockResolvedValue(page([yardSlot()]))
    renderApp('/yard')
    await screen.findByRole('heading', { name: 'Yard slots' })

    fireEvent.change(screen.getByLabelText('Block'), { target: { value: 'YARD-C' } })
    expect(await screen.findByRole('link', { name: 'Y-C-01' })).toBeInTheDocument()
    expect(listYardSlots).toHaveBeenLastCalledWith({ page: 1, page_size: 20, block: 'YARD-C' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('searches slot IDs and stores search in the URL', async () => {
    const user = userEvent.setup()
    vi.mocked(listYardSlots).mockResolvedValue(page([yardSlot()]))
    renderApp('/yard')
    await screen.findByRole('heading', { name: 'Yard slots' })

    await user.type(screen.getByRole('searchbox', { name: 'Search slot ID' }), 'Y-C')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByRole('link', { name: 'Y-C-01' })).toBeInTheDocument()
    expect(listYardSlots).toHaveBeenLastCalledWith({ page: 1, page_size: 20, search: 'Y-C' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows loading and retries a list failure', async () => {
    const user = userEvent.setup()
    vi.mocked(listYardSlots).mockRejectedValueOnce(new ApiError({ code: 'NETWORK_ERROR', message: 'Network unavailable', details: {} }, 0)).mockResolvedValueOnce(page([yardSlot()]))
    renderApp('/yard')

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the PortSync API')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('link', { name: 'Y-C-01' })).toBeInTheDocument()
  })

  it('cancels an obsolete list request and ignores its late response', async () => {
    let resolveOld!: (result: Page<YardSlot>) => void
    vi.mocked(listYardSlots).mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve })).mockResolvedValueOnce(page([yardSlot('NEW')]))
    renderApp('/yard')
    await screen.findByRole('heading', { name: 'Yard slots' })
    const oldSignal = vi.mocked(listYardSlots).mock.calls[0]?.[1]?.signal

    fireEvent.change(screen.getByLabelText('Block'), { target: { value: 'YARD-C' } })
    expect(await screen.findByRole('link', { name: 'NEW' })).toBeInTheDocument()
    expect(oldSignal?.aborted).toBe(true)
    resolveOld(page([yardSlot('OLD')]))
    await waitFor(() => expect(screen.queryByRole('link', { name: 'OLD' })).not.toBeInTheDocument())
  })

  it('loads detail data and a bounded, paginated list of assigned containers', async () => {
    vi.mocked(getYardSlot).mockResolvedValue(yardSlot())
    vi.mocked(listContainers).mockResolvedValue(page([container()], 21))
    renderApp('/yard/Y-C-01')

    expect(await screen.findByRole('heading', { name: 'Y-C-01' })).toBeInTheDocument()
    expect(document.querySelector('pre')?.textContent).toBe('{\n  "row": 2,\n  "bay": 8,\n  "tier": 1\n}')
    expect(await screen.findByRole('link', { name: 'CNT-YARD-01' })).toHaveAttribute('href', '/containers/CNT-YARD-01')
    expect(listContainers).toHaveBeenCalledWith({ page: 1, page_size: 20, yard_slot_id: 'Y-C-01' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('paginates related containers through the bounded container list query', async () => {
    const user = userEvent.setup()
    vi.mocked(getYardSlot).mockResolvedValue(yardSlot())
    vi.mocked(listContainers).mockResolvedValueOnce(page([container('CNT-FIRST')], 21)).mockResolvedValueOnce(page([container('CNT-SECOND')], 21, 2))
    renderApp('/yard/Y-C-01')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('link', { name: 'CNT-SECOND' })).toBeInTheDocument()
    expect(listContainers).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20, yard_slot_id: 'Y-C-01' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows missing and forbidden yard-slot details', async () => {
    vi.mocked(getYardSlot).mockRejectedValueOnce(new ApiError({ code: 'NOT_FOUND', message: 'Yard slot not found', details: {} }, 404))
    const missing = renderApp('/yard/MISSING')
    expect(await screen.findByRole('heading', { name: 'No yard-slot record for ID MISSING' })).toBeInTheDocument()
    missing.unmount()

    vi.mocked(getYardSlot).mockRejectedValueOnce(new ApiError({ code: 'FORBIDDEN', message: 'Yard access is forbidden', details: {} }, 403))
    renderApp('/yard/RESTRICTED')
    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(getAccessToken()).toBe('yard-page-test-token')
  })

  it('redirects to login and clears the token on a real 401', async () => {
    vi.mocked(getYardSlot).mockImplementation((id, options) => apiRequest(`/yard/${id}`, options))
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : response({ code: 'UNAUTHORIZED', message: 'Session expired', details: {} }, 401),
    ))
    renderApp('/yard/Y-C-01')

    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
  })

  it('keeps list URL context on detail navigation and restores it on return', async () => {
    const user = userEvent.setup()
    vi.mocked(listYardSlots).mockResolvedValue(page([yardSlot()]))
    vi.mocked(getYardSlot).mockResolvedValue(yardSlot())
    renderApp('/yard?block=YARD-C&search=Y-C&page=2')

    await user.click(await screen.findByRole('link', { name: 'Y-C-01' }))
    expect(await screen.findByRole('heading', { name: 'Y-C-01' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: '← Back to yard slots' }))
    expect(await screen.findByRole('heading', { name: 'Yard slots' })).toBeInTheDocument()
    expect(listYardSlots).toHaveBeenLastCalledWith({ page: 2, page_size: 20, block: 'YARD-C', search: 'Y-C' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('handles related-container errors with retry and reports an empty relationship result', async () => {
    const user = userEvent.setup()
    vi.mocked(getYardSlot).mockResolvedValue(yardSlot())
    vi.mocked(listContainers).mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Container lookup failed', details: {} }, 500)).mockResolvedValueOnce(page([]))
    renderApp('/yard/Y-C-01')

    expect(await screen.findByRole('alert')).toHaveTextContent('Container lookup failed')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No containers are returned for this yard slot.')).toBeInTheDocument()
  })
})
