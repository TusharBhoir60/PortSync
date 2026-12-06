import { memo, useCallback, useEffect, useId, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type WheelEvent as ReactWheelEvent } from 'react'
import { SchematicCrane } from './SchematicCrane'
import { SchematicTruck } from './SchematicTruck'
import { MobileTruckPicker } from './MobileTruckPicker'
import { EquipmentDetailDrawer } from './EquipmentDetailDrawer'
import type { EquipmentControl, EquipmentSelection } from './equipmentSelection'
import { isCompleteResourcePage, resolveEquipmentResource, type EquipmentResourceState, type ResourceSnapshot, type SchematicResourceId } from './resourceMapping'
import type { ResourceStreamStatus } from '../../hooks/useResourceStateStream'
import {
  INITIAL_TERMINAL_VIEWPORT,
  MAX_TERMINAL_ZOOM,
  MIN_TERMINAL_ZOOM,
  TERMINAL_VIEW_HEIGHT,
  TERMINAL_VIEW_WIDTH,
  TERMINAL_ZOOM_STEP,
  panViewportBy,
  viewportForWorldAnchor,
  viewportTransform,
  worldPointAt,
  zoomViewportAt,
  type TerminalViewport,
} from './viewport'
import {
  polygonPoints,
  QUAY_EDGE,
  QUAY_DECK,
  QUAY_FRONT_FACE,
  QUAY_SUPPORTS,
  QUAY_WEST_FACE,
  SCHEMATIC_VESSEL,
  SCHEMATIC_CRANES,
  SCHEMATIC_TRUCKS,
  TERMINAL_BERTHS,
  TERMINAL_FOOTPRINT,
  TERMINAL_VIEWBOX,
  YARD_AISLES,
  YARD_BLOCKS,
  WATER_LINES,
  WATER_REGION,
  YARD_ZONES,
  type TerminalPoint,
  type TerminalPolygon,
  type TerminalYardZone,
  type TerminalYardBlock,
  type TerminalYardAisle,
  type CraneId,
  type TruckId,
} from './terminalGeometry'

type SelectedEquipment = EquipmentSelection | null

type PointerGesture =
  | { type: 'pan'; pointerId: number; start: TerminalPoint; initialViewport: TerminalViewport; moved: boolean }
  | { type: 'pinch'; pointerIds: readonly [number, number]; startDistance: number; worldAnchor: TerminalPoint; initialViewport: TerminalViewport; moved: boolean }
  | { type: 'equipment'; pointerId: number; startClientX: number; startClientY: number; moved: boolean }

function Polygon({ geometry, className }: { geometry: TerminalPolygon; className: string }) {
  return <polygon data-region={geometry.id} points={polygonPoints(geometry)} className={className} />
}

function Line({ from, to, className }: { from: TerminalPoint; to: TerminalPoint; className: string }) {
  return <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} className={className} />
}

function WaterRegion() {
  return (
    <g aria-label="Harbor water">
      <Polygon geometry={WATER_REGION} className="fill-[#0c2431] stroke-[#294451]" />
      {WATER_LINES.map(([from, to], index) => (
        <Line key={`water-line-${index}`} from={from} to={to} className="stroke-[#25414f] stroke-[2]" />
      ))}
    </g>
  )
}

function TerminalFootprint() {
  return (
    <g aria-label="Terminal boundary">
      <Polygon geometry={TERMINAL_FOOTPRINT} className="fill-port-secondary stroke-[#485a68] stroke-[3]" />
      <path d="M1110 164v267H173l-81-80" fill="none" className="stroke-[#61717e] stroke-[2]" />
      <path d="M136 111h850" fill="none" className="stroke-[#263744] stroke-[2]" />
    </g>
  )
}

