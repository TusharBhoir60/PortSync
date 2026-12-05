import { useCallback, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { createResource, deleteResource, getResource, listResources, updateResource } from '../api/services/resources'
import { useAuth } from '../auth/AuthContext'
import { actionButton, changedFields, FieldError, options, readField, readPosition, RecordAction, RecordField } from '../components/records/RecordAction'
import { useApiQuery } from '../hooks/useApiQuery'
import type { PortResource, ResourceStatus, ResourceType } from '../types/api'

const types = ['BERTH', 'CRANE', 'TRUCK', 'RAIL_BAY', 'GATE'] as const
const statuses = ['AVAILABLE', 'RESERVED', 'OCCUPIED', 'OPERATING', 'RELEASED', 'FAULT', 'MAINTENANCE', 'OFFLINE'] as const

export function ResourceManagementPage() {
  const { hasRole } = useAuth()
  const { resourceId } = useParams()
  if (!hasRole('ADMIN')) return <section role="alert"><h1 className="text-xl font-semibold">Access denied</h1><p>Resource management requires the ADMIN role.</p></section>
  return resourceId ? <ResourceDetail key={resourceId} id={resourceId} /> : <ResourceList />
}

function ResourceList() {
  const [page, setPage] = useState(1)
  const load = useCallback((signal: AbortSignal) => listResources({ page, page_size: 50 }, { signal }), [page])
  const { data, error, loading, refetch } = useApiQuery(load)
  return (
    <section className="min-w-0 space-y-4">
      <h1 className="text-3xl font-semibold text-white">Resources</h1>
      <ResourceActions refresh={refetch} />
      {loading && <p role="status">Loading resources…</p>}
      {error && <p role="alert" className="text-rose-200">{error.message} <button type="button" className={actionButton} onClick={refetch}>Retry</button></p>}
      {!loading && !error && data && <>
        <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800">
          {data.items.map(resource => <li key={resource.id} className="flex flex-wrap justify-between gap-2 px-4 py-3 text-sm">
            <Link className="break-all text-cyan-200 underline-offset-4 hover:underline" to={'/resources/' + encodeURIComponent(resource.id)}>{resource.id}</Link>
            <span>{resource.type} · {resource.status}</span>
          </li>)}
        </ul>
        {data.items.length === 0 && <p>No resources on this page.</p>}
        <nav aria-label="Resource pages" className="flex flex-wrap items-center gap-2">
          <button type="button" className={actionButton} disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span className="text-sm">Page {page} · {data.total} resources</span>
          <button type="button" className={actionButton} disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button>
        </nav>
      </>}
    </section>
  )
}

function ResourceDetail({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => getResource(id, { signal }), [id])
  const { data, error, loading, refetch } = useApiQuery(load)
  return (
    <section className="min-w-0 space-y-4">
      <Link to="/resources" className="text-cyan-200 hover:underline">Back to resources</Link>
      <h1 className="break-all text-3xl font-semibold text-white">Resource {id}</h1>
      {loading && <p role="status">Loading resource…</p>}
      {error && <p role="alert" className="text-rose-200">{error.message} <button type="button" className={actionButton} onClick={refetch}>Retry</button></p>}
      {data && !error && <>
        <dl className="grid gap-3 rounded-lg border border-slate-800 p-4 sm:grid-cols-2">
          {Object.entries({ Type: data.type, Status: data.status, 'Health (%)': data.health_pct, 'Fuel (%)': data.fuel_pct, Version: data.version }).map(([label, value]) =>
            <div key={label}><dt className="text-sm text-slate-300">{label}</dt><dd>{value ?? 'Not recorded'}</dd></div>)}
          <div className="sm:col-span-2"><dt className="text-sm text-slate-300">Position</dt><dd className="whitespace-pre-wrap break-all">{data.position ? JSON.stringify(data.position, null, 2) : 'Not recorded'}</dd></div>
        </dl>
        <fieldset disabled={loading}><ResourceActions record={data} refresh={refetch} /></fieldset>
      </>}
    </section>
  )
}

function ResourceActions({ record, refresh }: { record?: PortResource; refresh: () => void }) {
  const navigate = useNavigate()
  const position = record?.position ? JSON.stringify(record.position, null, 2) : ''
  return (
    <div className="flex flex-wrap gap-3">
      <RecordAction role="ADMIN" label={record ? 'Edit resource' : 'Create resource'}
        success={record ? 'Resource updated.' : 'Resource created.'} onSaved={refresh} reload={record && refresh}
        submit={async form => {
          const values = {
            status: readField(form, 'status') as ResourceStatus,
            health_pct: readField(form, 'health_pct') || null,
            fuel_pct: readField(form, 'fuel_pct') || null,
            position: record && readField(form, 'position') === position ? record.position : readPosition(form),
          }
          if (!record) {
            const id = readField(form, 'id')
            if (!id) throw new FieldError('id', 'Enter a resource ID.')
            return createResource({ id, type: readField(form, 'type') as ResourceType, ...values })
          }
          const patch = changedFields(values, record)
          return Object.keys(patch).length ? updateResource(record.id, record.version, patch) : false
        }}>
        {!record && <>
          <RecordField name="id" label="Resource ID" maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_\-]*" required />
          <RecordField name="type" label="Resource type" options={options(types)} required />
        </>}
        <RecordField name="status" label="Status" options={options(statuses)} value={record?.status ?? 'AVAILABLE'} required />
        <RecordField name="health_pct" label="Health (%)" type="number" min={0} max={100} step="any" value={record?.health_pct} />
        <RecordField name="fuel_pct" label="Fuel (%)" type="number" min={0} max={100} step="any" value={record?.fuel_pct} />
        <RecordField name="position" label="Position (JSON object)" type="textarea" value={position} />
      </RecordAction>
      {record && <RecordAction role="ADMIN" label="Delete resource" success="Resource deleted." reload={refresh}
        confirmation={'Delete resource ' + record.id + '? The server checks for operational references.'}
        submit={() => deleteResource(record.id, record.version)} onSaved={() => navigate('/resources', { replace: true })} />}
    </div>
  )
}
