import { useNavigate } from 'react-router-dom'
import { createContainer, updateContainer } from '../../api/services/containers'
import { createYardSlot, deleteYardSlot, listYardSlots, updateYardSlot } from '../../api/services/yard'
import { listVisits } from '../../api/services/visits'
import type { ClearanceStatus, ContainerRecord, YardSlot } from '../../types/api'
import { changedFields, FieldError, options, readField, readPosition, RecordAction, RecordField, RecordReference } from './RecordAction'

const loadVisits = (page: number, signal: AbortSignal) => listVisits({ page, page_size: 100 }, { signal })
const loadSlots = (page: number, signal: AbortSignal) => listYardSlots({ page, page_size: 100 }, { signal })
const clearanceOptions = ['PENDING', 'CLEARED', 'HELD'] as const

export function ContainerActions({ record, refresh }: { record?: ContainerRecord; refresh: () => void }) {
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role="YARD_OPERATOR" label={record ? 'Edit container' : 'Register container'}
        success={record ? 'Container updated.' : 'Container registered.'} onSaved={refresh} reload={record && refresh}
        submit={async form => {
          const type = readField(form, 'type')
          if (!type) throw new FieldError('type', 'Enter a container type.')
          const visit = readField(form, 'visit_id')
          const values = {
            type, visit_id: visit ? Number(visit) : null,
            size_ft: Number(readField(form, 'size_ft')), weight_kg: readField(form, 'weight_kg'),
            cargo_category: readField(form, 'cargo_category') || null,
            origin: readField(form, 'origin') || null, destination: readField(form, 'destination') || null,
            yard_slot_id: readField(form, 'yard_slot_id') || null,
          }
          if (!record) {
            const id = readField(form, 'id')
            if (!id) throw new FieldError('id', 'Enter a container ID.')
            return createContainer({ id, ...values })
          }
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateContainer(record.id, record.version, patch) : false
        }}>
        {!record && <RecordField name="id" label="Container ID" maxLength={64} required />}
        <RecordField name="type" label="Container type" value={record?.type} maxLength={50} required />
        <RecordField name="size_ft" label="Size (ft)" type="number" min={1} value={record?.size_ft} required />
        <RecordField name="weight_kg" label="Weight (kg)" type="number" min={0} step="any" value={record?.weight_kg} required />
        <RecordField name="cargo_category" label="Cargo category" value={record?.cargo_category} />
        <RecordField name="origin" label="Origin" value={record?.origin} />
        <RecordField name="destination" label="Destination" value={record?.destination} />
        <RecordReference name="visit_id" label="Vessel visit" initial={record?.visit_id} list={loadVisits}
          option={visit => ({ value: String(visit.id), label: 'Visit ' + visit.id + ' · vessel ' + visit.vessel_id + ' · ' + visit.status })} />
        <RecordReference name="yard_slot_id" label="Yard slot" initial={record?.yard_slot_id} list={loadSlots}
          option={slot => ({ value: slot.id, label: slot.id + ' · ' + slot.block + ' · ' + slot.occupied + '/' + slot.capacity + ' occupied' })} />
      </RecordAction>
      {record && <RecordAction role="CUSTOMS_DISPATCH" label="Change clearance" success="Clearance updated."
        onSaved={refresh} reload={refresh} submit={form => {
          const clearance = readField(form, 'clearance') as ClearanceStatus
          return updateContainer(record.id, record.version, { clearance })
        }}>
        <RecordField name="clearance" label="Clearance" options={options(clearanceOptions)} value={record.clearance} required />
      </RecordAction>}
    </div>
  )
}

export function YardActions({ record, refresh, returnTo = '/yard' }: { record?: YardSlot; refresh: () => void; returnTo?: string }) {
  const navigate = useNavigate()
  const position = record?.position ? JSON.stringify(record.position, null, 2) : ''
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role="YARD_OPERATOR" label={record ? 'Edit yard slot' : 'Create yard slot'}
        success={record ? 'Yard slot updated.' : 'Yard slot created.'} reload={record && refresh} onSaved={refresh}
        submit={async form => {
          const block = readField(form, 'block')
          if (!block) throw new FieldError('block', 'Enter a yard block.')
          const values = { block, capacity: Number(readField(form, 'capacity')),
            position: record && readField(form, 'position') === position ? record.position : readPosition(form) }
          if (!record) {
            const id = readField(form, 'id')
            if (!id) throw new FieldError('id', 'Enter a yard slot ID.')
            return createYardSlot({ id, ...values })
          }
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateYardSlot(record.id, patch) : false
        }}>
        {!record && <RecordField name="id" label="Yard slot ID" maxLength={64} required />}
        <RecordField name="block" label="Yard block" value={record?.block} maxLength={64} required />
        <RecordField name="capacity" label="Capacity" type="number" min={1} value={record?.capacity ?? 1} required />
        <RecordField name="position" label="Position (JSON object)" type="textarea" value={position} />
      </RecordAction>
      {record?.occupied === 0 && <RecordAction role="YARD_OPERATOR" label="Delete yard slot" success="Yard slot deleted."
        confirmation={'Delete empty yard slot ' + record.id + '?'} reload={refresh}
        submit={() => deleteYardSlot(record.id)} onSaved={() => navigate(returnTo, { replace: true })} />}
    </div>
  )
}
