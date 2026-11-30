import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { clearAccessToken, setAccessToken } from '../api/tokenStore'
import type { UserAccount } from '../types/api'

function response(payload: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, statusText: '', headers: { get: () => 'application/json' }, text: async () => JSON.stringify(payload) } as unknown as Response
}

function account(overrides: Partial<UserAccount> = {}): UserAccount {
  return { id: 35, name: 'Pending Person', email: 'pending@example.test', role: null, active: false, account_status: 'PENDING', ...overrides }
}

function page(items: UserAccount[]) { return { items, page: 1, page_size: 100, total: items.length } }

function renderApp(path = '/accounts') {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
}

function shellResponse(url: string): Response | null {
  if (url.includes('/health/ready')) return response({ status: 'ok', services: { postgresql: 'ok', redis: 'ok', mqtt: 'ok' } })
  if (url.includes('/resources')) return response({ items: [], page: 1, page_size: 100, total: 0 })
  if (url.includes('/visits') || url.includes('/jobs')) return response({ items: [], page: 1, page_size: 5, total: 0 })
  return null
}

describe('administrator account management route', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('session-token')
    vi.stubGlobal('confirm', vi.fn(() => true))
    vi.stubGlobal('fetch', vi.fn())
  })
  afterEach(() => { cleanup(); clearAccessToken(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('allows only verified ADMIN identity to see the nav entry and route', async () => {
    vi.mocked(fetch).mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/auth/me')) return Promise.resolve(response({ id: 4, name: 'Admin', role: 'ADMIN' }))
      if (url.includes('/users?')) return Promise.resolve(response(page([])))
      return Promise.resolve(shellResponse(url) ?? response({}))
    })
    renderApp()
    expect(await screen.findByRole('heading', { name: 'Account management' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Account management' })).toHaveAttribute('href', '/accounts')
  })

  it.each(['PORT_OPERATOR', 'EQUIPMENT_OPERATOR', 'YARD_OPERATOR', 'CUSTOMS_DISPATCH'] as const)(
    'denies route and hides navigation for %s', async (role) => {
      vi.mocked(fetch).mockImplementation((input) => {
        const url = String(input)
        if (url.includes('/auth/me')) return Promise.resolve(response({ id: 4, name: 'User', role }))
        return Promise.resolve(shellResponse(url) ?? response({}))
      })
      renderApp()
      expect(await screen.findByRole('alert')).toHaveTextContent('verified ADMIN role')
      expect(screen.queryByRole('link', { name: 'Account management' })).not.toBeInTheDocument()
      expect(fetch).not.toHaveBeenCalledWith('/api/users?account_status=PENDING&page=1&page_size=100', expect.anything())
    },
  )

  it('lists pending users and completes approve, reject, disable, and reactivate through existing routes', async () => {
    const user = userEvent.setup()
    let records = [account(), account({ id: 36, name: 'Second Person', email: 'second@example.test' })]
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/auth/me')) return response({ id: 4, name: 'Admin', role: 'ADMIN' })
      if (url.includes('/users?')) {
        const status = new URL(url, 'http://test').searchParams.get('account_status')
        return response(page(records.filter((item) => item.account_status === status)))
      }
      const transition = url.match(/\/users\/(\d+)\/(approve|reject|deactivate|reactivate)$/)
      if (transition && init?.method === 'POST') {
        const id = Number(transition[1])
        const action = transition[2]
        records = records.map((item) => item.id !== id ? item : action === 'approve'
          ? { ...item, role: JSON.parse(String(init.body)).role, active: true, account_status: 'ACTIVE' }
          : action === 'reject' ? { ...item, active: false, account_status: 'REJECTED' }
            : action === 'deactivate' ? { ...item, active: false, account_status: 'DISABLED' }
              : { ...item, active: true, account_status: 'ACTIVE' })
        return response(records.find((item) => item.id === id))
      }
      return shellResponse(url) ?? response({})
    })
    renderApp()
    expect(await screen.findByText('pending@example.test')).toBeInTheDocument()
    expect(screen.getAllByText('PENDING').length).toBeGreaterThanOrEqual(2)
    await user.selectOptions(screen.getByLabelText('Role for Pending Person'), 'PORT_OPERATOR')
    await user.click(screen.getAllByRole('button', { name: 'Approve' })[0])
    await user.click(screen.getAllByRole('button', { name: 'Approve' })[0])
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/users/35/approve', expect.objectContaining({ method: 'POST', body: JSON.stringify({ role: 'PORT_OPERATOR' }) })))
    expect(await screen.findByText(/Account approved/)).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Filter account status'), 'ACTIVE')
    expect(await screen.findByText('PORT_OPERATOR')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Disable' }))
    expect(await screen.findByText(/Account disabled/)).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Filter account status'), 'DISABLED')
    expect(await screen.findByText('pending@example.test')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Reactivate' }))
    expect(await screen.findByText(/Account reactivated/)).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Filter account status'), 'PENDING')
    expect(await screen.findByText('second@example.test')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: 'Reject' })[0])
    expect(await screen.findByText(/Account rejected/)).toBeInTheDocument()
    expect(confirm).toHaveBeenCalledTimes(4)
  })

  it('does not allow duplicate actions and surfaces API failures', async () => {
    const user = userEvent.setup()
    let resolveAction!: (value: Response) => void
    vi.mocked(fetch).mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/auth/me')) return Promise.resolve(response({ id: 4, name: 'Admin', role: 'ADMIN' }))
      if (url.includes('/users?')) return Promise.resolve(response(page([account()])))
      if (url.endsWith('/approve')) return new Promise((resolve) => { resolveAction = resolve })
      return Promise.resolve(shellResponse(url) ?? response({}))
    })
    renderApp()
    await screen.findByText('pending@example.test')
    await user.selectOptions(screen.getByLabelText('Role for Pending Person'), 'ADMIN')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled()
    expect(vi.mocked(fetch).mock.calls.filter(([input]) => String(input).endsWith('/approve'))).toHaveLength(1)
    resolveAction(response({ code: 'CONFLICT', message: 'Account transition could not be completed', details: {} }, 409))
    expect(await screen.findByRole('alert')).toHaveTextContent('Account transition could not be completed')
  })

  it('does not grant administrator access while identity is unavailable', async () => {
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
      ? Promise.resolve(response({ code: 'SERVICE_UNAVAILABLE', message: 'Unavailable', details: {} }, 503))
      : Promise.resolve(response({})))
    renderApp()
    expect(await screen.findByRole('heading', { name: 'Session could not be verified' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Account management' })).not.toBeInTheDocument()
  })

  it('keeps the route and navigation hidden while verified identity is loading', async () => {
    let finishIdentity!: (value: Response) => void
    vi.mocked(fetch).mockImplementation((input) => String(input).includes('/auth/me')
      ? new Promise((resolve) => { finishIdentity = resolve })
      : Promise.resolve(response({ items: [], page: 1, page_size: 100, total: 0 })))
    renderApp()
    expect(screen.getByRole('status')).toHaveTextContent('Checking your PortSync session')
    expect(screen.queryByRole('heading', { name: 'Account management' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Account management' })).not.toBeInTheDocument()
    expect(vi.mocked(fetch).mock.calls.some(([input]) => String(input).includes('/users?'))).toBe(false)
    finishIdentity(response({ id: 4, name: 'Admin', role: 'ADMIN' }))
    expect(await screen.findByRole('heading', { name: 'Account management' })).toBeInTheDocument()
  })
})
