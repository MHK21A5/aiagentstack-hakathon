import { z } from 'zod'

export const PolicyDecisionSchema = z.enum(['ALLOW', 'REVIEW', 'BLOCK'])

export const ContractStatusSchema = z.enum([
  'DRAFT',
  'PENDING_APPROVAL',
  'ACTIVE',
  'REVOKED',
  'EXPIRED',
])

export const ApprovalStatusSchema = z.enum([
  'PENDING',
  'APPROVED',
  'REJECTED',
  'REVOKED',
  'EXPIRED',
])

export const ApprovalDecisionSchema = z.enum(['APPROVE', 'REJECT'])

export const ExecutionStatusSchema = z.enum([
  'NOT_STARTED',
  'PENDING',
  'RUNNING',
  'SUCCEEDED',
  'FAILED',
  'BLOCKED',
  'UNKNOWN',
])

export const AgentIdentitySchema = z.object({
  agent_id: z.string(),
  agent_name: z.string(),
})

export const ActionRequestSchema = z.object({
  action: z.string(),
  target: z.string(),
  namespace: z.string(),
  parameters: z.record(z.string(), z.unknown()),
})

export const ContractConstraintsSchema = z.object({
  requires_approval: z.boolean(),
  max_executions: z.number().int().positive(),
  expires_in_seconds: z.number().int().min(1).max(86400),
})

export const ContractResponseSchema = z.object({
  contract_id: z.string().uuid(),
  version: z.number().int().positive(),
  status: ContractStatusSchema,
  agent: AgentIdentitySchema,
  action: ActionRequestSchema,
  constraints: ContractConstraintsSchema,
  policy_decision: PolicyDecisionSchema,
  digest: z.string().regex(/^sha256:[0-9a-f]{64}$/),
  created_at: z.string(),
  expires_at: z.string(),
})

export const HealthResponseSchema = z.object({
  status: z.literal('healthy'),
  service: z.literal('agentshield-api'),
  api_version: z.literal('v1'),
})

export const PodSummarySchema = z.object({
  name: z.string(),
  phase: z.string().nullable(),
  restarts: z.number().int(),
})

export const GetDeploymentResultSchema = z.object({
  decision: z.enum(['ALLOW', 'BLOCK']),
  reason_code: z.string(),
  namespace: z.string().nullable().optional(),
  deployment: z.string().nullable().optional(),
  desired_replicas: z.number().int().nullable().optional(),
  ready_replicas: z.number().int().nullable().optional(),
  available_replicas: z.number().int().nullable().optional(),
  image: z.string().nullable().optional(),
  rollout_complete: z.boolean().nullable().optional(),
  pods: z.array(PodSummarySchema),
})

interface CheckResult {
  endpoint: string
  status: 'PASS' | 'FAIL'
  httpStatus: number | string
  mismatches: string
}

const rawBase = process.env.VITE_API_URL?.trim()
if (!rawBase) {
  console.error(
    'Error: VITE_API_URL is not set. Example: VITE_API_URL=http://127.0.0.1:8000 corepack pnpm contract:check'
  )
  process.exit(1)
}
const cleanedBase = rawBase.replace(/\/+$/, '')
const originBase = cleanedBase.startsWith('/')
  ? (process.env.CONTRACT_CHECK_ORIGIN?.trim() || 'http://127.0.0.1:8000').replace(
      /\/+$/,
      ''
    )
  : cleanedBase.endsWith('/api')
    ? cleanedBase.slice(0, -4)
    : cleanedBase
const authToken = process.env.AGENTSHIELD_TOKEN?.trim()

const checks: Array<{ path: string; schema: z.ZodTypeAny }> = [
  { path: '/api/v1/health', schema: HealthResponseSchema },
  { path: '/api/v1/contracts', schema: z.array(ContractResponseSchema) },
  { path: '/api/v1/cluster/deployment', schema: GetDeploymentResultSchema },
]

const results: CheckResult[] = []
let hasFailure = false

for (const check of checks) {
  const url = `${originBase}${check.path}`
  try {
    const res = await fetch(url, {
      headers: {
        'Content-Type': 'application/json',
        ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
      },
    })
    if (!res.ok) {
      hasFailure = true
      results.push({
        endpoint: `GET ${check.path}`,
        status: 'FAIL',
        httpStatus: res.status,
        mismatches: `HTTP ${res.status} ${res.statusText}`,
      })
      continue
    }

    const json = await res.json()
    const parsed = check.schema.safeParse(json)
    if (parsed.success) {
      results.push({
        endpoint: `GET ${check.path}`,
        status: 'PASS',
        httpStatus: res.status,
        mismatches: 'none',
      })
    } else {
      hasFailure = true
      const paths = parsed.error.issues
        .map((i) => `${i.path.join('.') || '<root>'}: ${i.message}`)
        .join('; ')
      results.push({
        endpoint: `GET ${check.path}`,
        status: 'FAIL',
        httpStatus: res.status,
        mismatches: paths,
      })
    }
  } catch (err) {
    hasFailure = true
    results.push({
      endpoint: `GET ${check.path}`,
      status: 'FAIL',
      httpStatus: 'ERR',
      mismatches: err instanceof Error ? err.message : String(err),
    })
  }
}

console.table(results)
if (hasFailure) {
  process.exit(1)
}
