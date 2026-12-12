/**
 * FIXTURE DATA
 * Used when VITE_API_URL is not configured.
 */
import type {
  ApprovalAction,
  ApproveRequest,
  ApproveResponse,
  AuditEntry,
  ClusterDeploymentStatus,
  ContractCreatePayload,
  ContractInfo,
  ExecutionResponse,
} from './types'

export const FIXTURE_DATA_LABEL = 'FIXTURE DATA'

const now = Date.now()

let contractState: ContractInfo = {
  id: 'ctr_demo_web_01',
  target: 'demo/demo-app',
  tools: ['scale_deployment', 'restart_deployment', 'get_pods', 'get_pod_logs'],
  replicas: {
    min: 1,
    max: 3,
    current: 2,
  },
  durationMinutes: 30,
  status: 'ACTIVE',
  runState: 'RUNNING',
  expiresAt: new Date(now + 24 * 60 * 1000).toISOString(),
  confirmed: false,
}

let approvalsState: ApprovalAction[] = [
  {
    id: 'act_01J9X7K2M4',
    tool: 'scale_deployment',
    normalizedArgs: {
      namespace: 'demo',
      target: 'deployment/demo-app',
      replicas: 3,
    },
    riskText:
      'Scaling demo/demo-app from 2 to 3 replicas increases cluster CPU & memory reservation within contract bounds (1-3).',
    deadline: new Date(now + 4 * 60 * 1000).toISOString(),
    action_digest:
      'sha256:9f4c2e1b8a7d0c3f5e6a1b2c3d4e5f60718293a4b5c6d7e89f4c2e1b8a7d0c3f',
    version: 1,
    state: 'REVIEW',
    decision: 'REVIEW',
    reasonCode: 'APPROVAL_REQUIRED',
  },
  {
    id: 'act_01J9X7M9P1',
    tool: 'restart_deployment',
    normalizedArgs: {
      namespace: 'demo',
      target: 'deployment/demo-app',
      reason: 'config-refresh',
    },
    riskText:
      'Rolling restart will cycle pods sequentially; brief connection drain expected.',
    deadline: new Date(now + 7 * 60 * 1000).toISOString(),
    action_digest:
      'sha256:3a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9c8d7e6f3a8b7c6d5e4f3a2b',
    version: 2,
    state: 'REVIEW',
    decision: 'REVIEW',
    reasonCode: 'APPROVAL_REQUIRED',
  },
]

let auditState: AuditEntry[] = [
  {
    id: 'aud_01',
    timestamp: new Date(now - 5 * 60 * 1000).toISOString(),
    tool: 'get_pods',
    decision: 'ALLOW',
    state: 'SUCCEEDED',
    actionId: 'act_01J9X7A100',
    reasonCode: 'POLICY_ALLOW_READ_ONLY',
  },
  {
    id: 'aud_02',
    timestamp: new Date(now - 3 * 60 * 1000).toISOString(),
    tool: 'get_pod_logs',
    decision: 'ALLOW',
    state: 'RUNNING',
    actionId: 'act_01J9X7B204',
    reasonCode: 'POLICY_ALLOW_READ_ONLY',
  },
  {
    id: 'aud_03',
    timestamp: new Date(now - 90 * 1000).toISOString(),
    tool: 'delete_pod',
    decision: 'BLOCK',
    state: 'BLOCKED',
    actionId: 'act_01J9X7C318',
    reasonCode: 'POLICY_BLOCKED',
  },
  {
    id: 'aud_04',
    timestamp: new Date(now - 30 * 1000).toISOString(),
    tool: 'scale_deployment',
    decision: 'REVIEW',
    state: 'PENDING',
    actionId: 'act_01J9X7K2M4',
    reasonCode: 'APPROVAL_REQUIRED',
  },
  {
    id: 'aud_05',
    timestamp: new Date(now - 15 * 1000).toISOString(),
    tool: 'unknown.legacy_op',
    decision: 'REVIEW',
    state: 'UNKNOWN',
    actionId: 'act_01J9X7D499',
    reasonCode: 'UNRECOGNIZED_STATE',
  },
]

