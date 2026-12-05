import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { clearAccessToken, setAccessToken } from '../api/tokenStore'
import type { UserRole } from '../types/api'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

const container = {
  id: 'TEST-01', type: 'DRY', size_ft: 20, weight_kg: '2000', visit_id: null, yard_slot_id: null,
  cargo_category: null, origin: null, destination: null, status: 'WAITING', clearance: 'PENDING', version: 1,
}

function open(path: string, role: UserRole, handle: (path: string, init: RequestInit) => Response | Promise<Response>) {
  const fetch = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost')
    if (url.pathname.endsWith('/auth/me')) return Promise.resolve(json({ id: 1, name: 'Test operator', role }))
    if (url.pathname.endsWith('/health/ready')) return Promise.resolve(json({ status: 'ok' }))
    return Promise.resolve(handle(url.pathname, init))
  })
  vi.stubGlobal('fetch', fetch)
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
  return fetch
}

const dialog = () => within(screen.getByRole('dialog'))

describe('operational management', () => {
  beforeEach(() => {
    setAccessToken('test-session')
    vi.stubGlobal('WebSocket', undefined)
    if (!HTMLDialogElement.prototype.showModal) {
      HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
      HTMLDialogElement.prototype.close = function () { this.removeAttribute('open') }
    }
  })
  afterEach(() => { cleanup(); clearAccessToken(); vi.unstubAllGlobals() })

  it('maps field errors and sends only one creation request while saving', async () => {
    const user = userEvent.setup()
    let finish!: (response: Response) => void
    const pending = new Promise<Response>(resolve => { finish = resolve })
    const fetch = open('/vessels', 'PORT_OPERATOR', (_path, init) => {
      if (init.method === 'POST') return pending
      return json({ items: [], total: 0, page: 1, page_size: 20 })
    })
    await user.click(await screen.findByRole('button', { name: 'Create vessel' }))
    await user.type(dialog().getByLabelText('IMO identifier'), 'TEST-IMO')
    await user.type(dialog().getByLabelText('Vessel name'), 'Test vessel')
    const save = dialog().getByRole('button', { name: 'Save' })
    const form = save.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
    finish(json({ code: 'VALIDATION_ERROR', message: 'Invalid record', details: {
      errors: [{ loc: ['body', 'imo'], msg: 'Check this identifier' }],
    } }, 422))
    await dialog().findByText('Check this identifier')
    expect(dialog().getByLabelText('IMO identifier')).toHaveAccessibleDescription('Check this identifier')
    expect(dialog().getByLabelText('Vessel name')).toHaveValue('Test vessel')
  })

  it('sends a clearance-only patch and reloads a stale version before another submission', async () => {
    const user = userEvent.setup()
    const writes: Array<{ version: string | null; body: unknown }> = []
    let current = container
    open('/containers/TEST-01', 'CUSTOMS_DISPATCH', (_path, init) => {
      if (init.method !== 'PATCH') return json(current)
      writes.push({ version: new Headers(init.headers).get('If-Match'), body: JSON.parse(String(init.body)) })
      if (writes.length === 1) {
        current = { ...current, version: 2 }
        return json({ code: 'STALE_VERSION', message: 'Record changed since it was read', details: { current_version: 2 } }, 409)
      }
      current = { ...current, version: 3, clearance: 'CLEARED' }
      return json(current)
    })
    const action = await screen.findByRole('button', { name: 'Change clearance' })
    expect(screen.queryByRole('button', { name: 'Edit container' })).not.toBeInTheDocument()
    await user.click(action)
    await user.selectOptions(dialog().getByLabelText('Clearance'), 'CLEARED')
    await user.click(dialog().getByRole('button', { name: 'Save' }))
    await dialog().findByRole('alert')
    expect(dialog().queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
    await user.click(dialog().getByRole('button', { name: 'Reload record' }))
    await waitFor(() => expect(action).toBeEnabled())
    await user.click(action)
    await user.selectOptions(dialog().getByLabelText('Clearance'), 'CLEARED')
    await user.click(dialog().getByRole('button', { name: 'Save' }))
    await screen.findByText('Clearance updated.')
    expect(writes).toEqual([
      { version: '"1"', body: { clearance: 'CLEARED' } },
      { version: '"2"', body: { clearance: 'CLEARED' } },
    ])
  })

  it('denies resource management to a port operator before requesting resource records', async () => {
    const fetch = open('/resources', 'PORT_OPERATOR', () => json({ items: [], total: 0 }))
    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Resources' })).not.toBeInTheDocument()
    expect(fetch.mock.calls.some(([input]) => String(input).includes('/api/resources'))).toBe(false)
  })

  it('creates a vessel, refreshes the list, and only reports a successful edit after a write', async () => {
    const user = userEvent.setup()
    const created = { id: 7, imo: 'TEST-IMO', name: 'Academic test vessel' }
    let persisted: typeof created | null = null
    const fetch = open('/vessels', 'PORT_OPERATOR', (path, init) => {
      if (init.method === 'POST') {
        expect(JSON.parse(String(init.body))).toEqual({ imo: created.imo, name: created.name })
        persisted = created
        return json(persisted, 201)
      }
      if (init.method === 'PATCH') {
        expect(path).toBe('/api/vessels/7')
        expect(JSON.parse(String(init.body))).toEqual({ name: 'Renamed vessel' })
        persisted = { ...created, name: 'Renamed vessel' }
        return json(persisted)
      }
      return path === '/api/vessels/7' ? json(persisted)
        : json({ items: persisted ? [persisted] : [], page: 1, page_size: 20, total: persisted ? 1 : 0 })
    })
    await user.click(await screen.findByRole('button', { name: 'Create vessel' }))
    await user.type(dialog().getByLabelText('IMO identifier'), created.imo)
    await user.type(dialog().getByLabelText('Vessel name'), created.name)
    await user.click(dialog().getByRole('button', { name: 'Save' }))
    await screen.findByText('Vessel created.')
    await user.click(await screen.findByRole('link', { name: '7' }))
    await user.click(await screen.findByRole('button', { name: 'Edit vessel' }))
    await user.click(dialog().getByRole('button', { name: 'Save' }))
    expect(await dialog().findByRole('alert')).toHaveTextContent('Change at least one field before saving.')
    expect(fetch.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(false)
    expect(screen.queryByText('Vessel updated.')).not.toBeInTheDocument()
    await user.clear(dialog().getByLabelText('Vessel name'))
    await user.type(dialog().getByLabelText('Vessel name'), 'Renamed vessel')
    await user.click(dialog().getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('heading', { name: 'Renamed vessel' })).toBeInTheDocument()
  })

  it('requires explicit confirmation before cancelling a visit and refreshes its historical record', async () => {
    const user = userEvent.setup()
    let cancelled = false
    const fetch = open('/visits/4', 'PORT_OPERATOR', (_path, init) => {
      if (init.method === 'DELETE') {
        expect(new Headers(init.headers).get('If-Match')).toBe('"7"')
        cancelled = true
        return new Response(null, { status: 204 })
      }
      return json({
        id: 4, vessel_id: 2, eta: '2026-12-05T17:00:00Z', ata: null, departed_at: null,
        cargo_type: null, status: cancelled ? 'CANCELLED' : 'APPROACHING', version: cancelled ? 8 : 7,
      })
    })
    const action = await screen.findByRole('button', { name: 'Cancel visit' })
    await user.click(action)
    expect(dialog().getByText(/remain in the records/)).toBeInTheDocument()
    await user.click(dialog().getByRole('button', { name: 'Close' }))
    expect(fetch.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false)
    await user.click(action)
    await user.click(dialog().getByRole('button', { name: 'Cancel visit' }))
    expect(await screen.findByText('CANCELLED', { exact: true })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel visit' })).not.toBeInTheDocument()
  })
})
