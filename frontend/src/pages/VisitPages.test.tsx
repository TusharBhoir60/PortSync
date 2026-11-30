import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError, apiRequest } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'
import { getVisit, listVisits } from '../api/services/visits'
import { listVessels } from '../api/services/vessels'
import type { Page, Vessel, VesselVisit } from '../types/api'
import { formatLocalDateTime } from '../utils/dateTime'

vi.mock('../api/services/visits', () => ({
  getVisit: vi.fn(),
  listVisits: vi.fn(),
  createVisit: vi.fn(),
  updateVisit: vi.fn(),
  cancelVisit: vi.fn(),
}))

vi.mock('../api/services/vessels', () => ({
  getVessel: vi.fn(),
  listVessels: vi.fn(),
  createVessel: vi.fn(),
  updateVessel: vi.fn(),
  deleteVessel: vi.fn(),
}))

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: '',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

function visit(id: number, changes: Partial<VesselVisit> = {}): VesselVisit {
  return {
    id,
    vessel_id: 31,
    eta: '2026-08-12T08:30:00Z',
    ata: '2026-08-12T09:15:00Z',
    departed_at: null,
    cargo_type: 'General cargo',
    status: 'WAITING',
    version: 2,
    ...changes,
  }
}

function vessel(id: number, name = `Vessel ${id}`): Vessel {
  return { id, imo: `IMO-${id}`, name }
}

function page<T>(items: T[], total = items.length, current = 1, pageSize = 20): Page<T> {
  return { items, page: current, page_size: pageSize, total }
}

