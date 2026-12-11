import { z } from 'zod'

const ActionStateSchema = z.enum([
  'REVIEW',
  'APPROVED',
  'EXECUTING',
  'SUCCEEDED',
  'FAILED',
  'UNKNOWN',
])

const DecisionSchema = z.enum(['ALLOW', 'REVIEW', 'BLOCK'])

const ContractStatusSchema = z.enum([
  'ACTIVE',
  'PENDING',
  'REVOKED',
  'EXPIRED',
  'UNKNOWN',
])

const RunStateSchema = z.enum([
  'RUNNING',
  'PAUSED',
  'STOPPED',
  'REVOKING',
  'UNKNOWN',
])

const ContractInfoSchema = z.object({
  id: z.string(),
  target: z.string(),
  tools: z.array(z.string()),
  replicas: z.object({
    min: z.number(),
    max: z.number(),
    current: z.number(),
  }),
  durationMinutes: z.number(),
  status: ContractStatusSchema,
  runState: RunStateSchema,
  expiresAt: z.string(),
  confirmed: z.boolean(),
})

const ApprovalActionSchema = z.object({
  id: z.string(),
  tool: z.string(),
  normalizedArgs: z.record(z.string(), z.unknown()),
  riskText: z.string(),
  deadline: z.string(),
  action_digest: z.string(),
  version: z.number(),
  state: ActionStateSchema,
  decision: DecisionSchema,
  reasonCode: z.string().optional(),
})

const AuditEntrySchema = z.object({
  id: z.string(),
  timestamp: z.string(),
  tool: z.string(),
  decision: DecisionSchema,
  state: ActionStateSchema,
  actionId: z.string(),
  reasonCode: z.string().optional(),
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
    'Error: VITE_API_URL is not set. Example: VITE_API_URL=http://localhost:8000 pnpm contract:check'
  )
  process.exit(1)
}
const baseUrl = rawBase.replace(/\/+$/, '')

const checks: Array<{ path: string; schema: z.ZodTypeAny }> = [
  { path: '/contract', schema: ContractInfoSchema },
  { path: '/approvals', schema: z.array(ApprovalActionSchema) },
  { path: '/audit', schema: z.array(AuditEntrySchema) },
]

const results: CheckResult[] = []
let hasFailure = false

for (const check of checks) {
  const url = `${baseUrl}${check.path}`
  try {
    const res = await fetch(url, {
      headers: { 'Content-Type': 'application/json' },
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
