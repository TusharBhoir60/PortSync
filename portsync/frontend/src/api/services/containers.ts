import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type {
  ClearanceStatus,
  ContainerCreate,
  ContainerRecord,
  ContainerStatus,
  ContainerUpdate,
  Page,
  PageParams,
} from '../../types/api'

export interface ContainerFilters extends PageParams {
  status?: ContainerStatus
  clearance?: ClearanceStatus
  visit_id?: number
  yard_slot_id?: string
  search?: string
}

function versionHeaders(version: number): HeadersInit {
  return { 'If-Match': `"${version}"` }
}

export function listContainers(
  filters: ContainerFilters = {},
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<Page<ContainerRecord>> {
  return apiRequest('/containers', {
    ...options,
    query: {
      page: filters.page,
      page_size: filters.page_size,
      status: filters.status,
      clearance: filters.clearance,
      visit_id: filters.visit_id,
      yard_slot_id: filters.yard_slot_id,
      search: filters.search,
    },
  })
}

export function getContainer(id: string, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<ContainerRecord> {
  return apiRequest(`/containers/${encodeURIComponent(id)}`, options)
}

export function createContainer(payload: ContainerCreate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<ContainerRecord> {
  return apiRequest('/containers', { ...options, method: 'POST', body: payload })
}

export function updateContainer(
  id: string,
  version: number,
  payload: ContainerUpdate,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<ContainerRecord> {
  return apiRequest(`/containers/${encodeURIComponent(id)}`, {
    ...options,
    method: 'PATCH',
    headers: versionHeaders(version),
    body: payload,
  })
}

/** The backend only deletes containers that have no job or dispatch references. */
export function deleteContainer(id: string, version: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<void> {
  return apiRequest(`/containers/${encodeURIComponent(id)}`, {
    ...options,
    method: 'DELETE',
    headers: versionHeaders(version),
  })
}
