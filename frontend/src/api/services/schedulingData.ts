import { apiRequest } from '../client'
import type { Page } from '../../types/api'

interface Capability {
  id: number
  code: string
  description: string
  active: boolean
}

interface RequirementInput {
  capability_id: number
  role_code: string
  operation_code: string
}

interface JobRequirement extends RequirementInput {
  id: number
  job_id: number
  capability_code: string
}

export function listCapabilities(page: number, signal: AbortSignal): Promise<Page<Capability>> {
  return apiRequest('/operations/scheduling/capabilities', { signal, query: { page, page_size: 100 } })
}

export function listJobRequirements(jobId: number, signal: AbortSignal): Promise<Page<JobRequirement>> {
  return apiRequest('/jobs/' + jobId + '/resource-requirements', { signal, query: { page_size: 100 } })
}

export function addJobRequirement(jobId: number, version: number, body: RequirementInput): Promise<JobRequirement> {
  return apiRequest('/jobs/' + jobId + '/resource-requirements', {
    method: 'POST', body, headers: { 'If-Match': '"' + version + '"' },
  })
}

export function removeJobRequirement(jobId: number, id: number, version: number): Promise<void> {
  return apiRequest('/jobs/' + jobId + '/resource-requirements/' + id, {
    method: 'DELETE', headers: { 'If-Match': '"' + version + '"' },
  })
}
