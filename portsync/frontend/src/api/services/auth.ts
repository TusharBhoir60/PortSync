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

/** The backend has no logout endpoint; this clears the browser's tab-scoped token. */
export function logout(): void {
  clearAccessToken()
}

export function hasSession(): boolean {
  return getAccessToken() !== null
}
