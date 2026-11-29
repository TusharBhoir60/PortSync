import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { OperationalEvent, Page, PageParams } from '../../types/api'

export interface EventFilters extends PageParams {
  entity_type?: string
  entity_id?: string
  type?: string
}

export function listEvents(
  filters: EventFilters = {},
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<Page<OperationalEvent>> {
  return apiRequest('/events', {
    ...options,
    query: {
      page: filters.page,
      page_size: filters.page_size,
      entity_type: filters.entity_type,
      entity_id: filters.entity_id,
      type: filters.type,
    },
  })
}
