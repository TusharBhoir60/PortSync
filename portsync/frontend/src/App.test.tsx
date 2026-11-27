import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'

describe('foundation application shell', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } }),
    }))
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
})
