/**
 * PortSync schematic terminal plane.
 *
 * Units are arbitrary SVG layout units, not metres, pixels, or GPS coordinates.
 * Origin (0, 0) is the upper-left of the viewBox; x increases east and y
 * increases south. Coordinates are shared by all current and future map layers.
 */
export const TERMINAL_VIEWBOX = '0 0 1200 720'

export interface TerminalPoint {
  x: number
  y: number
}

export interface TerminalPolygon {
  id: string
  points: readonly TerminalPoint[]
}

export interface TerminalYardZone {
  id: YardZoneId
  label: string
  top: TerminalPolygon
  frontFace: TerminalPolygon
  laneLines: readonly (readonly [TerminalPoint, TerminalPoint])[]
  labelPosition: TerminalPoint
}

export type YardZoneId = 'yard-zone-a' | 'yard-zone-b' | 'yard-zone-c' | 'yard-zone-d'
export type YardBlockId = 'YARD-A01' | 'YARD-A02' | 'YARD-B01' | 'YARD-B02' | 'YARD-C01' | 'YARD-C02' | 'YARD-D01' | 'YARD-D02'

export interface TerminalYardSlot {
  id: string
  row: number
  column: number
  boundary: TerminalPolygon
}

export interface TerminalYardBlock {
  id: YardBlockId
  zoneId: YardZoneId
  boundary: TerminalPolygon
  rows: number
  columns: number
  labelPosition: TerminalPoint
  slots: readonly TerminalYardSlot[]
}

export interface TerminalYardAisle {
  id: string
  zoneId: YardZoneId
  boundary: TerminalPolygon
  centerLine: TerminalSegment
}

export type BerthId = 'BERTH-01' | 'BERTH-02' | 'BERTH-03' | 'BERTH-04'

export interface TerminalBerth {
  id: BerthId
  boundary: TerminalPolygon
  labelPosition: TerminalPoint
}

export interface SchematicVesselGeometry {
  hull: TerminalPolygon
  deck: TerminalPolygon
  deckSections: readonly TerminalPolygon[]
  bridge: TerminalPolygon
}

export type CraneId = 'CRANE-01' | 'CRANE-02' | 'CRANE-03' | 'CRANE-04'

export interface SchematicCraneRecord {
  id: CraneId
  berthId: BerthId
  origin: TerminalPoint
}

export type TruckId =
  | 'TRUCK-01' | 'TRUCK-02' | 'TRUCK-03' | 'TRUCK-04'
  | 'TRUCK-05' | 'TRUCK-06' | 'TRUCK-07' | 'TRUCK-08'
  | 'TRUCK-09' | 'TRUCK-10' | 'TRUCK-11' | 'TRUCK-12'
  | 'TRUCK-13' | 'TRUCK-14' | 'TRUCK-15' | 'TRUCK-16'

export interface SchematicTruckRecord {
  id: TruckId
  origin: TerminalPoint
  label: { offset: TerminalPoint; anchor: 'middle' | 'end' }
}

export interface SchematicTruckTemplate {
  chassis: TerminalPolygon
  cab: TerminalPolygon
  windshield: TerminalPolygon
  wheelCenters: readonly TerminalPoint[]
  wheelRadius: number
  wheelHubRadius: number
  chassisRails: readonly TerminalSegment[]
  bounds: { x: number; y: number; width: number; height: number }
  hitArea: { x: number; y: number; width: number; height: number }
  selectionOutline: { x: number; y: number; width: number; height: number }
}

export type TerminalSegment = readonly [TerminalPoint, TerminalPoint]

export interface SchematicCraneTemplate {
  portalLegs: readonly TerminalSegment[]
  portalBraces: readonly TerminalSegment[]
  crossbeam: TerminalPolygon
  boom: TerminalPolygon
  boomSupports: readonly TerminalSegment[]
  trolley: TerminalPolygon
  hoistCables: readonly TerminalSegment[]
  spreader: TerminalPolygon
  baseFeet: readonly TerminalPolygon[]
  labelPosition: TerminalPoint
  hitArea: { x: number; y: number; width: number; height: number }
  outline: { x: number; y: number; width: number; height: number }
}

export const TERMINAL_FOOTPRINT: TerminalPolygon = {
  id: 'terminal-footprint',
  points: [
    { x: 92, y: 86 }, { x: 1015, y: 86 }, { x: 1110, y: 164 },
    { x: 1110, y: 431 }, { x: 173, y: 431 }, { x: 92, y: 351 },
  ],
}

