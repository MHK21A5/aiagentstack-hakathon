import { describe, expect, it, vi } from 'vitest'
import { userEvent } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import type { AgentProposalResponse } from '@/lib/api'
import { CouncilPanel } from './council-panel'

function makeResult(status: AgentProposalResponse['status']): AgentProposalResponse {
  const scale = {
    observation: 'ready count is below desired',
    proposed_action: 'scale_deployment' as const,
    replicas: 2,
    explanation: '<script>review bounded scale</script>',
    confidence: 'medium' as const,
  }
  const restart = {
    observation: 'pod needs review',
    proposed_action: 'restart_deployment' as const,
    replicas: null,
    explanation: 'Restart needs operator consent.',
    confidence: 'low' as const,
  }
  const members = status === 'split'
    ? [
        { agent_id: 'agent-a', name: 'Agent A', provider_id: 'local-a', model: 'model-a', valid: true, proposal: scale, reason_code: null },
        { agent_id: 'agent-b', name: 'Agent B', provider_id: 'local-b', model: 'model-b', valid: true, proposal: restart, reason_code: null },
        { agent_id: 'agent-c', name: 'Unavailable Agent', provider_id: 'removed', model: 'unavailable', valid: false, proposal: null, reason_code: 'PROVIDER_UNAVAILABLE' },
      ]
    : status === 'consensus'
      ? [{ agent_id: 'agent-a', name: 'Agent A', provider_id: 'local-a', model: 'model-a', valid: true, proposal: scale, reason_code: null }]
      : []
  return {
    status,
    reason_code: status === 'no_evidence' ? 'GATEWAY_DENIED' : status === 'no_proposal' ? 'ALL_VOTES_INVALID' : null,
    members,
    consensus_proposal: status === 'consensus' ? scale : null,
    review_hint: status === 'split',
    evidence_summary: status === 'no_evidence' ? null : {
      desired: 2, ready: 1, available: 1, updated: 1,
      image: 'demo-app:v1', pods: [{ phase: 'Running', restart_count: 0 }],
    },
  }
}

describe('advisory council panel', () => {
  it('renders consensus evidence and prefill without executing', async () => {
    const onPrefill = vi.fn()
    const { getByRole, getByText, getByTestId } = await render(
      <CouncilPanel result={makeResult('consensus')} pending={false} error={null} onPrefill={onPrefill} />
    )
    await expect.element(getByText('Proposal only. Nothing executed.')).toBeInTheDocument()
    await expect.element(getByText('CONSENSUS', { exact: true })).toBeInTheDocument()
    await expect.element(getByTestId('council-evidence')).toHaveTextContent('Desired: 2')
    await userEvent.click(getByRole('button', { name: 'Prefill contract' }))
    expect(onPrefill).toHaveBeenCalledWith(
      makeResult('consensus').consensus_proposal,
      expect.stringContaining('Consensus suggestion')
    )
  })

  it('renders split vote prefills per valid vote and shows why approval is required', async () => {
    const onPrefill = vi.fn()
    const { getByRole, getByText } = await render(
      <CouncilPanel result={makeResult('split')} pending={false} error={null} onPrefill={onPrefill} />
    )
    await expect.element(getByText('SPLIT', { exact: true })).toBeInTheDocument()
    await expect.element(getByText(/operator approval will be required/)).toBeInTheDocument()
    await expect.element(getByText('PROVIDER_UNAVAILABLE')).toBeInTheDocument()
    await userEvent.click(getByRole('button', { name: 'Prefill from this vote: Agent A' }))
    expect(onPrefill).toHaveBeenCalledWith(
      expect.objectContaining({ proposed_action: 'scale_deployment', replicas: 2 }),
      expect.stringContaining('Operator approval is required')
    )
  })

  it.each([
    ['no_proposal', 'ALL_VOTES_INVALID'],
    ['no_evidence', 'GATEWAY_DENIED'],
  ] as const)('shows %s reason and provides no prefill action', async (status, reasonCode) => {
    const onPrefill = vi.fn()
    const { getByText } = await render(
      <CouncilPanel result={makeResult(status)} pending={false} error={null} onPrefill={onPrefill} />
    )
    await expect.element(getByText(status.toUpperCase(), { exact: true })).toBeInTheDocument()
    await expect.element(getByText(new RegExp(reasonCode))).toBeInTheDocument()
    const prefillButtons = Array.from(document.querySelectorAll('[data-testid="council-panel"] button'))
      .filter((button) => button.textContent?.includes('Prefill'))
    expect(prefillButtons).toHaveLength(0)
    expect(onPrefill).not.toHaveBeenCalled()
  })

  it('renders hostile model text as plain text', async () => {
    const result = makeResult('consensus')
    const { getByText } = await render(
      <CouncilPanel result={result} pending={false} error={null} onPrefill={vi.fn()} />
    )
    await expect.element(getByText('<script>review bounded scale</script>')).toBeInTheDocument()
    expect(document.querySelector('[data-testid="council-panel"] script')).toBeNull()
  })
})
