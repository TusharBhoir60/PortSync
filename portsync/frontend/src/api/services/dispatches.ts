import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { DispatchCreate, DispatchMode, DispatchRecord, DispatchStatus, DispatchUpdate, Page, PageParams } from '../../types/api'

export interface DispatchFilters extends PageParams {
  status?: DispatchStatus
  mode?: DispatchMode
  container_id?: string
  bay_id?: string
}

export function listDispatches(
  filters: DispatchFilters = {},
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<Page<DispatchRecord>> {
  return apiRequest('/dispatches', {
    ...options,
    query: {
      page: filters.page,
      page_size: filters.page_size,
      status: filters.status,
      mode: filters.mode,
      container_id: filters.container_id,
      bay_id: filters.bay_id,
    },
  })
}

export function getDispatch(id: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<DispatchRecord> {
  return apiRequest(`/dispatches/${id}`, options)
}

export function createDispatch(payload: DispatchCreate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<DispatchRecord> {
  return apiRequest('/dispatches', { ...options, method: 'POST', body: payload })
}

export function updateDispatch(
  id: number,
  payload: DispatchUpdate,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<DispatchRecord> {
  return apiRequest(`/dispatches/${id}`, { ...options, method: 'PATCH', body: payload })
}

/** The backend's DELETE operation cancels a pending dispatch. */
export function cancelDispatch(id: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<void> {
  return apiRequest(`/dispatches/${id}`, { ...options, method: 'DELETE' })
}
