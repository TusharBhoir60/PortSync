import type { Page, PortResource, ResourceStatus, ResourceType } from '../../types/api'
import { SCHEMATIC_RESOURCE_BINDINGS } from './resourceMapping'

const RESOURCE_TYPES = new Set<ResourceType>(['BERTH', 'CRANE', 'TRUCK', 'RAIL_BAY', 'GATE'])
const RESOURCE_STATUSES = new Set<ResourceStatus>([
  'AVAILABLE', 'RESERVED', 'OCCUPIED', 'OPERATING', 'RELEASED', 'FAULT', 'MAINTENANCE', 'OFFLINE',
])
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

export interface ResourceStateDelta {
  status?: ResourceStatus
  health_pct?: number | null
  fuel_pct?: number | null
  position?: Record<string, unknown> | null
}

export interface ResourceStateEvent {
  type: 'resource.updated'
  schema_version: 1
  event_id: string
  ts: string
  data: {
    resource_id: string
    resource_type: ResourceType
    version: number
    state: ResourceStateDelta
  }
}

export interface LastResourceEvent {
  version: number
  timestamp: number
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function validNullablePercent(value: unknown): value is number | null {
  return value === null || (typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100)
}

export function parseResourceStateEvent(raw: unknown): ResourceStateEvent | null {
  let value = raw
  if (typeof raw === 'string') {
    try {
      value = JSON.parse(raw) as unknown
    } catch {
      return null
    }
  }
  if (!isRecord(value) || Object.keys(value).some((key) => !['type', 'schema_version', 'event_id', 'ts', 'data'].includes(key))) return null
  if (value.type !== 'resource.updated' || value.schema_version !== 1) return null
  if (typeof value.event_id !== 'string' || !UUID_PATTERN.test(value.event_id)) return null
  if (typeof value.ts !== 'string' || !/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(value.ts)) return null
  const timestamp = Date.parse(value.ts)
  if (!Number.isFinite(timestamp)) return null

  const data = value.data
  if (!isRecord(data) || Object.keys(data).some((key) => !['resource_id', 'resource_type', 'version', 'state'].includes(key))) return null
  if (typeof data.resource_id !== 'string' || data.resource_id.length === 0 || data.resource_id.length > 64) return null
  if (typeof data.resource_type !== 'string' || !RESOURCE_TYPES.has(data.resource_type as ResourceType)) return null
  if (!Number.isSafeInteger(data.version) || (data.version as number) < 1) return null

  const state = data.state
  if (!isRecord(state)) return null
  const stateKeys = Object.keys(state)
  if (stateKeys.length === 0 || stateKeys.some((key) => !['status', 'health_pct', 'fuel_pct', 'position'].includes(key))) return null
  if ('status' in state && (typeof state.status !== 'string' || !RESOURCE_STATUSES.has(state.status as ResourceStatus))) return null
  if ('health_pct' in state && !validNullablePercent(state.health_pct)) return null
  if ('fuel_pct' in state && !validNullablePercent(state.fuel_pct)) return null
  if ('position' in state && state.position !== null && !isRecord(state.position)) return null

  return value as unknown as ResourceStateEvent
}

function bindingFor(resourceId: string): { resourceId: string; resourceType: ResourceType } | null {
  for (const binding of Object.values(SCHEMATIC_RESOURCE_BINDINGS)) {
    if (binding.resourceId === resourceId) return binding
  }
  return null
}

export function applyResourceStateEvent(
  page: Page<PortResource>,
  event: ResourceStateEvent,
  previousEvent?: LastResourceEvent,
): { page: Page<PortResource>; accepted: boolean; lastEvent?: LastResourceEvent } {
  const binding = bindingFor(event.data.resource_id)
  if (!binding || binding.resourceType !== event.data.resource_type) return { page, accepted: false }
  const matches = page.items.filter((resource) => resource.id === event.data.resource_id)
  if (matches.length !== 1 || matches[0].type !== event.data.resource_type) return { page, accepted: false }

  const resource = matches[0]
  const timestamp = Date.parse(event.ts)
  const currentVersion = Math.max(resource.version, previousEvent?.version ?? 0)
  if (event.data.version < currentVersion) return { page, accepted: false }
  if (event.data.version === currentVersion && previousEvent && timestamp <= previousEvent.timestamp) {
    return { page, accepted: false }
  }

  const state = event.data.state
  const updated: PortResource = {
    ...resource,
    ...(Object.hasOwn(state, 'status') ? { status: state.status as ResourceStatus } : {}),
    ...(Object.hasOwn(state, 'health_pct') ? { health_pct: state.health_pct === null ? null : String(state.health_pct) } : {}),
    ...(Object.hasOwn(state, 'fuel_pct') ? { fuel_pct: state.fuel_pct === null ? null : String(state.fuel_pct) } : {}),
    ...(Object.hasOwn(state, 'position') ? { position: state.position as Record<string, unknown> | null } : {}),
    version: event.data.version,
  }
  return {
    page: { ...page, items: page.items.map((item) => item.id === resource.id ? updated : item) },
    accepted: true,
    lastEvent: { version: event.data.version, timestamp },
  }
}
