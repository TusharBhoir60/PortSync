import { act, cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { pageTitleForPath } from './components/AppLayout'
import { clearAccessToken, setAccessToken } from './api/tokenStore'

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: '',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

function readiness(status = 200) {
  return status === 200
    ? { status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }
    : { code: 'SERVICE_UNAVAILABLE', message: 'Unavailable', details: { status: 'degraded', services: { postgresql: 'ok', redis: 'unavailable', mqtt: 'ok' } } }
}

describe('authenticated foundation application shell', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('verified-by-test-backend')
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/auth/me')) return Promise.resolve(response({ id: 7, name: 'Test Operator', role: 'PORT_OPERATOR' }))
      if (url.includes('/resources')) {
        return Promise.resolve(response({ items: [], page: 1, page_size: url.includes('page_size=100') ? 100 : 1, total: 0 }))
      }
      if (url.includes('/vessels')) return Promise.resolve(response({ items: [], page: 1, page_size: 20, total: 0 }))
      if (url.includes('/visits')) return Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 }))
      if (url.includes('/jobs')) return Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 }))
      return Promise.resolve(response(readiness()))
    }))
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('renders reusable layout and service connectivity status', async () => {
    const user = userEvent.setup()
    render(<MemoryRouter><App /></MemoryRouter>)

    await user.click(await screen.findByRole('button', { name: 'Open navigation menu' }))
    expect(screen.getByLabelText('Current page')).toHaveTextContent('Operations Center')
    expect(await screen.findByRole('status', { name: 'Backend API readiness: Ready' })).toBeInTheDocument()
    const header = screen.getAllByRole('banner').find((candidate) => candidate.querySelector('[aria-label="Current page"]'))!
    expect(within(header).queryByRole('button', { name: /notification/i })).not.toBeInTheDocument()
    expect(header).not.toHaveTextContent(/port status/i)
    expect(header).not.toHaveTextContent(/operator@example/i)
    expect(await screen.findByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'PORT OPERATIONS CENTER' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Operations Center' })).toHaveAttribute('href', '/')
    expect(screen.getByRole('link', { name: 'Vessels' })).toHaveAttribute('href', '/vessels')
    expect(screen.getByRole('link', { name: 'Visits' })).toHaveAttribute('href', '/visits')
    expect(screen.getByRole('link', { name: 'Containers' })).toHaveAttribute('href', '/containers')
    expect(screen.getByRole('link', { name: 'Yard' })).toHaveAttribute('href', '/yard')
    expect(screen.getByRole('link', { name: 'Jobs' })).toHaveAttribute('href', '/jobs')
    expect(screen.getByRole('link', { name: 'Dispatches' })).toHaveAttribute('href', '/dispatches')
    expect(screen.getByRole('link', { name: 'System' })).toHaveAttribute('href', '/system')
    expect(await screen.findByText('No resource records are available.')).toBeInTheDocument()
    expect(await screen.findByText('No vessel visit records are available.')).toBeInTheDocument()
  })

  it.each([
    ['/', 'Operations Center'],
    ['/vessels', 'Vessels'],
    ['/vessels/ship-01', 'Vessel details'],
    ['/visits', 'Vessel visits'],
    ['/visits/visit-01', 'Visit details'],
    ['/containers', 'Containers'],
    ['/containers/CONT-01', 'Container details'],
    ['/yard', 'Yard slots'],
    ['/yard/B1-A01', 'Yard slot details'],
    ['/jobs', 'Jobs'],
    ['/jobs/JOB-01', 'Job details'],
    ['/dispatches', 'Dispatches'],
    ['/dispatches/DSP-01', 'Dispatch details'],
    ['/system', 'System'],
    ['/optimization', 'Optimization proposal'],
  ])('resolves page context for %s', (path, title) => {
    expect(pageTitleForPath(path)).toBe(title)
  })

  it('shows an honest unreachable API state after a network failure', async () => {
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
      ? Promise.resolve(response({ id: 7, name: 'Test Operator', role: 'PORT_OPERATOR' }))
      : String(input).includes('/health/ready')
        ? Promise.reject(new TypeError('network unavailable'))
        : Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 })))
    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByRole('status', { name: 'Backend API readiness: Unreachable' })).toBeInTheDocument()
  })

  it('shows unknown when the health endpoint returns an unrecognized payload', async () => {
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
      ? Promise.resolve(response({ id: 7, name: 'Test Operator', role: 'PORT_OPERATOR' }))
      : String(input).includes('/health/ready')
        ? Promise.resolve(response({ status: 'unknown', services: {} }))
        : Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 })))
    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByRole('status', { name: 'Backend API readiness: Unknown' })).toBeInTheDocument()
  })

  it('closes the mobile drawer after selecting a destination', async () => {
    const user = userEvent.setup()
    render(<MemoryRouter><App /></MemoryRouter>)

    await user.click(await screen.findByRole('button', { name: 'Open navigation menu' }))
    expect(screen.getByRole('button', { name: 'Close navigation menu' })).toHaveFocus()
    await user.click(screen.getByRole('link', { name: 'Vessels' }))

    expect(await screen.findByRole('heading', { name: 'Vessels' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open navigation menu' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: 'Close navigation menu' })).not.toBeInTheDocument()
  })

  it('treats the mobile drawer as modal navigation and keeps keyboard focus inside', async () => {
    const user = userEvent.setup()
    render(<MemoryRouter><App /></MemoryRouter>)

    await user.click(await screen.findByRole('button', { name: 'Open navigation menu' }))
    const dialog = screen.getByRole('dialog', { name: 'Navigation' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(dialog.contains(document.activeElement)).toBe(true)

    await user.tab({ shift: true })
    expect(screen.getByRole('button', { name: 'Collapse sidebar' })).toHaveFocus()
    await user.tab({ shift: true })
    expect(screen.getByRole('link', { name: 'PortSync home' })).toHaveFocus()
    await user.tab({ shift: true })
    expect(screen.getByRole('button', { name: 'Sign out' })).toHaveFocus()
    await user.tab()
    expect(screen.getByRole('link', { name: 'PortSync home' })).toHaveFocus()

    await user.keyboard('{Escape}')
    expect(screen.getByRole('button', { name: 'Open navigation menu' })).toHaveFocus()
    expect(screen.queryByRole('dialog', { name: 'Navigation' })).not.toBeInTheDocument()
  })

  it('keeps the shell width-safe and stacks header context before tablet layout', async () => {
    render(<MemoryRouter><App /></MemoryRouter>)
    const main = await screen.findByRole('main')
    expect(main).toHaveClass('w-full', 'min-w-0', 'px-4', 'sm:px-6', 'lg:px-8')
    expect(main.querySelector('.min-w-0.rounded-lg')).toBeInTheDocument()
    const header = screen.getAllByRole('banner').find((candidate) => candidate.querySelector('[aria-label="Current page"]'))!
    expect(header.querySelector('.flex.w-full.min-w-0')).toHaveClass('flex-col', 'sm:flex-row')
    expect(screen.getByRole('button', { name: 'Open navigation menu' }).parentElement).toHaveClass('lg:hidden')
  })

  it('highlights the matching section for nested detail routes', async () => {
    const user = userEvent.setup()
    render(<MemoryRouter initialEntries={['/vessels/vessel-1']}><App /></MemoryRouter>)

    await user.click(await screen.findByRole('button', { name: 'Open navigation menu' }))
    expect(await screen.findByRole('link', { name: 'Vessels' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Visits' })).not.toHaveAttribute('aria-current', 'page')
  })

  it('exposes the desktop sidebar collapse control and updates its accessible name', async () => {
    const user = userEvent.setup()
    render(<MemoryRouter><App /></MemoryRouter>)

    const collapseButton = await screen.findByLabelText('Collapse sidebar')
    expect(collapseButton).toHaveAttribute('aria-expanded', 'true')
    await user.click(collapseButton)
    expect(screen.getByLabelText('Expand sidebar')).toHaveAttribute('aria-expanded', 'false')
  })

  it('supports the system route in the shared authenticated layout', async () => {
    render(<MemoryRouter initialEntries={['/system']}><App /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Foundation services' })).toBeInTheDocument()
    expect(await screen.findByRole('status', { name: 'Backend API readiness: Ready' })).toBeInTheDocument()
    expect(vi.mocked(fetch).mock.calls.filter(([input]) => String(input).includes('/health/ready'))).toHaveLength(1)
  })

  it('keeps dependency details from the backend readiness error envelope', async () => {
    vi.mocked(fetch).mockImplementation((input) => Promise.resolve(
      String(input).includes('/auth/me')
        ? response({ id: 7, name: 'Test Operator', role: 'PORT_OPERATOR' })
        : String(input).includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : String(input).includes('/visits')
          ? response({ items: [], page: 1, page_size: 5, total: 0 })
          : String(input).includes('/jobs')
            ? response({ items: [], page: 1, page_size: 5, total: 0 })
            : response(readiness(503), 503),
    ))
    render(<MemoryRouter initialEntries={['/system']}><App /></MemoryRouter>)

    expect(await screen.findByRole('status', { name: 'Backend API readiness: Degraded' })).toBeInTheDocument()
    expect(await screen.findByText('unavailable')).toBeInTheDocument()
  })

  it('recovers the shell readiness state after a dependency recovers', async () => {
    vi.useFakeTimers()
    let readinessCalls = 0
    vi.mocked(fetch).mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/auth/me')) return Promise.resolve(response({ id: 7, name: 'Test Operator', role: 'PORT_OPERATOR' }))
      if (url.includes('/health/ready')) {
        readinessCalls += 1
        return Promise.resolve(readinessCalls === 1 ? response(readiness(503), 503) : response(readiness()))
      }
      if (url.includes('/resources')) return Promise.resolve(response({ items: [], page: 1, page_size: 100, total: 0 }))
      if (url.includes('/vessels')) return Promise.resolve(response({ items: [], page: 1, page_size: 20, total: 0 }))
      if (url.includes('/visits')) return Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 }))
      if (url.includes('/jobs')) return Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 }))
      return Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 }))
    })
    render(<MemoryRouter><App /></MemoryRouter>)

    await act(async () => { await Promise.resolve(); await Promise.resolve() })
    expect(screen.getByRole('status', { name: 'Backend API readiness: Degraded' })).toBeInTheDocument()
    expect(readinessCalls).toBe(1)

    await act(async () => { await vi.advanceTimersByTimeAsync(30_000) })
    expect(screen.getByRole('status', { name: 'Backend API readiness: Ready' })).toBeInTheDocument()
    expect(readinessCalls).toBe(2)
  })

  it('shows real evaluator readiness without polling idle services', async () => {
    vi.useFakeTimers()
    vi.stubEnv('VITE_EVALUATOR_API_BASE_URL', 'https://evaluation.example.test/api')
    setAccessToken('demo-token', true)
    let readinessCalls = 0
    vi.mocked(fetch).mockImplementation((input) => {
      const url = String(input)
      if (url.endsWith('/auth/me')) {
        return Promise.resolve(response({ id: -1, name: 'Academic evaluator', role: 'DEMO_VIEWER' }))
      }
      if (url.endsWith('/health/ready')) {
        readinessCalls += 1
        return Promise.resolve(response(readiness(503), 503))
      }
      return Promise.resolve(response({ items: [], page: 1, page_size: 5, total: 0 }))
    })
    render(<MemoryRouter initialEntries={['/system']}><App /></MemoryRouter>)
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    expect(screen.getAllByRole('status', { name: 'Backend API readiness: Degraded' }).length).toBeGreaterThan(0)
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000) })
    expect(readinessCalls).toBe(1)
  })

  it('shows an unknown route after session verification', async () => {
    render(<MemoryRouter initialEntries={['/missing']}><App /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })

  it('shows the optimization route and navigation to verified PORT_OPERATOR', async () => {
    vi.mocked(fetch).mockImplementation((input) => {
      if (String(input).includes('/auth/me')) return Promise.resolve(response({ id: 12, name: 'Verified operator', role: 'PORT_OPERATOR' }))
      if (String(input).includes('/jobs')) return Promise.resolve(response({ items: [], page: 1, page_size: 100, total: 0 }))
      return Promise.resolve(response(readiness()))
    })
    render(<MemoryRouter initialEntries={['/optimization']}><App /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Optimization proposal' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Optimization' })).toHaveAttribute('href', '/optimization')
  })

  it.each(['ADMIN', 'EQUIPMENT_OPERATOR', 'YARD_OPERATOR', 'CUSTOMS_DISPATCH'] as const)(
    'hides optimization navigation and denies the route for verified %s identity', async (role) => {
      vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
        ? Promise.resolve(response({ id: 13, name: 'Verified user', role }))
        : Promise.resolve(response({ items: [], page: 1, page_size: 100, total: 0 })))
      render(<MemoryRouter initialEntries={['/optimization']}><App /></MemoryRouter>)
      expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
      expect(screen.queryByRole('link', { name: 'Optimization' })).not.toBeInTheDocument()
      expect(fetch).not.toHaveBeenCalledWith('/api/jobs', expect.anything())
    },
  )

  it('does not render optimization while the current identity is loading', async () => {
    let finish!: (value: Response) => void
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
      ? new Promise((resolve) => { finish = resolve })
      : Promise.resolve(response({ items: [], page: 1, page_size: 100, total: 0 })))
    render(<MemoryRouter initialEntries={['/optimization']}><App /></MemoryRouter>)
    expect(screen.getByRole('status')).toHaveTextContent('Checking your PortSync session')
    expect(screen.queryByRole('heading', { name: 'Optimization proposal' })).not.toBeInTheDocument()
    finish(response({ id: 14, name: 'Operator', role: 'PORT_OPERATOR' }))
    expect(await screen.findByRole('heading', { name: 'Optimization proposal' })).toBeInTheDocument()
  })

  it('does not expose optimization after current-user retrieval fails', async () => {
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
      ? Promise.reject(new TypeError('identity service unavailable'))
      : Promise.resolve(response(readiness())))
    render(<MemoryRouter initialEntries={['/optimization']}><App /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Session could not be verified' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Optimization proposal' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Optimization' })).not.toBeInTheDocument()
  })
})
