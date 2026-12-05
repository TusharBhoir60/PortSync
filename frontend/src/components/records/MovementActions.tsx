import { useCallback } from 'react'
import { listContainers } from '../../api/services/containers'
import { cancelDispatch, createDispatch, updateDispatch } from '../../api/services/dispatches'
import { cancelJob, createJob, updateJob } from '../../api/services/jobs'
import { listResources } from '../../api/services/resources'
import { addJobRequirement, listCapabilities, listJobRequirements, removeJobRequirement } from '../../api/services/schedulingData'
import { academicExecution } from '../AcademicExecution'
import { useAuth } from '../../auth/AuthContext'
import { useApiQuery } from '../../hooks/useApiQuery'
import type { DispatchMode, DispatchRecord, OperationalJob } from '../../types/api'
import { actionButton, changedFields, FieldError, options, readDate, readField, RecordAction, RecordDate, RecordField, RecordReference } from './RecordAction'

const loadContainers = (page: number, signal: AbortSignal) => listContainers({ page, page_size: 100 }, { signal })
const loadRailBays = (page: number, signal: AbortSignal) => listResources({ type: 'RAIL_BAY', page, page_size: 100 }, { signal })

function ContainerReference({ id }: { id?: string }) {
  return <RecordReference name="container_id" label="Container" initial={id} required list={loadContainers}
    option={container => ({ value: container.id, label: container.id + ' · ' + container.clearance })} />
}

export function JobActions({ record, refresh }: { record?: OperationalJob; refresh: () => void }) {
  if (academicExecution && record && (record.status === 'PLANNED' || record.status === 'ACTIVE')) {
    return (
      <p role="status" className="rounded-lg border border-port-border bg-port-secondary px-4 py-3 text-sm text-slate-300">
        Job {record.id} is {record.status}. Manage this assignment through the academic simulation controls below.
      </p>
    )
  }
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role="PORT_OPERATOR" label={record ? 'Edit job' : 'Create job'}
        success={record ? 'Job updated.' : 'Job created. Open it to set readiness and scheduling requirements.'}
        onSaved={refresh} reload={record && refresh}
        submit={async form => {
          const container_id = readField(form, 'container_id')
          const origin = readField(form, 'origin')
          const destination = readField(form, 'destination')
          const release_at = readDate(form, 'release_at', record?.release_at)
          const deadline_at = readDate(form, 'deadline_at', record?.deadline_at)
          if (!container_id) throw new FieldError('container_id', 'Select an existing container.')
          if (!origin) throw new FieldError('origin', 'Enter an origin.')
          if (!destination) throw new FieldError('destination', 'Enter a destination.')
          if (!release_at) throw new FieldError('release_at', 'Enter the release time.')
          if (!deadline_at || Date.parse(deadline_at) <= Date.parse(release_at)) {
            throw new FieldError('deadline_at', 'Deadline must be later than release.')
          }
          const values = { container_id, origin, destination, release_at, deadline_at }
          if (!record) return createJob(values)
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateJob(record.id, record.version, patch) : false
        }}>
        <ContainerReference id={record?.container_id} />
        <RecordField name="origin" label="Origin" value={record?.origin} maxLength={200} required />
        <RecordField name="destination" label="Destination" value={record?.destination} maxLength={200} required />
        <RecordDate name="release_at" label="Release" value={record?.release_at} required />
        <RecordDate name="deadline_at" label="Deadline" value={record?.deadline_at} required />
      </RecordAction>
      {record && record.status !== 'COMPLETED' && record.status !== 'CANCELLED' && <>
        <RecordAction role="PORT_OPERATOR" label="Set readiness" success="Readiness saved. Check eligibility separately in Optimization."
          reload={refresh} onSaved={refresh}
          submit={form => updateJob(record.id, record.version, { ready_at: readDate(form, 'ready_at', record.ready_at) })}>
          <RecordDate name="ready_at" label="Ready at" value={record.ready_at} />
          <p className="text-xs text-slate-300">Leave empty to clear readiness. The server checks scheduling eligibility separately.</p>
        </RecordAction>
        <RecordAction role="PORT_OPERATOR" label="Cancel job" success="Job cancelled." reload={refresh}
          confirmation={'Cancel job ' + record.id + '? The cancelled job will remain in the records.'}
          submit={() => cancelJob(record.id, record.version)} onSaved={refresh} />
      </>}
    </div>
  )
}

export function JobRequirements({ record, refresh }: { record: OperationalJob; refresh: () => void }) {
  const { hasRole } = useAuth()
  return hasRole('PORT_OPERATOR') && <RequirementPanel record={record} refresh={refresh} />
}

