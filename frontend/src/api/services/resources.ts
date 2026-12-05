import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { Page, PortResource, ResourceFilters } from '../../types/api'

export type ResourceUpdate = Partial<Pick<PortResource, 'status' | 'health_pct' | 'fuel_pct' | 'position'>>
export type ResourceCreate = Pick<PortResource, 'id' | 'type'> & ResourceUpdate

export function listResources(
  filters: ResourceFilters = {},
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<Page<PortResource>> {
  return apiRequest('/resources', {
    ...options,
    query: {
      page: filters.page,
      page_size: filters.page_size,
      type: filters.type,
      status: filters.status,
    },
  })
}

export function getResource(id: string, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<PortResource> {
  return apiRequest('/resources/' + encodeURIComponent(id), options)
}

export function createResource(body: ResourceCreate): Promise<PortResource> {
  return apiRequest('/resources', { method: 'POST', body })
}

export function updateResource(id: string, version: number, body: ResourceUpdate): Promise<PortResource> {
  return apiRequest('/resources/' + encodeURIComponent(id), {
    method: 'PATCH', body, headers: { 'If-Match': '"' + version + '"' },
  })
}

export function deleteResource(id: string, version: number): Promise<void> {
  return apiRequest('/resources/' + encodeURIComponent(id), {
    method: 'DELETE', headers: { 'If-Match': '"' + version + '"' },
  })
}
