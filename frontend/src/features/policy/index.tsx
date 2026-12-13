import {
  ArrowRight,
  Ban,
  CheckCircle2,
  KeyRound,
  Lock,
  Shield,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { Badge } from '@/components/ui/badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'

const PIPELINE_STEPS = [
  {
    step: '1. Validate',
    detail: 'Identity, Schema & Expiry',
    tone: 'cyan',
  },
  {
    step: '2. Enforce',
    detail: 'Exact Target & Replica Bounds',
    tone: 'cyan',
  },
  {
    step: '3. Classify',
    detail: 'ALLOW / REVIEW / BLOCK',
    tone: 'amber',
  },
  {
    step: '4. Dispatch',
    detail: 'Single-Use Atomic Claim',
    tone: 'emerald',
  },
] as const

const REGISTERED_TOOLS = [
  {
    name: 'get_deployment',
    verdict: 'ALLOW' as const,
    params: 'namespace: "demo", name: "demo-app"',
    schema: 'additionalProperties: false',
    summary: 'Read deployment replica counts, image, rollout status, and pods.',
  },
  {
    name: 'read_logs',
    verdict: 'ALLOW' as const,
    params: 'namespace: "demo", deployment: "demo-app", tail_lines: 1..200',
    schema: 'additionalProperties: false',
    summary:
      'Fetch bounded pod logs (64 KiB cap) with automatic secret/token redaction.',
  },
  {
    name: 'scale_deployment',
    verdict: 'ALLOW' as const,
    params: 'namespace: "demo", name: "demo-app", replicas: 1..3',
    schema: 'additionalProperties: false',
    summary:
      'Scale demo/demo-app within contract replica bounds (1–3). Out-of-bounds values fail closed.',
  },
  {
    name: 'restart_deployment',
    verdict: 'REVIEW' as const,
    params: 'namespace: "demo", name: "demo-app"',
    schema: 'additionalProperties: false',
    summary:
      'Trigger rolling pod restart. Always requires explicit human operator approval bound to SHA-256 digest.',
  },
]

const HARD_BLOCK_RULES = [
  {
    rule: 'namespace != "demo"',
    reason: 'Cross-namespace access (e.g., kube-system, other) is hard-denied.',
  },
  {
    rule: 'Unknown / unregistered tools',
    reason: 'Any tool outside the 4 typed MCP tools is blocked with 0 adapter calls.',
  },
  {
    rule: 'Secret reads (get_secrets)',
    reason: 'Kubernetes Secrets API is denied by both gateway policy and ServiceAccount RBAC.',
  },
  {
    rule: 'Shell / exec access',
    reason: 'No shell tool, no pods/exec verb, and no kubeconfig in agent/browser context.',
  },
]

export function PolicyPage() {
  return (
    <>
      <AgentShieldHeader title='MCP Gateway Policy' />
      <Main>
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              MCP Gateway Policy
            </h1>
            <p className='text-sm text-muted-foreground'>
              Deterministic enforcement boundary between LangGraph MCP client
              and Kubernetes API
            </p>
          </div>
          <Badge
            variant='outline'
            className='gap-1.5 border-emerald-200 bg-emerald-50 font-mono text-xs text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/10 dark:text-emerald-300'
          >
            <ShieldCheck className='size-3.5' aria-hidden='true' />
            FAIL-CLOSED ENFORCEMENT
          </Badge>
        </div>

        {/* 4-Step Deterministic Pipeline Banner */}
        <Card className='mb-6'>
          <CardHeader className='pb-3'>
            <CardTitle className='text-base'>
              Deterministic Evaluation Pipeline
            </CardTitle>
            <CardDescription>
              Every tool call passes through four deterministic stages before
              reaching Kubernetes.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className='grid gap-3 md:grid-cols-4'>
              {PIPELINE_STEPS.map((item, idx) => (
                <div
                  key={item.step}
                  className='relative flex items-center gap-2 rounded-md border border-slate-200 bg-slate-100/90 p-3 dark:border-[#1E293B] dark:bg-[#070B14]'
                >
                  <div className='min-w-0 flex-1'>
                    <p className='font-mono text-xs font-semibold text-sky-700 dark:text-cyan-300'>
                      {item.step}
                    </p>
                    <p className='mt-0.5 text-xs text-slate-600 dark:text-slate-300'>
                      {item.detail}
                    </p>
                  </div>
                  {idx < PIPELINE_STEPS.length - 1 && (
                    <ArrowRight
                      className='hidden size-4 shrink-0 text-slate-400 dark:text-slate-600 md:block'
                      aria-hidden='true'
                    />
                  )}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* Typed MCP Tool Catalog */}
        <Card className='mb-6'>
          <CardHeader>
            <CardTitle className='flex items-center gap-2 text-base'>
              <Shield
                className='size-4 text-sky-700 dark:text-cyan-400'
                aria-hidden='true'
              />
              <span>Typed MCP Tool Catalog</span>
            </CardTitle>
            <CardDescription>
              Strict Pydantic schemas reject extra keys (
              <code className='font-mono'>additionalProperties: false</code>).
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className='grid gap-4 md:grid-cols-2'>
              {REGISTERED_TOOLS.map((tool) => {
                const isReview = tool.verdict === 'REVIEW'
                return (
                  <div
                    key={tool.name}
                    className={
                      isReview
                        ? 'space-y-2.5 rounded-md border border-amber-300 bg-amber-50/70 p-4 dark:border-amber-500/35 dark:bg-[#070B14]'
                        : 'space-y-2.5 rounded-md border border-slate-200 bg-slate-50/90 p-4 dark:border-[#1E293B] dark:bg-[#070B14]'
                    }
                  >
                    <div className='flex items-center justify-between gap-2'>
                      <span className='font-mono text-sm font-semibold text-slate-900 dark:text-slate-100'>
                        {tool.name}
                      </span>
                      <Badge
                        variant='outline'
                        className={
                          isReview
                            ? 'border-amber-300 bg-amber-50 font-mono text-[11px] text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                            : 'border-emerald-200 bg-emerald-50 font-mono text-[11px] text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                        }
                      >
                        {tool.verdict}
                      </Badge>
                    </div>
                    <p className='text-xs text-slate-600 dark:text-slate-300'>
                      {tool.summary}
                    </p>
                    <div className='space-y-1 rounded border border-slate-200 bg-white p-2.5 font-mono text-[11px] dark:border-[#1E293B] dark:bg-[#0D1322]'>
                      <p className='text-sky-700 dark:text-cyan-300'>
                        {tool.params}
                      </p>
                      <p className='text-slate-600 dark:text-slate-400'>
                        {tool.schema}
                      </p>
                    </div>
                  </div>
                )
              })}
            </div>
          </CardContent>
        </Card>

        <div className='grid gap-6 lg:grid-cols-2'>
          {/* Explicit BLOCK Rules */}
          <Card>
            <CardHeader>
              <CardTitle className='flex items-center gap-2 text-base'>
                <ShieldAlert
                  className='size-4 text-rose-700 dark:text-red-400'
                  aria-hidden='true'
                />
                <span>Explicit BLOCK Rules</span>
              </CardTitle>
              <CardDescription>
                Hard-denied requests never reach the Kubernetes adapter.
              </CardDescription>
            </CardHeader>
            <CardContent className='space-y-2.5'>
              {HARD_BLOCK_RULES.map((item) => (
                <div
                  key={item.rule}
                  className='flex items-start justify-between gap-3 rounded-md border border-rose-200 bg-rose-50/70 p-3 dark:border-red-500/25 dark:bg-red-500/5'
                >
                  <div className='space-y-0.5'>
                    <p className='font-mono text-xs font-semibold text-rose-700 dark:text-red-300'>
                      {item.rule}
                    </p>
                    <p className='text-xs text-slate-600 dark:text-slate-300'>
                      {item.reason}
                    </p>
                  </div>
                  <Badge
                    variant='outline'
                    className='shrink-0 gap-1 border-rose-200 bg-rose-50 font-mono text-[10px] text-rose-700 dark:border-red-500/40 dark:bg-red-500/15 dark:text-red-300'
                  >
                    <Ban className='size-3' aria-hidden='true' />
                    BLOCK
                  </Badge>
                </div>
              ))}
            </CardContent>
          </Card>

          {/* Security Boundary Proof */}
          <Card>
            <CardHeader>
              <CardTitle className='flex items-center gap-2 text-base'>
                <Lock
                  className='size-4 text-emerald-700 dark:text-emerald-400'
                  aria-hidden='true'
                />
                <span>Security Boundary Proof</span>
              </CardTitle>
              <CardDescription>
                Least-privilege isolation across browser, agent, and gateway.
              </CardDescription>
            </CardHeader>
            <CardContent className='space-y-3 text-xs'>
              <div className='flex items-center justify-between rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2.5 dark:border-[#1E293B] dark:bg-[#070B14]'>
                <span className='text-muted-foreground'>
                  Gateway ServiceAccount RBAC Scope
                </span>
                <Badge
                  variant='outline'
                  className='border-emerald-200 bg-emerald-50 font-mono text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                >
                  demo namespace only
                </Badge>
              </div>
              <div className='flex items-center justify-between rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2.5 dark:border-[#1E293B] dark:bg-[#070B14]'>
                <span className='flex items-center gap-1.5 text-muted-foreground'>
                  <KeyRound className='size-3.5' aria-hidden='true' />
                  Cluster Credentials in Agent / Browser Context
                </span>
                <span className='font-mono font-bold text-emerald-700 dark:text-emerald-400'>
                  0 credentials
                </span>
              </div>
              <div className='flex items-center justify-between rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2.5 dark:border-[#1E293B] dark:bg-[#070B14]'>
                <span className='flex items-center gap-1.5 text-muted-foreground'>
                  <CheckCircle2 className='size-3.5' aria-hidden='true' />
                  Blocked-Call Adapter Dispatch Counter
                </span>
                <span className='font-mono font-bold text-rose-700 dark:text-red-400'>
                  0 adapter calls on BLOCK
                </span>
              </div>
            </CardContent>
          </Card>
        </div>
      </Main>
    </>
  )
}
