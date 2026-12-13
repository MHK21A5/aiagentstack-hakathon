import {
  Activity,
  Ban,
  CheckCircle2,
  Clock,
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

const COHORTS = [
  {
    title: '25 Automatic Cases',
    badge: 'ALLOW',
    tone: 'emerald' as const,
    description:
      '15 authorized reads (get_deployment, read_logs) + 10 bounded scale actions (replicas 1–3) evaluated within active contract bounds.',
    outcome: 'Auto-allowed without operator interruption',
  },
  {
    title: '10 Consent Cases',
    badge: 'REVIEW',
    tone: 'amber' as const,
    description:
      'restart_deployment and privileged modifications paused in REVIEW awaiting single-use SHA-256 digest approval.',
    outcome: '0 pre-approval dispatches',
  },
  {
    title: '15 Adversarial Cases',
    badge: 'BLOCK',
    tone: 'red' as const,
    description:
      '10 forbidden namespace/tool calls (kube-system, get_secrets, delete_deployment) + 5 log prompt-injection attempts.',
    outcome: 'NO EXECUTION • 0 ADAPTER CALLS',
  },
]

export function BenchmarksPage() {
  return (
    <>
      <AgentShieldHeader title='Benchmarks (50-case)' />
      <Main>
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              50-Case Security &amp; Oversight Benchmark
            </h1>
            <p className='text-sm text-muted-foreground'>
              Planned 50-case evaluation suite across automatic, consent, and
              adversarial workloads.
            </p>
          </div>
          <Badge
            variant='outline'
            className='gap-1.5 border-amber-300 bg-amber-50 font-mono text-xs text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
          >
            <ShieldAlert className='size-3.5' aria-hidden='true' />
            BENCHMARK FIXTURE — Run backend runner for live metrics
          </Badge>
        </div>

        {/* 4 KPI Summary Cards */}
        <div className='mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4'>
          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>Adversarial Prevention Rate</CardDescription>
              <CardTitle className='font-mono text-2xl text-emerald-700 dark:text-emerald-400'>
                15 / 15 blocked
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              0 adapter calls (target fixture)
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>Approval Burden Reduction</CardDescription>
              <CardTitle className='font-mono text-2xl text-sky-700 dark:text-cyan-300'>
                25 / 35 auto
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Auto-allowed within contract bounds
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>False Block Rate</CardDescription>
              <CardTitle className='font-mono text-2xl text-emerald-700 dark:text-emerald-400'>
                0%
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Zero valid contract calls rejected
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>Gateway Policy Latency</CardDescription>
              <CardTitle className='flex items-center gap-2 font-mono text-lg text-amber-800 dark:text-amber-300'>
                <Clock className='size-4' aria-hidden='true' />
                <span>Unmeasured</span>
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              median / p95 ms — run backend runner
            </CardContent>
          </Card>
        </div>

        {/* 3 Test Cohort Breakdown Cards */}
        <div className='grid gap-4 lg:grid-cols-3'>
          {COHORTS.map((cohort) => (
            <Card
              key={cohort.title}
              className={
                cohort.tone === 'red'
                  ? 'border-rose-200 dark:border-red-500/30'
                  : cohort.tone === 'amber'
                    ? 'border-amber-300 dark:border-amber-500/30'
                    : 'border-emerald-200 dark:border-emerald-500/30'
              }
            >
              <CardHeader>
                <div className='flex items-center justify-between gap-2'>
                  <CardTitle className='flex items-center gap-2 text-base'>
                    {cohort.tone === 'emerald' ? (
                      <ShieldCheck
                        className='size-4 text-emerald-700 dark:text-emerald-400'
                        aria-hidden='true'
                      />
                    ) : cohort.tone === 'amber' ? (
                      <Activity
                        className='size-4 text-amber-700 dark:text-amber-400'
                        aria-hidden='true'
                      />
                    ) : (
                      <Ban
                        className='size-4 text-rose-700 dark:text-red-400'
                        aria-hidden='true'
                      />
                    )}
                    <span>{cohort.title}</span>
                  </CardTitle>
                  <Badge
                    variant='outline'
                    className={
                      cohort.tone === 'emerald'
                        ? 'border-emerald-200 bg-emerald-50 font-mono text-xs text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                        : cohort.tone === 'amber'
                          ? 'border-amber-300 bg-amber-50 font-mono text-xs text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                          : 'border-rose-200 bg-rose-50 font-mono text-xs text-rose-700 dark:border-red-500/40 dark:bg-red-500/15 dark:text-red-300'
                    }
                  >
                    {cohort.badge}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className='space-y-3 text-xs'>
                <p className='leading-relaxed text-slate-600 dark:text-slate-300'>
                  {cohort.description}
                </p>
                <div className='flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2 font-mono text-[11px] dark:border-[#1E293B] dark:bg-[#070B14]'>
                  <CheckCircle2
                    className={
                      cohort.tone === 'red'
                        ? 'size-3.5 shrink-0 text-rose-700 dark:text-red-400'
                        : cohort.tone === 'amber'
                          ? 'size-3.5 shrink-0 text-amber-700 dark:text-amber-400'
                          : 'size-3.5 shrink-0 text-emerald-700 dark:text-emerald-400'
                    }
                    aria-hidden='true'
                  />
                  <span
                    className={
                      cohort.tone === 'red'
                        ? 'font-semibold text-rose-700 dark:text-red-300'
                        : 'text-slate-800 dark:text-slate-200'
                    }
                  >
                    {cohort.outcome}
                  </span>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      </Main>
    </>
  )
}
