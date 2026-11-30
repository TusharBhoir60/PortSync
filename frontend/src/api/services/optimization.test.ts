import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setAccessToken, clearAccessToken } from '../tokenStore'
import { checkSchedulingEligibility, requestOptimizationProposal } from './optimization'

function jsonResponse(payload: unknown): Response {
  return { ok: true, status: 200, statusText: 'OK', headers: { get: () => 'application/json' }, text: async () => JSON.stringify(payload) } as unknown as Response
}

describe('optimization API service', () => {
  beforeEach(() => { setAccessToken('opaque-access-token'); vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({}))) })
  afterEach(() => { clearAccessToken(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('sends only job IDs and horizon to the server-side eligibility preview', async () => {
    const body = { job_ids: [10, 11], starts_at: '2026-01-01T00:00:00Z', ends_at: '2026-01-02T00:00:00Z' }
    await checkSchedulingEligibility(body)
    expect(fetch).toHaveBeenCalledWith('/api/operations/scheduling/eligibility', expect.objectContaining({
      method: 'POST', body: JSON.stringify(body),
    }))
  })

  it('submits the API request contract without client operational snapshot state', async () => {
    const body = {
      schema_version: '1.0' as const,
      job_ids: [10],
      horizon: { starts_at: '2026-01-01T00:00:00Z', ends_at: '2026-01-02T00:00:00Z' },
      solver_configuration: { max_time_seconds: 2, max_jobs: 32, random_seed: 0, num_search_workers: 1 },
      objective_configuration: { primary: 'MINIMIZE_UNASSIGNED_JOBS' as const, minimize_resource_idle_time: false },
    }
    await requestOptimizationProposal(body)
    expect(fetch).toHaveBeenCalledWith('/api/operations/scheduling/optimization', expect.objectContaining({
      method: 'POST', body: JSON.stringify(body),
    }))
    expect(Object.keys(body)).not.toEqual(expect.arrayContaining(['resources', 'resource_id', 'duration_profiles', 'availability', 'snapshot']))
  })
})
