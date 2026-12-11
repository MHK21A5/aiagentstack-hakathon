import { fixtureTransport } from './fixtures'
import type {
  ActionState,
  ApprovalAction,
  ApprovalResponse,
  ApproveRequest,
  ApproveResponse,
  AuditEntry,
  ContractInfo,
  ContractResponse,
  ErrorResponse,
  TransportMode,
} from './types'

const rawApiUrl = (import.meta.env.VITE_API_URL as string | undefined)?.trim()
export const API_BASE_URL = rawApiUrl ? rawApiUrl.replace(/\/+$/, '') : ''
export const TRANSPORT_MODE: TransportMode = API_BASE_URL ? 'real' : 'fixture'
export const POLL_INTERVAL_MS = 3000

function formatApiError(status: number, bodyText: string): string {
  if (!bodyText) return `API error ${status}`
  try {
    const parsed = JSON.parse(bodyText) as Partial<ErrorResponse>
    if (parsed?.error?.code && parsed?.error?.message) {
      const fieldSuffix = parsed.error.field ? ` (${parsed.error.field})` : ''
      return `[${parsed.error.code}]${fieldSuffix} ${parsed.error.message}`
    }
  } catch {
    // Fall back to raw text when response is not an ErrorResponse JSON envelope
  }
  return `API error ${status}: ${bodyText}`
}

async function requestJson<T>(
  path: string,
  init?: RequestInit
): Promise<{ status: number; data: T }> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(formatApiError(response.status, text))
  }

  if (response.status === 204) {
    return { status: response.status, data: undefined as T }
  }

  const data = (await response.json().catch(() => ({}))) as T
  return { status: response.status, data }
}

function mapContractResponseToInfo(c: ContractResponse): ContractInfo {
  const replicasParam =
    typeof c.action.parameters?.replicas === 'number'
      ? c.action.parameters.replicas
      : 1
  return {
    id: c.contract_id,
    target: `${c.action.namespace}/${c.action.target}`,
    tools: [c.action.action],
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
    runState:
      c.status === 'ACTIVE'
        ? 'RUNNING'
        : c.status === 'REVOKED' || c.status === 'EXPIRED'
          ? 'STOPPED'
          : 'PAUSED',
    expiresAt: c.expires_at,
    confirmed: c.status === 'ACTIVE',
  }
}

function mapContractToApprovalAction(c: ContractResponse): ApprovalAction {
  return {
    id: c.contract_id,
    tool: c.action.action,
    normalizedArgs: {
      namespace: c.action.namespace,
      target: c.action.target,
      ...c.action.parameters,
    },
    riskText: `Agent ${c.agent.agent_name} (${c.agent.agent_id}) requested ${c.action.action} on ${c.action.namespace}/${c.action.target} (max executions: ${c.constraints.max_executions}).`,
    deadline: c.expires_at,
    action_digest: c.digest,
    version: c.version,
    state:
      c.status === 'PENDING_APPROVAL'
        ? 'REVIEW'
        : c.status === 'ACTIVE'
          ? 'APPROVED'
          : c.status === 'DRAFT'
            ? 'NOT_STARTED'
            : c.status,
    decision: c.policy_decision,
    reasonCode:
      c.policy_decision === 'REVIEW' ? 'APPROVAL_REQUIRED' : undefined,
  }
}

const realTransport = {
  async getContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractResponse[]>('/api/v1/contracts')
    if (!Array.isArray(data) || data.length === 0) {
      throw new Error('No contracts returned by /api/v1/contracts')
    }
    const latest =
      data.find((c) => c.status === 'ACTIVE') ??
      data.find((c) => c.status === 'PENDING_APPROVAL') ??
      data[0]
    return mapContractResponseToInfo(latest)
  },

  async confirmContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractResponse[]>('/api/v1/contracts')
    const pending = data.find((c) => c.status === 'PENDING_APPROVAL')
    if (!pending) {
      const active = data.find((c) => c.status === 'ACTIVE') ?? data[0]
      if (!active) {
        throw new Error('No contract available to confirm')
      }
      return mapContractResponseToInfo(active)
    }

    await requestJson<ApprovalResponse>('/api/v1/approvals', {
      method: 'POST',
      body: JSON.stringify({
        contract_id: pending.contract_id,
        contract_version: pending.version,
        digest: pending.digest,
        decision: 'APPROVE',
      }),
    })

    const { data: updated } = await requestJson<ContractResponse>(
      `/api/v1/contracts/${encodeURIComponent(pending.contract_id)}`
    )
    return mapContractResponseToInfo(updated)
  },

  async revokeContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>(
      '/api/v1/contracts/revoke',
      {
        method: 'POST',
      }
    )
    return data
  },

  async startRun(objective: string): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/api/v1/executions', {
      method: 'POST',
      body: JSON.stringify({ objective }),
    })
    return data
  },

  async getApprovals(): Promise<ApprovalAction[]> {
    const { data } = await requestJson<ContractResponse[]>('/api/v1/contracts')
    return data
      .filter((c) => c.status === 'PENDING_APPROVAL')
      .map(mapContractToApprovalAction)
  },

  async approveAction(
    id: string,
    body: ApproveRequest
  ): Promise<ApproveResponse> {
    const { status, data } = await requestJson<Partial<ApprovalResponse>>(
      '/api/v1/approvals',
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
      '/api/v1/approvals',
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
    const { data } = await requestJson<AuditEntry[]>('/api/v1/audit')
    return data
  },
}

export const apiClient =
  TRANSPORT_MODE === 'real' ? realTransport : fixtureTransport