export const WATER_REGION: TerminalPolygon = {
  id: 'harbor-water',
  points: [
    { x: 153, y: 492 }, { x: 1080, y: 492 }, { x: 1160, y: 570 },
    { x: 1160, y: 642 }, { x: 235, y: 642 }, { x: 153, y: 562 },
  ],
}

export const QUAY_DECK: TerminalPolygon = {
  id: 'quay-deck',
  points: [
    { x: 122, y: 404 }, { x: 1030, y: 404 }, { x: 1108, y: 477 },
    { x: 200, y: 477 },
  ],
}

export const QUAY_WEST_FACE: TerminalPolygon = {
  id: 'quay-west-face',
  points: [
    { x: 122, y: 404 }, { x: 200, y: 477 }, { x: 200, y: 513 },
    { x: 122, y: 440 },
  ],
}

export const QUAY_FRONT_FACE: TerminalPolygon = {
  id: 'quay-front-face',
  points: [
    { x: 200, y: 477 }, { x: 1108, y: 477 }, { x: 1108, y: 513 },
    { x: 200, y: 513 },
  ],
}

export const QUAY_EDGE: readonly [TerminalPoint, TerminalPoint] = [
  { x: 200, y: 477 }, { x: 1108, y: 477 },
]

/** Four schematic waterside berth zones, aligned to the existing quay edge. */
export const TERMINAL_BERTHS: readonly TerminalBerth[] = [
  {
    id: 'BERTH-01',
    boundary: { id: 'berth-01-boundary', points: [{ x: 204, y: 518 }, { x: 423, y: 518 }, { x: 451, y: 625 }, { x: 232, y: 625 }] },
    labelPosition: { x: 280, y: 548 },
  },
  {
    id: 'BERTH-02',
    boundary: { id: 'berth-02-boundary', points: [{ x: 423, y: 518 }, { x: 642, y: 518 }, { x: 670, y: 625 }, { x: 451, y: 625 }] },
    labelPosition: { x: 500, y: 548 },
  },
  {
    id: 'BERTH-03',
    boundary: { id: 'berth-03-boundary', points: [{ x: 642, y: 518 }, { x: 861, y: 518 }, { x: 889, y: 625 }, { x: 670, y: 625 }] },
    labelPosition: { x: 720, y: 548 },
  },
  {
    id: 'BERTH-04',
    boundary: { id: 'berth-04-boundary', points: [{ x: 861, y: 518 }, { x: 1080, y: 518 }, { x: 1080, y: 625 }, { x: 889, y: 625 }] },
    labelPosition: { x: 936, y: 548 },
  },
]

/** Static illustration only; shape does not encode a real vessel or assignment. */
export const SCHEMATIC_VESSEL: SchematicVesselGeometry = {
  hull: {
    id: 'schematic-vessel-hull',
    points: [
      { x: 348, y: 568 }, { x: 744, y: 568 }, { x: 824, y: 600 },
      { x: 744, y: 632 }, { x: 348, y: 632 }, { x: 390, y: 600 },
    ],
  },
  deck: {
    id: 'schematic-vessel-deck',
    points: [
      { x: 378, y: 575 }, { x: 731, y: 575 }, { x: 793, y: 600 },
      { x: 731, y: 625 }, { x: 378, y: 625 }, { x: 410, y: 600 },
    ],
  },
  deckSections: [
    { id: 'vessel-deck-section-a', points: [{ x: 437, y: 580 }, { x: 507, y: 580 }, { x: 507, y: 596 }, { x: 437, y: 596 }] },
    { id: 'vessel-deck-section-b', points: [{ x: 520, y: 580 }, { x: 590, y: 580 }, { x: 590, y: 596 }, { x: 520, y: 596 }] },
    { id: 'vessel-deck-section-c', points: [{ x: 603, y: 580 }, { x: 673, y: 580 }, { x: 673, y: 596 }, { x: 603, y: 596 }] },
    { id: 'vessel-deck-section-d', points: [{ x: 437, y: 604 }, { x: 507, y: 604 }, { x: 507, y: 620 }, { x: 437, y: 620 }] },
    { id: 'vessel-deck-section-e', points: [{ x: 520, y: 604 }, { x: 590, y: 604 }, { x: 590, y: 620 }, { x: 520, y: 620 }] },
    { id: 'vessel-deck-section-f', points: [{ x: 603, y: 604 }, { x: 673, y: 604 }, { x: 673, y: 620 }, { x: 603, y: 620 }] },
  ],
  bridge: {
    id: 'schematic-vessel-bridge',
    points: [{ x: 720, y: 582 }, { x: 746, y: 582 }, { x: 746, y: 618 }, { x: 720, y: 618 }],
  },
}

