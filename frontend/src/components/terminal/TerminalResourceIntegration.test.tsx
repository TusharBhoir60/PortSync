import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Page, PortResource, ResourceStatus, ResourceType } from '../../types/api'
import { TerminalMap } from './TerminalMap'
import { RESOURCE_STATUS_COLORS, SCHEMATIC_RESOURCE_BINDINGS, type ResourceSnapshot } from './resourceMapping'
import { SCHEMATIC_CRANES, SCHEMATIC_TRUCKS } from './terminalGeometry'

afterEach(cleanup)

const statuses: ResourceStatus[] = ['AVAILABLE', 'RESERVED', 'OCCUPIED', 'OPERATING', 'RELEASED', 'FAULT', 'MAINTENANCE', 'OFFLINE']

function resource(
  id: string,
  type: ResourceType,
  status: ResourceStatus = 'AVAILABLE',
  health_pct: string | null = null,
  fuel_pct: string | null = null,
  version = 1,
  position: Record<string, unknown> | null = null,
): PortResource {
  return { id, type, status, health_pct, fuel_pct, position, version }
}

function page(items: PortResource[], total = items.length, pageSize = 100): Page<PortResource> {
  return { items, page: 1, page_size: pageSize, total }
}

function resourceSnapshot(data: Page<PortResource> | null, overrides: Partial<ResourceSnapshot> = {}): ResourceSnapshot {
  return { data, loading: false, error: null, refetch: vi.fn(), ...overrides }
}

function completeResources(): PortResource[] {
  return [
    ...statuses.slice(0, 4).map((status, index) => resource(`C${index + 1}`, 'CRANE', status, index === 0 ? '87.5' : null, null, index + 1,
      index === 0 ? { source: 'synthetic', x: 4, y: 5 } : null)),
    ...Array.from({ length: 16 }, (_, index) => resource(`T${String(index + 1).padStart(2, '0')}`, 'TRUCK', statuses[(index + 5) % statuses.length], null, index === 0 ? '64.2' : null, 20 + index,
      index === 0 ? { source: 'synthetic', x: 1, y: 2 } : null)),
  ]
}

