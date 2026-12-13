import type { AgentProposalResponse } from '@/lib/api'

const CONTROL_PROPOSAL_KEY = 'agentshield.advisory_proposal'

export function saveProposalForControl(objective: string, proposal: AgentProposalResponse): void {
  try {
    window.sessionStorage.setItem(
      CONTROL_PROPOSAL_KEY,
      JSON.stringify({ objective: objective.slice(0, 500), proposal })
    )
  } catch {
    // The Control objective field can be used again if session storage is unavailable.
  }
}

export function consumeProposalForControl(): {
  objective: string
  proposal: AgentProposalResponse
} | null {
  try {
    const raw = window.sessionStorage.getItem(CONTROL_PROPOSAL_KEY)
    if (!raw) return null
    window.sessionStorage.removeItem(CONTROL_PROPOSAL_KEY)
    const value = JSON.parse(raw) as {
      objective?: unknown
      proposal?: AgentProposalResponse
    }
    if (typeof value.objective !== 'string' || !value.proposal) return null
    return { objective: value.objective.slice(0, 500), proposal: value.proposal }
  } catch {
    return null
  }
}
