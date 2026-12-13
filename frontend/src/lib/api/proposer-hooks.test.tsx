import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { render } from 'vitest-browser-react'

vi.mock('./client', async () => {
  const { fixtureTransport } = await import('./fixtures')
  return {
    apiClient: fixtureTransport,
    POLL_INTERVAL_MS: 3000,
    isEndpointUnavailableError: () => false,
    isGatewayUnreachableError: () => false,
  }
})

import {
  useAgentProposalMutation,
  useProposerProvidersQuery,
  useProposersQuery,
} from './hooks'

function ProposerHooksProbe() {
  const providers = useProposerProvidersQuery()
  const proposers = useProposersQuery()
  const proposal = useAgentProposalMutation()
  useEffect(() => {
    proposal.mutate('sample objective')
  }, [])
  return (
    <div>
      <p data-testid='provider-count'>{providers.data?.length ?? 0}</p>
      <p data-testid='proposer-count'>{proposers.data?.length ?? 0}</p>
      <p data-testid='proposal-status'>{proposal.data?.status ?? 'pending'}</p>
      <p data-testid='proposal-action'>{proposal.data?.consensus_proposal?.proposed_action ?? 'none'}</p>
    </div>
  )
}

describe('proposer and council hooks', () => {
  it('loads fixture registry data and resolves the proposal mutation', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    const { getByTestId } = await render(
      <QueryClientProvider client={queryClient}>
        <ProposerHooksProbe />
      </QueryClientProvider>
    )
    await expect.element(getByTestId('provider-count')).toHaveTextContent('2')
    await expect.element(getByTestId('proposer-count')).toHaveTextContent('1')
    await expect.element(getByTestId('proposal-status')).toHaveTextContent('consensus')
    await expect.element(getByTestId('proposal-action')).toHaveTextContent('scale_deployment')
    queryClient.clear()
  })
})
