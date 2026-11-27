import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { Page, PageParams, YardSlot, YardSlotCreate, YardSlotUpdate } from '../../types/api'

export interface YardFilters extends PageParams {
  block?: string
  search?: string
}

export function listYardSlots(filters: YardFilters = {}, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Page<YardSlot>> {
  return apiRequest('/yard', { ...options, query: { page: filters.page, page_size: filters.page_size, block: filters.block, search: filters.search } })
}

export function getYardSlot(id: string, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<YardSlot> {
  return apiRequest(`/yard/${encodeURIComponent(id)}`, options)
}

export function createYardSlot(payload: YardSlotCreate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<YardSlot> {
  return apiRequest('/yard', { ...options, method: 'POST', body: payload })
}

export function updateYardSlot(id: string, payload: YardSlotUpdate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<YardSlot> {
  return apiRequest(`/yard/${encodeURIComponent(id)}`, { ...options, method: 'PATCH', body: payload })
}

/** The backend returns 409 while a yard slot is referenced or occupied. */
export function deleteYardSlot(id: string, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<void> {
  return apiRequest(`/yard/${encodeURIComponent(id)}`, { ...options, method: 'DELETE' })
}