function YardZone({ zone }: { zone: TerminalYardZone }) {
  const blocks = YARD_BLOCKS.filter((block) => block.zoneId === zone.id)
  const aisles = YARD_AISLES.filter((aisle) => aisle.zoneId === zone.id)

  return (
    <g role="group" aria-label={`${zone.label} schematic yard zone`} data-yard-zone={zone.id}>
      <Polygon geometry={zone.frontFace} className="fill-[#0c161e] stroke-[#344652] stroke-[2]" />
      <Polygon geometry={zone.top} className="fill-port-panel stroke-[#536572] stroke-[2]" />
      {zone.laneLines.map(([from, to], index) => (
        <Line key={`${zone.id}-lane-${index}`} from={from} to={to} className="stroke-[#30434f] stroke-[2]" />
      ))}
      {aisles.map((aisle) => <YardAisle key={aisle.id} aisle={aisle} />)}
      {blocks.map((block) => <YardBlock key={block.id} block={block} zoneLabel={zone.label} />)}
      <text x={zone.labelPosition.x} y={zone.labelPosition.y} textAnchor="middle" className="terminal-yard-zone-label terminal-map-micro-label fill-[#b8c6d0]">
        {zone.label}
      </text>
    </g>
  )
}

function YardAisle({ aisle }: { aisle: TerminalYardAisle }) {
  return (
    <g role="group" aria-label="Schematic central access aisle" data-yard-aisle={aisle.id}>
      <polygon
        points={polygonPoints(aisle.boundary)}
        className="fill-[#101922] stroke-[#435560] stroke-[1]"
        strokeDasharray="5 4"
        aria-hidden="true"
      />
      <Line from={aisle.centerLine[0]} to={aisle.centerLine[1]} className="stroke-[#617580] stroke-[1]" />
    </g>
  )
}

