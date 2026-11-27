import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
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
      return Promise.resolve(url.includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : response(readiness()))
    }))
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('renders reusable layout and service connectivity status', async () => {
    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Port operations, connected.' })).toBeInTheDocument()
    expect(await screen.findByText('postgresql')).toBeInTheDocument()
    expect(await screen.findByText('Connected')).toBeInTheDocument()
  })

  it('supports the system route in the shared authenticated layout', async () => {
    render(<MemoryRouter initialEntries={['/system']}><App /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Foundation services' })).toBeInTheDocument()
  })

  it('keeps dependency details from the backend readiness error envelope', async () => {
    vi.mocked(fetch).mockImplementation((input) => Promise.resolve(
      String(input).includes('/resources')
        ? response({ items: [], page: 1, page_size: 1, total: 0 })
        : response(readiness(503), 503),
    ))
    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByText('unavailable')).toBeInTheDocument()
    expect(await screen.findByText('Unavailable')).toBeInTheDocument()
  })

  it('shows an unknown route after session verification', async () => {
    render(<MemoryRouter initialEntries={['/missing']}><App /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })
})
