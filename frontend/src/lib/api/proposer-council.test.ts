import { afterEach, describe, expect, it, vi } from 'vitest'
import { fixtureTransport } from './fixtures'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('proposer and council API transport', () => {
  it('uses backend registry and proposal endpoints with the D1 request shapes', async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = []
    const responses: unknown[] = [
      [{ id: 'rules', kind: 'rules', model: 'rules-v1', key_configured: false }],
      [{
        agent_id: 'agent-1', name: 'Council member', provider_id: 'rules',
        enabled: true, created_by: 'admin', created_at: '2026-12-13T10:00:00Z',
        provider_kind: 'rules', model: 'rules-v1',
      }],
      {
        agent_id: 'agent-2', name: 'New member', provider_id: 'rules', enabled: true,
        created_by: 'admin', created_at: '2026-12-13T10:01:00Z',
        provider_kind: 'rules', model: 'rules-v1',
      },
      {
        agent_id: 'agent-2', name: 'New member', provider_id: 'rules', enabled: false,
        created_by: 'admin', created_at: '2026-12-13T10:01:00Z',
        provider_kind: 'rules', model: 'rules-v1',
      },
      {
        status: 'no_proposal', reason_code: 'ALL_VOTES_INVALID', members: [],
        consensus_proposal: null, review_hint: false, evidence_summary: null,
      },
    ]
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init })
      return new Response(JSON.stringify(responses[calls.length - 1]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }))
    const { realTransport } = await import('./client')
    await realTransport.getProposerProviders()
    await realTransport.getProposers()
    await realTransport.createProposer({ name: 'New member', provider_id: 'rules' })
    await realTransport.setProposerEnabled('agent-2', false)
    await realTransport.createAgentProposal('inspect demo-app')

    expect(calls.map((call) => new URL(call.url, 'http://frontend').pathname)).toEqual([
      '/api/v1/proposers/providers',
      '/api/v1/proposers',
      '/api/v1/proposers',
      '/api/v1/proposers/agent-2',
      '/api/v1/agent/proposals',
    ])
    expect(JSON.parse(String(calls[2].init?.body))).toEqual({
      name: 'New member', provider_id: 'rules',
    })
    expect(JSON.parse(String(calls[3].init?.body))).toEqual({ enabled: false })
    expect(JSON.parse(String(calls[4].init?.body))).toEqual({ objective: 'inspect demo-app' })
    expect(calls.every((call) => !call.url.includes('gateway'))).toBe(true)
  })

  it('fixture transport supplies matching provider, registry, toggle and proposal data', async () => {
    const providers = await fixtureTransport.getProposerProviders()
    const records = await fixtureTransport.getProposers()
    const result = await fixtureTransport.createAgentProposal('sample objective')
    expect(providers[0]).toEqual({
      id: 'rules-sample', kind: 'rules', model: 'rules-v1', key_configured: false,
    })
    expect(records[0].provider_id).toBe('ollama-sample')
    expect(result.status).toBe('consensus')
    expect(result.members[0].proposal?.proposed_action).toBe('scale_deployment')
    const updated = await fixtureTransport.setProposerEnabled(records[0].agent_id, false)
    expect(updated.enabled).toBe(false)
    const created = await fixtureTransport.createProposer({ name: 'Fixture member', provider_id: 'rules-sample' })
    expect(created.enabled).toBe(true)
  })
})
