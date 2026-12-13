import { fixtureTransport } from './fixtures'
import type {
  ActionRequest,
  ActionState,
  ApprovalAction,
  ApprovalResponse,
  ApproveRequest,
  ApproveResponse,
  AuditEntry,
  ClusterDeploymentStatus,
  ContractCreatePayload,
  ContractInfo,
  ContractResponse,
  Decision,
  ExecutionResponse,
  ErrorResponse,
  AgentProposalResponse,
  ProposerCreatePayload,
  ProposerProvider,
  ProposerRecord,
  TransportMode,
} from './types'

const rawApiUrl = (import.meta.env.VITE_API_URL as string | undefined)?.trim()
export const API_BASE_URL = rawApiUrl ? rawApiUrl.replace(/\/+$/, '') : ''
export const TRANSPORT_MODE: TransportMode = API_BASE_URL ? 'real' : 'fixture'
export const POLL_INTERVAL_MS = 3000
const ACCESS_TOKEN_KEY = 'agentshield_access_token'
const AUTH_USER_KEY = 'agentshield_auth_user'

export type AuthenticatedUser = {
  username: string
  role: 'AGENT' | 'APPROVER' | 'ADMIN' | 'AUDITOR'
  agent_id: string | null
}

export function getAuthenticatedUser(): AuthenticatedUser | null {
  if (typeof window === 'undefined') return null
  const raw = window.sessionStorage.getItem(AUTH_USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as AuthenticatedUser
  } catch {
    return null
  }
}

export function getAccessToken(): string | null {
  return typeof window === 'undefined'
    ? null
    : window.sessionStorage.getItem(ACCESS_TOKEN_KEY)
}

export function clearAccessToken(): void {
  if (typeof window !== 'undefined') {
    window.sessionStorage.removeItem(ACCESS_TOKEN_KEY)
    window.sessionStorage.removeItem(AUTH_USER_KEY)
    window.dispatchEvent(new Event('agentshield:session-expired'))
  }
}

export class ApiError extends Error {
  readonly status: number
  readonly code?: string

  constructor(status: number, message: string, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export function isEndpointUnavailableError(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || err.status === 405)
}

export function isGatewayUnreachableError(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 404 || err.status === 502)
}

export function buildApiUrl(v1Path: string): string {
  const normalizedPath = v1Path.startsWith('/') ? v1Path : `/${v1Path}`
  if (API_BASE_URL.endsWith('/api')) {
    return `${API_BASE_URL}${normalizedPath}`
  }
  return `${API_BASE_URL}/api${normalizedPath}`
}

function parseApiError(
  status: number,
  bodyText: string
): { message: string; code?: string } {
  if (!bodyText) return { message: `API error ${status}` }
  try {
    const parsed = JSON.parse(bodyText) as Partial<ErrorResponse>
    if (parsed?.error?.code && parsed?.error?.message) {
      const fieldSuffix = parsed.error.field ? ` (${parsed.error.field})` : ''
      return {
        message: `[${parsed.error.code}]${fieldSuffix} ${parsed.error.message}`,
        code: parsed.error.code,
      }
    }
  } catch {
    // Fall back to raw text when response is not an ErrorResponse JSON envelope
  }
  return { message: `API error ${status}: ${bodyText}` }
}

