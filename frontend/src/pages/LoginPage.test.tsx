import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { UNAUTHORIZED_EVENT } from '../api/client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../api/tokenStore'

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: '',
    headers: { get: () => 'application/json' },
    text: async () => payload === undefined ? '' : JSON.stringify(payload),
  } as unknown as Response
}

function protectedRouteResponse(input: RequestInfo | URL): Response {
  const url = String(input)
  if (url.includes('/auth/me')) return response({ id: 10, name: 'Test Operator', role: 'PORT_OPERATOR' })
  if (url.includes('/resources')) return response({ items: [], page: 1, page_size: 100, total: 0 })
  if (url.includes('/visits') || url.includes('/jobs')) return response({ items: [], page: 1, page_size: 5, total: 0 })
  return response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } })
}

function mockVerifiedSession() {
  vi.mocked(fetch).mockImplementation((input) => Promise.resolve(protectedRouteResponse(input)))
}

function renderApp(route = '/login') {
  return render(<MemoryRouter initialEntries={[route]}><App /></MemoryRouter>)
}

describe('login and authentication state', () => {
  beforeEach(() => {
    clearAccessToken()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('logs in through the backend and renders the protected shell', async () => {
    const user = userEvent.setup()
    vi.mocked(fetch).mockImplementation((input) => Promise.resolve(String(input).includes('/auth/login')
      ? response({ access_token: 'signed-access-token', token_type: 'bearer', expires_in: 3600 })
      : protectedRouteResponse(input)))
    renderApp()

    await user.type(screen.getByRole('textbox', { name: 'Email' }), 'operator@example.test')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery staple')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { name: 'PORT OPERATIONS CENTER' })).toBeInTheDocument()
    expect(getAccessToken()).toBe('signed-access-token')
    expect(fetch).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ email: 'operator@example.test', password: 'correct horse battery staple' }),
    }))
  })

  it('keeps evaluation sessions on REST snapshots after login, navigation and session restoration', async () => {
    const user = userEvent.setup()
    const constructSocket = vi.fn()
    vi.stubGlobal('WebSocket', class {
      constructor(url: string) { constructSocket(url) }
      close() {}
    })
    const identity = response({ id: 10, name: 'Test Operator', role: 'PORT_OPERATOR', evaluation_mvp: true })
    const evaluationFetch = (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/auth/login')) return Promise.resolve(response({ access_token: 'evaluation-test-token', token_type: 'bearer', expires_in: 3600 }))
      if (url.endsWith('/auth/me')) return Promise.resolve(identity)
      if (url.endsWith('/health/ready')) return Promise.resolve(response({
        code: 'SERVICE_UNAVAILABLE',
        details: { status: 'degraded', services: { postgresql: 'ok', redis: 'ok', mqtt: 'unavailable' } },
      }, 503))
      return Promise.resolve(protectedRouteResponse(input))
    }
    vi.mocked(fetch).mockImplementation(evaluationFetch)
    const app = renderApp()

    await user.type(screen.getByRole('textbox', { name: 'Email' }), 'operator@example.test')
    await user.type(screen.getByLabelText('Password'), 'test-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText(/Academic evaluation · Synthetic records/)).toBeInTheDocument()
    expect(screen.getByText('Resource events: Snapshot only')).toBeInTheDocument()
    expect(constructSocket).not.toHaveBeenCalled()

    const resourceRequests = () => vi.mocked(fetch).mock.calls.filter(([input]) => String(input).startsWith('/api/resources?'))
    const initialResourceRequests = resourceRequests().length
    await user.click(await screen.findByRole('button', { name: 'Refresh map resource snapshot' }))
    await waitFor(() => expect(resourceRequests()).toHaveLength(initialResourceRequests + 1))

    await user.click(screen.getByRole('button', { name: 'Open navigation menu' }))
    await user.click(screen.getByRole('link', { name: 'System' }))
    const mqtt = await screen.findByText('mqtt')
    expect(within(mqtt.closest('li')!).getByText('unavailable')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Open navigation menu' }))
    await user.click(screen.getByRole('link', { name: 'Operations Center' }))
    expect(await screen.findByText('Resource events: Snapshot only')).toBeInTheDocument()
    expect(constructSocket).not.toHaveBeenCalled()

    app.unmount()
    vi.mocked(fetch).mockClear()
    let resolveIdentity!: (result: Response) => void
    vi.mocked(fetch).mockImplementation((input) => String(input).endsWith('/auth/me')
      ? new Promise((resolve) => { resolveIdentity = resolve })
      : evaluationFetch(input))
    renderApp('/')
    expect(screen.getByText('Checking your PortSync session…')).toBeInTheDocument()
    const [identityUrl, identityOptions] = vi.mocked(fetch).mock.calls[0]
    expect(identityUrl).toBe('/api/auth/me')
    expect(new Headers(identityOptions?.headers).get('Authorization')).toBe('Bearer evaluation-test-token')
    expect(constructSocket).not.toHaveBeenCalled()

    await act(async () => { resolveIdentity(identity) })
    expect(await screen.findByText('Resource events: Snapshot only')).toBeInTheDocument()
    expect(constructSocket).not.toHaveBeenCalled()
  })

  it('shows an accessible credential error and does not keep a rejected token', async () => {
    const user = userEvent.setup()
    vi.mocked(fetch).mockResolvedValue(response({ detail: { code: 'UNAUTHENTICATED', message: 'Invalid email or password', details: {} } }, 401))
    renderApp()

    await user.type(screen.getByRole('textbox', { name: 'Email' }), 'operator@example.test')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The email or password is incorrect.')
    expect(screen.getByRole('link', { name: 'Request an account' })).toHaveAttribute('href', '/register')
    expect(getAccessToken()).toBeNull()
  })

  it('reports network failures and keeps the form available for retry', async () => {
    const user = userEvent.setup()
    vi.mocked(fetch).mockRejectedValue(new TypeError('network unavailable'))
    renderApp()

    await user.type(screen.getByRole('textbox', { name: 'Email' }), 'operator@example.test')
    await user.type(screen.getByLabelText('Password'), 'password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('PortSync could not be reached.')
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
  })

  it('shows a loading state and prevents a duplicate submission', async () => {
    const user = userEvent.setup()
    let resolveLogin!: (value: Response) => void
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/login')
      ? new Promise((resolve) => { resolveLogin = resolve })
      : Promise.resolve(protectedRouteResponse(input)))
    renderApp()

    await user.type(screen.getByRole('textbox', { name: 'Email' }), 'operator@example.test')
    await user.type(screen.getByLabelText('Password'), 'password')
    const submit = screen.getByRole('button', { name: 'Sign in' })
    await user.click(submit)
    expect(screen.getByRole('button', { name: 'Signing in…' })).toBeDisabled()
    expect(fetch).toHaveBeenCalledOnce()
    resolveLogin(response({ access_token: 'signed-token', token_type: 'bearer', expires_in: 3600 }))
    expect(await screen.findByRole('heading', { name: 'PORT OPERATIONS CENTER' })).toBeInTheDocument()
  })

  it('returns to the originally requested route after login', async () => {
    const user = userEvent.setup()
    setAccessToken('restored-session-token')
    mockVerifiedSession()
    renderApp('/system')
    expect(await screen.findByRole('heading', { name: 'Foundation services' })).toBeInTheDocument()

    // Expire the verified session, then follow the protected-route redirect.
    fireEvent(window, new Event(UNAUTHORIZED_EVENT))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument())
    vi.mocked(fetch).mockResolvedValueOnce(response({ access_token: 'new-session-token', token_type: 'bearer', expires_in: 3600 }))
    await user.type(screen.getByRole('textbox', { name: 'Email' }), 'operator@example.test')
    await user.type(screen.getByLabelText('Password'), 'password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { name: 'Foundation services' })).toBeInTheDocument()
  })

  it('validates a restored token through the authoritative current-user endpoint', async () => {
    setAccessToken('unverified-token')
    mockVerifiedSession()
    renderApp('/')

    expect(await screen.findByRole('heading', { name: 'PORT OPERATIONS CENTER' })).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith('/api/auth/me', expect.objectContaining({
      headers: expect.any(Headers),
    }))
  })

  it('handles keyboard focus and the show/hide password control', async () => {
    const user = userEvent.setup()
    renderApp()
    const email = screen.getByRole('textbox', { name: 'Email' })
    const password = screen.getByLabelText('Password')
    expect(email).toHaveAttribute('type', 'email')
    expect(email).toBeRequired()
    expect(password).toHaveAttribute('type', 'password')
    email.focus()
    await user.tab()
    expect(password).toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Show password' }))
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'text')
    expect(screen.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('keeps the login form width-safe with compact small-screen spacing', () => {
    renderApp()
    const main = screen.getByRole('main')
    const card = screen.getByRole('region', { name: 'Sign in to PortSync' })

    expect(main).toHaveClass('grid', 'px-5', 'py-10')
    expect(card).toHaveClass('w-full', 'min-w-0', 'max-w-md', 'p-5', 'sm:p-9')
    expect(screen.getByRole('textbox', { name: 'Email' })).toHaveClass('w-full')
    expect(screen.getByLabelText('Password')).toHaveClass('w-full')
    expect(screen.getByRole('button', { name: 'Sign in' })).toHaveClass('w-full')
  })

  it('logs out locally and protects unknown routes', async () => {
    const user = userEvent.setup()
    setAccessToken('valid-token')
    vi.mocked(fetch).mockResolvedValue(response({ id: 10, name: 'Test Operator', role: 'ADMIN' }))
    renderApp('/missing')
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    const requestCountBeforeLogout = vi.mocked(fetch).mock.calls.length
    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: 'Sign in to PortSync' })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
    expect(fetch).toHaveBeenCalledTimes(requestCountBeforeLogout)
  })

  it('keeps a token when restored-session verification receives 403', async () => {
    setAccessToken('still-valid-token')
    vi.mocked(fetch).mockResolvedValue(response({ code: 'FORBIDDEN', message: 'Forbidden', details: {} }, 403))
    renderApp('/')

    expect(await screen.findByRole('heading', { name: 'Session could not be verified' })).toBeInTheDocument()
    expect(getAccessToken()).toBe('still-valid-token')
    expect(screen.queryAllByRole('heading', { name: 'Sign in to PortSync' })).toHaveLength(0)
  })
})
