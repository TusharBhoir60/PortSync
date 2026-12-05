import { apiRequest } from '../client'
import type { ApiRequestOptions } from '../client'
import type { OptimizationApiResponse, OptimizationRequest, SchedulingEligibilityResponse } from '../../types/api'

export interface EligibilityRequest {
  job_ids: number[]
  starts_at: string
  ends_at: string
}

export function checkSchedulingEligibility(
  payload: EligibilityRequest,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<SchedulingEligibilityResponse> {
  return apiRequest('/operations/scheduling/eligibility', { ...options, method: 'POST', body: payload })
}

export async function requestOptimizationProposal(
  payload: OptimizationRequest,
  options: Pick<ApiRequestOptions, 'signal'> = {},
): Promise<OptimizationApiResponse> {
  let approvalToken: string | null = null
  const proposal = await apiRequest<OptimizationApiResponse>('/operations/scheduling/optimization', {
    ...options, method: 'POST', body: payload,
    onResponseHeaders: headers => { approvalToken = headers.get('X-Academic-Proposal') },
  })
  return approvalToken ? { ...proposal, approvalToken } : proposal
}
