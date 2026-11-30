import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiRequest } from '../client'
import { getCurrentUser, hasSession, login, logout } from './auth'
import { clearAccessToken, getAccessToken, setAccessToken } from '../tokenStore'

function jsonResponse(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    statusText: 'OK',
    headers: { get: () => 'application/json' },
    text: async () => JSON.stringify(payload),
  } as unknown as Response
}

describe('auth service', () => {
  beforeEach(() => {
    clearAccessToken()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    clearAccessToken()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('uses the backend token response and stores only the access token for this tab', async () => {
    const tokenResponse = { access_token: 'signed-token', token_type: 'bearer' as const, expires_in: 3600 }
    vi.mocked(fetch).mockResolvedValue(jsonResponse(tokenResponse))

    await expect(login({ email: 'operator@example.test', password: 'not-stored' })).resolves.toEqual(tokenResponse)
    expect(fetch).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ email: 'operator@example.test', password: 'not-stored' }),
    }))
    expect(hasSession()).toBe(true)
    expect(getAccessToken()).toBe('signed-token')
    expect(sessionStorage.length).toBe(1)
    expect(sessionStorage.getItem('portsync.access_token')).toBe('signed-token')
    expect(sessionStorage.getItem('password')).toBeNull()
  })

  it('performs local-only logout because the backend has no logout route', async () => {
    vi.mocked(fetch).mockResolvedValue(jsonResponse({ ok: true }))
    await login({ email: 'operator@example.test', password: 'password' })
    logout()

    expect(hasSession()).toBe(false)
    expect(getAccessToken()).toBeNull()
    expect(fetch).toHaveBeenCalledOnce()
  })

  it('loads the verified current identity through the authenticated API client', async () => {
    const identity = { id: 42, name: 'Verified Operator', role: 'PORT_OPERATOR' }
    setAccessToken('opaque-test-token')
    vi.mocked(fetch).mockResolvedValue(jsonResponse(identity))

    await expect(getCurrentUser()).resolves.toEqual(identity)
    expect(fetch).toHaveBeenLastCalledWith('/api/auth/me', expect.objectContaining({
      method: 'GET',
      headers: expect.any(Headers),
    }))
    const [, init] = vi.mocked(fetch).mock.calls.at(-1)!
    expect(new Headers(init?.headers).get('authorization')).toBe('Bearer opaque-test-token')
  })

  it('rejects malformed or unsupported current-user responses', async () => {
    setAccessToken('opaque-test-token')
    vi.mocked(fetch).mockResolvedValue(jsonResponse({ id: 42, name: 'Operator', role: 'UNKNOWN' }))
    await expect(getCurrentUser()).rejects.toMatchObject({ code: 'INVALID_IDENTITY_RESPONSE', status: 502 })
  })

  it('supports public requests without a token for login and health routes', async () => {
    vi.mocked(fetch).mockResolvedValue(jsonResponse({ status: 'ok' }))

    await expect(apiRequest('/health/ready', { auth: false })).resolves.toEqual({ status: 'ok' })
    const [, init] = vi.mocked(fetch).mock.calls[0]
    expect(new Headers(init?.headers).has('authorization')).toBe(false)
  })
})
