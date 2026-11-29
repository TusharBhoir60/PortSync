
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../client'
import { clearAccessToken, setAccessToken } from '../tokenStore'
import type { Page, PortResource } from '../../types/api'
import { listResources } from './resources'

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 500 ? 'Internal Server Error' : '',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

const resource: PortResource = {
  id: 'T01',
  type: 'TRUCK',
  status: 'AVAILABLE',
  health_pct: '98.5',
  fuel_pct: null,
  position: { x: 12, zone: 'YARD-A' },
  version: 3,
}

describe('resource API service', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('resource-test-token')
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('lists resources with pagination and returns the paged response', async () => {
    const result: Page<PortResource> = { items: [resource], page: 2, page_size: 5, total: 11 }
    vi.mocked(fetch).mockResolvedValue(response(result))

    await expect(listResources({ page: 2, page_size: 5 })).resolves.toEqual(result)
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe('/api/resources?page=2&page_size=5')
  })

  it('serializes type and status filters', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ items: [], page: 1, page_size: 20, total: 0 }))

    await listResources({ type: 'CRANE', status: 'OPERATING' })
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe('/api/resources?type=CRANE&status=OPERATING')
  })

  it('serializes combined filters with pagination and preserves an empty page response', async () => {
    const result: Page<PortResource> = { items: [], page: 4, page_size: 2, total: 3 }
    vi.mocked(fetch).mockResolvedValue(response(result))

    await expect(listResources({ page: 4, page_size: 2, type: 'TRUCK', status: 'AVAILABLE' })).resolves.toEqual(result)
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe(
      '/api/resources?page=4&page_size=2&type=TRUCK&status=AVAILABLE',
    )
  })

  it('omits undefined filters for empty and partial filter objects', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ items: [], page: 1, page_size: 20, total: 0 }))

    await listResources()
    await listResources({ status: 'AVAILABLE' })
    expect(vi.mocked(fetch).mock.calls.map(([url]) => String(url))).toEqual([
      '/api/resources',
      '/api/resources?status=AVAILABLE',
    ])
  })

  it('forwards cancellation through the centralized API client', async () => {
    vi.mocked(fetch).mockImplementation((_input, init) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    }))
    const controller = new AbortController()
    const pending = listResources({}, { signal: controller.signal })
    const fetchSignal = vi.mocked(fetch).mock.calls[0][1]?.signal
    controller.abort()

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' })
    expect(fetchSignal?.aborted).toBe(true)
  })

  it('preserves API errors from the centralized client', async () => {
    vi.mocked(fetch).mockResolvedValue(response({
      code: 'VALIDATION_ERROR', message: 'Invalid resource filter', details: { field: 'type' },
    }, 422))

    const pending = listResources({ type: 'TRUCK' })
    await expect(pending).rejects.toBeInstanceOf(ApiError)
    await expect(pending).rejects.toMatchObject({
      status: 422, code: 'VALIDATION_ERROR', message: 'Invalid resource filter',
    })
  })
})
