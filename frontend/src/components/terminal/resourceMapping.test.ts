import { describe, expect, it, vi } from 'vitest'
import type { Page, PortResource, ResourceStatus, ResourceType } from '../../types/api'
import type { EquipmentSelection } from './equipmentSelection'
import {
  RESOURCE_STATUS_COLORS,
  SCHEMATIC_RESOURCE_BINDINGS,
  isCompleteResourcePage,
  resolveEquipmentResource,
} from './resourceMapping'

function resource(id: string, type: ResourceType = 'CRANE', status: ResourceStatus = 'AVAILABLE'): PortResource {
  return { id, type, status, health_pct: null, fuel_pct: null, position: null, version: 1 }
}

function page(items: PortResource[], total = items.length, pageSize = 100): Page<PortResource> {
  return { items, page: 1, page_size: pageSize, total }
}

function snapshot(items: PortResource[], total = items.length, pageSize = 100) {
  return { data: page(items, total, pageSize), loading: false, error: null, refetch: vi.fn() }
}

describe('schematic resource mapping', () => {
  it('defines explicit one-to-one bindings to documented backend resource IDs', () => {
    const expectedBindings = {
      'CRANE-01': { resourceId: 'C1', resourceType: 'CRANE' },
      'CRANE-02': { resourceId: 'C2', resourceType: 'CRANE' },
      'CRANE-03': { resourceId: 'C3', resourceType: 'CRANE' },
      'CRANE-04': { resourceId: 'C4', resourceType: 'CRANE' },
      ...Object.fromEntries(Array.from({ length: 16 }, (_, index) => {
        const number = String(index + 1).padStart(2, '0')
        return [`TRUCK-${number}`, { resourceId: `T${number}`, resourceType: 'TRUCK' }]
      })),
    }

    expect(SCHEMATIC_RESOURCE_BINDINGS).toEqual(expectedBindings)
    expect(Object.keys(SCHEMATIC_RESOURCE_BINDINGS)).toHaveLength(20)
    expect(new Set(Object.values(SCHEMATIC_RESOURCE_BINDINGS).map(({ resourceId }) => resourceId)).size).toBe(20)
  })

  it('maps only an exact backend ID with its expected resource type', () => {
    const crane: EquipmentSelection = { type: 'crane', id: 'CRANE-01' }
    const truck: EquipmentSelection = { type: 'truck', id: 'TRUCK-01' }

    expect(resolveEquipmentResource(crane, snapshot([resource('C1')]))).toMatchObject({ kind: 'mapped', resource: { id: 'C1', type: 'CRANE' } })
    expect(resolveEquipmentResource(truck, snapshot([resource('T01', 'TRUCK')]))).toMatchObject({ kind: 'mapped', resource: { id: 'T01', type: 'TRUCK' } })
    expect(resolveEquipmentResource(crane, snapshot([resource('C1', 'TRUCK')]))).toMatchObject({ kind: 'type-mismatch', actualType: 'TRUCK' })
    expect(resolveEquipmentResource(truck, snapshot([resource('T01')]))).toMatchObject({ kind: 'type-mismatch', actualType: 'CRANE' })
    expect(resolveEquipmentResource(crane, snapshot([resource('C01')]))).toMatchObject({ kind: 'mapping-unavailable' })
  })

  it('detects duplicate IDs and distinguishes absent records from incomplete snapshots', () => {
    const crane: EquipmentSelection = { type: 'crane', id: 'CRANE-02' }
    expect(resolveEquipmentResource(crane, snapshot([resource('C2'), resource('C2')]))).toMatchObject({ kind: 'duplicate' })
    expect(resolveEquipmentResource(crane, snapshot([resource('C1')], 20))).toMatchObject({ kind: 'incomplete' })
    expect(isCompleteResourcePage(page([resource('C1')], 1, 1))).toBe(true)
    expect(isCompleteResourcePage(page([resource('C1')], 20, 1))).toBe(false)
    expect(isCompleteResourcePage({ ...page([resource('C1')], 1), page: 2 })).toBe(false)
    expect(isCompleteResourcePage({ ...page([resource('C1')], 1, 0) })).toBe(false)
  })

  it('keeps all supported resource status colors distinct', () => {
    expect(new Set(Object.values(RESOURCE_STATUS_COLORS)).size).toBe(8)
  })
})