/** Shared local-coordinate crane shape; each record places one at its berth. */
export const SCHEMATIC_CRANE_TEMPLATE: SchematicCraneTemplate = {
  portalLegs: [
    [{ x: -42, y: 340 }, { x: -42, y: 418 }],
    [{ x: 42, y: 340 }, { x: 42, y: 466 }],
  ],
  portalBraces: [
    [{ x: -38, y: 354 }, { x: 37, y: 418 }],
    [{ x: 37, y: 354 }, { x: -38, y: 418 }],
    [{ x: 37, y: 354 }, { x: 45, y: 457 }],
    [{ x: 45, y: 354 }, { x: 37, y: 457 }],
  ],
  crossbeam: {
    id: 'crane-crossbeam',
    points: [{ x: -58, y: 322 }, { x: 58, y: 322 }, { x: 58, y: 344 }, { x: -58, y: 344 }],
  },
  boom: {
    id: 'crane-boom',
    points: [{ x: -12, y: 345 }, { x: 12, y: 345 }, { x: 88, y: 520 }, { x: 62, y: 520 }],
  },
  boomSupports: [
    [{ x: -6, y: 350 }, { x: 68, y: 515 }],
    [{ x: 7, y: 350 }, { x: 82, y: 515 }],
    [{ x: 17, y: 373 }, { x: 60, y: 373 }],
    [{ x: 31, y: 406 }, { x: 74, y: 406 }],
    [{ x: 45, y: 439 }, { x: 88, y: 439 }],
    [{ x: 58, y: 472 }, { x: 99, y: 472 }],
  ],
  trolley: {
    id: 'crane-trolley',
    points: [{ x: 70, y: 493 }, { x: 102, y: 493 }, { x: 108, y: 518 }, { x: 69, y: 518 }],
  },
  hoistCables: [
    [{ x: 82, y: 518 }, { x: 82, y: 535 }],
    [{ x: 99, y: 518 }, { x: 99, y: 535 }],
  ],
  spreader: {
    id: 'crane-spreader',
    points: [{ x: 75, y: 535 }, { x: 109, y: 535 }, { x: 109, y: 544 }, { x: 75, y: 544 }],
  },
  baseFeet: [
    { id: 'crane-landside-feet', points: [{ x: -53, y: 413 }, { x: -29, y: 413 }, { x: -29, y: 424 }, { x: -53, y: 424 }] },
    { id: 'crane-waterside-feet', points: [{ x: 29, y: 461 }, { x: 56, y: 461 }, { x: 56, y: 473 }, { x: 29, y: 473 }] },
  ],
  labelPosition: { x: 0, y: 315 },
  hitArea: { x: -76, y: 308, width: 200, height: 226 },
  outline: { x: -62, y: 312, width: 172, height: 208 },
}

export const SCHEMATIC_CRANES: readonly SchematicCraneRecord[] = [
  { id: 'CRANE-01', berthId: 'BERTH-01', origin: { x: 300, y: 0 } },
  { id: 'CRANE-02', berthId: 'BERTH-02', origin: { x: 520, y: 0 } },
  { id: 'CRANE-03', berthId: 'BERTH-03', origin: { x: 739, y: 0 } },
  { id: 'CRANE-04', berthId: 'BERTH-04', origin: { x: 952, y: 0 } },
]

