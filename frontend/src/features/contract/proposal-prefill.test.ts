import { describe, expect, it } from 'vitest'
import { buildContractPayload } from './index'
import {
  buildProposalContractPrefill,
  consumeProposalContractPrefill,
  saveProposalContractPrefill,
} from './prefill'

describe('advisory proposal contract prefill', () => {
  it('forces approval for a split vote and keeps the protected target fixed', () => {
    const prefill = buildProposalContractPrefill(
      'Review replica pressure',
      {
        observation: 'ready is below desired',
        proposed_action: 'scale_deployment',
        replicas: 2,
        explanation: 'Council votes split; human review is needed.',
        confidence: 'medium',
      },
      'Split vote. Operator approval is required.'
    )
    expect(prefill).not.toBeNull()
    expect(prefill?.requires_approval).toBe(true)
    expect(prefill?.namespace).toBe('demo')
    expect(prefill?.deployment).toBe('demo-app')
    const contract = buildContractPayload({
      action: prefill!.action,
      namespace: prefill!.namespace,
      deployment: prefill!.deployment,
      replicas: prefill!.replicas ?? 1,
      durationSeconds: 1800,
      objective: prefill!.objective,
    })
    expect(contract.constraints.requires_approval).toBe(true)
  })

  it('passes a reviewed prefill into the existing form and rejects invalid bounds', () => {
    const prefill = buildProposalContractPrefill(
      'Bounded scale',
      {
        observation: 'ready low',
        proposed_action: 'scale_deployment',
        replicas: 3,
        explanation: 'Sample vote',
        confidence: 'high',
      },
      'Consensus suggestion'
    )
    expect(prefill).not.toBeNull()
    saveProposalContractPrefill(prefill!)
    expect(consumeProposalContractPrefill()).toEqual(prefill)
    expect(buildProposalContractPrefill(
      'bad',
      { observation: 'bad', proposed_action: 'scale_deployment', replicas: 4, explanation: 'bad', confidence: 'low' },
      'bad'
    )).toBeNull()
  })
})