function YardSlotGrid({ block }: { block: TerminalYardBlock }) {
  return (
    <g aria-hidden="true" className="yard-slot-grid">
      {block.slots.map((slot) => (
        <polygon
          key={slot.id}
          data-slot-id={slot.id}
          points={polygonPoints(slot.boundary)}
          className="terminal-yard-slot"
          fill="none"
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </g>
  )
}

function YardBlock({ block, zoneLabel }: { block: TerminalYardBlock; zoneLabel: string }) {
  const compactId = block.id.replace('YARD-', '')

  return (
    <g
      role="group"
      aria-label={`${block.id}, schematic storage block in ${zoneLabel}, ${block.rows} rows by ${block.columns} columns; schematic capacity layout only, no inventory data`}
      data-yard-block={block.id}
      data-yard-zone={block.zoneId}
    >
      <polygon
        data-yard-block-boundary={block.id}
        points={polygonPoints(block.boundary)}
        className="fill-[#172630] stroke-[#71828c] stroke-[1.5]"
      />
      <YardSlotGrid block={block} />
      <text
        x={block.labelPosition.x}
        y={block.labelPosition.y}
        textAnchor="middle"
        className="terminal-yard-full-block-label fill-[#dce5ea]"
        aria-hidden="true"
      >
        {block.id}
      </text>
      <text
        x={block.labelPosition.x}
        y={block.labelPosition.y}
        textAnchor="middle"
        className="terminal-yard-compact-block-label fill-[#dce5ea]"
        aria-hidden="true"
      >
        {compactId}
      </text>
    </g>
  )
}

function YardLayer() {
  return <g aria-label="Planned yard areas">{YARD_ZONES.map((zone) => <YardZone key={zone.id} zone={zone} />)}</g>
}

function QuayStructure() {
  return (
    <g aria-label="Quay boundary and structure">
      <Polygon geometry={QUAY_WEST_FACE} className="fill-[#15212a] stroke-[#687986] stroke-[2]" />
      <Polygon geometry={QUAY_FRONT_FACE} className="fill-[#111b23] stroke-[#687986] stroke-[2]" />
      {QUAY_SUPPORTS.map((support) => <Polygon key={support.id} geometry={support} className="fill-[#17252f] stroke-[#344955] stroke-[1.5]" />)}
      <Polygon geometry={QUAY_DECK} className="fill-[#33434f] stroke-[#91a0aa] stroke-[3]" />
      <Line from={QUAY_EDGE[0]} to={QUAY_EDGE[1]} className="stroke-[#c0ccd3] stroke-[3]" />
      <text x="650" y="495" textAnchor="middle" className="terminal-map-label fill-[#f0f4f6]">QUAY</text>
    </g>
  )
}

function BerthLayer() {
  return (
    <g role="group" aria-label="Four schematic berth regions">
      {TERMINAL_BERTHS.map((berth) => (
        <g key={berth.id} role="group" aria-label={`Schematic ${berth.id} region`} data-berth={berth.id}>
          <Polygon geometry={berth.boundary} className="fill-[#102a36] stroke-[#78919d] stroke-[2]" />
          <text
            x={berth.labelPosition.x}
            y={berth.labelPosition.y}
            textAnchor="middle"
            className="terminal-map-full-berth-label terminal-map-micro-label fill-[#d5e2e8]"
          >
            {berth.id}
          </text>
          <text
            x={berth.labelPosition.x}
            y={berth.labelPosition.y}
            textAnchor="middle"
            className="terminal-map-compact-berth-label fill-[#d5e2e8]"
            aria-hidden="true"
          >
            B-{berth.id.slice(-2)}
          </text>
        </g>
      ))}
    </g>
  )
}

function SchematicVessel() {
  return (
    <g role="group" aria-label="Schematic cargo vessel, not associated with a live visit" data-region="schematic-vessel">
      <Polygon geometry={SCHEMATIC_VESSEL.hull} className="fill-[#102b39] stroke-[#81a0ae] stroke-[3]" />
      <Polygon geometry={SCHEMATIC_VESSEL.deck} className="fill-[#244452] stroke-[#a2b5be] stroke-[2]" />
      {SCHEMATIC_VESSEL.deckSections.map((section, index) => (
        <Polygon
          key={section.id}
          geometry={section}
          className={index < 3 ? 'fill-[#3a5965] stroke-[#9aadb6] stroke-[1.5]' : 'fill-[#304c59] stroke-[#8299a4] stroke-[1.5]'}
        />
      ))}
      <Polygon geometry={SCHEMATIC_VESSEL.bridge} className="fill-[#d4dce0] stroke-[#8299a4] stroke-[1.5]" />
    </g>
  )
}

function CraneLayer({
  selectedEquipment,
  resourceStates,
  onSelect,
  instructionsId,
}: {
  selectedEquipment: SelectedEquipment
  resourceStates: ReadonlyMap<SchematicResourceId, EquipmentResourceState>
  onSelect: (id: CraneId, control: EquipmentControl) => void
  instructionsId: string
}) {
  return (
    <g role="group" aria-label="Four schematic ship-to-shore cranes">
      {SCHEMATIC_CRANES.map((crane) => (
        <SchematicCrane
          key={crane.id}
          crane={crane}
          selected={selectedEquipment?.type === 'crane' && selectedEquipment.id === crane.id}
          resourceState={resourceStates.get(crane.id)!}
          onSelect={onSelect}
          instructionsId={instructionsId}
        />
      ))}
    </g>
  )
}

function TruckLayer({
  selectedEquipment,
  resourceStates,
  onSelect,
  instructionsId,
}: {
  selectedEquipment: SelectedEquipment
  resourceStates: ReadonlyMap<SchematicResourceId, EquipmentResourceState>
  onSelect: (id: TruckId, control: EquipmentControl) => void
  instructionsId: string
}) {
  return (
    <g role="group" aria-label="Sixteen schematic terminal trucks">
      {SCHEMATIC_TRUCKS.map((truck) => (
        <SchematicTruck
          key={truck.id}
          truck={truck}
          selected={selectedEquipment?.type === 'truck' && selectedEquipment.id === truck.id}
          resourceState={resourceStates.get(truck.id)!}
          onSelect={onSelect}
          instructionsId={instructionsId}
        />
      ))}
    </g>
  )
}

const TerminalLayers = memo(function TerminalLayers({
  selectedEquipment,
  resourceStates,
  onSelectCrane,
  onSelectTruck,
  instructionsId,
}: {
  selectedEquipment: SelectedEquipment
  resourceStates: ReadonlyMap<SchematicResourceId, EquipmentResourceState>
  onSelectCrane: (id: CraneId, control: EquipmentControl) => void
  onSelectTruck: (id: TruckId, control: EquipmentControl) => void
  instructionsId: string
}) {
  return (
    <>
      <WaterRegion />
      <BerthLayer />
      <TerminalFootprint />
      <YardLayer />
      <QuayStructure />
      <SchematicVessel />
      <CraneLayer selectedEquipment={selectedEquipment} resourceStates={resourceStates} onSelect={onSelectCrane} instructionsId={instructionsId} />
      <TruckLayer selectedEquipment={selectedEquipment} resourceStates={resourceStates} onSelect={onSelectTruck} instructionsId={instructionsId} />
      <text x="974" y="604" textAnchor="middle" className="terminal-map-label fill-[#c0d0da]">WATER</text>
      <text x="990" y="157" textAnchor="middle" className="terminal-map-micro-label fill-[#93a4b3]">BOUNDARY</text>
    </>
  )
})

function midpoint(first: TerminalPoint, second: TerminalPoint): TerminalPoint {
  return { x: (first.x + second.x) / 2, y: (first.y + second.y) / 2 }
}

function distance(first: TerminalPoint, second: TerminalPoint): number {
  return Math.hypot(first.x - second.x, first.y - second.y)
}

function resourceSnapshotMessage(snapshot: ResourceSnapshot | undefined, mappedCount: number, connectionStatus: ResourceStreamStatus): string {
  if (!snapshot) return 'Resource records are not connected to this map.'
  if (!snapshot.data) {
    if (snapshot.loading) return 'Loading crane and truck resource records…'
    if (snapshot.error) return 'Resource API error. Equipment status and measurements are unavailable.'
    return 'Resource records are not connected to this map.'
  }
  if (!isCompleteResourcePage(snapshot.data)) {
    const incomplete = `Incomplete resource snapshot: ${snapshot.data.items.length} of ${snapshot.data.total} records loaded from page 1. Missing mappings may be on later pages.`
    if (snapshot.loading) return `Refreshing resource snapshot. Showing previous records. ${incomplete}`
    if (snapshot.error) return `Resource refresh failed. Showing the previous fetched resource snapshot. ${incomplete}`
    return incomplete
  }
  if (snapshot.loading) return 'Refreshing resource snapshot. Showing previously fetched records until it completes.'
  if (snapshot.error) return 'Resource refresh failed. Showing the previous fetched resource snapshot.'
  if (connectionStatus === 'snapshot') {
    return `Academic snapshot: ${mappedCount} of 20 schematic cranes and trucks are mapped to synthetic resource records.`
  }
  const streamNote = connectionStatus === 'live'
    ? 'Persisted resource state may update over the authenticated event stream.'
    : `Resource event stream is ${connectionStatus}; values remain the last fetched or received persisted state.`
  return `Fetched Resource API snapshot: ${mappedCount} of 20 schematic cranes and trucks are mapped. ${streamNote} Reading provenance is not provided; raw live telemetry is not shown.`
}

export function TerminalMap({
  resourceSnapshot,
  resourceConnectionStatus = 'disconnected',
}: {
  resourceSnapshot?: ResourceSnapshot
  resourceConnectionStatus?: ResourceStreamStatus
}) {
  const id = useId()
  const clipId = `terminal-map-clip-${id.replaceAll(':', '')}`
  const titleId = `terminal-map-title-${id}`
  const descriptionId = `terminal-map-description-${id}`
  const equipmentInstructionsId = `terminal-map-equipment-instructions-${id}`
  const [selectedEquipment, setSelectedEquipment] = useState<SelectedEquipment>(null)
  const [viewport, setViewport] = useState<TerminalViewport>(INITIAL_TERMINAL_VIEWPORT)
  const [isPanning, setIsPanning] = useState(false)
  const svgRef = useRef<SVGSVGElement>(null)
  const viewportRef = useRef(viewport)
  const activePointersRef = useRef(new Map<number, TerminalPoint>())
  const pointerGestureRef = useRef<PointerGesture | null>(null)
  const suppressEquipmentClickRef = useRef(false)
  const suppressClickTimerRef = useRef<number | null>(null)
  const drawerCloseButtonRef = useRef<HTMLButtonElement>(null)
  const invokingEquipmentRef = useRef<EquipmentControl | null>(null)
  const drawerWasOpenRef = useRef(false)
  const resourceStates = useMemo(() => {
    const equipment: EquipmentSelection[] = [
      ...SCHEMATIC_CRANES.map(({ id: craneId }) => ({ type: 'crane' as const, id: craneId })),
      ...SCHEMATIC_TRUCKS.map(({ id: truckId }) => ({ type: 'truck' as const, id: truckId })),
    ]
    return new Map(equipment.map((item) => [item.id, resolveEquipmentResource(item, resourceSnapshot)]))
  }, [resourceSnapshot?.data, resourceSnapshot?.loading, resourceSnapshot?.error])
  const mappedResourceCount = [...resourceStates.values()].filter((state) => state.kind === 'mapped').length

  const closeDrawer = useCallback(() => setSelectedEquipment(null), [])

  const commitViewport = useCallback((next: TerminalViewport) => {
    viewportRef.current = next
    setViewport(next)
  }, [])

  const pointFromClient = useCallback((clientX: number, clientY: number): TerminalPoint => {
    const bounds = svgRef.current?.getBoundingClientRect()
    if (!bounds || bounds.width === 0 || bounds.height === 0) return { x: TERMINAL_VIEW_WIDTH / 2, y: TERMINAL_VIEW_HEIGHT / 2 }
    return {
      x: ((clientX - bounds.left) / bounds.width) * TERMINAL_VIEW_WIDTH,
      y: ((clientY - bounds.top) / bounds.height) * TERMINAL_VIEW_HEIGHT,
    }
  }, [])

  const zoomTo = useCallback((zoom: number, anchor: TerminalPoint) => {
    commitViewport(zoomViewportAt(viewportRef.current, zoom, anchor))
  }, [commitViewport])

  const zoomByButton = useCallback((direction: -1 | 1) => {
    zoomTo(viewportRef.current.zoom + direction * TERMINAL_ZOOM_STEP, { x: TERMINAL_VIEW_WIDTH / 2, y: TERMINAL_VIEW_HEIGHT / 2 })
  }, [zoomTo])

  const resetViewport = useCallback(() => commitViewport(INITIAL_TERMINAL_VIEWPORT), [commitViewport])

  useEffect(() => {
    if (!selectedEquipment) {
      if (drawerWasOpenRef.current) {
        drawerWasOpenRef.current = false
        if (invokingEquipmentRef.current?.isConnected) invokingEquipmentRef.current.focus()
        invokingEquipmentRef.current = null
      }
      return
    }

    drawerWasOpenRef.current = true
    drawerCloseButtonRef.current?.focus()
    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        closeDrawer()
      }
    }
    document.addEventListener('keydown', handleEscape)
    return () => document.removeEventListener('keydown', handleEscape)
  }, [selectedEquipment, closeDrawer])

  const selectCrane = useCallback((craneId: CraneId, control: EquipmentControl) => {
    invokingEquipmentRef.current = control
    setSelectedEquipment((current) => current?.type === 'crane' && current.id === craneId ? null : { type: 'crane', id: craneId })
  }, [])

  const selectTruck = useCallback((truckId: TruckId, control: EquipmentControl) => {
    invokingEquipmentRef.current = control
    setSelectedEquipment((current) => current?.type === 'truck' && current.id === truckId ? null : { type: 'truck', id: truckId })
  }, [])

  function handlePointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    if (event.pointerType === 'mouse' && event.button !== 0) return
    const target = event.target instanceof Element ? event.target : null
    if (target?.closest('[data-crane-id], [data-truck-id]')) {
      pointerGestureRef.current = {
        type: 'equipment',
        pointerId: event.pointerId,
        startClientX: event.clientX,
        startClientY: event.clientY,
        moved: false,
      }
      return
    }

    const point = pointFromClient(event.clientX, event.clientY)
    const pointers = activePointersRef.current
    pointers.set(event.pointerId, point)
    if (pointers.size >= 2) {
      const pointerIds = [...pointers.keys()].slice(0, 2) as [number, number]
      const first = pointers.get(pointerIds[0])!
      const second = pointers.get(pointerIds[1])!
      const center = midpoint(first, second)
      pointerGestureRef.current = {
        type: 'pinch',
        pointerIds,
        startDistance: Math.max(1, distance(first, second)),
        worldAnchor: worldPointAt(viewportRef.current, center),
        initialViewport: viewportRef.current,
        moved: false,
      }
    } else {
      pointerGestureRef.current = { type: 'pan', pointerId: event.pointerId, start: point, initialViewport: viewportRef.current, moved: false }
    }

    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // Pointer capture is unavailable in some test environments; normal pointer events still work.
    }
  }

  function handlePointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    const gesture = pointerGestureRef.current
    if (!gesture) return
    if (gesture.type === 'pinch' ? !gesture.pointerIds.includes(event.pointerId) : gesture.pointerId !== event.pointerId) return
    const point = pointFromClient(event.clientX, event.clientY)

    if (gesture.type === 'equipment') {
      const moved = Math.hypot(event.clientX - gesture.startClientX, event.clientY - gesture.startClientY) > 6
      if (moved) pointerGestureRef.current = { ...gesture, moved: true }
      return
    }

    activePointersRef.current.set(event.pointerId, point)
    if (gesture.type === 'pan') {
      const delta = { x: point.x - gesture.start.x, y: point.y - gesture.start.y }
      const moved = Math.hypot(delta.x, delta.y) > 2
      if (moved) {
        setIsPanning(true)
        event.preventDefault()
      }
      pointerGestureRef.current = { ...gesture, moved: gesture.moved || moved }
      commitViewport(panViewportBy(gesture.initialViewport, delta))
      return
    }

    const first = activePointersRef.current.get(gesture.pointerIds[0])
    const second = activePointersRef.current.get(gesture.pointerIds[1])
    if (!first || !second) return
    const currentDistance = Math.max(1, distance(first, second))
    const center = midpoint(first, second)
    const moved = Math.abs(currentDistance - gesture.startDistance) > 2
    if (moved) event.preventDefault()
    pointerGestureRef.current = { ...gesture, moved: gesture.moved || moved }
    commitViewport(viewportForWorldAnchor(
      gesture.initialViewport.zoom * (currentDistance / gesture.startDistance),
      gesture.worldAnchor,
      center,
    ))
  }

  function finishPointer(event: ReactPointerEvent<SVGSVGElement>) {
    const gesture = pointerGestureRef.current
    activePointersRef.current.delete(event.pointerId)
    if (gesture?.type === 'equipment' && gesture.pointerId === event.pointerId && gesture.moved) {
      suppressEquipmentClickRef.current = true
      if (suppressClickTimerRef.current !== null) window.clearTimeout(suppressClickTimerRef.current)
      suppressClickTimerRef.current = window.setTimeout(() => { suppressEquipmentClickRef.current = false }, 0)
    }

    if (gesture?.type === 'pinch') {
      const remainingPointer = [...activePointersRef.current.entries()][0]
      pointerGestureRef.current = remainingPointer
        ? { type: 'pan', pointerId: remainingPointer[0], start: remainingPointer[1], initialViewport: viewportRef.current, moved: false }
        : null
    } else if (gesture?.type !== 'equipment' || gesture.pointerId === event.pointerId) {
      pointerGestureRef.current = null
    }
    setIsPanning(false)
  }

  function handleWheel(event: ReactWheelEvent<SVGSVGElement>) {
    if (!event.ctrlKey && !event.metaKey) return
    const target = event.target instanceof Element ? event.target : null
    if (target?.closest('[data-crane-id], [data-truck-id]')) return
    event.preventDefault()
    const anchor = pointFromClient(event.clientX, event.clientY)
    zoomTo(viewportRef.current.zoom * Math.exp(-event.deltaY * 0.001), anchor)
  }

  function blockClickAfterDrag(event: ReactMouseEvent<SVGSVGElement>) {
    if (!suppressEquipmentClickRef.current) return
    const target = event.target instanceof Element ? event.target.closest('[data-crane-id], [data-truck-id]') : null
    if (!target) return
    event.preventDefault()
    event.stopPropagation()
    suppressEquipmentClickRef.current = false
  }

  const selectedTruckId = selectedEquipment?.type === 'truck' ? selectedEquipment.id : null

  return (
    <div className={`terminal-map-layout min-w-0 w-full ${selectedEquipment ? 'grid grid-cols-1 items-start gap-3 xl:grid-cols-[minmax(0,1fr)_20rem]' : ''}`}>
      <figure className="min-w-0 w-full overflow-hidden rounded-md border border-port-border bg-port-bg">
      <svg
        ref={svgRef}
        role="group"
        aria-labelledby={`${titleId} ${descriptionId}`}
        viewBox={TERMINAL_VIEWBOX}
        preserveAspectRatio="xMidYMid meet"
        width="1200"
        height="720"
        className={`terminal-map-viewport block h-auto w-full max-w-full ${isPanning ? 'cursor-grabbing' : 'cursor-grab'}`}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={finishPointer}
        onPointerCancel={finishPointer}
        onClickCapture={blockClickAfterDrag}
        onWheel={handleWheel}
      >
        <title id={titleId}>PortSync schematic terminal layout</title>
        <desc id={descriptionId}>A planned schematic terminal plane with a defined boundary, four yard zones containing outlined storage blocks and rows of schematic capacity slots, central access aisles, quay, harbor water, berth regions BERTH-01 through BERTH-04, one generic schematic vessel, selectable schematic cranes CRANE-01 through CRANE-04, and selectable schematic trucks TRUCK-01 through TRUCK-16 in circulation lanes. Coordinates and truck positions are not georeferenced or live. Yard slots do not represent container inventory or occupancy. Equipment state comes from the fetched Resource API snapshot and authenticated persisted-state events when available; source provenance is not provided, and this is not live telemetry. Raw telemetry is not displayed. Use the viewport controls, Control or Command with the mouse wheel, pointer drag, or a two-finger pinch to inspect the unchanged schematic layout. No live visit, berth assignment, equipment movement, or job assignment is shown.</desc>
        <defs>
          <clipPath id={clipId}>
            <rect x="0" y="0" width={TERMINAL_VIEW_WIDTH} height={TERMINAL_VIEW_HEIGHT} />
          </clipPath>
        </defs>
        <g clipPath={`url(#${clipId})`}>
          <g transform={viewportTransform(viewport)}>
            <rect x="0" y="0" width={TERMINAL_VIEW_WIDTH} height={TERMINAL_VIEW_HEIGHT} className="fill-port-bg" />
            <TerminalLayers
              selectedEquipment={selectedEquipment}
              resourceStates={resourceStates}
              onSelectCrane={selectCrane}
              onSelectTruck={selectTruck}
              instructionsId={equipmentInstructionsId}
            />
          </g>
        </g>
      </svg>
      <div className="flex min-w-0 flex-col gap-2 border-t border-port-border bg-port-secondary px-3 py-2 sm:flex-row sm:items-center sm:justify-between sm:px-4">
        <p aria-live="polite" className="min-w-0 break-words text-xs leading-5 text-port-muted">
          {resourceSnapshotMessage(resourceSnapshot, mappedResourceCount, resourceConnectionStatus)}
        </p>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <p
            aria-live="polite"
            aria-label="Resource event stream connection status"
            data-resource-connection-status={resourceConnectionStatus}
            className={`text-xs font-semibold ${resourceConnectionStatus === 'live' ? 'text-port-teal' : 'text-port-muted'}`}
          >
            Resource events: {resourceConnectionStatus === 'snapshot' ? 'Snapshot only' : resourceConnectionStatus[0].toUpperCase() + resourceConnectionStatus.slice(1)}
          </p>
        {resourceSnapshot && (
          <button
            type="button"
            aria-label="Refresh map resource snapshot"
            onClick={resourceSnapshot.refetch}
            disabled={resourceSnapshot.loading}
            className="min-h-10 shrink-0 rounded-sm border border-port-border bg-port-elevated px-3 text-xs font-semibold text-port-primary hover:border-port-cyan disabled:cursor-wait disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"
          >
            {resourceSnapshot.loading ? 'Refreshing…' : 'Refresh resources'}
          </button>
        )}
        </div>
      </div>
      <div aria-label="Terminal map viewport controls" className="flex flex-wrap items-center gap-2 border-t border-port-border bg-port-secondary px-3 py-2 sm:px-4">
        <button
          type="button"
          aria-label="Zoom out"
          onClick={() => zoomByButton(-1)}
          disabled={viewport.zoom <= MIN_TERMINAL_ZOOM}
          className="min-h-11 min-w-11 rounded-sm border border-port-border bg-port-elevated px-3 text-lg font-semibold text-port-primary hover:border-port-cyan disabled:cursor-not-allowed disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"
        >−</button>
        <output role="group" aria-label="Current zoom level" aria-live="polite" aria-atomic="true" className="min-w-14 text-center text-sm font-semibold tabular-nums text-port-primary">
          {Math.round(viewport.zoom * 100)}%
        </output>
        <button
          type="button"
          aria-label="Zoom in"
          onClick={() => zoomByButton(1)}
          disabled={viewport.zoom >= MAX_TERMINAL_ZOOM}
          className="min-h-11 min-w-11 rounded-sm border border-port-border bg-port-elevated px-3 text-lg font-semibold text-port-primary hover:border-port-cyan disabled:cursor-not-allowed disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"
        >+</button>
        <button
          type="button"
          aria-label="Reset view"
          onClick={resetViewport}
          disabled={viewport.zoom === INITIAL_TERMINAL_VIEWPORT.zoom && viewport.panX === 0 && viewport.panY === 0}
          className="min-h-11 rounded-sm border border-port-border bg-port-elevated px-3 text-xs font-semibold text-port-primary hover:border-port-cyan disabled:cursor-not-allowed disabled:opacity-45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan"
        >Reset view</button>
        <p className="ml-auto min-w-0 text-xs leading-5 text-port-muted">Ctrl/⌘ + wheel · drag to pan · pinch to zoom</p>
      </div>
      <MobileTruckPicker selectedTruckId={selectedTruckId} instructionsId={equipmentInstructionsId} onSelect={selectTruck} />
      <figcaption className="border-t border-port-border px-3 py-2 text-xs leading-5 text-port-muted sm:px-4">
        <p>Schematic terminal, berth, vessel, crane, truck, and yard capacity layout · not georeferenced · yard slots are not inventory</p>
        <p id={equipmentInstructionsId} className="mt-1">Select a schematic crane or truck with a pointer or keyboard. Use Enter or Space to toggle selection. On narrow screens, use the truck touch selection buttons.</p>
        <p role="status" aria-live="polite" className="mt-1 font-medium text-port-text-secondary">
          {selectedEquipment ? `Selected ${selectedEquipment.type}: ${selectedEquipment.id} · schematic only` : 'No crane or truck selected · schematic positions only'}
        </p>
        </figcaption>
      </figure>
      {selectedEquipment && (
        <EquipmentDetailDrawer
          equipment={selectedEquipment}
          resourceState={resourceStates.get(selectedEquipment.id)!}
          resourceSnapshot={resourceSnapshot}
          academicSnapshot={resourceConnectionStatus === 'snapshot'}
          closeButtonRef={drawerCloseButtonRef}
          onClose={closeDrawer}
        />
      )}
    </div>
  )
}
