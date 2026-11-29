export type KpiCardState = 'loading' | 'error' | 'incomplete' | 'ready'

export interface KpiCardProps {
  label: string
  value: number | null
  detail: string
  state: KpiCardState
}

const stateText: Record<KpiCardState, string> = {
  loading: 'Loading',
  error: 'Unavailable',
  incomplete: 'Incomplete data',
  ready: 'API records',
}

export function KpiCard({ label, value, detail, state }: KpiCardProps) {
  const labelId = `kpi-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`

  return (
    <article aria-labelledby={labelId} className="flex min-h-36 min-w-0 flex-col rounded-md border border-port-border bg-port-panel p-4 sm:p-5">
      <div className="flex min-w-0 items-start justify-between gap-3">
        <h3 id={labelId} className="min-w-0 text-sm font-medium leading-5 text-port-text-secondary">{label}</h3>
        <span className="shrink-0 rounded-full border border-port-border bg-port-secondary px-2 py-1 text-[9px] font-semibold uppercase tracking-[0.12em] text-port-muted">
          {stateText[state]}
        </span>
      </div>
      <p className="mt-4 font-mono text-3xl font-semibold tabular-nums leading-none text-port-primary">
        {state === 'ready' && value !== null ? value : '—'}
      </p>
      <p className={`mt-auto pt-3 text-xs leading-5 ${state === 'error' || state === 'incomplete' ? 'text-port-warning' : 'text-port-muted'}`}>
        {detail}
      </p>
    </article>
  )
}
