import { SCHEMATIC_TRUCKS, type TruckId } from './terminalGeometry'
import type { EquipmentControl } from './equipmentSelection'

interface MobileTruckPickerProps {
  selectedTruckId: TruckId | null
  instructionsId: string
  onSelect: (id: TruckId, control: EquipmentControl) => void
}

export function MobileTruckPicker({ selectedTruckId, instructionsId, onSelect }: MobileTruckPickerProps) {
  return (
    <div className="terminal-mobile-truck-picker border-t border-port-border px-3 py-3 sm:px-4">
      <p className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-port-text-secondary">
        Truck touch selection
      </p>
      <div role="group" aria-label="Schematic truck selection controls" aria-describedby={instructionsId} className="grid grid-cols-4 gap-2">
        {SCHEMATIC_TRUCKS.map((truck) => {
          const selected = selectedTruckId === truck.id
          return (
            <button
              key={truck.id}
              type="button"
              data-mobile-truck-picker-id={truck.id}
              aria-label={`Select ${truck.id} from truck list`}
              aria-pressed={selected}
              onClick={(event) => onSelect(truck.id, event.currentTarget)}
              className="min-h-11 rounded-sm border border-port-border bg-port-elevated px-2 text-xs font-semibold text-port-primary hover:border-port-cyan focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-port-cyan aria-pressed:border-port-teal aria-pressed:bg-port-teal/15"
            >
              T{truck.id.slice(-2)}
            </button>
          )
        })}
      </div>
    </div>
  )
}
