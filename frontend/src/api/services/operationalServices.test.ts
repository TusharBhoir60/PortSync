import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setAccessToken, clearAccessToken } from '../tokenStore'
import {
  cancelDispatch, createDispatch, getDispatch, listDispatches, updateDispatch,
} from './dispatches'
import {
  createContainer, deleteContainer, getContainer, listContainers, updateContainer,
} from './containers'
import { cancelJob, createJob, getJob, listJobs, updateJob } from './jobs'
import { createVessel, deleteVessel, getVessel, listVessels, updateVessel } from './vessels'
import { cancelVisit, createVisit, getVisit, listVisits, updateVisit } from './visits'
import { createYardSlot, deleteYardSlot, getYardSlot, listYardSlots, updateYardSlot } from './yard'

function response(status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: '',
    headers: { get: () => 'application/json' },
    text: async () => status === 204 ? '' : JSON.stringify({}),
  } as unknown as Response
}

function calls(): Array<[string, string]> {
  return vi.mocked(fetch).mock.calls.map(([input, init]) => [String(input), init?.method ?? 'GET'])
}

describe('operational API services', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('service-test-token')
    vi.stubGlobal('fetch', vi.fn().mockImplementation((_input, init) => response(init?.method === 'DELETE' ? 204 : 200)))
  })

  afterEach(() => {
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('uses the implemented vessel endpoints', async () => {
    await listVessels({ page: 2, page_size: 5, search: 'alpha' })
    await getVessel(17)
    await createVessel({ imo: 'IMO-17', name: 'Alpha' })
    await updateVessel(17, { name: 'Alpha II' })
    await deleteVessel(17)

    expect(calls()).toEqual([
      ['/api/vessels?page=2&page_size=5&search=alpha', 'GET'],
      ['/api/vessels/17', 'GET'],
      ['/api/vessels', 'POST'],
      ['/api/vessels/17', 'PATCH'],
      ['/api/vessels/17', 'DELETE'],
    ])
  })

  it('uses version headers for visit updates and cancellation', async () => {
    await listVisits({ vessel_id: 17, status: 'WAITING', page: 1 })
    await getVisit(9)
    await createVisit({ vessel_id: 17, eta: '2026-12-01T10:00:00Z' })
    await updateVisit(9, 3, { cargo_type: 'general' })
    await cancelVisit(9, 3)

    expect(calls().map(([, method]) => method)).toEqual(['GET', 'GET', 'POST', 'PATCH', 'DELETE'])
    const patchHeaders = new Headers(vi.mocked(fetch).mock.calls[3][1]?.headers)
    const deleteHeaders = new Headers(vi.mocked(fetch).mock.calls[4][1]?.headers)
    expect(patchHeaders.get('If-Match')).toBe('"3"')
    expect(deleteHeaders.get('If-Match')).toBe('"3"')
    expect(calls()[0][0]).toContain('/api/visits?page=1&vessel_id=17&status=WAITING')
  })

  it('uses container routes and encodes container identifiers', async () => {
    await listContainers({ status: 'WAITING', yard_slot_id: 'Y-1' })
    await getContainer('CNT/1')
    await createContainer({ id: 'CNT-1', type: 'DRY', size_ft: 20, weight_kg: '100' })
    await updateContainer('CNT/1', 4, { yard_slot_id: 'Y-1' })
    await deleteContainer('CNT/1', 4)

    expect(calls().map(([url, method]) => [url.split('?')[0], method])).toEqual([
      ['/api/containers', 'GET'],
      ['/api/containers/CNT%2F1', 'GET'],
      ['/api/containers', 'POST'],
      ['/api/containers/CNT%2F1', 'PATCH'],
      ['/api/containers/CNT%2F1', 'DELETE'],
    ])
    expect(new Headers(vi.mocked(fetch).mock.calls[3][1]?.headers).get('If-Match')).toBe('"4"')
    expect(new Headers(vi.mocked(fetch).mock.calls[4][1]?.headers).get('If-Match')).toBe('"4"')
  })

  it('uses yard slot CRUD routes', async () => {
    await listYardSlots({ block: 'YARD-A', page_size: 10 })
    await getYardSlot('A/1')
    await createYardSlot({ id: 'A-1', block: 'YARD-A' })
    await updateYardSlot('A/1', { capacity: 4 })
    await deleteYardSlot('A/1')

    expect(calls().map(([url, method]) => [url.split('?')[0], method])).toEqual([
      ['/api/yard', 'GET'], ['/api/yard/A%2F1', 'GET'], ['/api/yard', 'POST'],
      ['/api/yard/A%2F1', 'PATCH'], ['/api/yard/A%2F1', 'DELETE'],
    ])
  })

  it('uses version headers for job updates and cancellation', async () => {
    await listJobs({ status: 'PENDING', container_id: 'CNT-1' })
    await getJob(22)
    await createJob({
      container_id: 'CNT-1', origin: 'YARD-A', destination: 'GATE-1',
      release_at: '2026-12-01T10:00:00Z', deadline_at: '2026-12-01T11:00:00Z',
    })
    await updateJob(22, 2, { destination: 'GATE-2' })
    await cancelJob(22, 2)

    expect(calls().map(([, method]) => method)).toEqual(['GET', 'GET', 'POST', 'PATCH', 'DELETE'])
    expect(new Headers(vi.mocked(fetch).mock.calls[3][1]?.headers).get('If-Match')).toBe('"2"')
    expect(new Headers(vi.mocked(fetch).mock.calls[4][1]?.headers).get('If-Match')).toBe('"2"')
  })

  it('uses dispatch CRUD routes and dispatch cancellation semantics', async () => {
    await listDispatches({ mode: 'RAIL', status: 'PENDING', bay_id: 'RB-1' })
    await getDispatch(31)
    await createDispatch({
      container_id: 'CNT-1', mode: 'RAIL', destination: 'Rail terminal',
      planned_at: '2026-12-01T10:00:00Z', bay_id: 'RB-1',
    })
    await updateDispatch(31, { destination: 'Rail terminal 2' })
    await cancelDispatch(31)

    expect(calls().map(([, method]) => method)).toEqual(['GET', 'GET', 'POST', 'PATCH', 'DELETE'])
    expect(calls()[0][0]).toContain('/api/dispatches?')
  })
})