function renderApp(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

describe('read-only vessel visit pages', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('visit-page-test-token')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
          ? response({ items: [], page: 1, page_size: 1, total: 0 })
          : response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    )))
    vi.mocked(listVisits).mockReset().mockResolvedValue(page([]))
    vi.mocked(getVisit).mockReset()
    vi.mocked(listVessels).mockReset().mockResolvedValue(page([vessel(31)], 1))
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('loads list records and displays the visit fields and vessel link', async () => {
    vi.mocked(listVisits).mockResolvedValue(page([visit(41)]))
    renderApp('/visits')

    expect(await screen.findByRole('heading', { name: 'Vessel visits' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: '41' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Vessel 31' })).toHaveAttribute('href', '/vessels/31')
    expect(screen.getAllByText('WAITING')).toHaveLength(2)
    expect(screen.getByText('General cargo')).toBeInTheDocument()
    expect(screen.getByText(formatLocalDateTime('2026-08-12T08:30:00Z'))).toBeInTheDocument()
    expect(listVisits).toHaveBeenCalledWith({ page: 1, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.queryByRole('button', { name: /create|edit|cancel|delete/i })).not.toBeInTheDocument()
  })

  it('shows an empty state when no visits match', async () => {
    vi.mocked(listVisits).mockResolvedValue(page([], 0))
    renderApp('/visits')

    expect(await screen.findByRole('heading', { name: 'No visits found' })).toBeInTheDocument()
    expect(screen.getByText('No vessel visits match the selected filters.')).toBeInTheDocument()
  })

  it('paginates with backend page, page_size, and total metadata', async () => {
    const user = userEvent.setup()
    vi.mocked(listVisits)
      .mockResolvedValueOnce(page([visit(51)], 21, 1))
      .mockResolvedValueOnce(page([visit(52)], 21, 2))
    renderApp('/visits')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('link', { name: '52' })).toBeInTheDocument()
    expect(listVisits).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('filters visits by a vessel selected from real vessel records', async () => {
    const user = userEvent.setup()
    vi.mocked(listVessels).mockResolvedValue(page([vessel(31, 'Harbor Dawn')], 1))
    vi.mocked(listVisits).mockResolvedValue(page([visit(61)]))
    renderApp('/visits')

    const selector = await screen.findByRole('combobox', { name: 'Vessel' })
    expect(await screen.findByRole('option', { name: 'Harbor Dawn (IMO-31)' })).toBeInTheDocument()
    await user.selectOptions(selector, '31')
    expect(await screen.findByRole('link', { name: '61' })).toBeInTheDocument()
    expect(listVisits).toHaveBeenLastCalledWith({ page: 1, page_size: 20, vessel_id: 31 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('loads all vessel selector pages when the vessel list exceeds one API page', async () => {
    const firstPage = Array.from({ length: 100 }, (_, index) => vessel(index + 1))
    vi.mocked(listVessels)
      .mockResolvedValueOnce(page(firstPage, 101, 1, 100))
      .mockResolvedValueOnce(page([vessel(101)], 101, 2, 100))
    renderApp('/visits')

    expect(await screen.findByRole('option', { name: 'Vessel 101 (IMO-101)' })).toBeInTheDocument()
    expect(listVessels).toHaveBeenNthCalledWith(1, { page: 1, page_size: 100 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(listVessels).toHaveBeenNthCalledWith(2, { page: 2, page_size: 100 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('filters visits by the supported status parameter', async () => {
    const user = userEvent.setup()
    vi.mocked(listVisits).mockResolvedValue(page([visit(62)]))
    renderApp('/visits')

    await user.selectOptions(await screen.findByRole('combobox', { name: 'Visit status' }), 'DOCKED')
    expect(await screen.findByRole('link', { name: '62' })).toBeInTheDocument()
    expect(listVisits).toHaveBeenLastCalledWith({ page: 1, page_size: 20, status: 'DOCKED' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows list loading and retries an API error', async () => {
    const user = userEvent.setup()
    let resolveList!: (result: Page<VesselVisit>) => void
    vi.mocked(listVisits)
      .mockReturnValueOnce(new Promise((resolve) => { resolveList = resolve }))
      .mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Visit service unavailable', details: {} }, 500))
      .mockResolvedValueOnce(page([visit(63)]))
    renderApp('/visits')

    expect(await screen.findByText('Loading visits…')).toBeInTheDocument()
    resolveList(page([visit(64)]))
    expect(await screen.findByRole('link', { name: '64' })).toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox', { name: 'Visit status' }), 'WAITING')
    expect(await screen.findByRole('alert')).toHaveTextContent('Visit service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('link', { name: '63' })).toBeInTheDocument()
  })

  it('loads visit details and provides a link to the related vessel', async () => {
    vi.mocked(getVisit).mockResolvedValue(visit(71))
    renderApp('/visits/71')

    expect(await screen.findByRole('heading', { name: 'Visit 71' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Vessel 31' })).toHaveAttribute('href', '/vessels/31')
    expect(screen.getByText('WAITING')).toBeInTheDocument()
    expect(screen.getByText('General cargo')).toBeInTheDocument()
    expect(screen.getByText('2', { selector: 'dd' })).toBeInTheDocument()
    expect(getVisit).toHaveBeenCalledWith(71, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows a not-found state for a missing visit', async () => {
    vi.mocked(getVisit).mockRejectedValue(new ApiError({ code: 'NOT_FOUND', message: 'Vessel visit not found', details: {} }, 404))
    renderApp('/visits/404')

    expect(await screen.findByRole('heading', { name: 'No visit record for ID 404' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '← Back to visits' })).toBeInTheDocument()
  })

  it('shows forbidden detail responses without ending the session', async () => {
    vi.mocked(getVisit).mockRejectedValue(new ApiError({ code: 'FORBIDDEN', message: 'Visit access is forbidden', details: {} }, 403))
    renderApp('/visits/72')

    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Visit access is forbidden')
    expect(getAccessToken()).toBe('visit-page-test-token')
  })

  it('redirects to login when the centralized client receives 401 for detail', async () => {
    vi.mocked(getVisit).mockImplementation((id, options) => apiRequest(`/visits/${id}`, options))
    vi.mocked(fetch).mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/auth/me')) return Promise.resolve(response({ id: 1, name: 'Test Operator', role: 'PORT_OPERATOR' }))
      if (url.includes('/resources')) return Promise.resolve(response({ items: [], page: 1, page_size: 1, total: 0 }))
      if (url.includes('/visits/73')) return Promise.resolve(response({ code: 'UNAUTHENTICATED', message: 'Expired', details: {} }, 401))
      return Promise.resolve(response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }))
    })
    renderApp('/visits/73')

    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
  })

  it('navigates to detail and restores visit filters and page on return', async () => {
    const user = userEvent.setup()
    vi.mocked(listVisits).mockResolvedValue(page([visit(81)], 21, 2))
    vi.mocked(getVisit).mockResolvedValue(visit(81))
    renderApp('/visits?page=2&vessel_id=31&status=WAITING')

    await user.click(await screen.findByRole('link', { name: '81' }))
    expect(await screen.findByRole('heading', { name: 'Visit 81' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: '← Back to visits' }))
    expect(await screen.findByRole('heading', { name: 'Vessel visits' })).toBeInTheDocument()
    await waitFor(() => expect(listVisits).toHaveBeenCalledTimes(2))
    expect(listVisits).toHaveBeenLastCalledWith({ page: 2, page_size: 20, vessel_id: 31, status: 'WAITING' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('formats UTC timestamps in local time and handles null or invalid values', async () => {
    const timestamp = '2026-08-12T08:30:00Z'
    vi.mocked(getVisit).mockResolvedValue(visit(91, { eta: timestamp, ata: null, departed_at: 'bad-date' }))
    renderApp('/visits/91')

    expect(await screen.findByRole('heading', { name: 'Visit 91' })).toBeInTheDocument()
    const etaTime = screen.getByText(formatLocalDateTime(timestamp))
    expect(etaTime.tagName).toBe('TIME')
    expect(etaTime).toHaveAttribute('datetime', timestamp)
    expect(screen.getByText('Not recorded')).toBeInTheDocument()
    expect(screen.getByText('Invalid date/time')).toBeInTheDocument()
    expect(formatLocalDateTime(timestamp)).toBe(new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(timestamp)))
  })

  it('aborts old list requests and ignores their late responses', async () => {
    const user = userEvent.setup()
    const pending: Array<{ resolve: (result: Page<VesselVisit>) => void; signal?: AbortSignal }> = []
    vi.mocked(listVisits).mockImplementation((_filters, options) => new Promise((resolve) => {
      pending.push({ resolve, signal: options?.signal })
    }))
    renderApp('/visits')
    await waitFor(() => expect(pending).toHaveLength(1))

    await user.selectOptions(await screen.findByRole('combobox', { name: 'Visit status' }), 'DOCKED')
    await waitFor(() => expect(pending).toHaveLength(2))
    expect(pending[0].signal?.aborted).toBe(true)
    pending[1].resolve(page([visit(93)]))
    expect(await screen.findByRole('link', { name: '93' })).toBeInTheDocument()
    pending[0].resolve(page([visit(92)]))
    await waitFor(() => expect(screen.queryByRole('link', { name: '92' })).not.toBeInTheDocument())
    expect(screen.getByRole('link', { name: '93' })).toBeInTheDocument()
  })
})
