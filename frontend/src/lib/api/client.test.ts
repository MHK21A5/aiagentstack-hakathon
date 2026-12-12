import { describe, expect, it } from 'vitest'
import { selectContractForConfirmation, selectWorkingContract } from './client'
import type { ContractResponse } from './types'

function makeContract(
  overrides: Partial<ContractResponse> & { contract_id: string }
): ContractResponse {
  return {
    version: 1,
    status: 'ACTIVE',
    agent: {
      agent_id: 'agent-k8s-remediator-01',
      agent_name: 'Kubernetes Remediation Agent',
    },
    action: {
      action: 'scale_deployment',
      target: 'deployment/demo-app',
      namespace: 'demo',
      parameters: { replicas: 3 },
    },
    constraints: {
      requires_approval: true,
      max_executions: 1,
      expires_in_seconds: 1800,
    },
    policy_decision: 'REVIEW',
    digest:
      'sha256:4f3c2b1a0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b',
    created_at: '2026-12-12T01:00:00Z',
    expires_at: '2026-12-12T01:30:00Z',
    ...overrides,
  }
}

describe('selectWorkingContract', () => {
  it('returns null and zero otherCount when empty', () => {
    expect(selectWorkingContract([])).toEqual({
      selected: null,
      otherCount: 0,
    })
  })

  it('prefers the newest contract by created_at over an older ACTIVE contract', () => {
    const olderActive = makeContract({
      contract_id: '11111111-1111-1111-1111-111111111111',
      status: 'ACTIVE',
      created_at: '2026-12-12T01:00:00Z',
    })
    const newerPending = makeContract({
      contract_id: '22222222-2222-2222-2222-222222222222',
      status: 'PENDING_APPROVAL',
      created_at: '2026-12-12T02:00:00Z',
    })

    const result = selectWorkingContract([olderActive, newerPending])
    expect(result.selected?.contract_id).toBe(newerPending.contract_id)
    expect(result.otherCount).toBe(1)
  })

  it('prefers PENDING_APPROVAL over ACTIVE when created_at is equal', () => {
    const active = makeContract({
      contract_id: '11111111-1111-1111-1111-111111111111',
      status: 'ACTIVE',
      created_at: '2026-12-12T02:00:00Z',
    })
    const pending = makeContract({
      contract_id: '22222222-2222-2222-2222-222222222222',
      status: 'PENDING_APPROVAL',
      created_at: '2026-12-12T02:00:00Z',
    })
    const revoked = makeContract({
      contract_id: '33333333-3333-3333-3333-333333333333',
      status: 'REVOKED',
      created_at: '2026-12-12T02:00:00Z',
    })

    const result = selectWorkingContract([revoked, active, pending])
    expect(result.selected?.contract_id).toBe(pending.contract_id)
    expect(result.otherCount).toBe(2)
  })
})

describe('selectContractForConfirmation', () => {
  it('confirms the requested contract instead of another pending contract', () => {
    const olderPending = makeContract({
      contract_id: '11111111-1111-1111-1111-111111111111',
      status: 'PENDING_APPROVAL',
      created_at: '2026-12-12T01:00:00Z',
    })
    const selectedPending = makeContract({
      contract_id: '22222222-2222-2222-2222-222222222222',
      status: 'PENDING_APPROVAL',
      created_at: '2026-12-12T02:00:00Z',
    })

    expect(
      selectContractForConfirmation([olderPending, selectedPending], selectedPending.contract_id)
    ).toBe(selectedPending)
  })

  it('does not select a different pending contract when the requested ID is unknown', () => {
    const pending = makeContract({
      contract_id: '11111111-1111-1111-1111-111111111111',
      status: 'PENDING_APPROVAL',
    })
    expect(
      selectContractForConfirmation([pending], '22222222-2222-2222-2222-222222222222')
    ).toBeNull()
  })
})
