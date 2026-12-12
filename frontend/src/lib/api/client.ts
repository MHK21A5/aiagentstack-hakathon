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
  ErrorResponse,
  TransportMode,
} from './types'

const rawApiUrl = (import.meta.env.VITE_API_URL as string | undefined)?.trim()
export const API_BASE_URL = rawApiUrl ? rawApiUrl.replace(/\/+$/, '') : ''
export const TRANSPORT_MODE: TransportMode = API_BASE_URL ? 'real' : 'fixture'
export const POLL_INTERVAL_MS = 3000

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
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
    const text = await response.text().catch(() => '')
    const { message, code } = parseApiError(response.status, text)
    throw new ApiError(response.status, message, code)
  }

  if (response.status === 204) {
    return { status: response.status, data: undefined as T }
  }

  const data = (await response.json().catch(() => ({}))) as T
  return { status: response.status, data }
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

const realTransport = {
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

  async confirmContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractResponse[]>('/v1/contracts')
    const pending = data.find((c) => c.status === 'PENDING_APPROVAL')
    if (!pending) {
      const active = data.find((c) => c.status === 'ACTIVE') ?? data[0]
      if (!active) {
        throw new Error('No contract available to confirm')
      }
      return mapContractResponseToInfo(active)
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

  async revokeContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/v1/contracts/revoke', {
      method: 'POST',
    })
    return data
  },

  async startRun(objective: string): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/v1/executions', {
      method: 'POST',
      body: JSON.stringify({ objective }),
    })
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
      queued: true,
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
    const { data } = await requestJson<AuditEntry[]>('/v1/audit')
    return data
  },

  async getClusterDeployment(): Promise<ClusterDeploymentStatus> {
    const { data } = await requestJson<ClusterDeploymentStatus>(
      '/v1/cluster/deployment'
    )
    return data
  },
}

export const apiClient =
  TRANSPORT_MODE === 'real' ? realTransport : fixtureTransport
