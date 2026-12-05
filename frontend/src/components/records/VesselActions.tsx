import { useNavigate } from 'react-router-dom'
import { createVessel, deleteVessel, listVessels, updateVessel } from '../../api/services/vessels'
import { cancelVisit, createVisit, updateVisit } from '../../api/services/visits'
import type { Vessel, VesselVisit } from '../../types/api'
import { changedFields, FieldError, readDate, readField, RecordAction, RecordDate, RecordField, RecordReference } from './RecordAction'

const role = 'PORT_OPERATOR'
const loadVessels = (page: number, signal: AbortSignal) => listVessels({ page, page_size: 100 }, { signal })

export function VesselActions({ record, refresh, returnTo = '/vessels' }: {
  record?: Vessel
  refresh: () => void
  returnTo?: string
}) {
  const navigate = useNavigate()
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role={role} label={record ? 'Edit vessel' : 'Create vessel'}
        success={record ? 'Vessel updated.' : 'Vessel created.'} onSaved={refresh} reload={record && refresh}
        submit={async form => {
          const values = { imo: readField(form, 'imo'), name: readField(form, 'name') }
          if (!values.imo) throw new FieldError('imo', 'Enter the IMO identifier.')
          if (!values.name) throw new FieldError('name', 'Enter a vessel name.')
          if (!record) return createVessel(values)
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateVessel(record.id, patch) : false
        }}>
        <RecordField name="imo" label="IMO identifier" value={record?.imo} maxLength={32} required />
        <RecordField name="name" label="Vessel name" value={record?.name} maxLength={200} required />
      </RecordAction>
      {record && <RecordAction role={role} label="Delete vessel" success="Vessel deleted." reload={refresh}
        confirmation={'Delete ' + record.name + '? The server will refuse deletion if a visit references it.'}
        submit={() => deleteVessel(record.id)} onSaved={() => navigate(returnTo, { replace: true })} />}
    </div>
  )
}

export function VisitActions({ record, refresh }: { record?: VesselVisit; refresh: () => void }) {
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role={role} label={record ? 'Edit visit' : 'Register visit'}
        success={record ? 'Visit updated.' : 'Visit registered.'} onSaved={refresh} reload={record && refresh}
        submit={async form => {
          const vessel = readField(form, 'vessel_id')
          if (!vessel) throw new FieldError('vessel_id', 'Select an existing vessel.')
          const eta = readDate(form, 'eta', record?.eta)
          if (!eta) throw new FieldError('eta', 'Enter the estimated arrival.')
          const ata = readDate(form, 'ata', record?.ata)
          const departed_at = readDate(form, 'departed_at', record?.departed_at)
          if (departed_at && (!ata || Date.parse(departed_at) < Date.parse(ata))) {
            throw new FieldError('departed_at', 'Departure requires an actual arrival no later than departure.')
          }
          const values = { vessel_id: Number(vessel), eta, ata, departed_at, cargo_type: readField(form, 'cargo_type') || null }
          if (!record) return createVisit(values)
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateVisit(record.id, record.version, patch) : false
        }}>
        <RecordReference name="vessel_id" label="Vessel" initial={record?.vessel_id} required list={loadVessels}
          option={vessel => ({ value: String(vessel.id), label: vessel.name + ' · ' + vessel.imo })} />
        <RecordField name="cargo_type" label="Cargo type" value={record?.cargo_type} maxLength={100} />
        <RecordDate name="eta" label="Estimated arrival" value={record?.eta} required />
        <RecordDate name="ata" label="Actual arrival" value={record?.ata} />
        <RecordDate name="departed_at" label="Departure" value={record?.departed_at} />
      </RecordAction>
      {record && record.status !== 'COMPLETED' && record.status !== 'CANCELLED' &&
        <RecordAction role={role} label="Cancel visit" success="Visit cancelled." reload={refresh}
          confirmation={'Cancel visit ' + record.id + '? The cancelled visit will remain in the records.'}
          submit={() => cancelVisit(record.id, record.version)} onSaved={refresh} />}
    </div>
  )
}
