import { fixtureTransport } from './fixtures'
import type {
  ActionState,
  ApprovalAction,
  ApproveRequest,
  ApproveResponse,
  AuditEntry,
  ContractInfo,
  TransportMode,
} from './types'

const rawApiUrl = (import.meta.env.VITE_API_URL as string | undefined)?.trim()
export const API_BASE_URL = rawApiUrl ? rawApiUrl.replace(/\/+$/, '') : ''
export const TRANSPORT_MODE: TransportMode = API_BASE_URL ? 'real' : 'fixture'
export const POLL_INTERVAL_MS = 3000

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
    throw new Error(
      `API error ${response.status}${text ? `: ${text}` : ''}`
    )
  }

  if (response.status === 204) {
    return { status: response.status, data: undefined as T }
  }

  const data = (await response.json().catch(() => ({}))) as T
  return { status: response.status, data }
}

const realTransport = {
  async getContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/contract')
    return data
  },

  async confirmContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/contract/confirm', {
      method: 'POST',
    })
    return data
  },

  async revokeContract(): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/contract/revoke', {
      method: 'POST',
    })
    return data
  },

  async startRun(objective: string): Promise<ContractInfo> {
    const { data } = await requestJson<ContractInfo>('/runs', {
      method: 'POST',
      body: JSON.stringify({ objective }),
    })
    return data
  },

  async getApprovals(): Promise<ApprovalAction[]> {
    const { data } = await requestJson<ApprovalAction[]>('/approvals')
    return data
  },

  async approveAction(
    id: string,
    body: ApproveRequest
  ): Promise<ApproveResponse> {
    const { status, data } = await requestJson<Partial<ApproveResponse>>(
      `/actions/${encodeURIComponent(id)}/approve`,
      {
        method: 'POST',
        body: JSON.stringify({
          action_digest: body.action_digest,
          expected_version: body.expected_version,
        }),
      }
    )

    // HTTP 202 means APPROVED (queued), never SUCCEEDED
    if (status === 202) {
      return {
        id: data?.id ?? id,
        state: 'APPROVED',
        queued: true,
      }
    }

    return {
      id: data?.id ?? id,
      state:
        data?.state && data.state !== 'SUCCEEDED' ? data.state : 'APPROVED',
      queued: data?.queued ?? true,
    }
  },

  async rejectAction(
    id: string,
    body: ApproveRequest
  ): Promise<{ id: string; state: ActionState }> {
    const { data } = await requestJson<{ id?: string; state?: ActionState }>(
      `/actions/${encodeURIComponent(id)}/reject`,
      {
        method: 'POST',
        body: JSON.stringify({
          action_digest: body.action_digest,
          expected_version: body.expected_version,
        }),
      }
    )
    return {
      id: data?.id ?? id,
      state: data?.state ?? 'FAILED',
    }
  },

  async getAuditLog(): Promise<AuditEntry[]> {
    const { data } = await requestJson<AuditEntry[]>('/audit')
    return data
  },
}

export const apiClient =
  TRANSPORT_MODE === 'real' ? realTransport : fixtureTransport
