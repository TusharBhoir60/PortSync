import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearAccessToken, setAccessToken } from '../tokenStore'
import { approveAccount, deactivateAccount, listAccounts, reactivateAccount, registerAccount, rejectAccount } from './accounts'

function response(payload: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, statusText: '', headers: { get: () => 'application/json' }, text: async () => JSON.stringify(payload) } as unknown as Response
}

describe('account API service', () => {
  beforeEach(() => { setAccessToken('verified-admin-token'); vi.stubGlobal('fetch', vi.fn()) })
  afterEach(() => { clearAccessToken(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

  it('posts only the documented public registration fields without bearer auth', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ message: 'Pending review', account_status: 'PENDING' }, 202))
    const body = { name: 'Person', email: 'person@example.test', password: 'correct horse battery staple', password_confirmation: 'correct horse battery staple' }
    await registerAccount(body)
    expect(fetch).toHaveBeenCalledWith('/api/auth/register', expect.objectContaining({ method: 'POST', body: JSON.stringify(body) }))
    const [, init] = vi.mocked(fetch).mock.calls[0]
    expect(new Headers(init?.headers).has('authorization')).toBe(false)
  })

  it('uses exact user list filters and administrator transition routes', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ items: [], page: 1, page_size: 100, total: 0 }))
    await listAccounts('PENDING')
    expect(fetch).toHaveBeenLastCalledWith('/api/users?account_status=PENDING&page=1&page_size=100', expect.anything())
    await approveAccount(12, 'YARD_OPERATOR')
    expect(fetch).toHaveBeenLastCalledWith('/api/users/12/approve', expect.objectContaining({ method: 'POST', body: JSON.stringify({ role: 'YARD_OPERATOR' }) }))
    await rejectAccount(12)
    expect(fetch).toHaveBeenLastCalledWith('/api/users/12/reject', expect.objectContaining({ method: 'POST', body: undefined }))
    await deactivateAccount(12)
    expect(fetch).toHaveBeenLastCalledWith('/api/users/12/deactivate', expect.objectContaining({ method: 'POST' }))
    await reactivateAccount(12)
    expect(fetch).toHaveBeenLastCalledWith('/api/users/12/reactivate', expect.objectContaining({ method: 'POST' }))
  })
})
