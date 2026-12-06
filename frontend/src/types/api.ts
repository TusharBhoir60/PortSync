export type ApiErrorDetails = Record<string, unknown>

export interface ApiErrorEnvelope {
  code: string
  message: string
  details: ApiErrorDetails
}

export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export interface PageParams {
  page?: number
  page_size?: number
}

export type UserRole = 'ADMIN' | 'PORT_OPERATOR' | 'EQUIPMENT_OPERATOR' | 'YARD_OPERATOR' | 'CUSTOMS_DISPATCH'
export type AccountStatus = 'PENDING' | 'ACTIVE' | 'REJECTED' | 'DISABLED'

export interface UserAccount {
  id: number
  name: string
  email: string
  role: UserRole | null
  active: boolean
  account_status: AccountStatus
}

export interface RegistrationRequest {
  name: string
  email: string
  password: string
  password_confirmation: string
}

export interface RegistrationPendingResponse {
  message: string
  account_status: 'PENDING'
}

export interface CurrentUser {
  id: number
  name: string
  role: UserRole
  evaluation_mvp?: boolean
}

export interface LoginRequest {
  email: string
  password: string
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
}

export type VisitStatus = 'APPROACHING' | 'WAITING' | 'DOCKED' | 'OPERATING' | 'COMPLETED' | 'CANCELLED'
export type ResourceType = 'BERTH' | 'CRANE' | 'TRUCK' | 'RAIL_BAY' | 'GATE'
export type ResourceStatus = 'AVAILABLE' | 'RESERVED' | 'OCCUPIED' | 'OPERATING' | 'RELEASED' | 'FAULT' | 'MAINTENANCE' | 'OFFLINE'
export type ContainerStatus = 'WAITING' | 'ALLOCATED' | 'MOVING' | 'STORED' | 'DISPATCHED'
export type ClearanceStatus = 'PENDING' | 'CLEARED' | 'HELD'
export type JobStatus = 'PENDING' | 'PLANNED' | 'ACTIVE' | 'HELD' | 'COMPLETED' | 'CANCELLED'
export type DispatchMode = 'RAIL' | 'ROAD'
export type DispatchStatus = 'PENDING' | 'DISPATCHED' | 'CANCELLED'
export type DecimalString = string

export interface Vessel {
  id: number
  imo: string
  name: string
}

export interface VesselCreate {
  imo: string
  name: string
}

export type VesselUpdate = Partial<VesselCreate>

export interface VesselVisit {
  id: number
  vessel_id: number
  eta: string
  ata: string | null
  departed_at: string | null
  cargo_type: string | null
  status: VisitStatus
  version: number
}

export interface PortResource {
  id: string
  type: ResourceType
  status: ResourceStatus
  health_pct: DecimalString | null
  fuel_pct: DecimalString | null
  position: Record<string, unknown> | null
  version: number
}

export interface ResourceFilters extends PageParams {
  type?: ResourceType
  status?: ResourceStatus
}

export interface VesselVisitCreate {
  vessel_id: number
  eta: string
  ata?: string | null
  departed_at?: string | null
  cargo_type?: string | null
  status?: VisitStatus
}

export type VesselVisitUpdate = Partial<Omit<VesselVisitCreate, 'status'>> & { status?: VisitStatus }

export interface YardSlot {
  id: string
  block: string
  position: Record<string, unknown> | null
  capacity: number
  occupied: number
}

export interface YardSlotCreate {
  id: string
  block: string
  position?: Record<string, unknown> | null
  capacity?: number
}

export type YardSlotUpdate = Partial<Omit<YardSlotCreate, 'id'>>

export interface ContainerRecord {
  id: string
  visit_id: number | null
  type: string
  size_ft: number
  weight_kg: DecimalString
  cargo_category: string | null
  origin: string | null
  destination: string | null
  yard_slot_id: string | null
  status: ContainerStatus
  clearance: ClearanceStatus
  version: number
}

export interface ContainerCreate {
  id: string
  visit_id?: number | null
  type: string
  size_ft: number
  weight_kg: DecimalString | number
  cargo_category?: string | null
  origin?: string | null
  destination?: string | null
  yard_slot_id?: string | null
  status?: ContainerStatus
  clearance?: ClearanceStatus
}

export type ContainerUpdate = Partial<Omit<ContainerCreate, 'id'>>

export interface OperationalJob {
  id: number
  container_id: string
  origin: string
  destination: string
  release_at: string
  deadline_at: string
  ready_at: string | null
  completed_at: string | null
  status: JobStatus
  version: number
}

export interface SchedulingEligibilityItem {
  job_id: number
  status: 'ELIGIBLE' | 'INELIGIBLE' | 'INDETERMINATE'
  reasons: string[]
  requirement_role_count: number
  candidate_resource_ids: string[]
  duration_profile_id: number | null
  duration_profile_version: number | null
}

