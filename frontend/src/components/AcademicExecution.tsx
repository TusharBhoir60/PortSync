import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useApiQuery } from '../hooks/useApiQuery'
import type { DispatchRecord } from '../types/api'
import { RecordAction } from './records/RecordAction'

export const academicExecution = import.meta.env.VITE_ACADEMIC_EXECUTION === 'true'

interface Plan {
  plan_id: number
  status: string
  approved_by: number
  approved_at: string
  clock: string
  job_status: string
  resource_status: string
  reservation_id: number
  reservation_status: string
  container_id: string
  dispatch_id?: number
  assignment: { job_id: number; resource_id: string; starts_at: string; ends_at: string; duration_profile_version: number; duration_profile_id: number }
}

export function ApproveProposal({ token }: { token: string }) {
  const [plan, setPlan] = useState<Plan | null>(null)
  return plan ? (
    <div role="status" className="space-y-2 rounded-xl border border-emerald-400/30 bg-emerald-400/5 p-4 text-sm">
      <p className="font-semibold text-white">
        Approved academic plan {plan.plan_id} · {plan.status} · {plan.assignment.resource_id} ({plan.reservation_status}) · SYNTHETIC
      </p>
      <p className="text-slate-300">
        {plan.assignment.starts_at} – {plan.assignment.ends_at} · Simulation only — no physical equipment commands are issued.
      </p>
      <Link className="inline-block underline text-cyan-200" to={'/jobs/' + plan.assignment.job_id}>
        View simulated assignment on Job {plan.assignment.job_id}
      </Link>
    </div>
  ) : (
    <RecordAction role="PORT_OPERATOR" label="Approve academic plan" success="Academic plan approved."
      confirmation="Approve this synthetic assignment and reserve its bay in the academic simulation? No physical equipment commands will be issued."
      submit={async () => setPlan(await apiRequest<Plan>('/academic/plans', { method: 'POST', body: { proposal: token } }))}
      onSaved={() => {}} />
  )
}

export function AcademicPlans({ jobId, dispatch, refresh }: { jobId?: number; dispatch?: DispatchRecord; refresh?: () => void }) {
  const containerId = dispatch?.container_id
  const load = useCallback((signal: AbortSignal) => apiRequest<Plan[]>('/academic/plans', {
    query: { job_id: jobId, container_id: containerId }, signal,
  }), [jobId, containerId])
  const { data, error, loading, refetch } = useApiQuery(load)
  const reload = () => { refetch(); refresh?.() }
  return <section className="space-y-3 rounded-xl border border-port-border p-4">
    <h2 className="font-semibold">Academic simulation · Synthetic rail staging</h2>
    <p className="text-xs text-slate-300">Simulated execution only — no physical equipment, gate, truck, or rail commands are issued.</p>
    {loading ? <p role="status">Loading approved plans…</p> : error ? <p role="alert">{error.message}</p> :
      data?.length ? data.map(plan => {
        const a = plan.assignment
        const planned = plan.job_status === 'PLANNED'
        const active = plan.job_status === 'ACTIVE'
        const start = Date.parse(a.starts_at)
        const end = Date.parse(a.ends_at)
        const clock = Date.parse(plan.clock)
        const actions = [
          { action: 'step', label: 'Advance simulated time', allowed: (planned && clock < start) || (active && clock < end) },
          { action: 'start', label: 'Start simulated job', allowed: planned && clock === start },
          { action: 'complete', label: 'Complete simulated job', allowed: active && clock === end },
          { action: 'cancel', label: 'Cancel planned job', allowed: planned },
        ]
        const canDispatch = dispatch?.status === 'PENDING' && dispatch.mode === 'RAIL' &&
          dispatch.bay_id === a.resource_id && plan.job_status === 'COMPLETED' && !plan.dispatch_id
        return <article key={plan.plan_id} className="space-y-2">
          <h3>Plan {plan.plan_id} · {plan.status} · <Link className="underline" to={'/jobs/' + a.job_id}>Job {a.job_id}</Link> · {plan.job_status}</h3>
          <p>Approved by user {plan.approved_by} at {plan.approved_at} (wall clock)</p>
          <p>Reservation {plan.reservation_id} · {plan.reservation_status} · {a.resource_id} · {plan.resource_status}</p>
          <p>{a.starts_at} – {a.ends_at} · SYNTHETIC profile {a.duration_profile_id} v{a.duration_profile_version}</p>
          <p>Simulated time {plan.clock} (logical simulation clock)</p>
          {plan.dispatch_id && <p className="text-emerald-200">Simulated rail handoff confirmed for Dispatch {plan.dispatch_id} (administrative simulation only).</p>}
          <Link className="underline" to={'/containers/' + encodeURIComponent(plan.container_id)}>Container {plan.container_id}</Link>
          {jobId && actions.filter(item => item.allowed).map(({ action, label }) => <RecordAction key={action}
            role="PORT_OPERATOR" label={label} success="Simulation updated." confirmation={label + ' for this academic assignment?'}
            submit={() => apiRequest('/academic/plans/' + plan.plan_id + '/transition/' + action, { method: 'POST' })}
            reload={reload} onSaved={reload} />)}
          {canDispatch && dispatch && <RecordAction role="CUSTOMS_DISPATCH" label="Confirm simulated rail handoff"
            confirmation="Confirm synthetic rail handoff and release the cleared container from its yard slot?"
            success="Simulated dispatch recorded." reload={reload} onSaved={reload}
            submit={() => apiRequest('/academic/dispatches/' + dispatch.id + '/handoff/' + plan.plan_id, { method: 'POST' })} />}
          {dispatch?.status === 'PENDING' && !canDispatch && (
            <p className="text-sm text-amber-200">
              Unmet prerequisites: requires completed staging on {dispatch.bay_id ?? 'a matching RAIL_BAY'}, a CLEARED waiting container, and a pending RAIL dispatch without a prior handoff.
            </p>
          )}
        </article>
      }) : <p>{dispatch ? 'No approved staging plan for this container.' : 'No approved academic plan.'}</p>}
  </section>
}
