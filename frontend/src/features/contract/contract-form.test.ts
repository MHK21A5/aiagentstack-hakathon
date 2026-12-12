import { describe, expect, it } from 'vitest'
import { TOOL_CATALOG, isExecutableContractAction } from '@/lib/api'
import {
  buildContractPayload,
  clampContractDurationSeconds,
} from './index'

describe('Contract form scope helpers', () => {
  it('caps contract duration at 1800 seconds and keeps the default bounded', () => {
    expect(clampContractDurationSeconds('86400')).toBe(1800)
    expect(clampContractDurationSeconds('1800')).toBe(1800)
    expect(clampContractDurationSeconds('0')).toBe(1)
    expect(clampContractDurationSeconds('invalid')).toBe(1800)
  })

  it('creates a scale action with one bounded desired replica target', () => {
    const payload = buildContractPayload({
      action: 'scale_deployment',
      namespace: 'demo',
      deployment: 'demo-app',
      replicas: 4,
      durationSeconds: 1800,
      objective: 'cpu mitigation',
    })
    expect(payload.action).toEqual({
      action: 'scale_deployment',
      target: 'deployment/demo-app',
      namespace: 'demo',
      parameters: { replicas: 3, reason: 'cpu mitigation' },
    })
    expect(payload.constraints.expires_in_seconds).toBe(1800)
  })

  it('builds the matching backend action arguments for reads', () => {
    const deployment = buildContractPayload({
      action: 'get_deployments',
      namespace: 'demo',
      deployment: 'demo-app',
      replicas: 2,
      durationSeconds: 1800,
      objective: '',
    })
    const logs = buildContractPayload({
      action: 'get_pod_logs',
      namespace: 'demo',
      deployment: 'demo-app',
      replicas: 2,
      durationSeconds: 1800,
      objective: '',
    })
    expect(deployment.action.parameters).toEqual({})
    expect(logs.action.parameters).toEqual({ tail_lines: 100 })
  })

  it('keeps legacy actions visible in the catalog but marks them non-executable', () => {
    expect(TOOL_CATALOG).toContain('get_pods')
    expect(TOOL_CATALOG).toContain('list_pods')
    expect(TOOL_CATALOG).toContain('describe_pod')
    expect(isExecutableContractAction('get_pods')).toBe(false)
    expect(isExecutableContractAction('get_deployments')).toBe(true)
  })
})