export interface SchedulingEligibilityResponse {
  data_snapshot_at: string
  horizon_starts_at: string
  horizon_ends_at: string
  items: SchedulingEligibilityItem[]
}

export interface OptimizationRequest {
  schema_version: '1.0' | '1.1'
  job_ids: number[]
  horizon: { starts_at: string; ends_at: string }
  solver_configuration: {
    max_time_seconds: number
    max_jobs: number
    random_seed: number
    num_search_workers: number
  }
  objective_configuration: {
    primary: 'MINIMIZE_UNASSIGNED_JOBS'
    minimize_resource_idle_time: boolean
  }
}

export interface OptimizationAssignment {
  job_id: number
  resource_id: string
  starts_at: string
  ends_at: string
  duration_profile_id: number
  duration_profile_version: number
  duration_provenance?: 'SYNTHETIC' | 'APPROVED_STUDY' | 'MEASURED'
}

export interface OptimizationExcludedJob {
  job_id: number
  reasons: string[]
  validation_status: 'INELIGIBLE' | 'INDETERMINATE' | 'UNSUPPORTED'
}

export interface OptimizationObjectiveStage {
  stage: 'MINIMIZE_UNASSIGNED_JOBS' | 'MINIMIZE_TOTAL_TARDINESS' | 'MINIMIZE_RESOURCE_IDLE_TIME'
  requested: boolean
  solver_status: 'OPTIMAL' | 'FEASIBLE' | 'INFEASIBLE' | 'UNKNOWN' | null
  objective_value: number | null
  best_bound: number | null
  elapsed_ms: number | null
  model_validation_ms: number | null
  remaining_budget_ms: number | null
  skipped_reason: string | null
}

export interface OptimizationApiResponse {
  approvalToken?: string
  schema_version: '1.0' | '1.1'
  outcome: 'SOLVER_RESULT' | 'NO_ELIGIBLE_JOBS'
  result_status: 'PROPOSAL' | 'NO_SOLUTION' | 'NO_ELIGIBLE_JOBS'
  solver_status: 'OPTIMAL' | 'FEASIBLE' | 'INFEASIBLE' | 'UNKNOWN' | 'NOT_RUN'
  execution_feasibility: 'NOT_EVALUATED'
  data_snapshot_at: string
  horizon: { starts_at: string; ends_at: string }
  assignments: OptimizationAssignment[]
  unassigned_jobs: Array<{ job_id: number; reason: string }>
  excluded_jobs: OptimizationExcludedJob[]
  objective_value: number | null
  objective_configuration: {
    primary: 'MINIMIZE_UNASSIGNED_JOBS'
    soft_deadline_policy: null
    minimize_resource_idle_time: boolean
  }
  objective_stages: OptimizationObjectiveStage[]
  lexicographic_optimality_established: boolean
  objective_metrics: {
    eligible_job_count: number | null
    assigned_count: number | null
    unassigned_count: number | null
    total_tardiness_seconds: number | null
    tardiness_objective_value: number | null
    resource_idle_time_value: number | null
    objective_bound: number | null
    primary_objective_bound: number | null
    deadline_objective_policy: string | null
    deadline_policy_approval_reference: string | null
    deadline_policy_approval_verified: false
  }
  solver_configuration: OptimizationRequest['solver_configuration']
  solver_metadata: {
    ortools_version: string
    configured_limit_ms: number
    request_elapsed_ms: number
    elapsed_ms: number
    solver_elapsed_ms: number
    model_build_elapsed_ms: number
    model_validation_elapsed_ms: number
    validation_elapsed_ms: number
    snapshot_preparation_ms: number | null
    num_search_workers: number
    random_seed: number
    max_jobs: number
    input_provenance: 'OPERATIONAL_SNAPSHOT' | 'ACADEMIC_SNAPSHOT'
  }
  unresolved_constraints: string[]
  validation: {
    status: 'VALID' | 'NOT_RUN'
    findings: Array<{ code: string; message: string; job_id: number | null; resource_id: string | null }>
  }
}

export interface OperationalEvent {
  id: number
  entity_type: string
  entity_id: string
  type: string
  actor_id: number | null
  occurred_at: string
  details: Record<string, unknown>
}

export interface JobCreate {
  container_id: string
  origin: string
  destination: string
  release_at: string
  deadline_at: string
  status?: JobStatus
}

export type JobUpdate = Partial<JobCreate> & {
  ready_at?: string | null
  completed_at?: string | null
}

export interface DispatchRecord {
  id: number
  container_id: string
  mode: DispatchMode
  bay_id: string | null
  destination: string
  planned_at: string
  actual_at: string | null
  status: DispatchStatus
}

export interface DispatchCreate {
  container_id: string
  mode: DispatchMode
  bay_id?: string | null
  destination: string
  planned_at: string
  actual_at?: string | null
  status?: DispatchStatus
}

export type DispatchUpdate = Partial<DispatchCreate>
