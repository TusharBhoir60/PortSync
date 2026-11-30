import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { TerminalMap } from './TerminalMap'
import {
  polygonPoints,
  SCHEMATIC_CRANE_TEMPLATE,
  SCHEMATIC_CRANES,
  SCHEMATIC_TRUCKS,
  SCHEMATIC_TRUCK_TEMPLATE,
  QUAY_EDGE,
  QUAY_DECK,
  QUAY_FRONT_FACE,
  QUAY_SUPPORTS,
  QUAY_WEST_FACE,
  SCHEMATIC_VESSEL,
  TERMINAL_BERTHS,
  TERMINAL_FOOTPRINT,
  TERMINAL_VIEWBOX,
  WATER_LINES,
  WATER_REGION,
  YARD_AISLES,
  YARD_BLOCKS,
  YARD_ZONES,
  TRUCK_STAGING_ROAD,
} from './terminalGeometry'

function polygonContainsPoint(polygon: readonly { x: number; y: number }[], point: { x: number; y: number }): boolean {
  let inside = false
  for (let index = 0, previous = polygon.length - 1; index < polygon.length; previous = index, index += 1) {
    const a = polygon[previous]
    const b = polygon[index]
    const cross = (point.x - a.x) * (b.y - a.y) - (point.y - a.y) * (b.x - a.x)
    const dot = (point.x - a.x) * (point.x - b.x) + (point.y - a.y) * (point.y - b.y)
    if (Math.abs(cross) < 1e-6 && dot <= 1e-6) return true

    const intersects = (a.y > point.y) !== (b.y > point.y)
      && point.x < ((b.x - a.x) * (point.y - a.y)) / (b.y - a.y) + a.x
    if (intersects) inside = !inside
  }
  return inside
}

function truckBounds(truck: (typeof SCHEMATIC_TRUCKS)[number]) {
  const { x, y, width, height } = SCHEMATIC_TRUCK_TEMPLATE.bounds
  return { left: truck.origin.x + x, right: truck.origin.x + x + width, top: truck.origin.y + y, bottom: truck.origin.y + y + height }
}

function boundsOverlap(a: ReturnType<typeof truckBounds>, b: ReturnType<typeof truckBounds>) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
}

