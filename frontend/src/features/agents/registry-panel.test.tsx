import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import { AgentsRegistryPanel } from './registry-panel'

const registryMocks = vi.hoisted(() => ({
  useProposerProvidersQuery: vi.fn(),
  useProposersQuery: vi.fn(),
  useCreateProposerMutation: vi.fn(),
  useSetProposerEnabledMutation: vi.fn(),
}))

vi.mock('@/lib/api', () => ({
  TRANSPORT_MODE: 'fixture',
  getAuthenticatedUser: () => null,
  ...registryMocks,
}))

describe('Agents registry panel', () => {
  beforeEach(() => {
    registryMocks.useProposerProvidersQuery.mockReturnValue({
      data: [{ id: 'ollama-sample', kind: 'ollama', model: 'sample-model', key_configured: false }],
      isLoading: false,
      isError: false,
    })
    registryMocks.useProposersQuery.mockReturnValue({
      data: [{
        agent_id: 'sample-agent', name: 'Sample proposer', provider_id: 'ollama-sample',
        enabled: true, created_by: 'sample-data', created_at: '2026-12-13T10:00:00Z',
        provider_kind: 'ollama', model: 'sample-model',
      }],
      isLoading: false,
      isError: false,
    })
    registryMocks.useCreateProposerMutation.mockReturnValue({ isPending: false, isError: false, mutate: vi.fn() })
    registryMocks.useSetProposerEnabledMutation.mockReturnValue({ isPending: false, isError: false, mutate: vi.fn() })
  })
  it('shows configured provider metadata without URL or key inputs', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    const { getByLabelText, getByText } = await render(
      <QueryClientProvider client={queryClient}>
        <AgentsRegistryPanel isAdmin />
      </QueryClientProvider>
    )

    await expect.element(getByLabelText('Name')).toBeInTheDocument()
    await expect.element(getByLabelText('Configured provider')).toBeInTheDocument()
    await expect.element(getByText('Sample proposer')).toBeInTheDocument()
    const optionText = Array.from(document.querySelectorAll('#proposer-provider option'))
      .map((option) => option.textContent ?? '')
      .join(' ')
    expect(optionText).toContain('key configured: no')
    const inputMetadata = Array.from(document.querySelectorAll('input')).map((input) =>
      `${input.name} ${input.id} ${input.getAttribute('aria-label') ?? ''}`.toLowerCase()
    )
    expect(inputMetadata.some((value) => /url|api.?key|secret/.test(value))).toBe(false)
    queryClient.clear()
  })

  it('does not render registration controls for non-admin users', async () => {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    const { getByText } = await render(
      <QueryClientProvider client={queryClient}>
        <AgentsRegistryPanel isAdmin={false} />
      </QueryClientProvider>
    )
    await expect.element(getByText(/ADMIN users only/)).toBeInTheDocument()
    await expect.element(getByText('Sample proposer')).toBeInTheDocument()
    expect(document.getElementById('proposer-name')).toBeNull()
    queryClient.clear()
  })
})