async function requestJson<T>(
  v1Path: string,
  init?: RequestInit
): Promise<{ status: number; data: T }> {
  const response = await fetch(buildApiUrl(v1Path), {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(getAccessToken()
        ? { Authorization: `Bearer ${getAccessToken()}` }
        : {}),
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
    const text = await response.text().catch(() => '')
    const { message, code } = parseApiError(response.status, text)
    if (response.status === 401 && !v1Path.endsWith('/auth/login')) {
      clearAccessToken()
    }
    throw new ApiError(response.status, message, code)
  }

  if (response.status === 204) {
    return { status: response.status, data: undefined as T }
  }

  const data = (await response.json().catch(() => ({}))) as T
  return { status: response.status, data }
}

export async function login(
  username: string,
  password: string
): Promise<AuthenticatedUser> {
  const { data } = await requestJson<{
    access_token: string
    token_type: 'bearer'
    user: AuthenticatedUser
  }>('/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  if (!data.access_token || data.token_type.toLowerCase() !== 'bearer') {
    throw new Error('The server returned an invalid sign-in response.')
  }
  window.sessionStorage.setItem(ACCESS_TOKEN_KEY, data.access_token)
  window.sessionStorage.setItem(AUTH_USER_KEY, JSON.stringify(data.user))
  return data.user
}

function formatContractTarget(action?: Partial<ActionRequest>): string {
  const rawTarget = action?.target?.trim()
  if (!rawTarget) return '—'
  const deploymentName = rawTarget.startsWith('deployment/')
    ? rawTarget.slice('deployment/'.length).trim()
    : rawTarget
  if (!deploymentName) return '—'
  const namespace = action?.namespace?.trim()
  return namespace ? `${namespace}/${deploymentName}` : deploymentName
}

function mapContractResponseToInfo(c: ContractResponse): ContractInfo {
  const replicasParam =
    typeof c.action?.parameters?.replicas === 'number'
      ? c.action.parameters.replicas
      : 1
  return {
    id: c.contract_id,
    target: formatContractTarget(c.action),
    tools: c.action?.action ? [c.action.action] : [],
    replicas: {
      min: 1,
      max: Math.max(3, replicasParam),
      current: replicasParam,
    },
    durationMinutes: Math.max(
      1,
      Math.round(c.constraints.expires_in_seconds / 60)
    ),
    status: c.status,
    policyDecision: c.policy_decision,
    requiresApproval: c.constraints.requires_approval,
    createdAt: c.created_at,
    runState: 'NOT_STARTED',
    expiresAt: c.expires_at,
    confirmed: c.status === 'ACTIVE',
  }
}

const CONTRACT_STATUS_PRIORITY: Record<string, number> = {
  PENDING_APPROVAL: 0,
  ACTIVE: 1,
}

export function selectWorkingContract(contracts: ContractResponse[]): {
  selected: ContractResponse | null
  otherCount: number
} {
  if (!Array.isArray(contracts) || contracts.length === 0) {
    return { selected: null, otherCount: 0 }
  }

  const sorted = [...contracts].sort((a, b) => {
    const timeA = Date.parse(a.created_at)
    const timeB = Date.parse(b.created_at)
    const validA = Number.isFinite(timeA) ? timeA : 0
    const validB = Number.isFinite(timeB) ? timeB : 0
    if (validB !== validA) {
      return validB - validA
    }
    const prioA = CONTRACT_STATUS_PRIORITY[a.status] ?? 2
    const prioB = CONTRACT_STATUS_PRIORITY[b.status] ?? 2
    return prioA - prioB
  })

  return {
    selected: sorted[0],
    otherCount: sorted.length - 1,
  }
}

export function selectContractForConfirmation(
  contracts: ContractResponse[],
  contractId?: string
): ContractResponse | null {
  if (contractId) {
    return (
      contracts.find((contract) => contract.contract_id === contractId) ?? null
    )
  }
  return (
    contracts.find((contract) => contract.status === 'PENDING_APPROVAL') ??
    contracts.find((contract) => contract.status === 'ACTIVE') ??
    contracts[0] ??
    null
  )
}

export const realTransport = {
  async getContract(): Promise<ContractInfo | null> {
    const { data } = await requestJson<ContractResponse[]>('/v1/contracts')
    const { selected, otherCount } = selectWorkingContract(data)
    if (!selected) {
      return null
    }
    return {
      ...mapContractResponseToInfo(selected),
      otherContractsCount: otherCount,
    }
  },

  async createContract(payload: ContractCreatePayload): Promise<ContractInfo> {
    const { data } = await requestJson<ContractResponse>('/v1/contracts', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    return mapContractResponseToInfo(data)
  },

  async confirmContract(contractId?: string): Promise<ContractInfo> {
    const { data } = await requestJson<ContractResponse[]>('/v1/contracts')
    const selected = selectContractForConfirmation(data, contractId)
    const pending = selected?.status === 'PENDING_APPROVAL' ? selected : null
    if (!pending) {
      if (selected?.status === 'ACTIVE') {
        return mapContractResponseToInfo(selected)
      }
      if (!selected) {
        throw new Error('No contract available to confirm')
      }
      throw new Error('Selected contract is not awaiting approval')
    }

    await requestJson<ApprovalResponse>('/v1/approvals', {
      method: 'POST',
      body: JSON.stringify({
        contract_id: pending.contract_id,
        contract_version: pending.version,
        digest: pending.digest,
        decision: 'APPROVE',
      }),
    })

    const { data: updated } = await requestJson<ContractResponse>(
      `/v1/contracts/${encodeURIComponent(pending.contract_id)}`
    )
    return mapContractResponseToInfo(updated)
  },

  async revokeContract(contractId: string): Promise<ContractInfo> {
    const { data } = await requestJson<ContractResponse>(
      `/v1/contracts/${encodeURIComponent(contractId)}/revoke`,
      { method: 'POST' }
    )
    return mapContractResponseToInfo(data)
  },

  async startRun(contractId: string, objective?: string): Promise<ContractInfo> {
    const { data: execution } = await requestJson<ExecutionResponse>('/v1/executions', {
      method: 'POST',
      body: JSON.stringify({ contract_id: contractId, ...(objective ? { objective } : {}) }),
    })
    const { data: updatedContract } = await requestJson<ContractResponse>(
      `/v1/contracts/${encodeURIComponent(contractId)}`
    )
    return {
      ...mapContractResponseToInfo(updatedContract),
      runState: execution.status,
    }
  },

  async getExecutions(): Promise<ExecutionResponse[]> {
    const { data } = await requestJson<ExecutionResponse[]>('/v1/executions')
    return data
  },

  async getApprovals(): Promise<ApprovalAction[]> {
    const { data } = await requestJson<ApprovalAction[]>('/v1/approvals')
    return data
  },

  async approveAction(
    id: string,
    body: ApproveRequest
  ): Promise<ApproveResponse> {
    const { status, data } = await requestJson<Partial<ApprovalResponse>>(
      '/v1/approvals',
      {
        method: 'POST',
        body: JSON.stringify({
          contract_id: id,
          contract_version: body.expected_version,
          digest: body.action_digest,
          decision: 'APPROVE',
        }),
      }
    )

    // HTTP 201 (ApprovalResponse) or 202 means APPROVED (queued), never SUCCEEDED
    if (status === 202) {
      return {
        id: data?.contract_id ?? id,
        state: 'APPROVED',
        queued: true,
      }
    }

    return {
      id: data?.contract_id ?? id,
      state:
        data?.approval_status && data.approval_status !== 'UNKNOWN'
          ? data.approval_status
          : 'APPROVED',
      queued: false,
    }
  },

  async rejectAction(
    id: string,
    body: ApproveRequest
  ): Promise<{ id: string; state: ActionState }> {
    const { data } = await requestJson<Partial<ApprovalResponse>>(
      '/v1/approvals',
      {
        method: 'POST',
        body: JSON.stringify({
          contract_id: id,
          contract_version: body.expected_version,
          digest: body.action_digest,
          decision: 'REJECT',
        }),
      }
    )
    return {
      id: data?.contract_id ?? id,
      state: data?.approval_status ?? 'REJECTED',
    }
  },

  async getAuditLog(): Promise<AuditEntry[]> {
    const { data } = await requestJson<{
      items: Array<{
        event_id: string
        timestamp: string
        event_type: string
        agent_id: string
        requested_by: string
        action_name: string | null
        contract_version: number | null
        decision: Decision | null
        approval_status: string | null
        execution_status: string | null
        contract_status: string | null
        contract_id: string | null
        reason: string
        metadata: Record<string, unknown> | null
      }>
    }>('/v1/audit-logs')
    return data.items.map((item) => {
      const state = (
        item.execution_status ??
        item.approval_status ??
        (item.contract_status === 'PENDING_APPROVAL'
          ? 'PENDING'
          : item.contract_status === 'ACTIVE'
            ? 'APPROVED'
            : item.contract_status === 'REVOKED' || item.contract_status === 'EXPIRED'
              ? item.contract_status
              : 'UNKNOWN')
      ) as ActionState
      return {
        id: item.event_id,
        timestamp: item.timestamp,
        tool: item.action_name ?? item.event_type,
        decision: item.decision,
        state,
        actionId: item.contract_id ?? item.event_id,
        eventType: item.event_type,
        requestedBy: item.requested_by,
        contractId: item.contract_id,
        contractVersion: item.contract_version,
        approvalStatus: item.approval_status,
        executionStatus: item.execution_status,
        reason: item.reason,
        errorCode:
          typeof item.metadata?.reason_code === 'string'
            ? item.metadata.reason_code
            : typeof item.metadata?.error_code === 'string'
              ? item.metadata.error_code
              : null,
        reasonCode:
          typeof item.metadata?.error_code === 'string'
            ? item.metadata.error_code
            : item.event_type,
      }
    })
  },

  async getClusterDeployment(): Promise<ClusterDeploymentStatus> {
    const { data } = await requestJson<ClusterDeploymentStatus>(
      '/v1/cluster/deployment'
    )
    return data
  },

  async getProposerProviders(): Promise<ProposerProvider[]> {
    const { data } = await requestJson<ProposerProvider[]>('/v1/proposers/providers')
    return data
  },

  async getProposers(): Promise<ProposerRecord[]> {
    const { data } = await requestJson<ProposerRecord[]>('/v1/proposers')
    return data
  },

  async createProposer(payload: ProposerCreatePayload): Promise<ProposerRecord> {
    const { data } = await requestJson<ProposerRecord>('/v1/proposers', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    return data
  },

  async setProposerEnabled(
    agentId: string,
    enabled: boolean
  ): Promise<ProposerRecord> {
    const { data } = await requestJson<ProposerRecord>(
      `/v1/proposers/${encodeURIComponent(agentId)}`,
      { method: 'PATCH', body: JSON.stringify({ enabled }) }
    )
    return data
  },

  async createAgentProposal(objective: string): Promise<AgentProposalResponse> {
    const { data } = await requestJson<AgentProposalResponse>('/v1/agent/proposals', {
      method: 'POST',
      body: JSON.stringify({ objective }),
    })
    return data
  },
}

export const apiClient =
  TRANSPORT_MODE === 'real' ? realTransport : fixtureTransport
