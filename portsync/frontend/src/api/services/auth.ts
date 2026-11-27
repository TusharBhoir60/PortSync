import { apiRequest } from '../client'
import { clearAccessToken, getAccessToken, setAccessToken } from '../tokenStore'
import type { LoginRequest, TokenResponse } from '../../types/api'

export async function login(credentials: LoginRequest, signal?: AbortSignal): Promise<TokenResponse> {
  const result = await apiRequest<TokenResponse>('/auth/login', {
    method: 'POST',
    body: credentials,
    auth: false,
    signal,
  })
  setAccessToken(result.access_token)
  return result
}

/**
 * The backend has no current-user endpoint. An authenticated resource read lets
 * the API validate a tab-restored token without decoding it in the browser.
 */
export async function verifySession(signal?: AbortSignal): Promise<void> {
  await apiRequest<unknown>('/resources', {
    query: { page: 1, page_size: 1 },
    signal,
  })
}

/** The backend has no logout endpoint; this clears the browser's tab-scoped token. */
export function logout(): void {
  clearAccessToken()
}

export function hasSession(): boolean {
  return getAccessToken() !== null
}
