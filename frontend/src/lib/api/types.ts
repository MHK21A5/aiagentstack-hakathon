export type ActionState =
  | 'REVIEW'
  | 'APPROVED'
  | 'EXECUTING'
  | 'SUCCEEDED'
  | 'FAILED'
  | 'UNKNOWN'

export type Decision = 'ALLOW' | 'REVIEW' | 'BLOCK'

export type ContractStatus = 'ACTIVE' | 'PENDING' | 'REVOKED' | 'EXPIRED' | 'UNKNOWN'

export type RunState = 'RUNNING' | 'PAUSED' | 'STOPPED' | 'REVOKING' | 'UNKNOWN'

export type TransportMode = 'fixture' | 'real'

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
  runState: RunState
  expiresAt: string
  confirmed: boolean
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
  decision: Decision
  state: ActionState
  actionId: string
  reasonCode?: string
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
  objective: string
}
