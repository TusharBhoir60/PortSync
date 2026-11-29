import type { Page, PortResource, ResourceStatus, ResourceType } from '../../types/api'
import type { EquipmentSelection } from './equipmentSelection'
import type { CraneId, TruckId } from './terminalGeometry'

export type SchematicResourceId = CraneId | TruckId

export interface SchematicResourceBinding {
  resourceId: string
  resourceType: Extract<ResourceType, 'CRANE' | 'TRUCK'>
}

/** Explicit bindings follow the documented API IDs C1-C4 and T01-T16. */
export const SCHEMATIC_RESOURCE_BINDINGS: Readonly<Record<SchematicResourceId, SchematicResourceBinding>> = {
  'CRANE-01': { resourceId: 'C1', resourceType: 'CRANE' },
  'CRANE-02': { resourceId: 'C2', resourceType: 'CRANE' },
  'CRANE-03': { resourceId: 'C3', resourceType: 'CRANE' },
  'CRANE-04': { resourceId: 'C4', resourceType: 'CRANE' },
  'TRUCK-01': { resourceId: 'T01', resourceType: 'TRUCK' },
  'TRUCK-02': { resourceId: 'T02', resourceType: 'TRUCK' },
  'TRUCK-03': { resourceId: 'T03', resourceType: 'TRUCK' },
  'TRUCK-04': { resourceId: 'T04', resourceType: 'TRUCK' },
  'TRUCK-05': { resourceId: 'T05', resourceType: 'TRUCK' },
  'TRUCK-06': { resourceId: 'T06', resourceType: 'TRUCK' },
  'TRUCK-07': { resourceId: 'T07', resourceType: 'TRUCK' },
  'TRUCK-08': { resourceId: 'T08', resourceType: 'TRUCK' },
  'TRUCK-09': { resourceId: 'T09', resourceType: 'TRUCK' },
  'TRUCK-10': { resourceId: 'T10', resourceType: 'TRUCK' },
  'TRUCK-11': { resourceId: 'T11', resourceType: 'TRUCK' },
  'TRUCK-12': { resourceId: 'T12', resourceType: 'TRUCK' },
  'TRUCK-13': { resourceId: 'T13', resourceType: 'TRUCK' },
  'TRUCK-14': { resourceId: 'T14', resourceType: 'TRUCK' },
  'TRUCK-15': { resourceId: 'T15', resourceType: 'TRUCK' },
  'TRUCK-16': { resourceId: 'T16', resourceType: 'TRUCK' },
}

export interface ResourceSnapshot {
  data: Page<PortResource> | null
  loading: boolean
  error: Error | null
  refetch: () => void
}

export type EquipmentResourceState =
  | { kind: 'mapped'; binding: SchematicResourceBinding; resource: PortResource }
  | { kind: 'loading' }
  | { kind: 'api-error' }
  | { kind: 'not-connected' }
  | { kind: 'incomplete'; binding: SchematicResourceBinding }
  | { kind: 'mapping-unavailable'; binding: SchematicResourceBinding }
  | { kind: 'duplicate'; binding: SchematicResourceBinding }
  | { kind: 'type-mismatch'; binding: SchematicResourceBinding; actualType: ResourceType }

export function isCompleteResourcePage(page: Page<PortResource>): boolean {
  return page.page === 1 && page.items.length <= page.page_size && page.items.length === page.total
}

export function resolveEquipmentResource(
  equipment: EquipmentSelection,
  snapshot?: ResourceSnapshot,
): EquipmentResourceState {
  const binding = SCHEMATIC_RESOURCE_BINDINGS[equipment.id]
  if (!snapshot) return { kind: 'not-connected' }
  if (!snapshot.data) {
    if (snapshot.loading) return { kind: 'loading' }
    if (snapshot.error) return { kind: 'api-error' }
    return { kind: 'not-connected' }
  }

  const records = snapshot.data.items.filter((resource) => resource.id === binding.resourceId)
  if (records.length > 1) return { kind: 'duplicate', binding }
  if (records.length === 1) {
    const resource = records[0]
    if (resource.type !== binding.resourceType) return { kind: 'type-mismatch', binding, actualType: resource.type }
    return { kind: 'mapped', binding, resource }
  }

  return isCompleteResourcePage(snapshot.data)
    ? { kind: 'mapping-unavailable', binding }
    : { kind: 'incomplete', binding }
}

export const RESOURCE_STATUS_COLORS: Readonly<Record<ResourceStatus, string>> = {
  AVAILABLE: '#19b6a0',
  RESERVED: '#38bdf8',
  OCCUPIED: '#a78bfa',
  OPERATING: '#4ade80',
  RELEASED: '#93a4b3',
  FAULT: '#fb7185',
  MAINTENANCE: '#fbbf24',
  OFFLINE: '#64748b',
}

export function resourceStateDescription(equipmentId: SchematicResourceId, state: EquipmentResourceState): string {
  switch (state.kind) {
    case 'mapped':
      return `${equipmentId} is mapped to backend resource ${state.resource.id}, type ${state.resource.type}, status ${state.resource.status}. Schematic position only.`
    case 'loading': return `${equipmentId} resource record is loading.`
    case 'api-error': return `${equipmentId} resource status unavailable because the Resource API request failed.`
    case 'not-connected': return `${equipmentId} is not connected to a resource record.`
    case 'incomplete': return `${equipmentId} mapping is unresolved because the resource snapshot is incomplete.`
    case 'mapping-unavailable': return `${equipmentId} has no matching backend resource record ${state.binding.resourceId}.`
    case 'duplicate': return `${equipmentId} cannot be mapped because multiple backend records use ID ${state.binding.resourceId}.`
    case 'type-mismatch': return `${equipmentId} expects resource type ${state.binding.resourceType}, but ${state.binding.resourceId} has type ${state.actualType}.`
  }
}

export function isSchematicResourceId(id: string): id is SchematicResourceId {
  return Object.hasOwn(SCHEMATIC_RESOURCE_BINDINGS, id)
}