export const YARD_ZONES: readonly TerminalYardZone[] = [
  {
    id: 'yard-zone-a',
    label: 'YARD A',
    top: { id: 'yard-zone-a-top', points: [{ x: 165, y: 135 }, { x: 446, y: 135 }, { x: 505, y: 199 }, { x: 224, y: 199 }] },
    frontFace: { id: 'yard-zone-a-face', points: [{ x: 224, y: 199 }, { x: 505, y: 199 }, { x: 505, y: 215 }, { x: 224, y: 215 }] },
    laneLines: [
      [{ x: 195, y: 151 }, { x: 476, y: 151 }],
      [{ x: 210, y: 169 }, { x: 491, y: 169 }],
      [{ x: 225, y: 187 }, { x: 506, y: 187 }],
    ],
    labelPosition: { x: 326, y: 125 },
  },
  {
    id: 'yard-zone-b',
    label: 'YARD B',
    top: { id: 'yard-zone-b-top', points: [{ x: 530, y: 135 }, { x: 811, y: 135 }, { x: 870, y: 199 }, { x: 589, y: 199 }] },
    frontFace: { id: 'yard-zone-b-face', points: [{ x: 589, y: 199 }, { x: 870, y: 199 }, { x: 870, y: 215 }, { x: 589, y: 215 }] },
    laneLines: [
      [{ x: 560, y: 151 }, { x: 841, y: 151 }],
      [{ x: 575, y: 169 }, { x: 856, y: 169 }],
      [{ x: 590, y: 187 }, { x: 871, y: 187 }],
    ],
    labelPosition: { x: 691, y: 125 },
  },
  {
    id: 'yard-zone-c',
    label: 'YARD C',
    top: { id: 'yard-zone-c-top', points: [{ x: 225, y: 242 }, { x: 506, y: 242 }, { x: 565, y: 306 }, { x: 284, y: 306 }] },
    frontFace: { id: 'yard-zone-c-face', points: [{ x: 284, y: 306 }, { x: 565, y: 306 }, { x: 565, y: 322 }, { x: 284, y: 322 }] },
    laneLines: [
      [{ x: 255, y: 258 }, { x: 536, y: 258 }],
      [{ x: 270, y: 276 }, { x: 551, y: 276 }],
      [{ x: 285, y: 294 }, { x: 566, y: 294 }],
    ],
    labelPosition: { x: 386, y: 232 },
  },
  {
    id: 'yard-zone-d',
    label: 'YARD D',
    top: { id: 'yard-zone-d-top', points: [{ x: 590, y: 242 }, { x: 871, y: 242 }, { x: 930, y: 306 }, { x: 649, y: 306 }] },
    frontFace: { id: 'yard-zone-d-face', points: [{ x: 649, y: 306 }, { x: 930, y: 306 }, { x: 930, y: 322 }, { x: 649, y: 322 }] },
    laneLines: [
      [{ x: 620, y: 258 }, { x: 901, y: 258 }],
      [{ x: 635, y: 276 }, { x: 916, y: 276 }],
      [{ x: 650, y: 294 }, { x: 931, y: 294 }],
    ],
    labelPosition: { x: 751, y: 232 },
  },
]

export const TRUCK_STAGING_ROAD = {
  top: Math.max(...YARD_ZONES.map((zone) => Math.max(...zone.frontFace.points.map((point) => point.y)))),
  bottom: Math.min(...QUAY_DECK.points.map((point) => point.y)),
}

/** Local-coordinate silhouette for a static schematic terminal tractor. */
export const SCHEMATIC_TRUCK_TEMPLATE: SchematicTruckTemplate = {
  chassis: {
    id: 'truck-chassis',
    points: [{ x: -21, y: -6 }, { x: 11, y: -6 }, { x: 11, y: 2 }, { x: -21, y: 2 }],
  },
  cab: {
    id: 'truck-cab',
    points: [{ x: 10, y: -8 }, { x: 17, y: -8 }, { x: 22, y: -3 }, { x: 22, y: 5 }, { x: 10, y: 5 }],
  },
  windshield: {
    id: 'truck-windshield',
    points: [{ x: 17, y: -6 }, { x: 19, y: -6 }, { x: 21, y: -3 }, { x: 17, y: -3 }],
  },
  wheelCenters: [
    { x: -15, y: 6 }, { x: -4, y: 6 }, { x: 12, y: 6 }, { x: 18, y: 6 },
  ],
  wheelRadius: 3,
  wheelHubRadius: 1,
  chassisRails: [[{ x: -20, y: 3.5 }, { x: 10, y: 3.5 }]],
  bounds: { x: -22, y: -10, width: 44, height: 20 },
  hitArea: { x: -22, y: -10, width: 44, height: 20 },
  selectionOutline: { x: -24, y: -12, width: 48, height: 24 },
}

