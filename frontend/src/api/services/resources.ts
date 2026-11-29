import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { Page, PortResource, ResourceFilters } from '../../types/api'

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