describe('TerminalMap', () => {
  afterEach(cleanup)

  it('labels event-stream connection state without implying stale data is live', () => {
    const { rerender } = render(<TerminalMap resourceConnectionStatus="connecting" />)
    expect(screen.getByText('Resource events: Connecting')).toBeInTheDocument()

    rerender(<TerminalMap resourceConnectionStatus="live" />)
    expect(screen.getByText('Resource events: Live')).toBeInTheDocument()

    rerender(<TerminalMap resourceConnectionStatus="reconnecting" />)
    expect(screen.getByText('Resource events: Reconnecting')).toBeInTheDocument()

    rerender(<TerminalMap resourceConnectionStatus="disconnected" />)
    expect(screen.getByText('Resource events: Disconnected')).toBeInTheDocument()
  })

  it('renders an accessible scalable SVG with the stable logical viewBox', () => {
    render(<TerminalMap />)

    const map = screen.getByRole('group', { name: /PortSync schematic terminal layout/ })
    expect(map.tagName.toLowerCase()).toBe('svg')
    expect(map).toHaveAttribute('viewBox', '0 0 1200 720')
    expect(map).toHaveAttribute('viewBox', TERMINAL_VIEWBOX)
    expect(map).toHaveAttribute('preserveAspectRatio', 'xMidYMid meet')
    expect(map).toHaveClass('block', 'h-auto', 'w-full', 'max-w-full')

    const titleId = map.getAttribute('aria-labelledby')?.split(' ')[0]
    const descriptionId = map.getAttribute('aria-labelledby')?.split(' ')[1]
    const title = map.querySelector('title')
    const description = map.querySelector('desc')
    expect(title?.id).toBe(titleId)
    expect(description?.id).toBe(descriptionId)
    expect(description?.textContent).toMatch(/not georeferenced/i)
    expect(description?.textContent).toMatch(/fetched resource api snapshot/i)
    expect(description?.textContent).toMatch(/not live telemetry/i)
    expect(description?.textContent).toMatch(/selectable schematic cranes CRANE-01 through CRANE-04/i)
    expect(description?.textContent).toMatch(/selectable schematic trucks TRUCK-01 through TRUCK-16/i)
  })

  it('renders the terminal boundary, water, quay, and structured yard zones', () => {
    const { container } = render(<TerminalMap />)
    const regions = [...container.querySelectorAll('[data-region]')].map((region) => region.getAttribute('data-region'))

    expect(regions).toContain('terminal-footprint')
    expect(regions).toContain('harbor-water')
    expect(regions).toContain('quay-deck')
    expect(regions).toEqual(expect.arrayContaining([
      'yard-zone-a-top', 'yard-zone-b-top', 'yard-zone-c-top', 'yard-zone-d-top',
    ]))
    expect(within(container).getByText('WATER')).toBeInTheDocument()
    expect(within(container).getByText('QUAY')).toBeInTheDocument()
    expect(within(container).getByText('BOUNDARY')).toBeInTheDocument()
    for (const label of ['YARD A', 'YARD B', 'YARD C', 'YARD D']) {
      expect(within(container).getByText(label)).toBeInTheDocument()
    }
    for (const berthId of ['BERTH-01', 'BERTH-02', 'BERTH-03', 'BERTH-04']) {
      expect(within(container).getByText(berthId)).toBeInTheDocument()
    }
    expect(container.querySelectorAll('.terminal-map-compact-berth-label')).toHaveLength(4)
    expect(container.querySelector('[data-region="schematic-vessel"]')).toBeInTheDocument()
    expect(container.querySelector('[data-region="schematic-vessel-hull"]')).toBeInTheDocument()
    expect(container.querySelector('[data-region="schematic-vessel"]')).toHaveAttribute(
      'aria-label',
      'Schematic cargo vessel, not associated with a live visit',
    )
    expect(screen.getAllByRole('button', { name: /^Select CRANE-0[1-4]$/ })).toHaveLength(4)
    expect(within(container).getByText(/yard slots are not inventory/i)).toBeInTheDocument()
    expect(within(container).getByText(/schematic terminal, berth, vessel, crane, truck, and yard capacity layout/i)).toBeInTheDocument()
  })

  it('defines four stable unique berth IDs aligned along the existing quay', () => {
    expect(TERMINAL_BERTHS.map((berth) => berth.id)).toEqual([
      'BERTH-01', 'BERTH-02', 'BERTH-03', 'BERTH-04',
    ])
    expect(new Set(TERMINAL_BERTHS.map((berth) => berth.id)).size).toBe(4)

    const [quayStart, quayEnd] = QUAY_EDGE
    for (const berth of TERMINAL_BERTHS) {
      const [nearStart, nearEnd] = berth.boundary.points
      expect(nearStart.y).toBe(518)
      expect(nearEnd.y).toBe(518)
      expect(nearStart.y).toBeGreaterThan(Math.max(...QUAY_FRONT_FACE.points.map((point) => point.y)))
      expect(nearStart.x).toBeGreaterThanOrEqual(quayStart.x)
      expect(nearEnd.x).toBeLessThanOrEqual(quayEnd.x)
    }
  })

  it('renders eight stable storage blocks, two in each parent yard zone', () => {
    const { container } = render(<TerminalMap />)
    const expectedIds = [
      'YARD-A01', 'YARD-A02', 'YARD-B01', 'YARD-B02',
      'YARD-C01', 'YARD-C02', 'YARD-D01', 'YARD-D02',
    ]

    expect(YARD_ZONES).toHaveLength(4)
    expect(YARD_BLOCKS.map((block) => block.id)).toEqual(expectedIds)
    expect(new Set(YARD_BLOCKS.map((block) => block.id)).size).toBe(8)
    expect(container.querySelectorAll('[data-yard-block]')).toHaveLength(8)

    for (const zone of YARD_ZONES) {
      const zoneBlocks = YARD_BLOCKS.filter((block) => block.zoneId === zone.id)
      expect(zoneBlocks).toHaveLength(2)
      for (const block of zoneBlocks) {
        expect(container.querySelector(`[data-yard-block="${block.id}"]`)).toHaveAttribute('data-yard-zone', zone.id)
        expect(block.boundary.points.every((point) => polygonContainsPoint(zone.top.points, point))).toBe(true)
      }
    }
  })

  it('creates unique 3-by-4 schematic slot grids contained within their block boundaries', () => {
    const slotIds = YARD_BLOCKS.flatMap((block) => block.slots.map((slot) => slot.id))
    const { container } = render(<TerminalMap />)

    expect(YARD_BLOCKS).toHaveLength(8)
    expect(YARD_BLOCKS.every((block) => block.rows === 3 && block.columns === 4 && block.slots.length === 12)).toBe(true)
    expect(slotIds).toHaveLength(96)
    expect(new Set(slotIds).size).toBe(96)
    expect(container.querySelectorAll('[data-slot-id]')).toHaveLength(96)

    for (const block of YARD_BLOCKS) {
      expect(new Set(block.slots.map((slot) => slot.row))).toEqual(new Set([1, 2, 3]))
      expect(new Set(block.slots.map((slot) => slot.column))).toEqual(new Set([1, 2, 3, 4]))
      for (const slot of block.slots) {
        expect(slot.id).toBe(`${block.id}-R${String(slot.row).padStart(2, '0')}-C${String(slot.column).padStart(2, '0')}`)
        expect(slot.boundary.points.every((point) => polygonContainsPoint(block.boundary.points, point))).toBe(true)
        expect(container.querySelector(`[data-yard-block="${block.id}"] [data-slot-id="${slot.id}"]`)).toBeInTheDocument()
      }
      expect(container.querySelector(`[data-yard-block="${block.id}"]`)?.getAttribute('aria-label'))
        .toContain('schematic capacity layout only, no inventory data')
    }
  })

  it('renders a visible central access aisle in each yard zone without treating slots as inventory', () => {
    const { container } = render(<TerminalMap />)

    expect(YARD_AISLES).toHaveLength(4)
    expect(new Set(YARD_AISLES.map((aisle) => aisle.id)).size).toBe(4)
    expect(container.querySelectorAll('[data-yard-aisle]')).toHaveLength(4)
    for (const aisle of YARD_AISLES) {
      const zone = YARD_ZONES.find((candidate) => candidate.id === aisle.zoneId)
      expect(zone).toBeDefined()
      expect(aisle.boundary.points.every((point) => polygonContainsPoint(zone!.top.points, point))).toBe(true)
      expect(aisle.centerLine).toHaveLength(2)
      expect(container.querySelector(`[data-yard-aisle="${aisle.id}"] polygon`)).toHaveAttribute('stroke-dasharray', '5 4')
    }

    expect(container.querySelector('svg')?.textContent).not.toMatch(/(?:CONTAINER|CNT)-[A-Z0-9-]+|WAITING|ALLOCATED|MOVING|STORED|DISPATCHED|\d+\s*%/i)
    expect(container).toHaveTextContent(/yard slots do not represent container inventory or occupancy/i)
  })

  it('keeps all declared infrastructure coordinates inside the logical viewBox', () => {
    const polygons = [
      TERMINAL_FOOTPRINT, WATER_REGION, QUAY_DECK, QUAY_WEST_FACE, QUAY_FRONT_FACE, ...QUAY_SUPPORTS,
      ...TERMINAL_BERTHS.map((berth) => berth.boundary),
      SCHEMATIC_VESSEL.hull, SCHEMATIC_VESSEL.deck, SCHEMATIC_VESSEL.bridge, ...SCHEMATIC_VESSEL.deckSections,
      ...YARD_BLOCKS.flatMap((block) => [block.boundary, ...block.slots.map((slot) => slot.boundary)]),
      ...YARD_AISLES.map((aisle) => aisle.boundary),
    ]
    const points = [
      ...polygons.flatMap((polygon) => polygon.points),
      ...YARD_ZONES.flatMap((zone) => [
        ...zone.top.points,
        ...zone.frontFace.points,
        ...zone.laneLines.flatMap(([from, to]) => [from, to]),
        zone.labelPosition,
      ]),
      ...WATER_LINES.flatMap(([from, to]) => [from, to]),
      ...TERMINAL_BERTHS.map((berth) => berth.labelPosition),
      ...YARD_BLOCKS.map((block) => block.labelPosition),
      ...YARD_AISLES.flatMap((aisle) => aisle.centerLine),
      ...SCHEMATIC_CRANES.flatMap((crane) => [
        { x: crane.origin.x + SCHEMATIC_CRANE_TEMPLATE.hitArea.x, y: crane.origin.y + SCHEMATIC_CRANE_TEMPLATE.hitArea.y },
        { x: crane.origin.x + SCHEMATIC_CRANE_TEMPLATE.hitArea.x + SCHEMATIC_CRANE_TEMPLATE.hitArea.width, y: crane.origin.y + SCHEMATIC_CRANE_TEMPLATE.hitArea.y + SCHEMATIC_CRANE_TEMPLATE.hitArea.height },
        ...SCHEMATIC_CRANE_TEMPLATE.portalLegs.flatMap(([from, to]) => [
          { x: from.x + crane.origin.x, y: from.y + crane.origin.y },
          { x: to.x + crane.origin.x, y: to.y + crane.origin.y },
        ]),
        ...SCHEMATIC_CRANE_TEMPLATE.portalBraces.flatMap(([from, to]) => [
          { x: from.x + crane.origin.x, y: from.y + crane.origin.y },
          { x: to.x + crane.origin.x, y: to.y + crane.origin.y },
        ]),
        ...[
          SCHEMATIC_CRANE_TEMPLATE.crossbeam,
          SCHEMATIC_CRANE_TEMPLATE.boom,
          SCHEMATIC_CRANE_TEMPLATE.trolley,
          SCHEMATIC_CRANE_TEMPLATE.spreader,
          ...SCHEMATIC_CRANE_TEMPLATE.baseFeet,
        ].flatMap((shape) => shape.points.map(({ x, y }) => ({ x: x + crane.origin.x, y: y + crane.origin.y }))),
        ...SCHEMATIC_CRANE_TEMPLATE.boomSupports.flatMap(([from, to]) => [
          { x: from.x + crane.origin.x, y: from.y + crane.origin.y },
          { x: to.x + crane.origin.x, y: to.y + crane.origin.y },
        ]),
        ...SCHEMATIC_CRANE_TEMPLATE.hoistCables.flatMap(([from, to]) => [
          { x: from.x + crane.origin.x, y: from.y + crane.origin.y },
          { x: to.x + crane.origin.x, y: to.y + crane.origin.y },
        ]),
        { x: crane.origin.x + SCHEMATIC_CRANE_TEMPLATE.labelPosition.x, y: crane.origin.y + SCHEMATIC_CRANE_TEMPLATE.labelPosition.y },
        { x: crane.origin.x + SCHEMATIC_CRANE_TEMPLATE.outline.x, y: crane.origin.y + SCHEMATIC_CRANE_TEMPLATE.outline.y },
        { x: crane.origin.x + SCHEMATIC_CRANE_TEMPLATE.outline.x + SCHEMATIC_CRANE_TEMPLATE.outline.width, y: crane.origin.y + SCHEMATIC_CRANE_TEMPLATE.outline.y + SCHEMATIC_CRANE_TEMPLATE.outline.height },
      ]),
      ...SCHEMATIC_TRUCKS.flatMap((truck) => [
        { x: truck.origin.x + truck.label.offset.x, y: truck.origin.y + truck.label.offset.y },
        ...[
          SCHEMATIC_TRUCK_TEMPLATE.chassis,
          SCHEMATIC_TRUCK_TEMPLATE.cab,
          SCHEMATIC_TRUCK_TEMPLATE.windshield,
        ].flatMap((shape) => shape.points.map(({ x, y }) => ({ x: x + truck.origin.x, y: y + truck.origin.y }))),
        ...SCHEMATIC_TRUCK_TEMPLATE.wheelCenters.flatMap((wheel) => [
          { x: truck.origin.x + wheel.x - SCHEMATIC_TRUCK_TEMPLATE.wheelRadius, y: truck.origin.y + wheel.y - SCHEMATIC_TRUCK_TEMPLATE.wheelRadius },
          { x: truck.origin.x + wheel.x + SCHEMATIC_TRUCK_TEMPLATE.wheelRadius, y: truck.origin.y + wheel.y + SCHEMATIC_TRUCK_TEMPLATE.wheelRadius },
        ]),
        ...SCHEMATIC_TRUCK_TEMPLATE.chassisRails.flatMap(([from, to]) => [
          { x: from.x + truck.origin.x, y: from.y + truck.origin.y },
          { x: to.x + truck.origin.x, y: to.y + truck.origin.y },
        ]),
        { x: truck.origin.x + SCHEMATIC_TRUCK_TEMPLATE.bounds.x, y: truck.origin.y + SCHEMATIC_TRUCK_TEMPLATE.bounds.y },
        { x: truck.origin.x + SCHEMATIC_TRUCK_TEMPLATE.bounds.x + SCHEMATIC_TRUCK_TEMPLATE.bounds.width, y: truck.origin.y + SCHEMATIC_TRUCK_TEMPLATE.bounds.y + SCHEMATIC_TRUCK_TEMPLATE.bounds.height },
        { x: truck.origin.x + SCHEMATIC_TRUCK_TEMPLATE.hitArea.x, y: truck.origin.y + SCHEMATIC_TRUCK_TEMPLATE.hitArea.y },
        { x: truck.origin.x + SCHEMATIC_TRUCK_TEMPLATE.hitArea.x + SCHEMATIC_TRUCK_TEMPLATE.hitArea.width, y: truck.origin.y + SCHEMATIC_TRUCK_TEMPLATE.hitArea.y + SCHEMATIC_TRUCK_TEMPLATE.hitArea.height },
        { x: truck.origin.x + SCHEMATIC_TRUCK_TEMPLATE.selectionOutline.x, y: truck.origin.y + SCHEMATIC_TRUCK_TEMPLATE.selectionOutline.y },
        { x: truck.origin.x + SCHEMATIC_TRUCK_TEMPLATE.selectionOutline.x + SCHEMATIC_TRUCK_TEMPLATE.selectionOutline.width, y: truck.origin.y + SCHEMATIC_TRUCK_TEMPLATE.selectionOutline.y + SCHEMATIC_TRUCK_TEMPLATE.selectionOutline.height },
      ]),
    ]

    expect(points.length).toBeGreaterThan(0)
    for (const point of points) {
      expect(point.x).toBeGreaterThanOrEqual(0)
      expect(point.x).toBeLessThanOrEqual(1200)
      expect(point.y).toBeGreaterThanOrEqual(0)
      expect(point.y).toBeLessThanOrEqual(720)
    }
    expect(polygonPoints(TERMINAL_FOOTPRINT)).toContain('92,86')
  })

  it('keeps the figure and SVG width-safe for responsive embedding', () => {
    const { container } = render(<TerminalMap />)
    const figure = container.querySelector('figure')
    const image = within(container).getByRole('group', { name: /PortSync schematic terminal layout/ })

    expect(figure).toHaveClass('min-w-0', 'w-full', 'overflow-hidden')
    expect(image).toHaveAttribute('width', '1200')
    expect(image).toHaveAttribute('height', '720')
  })

  it('places one crane in each berth with the required structural SVG layers', () => {
    const { container } = render(<TerminalMap />)
    const craneGroups = [...container.querySelectorAll('[data-crane-id]')]

    expect(SCHEMATIC_CRANES.map((crane) => crane.id)).toEqual([
      'CRANE-01', 'CRANE-02', 'CRANE-03', 'CRANE-04',
    ])
    expect(new Set(SCHEMATIC_CRANES.map((crane) => crane.id)).size).toBe(4)
    expect(SCHEMATIC_CRANES.map((crane) => crane.berthId)).toEqual(TERMINAL_BERTHS.map((berth) => berth.id))
    expect(craneGroups).toHaveLength(4)

    for (const crane of SCHEMATIC_CRANES) {
      const berth = TERMINAL_BERTHS.find((entry) => entry.id === crane.berthId)
      expect(berth).toBeDefined()
      const berthXs = berth!.boundary.points.map((point) => point.x)
      expect(crane.origin.x).toBeGreaterThan(Math.min(...berthXs))
      expect(crane.origin.x).toBeLessThan(Math.max(...berthXs))
      const group = container.querySelector(`[data-crane-id="${crane.id}"]`)
      expect(group).toHaveAttribute('data-berth-id', crane.berthId)
      expect(SCHEMATIC_CRANE_TEMPLATE.hitArea.y + SCHEMATIC_CRANE_TEMPLATE.hitArea.height)
        .toBeLessThan(berth!.labelPosition.y - 8)
      expect(SCHEMATIC_CRANE_TEMPLATE.outline.y + SCHEMATIC_CRANE_TEMPLATE.outline.height)
        .toBeLessThan(berth!.labelPosition.y - 20)
      expect(SCHEMATIC_CRANE_TEMPLATE.spreader.points.every((point) => point.y < berth!.labelPosition.y))
        .toBe(true)
      expect(group?.querySelector('[data-structure="crane-crossbeam"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="crane-boom"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="crane-trolley"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="crane-spreader"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="portal-leg"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="portal-brace"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="boom-support"]')).toBeInTheDocument()
      expect(group?.querySelector('[data-structure="hoist-cable"]')).toBeInTheDocument()
      expect(group).toHaveAttribute('aria-label', `Select ${crane.id}`)
      expect(group).toHaveAttribute('aria-pressed', 'false')
      expect(group).toHaveAttribute('tabindex', '0')
      expect(group?.getAttribute('aria-describedby')).toBeTruthy()
    }
    expect(container.querySelectorAll('.terminal-map-compact-crane-label')).toHaveLength(4)
    expect(container.querySelectorAll('[data-structure="crane-crossbeam"]')).toHaveLength(4)
    expect(container.querySelectorAll('[data-structure="crane-boom"]')).toHaveLength(4)
    expect(container.querySelectorAll('[data-structure="portal-leg"]')).toHaveLength(8)
    expect(container.querySelectorAll('[data-structure="hoist-cable"]')).toHaveLength(8)
    expect(container.querySelectorAll('[data-crane-hit-area]')).toHaveLength(4)
    expect(container.textContent).not.toMatch(/FAULT|HEALTH|FUEL|OPERATING|MAINTENANCE/i)
  })

  it('renders sixteen stable schematic truck IDs with tractor, chassis, wheels, and hit targets', () => {
    const { container } = render(<TerminalMap />)
    const expectedIds = Array.from({ length: 16 }, (_, index) => `TRUCK-${String(index + 1).padStart(2, '0')}`)

    expect(SCHEMATIC_TRUCKS.map((truck) => truck.id)).toEqual(expectedIds)
    expect(new Set(SCHEMATIC_TRUCKS.map((truck) => truck.id)).size).toBe(16)
    expect(container.querySelectorAll('[data-truck-id]')).toHaveLength(16)
    expect(container.querySelectorAll('[data-truck-hit-area]')).toHaveLength(16)
    expect(container.querySelectorAll('[data-truck-part="truck-chassis"]')).toHaveLength(16)
    expect(container.querySelectorAll('[data-truck-part="truck-cab"]')).toHaveLength(16)
    expect(container.querySelectorAll('[data-truck-part="truck-windshield"]')).toHaveLength(16)
    expect(container.querySelectorAll('[data-truck-part="truck-wheel"]')).toHaveLength(64)
    expect(container.querySelectorAll('[data-mobile-truck-picker-id]')).toHaveLength(16)

    for (const truck of SCHEMATIC_TRUCKS) {
      const group = container.querySelector(`[data-truck-id="${truck.id}"]`)
      expect(group).toHaveAttribute('aria-label', `Select ${truck.id}`)
      expect(group).toHaveAttribute('aria-pressed', 'false')
      expect(group).toHaveAttribute('tabindex', '0')
      expect(group?.getAttribute('aria-describedby')).toBeTruthy()
      expect(group?.querySelector('.terminal-truck-focus-outline')).toBeInTheDocument()
    }
  })

  it('places compact truck labels clear of adjacent trucks, crane labels, and crossbeams', () => {
    const { container } = render(<TerminalMap />)
    const labelWidth = 38

    for (const truck of SCHEMATIC_TRUCKS) {
      const label = container.querySelector(`[data-truck-id="${truck.id}"] .terminal-truck-label`)
      expect(label).toHaveTextContent(`T${truck.id.slice(-2)}`)
      expect(label).toHaveAttribute('x', String(truck.label.offset.x))
      expect(label).toHaveAttribute('y', String(truck.label.offset.y))
      expect(label).toHaveAttribute('text-anchor', truck.label.anchor)

      const labelX = truck.origin.x + truck.label.offset.x
      const labelY = truck.origin.y + truck.label.offset.y
      const labelBounds = {
        left: truck.label.anchor === 'middle' ? labelX - labelWidth / 2 : labelX - labelWidth,
        right: truck.label.anchor === 'middle' ? labelX + labelWidth / 2 : labelX,
        top: labelY - 7,
        bottom: labelY + 7,
      }
      for (const otherTruck of SCHEMATIC_TRUCKS) {
        expect(boundsOverlap(labelBounds, truckBounds(otherTruck))).toBe(false)
      }
      for (const crane of SCHEMATIC_CRANES) {
        const craneLabelX = crane.origin.x + SCHEMATIC_CRANE_TEMPLATE.labelPosition.x
        const craneLabelY = crane.origin.y + SCHEMATIC_CRANE_TEMPLATE.labelPosition.y
        const craneLabelBounds = {
          left: craneLabelX - 50,
          right: craneLabelX + 50,
          top: craneLabelY - 14,
          bottom: craneLabelY + 3,
        }
        expect(boundsOverlap(labelBounds, craneLabelBounds)).toBe(false)

        const crossbeamPoints = SCHEMATIC_CRANE_TEMPLATE.crossbeam.points.map((point) => ({
          x: point.x + crane.origin.x,
          y: point.y + crane.origin.y,
        }))
        const craneBounds = {
          left: Math.min(...crossbeamPoints.map(({ x }) => x)),
          right: Math.max(...crossbeamPoints.map(({ x }) => x)),
          top: Math.min(...crossbeamPoints.map(({ y }) => y)),
          bottom: Math.max(...crossbeamPoints.map(({ y }) => y)),
        }
        expect(boundsOverlap(labelBounds, craneBounds)).toBe(false)
      }
    }
  })

  it('places trucks in clear road lanes without overlapping each other, yards, cranes, or quay', () => {
    const { container } = render(<TerminalMap />)
    const roadTop = TRUCK_STAGING_ROAD.top
    const roadBottom = TRUCK_STAGING_ROAD.bottom
    const truckBoxes = SCHEMATIC_TRUCKS.map((truck) => ({ truck, bounds: truckBounds(truck) }))
    const craneBoxes = SCHEMATIC_CRANES.map((crane) => {
      const xs = SCHEMATIC_CRANE_TEMPLATE.crossbeam.points.map((point) => point.x + crane.origin.x)
      return { left: Math.min(...xs), right: Math.max(...xs), top: roadTop, bottom: roadBottom }
    })

    expect(roadTop).toBe(Math.max(...YARD_ZONES.flatMap((zone) => zone.frontFace.points.map((point) => point.y))))
    expect(roadBottom).toBe(Math.min(...QUAY_DECK.points.map((point) => point.y)))
    expect(new Set(SCHEMATIC_TRUCKS.map((truck) => truck.origin.x)).size).toBe(6)

    for (const { truck, bounds } of truckBoxes) {
      expect(bounds.top).toBeGreaterThan(roadTop)
      expect(bounds.bottom).toBeLessThan(roadBottom)
      const footprintCorners = [
        { x: bounds.left, y: bounds.top }, { x: bounds.right, y: bounds.top },
        { x: bounds.right, y: bounds.bottom }, { x: bounds.left, y: bounds.bottom },
      ]
      expect(footprintCorners.every((point) => polygonContainsPoint(TERMINAL_FOOTPRINT.points, point))).toBe(true)
      expect(craneBoxes.some((crane) => bounds.left < crane.right && bounds.right > crane.left)).toBe(false)
      for (const zone of YARD_ZONES) {
        expect(bounds.top).toBeGreaterThan(Math.max(...zone.frontFace.points.map((point) => point.y)))
      }
      expect(container.querySelector(`[data-truck-id="${truck.id}"]`)).toHaveAttribute('data-truck-id', truck.id)
    }

    for (let first = 0; first < truckBoxes.length; first += 1) {
      for (let second = first + 1; second < truckBoxes.length; second += 1) {
        expect(boundsOverlap(truckBoxes[first].bounds, truckBoxes[second].bounds)).toBe(false)
      }
    }
  })

  it('selects trucks with pointer input and keeps crane and truck selection mutually exclusive', () => {
    render(<TerminalMap />)
    const crane = screen.getByRole('button', { name: 'Select CRANE-01' })
    const firstTruck = screen.getByRole('button', { name: 'Select TRUCK-01' })
    const secondTruck = screen.getByRole('button', { name: 'Select TRUCK-02' })

    fireEvent.click(firstTruck)
    expect(firstTruck).toHaveAttribute('aria-pressed', 'true')
    expect(firstTruck.querySelector('.terminal-truck-selected-outline')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Selected truck: TRUCK-01 · schematic only')

    fireEvent.click(crane)
    expect(firstTruck).toHaveAttribute('aria-pressed', 'false')
    expect(crane).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Selected crane: CRANE-01 · schematic only')

    fireEvent.click(secondTruck)
    expect(crane).toHaveAttribute('aria-pressed', 'false')
    expect(secondTruck).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Selected truck: TRUCK-02 · schematic only')

    fireEvent.click(secondTruck)
    expect(secondTruck).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('status')).toHaveTextContent('No crane or truck selected · schematic positions only')
  })

  it('supports Enter and Space for SVG trucks and exposes touch-size mobile selection buttons', () => {
    render(<TerminalMap />)
    const enterTruck = screen.getByRole('button', { name: 'Select TRUCK-03' })
    const spaceTruck = screen.getByRole('button', { name: 'Select TRUCK-04' })
    const mobileTouchButton = screen.getByRole('button', { name: 'Select TRUCK-05 from truck list' })

    fireEvent.keyDown(enterTruck, { key: 'Enter' })
    expect(enterTruck).toHaveAttribute('aria-pressed', 'true')
    fireEvent.keyDown(spaceTruck, { key: ' ' })
    expect(enterTruck).toHaveAttribute('aria-pressed', 'false')
    expect(spaceTruck).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Selected truck: TRUCK-04 · schematic only')

    expect(mobileTouchButton).toHaveClass('min-h-11')
    expect(mobileTouchButton).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(mobileTouchButton)
    expect(spaceTruck).toHaveAttribute('aria-pressed', 'false')
    expect(mobileTouchButton).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Selected truck: TRUCK-05 · schematic only')
  })

  it('selects cranes by pointer click and exposes the selected state outside the SVG', () => {
    render(<TerminalMap />)
    const first = screen.getByRole('button', { name: 'Select CRANE-01' })
    const second = screen.getByRole('button', { name: 'Select CRANE-02' })

    fireEvent.click(first)
    expect(first).toHaveAttribute('aria-pressed', 'true')
    expect(first.querySelector('.terminal-crane-selected-outline')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Selected crane: CRANE-01 · schematic only')

    fireEvent.click(second)
    expect(first).toHaveAttribute('aria-pressed', 'false')
    expect(second).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Selected crane: CRANE-02 · schematic only')

    fireEvent.click(second)
    expect(second).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('status')).toHaveTextContent('No crane or truck selected · schematic positions only')
  })

  it('supports Enter and Space keyboard activation', () => {
    render(<TerminalMap />)
    const enterCrane = screen.getByRole('button', { name: 'Select CRANE-03' })
    const spaceCrane = screen.getByRole('button', { name: 'Select CRANE-04' })

    fireEvent.keyDown(enterCrane, { key: 'Enter' })
    expect(enterCrane).toHaveAttribute('aria-pressed', 'true')
    fireEvent.keyDown(spaceCrane, { key: ' ' })
    expect(enterCrane).toHaveAttribute('aria-pressed', 'false')
    expect(spaceCrane).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Selected crane: CRANE-04 · schematic only')
  })
})