function RequirementPanel({ record, refresh }: { record: OperationalJob; refresh: () => void }) {
  const load = useCallback((signal: AbortSignal) => listJobRequirements(record.id, signal), [record.id])
  const { data, error, loading, refetch } = useApiQuery(load, [record.version])
  const change = () => { refresh(); refetch() }
  return (
    <section className="space-y-3 rounded-xl border border-slate-800 p-4" aria-label="Scheduling requirements">
      <h2 className="font-semibold text-white">Scheduling requirements</h2>
      {loading && <p role="status" className="text-sm">Loading requirements…</p>}
      {error && <p role="alert" className="text-sm text-rose-200">{error.message} <button type="button" className={actionButton} onClick={refetch}>Retry</button></p>}
      {!loading && !error && data && <>
        {data.total === 0 && <p className="text-sm text-slate-300">No requirement recorded.</p>}
        {data.items.length > 0 && <ul className="space-y-2">{data.items.map(requirement => (
          <li key={requirement.id} className="flex flex-wrap items-center gap-2 break-all text-sm">
            <span>{requirement.operation_code} · {requirement.role_code} · {requirement.capability_code}</span>
            {record.status === 'PENDING' && <RecordAction role="PORT_OPERATOR" label={'Remove requirement ' + requirement.role_code}
              success="Requirement removed." confirmation="Remove this job requirement?" reload={change}
              onSaved={change} submit={() => removeJobRequirement(record.id, requirement.id, record.version)} />}
          </li>
        ))}</ul>}
        {record.status === 'PENDING' && data.total === 0 && <RecordAction role="PORT_OPERATOR" label="Add scheduling requirement"
          success="Requirement saved. Use Optimization to check eligibility." reload={change} onSaved={change} submit={form => {
            const capability = readField(form, 'capability_id')
            if (!capability) throw new FieldError('capability_id', 'Select an existing capability.')
            return addJobRequirement(record.id, record.version, {
              capability_id: Number(capability), role_code: readField(form, 'role_code'),
              operation_code: readField(form, 'operation_code'),
            })
          }}>
          <RecordReference name="capability_id" label="Capability" required list={listCapabilities}
            option={capability => ({ value: String(capability.id), label: capability.code })} />
          <RecordField name="role_code" label="Resource role code" maxLength={64} pattern="[A-Z][A-Z0-9_]*" required />
          <RecordField name="operation_code" label="Operation code" maxLength={64} pattern="[A-Z][A-Z0-9_]*" required />
          <p className="text-xs text-slate-300">Use codes from the configured scheduling profile. A requirement alone does not make a job eligible.</p>
        </RecordAction>}
      </>}
    </section>
  )
}

export function DispatchActions({ record, refresh }: { record?: DispatchRecord; refresh: () => void }) {
  if (record && record.status !== 'PENDING') return null
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role="CUSTOMS_DISPATCH" label={record ? 'Edit pending dispatch' : 'Create pending dispatch'}
        success={record ? 'Dispatch updated.' : 'Pending dispatch created.'} reload={record && refresh} onSaved={refresh}
        submit={async form => {
          const container_id = readField(form, 'container_id')
          const destination = readField(form, 'destination')
          const planned_at = readDate(form, 'planned_at', record?.planned_at)
          const mode = readField(form, 'mode') as DispatchMode
          const bay = readField(form, 'bay_id')
          if (!container_id) throw new FieldError('container_id', 'Select an existing container.')
          if (!destination) throw new FieldError('destination', 'Enter a destination.')
          if (!planned_at) throw new FieldError('planned_at', 'Enter the planned time.')
          const values = { container_id, destination, planned_at, mode, bay_id: bay || null }
          if (!record) return createDispatch(values)
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateDispatch(record.id, patch) : false
        }}>
        <ContainerReference id={record?.container_id} />
        <RecordField name="mode" label="Transport mode" options={options(['RAIL', 'ROAD'])} value={record?.mode ?? 'RAIL'} required />
        <RecordReference name="bay_id" label="Rail bay (optional)" initial={record?.bay_id} list={loadRailBays}
          option={bay => ({ value: bay.id, label: bay.id + ' · ' + bay.status })} />
        <RecordField name="destination" label="Destination" value={record?.destination} maxLength={200} required />
        <RecordDate name="planned_at" label="Planned dispatch" value={record?.planned_at} required />
      </RecordAction>
      {record && <RecordAction role="CUSTOMS_DISPATCH" label="Cancel dispatch" success="Dispatch cancelled."
        confirmation={'Cancel pending dispatch ' + record.id + '? The cancelled dispatch will remain in the records.'}
        reload={refresh} onSaved={refresh} submit={() => cancelDispatch(record.id)} />}
    </div>
  )
}
