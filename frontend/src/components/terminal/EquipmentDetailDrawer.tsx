import { useId, type RefObject } from 'react'
import { SCHEMATIC_CRANES, SCHEMATIC_TRUCKS } from './terminalGeometry'
import type { EquipmentSelection } from './equipmentSelection'
import { isCompleteResourcePage, type EquipmentResourceState, type ResourceSnapshot } from './resourceMapping'

interface EquipmentDetailDrawerProps {
  equipment: EquipmentSelection
  resourceState: EquipmentResourceState
  resourceSnapshot?: ResourceSnapshot
  academicSnapshot?: boolean
  closeButtonRef: RefObject<HTMLButtonElement | null>
  onClose: () => void
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)] gap-3 border-b border-port-border py-2.5 last:border-b-0">
      <dt className="text-xs text-port-muted">{label}</dt>
      <dd className="min-w-0 break-words text-right text-sm font-medium text-port-primary">{value}</dd>
    </div>
  )
}

function resourceStateLabel(state: EquipmentResourceState): string {
  switch (state.kind) {
    case 'mapped': return state.resource.status
    case 'loading': return 'Loading resource data'
    case 'api-error': return 'API error'
    case 'not-connected': return 'Not connected'
    case 'incomplete': return 'Incomplete resource data'
    case 'mapping-unavailable': return 'Mapping unavailable'
    case 'duplicate': return 'Duplicate mapping'
    case 'type-mismatch': return 'Resource type mismatch'
  }
}

export function EquipmentDetailDrawer({ equipment, resourceState, resourceSnapshot, academicSnapshot, closeButtonRef, onClose }: EquipmentDetailDrawerProps) {
  const id = useId()
  const titleId = `equipment-detail-title-${id}`
  const descriptionId = `equipment-detail-description-${id}`
  const isCrane = equipment.type === 'crane'
  const craneRecord = isCrane ? SCHEMATIC_CRANES.find((record) => record.id === equipment.id) : undefined
  const truckRecord = !isCrane ? SCHEMATIC_TRUCKS.find((record) => record.id === equipment.id) : undefined
  const schematicRecord = craneRecord ?? truckRecord

  if (!schematicRecord) return null

  const equipmentType = isCrane ? 'Crane' : 'Terminal truck'
  const position = `Schematic layout only · x ${schematicRecord.origin.x}, y ${schematicRecord.origin.y} layout units (not GPS)`
  const mappedResource = resourceState.kind === 'mapped' ? resourceState.resource : null
  const binding = resourceState.kind === 'mapped' ? resourceState.binding : 'binding' in resourceState ? resourceState.binding : null
  const health = mappedResource?.health_pct === null || !mappedResource ? 'Not available' : `${mappedResource.health_pct}%`
  const fuel = mappedResource?.fuel_pct === null || !mappedResource ? 'Not available' : `${mappedResource.fuel_pct}%`
  const backendPosition = !mappedResource
    ? 'Unavailable until resource mapping succeeds'
    : mappedResource.position === null
      ? 'Not recorded'
      : 'Not shown; the coordinate meaning is undocumented'
  const mappingDetail = (() => {
    switch (resourceState.kind) {
      case 'mapped': return 'Mapped by exact backend ID and resource type.'
      case 'loading': return 'The Resource API snapshot is loading.'
      case 'api-error': return 'The Resource API request failed; no current record is available.'
      case 'not-connected': return 'This map instance has no Resource API data source.'
      case 'incomplete': return `Expected ${resourceState.binding.resourceId}; the current resource page is incomplete.`
      case 'mapping-unavailable': return `No resource with expected ID ${resourceState.binding.resourceId} was found in the complete snapshot.`
      case 'duplicate': return `More than one resource with ID ${resourceState.binding.resourceId} was returned.`
      case 'type-mismatch': return `Expected ${resourceState.binding.resourceType}; received ${resourceState.actualType}.`
    }
  })()

  return (
    <aside
      role="complementary"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      data-equipment-drawer
      className="min-w-0 rounded-md border border-port-border bg-port-panel p-4 shadow-[0_12px_32px_rgb(0_0_0/0.24)] sm:p-5"
    >
      <div className="flex min-w-0 items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-port-teal">Schematic equipment</p>
          <h3 id={titleId} className="mt-1 break-words text-lg font-semibold text-port-primary">{equipment.id}</h3>
        </div>
        <button
          ref={closeButtonRef}
          type="button"
          onClick={onClose}
          aria-label="Close equipment details"
          className="inline-flex min-h-10 shrink-0 items-center justify-center rounded-sm border border-port-border bg-port-elevated px-3 text-sm font-medium text-port-primary hover:border-port-cyan hover:bg-port-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"
        >
          Close
        </button>
      </div>
      <p id={descriptionId} className="mt-3 text-xs leading-5 text-port-muted">
        {academicSnapshot
          ? 'This equipment record belongs to the synthetic academic fixture. The map shows its schematic position.'
          : 'Schematic geometry is separate from fetched resource state. Persisted state events may update displayed fields; reading provenance is not provided, and raw telemetry is not shown.'}
      </p>
      {resourceSnapshot?.loading && resourceSnapshot.data && (
        <p role="status" className="mt-2 rounded-sm border border-port-cyan/30 bg-port-cyan/5 px-3 py-2 text-xs leading-5 text-port-text-secondary">
          Refreshing the Resource API snapshot. Values shown are from the previous successful fetch.
        </p>
      )}
      {resourceSnapshot?.error && resourceSnapshot.data && (
        <p role="status" className="mt-2 rounded-sm border border-port-warning/30 bg-port-warning/5 px-3 py-2 text-xs leading-5 text-port-warning">
          Resource refresh failed. Values shown are from the previous successful fetch.
        </p>
      )}
      {resourceSnapshot?.data && !isCompleteResourcePage(resourceSnapshot.data) && (
        <p role="status" className="mt-2 rounded-sm border border-port-warning/30 bg-port-warning/5 px-3 py-2 text-xs leading-5 text-port-warning">
          Resource snapshot is incomplete. A mapped record is exact, but other resource mappings may be missing.
        </p>
      )}
      <p className="mt-2 text-xs leading-5 text-port-text-secondary">{mappingDetail}</p>
      <dl className="mt-3 border-t border-port-border">
        <DetailRow label="Equipment type" value={equipmentType} />
        {craneRecord && <DetailRow label="Schematic berth" value={craneRecord.berthId} />}
        <DetailRow label="Backend resource ID" value={mappedResource?.id ?? binding?.resourceId ?? 'Not mapped'} />
        <DetailRow label="Resource type" value={mappedResource?.type ?? binding?.resourceType ?? 'Not available'} />
        <DetailRow label="Representation" value="Schematic" />
        <DetailRow label="Operational status" value={resourceStateLabel(resourceState)} />
        <DetailRow label="Health" value={health} />
        <DetailRow label="Fuel" value={fuel} />
        <DetailRow label="Resource version" value={mappedResource ? String(mappedResource.version) : 'Not available'} />
        <DetailRow label="Schematic layout position" value={position} />
        <DetailRow label="Backend position" value={backendPosition} />
      </dl>
      {mappedResource?.position !== null && mappedResource && (
        <p className="mt-3 text-xs leading-5 text-port-muted">Backend position is omitted because the API field has no documented coordinate system. It does not change the schematic layout position.</p>
      )}
    </aside>
  )
}
