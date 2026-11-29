import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearAccessToken, setAccessToken } from '../tokenStore'
import { listEvents } from './events'

describe('event API service', () => {
  beforeEach(() => {
    clearAccessToken()
    setAccessToken('event-service-test-token')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      statusText: 'OK',
      headers: { get: () => 'application/json' },
      text: async () => JSON.stringify({ items: [], page: 1, page_size: 5, total: 0 }),
    } as unknown as Response))
  })

  afterEach(() => {
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('uses the authenticated events endpoint with pagination and supported filters', async () => {
    const controller = new AbortController()
    await listEvents({ page: 2, page_size: 5, entity_type: 'RESOURCE', entity_id: 'C01', type: 'RESOURCE_UPDATED' }, { signal: controller.signal })

    expect(fetch).toHaveBeenCalledTimes(1)
    const [url, init] = vi.mocked(fetch).mock.calls[0]
    expect(String(url)).toBe('/api/events?page=2&page_size=5&entity_type=RESOURCE&entity_id=C01&type=RESOURCE_UPDATED')
    expect(init?.signal).toBeDefined()
    expect(init?.signal?.aborted).toBe(false)
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer event-service-test-token')
  })
})
