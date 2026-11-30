import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError, apiRequest } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'
import type { Page, Vessel } from '../types/api'
import { getVessel, listVessels } from '../api/services/vessels'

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
    statusText: 'OK',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

function vessel(id: number, name = `Vessel ${id}`): Vessel {
  return { id, imo: `IMO-${String(id).padStart(7, '0')}`, name }
}

function page(items: Vessel[], total = items.length, current = 1): Page<Vessel> {
  return { items, page: current, page_size: 20, total }
}

function renderApp(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

describe('read-only vessel pages', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('test-session-token')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
          ? response({ items: [], page: 1, page_size: 1, total: 0 })
          : response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    )))
    vi.mocked(listVessels).mockReset()
    vi.mocked(getVessel).mockReset()
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('loads and displays actual vessel fields from the vessels service', async () => {
    vi.mocked(listVessels).mockResolvedValue(page([vessel(17, 'MV North Star')]))
    renderApp('/vessels')

    expect(await screen.findByRole('heading', { name: 'Vessels' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: '17' })).toBeInTheDocument()
    expect(screen.getByText('IMO-0000017')).toBeInTheDocument()
    expect(screen.getByText('MV North Star')).toBeInTheDocument()
    const tableRegion = screen.getByRole('region', { name: 'Scrollable data table. Use horizontal scrolling to view all columns.' })
    expect(tableRegion).toHaveAttribute('tabindex', '0')
    expect(tableRegion).toHaveClass('overflow-x-auto', 'focus-visible:outline-2')
    expect(listVessels).toHaveBeenCalledWith({ page: 1, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.queryByRole('button', { name: /create|edit|delete/i })).not.toBeInTheDocument()
  })

  it('shows a clear empty state', async () => {
    vi.mocked(listVessels).mockResolvedValue(page([], 0))
    renderApp('/vessels')

    expect(await screen.findByRole('heading', { name: 'No vessels found' })).toBeInTheDocument()
    expect(screen.getByText('There are no registered vessels to display.')).toBeInTheDocument()
  })

  it('shows the loading state while the list request is pending', async () => {
    let resolveList!: (result: Page<Vessel>) => void
    vi.mocked(listVessels).mockReturnValue(new Promise((resolve) => { resolveList = resolve }))
    renderApp('/vessels')

    expect(await screen.findByText('Loading vessels…')).toBeInTheDocument()
    resolveList(page([vessel(18)]))
    expect(await screen.findByText('Vessel 18')).toBeInTheDocument()
  })

  it('shows API errors and retries the failed request', async () => {
    const user = userEvent.setup()
    vi.mocked(listVessels)
      .mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Vessel service unavailable', details: {} }, 500))
      .mockResolvedValueOnce(page([vessel(19)]))
    renderApp('/vessels')

    expect(await screen.findByRole('alert')).toHaveTextContent('Vessel service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Vessel 19')).toBeInTheDocument()
    expect(listVessels).toHaveBeenCalledTimes(2)
  })

  it('paginates with the backend page and page_size contract', async () => {
    const user = userEvent.setup()
    vi.mocked(listVessels)
      .mockResolvedValueOnce(page([vessel(20)], 21, 1))
      .mockResolvedValueOnce(page([vessel(21)], 21, 2))
    renderApp('/vessels')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Vessel 21')).toBeInTheDocument()
    expect(listVessels).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('filters by the backend-supported name and IMO search parameter', async () => {
    const user = userEvent.setup()
    vi.mocked(listVessels)
      .mockResolvedValueOnce(page([vessel(22)], 1))
      .mockResolvedValueOnce(page([vessel(23, 'Harbor Dawn')], 1))
    renderApp('/vessels')

    const search = await screen.findByRole('searchbox', { name: 'Search vessels by name or IMO' })
    await user.type(search, 'Harbor')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('Harbor Dawn')).toBeInTheDocument()
    expect(listVessels).toHaveBeenLastCalledWith({ page: 1, page_size: 20, search: 'Harbor' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('loads a vessel detail using the numeric route identifier', async () => {
    vi.mocked(getVessel).mockResolvedValue(vessel(24, 'MV Detail'))
    renderApp('/vessels/24')

    expect(await screen.findByRole('heading', { name: 'MV Detail' })).toBeInTheDocument()
    expect(screen.getByText('IMO-0000024')).toBeInTheDocument()
    expect(getVessel).toHaveBeenCalledWith(24, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.getByRole('link', { name: '← Back to vessels' })).toHaveAttribute('href', '/vessels')
  })

  it('shows a not-found state for a missing vessel', async () => {
    vi.mocked(getVessel).mockRejectedValue(new ApiError({ code: 'NOT_FOUND', message: 'Vessel not found', details: {} }, 404))
    renderApp('/vessels/404')

    expect(await screen.findByRole('heading', { name: 'No vessel record for ID 404' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '← Back to vessels' })).toBeInTheDocument()
  })

  it('routes an expired detail request through centralized unauthorized handling', async () => {
    vi.mocked(getVessel).mockImplementation((id, options) => apiRequest(`/vessels/${id}`, options))
    vi.mocked(fetch).mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/auth/me')) return Promise.resolve(response({ id: 1, name: 'Test Operator', role: 'PORT_OPERATOR' }))
      if (url.includes('/resources')) return Promise.resolve(response({ items: [], page: 1, page_size: 1, total: 0 }))
      if (url.includes('/vessels/29')) return Promise.resolve(response({ code: 'UNAUTHENTICATED', message: 'Expired', details: {} }, 401))
      if (url.includes('/health/ready')) return Promise.resolve(response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }))
      return Promise.resolve(response({}))
    })
    renderApp('/vessels/29')

    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
  })

  it('shows an access-denied state for a forbidden vessel detail', async () => {
    vi.mocked(getVessel).mockRejectedValue(new ApiError({ code: 'FORBIDDEN', message: 'Vessel access is forbidden', details: {} }, 403))
    renderApp('/vessels/30')

    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Vessel access is forbidden')
  })

  it('navigates from a list row to detail and preserves page and search on return', async () => {
    const user = userEvent.setup()
    vi.mocked(listVessels).mockResolvedValue(page([vessel(25, 'MV Context')], 21, 2))
    vi.mocked(getVessel).mockResolvedValue(vessel(25, 'MV Context'))
    renderApp('/vessels?page=2&search=Context')

    await user.click(await screen.findByRole('link', { name: '25' }))
    expect(await screen.findByRole('heading', { name: 'MV Context' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: '← Back to vessels' }))
    expect(await screen.findByRole('heading', { name: 'Vessels' })).toBeInTheDocument()
    await waitFor(() => expect(listVessels).toHaveBeenCalledTimes(2))
    expect(listVessels).toHaveBeenLastCalledWith({ page: 2, page_size: 20, search: 'Context' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('aborts old requests and ignores late responses after a newer search', async () => {
    const user = userEvent.setup()
    const pending: Array<{ resolve: (result: Page<Vessel>) => void; signal?: AbortSignal }> = []
    vi.mocked(listVessels).mockImplementation((_filters, options) => new Promise((resolve) => {
      pending.push({ resolve, signal: options?.signal })
    }))
    renderApp('/vessels')
    await waitFor(() => expect(pending).toHaveLength(1))

    await user.type(await screen.findByRole('searchbox', { name: 'Search vessels by name or IMO' }), 'new')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(pending).toHaveLength(2))
    expect(pending[0].signal?.aborted).toBe(true)

    pending[1].resolve(page([vessel(27, 'New Result')], 1))
    expect(await screen.findByText('New Result')).toBeInTheDocument()
    pending[0].resolve(page([vessel(26, 'Stale Result')], 1))
    await waitFor(() => expect(screen.queryByText('Stale Result')).not.toBeInTheDocument())
    expect(screen.getByText('New Result')).toBeInTheDocument()
  })

  it('shows network errors with a retry action on detail', async () => {
    const user = userEvent.setup()
    vi.mocked(getVessel)
      .mockRejectedValueOnce(new ApiError({ code: 'NETWORK_ERROR', message: 'Could not reach the PortSync API', details: {} }, 0))
      .mockResolvedValueOnce(vessel(28, 'Recovered Vessel'))
    renderApp('/vessels/28')

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the PortSync API')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('heading', { name: 'Recovered Vessel' })).toBeInTheDocument()
  })
})
