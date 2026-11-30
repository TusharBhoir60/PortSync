import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError, apiRequest } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'
import { getContainer, listContainers } from '../api/services/containers'
import type { ContainerRecord, Page } from '../types/api'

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

function container(id = 'MSCU1234567', changes: Partial<ContainerRecord> = {}): ContainerRecord {
  return {
    id,
    visit_id: 41,
    type: 'DRY',
    size_ft: 40,
    weight_kg: '12500.5',
    cargo_category: 'General cargo',
    origin: 'Port A',
    destination: 'Port B',
    yard_slot_id: 'YB01-02-03',
    status: 'STORED',
    clearance: 'PENDING',
    version: 3,
    ...changes,
  }
}

function page(items: ContainerRecord[], total = items.length, current = 1): Page<ContainerRecord> {
  return { items, page: current, page_size: 20, total }
}

function renderApp(route: string) {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

describe('read-only container pages', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('container-page-test-token')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
          ? response({ items: [], page: 1, page_size: 1, total: 0 })
          : response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    )))
    vi.mocked(listContainers).mockReset().mockResolvedValue(page([]))
    vi.mocked(getContainer).mockReset()
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('loads real container fields and links the related visit', async () => {
    vi.mocked(listContainers).mockResolvedValue(page([container()]))
    renderApp('/containers')

    expect(await screen.findByRole('heading', { name: 'Containers' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'MSCU1234567' })).toHaveAttribute('href', '/containers/MSCU1234567')
    expect(screen.getByText('DRY · 40 ft')).toBeInTheDocument()
    expect(screen.getByText('12500.5 kg')).toBeInTheDocument()
    expect(screen.getAllByText('STORED').length).toBeGreaterThan(0)
    expect(screen.getAllByText('PENDING').length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'Visit 41' })).toHaveAttribute('href', '/visits/41')
    expect(screen.getByText('YB01-02-03')).toBeInTheDocument()
    expect(listContainers).toHaveBeenCalledWith({ page: 1, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.queryByRole('button', { name: /create|edit|delete|clearance/i })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Containers' })).toBeInTheDocument()
  })

  it('shows an empty state when no containers match', async () => {
    vi.mocked(listContainers).mockResolvedValue(page([], 0))
    renderApp('/containers')

    expect(await screen.findByRole('heading', { name: 'No containers found' })).toBeInTheDocument()
  })

  it('shows loading while the container list request is pending', async () => {
    let resolveList!: (result: Page<ContainerRecord>) => void
    vi.mocked(listContainers).mockReturnValue(new Promise((resolve) => { resolveList = resolve }))
    renderApp('/containers')

    expect(await screen.findByText('Loading containers…')).toBeInTheDocument()
    resolveList(page([container('CNT-LOADED')]))
    expect(await screen.findByRole('link', { name: 'CNT-LOADED' })).toBeInTheDocument()
  })

  it('uses backend pagination metadata', async () => {
    const user = userEvent.setup()
    vi.mocked(listContainers).mockResolvedValueOnce(page([container('CNT-1')], 21, 1)).mockResolvedValueOnce(page([container('CNT-2')], 21, 2))
    renderApp('/containers')

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('link', { name: 'CNT-2' })).toBeInTheDocument()
    expect(listContainers).toHaveBeenNthCalledWith(2, { page: 2, page_size: 20 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('applies the supported identifier search and keeps it in the URL', async () => {
    const user = userEvent.setup()
    vi.mocked(listContainers).mockResolvedValue(page([container()]))
    renderApp('/containers?page=2')

    await screen.findByRole('heading', { name: 'Containers' })
    await user.type(screen.getByRole('searchbox', { name: 'Search container identifiers' }), 'MSC')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByRole('link', { name: 'MSCU1234567' })).toBeInTheDocument()
    expect(listContainers).toHaveBeenLastCalledWith({ page: 1, page_size: 20, search: 'MSC' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each([
    ['status', 'Status', 'MOVING', { status: 'MOVING' }],
    ['clearance', 'Clearance', 'HELD', { clearance: 'HELD' }],
    ['visit_id', 'Visit ID', '41', { visit_id: 41 }],
    ['yard_slot_id', 'Yard slot ID', 'YB01-02-03', { yard_slot_id: 'YB01-02-03' }],
  ])('filters by the supported %s parameter', async (_key, label, value, filter) => {
    const user = userEvent.setup()
    vi.mocked(listContainers).mockResolvedValue(page([container()]))
    renderApp('/containers')

    await screen.findByRole('heading', { name: 'Containers' })
    const control = screen.getByLabelText(label)
    if (control.tagName === 'SELECT') await user.selectOptions(control, value)
    else await user.type(control, value)
    await waitFor(() => expect(listContainers).toHaveBeenLastCalledWith({ page: 1, page_size: 20, ...filter }, expect.objectContaining({ signal: expect.any(AbortSignal) })))
  })

  it('shows loading and retries a failed request', async () => {
    const user = userEvent.setup()
    vi.mocked(listContainers).mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Container service unavailable', details: {} }, 500)).mockResolvedValueOnce(page([container()]))
    renderApp('/containers')

    expect(await screen.findByRole('alert')).toHaveTextContent('Container service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('link', { name: 'MSCU1234567' })).toBeInTheDocument()
  })

  it('cancels an obsolete request and ignores its late response', async () => {
    const user = userEvent.setup()
    let resolveOld!: (value: Page<ContainerRecord>) => void
    vi.mocked(listContainers).mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve })).mockResolvedValueOnce(page([container('CNT-NEW')]))
    renderApp('/containers')
    await screen.findByRole('heading', { name: 'Containers' })
    const oldSignal = vi.mocked(listContainers).mock.calls[0]?.[1]?.signal

    await user.selectOptions(await screen.findByLabelText('Status'), 'MOVING')
    expect(await screen.findByRole('link', { name: 'CNT-NEW' })).toBeInTheDocument()
    expect(oldSignal?.aborted).toBe(true)
    resolveOld(page([container('CNT-OLD')]))
    await waitFor(() => expect(screen.queryByRole('link', { name: 'CNT-OLD' })).not.toBeInTheDocument())
  })

  it('loads every detail field and displays nullable relationships honestly', async () => {
    vi.mocked(getContainer).mockResolvedValue(container('CNT-DETAIL', { visit_id: null, yard_slot_id: null, cargo_category: null, origin: null, destination: null, clearance: 'CLEARED' }))
    renderApp('/containers/CNT-DETAIL?search=CNT')

    expect(await screen.findByRole('heading', { name: 'CNT-DETAIL' })).toBeInTheDocument()
    expect(screen.getByText('40 ft')).toBeInTheDocument()
    expect(screen.getByText('12500.5 kg')).toBeInTheDocument()
    expect(screen.getByText('CLEARED')).toBeInTheDocument()
    expect(screen.getAllByText('Not recorded')).toHaveLength(3)
    expect(screen.getByText('Not linked')).toBeInTheDocument()
    expect(screen.getByText('Not assigned')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Vessel 41' })).not.toBeInTheDocument()
    expect(getContainer).toHaveBeenCalledWith('CNT-DETAIL', expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(screen.getByRole('link', { name: '← Back to containers' })).toHaveAttribute('href', '/containers')
  })

  it('navigates from the list to detail and restores URL filters on return', async () => {
    const user = userEvent.setup()
    vi.mocked(listContainers).mockResolvedValue(page([container()]))
    vi.mocked(getContainer).mockResolvedValue(container())
    renderApp('/containers?search=MSC&clearance=PENDING&page=2')

    await user.click(await screen.findByRole('link', { name: 'MSCU1234567' }))
    expect(await screen.findByRole('heading', { name: 'MSCU1234567' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: '← Back to containers' }))
    expect(await screen.findByRole('heading', { name: 'Containers' })).toBeInTheDocument()
    expect(listContainers).toHaveBeenLastCalledWith({ page: 2, page_size: 20, search: 'MSC', clearance: 'PENDING' }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows missing and forbidden detail responses', async () => {
    vi.mocked(getContainer).mockRejectedValueOnce(new ApiError({ code: 'NOT_FOUND', message: 'Container not found', details: {} }, 404))
    const first = renderApp('/containers/MISSING')
    expect(await screen.findByRole('heading', { name: 'No container record for ID MISSING' })).toBeInTheDocument()
    first.unmount()

    vi.mocked(getContainer).mockRejectedValueOnce(new ApiError({ code: 'FORBIDDEN', message: 'Container access is forbidden', details: {} }, 403))
    renderApp('/containers/RESTRICTED')
    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(getAccessToken()).toBe('container-page-test-token')
  })

  it('shows a retryable detail error and recovers', async () => {
    const user = userEvent.setup()
    vi.mocked(getContainer).mockRejectedValueOnce(new ApiError({ code: 'NETWORK_ERROR', message: 'Connection failed', details: {} }, 0)).mockResolvedValueOnce(container('CNT-RECOVERED'))
    renderApp('/containers/CNT-RECOVERED')

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the PortSync API')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('heading', { name: 'CNT-RECOVERED' })).toBeInTheDocument()
  })

  it('redirects to login and clears the token on a real 401 API response', async () => {
    vi.mocked(getContainer).mockImplementation((id, options) => apiRequest(`/containers/${id}`, options))
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => Promise.resolve(
      String(input).includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : response({ code: 'UNAUTHORIZED', message: 'Session expired', details: {} }, 401),
    ))
    renderApp('/containers/CNT-401')

    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
  })

  it('keeps clearance read-only and uses exact backend values', async () => {
    vi.mocked(listContainers).mockResolvedValue(page([container('CNT-CLEARED', { clearance: 'CLEARED' }), container('CNT-HELD', { clearance: 'HELD' })]))
    renderApp('/containers')

    expect(await screen.findByText('CLEARED')).toBeInTheDocument()
    expect(screen.getAllByText('HELD').length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: /clear|hold|approve|reject/i })).not.toBeInTheDocument()
  })
})
