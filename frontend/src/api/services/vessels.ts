import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { Page, PageParams, Vessel, VesselCreate, VesselUpdate } from '../../types/api'

export interface VesselFilters extends PageParams {
  search?: string
}

export function listVessels(filters: VesselFilters = {}, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Page<Vessel>> {
  return apiRequest('/vessels', { ...options, query: { page: filters.page, page_size: filters.page_size, search: filters.search } })
}

export function getVessel(id: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Vessel> {
  return apiRequest(`/vessels/${id}`, options)
}

export function createVessel(payload: VesselCreate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Vessel> {
  return apiRequest('/vessels', { ...options, method: 'POST', body: payload })
}

export function updateVessel(id: number, payload: VesselUpdate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Vessel> {
  return apiRequest(`/vessels/${id}`, { ...options, method: 'PATCH', body: payload })
}

/** The backend only permits deleting a vessel with no visits. */
export function deleteVessel(id: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<void> {
  return apiRequest(`/vessels/${id}`, { ...options, method: 'DELETE' })
}
