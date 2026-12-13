import type { ProposalAction, ProposalDecision } from '@/lib/api'

export const CONTRACT_PREFILL_STORAGE_KEY = 'agentshield.proposal_contract_prefill'

export interface ProposalContractPrefill {
  objective: string
  action: Exclude<ProposalAction, 'none'>
  namespace: 'demo'
  deployment: 'demo-app'
  replicas: number | null
  requires_approval: true
  reason: string
}

export function buildProposalContractPrefill(
  objective: string,
  proposal: ProposalDecision,
  reason: string
): ProposalContractPrefill | null {
  if (proposal.proposed_action === 'none') return null
  if (
    proposal.proposed_action === 'scale_deployment' &&
    (!Number.isInteger(proposal.replicas) || proposal.replicas === null || proposal.replicas < 1 || proposal.replicas > 3)
  ) {
    return null
  }
  return {
    objective: objective.slice(0, 500),
    action: proposal.proposed_action,
    namespace: 'demo',
    deployment: 'demo-app',
    replicas: proposal.proposed_action === 'scale_deployment' ? proposal.replicas : null,
    requires_approval: true,
    reason: reason.slice(0, 400),
  }
}

export function saveProposalContractPrefill(prefill: ProposalContractPrefill): void {
  try {
    window.sessionStorage.setItem(CONTRACT_PREFILL_STORAGE_KEY, JSON.stringify(prefill))
  } catch {
    // The user can still fill the form manually if browser storage is unavailable.
  }
}

export function consumeProposalContractPrefill(): ProposalContractPrefill | null {
  try {
    const raw = window.sessionStorage.getItem(CONTRACT_PREFILL_STORAGE_KEY)
    if (!raw) return null
    window.sessionStorage.removeItem(CONTRACT_PREFILL_STORAGE_KEY)
    const value = JSON.parse(raw) as Partial<ProposalContractPrefill>
    if (
      (value.action !== 'scale_deployment' && value.action !== 'restart_deployment') ||
      value.namespace !== 'demo' ||
      value.deployment !== 'demo-app' ||
      value.requires_approval !== true ||
      typeof value.objective !== 'string' ||
      typeof value.reason !== 'string'
    ) {
      return null
    }
    const replicas =
      value.action === 'scale_deployment' &&
      Number.isInteger(value.replicas) &&
      Number(value.replicas) >= 1 &&
      Number(value.replicas) <= 3
        ? Number(value.replicas)
        : null
    if (value.action === 'scale_deployment' && replicas === null) return null
    return {
      objective: value.objective.slice(0, 500),
      action: value.action,
      namespace: 'demo',
      deployment: 'demo-app',
      replicas,
      requires_approval: true,
      reason: value.reason.slice(0, 400),
    }
  } catch {
    return null
  }
}
