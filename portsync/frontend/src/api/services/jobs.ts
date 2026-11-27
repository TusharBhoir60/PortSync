import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { JobCreate, JobStatus, JobUpdate, OperationalJob, Page, PageParams } from '../../types/api'

export interface JobFilters extends PageParams {
  status?: JobStatus
  container_id?: string
  release_from?: string
  release_to?: string
}

function versionHeaders(version: number): HeadersInit {
  return { 'If-Match': `"${version}"` }
}

export function listJobs(filters: JobFilters = {}, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<Page<OperationalJob>> {
  return apiRequest('/jobs', {
    ...options,
    query: {
      page: filters.page,
      page_size: filters.page_size,
      status: filters.status,
      container_id: filters.container_id,
      release_from: filters.release_from,
      release_to: filters.release_to,
    },
  })
}

export function getJob(id: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<OperationalJob> {
  return apiRequest(`/jobs/${id}`, options)
}

export function createJob(payload: JobCreate, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<OperationalJob> {
  return apiRequest('/jobs', { ...options, method: 'POST', body: payload })
}

export function updateJob(
  id: number,
  version: number,
  payload: JobUpdate,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<OperationalJob> {
  return apiRequest(`/jobs/${id}`, { ...options, method: 'PATCH', headers: versionHeaders(version), body: payload })
}

export function cancelJob(id: number, version: number, options: Pick<ApiRequestOptions, 'signal'> = {}): Promise<void> {
  return apiRequest(`/jobs/${id}`, { ...options, method: 'DELETE', headers: versionHeaders(version) })
}
