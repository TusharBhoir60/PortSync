import type { KeyboardEvent, PointerEvent } from 'react'
import {
  polygonPoints,
  SCHEMATIC_TRUCK_TEMPLATE,
  type SchematicTruckRecord,
  type TerminalPolygon,
} from './terminalGeometry'
import type { EquipmentControl } from './equipmentSelection'
import { RESOURCE_STATUS_COLORS, resourceStateDescription, type EquipmentResourceState } from './resourceMapping'

interface SchematicTruckProps {
  truck: SchematicTruckRecord
  selected: boolean
  resourceState: EquipmentResourceState
  onSelect: (id: SchematicTruckRecord['id'], control: EquipmentControl) => void
  instructionsId: string
}

function TruckPolygon({ geometry, className, fill }: { geometry: TerminalPolygon; className: string; fill?: string }) {
  return <polygon data-truck-part={geometry.id} points={polygonPoints(geometry)} className={className} style={fill ? { fill } : undefined} />
}

function TruckSilhouette({ statusColor }: { statusColor: string }) {
  const geometry = SCHEMATIC_TRUCK_TEMPLATE

  return (
    <g aria-hidden="true" className="pointer-events-none">
      <TruckPolygon geometry={geometry.chassis} className="fill-[#334650] stroke-[#bac7ce] stroke-[1.5]" />
      <TruckPolygon geometry={geometry.cab} className="stroke-[#c5f4ed] stroke-[1.5]" fill={statusColor} />
      <TruckPolygon geometry={geometry.windshield} className="fill-[#c5d5dc] stroke-[#526670] stroke-[1]" />
      {geometry.wheelCenters.map((wheel, index) => (
        <g key={`truck-wheel-${index}`}>
          <circle data-truck-part="truck-wheel" cx={wheel.x} cy={wheel.y} r={geometry.wheelRadius} className="fill-[#0b1117] stroke-[#a8b6bf] stroke-[1]" />
          <circle cx={wheel.x} cy={wheel.y} r={geometry.wheelHubRadius} className="fill-[#758792]" />
        </g>
      ))}
      {geometry.chassisRails.map(([start, end], index) => (
        <line key={`chassis-rail-${index}`} x1={start.x} y1={start.y} x2={end.x} y2={end.y} className="stroke-[#91a3ad] stroke-[1]" />
      ))}
    </g>
  )
}

export function SchematicTruck({ truck, selected, resourceState, onSelect, instructionsId }: SchematicTruckProps) {
  const { hitArea, selectionOutline } = SCHEMATIC_TRUCK_TEMPLATE
  const resourceStatus = resourceState.kind === 'mapped' ? resourceState.resource.status : null
  const statusColor = resourceStatus ? RESOURCE_STATUS_COLORS[resourceStatus] : '#cbd5e1'
  const statusDescription = resourceStateDescription(truck.id, resourceState)

  function handleKeyDown(event: KeyboardEvent<SVGGElement>) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect(truck.id, event.currentTarget)
    }
  }

  function handlePointerDown(event: PointerEvent<SVGGElement>) {
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // Pointer capture is optional in non-browser test environments.
    }
  }

  return (
    <g
      transform={`translate(${truck.origin.x} ${truck.origin.y})`}
      role="button"
      tabIndex={0}
      aria-label={`Select ${truck.id}`}
      aria-description={statusDescription}
      aria-pressed={selected}
      aria-describedby={instructionsId}
      data-truck-id={truck.id}
      data-resource-id={resourceState.kind === 'mapped' ? resourceState.resource.id : undefined}
      data-resource-status={resourceStatus ?? undefined}
      data-resource-state={resourceState.kind}
      className="terminal-truck-control"
      onClick={(event) => onSelect(truck.id, event.currentTarget)}
      onKeyDown={handleKeyDown}
      onPointerDown={handlePointerDown}
    >
      <rect
        x={selectionOutline.x}
        y={selectionOutline.y}
        width={selectionOutline.width}
        height={selectionOutline.height}
        rx="3"
        className="terminal-truck-selected-outline"
        aria-hidden="true"
      />
      <rect
        x={selectionOutline.x}
        y={selectionOutline.y}
        width={selectionOutline.width}
        height={selectionOutline.height}
        rx="3"
        className="terminal-truck-focus-outline"
        aria-hidden="true"
      />
      <TruckSilhouette statusColor={statusColor} />
      <text x={truck.label.offset.x} y={truck.label.offset.y} textAnchor={truck.label.anchor} className="terminal-truck-label terminal-map-micro-label fill-[#edf3f6]" aria-hidden="true">
        T{truck.id.slice(-2)}
      </text>
      <rect
        x={hitArea.x}
        y={hitArea.y}
        width={hitArea.width}
        height={hitArea.height}
        fill="transparent"
        pointerEvents="all"
        aria-hidden="true"
        data-truck-hit-area={truck.id}
      />
    </g>
  )
}
