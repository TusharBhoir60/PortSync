import type { BackendReadinessState } from '../types/system'

export function ApiStatus({ state }: { state: BackendReadinessState }) {
  const label = {
    checking: 'Checking…',
    ready: 'Ready',
    degraded: 'Degraded',
    unreachable: 'Unreachable',
    unknown: 'Unknown',
  }[state.connection]

  return (
    <section aria-labelledby="service-status-heading" className="rounded-xl border border-port-border bg-port-secondary p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 id="service-status-heading" className="font-semibold text-white">Backend connectivity</h3>
          <p className="mt-1 text-sm text-port-text-secondary">Live readiness check through the configured API route.</p>
        </div>
        <span role="status" className="rounded-full border border-port-border bg-port-elevated px-3 py-1 text-xs font-medium text-port-primary">
          {label}
        </span>
      </div>
      {state.readiness && (
        <ul className="mt-5 grid gap-3 sm:grid-cols-3">
          {Object.entries(state.readiness.services).map(([name, serviceState]) => (
            <li key={name} className="flex items-center justify-between rounded-md border border-port-border bg-port-panel px-4 py-3 text-sm">
              <span className="capitalize text-port-text-secondary">{name}</span>
              <span className={serviceState === 'ok' ? 'text-port-success' : 'text-port-critical'}>{serviceState}</span>
            </li>
          ))}
        </ul>
      )}
      {state.connection === 'unreachable' && <p className="mt-4 text-sm text-port-critical">The configured API endpoint could not be reached.</p>}
      {state.connection === 'unknown' && <p className="mt-4 text-sm text-port-warning">The API response did not provide a recognized readiness state.</p>}
    </section>
  )
}
