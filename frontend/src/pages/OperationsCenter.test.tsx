import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ApiError } from '../api/client'
import { listEvents } from '../api/services/events'
import { listJobs } from '../api/services/jobs'
import { listResources } from '../api/services/resources'
import { listVisits } from '../api/services/visits'
import { clearAccessToken, setAccessToken } from '../api/tokenStore'
import type { JobStatus, OperationalEvent, OperationalJob, Page, PortResource, ResourceStatus, ResourceType, VesselVisit } from '../types/api'

vi.mock('../api/services/events', () => ({ listEvents: vi.fn() }))
vi.mock('../api/services/resources', () => ({ listResources: vi.fn() }))
vi.mock('../api/services/visits', () => ({ listVisits: vi.fn() }))
vi.mock('../api/services/jobs', () => ({ listJobs: vi.fn() }))

function response(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    statusText: 'OK',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

function resource(
  id: string,
  type: ResourceType,
  status: ResourceStatus,
  health_pct: string | null = null,
  fuel_pct: string | null = null,
): PortResource {
  return { id, type, status, health_pct, fuel_pct, position: null, version: 1 }
}

function event(id: number, type: string, entity_type: string, entity_id: string): OperationalEvent {
  return { id, type, entity_type, entity_id, actor_id: null, occurred_at: `2026-11-28T10:0${id}:00Z`, details: {} }
}

function visit(id: number, status: VesselVisit['status'] = 'APPROACHING'): VesselVisit {
  return {
    id,
    vessel_id: 17,
    eta: '2026-11-28T10:00:00Z',
    ata: null,
    departed_at: null,
    cargo_type: 'general',
    status,
    version: 1,
  }
}

function job(id: number, status: JobStatus = 'PENDING'): OperationalJob {
  return {
    id,
    container_id: `CNT-${id}`,
    origin: 'YARD-A',
    destination: 'GATE-1',
    release_at: '2026-11-28T10:00:00Z',
    deadline_at: '2026-11-28T11:00:00Z',
    ready_at: null,
    completed_at: null,
    status,
    version: 1,
  }
}

function page<T>(items: T[], total = items.length, pageSize = 5): Page<T> {
  return { items, page: 1, page_size: pageSize, total }
}

function renderApp() {
  return render(<MemoryRouter><App /></MemoryRouter>)
}

describe('Operations Center', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('operations-center-test-token')
    vi.stubGlobal('WebSocket', class {
      onopen: ((event: Event) => void) | null = null
      onmessage: ((event: MessageEvent) => void) | null = null
      onerror: ((event: Event) => void) | null = null
      onclose: ((event: CloseEvent) => void) | null = null
      constructor(_url: string) {}
      send(_message: string) {}
      close(_code?: number, _reason?: string) {}
    })
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => Promise.resolve(String(input).includes('/auth/me') ? response({ id: 3, name: 'Test Operator', role: 'PORT_OPERATOR' }) : response({ items: [], page: 1, page_size: 1, total: 0 }))))
    vi.mocked(listResources).mockReset().mockResolvedValue(page([], 0, 100))
    vi.mocked(listVisits).mockReset().mockResolvedValue(page([]))
    vi.mocked(listJobs).mockReset().mockResolvedValue(page([]))
    vi.mocked(listEvents).mockReset().mockResolvedValue(page([]))
  })

  afterEach(() => {
    cleanup()
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('renders the center from resource, visit, and job API responses', async () => {
    vi.mocked(listResources).mockResolvedValue(page([
      resource('B1', 'BERTH', 'FAULT', '71.2'),
      resource('C01', 'CRANE', 'FAULT'),
      resource('C02', 'CRANE', 'AVAILABLE', '98.1'),
      resource('C03', 'CRANE', 'RESERVED'),
      resource('G01', 'GATE', 'OFFLINE'),
      resource('T01', 'TRUCK', 'AVAILABLE', null, '62.5'),
      resource('T02', 'TRUCK', 'OPERATING'),
      resource('T03', 'TRUCK', 'FAULT'),
      resource('T04', 'TRUCK', 'MAINTENANCE'),
    ], 9, 100))
    vi.mocked(listVisits).mockResolvedValue(page([
      visit(41, 'APPROACHING'), visit(42, 'WAITING'), visit(43, 'DOCKED'), visit(44, 'OPERATING'),
      visit(45, 'COMPLETED'), visit(46, 'CANCELLED'),
    ], 6, 100))
    vi.mocked(listJobs).mockResolvedValue(page([
      job(51, 'PENDING'), job(52, 'PLANNED'), job(53, 'ACTIVE'), job(54, 'HELD'), job(55, 'COMPLETED'), job(56, 'CANCELLED'),
    ], 6, 100))

    renderApp()

    expect(await screen.findByRole('heading', { name: 'PORT OPERATIONS CENTER' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Visit 41' })).toHaveAttribute('href', '/visits/41')
    expect(await screen.findByRole('link', { name: 'Job 51' })).toHaveAttribute('href', '/jobs/51')
    const visitsPanel = screen.getByRole('region', { name: 'Vessel visits' })
    expect(within(visitsPanel).getByText('APPROACHING')).toBeInTheDocument()
    expect(within(visitsPanel).getByText('COMPLETED')).toBeInTheDocument()
    expect(visitsPanel).toHaveTextContent('Showing 5 of 6 visits')
    const jobsPanel = screen.getByRole('region', { name: 'Job activity' })
    expect(within(jobsPanel).getByText('PENDING')).toBeInTheDocument()
    expect(within(jobsPanel).getByText('HELD')).toBeInTheDocument()
    expect(jobsPanel).toHaveTextContent('Showing 5 of 6 jobs')
    expect(await screen.findByText(/Health: 71\.2%/)).toBeInTheDocument()
    expect(screen.getByText('Fault / offline / maintenance').parentElement).toHaveTextContent('5')
    expect(screen.getByText('B1')).toBeInTheDocument()
    expect(screen.getByText('BERTH')).toBeInTheDocument()
    expect(screen.getByText(/Health: 98\.1%/)).toBeInTheDocument()
    expect(screen.getByText(/Fuel: 62\.5%/)).toBeInTheDocument()
    expect(screen.getAllByText(/Not recorded/).length).toBeGreaterThan(0)
    const resourcePanel = screen.getByRole('region', { name: 'Resource status' })
    expect(within(resourcePanel).getAllByText('FAULT')).toHaveLength(3)
    expect(within(resourcePanel).getByText('OFFLINE')).toBeInTheDocument()
    expect(within(resourcePanel).getByText('OPERATING')).toBeInTheDocument()
    expect(screen.getByText('Showing 8 of 9 loaded records from page 1; records are ordered by resource ID.')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Available cranes' })).getByText('1')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Operating trucks' })).getByText('1')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Equipment faults' })).getByText('3')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Active vessel visits' })).getByText('4')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Pending jobs' })).getByText('1')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Recent events' })).toBeInTheDocument()
    expect(screen.getByText('No events have been recorded.')).toBeInTheDocument()
    expect(screen.getAllByText(/not real-time device telemetry/i)).toHaveLength(2)

    expect(listResources).toHaveBeenCalledWith({ page: 1, page_size: 100 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(listVisits).toHaveBeenCalledWith({ page: 1, page_size: 100 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(listJobs).toHaveBeenCalledWith({ page: 1, page_size: 100 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
    expect(listEvents).toHaveBeenCalledWith({ page: 1, page_size: 5 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('shows loading states while the three API requests are pending', async () => {
    vi.mocked(listResources).mockReturnValue(new Promise<Page<PortResource>>(() => {}))
    vi.mocked(listVisits).mockReturnValue(new Promise<Page<VesselVisit>>(() => {}))
    vi.mocked(listJobs).mockReturnValue(new Promise<Page<OperationalJob>>(() => {}))
    vi.mocked(listEvents).mockReturnValue(new Promise<Page<OperationalEvent>>(() => {}))

    renderApp()

    expect(await screen.findByText('Loading port resource status…')).toBeInTheDocument()
    expect(screen.getByText('Loading vessel activity…')).toBeInTheDocument()
    expect(screen.getByText('Loading job activity…')).toBeInTheDocument()
    expect(screen.getByText('Loading recent events…')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Available cranes' })).getByText('—')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Active vessel visits' })).getByText('—')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Pending jobs' })).getByText('—')).toBeInTheDocument()
  })

  it('handles an API error and retries only the affected section', async () => {
    const user = userEvent.setup()
    vi.mocked(listResources)
      .mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Resource service unavailable', details: {} }, 500))
      .mockResolvedValueOnce(page([resource('T02', 'TRUCK', 'AVAILABLE')], 1, 100))

    renderApp()

    expect(await screen.findAllByRole('alert')).toHaveLength(1)
    expect(screen.getByText('Resource service unavailable')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: 'Retry' })[0])
    expect(await within(screen.getByRole('region', { name: 'Resource status' })).findByText('T02')).toBeInTheDocument()
    expect(listResources).toHaveBeenCalledTimes(2)
    expect(listVisits).toHaveBeenCalledTimes(1)
    expect(listJobs).toHaveBeenCalledTimes(1)
  })

  it('shows explicit empty states without inventing resource, visit, or job records', async () => {
    renderApp()

    expect(await screen.findByText('No resource records are available.')).toBeInTheDocument()
    expect(screen.getByText('No vessel visit records are available.')).toBeInTheDocument()
    expect(screen.getByText('No job records are available.')).toBeInTheDocument()
    expect(screen.getByText('No events have been recorded.')).toBeInTheDocument()
    for (const label of ['Available cranes', 'Operating trucks', 'Equipment faults', 'Active vessel visits', 'Pending jobs']) {
      expect(within(screen.getByRole('article', { name: label })).getByText('0')).toBeInTheDocument()
    }
  })

  it('withholds KPI totals when the first API page is incomplete', async () => {
    vi.mocked(listResources).mockResolvedValue(page([resource('C01', 'CRANE', 'AVAILABLE')], 101, 100))
    vi.mocked(listVisits).mockResolvedValue(page([visit(41, 'OPERATING')], 101, 100))
    vi.mocked(listJobs).mockResolvedValue(page([job(51)], 101, 100))

    renderApp()

    await screen.findAllByText('Partial page (1 of 101 records); total unavailable.')
    const availableCranes = screen.getByRole('article', { name: 'Available cranes' })
    expect(within(availableCranes).getByText('—')).toBeInTheDocument()
    expect(availableCranes).toHaveTextContent('Partial page')
    expect(screen.getByRole('article', { name: 'Active vessel visits' })).toHaveTextContent('Partial page')
    expect(screen.getByRole('article', { name: 'Pending jobs' })).toHaveTextContent('Partial page')
    expect(screen.getByRole('region', { name: 'Vessel visits' })).toHaveTextContent('Showing 1 of 101 visits')
    expect(screen.getByRole('region', { name: 'Job activity' })).toHaveTextContent('Showing 1 of 101 jobs')
  })

  it('keeps successful source KPIs available when another source fails', async () => {
    vi.mocked(listResources).mockRejectedValue(new ApiError({ code: 'SERVER_ERROR', message: 'Resources unavailable', details: {} }, 500))
    vi.mocked(listVisits).mockResolvedValue(page([visit(41, 'DOCKED')]))
    vi.mocked(listJobs).mockResolvedValue(page([job(51), job(52, 'PLANNED')]))

    renderApp()

    await screen.findAllByText('Source request failed. Retry in the related panel.')
    expect(within(screen.getByRole('article', { name: 'Available cranes' })).getByText('—')).toBeInTheDocument()
    expect(await screen.findByRole('article', { name: 'Active vessel visits' })).toHaveTextContent('1')
    expect(await screen.findByRole('article', { name: 'Pending jobs' })).toHaveTextContent('1')
  })

  it('shows recent historical events without presenting them as active alerts', async () => {
    vi.mocked(listEvents).mockResolvedValue(page([
      event(5, 'JOB_UPDATED', 'JOB', '51'),
      event(4, 'VISIT_CANCELLED', 'VESSEL_VISIT', '42'),
      event(3, 'RESOURCE_CREATED', 'RESOURCE', 'C02'),
      event(2, 'CONTAINER_CREATED', 'CONTAINER', 'CNT-2'),
      event(1, 'JOB_CREATED', 'JOB', '49'),
    ], 8, 5))

    renderApp()

    const panel = await screen.findByRole('region', { name: 'Recent events' })
    expect(await within(panel).findByText('JOB_UPDATED')).toBeInTheDocument()
    expect(within(panel).getByText('JOB 51')).toBeInTheDocument()
    expect(within(panel).getByText('VISIT_CANCELLED')).toBeInTheDocument()
    expect(within(panel).getByText('Showing 5 of 8 historical events, newest first.')).toBeInTheDocument()
    expect(panel).toHaveTextContent('does not represent currently active alerts')
    expect(within(panel).queryByText(/severity|unread/i)).not.toBeInTheDocument()
    expect(listEvents).toHaveBeenCalledWith({ page: 1, page_size: 5 }, expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it('retries event history independently of the other operational panels', async () => {
    const user = userEvent.setup()
    vi.mocked(listEvents)
      .mockRejectedValueOnce(new ApiError({ code: 'SERVER_ERROR', message: 'Event history unavailable', details: {} }, 500))
      .mockResolvedValueOnce(page([event(1, 'JOB_CREATED', 'JOB', '51')]))

    renderApp()

    expect(await screen.findByText('Event history unavailable')).toBeInTheDocument()
    expect(within(screen.getByRole('article', { name: 'Available cranes' })).getByText('0')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: 'Retry' })[0])
    expect(await screen.findByText('JOB_CREATED')).toBeInTheDocument()
    expect(listEvents).toHaveBeenCalledTimes(2)
    expect(listResources).toHaveBeenCalledTimes(1)
    expect(listVisits).toHaveBeenCalledTimes(1)
    expect(listJobs).toHaveBeenCalledTimes(1)
  })

  it('renders resource statuses and nullable readings without coercing null to zero', async () => {
    vi.mocked(listResources).mockResolvedValue(page([
      resource('B1', 'BERTH', 'AVAILABLE', null, null),
      resource('C01', 'CRANE', 'RESERVED'),
      resource('C02', 'CRANE', 'OCCUPIED'),
      resource('C03', 'CRANE', 'OPERATING'),
      resource('C04', 'CRANE', 'FAULT'),
      resource('G01', 'GATE', 'MAINTENANCE'),
      resource('R01', 'RAIL_BAY', 'RELEASED'),
      resource('T01', 'TRUCK', 'OFFLINE'),
    ], 8, 100))

    renderApp()

    const panel = await screen.findByRole('region', { name: 'Resource status' })
    for (const status of ['AVAILABLE', 'RESERVED', 'OCCUPIED', 'OPERATING', 'FAULT', 'MAINTENANCE', 'RELEASED', 'OFFLINE']) {
      expect(await within(panel).findByText(status)).toBeInTheDocument()
    }
    expect(within(panel).getAllByText(/Health: Not recorded/)).toHaveLength(8)
    expect(within(panel).getAllByText(/Fuel: Not recorded/)).toHaveLength(8)
    expect(within(panel).queryByText('0%')).not.toBeInTheDocument()
  })

  it('uses a responsive KPI grid and omits unsupported port utilization', async () => {
    renderApp()

    const section = await screen.findByRole('region', { name: 'Current counts' })
    expect(section.querySelector('.grid')).toHaveClass('grid-cols-1', 'sm:grid-cols-2', 'xl:grid-cols-3', '2xl:grid-cols-5')
    expect(section).not.toHaveTextContent(/port utilization/i)
    const panels = ['Resource status', 'Vessel visits', 'Job activity', 'Recent events']
    for (const name of panels) {
      expect(screen.getByRole('region', { name }).className).toContain('min-w-0')
    }
    expect(section.querySelectorAll('article')).toHaveLength(5)
    expect(section.querySelector('article')).toHaveClass('min-w-0')
  })

  it('integrates the schematic without replacing existing dashboard sections', async () => {
    renderApp()

    const twinSection = await screen.findByRole('region', { name: 'Terminal schematic' })
    const schematic = within(twinSection).getByRole('group', { name: /PortSync schematic terminal layout/ })
    expect(schematic).toBeInTheDocument()
    expect(twinSection).toHaveTextContent('not georeferenced')
    for (const berth of ['BERTH-01', 'BERTH-02', 'BERTH-03', 'BERTH-04']) {
      expect(within(twinSection).getByText(berth)).toBeInTheDocument()
    }
    expect(schematic.querySelector('[data-region="schematic-vessel"]')).toHaveAttribute(
      'aria-label',
      'Schematic cargo vessel, not associated with a live visit',
    )
    expect(within(twinSection).getAllByRole('button', { name: /^Select CRANE-0[1-4]$/ })).toHaveLength(4)
    expect(within(twinSection).getByRole('status')).toHaveTextContent('No crane or truck selected · schematic positions only')
    expect(schematic.querySelectorAll('[data-yard-block]')).toHaveLength(8)
    expect(schematic.querySelectorAll('[data-slot-id]')).toHaveLength(96)
    expect(schematic.querySelectorAll('[data-truck-id]')).toHaveLength(16)
    expect(within(twinSection).getAllByRole('button', { name: /^Select TRUCK-\d{2}$/ })).toHaveLength(16)
    expect(within(twinSection).getAllByRole('button', { name: /^Select TRUCK-\d{2} from truck list$/ })).toHaveLength(16)
    expect(screen.getByRole('region', { name: 'Current counts' })).toBeInTheDocument()
    for (const name of ['Resource status', 'Vessel visits', 'Job activity', 'Recent events']) {
      expect(screen.getByRole('region', { name })).toBeInTheDocument()
    }
  })

  it('passes the existing resource page snapshot to the twin without a duplicate request', async () => {
    vi.mocked(listResources).mockResolvedValue(page([
      resource('C1', 'CRANE', 'FAULT', '72.5', null),
      resource('T01', 'TRUCK', 'OPERATING', null, '48.2'),
    ], 2, 100))

    const { container } = renderApp()
    expect(await screen.findByText(/Fetched Resource API snapshot: 2 of 20/)).toBeInTheDocument()
    const crane = await screen.findByRole('button', { name: 'Select CRANE-01' })
    const truck = screen.getByRole('button', { name: 'Select TRUCK-01' })

    expect(crane).toHaveAttribute('data-resource-id', 'C1')
    expect(crane).toHaveAttribute('data-resource-status', 'FAULT')
    expect(truck).toHaveAttribute('data-resource-id', 'T01')
    expect(truck).toHaveAttribute('data-resource-status', 'OPERATING')
    expect(container.querySelector('[data-resource-status="FAULT"]')).toBeInTheDocument()
    expect(listResources).toHaveBeenCalledTimes(1)
  })
})
