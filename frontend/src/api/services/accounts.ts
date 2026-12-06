import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { Page, AccountStatus, RegistrationPendingResponse, RegistrationRequest, UserAccount, UserRole } from '../../types/api'

export function registerAccount(payload: RegistrationRequest, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<RegistrationPendingResponse> {
  return apiRequest('/auth/register', { ...options, method: 'POST', auth: false, audience: 'account', body: payload })
}

export function listAccounts(
  accountStatus: AccountStatus,
  page = 1,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<Page<UserAccount>> {
  return apiRequest('/users', { ...options, query: { account_status: accountStatus, page, page_size: 100 } })
}

export function approveAccount(userId: number, role: UserRole, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<UserAccount> {
  return apiRequest(`/users/${userId}/approve`, { ...options, method: 'POST', body: { role } })
}

export function rejectAccount(userId: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<UserAccount> {
  return apiRequest(`/users/${userId}/reject`, { ...options, method: 'POST' })
}

export function deactivateAccount(userId: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<UserAccount> {
  return apiRequest(`/users/${userId}/deactivate`, { ...options, method: 'POST' })
}

export function reactivateAccount(userId: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<UserAccount> {
  return apiRequest(`/users/${userId}/reactivate`, { ...options, method: 'POST' })
}