export const fixtureTransport = {
  async getContract(): Promise<ContractInfo> {
    return structuredClone(contractState)
  },

  async createContract(payload: ContractCreatePayload): Promise<ContractInfo> {
    const rawTarget = payload.action.target.trim()
    const deploymentName = rawTarget.startsWith('deployment/')
      ? rawTarget.slice('deployment/'.length)
      : rawTarget
    const target = deploymentName
      ? `${payload.action.namespace}/${deploymentName}`
      : '—'
    const replicasParam =
      typeof payload.action.parameters?.replicas === 'number'
        ? payload.action.parameters.replicas
        : 3
    contractState = {
      id: `ctr_${Date.now()}`,
      target,
      tools: [payload.action.action],
      replicas: {
        min: 1,
        max: Math.max(1, replicasParam),
        current: replicasParam,
      },
      durationMinutes: Math.max(
        1,
        Math.round(payload.constraints.expires_in_seconds / 60)
      ),
      status: payload.constraints.requires_approval
        ? 'PENDING_APPROVAL'
        : 'ACTIVE',
      runState: payload.constraints.requires_approval ? 'PAUSED' : 'RUNNING',
      expiresAt: new Date(
        Date.now() + payload.constraints.expires_in_seconds * 1000
      ).toISOString(),
      confirmed: !payload.constraints.requires_approval,
    }
    return structuredClone(contractState)
  },

  async confirmContract(_contractId?: string): Promise<ContractInfo> {
    contractState = {
      ...contractState,
      confirmed: true,
      status: 'ACTIVE',
      runState: 'RUNNING',
      expiresAt: new Date(
        Date.now() + contractState.durationMinutes * 60 * 1000
      ).toISOString(),
    }
    return structuredClone(contractState)
  },

  async revokeContract(_contractId?: string): Promise<ContractInfo> {
    contractState = {
      ...contractState,
      status: 'REVOKED',
      runState: 'STOPPED',
    }
    return structuredClone(contractState)
  },

  async startRun(objective: string, _executionNote?: string): Promise<ContractInfo> {
    if (contractState.status !== 'ACTIVE') {
      throw new Error(`Cannot start run: contract is ${contractState.status}`)
    }
    contractState = {
      ...contractState,
      runState: 'RUNNING',
    }
    auditState = [
      {
        id: `aud_${Date.now()}`,
        timestamp: new Date().toISOString(),
        tool: 'run.start',
        decision: 'ALLOW',
        state: 'SUCCEEDED',
        actionId: `run_${Date.now()}`,
      },
      ...auditState,
    ]
    void objective
    return structuredClone(contractState)
  },

  async getExecutions(): Promise<ExecutionResponse[]> {
    return []
  },

  async getApprovals(): Promise<ApprovalAction[]> {
    return structuredClone(approvalsState)
  },

  async approveAction(
    id: string,
    body: ApproveRequest
  ): Promise<ApproveResponse> {
    const target = approvalsState.find((a) => a.id === id)
    if (!target) {
      throw new Error(`Action ${id} not found`)
    }
    if (target.action_digest !== body.action_digest) {
      throw new Error('Action digest mismatch')
    }
    if (target.version !== body.expected_version) {
      throw new Error('Version conflict')
    }

    // Mirrors HTTP 202 Accepted: queued as APPROVED, never SUCCEEDED
    target.state = 'APPROVED'
    target.version += 1

    auditState = [
      {
        id: `aud_${Date.now()}`,
        timestamp: new Date().toISOString(),
        tool: target.tool,
        decision: 'ALLOW',
        state: 'APPROVED',
        actionId: target.id,
      },
      ...auditState,
    ]

    return {
      id: target.id,
      state: 'APPROVED',
      queued: true,
    }
  },

  async rejectAction(
    id: string,
    body: ApproveRequest
  ): Promise<{ id: string; state: 'REJECTED' }> {
    const target = approvalsState.find((a) => a.id === id)
    if (!target) {
      throw new Error(`Action ${id} not found`)
    }
    if (target.action_digest !== body.action_digest) {
      throw new Error('[DIGEST_MISMATCH] Action digest mismatch')
    }

    target.state = 'REJECTED'
    target.decision = 'BLOCK'
    target.version += 1

    auditState = [
      {
        id: `aud_${Date.now()}`,
        timestamp: new Date().toISOString(),
        tool: target.tool,
        decision: 'BLOCK',
        state: 'REJECTED',
        actionId: target.id,
        reasonCode: 'OPERATOR_REJECTED',
      },
      ...auditState,
    ]

    return {
      id: target.id,
      state: 'REJECTED',
    }
  },

  async getAuditLog(): Promise<AuditEntry[]> {
    return structuredClone(auditState)
  },

  async getClusterDeployment(): Promise<ClusterDeploymentStatus> {
    return {
      decision: 'ALLOW',
      reason_code: 'FIXTURE',
      namespace: 'demo',
      deployment: 'demo-app',
      desired_replicas: contractState.replicas.current,
      ready_replicas: contractState.replicas.current,
      available_replicas: contractState.replicas.current,
      image: 'nginx:1.27-alpine',
      rollout_complete: true,
      pods: [
        {
          name: 'demo-app-fixture-01',
          phase: 'Running',
          restarts: 0,
        },
      ],
    }
  },
}
