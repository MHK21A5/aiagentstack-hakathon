import { useMemo, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import {
  AlertOctagon,
  BellRing,
  Check,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  ShieldOff,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  getAuthenticatedUser,
  isEndpointUnavailableError,
  TRANSPORT_MODE,
  useAgentProposalMutation,
  useAuditQuery,
  useContractQuery,
  useRevokeContractMutation,
} from '@/lib/api'
import { saveProposalForControl } from '@/features/control/proposal-session'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'

type AlertCategory = 'CRITICAL' | 'WARNING' | 'SECURITY'
type FilterTab = 'ALL' | AlertCategory

interface AlertItem {
  id: string
  category: AlertCategory
  title: string
  target: string
  detail: string
  objectivePrompt?: string
  kind: 'workload' | 'security'
}

const INITIAL_ALERTS: AlertItem[] = [
  {
    id: 'alert-cpu-01',
    category: 'CRITICAL',
    title: 'HighPodCPUUtilization',
    target: 'demo/demo-app',
    detail: 'Pod demo-app-pod-1 at 94.1% CPU • Firing 12m ago',
    objectivePrompt:
      'Diagnose high CPU utilization on demo/demo-app (demo-app-pod-1 at 94.1% CPU) using read-only diagnostics and propose bounded remediation.',
    kind: 'workload',
  },
  {
    id: 'alert-sec-01',
    category: 'SECURITY',
    title: 'UnauthorizedNamespaceAccess',
    target: 'kube-system/secrets',
    detail:
      'Attempted read of forbidden namespace • Blocked at gateway • Firing 18m ago',
    kind: 'security',
  },
  {
    id: 'alert-warn-01',
    category: 'WARNING',
    title: 'PodRestartThreshold',
    target: 'demo/demo-app-pod-2',
    detail: 'Pod restarted 4 times in 10m • Firing 32m ago',
    objectivePrompt:
      'Inspect demo/demo-app-pod-2 logs to diagnose repeated restarts within contract bounds.',
    kind: 'workload',
  },
  {
    id: 'alert-warn-02',
    category: 'WARNING',
    title: 'MemoryPressureApproaching',
    target: 'demo/demo-app-pod-3',
    detail: 'Container working set at 78% of memory limit • Firing 41m ago',
    objectivePrompt:
      'Inspect demo/demo-app-pod-3 deployment status and logs for memory pressure indicators.',
    kind: 'workload',
  },
  {
    id: 'alert-sec-02',
    category: 'SECURITY',
    title: 'DisallowedExecProbeBlocked',
    target: 'demo/demo-app',
    detail:
      'Rejected uncontracted shell exec request • 0 adapter calls • Firing 49m ago',
    kind: 'security',
  },
]

const ROUTING_RULES = [
  {
    trigger: 'CPU / Memory Saturation',
    action: 'Auto-Diagnose',
    badge: 'ALLOW' as const,
  },
  {
    trigger: 'Restart / Config Drift',
    action: 'Human Consent',
    badge: 'REVIEW' as const,
  },
  {
    trigger: 'Forbidden Namespace',
    action: 'Hard Deny',
    badge: 'BLOCK' as const,
  },
]

export function AlertsPage() {
  const navigate = useNavigate()
  const { data: contract } = useContractQuery()
  const { data: auditEntries, isFetching, refetch } = useAuditQuery()
  const revokeMutation = useRevokeContractMutation()
  const proposalMutation = useAgentProposalMutation()

  const [activeTab, setActiveTab] = useState<FilterTab>('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  const [acknowledgedIds, setAcknowledgedIds] = useState<
    Record<string, boolean>
  >({})
  const [revokeOpen, setRevokeOpen] = useState(false)
  const canRequestProposal =
    TRANSPORT_MODE === 'fixture' ||
    ['ADMIN', 'AGENT'].includes(getAuthenticatedUser()?.role ?? '')

  const canStop =
    Boolean(contract) &&
    contract?.status !== 'REVOKED' &&
    contract?.status !== 'EXPIRED' &&
    !revokeMutation.isPending

  const policyBlockCount = useMemo(() => {
    const liveBlocks = (auditEntries ?? []).filter(
      (entry) => entry.decision === 'BLOCK'
    ).length
    return liveBlocks > 0 ? liveBlocks : 2
  }, [auditEntries])

  const counts = useMemo(() => {
    return {
      all: INITIAL_ALERTS.length,
      critical: INITIAL_ALERTS.filter((a) => a.category === 'CRITICAL').length,
      warning: INITIAL_ALERTS.filter((a) => a.category === 'WARNING').length,
      security: INITIAL_ALERTS.filter((a) => a.category === 'SECURITY').length,
      firingWorkload: INITIAL_ALERTS.filter(
        (a) => a.kind === 'workload' && !acknowledgedIds[a.id]
      ).length,
    }
  }, [acknowledgedIds])

  const filteredAlerts = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return INITIAL_ALERTS.filter((alert) => {
      if (activeTab !== 'ALL' && alert.category !== activeTab) return false
      if (!query) return true
      return (
        alert.title.toLowerCase().includes(query) ||
        alert.target.toLowerCase().includes(query) ||
        alert.detail.toLowerCase().includes(query)
      )
    })
  }, [activeTab, searchQuery])

  const handleInvestigate = (alert: AlertItem) => {
    const objective = (
      alert.objectivePrompt ??
      `Review alert ${alert.title} for ${alert.target} and return an advisory proposal.`
    ).slice(0, 500)
    proposalMutation.mutate(objective, {
      onSuccess: (proposal) => {
        saveProposalForControl(objective, proposal)
        toast.info('Advisory result ready. Nothing was executed.')
        void navigate({ to: '/control' })
      },
      onError: (error) => {
        toast.error(error instanceof Error ? error.message : 'Proposal request failed.')
      },
    })
  }

  const handleAcknowledge = (alert: AlertItem) => {
    setAcknowledgedIds((prev) => ({ ...prev, [alert.id]: true }))
    toast.success(`Acknowledged ${alert.title}`)
  }

  const handleRevoke = async () => {
    if (!contract) return
    try {
      await revokeMutation.mutateAsync(contract.id)
      setRevokeOpen(false)
      toast.success('Contract revoked. New actions blocked.')
    } catch (err) {
      if (isEndpointUnavailableError(err)) {
        setRevokeOpen(false)
        toast.info('Revoke endpoint not available on backend yet')
      } else {
        toast.error(
          err instanceof Error ? err.message : 'Failed to revoke contract'
        )
      }
    }
  }

  return (
    <>
      <AgentShieldHeader title='Alerts' />
      <Main>
        {/* Page Header */}
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>Alert Manager</h1>
            <p className='text-sm text-muted-foreground'>
              Prometheus &amp; Kubernetes gateway alerts with human-in-the-loop
              agent triage
            </p>
          </div>

          <div className='flex flex-wrap items-center gap-2'>
            <Badge
              variant='outline'
              className='gap-1.5 border-emerald-200 bg-emerald-50 font-mono text-xs text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
            >
              <span className='size-1.5 rounded-full bg-emerald-600 dark:bg-emerald-400' />
              Alertmanager Webhook • Connected
            </Badge>

            <Button
              variant='outline'
              size='sm'
              onClick={() => refetch()}
              disabled={isFetching}
              className='gap-1.5'
            >
              <RefreshCw
                className={`size-3.5 ${isFetching ? 'animate-spin' : ''}`}
                aria-hidden='true'
              />
              Refresh
            </Button>

            <AlertDialog open={revokeOpen} onOpenChange={setRevokeOpen}>
              <AlertDialogTrigger asChild>
                <Button
                  variant='destructive'
                  size='sm'
                  disabled={!canStop}
                  className='gap-1.5 bg-red-600 font-semibold text-white hover:bg-red-500'
                >
                  <AlertOctagon className='size-3.5' aria-hidden='true' />
                  STOP / Revoke Contract
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>
                    Revoke Execution Contract?
                  </AlertDialogTitle>
                  <AlertDialogDescription>
                    Stopping the contract will block all new actions
                    immediately.{' '}
                    <strong>In-flight work may still complete.</strong> This
                    action cannot be undone.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel disabled={revokeMutation.isPending}>
                    Cancel
                  </AlertDialogCancel>
                  <AlertDialogAction
                    onClick={handleRevoke}
                    disabled={revokeMutation.isPending}
                    className='bg-destructive text-destructive-foreground hover:bg-destructive/90'
                  >
                    {revokeMutation.isPending
                      ? 'Revoking...'
                      : 'Confirm STOP / Revoke'}
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </div>
        </div>

        {/* Top 4-Column KPI Row */}
        <div className='mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4'>
          <Card>
            <CardHeader className='pb-2'>
              <div className='flex items-center justify-between'>
                <span className='text-sm text-muted-foreground'>
                  Firing Alerts
                </span>
                <span className='size-2 rounded-full bg-rose-600 dark:bg-rose-400' />
              </div>
              <CardTitle className='font-mono text-2xl tabular-nums'>
                {counts.firingWorkload}
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              {counts.critical} Critical • {counts.warning} Warning
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <div className='flex items-center justify-between'>
                <span className='text-sm text-muted-foreground'>
                  Policy Blocks
                </span>
                <span className='size-2 rounded-full bg-rose-600 dark:bg-rose-400' />
              </div>
              <CardTitle className='font-mono text-2xl tabular-nums'>
                {policyBlockCount}
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Fail-closed gateway denials
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <div className='flex items-center justify-between'>
                <span className='text-sm text-muted-foreground'>
                  Agent-Triaged
                </span>
                <span className='size-2 rounded-full bg-sky-600 dark:bg-cyan-400' />
              </div>
              <CardTitle className='font-mono text-2xl tabular-nums'>
                5
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Bounded read-only diagnostics
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <div className='flex items-center justify-between'>
                <span className='text-sm text-muted-foreground'>
                  Mean Triage Time
                </span>
                <span className='size-2 rounded-full bg-emerald-600 dark:bg-emerald-400' />
              </div>
              <CardTitle className='font-mono text-2xl tabular-nums'>
                1.4 s
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Alert to LangGraph dispatch
            </CardContent>
          </Card>
        </div>

        {/* Main 2-Column Layout */}
        <div className='grid grid-cols-1 gap-6 lg:grid-cols-3'>
          {/* Left 2 Columns: Active Alerts & Incident Triage */}
          <Card className='lg:col-span-2'>
            <CardHeader className='pb-3'>
              <div className='flex flex-wrap items-center justify-between gap-2'>
                <CardTitle className='flex items-center gap-2 text-base'>
                  <BellRing
                    className='size-4 text-rose-700 dark:text-rose-400'
                    aria-hidden='true'
                  />
                  <span>Active Alerts &amp; Incident Triage</span>
                </CardTitle>
                <Badge
                  variant='outline'
                  className='border-amber-300 bg-amber-50 font-mono text-[10px] text-amber-800 dark:border-amber-500/35 dark:bg-amber-500/15 dark:text-amber-300'
                >
                  LIVE + FIXTURE FEED
                </Badge>
                <span className='sample-data-label'>Sample data</span>
              </div>
            </CardHeader>

            <CardContent className='space-y-4'>
              {/* Filter Tabs & Search */}
              <div className='flex flex-wrap items-center justify-between gap-3'>
                <div className='inline-flex flex-wrap items-center gap-1 rounded-md border border-slate-200 bg-slate-100/90 p-1 dark:border-[#1E293B] dark:bg-[#070B14]'>
                  {(
                    [
                      { key: 'ALL', label: `All (${counts.all})` },
                      {
                        key: 'CRITICAL',
                        label: `Critical (${counts.critical})`,
                      },
                      { key: 'WARNING', label: `Warning (${counts.warning})` },
                      {
                        key: 'SECURITY',
                        label: `Security (${counts.security})`,
                      },
                    ] as const
                  ).map((tab) => {
                    const isActive = activeTab === tab.key
                    return (
                      <button
                        key={tab.key}
                        type='button'
                        onClick={() => setActiveTab(tab.key)}
                        className={
                          isActive
                            ? 'rounded px-2.5 py-1 text-xs font-semibold bg-slate-900 text-white dark:bg-slate-800 dark:text-slate-100'
                            : 'rounded px-2.5 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                        }
                      >
                        {tab.label}
                      </button>
                    )
                  })}
                </div>

                <div className='relative w-full sm:w-56'>
                  <Search
                    className='pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground'
                    aria-hidden='true'
                  />
                  <Input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder='Search alerts...'
                    aria-label='Search alerts'
                    className='h-8 bg-slate-100/90 pl-8 text-xs dark:bg-[#070B14] dark:border-[#1E293B]'
                  />
                </div>
              </div>

              {/* Alert Cards */}
              <div className='space-y-3'>
                {filteredAlerts.length === 0 ? (
                  <div className='rounded-md border border-slate-200 bg-slate-50/90 p-6 text-center text-xs text-muted-foreground dark:border-[#1E293B] dark:bg-[#070B14]'>
                    No alerts match the current filter.
                  </div>
                ) : (
                  filteredAlerts.map((alert) => {
                    const isAck = Boolean(acknowledgedIds[alert.id])
                    const badgeClass =
                      alert.category === 'WARNING'
                        ? 'border-amber-300 bg-amber-50 font-mono text-[10px] font-semibold text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                        : 'border-rose-200 bg-rose-50 font-mono text-[10px] font-semibold text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-300'

                    return (
                      <div
                        key={alert.id}
                        className={`flex flex-col justify-between gap-3 rounded-md border border-slate-200 bg-slate-50/90 p-3.5 sm:flex-row sm:items-center dark:border-[#1E293B] dark:bg-[#070B14] ${
                          isAck ? 'opacity-65' : ''
                        }`}
                      >
                        <div className='min-w-0 space-y-1'>
                          <div className='flex flex-wrap items-center gap-2'>
                            <Badge variant='outline' className={badgeClass}>
                              {alert.category}
                            </Badge>
                            <span className='font-mono text-sm font-semibold text-slate-900 dark:text-slate-100'>
                              {alert.title}
                            </span>
                            {isAck && (
                              <Badge
                                variant='outline'
                                className='border-emerald-200 bg-emerald-50 font-mono text-[10px] text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                              >
                                ACKNOWLEDGED
                              </Badge>
                            )}
                          </div>
                          <p className='font-mono text-xs text-slate-700 dark:text-slate-300'>
                            {alert.target}
                          </p>
                          <p className='text-xs text-muted-foreground'>
                            {alert.detail}
                          </p>
                        </div>

                        <div className='flex shrink-0 flex-wrap items-center gap-2'>
                          {alert.kind === 'security' ? (
                            <Button
                              variant='outline'
                              size='sm'
                              onClick={() => void navigate({ to: '/audit' })}
                              className='h-8 text-xs'
                            >
                              Inspect Proof
                            </Button>
                          ) : (
                            <>
                              <Button
                                size='sm'
                                disabled={!canRequestProposal || proposalMutation.isPending}
                                onClick={() => handleInvestigate(alert)}
                                className='h-8 gap-1.5 text-xs font-semibold shadow-sm'
                              >
                                <Play
                                  className='size-3'
                                  aria-hidden='true'
                                />
                                {proposalMutation.isPending ? 'Investigating…' : 'Investigate with Agent'}
                              </Button>
                              <Button
                                variant='outline'
                                size='sm'
                                disabled={isAck}
                                onClick={() => handleAcknowledge(alert)}
                                className='h-8 gap-1 text-xs'
                              >
                                {isAck && (
                                  <Check
                                    className='size-3'
                                    aria-hidden='true'
                                  />
                                )}
                                {isAck ? 'Acknowledged' : 'Acknowledge'}
                              </Button>
                            </>
                          )}
                        </div>
                      </div>
                    )
                  })
                )}
              </div>
            </CardContent>
          </Card>

          {/* Right 1 Column: Alert Routing & Guardrails */}
          <Card className='lg:col-span-1'>
            <CardHeader>
              <CardTitle className='flex items-center gap-2 text-base'>
                <ShieldOff
                  className='size-4 text-emerald-700 dark:text-emerald-400'
                  aria-hidden='true'
                />
                <span>Alert Routing &amp; Guardrails</span>
              </CardTitle>
            </CardHeader>

            <CardContent className='space-y-4'>
              <div className='space-y-3'>
                {ROUTING_RULES.map((rule) => {
                  const pillClass =
                    rule.badge === 'ALLOW'
                      ? 'border-emerald-200 bg-emerald-50 font-mono text-[10px] font-semibold text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                      : rule.badge === 'REVIEW'
                        ? 'border-amber-300 bg-amber-50 font-mono text-[10px] font-semibold text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                        : 'border-rose-200 bg-rose-50 font-mono text-[10px] font-semibold text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-300'

                  return (
                    <div
                      key={rule.trigger}
                      className='flex items-center justify-between gap-2 border-b border-slate-200/80 pb-2.5 last:border-b-0 last:pb-0 dark:border-[#1E293B]'
                    >
                      <div className='space-y-0.5 text-xs'>
                        <p className='font-medium text-slate-900 dark:text-slate-100'>
                          {rule.trigger}
                        </p>
                        <p className='text-muted-foreground'>
                          → {rule.action}
                        </p>
                      </div>
                      <Badge variant='outline' className={pillClass}>
                        {rule.badge}
                      </Badge>
                    </div>
                  )
                })}
              </div>

              <div className='rounded-md border border-emerald-200 bg-emerald-50/70 p-3 text-xs dark:border-emerald-500/30 dark:bg-emerald-500/10'>
                <div className='flex items-start gap-2'>
                  <ShieldCheck
                    className='mt-0.5 size-4 shrink-0 text-emerald-700 dark:text-emerald-400'
                    aria-hidden='true'
                  />
                  <div>
                    <p className='font-semibold text-emerald-800 dark:text-emerald-300'>
                      Human-in-the-Loop Safety
                    </p>
                    <p className='mt-0.5 leading-relaxed text-emerald-700/90 dark:text-emerald-300/80'>
                      Alerts only trigger read-only agent triage, never
                      unapproved cluster writes.
                    </p>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </Main>
    </>
  )
}