describe('terminal Resource API integration', () => {
  it('maps every crane and truck to the exact backend ID and resource type', () => {
    const resources = completeResources()
    const { container } = render(<TerminalMap resourceSnapshot={resourceSnapshot(page(resources))} />)

    for (const [schematicId, binding] of Object.entries(SCHEMATIC_RESOURCE_BINDINGS)) {
      const equipment = container.querySelector(`[data-crane-id="${schematicId}"], [data-truck-id="${schematicId}"]`)
      expect(equipment).toHaveAttribute('data-resource-id', binding.resourceId)
      expect(equipment).toHaveAttribute('data-resource-state', 'mapped')
      expect(resources.filter((record) => record.id === binding.resourceId && record.type === binding.resourceType)).toHaveLength(1)
    }
    expect(container.querySelectorAll('[data-resource-state="mapped"]')).toHaveLength(20)
  })

  it('opens synchronized drawer details for all twenty selectable equipment items', () => {
    const resources = completeResources()
    const { container } = render(<TerminalMap resourceSnapshot={resourceSnapshot(page(resources))} />)
    const equipmentIds = [
      ...SCHEMATIC_CRANES.map(({ id }) => id),
      ...SCHEMATIC_TRUCKS.map(({ id }) => id),
    ]

    for (const schematicId of equipmentIds) {
      const binding = SCHEMATIC_RESOURCE_BINDINGS[schematicId]
      const control = container.querySelector(`[data-crane-id="${schematicId}"], [data-truck-id="${schematicId}"]`)
      expect(control).toBeInTheDocument()
      fireEvent.click(control!)

      const drawer = screen.getByRole('complementary', { name: schematicId })
      expect(within(drawer).getByText(binding.resourceId)).toBeInTheDocument()
      expect(within(drawer).getByText(binding.resourceType)).toBeInTheDocument()
      expect(control).toHaveAttribute('aria-pressed', 'true')
      expect(container.querySelectorAll('[data-crane-id][aria-pressed="true"], [data-truck-id][aria-pressed="true"]')).toHaveLength(1)
    }
  })

  it('shows exact mapped IDs and visually and accessibly exposes each supported status', () => {
    const resources = completeResources()
    const { container } = render(<TerminalMap resourceSnapshot={resourceSnapshot(page(resources))} />)

    statuses.slice(0, 4).forEach((status, index) => {
      const equipment = container.querySelector(`[data-crane-id="CRANE-0${index + 1}"]`)
      expect(equipment).toHaveAttribute('data-resource-id', `C${index + 1}`)
      expect(equipment).toHaveAttribute('data-resource-status', status)
      expect(equipment).toHaveAttribute('data-resource-state', 'mapped')
      expect(equipment).toHaveAttribute('aria-description', expect.stringContaining(status))
      expect(equipment?.querySelector('[data-structure="crane-spreader"]')).toHaveStyle({ fill: RESOURCE_STATUS_COLORS[status] })
    })
    statuses.forEach((_, index) => {
      const mappedStatus = statuses[(index + 5) % statuses.length]
      const truck = container.querySelector(`[data-truck-id="TRUCK-0${index + 1}"]`)
      expect(truck).toHaveAttribute('data-resource-status', mappedStatus)
      expect(truck?.querySelector('[data-truck-part="truck-cab"]')).toHaveStyle({ fill: RESOURCE_STATUS_COLORS[mappedStatus] })
    })
    expect(container.querySelector('[data-truck-id="TRUCK-01"]')).toHaveAttribute('data-resource-id', 'T01')
    expect(container.querySelector('[data-truck-id="TRUCK-01"]')).toHaveAttribute('data-resource-status', 'FAULT')
    expect(screen.getByText(/Fetched Resource API snapshot: 20 of 20/)).toHaveTextContent(/provenance/i)
  })

  it('shows backend measurements and version in the drawer without using backend coordinates for layout', () => {
    const resources = completeResources()
    const { container } = render(<TerminalMap resourceSnapshot={resourceSnapshot(page(resources))} />)
    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-01' }))

    let drawer = screen.getByRole('complementary', { name: 'CRANE-01' })
    expect(within(drawer).getByText('C1')).toBeInTheDocument()
    expect(within(drawer).getByText('CRANE')).toBeInTheDocument()
    expect(within(drawer).getByText('AVAILABLE')).toBeInTheDocument()
    expect(within(drawer).getByText('87.5%')).toBeInTheDocument()
    expect(within(drawer).getByText('Not available')).toBeInTheDocument()
    expect(within(drawer).getByText('1')).toBeInTheDocument()
    expect(within(drawer).getByText(/Not shown; the coordinate meaning is undocumented/i)).toBeInTheDocument()
    expect(within(drawer).getByText(/coordinate meaning is undocumented/i)).toBeInTheDocument()
    expect(container.querySelector('[data-crane-id="CRANE-01"]')).toHaveAttribute('transform', 'translate(300 0)')

    fireEvent.click(screen.getByRole('button', { name: 'Close equipment details' }))
    fireEvent.click(screen.getByRole('button', { name: 'Select TRUCK-01' }))
    drawer = screen.getByRole('complementary', { name: 'TRUCK-01' })
    expect(within(drawer).getByText('T01')).toBeInTheDocument()
    expect(within(drawer).getByText('TRUCK')).toBeInTheDocument()
    expect(within(drawer).getByText('FAULT')).toBeInTheDocument()
    expect(within(drawer).getByText('64.2%')).toBeInTheDocument()
    expect(within(drawer).getByText('20')).toBeInTheDocument()
    expect(within(drawer).getByText(/x 170, y 342 layout units/)).toBeInTheDocument()
  })

  it('preserves null health and fuel as unavailable, not zero', () => {
    render(<TerminalMap resourceSnapshot={resourceSnapshot(page(completeResources()))} />)
    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-02' }))
    const drawer = screen.getByRole('complementary', { name: 'CRANE-02' })
    expect(within(drawer).getAllByText('Not available')).toHaveLength(2)
    expect(within(drawer).queryByText('0%')).not.toBeInTheDocument()
  })

  it('keeps missing, type-mismatched, duplicate and incomplete records neutral and explicit', () => {
    const resources = [
      resource('C1', 'TRUCK'),
      resource('C2', 'CRANE'), resource('C2', 'CRANE'),
    ]
    const { container, rerender } = render(<TerminalMap resourceSnapshot={resourceSnapshot(page(resources, 22))} />)
    expect(container.querySelector('[data-crane-id="CRANE-01"]')).toHaveAttribute('data-resource-state', 'type-mismatch')
    expect(container.querySelector('[data-crane-id="CRANE-02"]')).toHaveAttribute('data-resource-state', 'duplicate')
    expect(container.querySelector('[data-crane-id="CRANE-03"]')).toHaveAttribute('data-resource-state', 'incomplete')
    expect(container.querySelector('[data-truck-id="TRUCK-01"]')).toHaveAttribute('data-resource-state', 'incomplete')
    expect(screen.getByText(/Incomplete resource snapshot: 3 of 22 records/)).toBeInTheDocument()

    rerender(<TerminalMap resourceSnapshot={resourceSnapshot(page([], 0))} />)
    expect(container.querySelector('[data-crane-id="CRANE-01"]')).toHaveAttribute('data-resource-state', 'mapping-unavailable')
    expect(container.querySelector('[data-truck-id="TRUCK-01"]')).toHaveAttribute('data-resource-state', 'mapping-unavailable')
  })

  it('distinguishes loading, API failure, and unconnected snapshots', () => {
    const { container, rerender } = render(<TerminalMap resourceSnapshot={resourceSnapshot(null, { loading: true })} />)
    expect(screen.getByText(/Loading crane and truck resource records/)).toBeInTheDocument()
    expect(container.querySelector('[data-crane-id="CRANE-01"]')).toHaveAttribute('data-resource-state', 'loading')

    rerender(<TerminalMap resourceSnapshot={resourceSnapshot(null, { error: new Error('offline') })} />)
    expect(screen.getByText(/Resource API error/)).toBeInTheDocument()
    expect(container.querySelector('[data-crane-id="CRANE-01"]')).toHaveAttribute('data-resource-state', 'api-error')

    rerender(<TerminalMap />)
    expect(screen.getByText(/not connected to this map/i)).toBeInTheDocument()
    expect(container.querySelector('[data-crane-id="CRANE-01"]')).toHaveAttribute('data-resource-state', 'not-connected')
  })

  it('reuses the supplied refresh action and retains mapped values with a stale snapshot notice after failure', () => {
    const refetch = vi.fn()
    const data = page(completeResources())
    const { rerender } = render(<TerminalMap resourceSnapshot={resourceSnapshot(data, { refetch })} />)
    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-01' }))
    fireEvent.click(screen.getByRole('button', { name: 'Refresh map resource snapshot' }))
    expect(refetch).toHaveBeenCalledOnce()

    rerender(<TerminalMap resourceSnapshot={resourceSnapshot(data, { error: new Error('refresh failed'), refetch })} />)
    const drawer = screen.getByRole('complementary', { name: 'CRANE-01' })
    expect(within(drawer).getByText('AVAILABLE')).toBeInTheDocument()
    expect(within(drawer).getByText(/previous successful fetch/i)).toBeInTheDocument()
    expect(screen.getByText(/Resource refresh failed. Showing the previous fetched resource snapshot/i)).toBeInTheDocument()

    const recovered = page(data.items.map((item) => item.id === 'C1'
      ? { ...item, status: 'FAULT' as const, health_pct: '0' }
      : item))
    rerender(<TerminalMap resourceSnapshot={resourceSnapshot(recovered, { refetch })} />)
    expect(within(screen.getByRole('complementary', { name: 'CRANE-01' })).getByText('FAULT')).toBeInTheDocument()
    expect(screen.queryByText(/Resource refresh failed/i)).not.toBeInTheDocument()
  })

  it('keeps current mapping and detail selection when refreshing with an incomplete page', () => {
    const data = page([resource('C1', 'CRANE', 'FAULT', '0', null, 7)], 26)
    const { rerender } = render(<TerminalMap resourceSnapshot={resourceSnapshot(data)} />)
    fireEvent.click(screen.getByRole('button', { name: 'Select CRANE-01' }))
    rerender(<TerminalMap resourceSnapshot={resourceSnapshot(data, { loading: true })} />)

    expect(screen.getByRole('complementary', { name: 'CRANE-01' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Select CRANE-01' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/Refreshing the Resource API snapshot/)).toBeInTheDocument()
    expect(screen.getByText('0%')).toBeInTheDocument()
    expect(screen.getByText(/Incomplete resource snapshot/)).toBeInTheDocument()
  })
})