/** Six deliberately placed circulation lanes in the road between yard and quay. */
export const SCHEMATIC_TRUCKS: readonly SchematicTruckRecord[] = [
  { id: 'TRUCK-01', origin: { x: 170, y: 342 }, label: { offset: { x: 0, y: -48 }, anchor: 'middle' } },
  { id: 'TRUCK-02', origin: { x: 170, y: 367 }, label: { offset: { x: 0, y: 25 }, anchor: 'middle' } },
  { id: 'TRUCK-03', origin: { x: 215, y: 342 }, label: { offset: { x: 0, y: -48 }, anchor: 'middle' } },
  { id: 'TRUCK-04', origin: { x: 215, y: 367 }, label: { offset: { x: 0, y: 25 }, anchor: 'middle' } },
  { id: 'TRUCK-05', origin: { x: 435, y: 342 }, label: { offset: { x: 0, y: -48 }, anchor: 'middle' } },
  { id: 'TRUCK-06', origin: { x: 435, y: 367 }, label: { offset: { x: -27, y: 4 }, anchor: 'end' } },
  { id: 'TRUCK-07', origin: { x: 435, y: 390 }, label: { offset: { x: 0, y: 25 }, anchor: 'middle' } },
  { id: 'TRUCK-08', origin: { x: 655, y: 342 }, label: { offset: { x: 0, y: -48 }, anchor: 'middle' } },
  { id: 'TRUCK-09', origin: { x: 655, y: 367 }, label: { offset: { x: -27, y: 4 }, anchor: 'end' } },
  { id: 'TRUCK-10', origin: { x: 655, y: 390 }, label: { offset: { x: 0, y: 25 }, anchor: 'middle' } },
  { id: 'TRUCK-11', origin: { x: 866, y: 342 }, label: { offset: { x: 0, y: -48 }, anchor: 'middle' } },
  { id: 'TRUCK-12', origin: { x: 866, y: 367 }, label: { offset: { x: -27, y: 4 }, anchor: 'end' } },
  { id: 'TRUCK-13', origin: { x: 866, y: 390 }, label: { offset: { x: 0, y: 25 }, anchor: 'middle' } },
  { id: 'TRUCK-14', origin: { x: 1077, y: 342 }, label: { offset: { x: 0, y: -48 }, anchor: 'middle' } },
  { id: 'TRUCK-15', origin: { x: 1077, y: 367 }, label: { offset: { x: -27, y: 4 }, anchor: 'end' } },
  { id: 'TRUCK-16', origin: { x: 1077, y: 390 }, label: { offset: { x: 0, y: 25 }, anchor: 'middle' } },
]

const YARD_BLOCK_ROWS = 3
const YARD_BLOCK_COLUMNS = 4
const YARD_SLOT_ROW_START = 0.31
const YARD_SLOT_ROW_END = 0.92
const YARD_SLOT_GAP_FRACTION = 0.035

interface YardBlockLayout {
  id: YardBlockId
  zoneId: YardZoneId
  uStart: number
  uEnd: number
}

const YARD_BLOCK_LAYOUTS: readonly YardBlockLayout[] = [
  { id: 'YARD-A01', zoneId: 'yard-zone-a', uStart: 0.035, uEnd: 0.40 },
  { id: 'YARD-A02', zoneId: 'yard-zone-a', uStart: 0.60, uEnd: 0.965 },
  { id: 'YARD-B01', zoneId: 'yard-zone-b', uStart: 0.035, uEnd: 0.40 },
  { id: 'YARD-B02', zoneId: 'yard-zone-b', uStart: 0.60, uEnd: 0.965 },
  { id: 'YARD-C01', zoneId: 'yard-zone-c', uStart: 0.035, uEnd: 0.40 },
  { id: 'YARD-C02', zoneId: 'yard-zone-c', uStart: 0.60, uEnd: 0.965 },
  { id: 'YARD-D01', zoneId: 'yard-zone-d', uStart: 0.035, uEnd: 0.40 },
  { id: 'YARD-D02', zoneId: 'yard-zone-d', uStart: 0.60, uEnd: 0.965 },
]

/** Project normalized (u,v) coordinates onto a zone's schematic parallelogram. */
export function pointOnYardZone(zone: TerminalYardZone, u: number, v: number): TerminalPoint {
  const [topLeft, topRight, , bottomLeft] = zone.top.points
  return {
    x: topLeft.x + (topRight.x - topLeft.x) * u + (bottomLeft.x - topLeft.x) * v,
    y: topLeft.y + (topRight.y - topLeft.y) * u + (bottomLeft.y - topLeft.y) * v,
  }
}

