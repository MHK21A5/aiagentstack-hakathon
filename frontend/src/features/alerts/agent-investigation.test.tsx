import { describe, expect, it, vi } from 'vitest'
import { userEvent } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import { SidebarProvider } from '@/components/ui/sidebar'
import { AlertsPage } from './index'

const mocks = vi.hoisted(() => ({
  navigate: vi.fn(),
  proposal: vi.fn(),
  revoke: vi.fn(),
}))

vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => mocks.navigate,
}))

vi.mock('@/components/search', () => ({
  Search: () => null,
}))

vi.mock('@/components/agentshield-header', () => ({
  AgentShieldHeader: () => null,
}))

vi.mock('@/components/layout/main', () => ({
  Main: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}))

vi.mock('@/lib/api', () => ({
  clearAccessToken: vi.fn(),
  getAuthenticatedUser: () => ({ role: 'ADMIN' }),
  getAccessToken: () => null,
  TRANSPORT_MODE: 'real',
  isEndpointUnavailableError: () => false,
  useAgentProposalMutation: () => ({ isPending: false, mutate: mocks.proposal }),
  useAuditQuery: () => ({ data: [], isFetching: false, refetch: vi.fn() }),
  useClusterDeploymentQuery: () => ({ data: null, isError: false }),
  useContractQuery: () => ({ data: null }),
  useRevokeContractMutation: () => ({ isPending: false, mutateAsync: mocks.revoke }),
}))

describe('Alerts Investigate with Agent', () => {
  it('requests an advisory proposal before navigating to Control', async () => {
    mocks.proposal.mockImplementation((_objective: string, callbacks: { onSuccess?: (value: object) => void }) => {
      callbacks.onSuccess?.({
        status: 'no_evidence',
        reason_code: 'GATEWAY_DENIED',
        members: [],
        consensus_proposal: null,
        review_hint: false,
        evidence_summary: null,
      })
    })
    const { getByRole } = await render(
      <SidebarProvider>
        <AlertsPage />
      </SidebarProvider>
    )
    await userEvent.click(getByRole('button', { name: 'Investigate with Agent' }).first())
    expect(mocks.proposal).toHaveBeenCalledWith(
      expect.stringContaining('Diagnose high CPU utilization'),
      expect.any(Object)
    )
    expect(mocks.navigate).toHaveBeenCalledWith({ to: '/control' })
  })
})
