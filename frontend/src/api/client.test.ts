import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiRequest, ApiError, API_BASE_URL, getValidationIssues, UNAUTHORIZED_EVENT } from './client'
import { clearAccessToken, getAccessToken, setAccessToken } from './tokenStore'

function response(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 500 ? 'Internal Server Error' : '',
    headers: { get: () => 'application/json' },
    text: async () => payload === undefined ? '' : JSON.stringify(payload),
  } as unknown as Response
}

describe('central API client', () => {
  beforeEach(() => {
    clearAccessToken()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('uses /api by default and attaches the stored bearer token', async () => {
    expect(API_BASE_URL).toBe('/api')
    setAccessToken('test-access-token')
    vi.mocked(fetch).mockResolvedValue(response({ result: 'ok' }))

    await expect(apiRequest<{ result: string }>('/vessels')).resolves.toEqual({ result: 'ok' })
    const [, init] = vi.mocked(fetch).mock.calls[0]
    expect(new Headers(init?.headers).get('authorization')).toBe('Bearer test-access-token')
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe('/api/vessels')
  })

  it('rejects authenticated requests locally when no token is stored', async () => {
    await expect(apiRequest('/vessels')).rejects.toMatchObject({ code: 'UNAUTHENTICATED', status: 401 })
    expect(fetch).not.toHaveBeenCalled()
  })

  it('serializes JSON, adds content headers, and supports HTTP methods', async () => {
    setAccessToken('method-token')
    vi.mocked(fetch).mockResolvedValue(response({ ok: true }))

    for (const method of ['POST', 'PATCH', 'PUT', 'DELETE'] as const) {
      await apiRequest('/items', { method, body: { name: 'Box' } })
    }

    for (const [, init] of vi.mocked(fetch).mock.calls) {
      expect(new Headers(init?.headers).get('content-type')).toBe('application/json')
      expect(init?.body).toBe(JSON.stringify({ name: 'Box' }))
    }
    expect(vi.mocked(fetch).mock.calls.map(([, init]) => init?.method)).toEqual(['POST', 'PATCH', 'PUT', 'DELETE'])
  })

  it('encodes filters and handles an empty 204 response', async () => {
    setAccessToken('query-token')
    vi.mocked(fetch).mockResolvedValueOnce(response(undefined, 204))

    await expect(apiRequest<void>('/yard/slot', { method: 'DELETE', query: { page: 2, search: 'A B', omitted: undefined } })).resolves.toBeUndefined()
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe('/api/yard/slot?page=2&search=A+B')
  })

  it.each([
    [400, 'BAD_REQUEST'],
    [401, 'UNAUTHENTICATED'],
    [403, 'FORBIDDEN'],
    [404, 'NOT_FOUND'],
    [409, 'STALE_VERSION'],
    [422, 'VALIDATION_ERROR'],
    [500, 'SERVER_ERROR'],
  ])('parses the backend error envelope for HTTP %s', async (status, code) => {
    setAccessToken('error-token')
    vi.mocked(fetch).mockResolvedValue(response({ code, message: 'Request rejected', details: { fields: ['name'] } }, status))

    await expect(apiRequest('/vessels')).rejects.toMatchObject({
      name: 'ApiError', status, code, message: 'Request rejected', details: { fields: ['name'] },
    })
  })

  it('provides field paths and messages from FastAPI validation errors', async () => {
    setAccessToken('validation-token')
    vi.mocked(fetch).mockResolvedValue(response({
      code: 'VALIDATION_ERROR',
      message: 'Request validation failed',
      details: { errors: [{ type: 'missing', loc: ['body', 'name'], msg: 'Field required', input: null }] },
    }, 422))

    try {
      await apiRequest('/vessels', { method: 'POST', body: {} })
      throw new Error('Expected API request to fail')
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError)
      expect(getValidationIssues(error as ApiError)).toEqual([
        { path: ['body', 'name'], message: 'Field required', type: 'missing' },
      ])
    }
  })

  it('clears an expired token and emits the unauthorized event on 401', async () => {
    setAccessToken('expired-token')
    const onUnauthorized = vi.fn()
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    vi.mocked(fetch).mockResolvedValue(response({ code: 'UNAUTHENTICATED', message: 'Expired', details: {} }, 401))

    await expect(apiRequest('/vessels')).rejects.toBeInstanceOf(ApiError)
    expect(getAccessToken()).toBeNull()
    expect(onUnauthorized).toHaveBeenCalledOnce()
    window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  })

  it('keeps the token on 403 because authorization failure does not mean the session expired', async () => {
    setAccessToken('valid-token')
    vi.mocked(fetch).mockResolvedValue(response({ code: 'FORBIDDEN', message: 'Denied', details: {} }, 403))

    await expect(apiRequest('/vessels')).rejects.toMatchObject({ status: 403, code: 'FORBIDDEN' })
    expect(getAccessToken()).toBe('valid-token')
  })

  it('reports network failures with a typed error', async () => {
    setAccessToken('network-token')
    vi.mocked(fetch).mockRejectedValue(new TypeError('connection reset'))

    await expect(apiRequest('/vessels')).rejects.toMatchObject({ status: 0, code: 'NETWORK_ERROR' })
  })

  it('preserves caller cancellation and reports configured timeouts', async () => {
    setAccessToken('abort-token')
    vi.mocked(fetch).mockImplementation((_input, init) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    }))
    const controller = new AbortController()
    const cancelled = apiRequest('/vessels', { signal: controller.signal })
    controller.abort()
    await expect(cancelled).rejects.toMatchObject({ name: 'AbortError' })
    await expect(apiRequest('/vessels', { timeoutMs: 1 })).rejects.toMatchObject({ status: 0, code: 'TIMEOUT' })
  })
})
