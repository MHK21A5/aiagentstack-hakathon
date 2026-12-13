export type PolicyDecision = 'ALLOW' | 'REVIEW' | 'BLOCK'
export type Decision = PolicyDecision

export type ContractStatus =
  | 'DRAFT'
  | 'PENDING_APPROVAL'
  | 'ACTIVE'
  | 'REVOKED'
  | 'EXPIRED'
  | 'UNKNOWN'

export type ApprovalStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'REJECTED'
  | 'REVOKED'
  | 'EXPIRED'
  | 'UNKNOWN'

export type ApprovalDecision = 'APPROVE' | 'REJECT'

export type ExecutionStatus =
  | 'NOT_STARTED'
  | 'PENDING'
  | 'RUNNING'
  | 'SUCCEEDED'
  | 'FAILED'
  | 'BLOCKED'
  | 'UNKNOWN'

// UI badge union supporting ExecutionStatus, ApprovalStatus, and legacy/fixture states
export type ActionState =
  | ExecutionStatus
  | ApprovalStatus
  | 'REVIEW'
  | 'WAITING_APPROVAL'
  | 'EXECUTING'

export type RunState =
  | 'NOT_STARTED'
  | 'PENDING'
  | 'WAITING_APPROVAL'
  | 'RUNNING'
  | 'SUCCEEDED'
  | 'FAILED'
  | 'BLOCKED'
  | 'PAUSED'
  | 'STOPPED'
  | 'REVOKING'
  | 'UNKNOWN'

export type TransportMode = 'fixture' | 'real'

export type ErrorCode =
  | 'VALIDATION_ERROR'
  | 'POLICY_BLOCKED'
  | 'CONTRACT_NOT_FOUND'
  | 'AUDIT_EVENT_NOT_FOUND'
  | 'CONTRACT_EXPIRED'
  | 'CONTRACT_REVOKED'
  | 'CONTRACT_NOT_ACTIVE'
  | 'APPROVAL_REQUIRED'
  | 'APPROVAL_CONFLICT'
  | 'DIGEST_MISMATCH'
  | 'VERSION_MISMATCH'
  | 'EXECUTION_LIMIT_EXCEEDED'
  | 'EXECUTION_FAILED'
  | 'UNAUTHORIZED'
  | 'FORBIDDEN'
  | 'INTERNAL_ERROR'

export interface ErrorDetail {
  code: ErrorCode | string
  message: string
  field?: string | null
  details?: Record<string, unknown> | null
}

export interface ErrorResponse {
  api_version?: string
  error: ErrorDetail
  request_id?: string | null
  timestamp: string
}

// Backend v1 schema types (app/schemas/v1/)
export interface AgentIdentity {
  agent_id: string
  agent_name: string
}

export interface ActionRequest {
  action: string
  target: string
  namespace: string
  parameters: Record<string, unknown>
}

export interface ContractConstraints {
  requires_approval: boolean
  max_executions: number
  expires_in_seconds: number
}

export interface ContractCreatePayload {
  agent: AgentIdentity
  requested_by: string
  action: ActionRequest
  constraints: ContractConstraints
}

export interface ContractResponse {
  contract_id: string
  version: number
  status: ContractStatus
  agent: AgentIdentity
  action: ActionRequest
  constraints: ContractConstraints
  policy_decision: PolicyDecision
  digest: string
  created_at: string
  expires_at: string
}

export interface ApprovalRequestPayload {
  contract_id: string
  contract_version: number
  digest: string
  decision: ApprovalDecision
}

export interface ApprovalResponse {
  approval_id: string
  contract_id: string
  contract_version: number
  digest: string
  decision: ApprovalDecision
  approval_status: ApprovalStatus
  contract_status: ContractStatus
  created_at: string
  decided_at: string
}

export interface ExecutionResponse {
  execution_id: string
  contract_id: string
  status: ExecutionStatus
  result?: Record<string, unknown> | null
  error?: ErrorDetail | null
}

export interface PodSummary {
  name: string
  phase: string | null
  restarts: number
}

export interface ClusterDeploymentStatus {
  decision: 'ALLOW' | 'BLOCK'
  reason_code: string
  namespace?: string | null
  deployment?: string | null
  desired_replicas?: number | null
  ready_replicas?: number | null
  available_replicas?: number | null
  updated_replicas?: number | null
  image?: string | null
  rollout_complete?: boolean | null
  pods: PodSummary[]
}

// UI view models (mapped from ContractResponse in real mode, or served by fixtures.ts)
export interface ContractInfo {
  id: string
  target: string
  tools: string[]
  replicas: {
    min: number
    max: number
    current: number
  }
  durationMinutes: number
  status: ContractStatus
  policyDecision?: PolicyDecision
  requiresApproval?: boolean
  createdAt?: string
  runState: RunState
  expiresAt: string
  confirmed: boolean
  otherContractsCount?: number
}

export interface ApprovalAction {
  id: string
  tool: string
  normalizedArgs: Record<string, unknown>
  riskText: string
  deadline: string
  action_digest: string
  version: number
  state: ActionState
  decision: Decision
  reasonCode?: string
}

export interface AuditEntry {
  id: string
  timestamp: string
  tool: string
  decision: Decision | null
  state: ActionState
  actionId: string
  reasonCode?: string
  errorCode?: string | null
  eventType?: string
  requestedBy?: string
  contractId?: string | null
  contractVersion?: number | null
  approvalStatus?: string | null
  executionStatus?: string | null
  reason?: string
}

export interface ApproveRequest {
  action_digest: string
  expected_version: number
}

export interface ApproveResponse {
  id: string
  state: ActionState
  queued?: boolean
}

export interface StartRunRequest {
  contract_id: string
  objective?: string
}

export type ProposerProviderKind = 'rules' | 'ollama' | 'openai_compat'
export type ProposalAction = 'none' | 'scale_deployment' | 'restart_deployment'
export type ProposalConfidence = 'low' | 'medium' | 'high'
export type CouncilStatus = 'consensus' | 'split' | 'no_proposal' | 'no_evidence'

export interface ProposerProvider {
  id: string
  kind: ProposerProviderKind
  model: string
  key_configured: boolean
}

export interface ProposerRecord {
  agent_id: string
  name: string
  provider_id: string
  enabled: boolean
  created_by: string
  created_at: string
  provider_kind: ProposerProviderKind | null
  model: string | null
}

export interface ProposerCreatePayload {
  name: string
  provider_id: string
}

export interface ProposalDecision {
  observation: string
  proposed_action: ProposalAction
  replicas: number | null
  explanation: string
  confidence: ProposalConfidence
}

export interface CouncilMember {
  agent_id: string
  name: string
  provider_id: string
  model: string
  valid: boolean
  proposal: ProposalDecision | null
  reason_code: string | null
}

export interface ProposalEvidenceSummary {
  desired: number | null
  ready: number | null
  available: number | null
  updated: number | null
  image: string | null
  pods: Array<{ phase: string; restart_count: number }>
}

export interface AgentProposalResponse {
  status: CouncilStatus
  reason_code: string | null
  members: CouncilMember[]
  consensus_proposal: ProposalDecision | null
  review_hint: boolean
  evidence_summary: ProposalEvidenceSummary | null
}
