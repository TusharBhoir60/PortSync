import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { Page, PageParams, VesselVisit, VesselVisitCreate, VesselVisitUpdate, VisitStatus } from '../../types/api'

export interface VisitFilters extends PageParams {
  vessel_id?: number
  status?: VisitStatus
}

function versionHeaders(version: number): HeadersInit {
  return { 'If-Match': `"${version}"` }
}

export function listVisits(filters: VisitFilters = {}, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Page<VesselVisit>> {
  return apiRequest('/visits', {
    ...options,
    query: { page: filters.page, page_size: filters.page_size, vessel_id: filters.vessel_id, status: filters.status },
  })
}

export function getVisit(id: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<VesselVisit> {
  return apiRequest(`/visits/${id}`, options)
}

export function createVisit(payload: VesselVisitCreate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<VesselVisit> {
  return apiRequest('/visits', { ...options, method: 'POST', body: payload })
}

export function updateVisit(
  id: number,
  version: number,
  payload: VesselVisitUpdate,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<VesselVisit> {
  return apiRequest(`/visits/${id}`, { ...options, method: 'PATCH', headers: versionHeaders(version), body: payload })
}

export function cancelVisit(id: number, version: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<void> {
  return apiRequest(`/visits/${id}`, { ...options, method: 'DELETE', headers: versionHeaders(version) })
}
