import { ApiError, apiRequest } from '../client'
import { clearAccessToken, getAccessToken, hasEvaluatorSession, setAccessToken } from '../tokenStore'
import type { CurrentUser, LoginRequest, TokenResponse, UserRole } from '../../types/api'

const USER_ROLES: readonly UserRole[] = [
  'ADMIN', 'PORT_OPERATOR', 'EQUIPMENT_OPERATOR', 'YARD_OPERATOR', 'CUSTOMS_DISPATCH',
]

export async function login(credentials: LoginRequest, signal?: AbortSignal): Promise<TokenResponse> {
  const result = await apiRequest<TokenResponse>('/auth/login', {
    method: 'POST',
    body: credentials,
    auth: false,
    audience: 'account',
    signal,
  })
  setAccessToken(result.access_token)
  return result
}

export async function startDemo(): Promise<void> {
  const result = await apiRequest<TokenResponse>('/auth/demo', {
    method: 'POST', auth: false, audience: 'evaluator', timeoutMs: 90_000,
  })
  setAccessToken(result.access_token, true)
}

/** Fetches identity and role only from the authenticated backend response. */
export async function getCurrentUser(signal?: AbortSignal): Promise<CurrentUser> {
  const value = await apiRequest<unknown>('/auth/me', { signal })
  if (!isCurrentUser(value)) {
    throw new ApiError({
      code: 'INVALID_IDENTITY_RESPONSE',
      message: 'The PortSync API returned an invalid identity response.',
      details: {},
    }, 502)
  }
  return value
}

function isCurrentUser(value: unknown): value is CurrentUser {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
  const candidate = value as Record<string, unknown>
  return typeof candidate.id === 'number'
    && Number.isSafeInteger(candidate.id)
    && (hasEvaluatorSession() ? candidate.id === -1 : candidate.id > 0)
    && typeof candidate.name === 'string'
    && candidate.name.trim().length > 0
    && typeof candidate.role === 'string'
    && (hasEvaluatorSession() ? candidate.role === 'DEMO_VIEWER' : USER_ROLES.includes(candidate.role as UserRole))
}

/** The backend has no logout endpoint; this clears the browser's tab-scoped token. */
export function logout(): void {
  clearAccessToken()
}

export function hasSession(): boolean {
  return getAccessToken() !== null
}
