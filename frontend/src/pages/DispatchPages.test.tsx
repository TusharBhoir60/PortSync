import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError, apiRequest } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'
import { getDispatch, listDispatches } from '../api/services/dispatches'
import type { DispatchMode, DispatchRecord, DispatchStatus, Page } from '../types/api'
import { formatLocalDateTime } from '../utils/dateTime'

vi.mock('../api/services/dispatches', () => ({
  getDispatch: vi.fn(),
  listDispatches: vi.fn(),
  createDispatch: vi.fn(),
  updateDispatch: vi.fn(),
  cancelDispatch: vi.fn(),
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

function dispatch(id = 71, changes: Partial<DispatchRecord> = {}): DispatchRecord {
  return {
    id,
    container_id: 'CNT-DISPATCH-71',
    mode: 'RAIL',
    bay_id: 'RB-07',
    destination: 'Terminal Gate West',
    planned_at: '2026-07-14T08:30:00Z',
    actual_at: null,
    status: 'PENDING',
    ...changes,
  }
}

function page(items: DispatchRecord[], total = items.length, current = 1): Page<DispatchRecord> {
  return { items, page: current, page_size: 20, total }
}

function renderApp(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

describe('read-only dispatch pages', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('dispatch-page-test-token')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
          ? response({ items: [], page: 1, page_size: 1, total: 0 })
          : response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    )))
    vi.mocked(listDispatches).mockReset().mockResolvedValue(page([]))
    vi.mocked(getDispatch).mockReset()
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('loads actual dispatch fields and links the related container', async () => {
    vi.mocked(listDispatches).mockResolvedValue(page([dispatch()]))
    renderApp('/dispatches')

    expect(await screen.findByRole('heading', { name: 'Dispatches' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: '71' })).toHaveAttribute('href', '/dispatches/71')
    expect(screen.getByRole('link', { name: 'CNT-DISPATCH-71' })).toHaveAttribute('href', '/containers/CNT-DISPATCH-71')
    expect(screen.getAllByText('RAIL').length).toBeGreaterThan(0)
    expect(screen.getByText('RB-07')).toBeInTheDocument()
    expect(screen.getByText('Terminal Gate West')).toBeInTheDocument()
    const planned = screen.getByText(formatLocalDateTime('2026-07-14T08:30:00Z'))
    expect(planned.closest('time')).toHaveAttribute('datetime', '2026-07-14T08:30:00Z')
    expect(screen.getAllByText('PENDING').length).toBeGreaterThan(0)
    expect(listDispatches).toHaveBeenCalledWith({ page: 1, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.getByRole('link', { name: 'Dispatches' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /create|edit|cancel|assign|gate|dispatch/i })).not.toBeInTheDocument()
  })

  it('shows empty results', async () => {
    renderApp('/dispatches')
    expect(await screen.findByRole('heading', { name: 'No dispatches found' })).toBeInTheDocument()
  })

  it('shows loading and retries an API failure', async () => {
    const user = userEvent.setup()
    let resolveList!: (result: Page<DispatchRecord>) => void
    vi.mocked(listDispatches).mockReturnValueOnce(new Promise((resolve) => { resolveList = resolve })).mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Dispatch service unavailable', details: {} }, 500)).mockResolvedValueOnce(page([dispatch(72)]))
    renderApp('/dispatches')

    expect(await screen.findByText('Loading dispatches…')).toBeInTheDocument()
    resolveList(page([]))
    expect(await screen.findByRole('heading', { name: 'No dispatches found' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Mode'), { target: { value: 'ROAD' } })
    expect(await screen.findByRole('alert')).toHaveTextContent('Dispatch service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('link', { name: '72' })).toBeInTheDocument()
  })

  it('paginates using backend metadata', async () => {
    const user = userEvent.setup()
    vi.mocked(listDispatches).mockResolvedValueOnce(page([dispatch(73)], 21, 1)).mockResolvedValueOnce(page([dispatch(74)], 21, 2))
    renderApp('/dispatches')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('link', { name: '74' })).toBeInTheDocument()
    expect(listDispatches).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each([
    ['status', 'Status', 'DISPATCHED' as DispatchStatus, { status: 'DISPATCHED' }],
    ['mode', 'Mode', 'ROAD' as DispatchMode, { mode: 'ROAD' }],
  ])('filters by the supported %s value', async (_key, label, value, filter) => {
    const user = userEvent.setup()
    vi.mocked(listDispatches).mockResolvedValue(page([dispatch()]))
    renderApp('/dispatches')
    await screen.findByRole('heading', { name: 'Dispatches' })

    await user.selectOptions(screen.getByLabelText(label), value)
    expect(await screen.findByRole('link', { name: '71' })).toBeInTheDocument()
    expect(listDispatches).toHaveBeenLastCalledWith({ page: 1, page_size: 20, ...filter }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each([
    ['Container ID', 'container_id', 'CNT-DISPATCH-71'],
    ['Bay ID', 'bay_id', 'RB-07'],
  ])('filters by exact %s', async (label, key, value) => {
    const user = userEvent.setup()
    vi.mocked(listDispatches).mockResolvedValue(page([dispatch()]))
    renderApp('/dispatches')
    await screen.findByRole('heading', { name: 'Dispatches' })

    await user.type(screen.getByLabelText(label), value)
    await user.click(screen.getByRole('button', { name: 'Apply reference filters' }))
    expect(await screen.findByRole('link', { name: '71' })).toBeInTheDocument()
    expect(listDispatches).toHaveBeenLastCalledWith({ page: 1, page_size: 20, [key]: value }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('cancels an obsolete request and ignores its late response', async () => {
    let resolveOld!: (result: Page<DispatchRecord>) => void
    vi.mocked(listDispatches).mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve })).mockResolvedValueOnce(page([dispatch(76)]))
    renderApp('/dispatches')
    await screen.findByRole('heading', { name: 'Dispatches' })
    const oldSignal = vi.mocked(listDispatches).mock.calls[0]?.[1]?.signal

    fireEvent.change(screen.getByLabelText('Mode'), { target: { value: 'ROAD' } })
    expect(await screen.findByRole('link', { name: '76' })).toBeInTheDocument()
    expect(oldSignal?.aborted).toBe(true)
    resolveOld(page([dispatch(75)]))
    await waitFor(() => expect(screen.queryByRole('link', { name: '75' })).not.toBeInTheDocument())
  })

  it('loads detail fields with a null bay and actual timestamp', async () => {
    vi.mocked(getDispatch).mockResolvedValue(dispatch(81, { bay_id: null, actual_at: '2026-07-14T08:45:00Z', status: 'DISPATCHED' }))
    renderApp('/dispatches/81')

    expect(await screen.findByRole('heading', { name: 'Dispatch 81' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'CNT-DISPATCH-71' })).toHaveAttribute('href', '/containers/CNT-DISPATCH-71')
    expect(screen.getByText('Not recorded')).toBeInTheDocument()
    expect(screen.getByText('Terminal Gate West')).toBeInTheDocument()
    expect(screen.getAllByText('RAIL').length).toBeGreaterThan(0)
    expect(screen.getByText('DISPATCHED')).toBeInTheDocument()
    expect(screen.getByText(formatLocalDateTime('2026-07-14T08:45:00Z'))).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /RB-07/ })).not.toBeInTheDocument()
    expect(getDispatch).toHaveBeenCalledWith(81, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows missing and forbidden records', async () => {
    vi.mocked(getDispatch).mockRejectedValueOnce(new ApiError({ code: 'NOT_FOUND', message: 'Dispatch not found', details: {} }, 404))
    const missing = renderApp('/dispatches/404')
    expect(await screen.findByRole('heading', { name: 'No dispatch record for ID 404' })).toBeInTheDocument()
    missing.unmount()

    vi.mocked(getDispatch).mockRejectedValueOnce(new ApiError({ code: 'FORBIDDEN', message: 'Dispatch access is forbidden', details: {} }, 403))
    renderApp('/dispatches/82')
    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(getAccessToken()).toBe('dispatch-page-test-token')
  })

  it('shows a retryable network error on dispatch detail', async () => {
    const user = userEvent.setup()
    vi.mocked(getDispatch).mockRejectedValueOnce(new ApiError({ code: 'NETWORK_ERROR', message: 'Connection failed', details: {} }, 0)).mockResolvedValueOnce(dispatch(85))
    renderApp('/dispatches/85')

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the PortSync API')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('heading', { name: 'Dispatch 85' })).toBeInTheDocument()
  })

  it('redirects to login and clears the token when the API returns 401', async () => {
    vi.mocked(getDispatch).mockImplementation((id, options) => apiRequest(`/dispatches/${id}`, options))
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : response({ code: 'UNAUTHORIZED', message: 'Session expired', details: {} }, 401),
    ))
    renderApp('/dispatches/83')

    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
  })

  it('preserves list filters and pagination on detail return', async () => {
    const user = userEvent.setup()
    vi.mocked(listDispatches).mockResolvedValue(page([dispatch(84)]))
    vi.mocked(getDispatch).mockResolvedValue(dispatch(84))
    renderApp('/dispatches?page=2&status=PENDING&mode=RAIL&container_id=CNT-DISPATCH-71&bay_id=RB-07')

    await user.click(await screen.findByRole('link', { name: '84' }))
    expect(await screen.findByRole('heading', { name: 'Dispatch 84' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: '← Back to dispatches' }))
    expect(await screen.findByRole('heading', { name: 'Dispatches' })).toBeInTheDocument()
    expect(listDispatches).toHaveBeenLastCalledWith({ page: 2, page_size: 20, status: 'PENDING', mode: 'RAIL', container_id: 'CNT-DISPATCH-71', bay_id: 'RB-07' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })
})
