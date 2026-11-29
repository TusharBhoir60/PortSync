import type { CraneId, TruckId } from './terminalGeometry'

/** The one schematic equipment item that may be selected on the terminal map. */
export type EquipmentSelection =
  | { type: 'crane'; id: CraneId }
  | { type: 'truck'; id: TruckId }

export type EquipmentControl = HTMLElement | SVGGElement
