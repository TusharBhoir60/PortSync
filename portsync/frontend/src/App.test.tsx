import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'

function readinessResponse(status = 200) {
  const body = status === 200
    ? { status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }
    : {
        code: 'SERVICE_UNAVAILABLE',
        message: 'One or more dependencies are unavailable',
        details: { status: 'degraded', services: { postgresql: 'ok', redis: 'unavailable', mqtt: 'ok' } },
      }
  return {
    ok: status === 200,
    status,
    statusText: '',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(body),
  } as unknown as Response
}

describe('foundation application shell', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(readinessResponse()))
  })

  it('renders reusable layout and service connectivity status', async () => {
    render(<MemoryRouter><App /></MemoryRouter>)

    expect(screen.getByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Port operations, connected.' })).toBeInTheDocument()
    expect(await screen.findByText('postgresql')).toBeInTheDocument()
    expect(await screen.findByText('Connected')).toBeInTheDocument()
  })

  it('supports a second route in the shared layout', () => {
    render(<MemoryRouter initialEntries={['/system']}><App /></MemoryRouter>)

    expect(screen.getByRole('heading', { name: 'Foundation services' })).toBeInTheDocument()
  })

  it('keeps dependency details from the backend readiness error envelope', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(readinessResponse(503)))
    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByText('unavailable')).toBeInTheDocument()
    expect(await screen.findByText('Unavailable')).toBeInTheDocument()
  })
})