function yardZonePolygon(zone: TerminalYardZone, uStart: number, uEnd: number, vStart: number, vEnd: number, id: string): TerminalPolygon {
  return {
    id,
    points: [
      pointOnYardZone(zone, uStart, vStart),
      pointOnYardZone(zone, uEnd, vStart),
      pointOnYardZone(zone, uEnd, vEnd),
      pointOnYardZone(zone, uStart, vEnd),
    ],
  }
}

function createYardBlock(layout: YardBlockLayout): TerminalYardBlock {
  const zone = YARD_ZONES.find((candidate) => candidate.id === layout.zoneId)
  if (!zone) throw new Error(`Missing parent yard zone: ${layout.zoneId}`)

  const blockWidth = layout.uEnd - layout.uStart
  const rowSpan = YARD_SLOT_ROW_END - YARD_SLOT_ROW_START
  const slots = Array.from({ length: YARD_BLOCK_ROWS * YARD_BLOCK_COLUMNS }, (_, index) => {
    const row = Math.floor(index / YARD_BLOCK_COLUMNS) + 1
    const column = (index % YARD_BLOCK_COLUMNS) + 1
    const columnStep = blockWidth / YARD_BLOCK_COLUMNS
    const rowStep = rowSpan / YARD_BLOCK_ROWS
    const columnGap = blockWidth * YARD_SLOT_GAP_FRACTION
    const rowGap = rowSpan * YARD_SLOT_GAP_FRACTION
    const uStart = layout.uStart + (column - 1) * columnStep + columnGap / 2
    const uEnd = layout.uStart + column * columnStep - columnGap / 2
    const vStart = YARD_SLOT_ROW_START + (row - 1) * rowStep + rowGap / 2
    const vEnd = YARD_SLOT_ROW_START + row * rowStep - rowGap / 2
    const rowLabel = String(row).padStart(2, '0')
    const columnLabel = String(column).padStart(2, '0')
    const id = `${layout.id}-R${rowLabel}-C${columnLabel}`

    return {
      id,
      row,
      column,
      boundary: yardZonePolygon(zone, uStart, uEnd, vStart, vEnd, id),
    }
  })

  const midU = (layout.uStart + layout.uEnd) / 2
  return {
    id: layout.id,
    zoneId: layout.zoneId,
    boundary: yardZonePolygon(zone, layout.uStart, layout.uEnd, 0.04, 0.96, `${layout.id}-boundary`),
    rows: YARD_BLOCK_ROWS,
    columns: YARD_BLOCK_COLUMNS,
    labelPosition: pointOnYardZone(zone, midU, 0.20),
    slots,
  }
}

export const YARD_BLOCKS: readonly TerminalYardBlock[] = YARD_BLOCK_LAYOUTS.map(createYardBlock)

export const YARD_AISLES: readonly TerminalYardAisle[] = YARD_ZONES.map((zone) => ({
  id: `${zone.id}-central-access-aisle`,
  zoneId: zone.id,
  boundary: yardZonePolygon(zone, 0.43, 0.57, 0.04, 0.96, `${zone.id}-central-access-aisle`),
  centerLine: [pointOnYardZone(zone, 0.5, 0.12), pointOnYardZone(zone, 0.5, 0.88)],
}))

export const QUAY_SUPPORTS: readonly TerminalPolygon[] = Array.from({ length: 9 }, (_, index) => {
  const x = 285 + index * 94
  return {
    id: `quay-support-${index + 1}`,
    points: [{ x, y: 519 }, { x: x + 30, y: 519 }, { x: x + 44, y: 532 }, { x: x + 14, y: 532 }],
  }
})

export const WATER_LINES: readonly (readonly [TerminalPoint, TerminalPoint])[] = [
  [{ x: 250, y: 552 }, { x: 505, y: 552 }],
  [{ x: 600, y: 552 }, { x: 880, y: 552 }],
  [{ x: 930, y: 552 }, { x: 1060, y: 552 }],
  [{ x: 300, y: 587 }, { x: 690, y: 587 }],
  [{ x: 755, y: 587 }, { x: 1010, y: 587 }],
  [{ x: 340, y: 620 }, { x: 580, y: 620 }],
  [{ x: 660, y: 620 }, { x: 920, y: 620 }],
]

export function polygonPoints(polygon: TerminalPolygon): string {
  return polygon.points.map(({ x, y }) => `${x},${y}`).join(' ')
}
