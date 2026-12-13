import { describe, expect, it } from 'vitest'
import { render } from 'vitest-browser-react'
import { StatusBadge } from '@/components/status-badge'
import type { AuditEntry, ContractInfo, ExecutionResponse } from '@/lib/api/types'
import {
  buildGuardRailStages,
  ChainOfCustodyTimeline,
  GuardRailStrip,
} from './guard-rail'

const contract: ContractInfo = {
  id: 'contract-demo-1',
  target: 'demo/demo-app',
  tools: ['scale_deployment'],
  replicas: { min: 1, max: 3, current: 2 },
  durationMinutes: 30,
  status: 'ACTIVE',
  policyDecision: 'BLOCK',
  requiresApproval: true,
  createdAt: '2026-12-13T12:00:00Z',
  runState: 'BLOCKED',
  expiresAt: '2026-12-13T12:30:00Z',
  confirmed: true,
}

const claimEvent: AuditEntry = {
  id: 'event-claim-1',
  timestamp: '2026-12-13T12:01:00Z',
  tool: 'AUTHORITY_CLAIM_REJECTED',
  decision: 'BLOCK',
  state: 'BLOCKED',
  actionId: 'contract-demo-1',
  errorCode: 'SCOPE_MISMATCH',
  eventType: 'AUTHORITY_CLAIM_REJECTED',
  requestedBy: 'operator',
  contractId: 'contract-demo-1',
  contractVersion: 1,
  approvalStatus: null,
  executionStatus: 'BLOCKED',
  reason: 'The requested scope did not match the contract.',
}

const blockedExecution: ExecutionResponse = {
  execution_id: 'execution-demo-1',
  contract_id: 'contract-demo-1',
  status: 'BLOCKED',
  error: {
    code: 'POLICY_BLOCKED',
    message: 'Request was blocked.',
  },
}

describe('guard-rail presentation', () => {
  it('maps observed policy, approval, claim, dispatch, and result states', () => {
    const stages = buildGuardRailStages({
      contract,
      approvalStatus: 'PENDING',
      claimEvent,
      execution: blockedExecution,
      policyReasonCode: 'TARGET_NOT_ALLOWED',
    })

    expect(stages.map((stage) => stage.id)).toEqual([
      'proposal', 'policy', 'approval', 'claim', 'dispatch', 'result',
    ])
    expect(stages[0]).toMatchObject({ value: null, tone: 'unknown' })
    expect(stages[1]).toMatchObject({ value: 'BLOCK', reasonCode: 'TARGET_NOT_ALLOWED', tone: 'blocked' })
    expect(stages[2]).toMatchObject({ value: 'PENDING', tone: 'waiting' })
    expect(stages[3]).toMatchObject({ value: 'REFUSED', reasonCode: 'SCOPE_MISMATCH', tone: 'blocked' })
    expect(stages[4]).toMatchObject({ value: 'BLOCKED', reasonCode: 'POLICY_BLOCKED', tone: 'blocked' })
    expect(stages[5]).toMatchObject({ value: 'BLOCKED', tone: 'blocked' })
  })

  it('renders all unavailable stages as hollow not-observed states and highlights a block', async () => {
    const { getByText } = await render(
      <GuardRailStrip
        contract={contract}
        claimEvent={claimEvent}
        execution={blockedExecution}
        policyReasonCode='TARGET_NOT_ALLOWED'
      />
    )
    await expect.element(getByText('Blocked before any cluster call')).toBeInTheDocument()
    const policyStage = document.querySelector('[data-testid="guard-rail"] [data-stage="policy"]')
    expect(policyStage).toHaveAttribute('data-state', 'blocked')
    expect(policyStage).toHaveClass('guard-stage--stopped')
  })

  it('renders a neutral not-observed state when authority data is missing', async () => {
    const { getByTestId } = await render(<GuardRailStrip contract={null} />)
    expect(document.querySelectorAll('[data-testid="guard-rail"] [data-state="unknown"]')).toHaveLength(6)
    expect(getByTestId('guard-rail')).toHaveTextContent('not observed')
  })

  it.each(['ALLOW', 'REVIEW', 'BLOCK', 'RUNNING', 'PAUSED', 'SUCCEEDED', 'PENDING_APPROVAL', 'UNKNOWN', 'EXPIRED'] as const)(
    'uses the shared semantic status pill for %s',
    async (status) => {
      await render(<StatusBadge status={status} />)
      const pill = document.querySelector(`[data-slot="badge"][data-status="${status}"]`)
      expect(pill).toHaveAttribute('data-status', status)
      expect(pill).toHaveClass('status-pill')
    }
  )

  it('renders hostile audit text literally without interpreting markup', async () => {
    const hostile = '<img src=x onerror=alert(1)>'
    const entry: AuditEntry = {
      ...claimEvent,
      id: 'hostile-event',
      eventType: 'EXECUTION_FAILED',
      reason: hostile,
      errorCode: null,
    }
    const { getByText } = await render(
      <ChainOfCustodyTimeline entries={[entry]} contractId='contract-demo-1' />
    )
    await expect.element(getByText(hostile)).toBeInTheDocument()
    expect(document.querySelector('.chain-timeline img')).toBeNull()
  })
})
