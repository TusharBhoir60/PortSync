import type { KeyboardEvent, PointerEvent } from 'react'
import {
  polygonPoints,
  SCHEMATIC_CRANE_TEMPLATE,
  type SchematicCraneRecord,
  type TerminalPolygon,
  type TerminalSegment,
} from './terminalGeometry'
import type { EquipmentControl } from './equipmentSelection'
import { RESOURCE_STATUS_COLORS, resourceStateDescription, type EquipmentResourceState } from './resourceMapping'

interface SchematicCraneProps {
  crane: SchematicCraneRecord
  selected: boolean
  resourceState: EquipmentResourceState
  onSelect: (id: SchematicCraneRecord['id'], control: EquipmentControl) => void
  instructionsId: string
}

function LocalPolygon({ geometry, className, fill }: { geometry: TerminalPolygon; className: string; fill?: string }) {
  return <polygon data-structure={geometry.id} points={polygonPoints(geometry)} className={className} style={fill ? { fill } : undefined} />
}

function LocalLine({ segment, className, structure }: { segment: TerminalSegment; className: string; structure: string }) {
  const [from, to] = segment
  return <line data-structure={structure} x1={from.x} y1={from.y} x2={to.x} y2={to.y} className={className} />
}

function CraneStructure({ statusColor }: { statusColor: string }) {
  const geometry = SCHEMATIC_CRANE_TEMPLATE

  return (
    <g aria-hidden="true" className="pointer-events-none">
      {geometry.portalLegs.map((segment, index) => (
        <LocalLine key={`portal-leg-${index}`} segment={segment} structure="portal-leg" className="stroke-[#aab9c2] stroke-[9]" />
      ))}
      {geometry.portalBraces.map((segment, index) => (
        <LocalLine key={`portal-brace-${index}`} segment={segment} structure="portal-brace" className="stroke-[#71848f] stroke-[4]" />
      ))}
      <LocalPolygon geometry={geometry.crossbeam} className="fill-[#526570] stroke-[#c2cdd3] stroke-[2]" />
      <LocalPolygon geometry={geometry.boom} className="fill-[#4a626e] stroke-[#bac7ce] stroke-[2]" />
      {geometry.boomSupports.map((segment, index) => (
        <LocalLine key={`boom-support-${index}`} segment={segment} structure="boom-support" className="stroke-[#a6b5bd] stroke-[2]" />
      ))}
      <LocalPolygon geometry={geometry.trolley} className="fill-[#17252e] stroke-[#d1dbe0] stroke-[2]" />
      {geometry.hoistCables.map((segment, index) => (
        <LocalLine key={`hoist-cable-${index}`} segment={segment} structure="hoist-cable" className="stroke-[#d4e0e5] stroke-[2]" />
      ))}
      <LocalPolygon geometry={geometry.spreader} className="stroke-[#b6f1e9] stroke-[2]" fill={statusColor} />
      {geometry.baseFeet.map((foot) => (
        <LocalPolygon key={foot.id} geometry={foot} className="fill-[#273943] stroke-[#aab9c2] stroke-[2]" />
      ))}
    </g>
  )
}

export function SchematicCrane({ crane, selected, resourceState, onSelect, instructionsId }: SchematicCraneProps) {
  const { hitArea, outline, labelPosition } = SCHEMATIC_CRANE_TEMPLATE
  const resourceStatus = resourceState.kind === 'mapped' ? resourceState.resource.status : null
  const statusColor = resourceStatus ? RESOURCE_STATUS_COLORS[resourceStatus] : '#cbd5e1'
  const statusDescription = resourceStateDescription(crane.id, resourceState)

  function handleKeyDown(event: KeyboardEvent<SVGGElement>) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect(crane.id, event.currentTarget)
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
      transform={`translate(${crane.origin.x} ${crane.origin.y})`}
      role="button"
      tabIndex={0}
      aria-label={`Select ${crane.id}`}
      aria-description={statusDescription}
      aria-pressed={selected}
      aria-describedby={instructionsId}
      data-crane-id={crane.id}
      data-berth-id={crane.berthId}
      data-resource-id={resourceState.kind === 'mapped' ? resourceState.resource.id : undefined}
      data-resource-status={resourceStatus ?? undefined}
      data-resource-state={resourceState.kind}
      className="terminal-crane-control"
      onClick={(event) => onSelect(crane.id, event.currentTarget)}
      onKeyDown={handleKeyDown}
      onPointerDown={handlePointerDown}
    >
      <rect
        x={outline.x}
        y={outline.y}
        width={outline.width}
        height={outline.height}
        rx="4"
        className="terminal-crane-selected-outline"
        aria-hidden="true"
      />
      <rect
        x={outline.x}
        y={outline.y}
        width={outline.width}
        height={outline.height}
        rx="4"
        className="terminal-crane-focus-outline"
        aria-hidden="true"
      />
      <CraneStructure statusColor={statusColor} />
      <text
        x={labelPosition.x}
        y={labelPosition.y}
        textAnchor="middle"
        className="terminal-map-full-crane-label terminal-map-micro-label fill-[#e5edf1]"
        aria-hidden="true"
      >
        {crane.id}
      </text>
      <text
        x={labelPosition.x}
        y={labelPosition.y}
        textAnchor="middle"
        className="terminal-map-compact-crane-label fill-[#e5edf1]"
        aria-hidden="true"
      >
        C-{crane.id.slice(-2)}
      </text>
      <rect
        x={hitArea.x}
        y={hitArea.y}
        width={hitArea.width}
        height={hitArea.height}
        fill="transparent"
        pointerEvents="all"
        aria-hidden="true"
        data-crane-hit-area={crane.id}
      />
    </g>
  )
}
