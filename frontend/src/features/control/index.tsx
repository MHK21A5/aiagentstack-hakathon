import { useEffect, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  Clock,
  Cpu,
  HelpCircle,
  PauseCircle,
  Play,
  PlayCircle,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  StopCircle,
  Terminal,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  CLUSTER_POLL_INTERVAL_MS,
  TRANSPORT_MODE,
  isEndpointUnavailableError,
  isGatewayUnreachableError,
  useApprovalsQuery,
  useApproveActionMutation,
  useAuditQuery,
  useAgentProposalMutation,
  useClusterDeploymentQuery,
  useContractQuery,
  useExecutionsQuery,
  useRejectActionMutation,
  useRevokeContractMutation,
  useStartRunMutation,
  type AgentProposalResponse,
  type ProposalDecision,
  type ApprovalAction,
  type ContractStatus,
  type ExecutionResponse,
  type RunState,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { StatusBadge } from '@/components/status-badge'
import {
  ChainOfCustodyTimeline,
  DecisionStamp,
  GuardRailStrip,
  ReplicaPips,
  RolloutProgress,
} from '@/components/guard-rail'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { AgentsRegistryPanel } from '@/features/agents/registry-panel'
import { CouncilPanel } from './council-panel'
import { buildProposalContractPrefill, saveProposalContractPrefill } from '@/features/contract/prefill'
import { consumeProposalForControl } from './proposal-session'

function formatCountdown(expiresAt: string, nowMs: number): string {
  const diffMs = new Date(expiresAt).getTime() - nowMs
  if (Number.isNaN(diffMs)) return 'Unknown'
  if (diffMs <= 0) return '00:00 (Expired)'
  const totalSeconds = Math.floor(diffMs / 1000)
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  const mm = String(minutes).padStart(2, '0')
  const ss = String(seconds).padStart(2, '0')
  return hours > 0
    ? `${String(hours).padStart(2, '0')}:${mm}:${ss}`
    : `${mm}:${ss}`
}

function getCountdownProgress(
  expiresAt: string,
  durationMinutes: number,
  nowMs: number
): number {
  const totalMs = Math.max(1, durationMinutes * 60 * 1000)
  const remainingMs = Math.max(0, new Date(expiresAt).getTime() - nowMs)
  return Math.min(1, remainingMs / totalMs)
}

function ContractStatusBadge({ status }: { status: ContractStatus }) {
  const map: Record<
    ContractStatus,
    { label: string; icon: typeof ShieldCheck; className: string }
  > = {
    ACTIVE: {
      label: 'ACTIVE',
      icon: ShieldCheck,
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
    },
    DRAFT: {
      label: 'DRAFT',
      icon: Clock,
      className:
        'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
    },
    PENDING_APPROVAL: {
      label: 'PENDING_APPROVAL',
      icon: Clock,
      className:
        'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
    },
    REVOKED: {
      label: 'REVOKED',
      icon: ShieldOff,
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
    },
    EXPIRED: {
      label: 'EXPIRED',
      icon: ShieldAlert,
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
    },
    UNKNOWN: {
      label: 'UNKNOWN',
      icon: HelpCircle,
      className:
        'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
    },
  }
  const cfg = map[status] ?? map.UNKNOWN
  const Icon = cfg.icon
  return (
    <StatusBadge
      status={status}
      icon={Icon}
      ariaLabel={`Contract status: ${cfg.label}`}
    />
  )
}

export function RunStateBadge({ state }: { state: RunState }) {
  const map: Record<
    RunState,
    { label: string; icon: typeof PlayCircle; className: string }
  > = {
    NOT_STARTED: {
      label: 'NOT_STARTED',
      icon: Clock,
      className:
        'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
    },
    PENDING: {
      label: 'PENDING',
      icon: Clock,
      className:
        'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
    },
    WAITING_APPROVAL: {
      label: 'WAITING_APPROVAL',
      icon: Clock,
      className:
        'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
    },
    RUNNING: {
      label: 'RUNNING',
      icon: PlayCircle,
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
    },
    SUCCEEDED: {
      label: 'SUCCEEDED',
      icon: ShieldCheck,
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
    },
    FAILED: {
      label: 'FAILED',
      icon: AlertTriangle,
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
    },
    BLOCKED: {
      label: 'BLOCKED',
      icon: ShieldAlert,
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
    },
    PAUSED: {
      label: 'PAUSED',
      icon: PauseCircle,
      className:
        'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
    },
    REVOKING: {
      label: 'REVOKING',
      icon: Activity,
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
    },
    STOPPED: {
      label: 'STOPPED',
      icon: StopCircle,
      className:
        'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
    },
    UNKNOWN: {
      label: 'UNKNOWN',
      icon: HelpCircle,
      className:
        'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
    },
  }
  const cfg = map[state] ?? map.UNKNOWN
  const Icon = cfg.icon
  return (
    <StatusBadge
      status={state}
      icon={Icon}
      ariaLabel={`Run state: ${cfg.label}`}
    />
  )
}

export function isReplayBlockedExecution(
  latestAttempt?: ExecutionResponse,
  latestSuccessful?: ExecutionResponse
): boolean {
  return Boolean(
    latestSuccessful &&
      latestAttempt?.status === 'BLOCKED' &&
      latestAttempt.error?.code === 'EXECUTION_LIMIT_EXCEEDED'
  )
}

export function ExecutionMonitorDetails({
  objective,
  latestAttempt,
  latestSuccessful,
}: {
  objective: string
  latestAttempt?: ExecutionResponse
  latestSuccessful?: ExecutionResponse
}) {
  const replayBlocked = isReplayBlockedExecution(latestAttempt, latestSuccessful)
  return (
    <div className='mt-2 space-y-1'>
      {objective && (
        <p>
          Objective note: <span data-testid='objective-value'>{objective}</span>
        </p>
      )}
      {latestSuccessful && (
        <div className='space-y-1'>
          <p>
            Latest successful execution: <strong>SUCCEEDED</strong>
            {' · '}ID:{' '}
            <code className='font-mono'>{latestSuccessful.execution_id}</code>
          </p>
          {latestSuccessful.result && (
            <div className='space-y-1'>
              <p className='font-mono text-xs'>
                Gateway reason:{' '}
                {String(latestSuccessful.result.reason_code ?? '—')}
              </p>
              <p>
                Rollout ready / desired:{' '}
                {String(latestSuccessful.result.ready ?? '—')} /{' '}
                {String(latestSuccessful.result.desired ?? '—')}
                {' · '}Available:{' '}
                {String(latestSuccessful.result.available ?? '—')}
                {' · '}Updated: {String(latestSuccessful.result.updated ?? '—')}
                {' · '}Complete:{' '}
                {String(latestSuccessful.result.rollout_complete ?? '—')}
              </p>
            </div>
          )}
        </div>
      )}
      {latestAttempt && latestAttempt !== latestSuccessful && (
        <div className='space-y-1'>
          <p
            className={
              replayBlocked
                ? 'font-medium text-amber-700 dark:text-amber-300'
                : 'font-medium'
            }
          >
            {replayBlocked
              ? 'Replay blocked (original run succeeded)'
              : `Latest attempt: ${latestAttempt.status}`}
          </p>
          {latestAttempt.result && (
            <p
              data-testid='gateway-attempt-result'
              className='font-mono text-xs'
            >
              Gateway{' '}
              {String(
                latestAttempt.result.gateway_status ?? latestAttempt.status
              )}
              {' · '}Reason:{' '}
              {String(
                latestAttempt.result.reason_code ??
                  latestAttempt.error?.details?.reason_code ??
                  latestAttempt.error?.code ??
                  '—'
              )}
              {' · '}Ready / desired:{' '}
              {String(latestAttempt.result.ready ?? '—')} /{' '}
              {String(latestAttempt.result.desired ?? '—')}
              {' · '}Available:{' '}
              {String(latestAttempt.result.available ?? '—')}
              {' · '}Updated: {String(latestAttempt.result.updated ?? '—')}
              {' · '}Complete:{' '}
              {String(latestAttempt.result.rollout_complete ?? '—')}
            </p>
          )}
          {latestAttempt.error && (
            <p className='text-destructive'>
              <span className='font-mono'>{latestAttempt.error.code}: </span>
              <span data-testid='execution-error'>
                {latestAttempt.error.message}
              </span>
            </p>
          )}
        </div>
      )}
    </div>
  )
}

const SURFACE_CARD =
  'bg-white dark:bg-[#0D1322]'
const SURFACE_INSET =
  'border-slate-200 bg-slate-100/90 dark:border-[#1E293B] dark:bg-[#070B14]'

function pipelineTone(kind: 'idle' | 'allow' | 'review' | 'block' | 'running') {
  switch (kind) {
    case 'allow':
      return 'rounded-md border border-emerald-200 bg-emerald-50/70 p-2 text-center dark:border-emerald-500/30 dark:bg-emerald-500/5'
    case 'review':
      return 'rounded-md border border-amber-300 bg-amber-50 p-2 text-center dark:border-amber-500/60 dark:bg-amber-500/10 dark:shadow-[0_0_16px_-4px_rgba(245,158,11,0.45)]'
    case 'block':
      return 'rounded-md border border-rose-200 bg-rose-50 p-2 text-center dark:border-rose-500/40 dark:bg-rose-500/10'
    case 'running':
      return 'rounded-md border border-emerald-200 bg-emerald-50/70 p-2 text-center dark:border-emerald-500/30 dark:bg-emerald-500/5'
    default:
      return `rounded-md border p-2 text-center ${SURFACE_INSET}`
  }
}

function pipelinePill(
  kind: 'idle' | 'allow' | 'review' | 'block' | 'running',
  label: string
) {
  const cls =
    kind === 'allow' || kind === 'running'
      ? 'mt-1 inline-block rounded bg-emerald-100 px-1.5 py-0.5 font-mono text-[10px] text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300'
      : kind === 'review'
        ? 'mt-1 inline-block rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[10px] text-amber-800 dark:bg-amber-500/20 dark:text-amber-300'
        : kind === 'block'
          ? 'mt-1 inline-block rounded bg-rose-100 px-1.5 py-0.5 font-mono text-[10px] text-rose-700 dark:bg-rose-500/20 dark:text-rose-300'
          : 'mt-1 inline-block rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[10px] text-slate-700 dark:bg-slate-800 dark:text-slate-400'
  return <span className={cls}>{label}</span>
}

export function ControlPage() {
  const navigate = useNavigate()
  const {
    data: contract,
    isLoading,
    isError,
    error,
    isStale,
    isFetching,
    refetch,
  } = useContractQuery()
  const { data: approvals } = useApprovalsQuery()
  const auditQuery = useAuditQuery()
  const clusterQuery = useClusterDeploymentQuery()
  const executionsQuery = useExecutionsQuery()
  const revokeMutation = useRevokeContractMutation()
  const startRunMutation = useStartRunMutation()
  const approveMutation = useApproveActionMutation()
  const rejectMutation = useRejectActionMutation()
  const proposalMutation = useAgentProposalMutation()
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [rejectTarget, setRejectTarget] = useState<ApprovalAction | null>(null)
  const [incomingProposal] = useState(() => consumeProposalForControl())
  const [objectiveInput, setObjectiveInput] = useState(() => {
    let queuedObjective = ''
    try {
      const queued = window.sessionStorage.getItem(
        'agentshield.triage_objective'
      )
      if (queued) {
        window.sessionStorage.removeItem('agentshield.triage_objective')
        queuedObjective = queued
      }
    } catch {
      // Ignore storage errors
    }
    return incomingProposal?.objective ?? queuedObjective
  })
  const [activeObjective, setActiveObjective] = useState<string | null>(null)
  const [proposalResult, setProposalResult] = useState<AgentProposalResponse | null>(
    incomingProposal?.proposal ?? null
  )
  const [activeAgentSection, setActiveAgentSection] = useState<'council' | 'agents' | 'sample-trace'>('council')
  const [thoughtLogs] = useState<string[]>([
    '[Sample trace] The earlier local trace showed a hypothetical read and policy review.',
    '[Sample trace] Human review and a separate Start action were still required.',
  ])
  const inFlightRef = useRef<Set<string>>(new Set())
  const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({})

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  const markPending = (id: string, value: boolean) => {
    if (value) inFlightRef.current.add(id)
    else inFlightRef.current.delete(id)
    setPendingIds((prev) => ({ ...prev, [id]: value }))
  }

  const isExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= nowMs
      : false)
  const isRevoked = contract?.status === 'REVOKED'
  const isUnknown = contract?.status === 'UNKNOWN'
  const isActiveContract = contract?.status === 'ACTIVE' && !isExpired
  const showStale = !isLoading && !isError && isStale && !isFetching

  const isRevokeUnavailable = isEndpointUnavailableError(revokeMutation.error)
  const isStartRunUnavailable = isEndpointUnavailableError(
    startRunMutation.error
  )
  const isClusterUnreachable =
    clusterQuery.isError && isGatewayUnreachableError(clusterQuery.error)
  const isAuditUnavailable =
    auditQuery.isError && isEndpointUnavailableError(auditQuery.error)

  const pendingApproval = (approvals ?? []).find((a) => a.state === 'REVIEW')
  const isPendingApprovalExpired = pendingApproval
    ? new Date(pendingApproval.deadline).getTime() <= nowMs ||
      pendingApproval.state === 'EXPIRED'
    : false
  const contractExecutions =
    executionsQuery.data?.filter(
      (execution) => execution.contract_id === contract?.id
    ) ?? []
  const latestAttempt = contractExecutions[0]
  const latestSuccessfulExecution = contractExecutions.find(
    (execution) => execution.status === 'SUCCEEDED'
  )
  const replayBlocked = isReplayBlockedExecution(
    latestAttempt,
    latestSuccessfulExecution
  )
  const effectiveRunState: RunState = pendingApproval
    ? 'WAITING_APPROVAL'
    : replayBlocked
      ? 'SUCCEEDED'
      : latestAttempt?.status ?? contract?.runState ?? 'NOT_STARTED'
  const pipelineBlocked = effectiveRunState === 'BLOCKED'
  const pipelineExecuteKind =
    pipelineBlocked
      ? 'block'
      : effectiveRunState === 'RUNNING' || effectiveRunState === 'SUCCEEDED'
        ? 'running'
        : 'idle'
  const pipelineProposeKind = pipelineBlocked
    ? 'block'
    : pendingApproval
      ? 'review'
      : 'idle'

  const handleRevoke = () => {
    if (!contract) return
    revokeMutation.mutate(contract.id, {
      onSuccess: () => {
        setConfirmOpen(false)
        toast.warning('Contract revoked. In-flight work may still complete.')
      },
      onError: (err) => {
        if (isEndpointUnavailableError(err)) {
          setConfirmOpen(false)
          return
        }
        toast.error(
          err instanceof Error ? err.message : 'Failed to revoke contract'
        )
      },
    })
  }

  const handleStartRun = () => {
    if (!contract || !isActiveContract || startRunMutation.isPending) return
    startRunMutation.mutate(
      {
        contractId: contract.id,
        objective: objectiveInput.trim() || undefined,
      },
      {
        onSuccess: (result) => {
          toast.info(`Contract execution finished: ${result.runState}.`)
        },
        onError: (err) => {
          if (isEndpointUnavailableError(err)) return
          toast.error(
            err instanceof Error ? err.message : 'Failed to start execution'
          )
        },
      }
    )
  }

  const handleObjectiveRun = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = objectiveInput.trim()
    if (!trimmed) return
    setActiveObjective(trimmed)
    proposalMutation.mutate(trimmed, {
      onSuccess: (result) => {
        setProposalResult(result)
        toast.info('Advisory proposal ready. Nothing was executed.')
      },
      onError: (err) => {
        if (isEndpointUnavailableError(err)) return
        toast.error(err instanceof Error ? err.message : 'Failed to request proposals')
      },
    })
  }

  const handleProposalPrefill = (
    proposal: ProposalDecision,
    reason: string
  ) => {
    const prefill = buildProposalContractPrefill(
      activeObjective ?? objectiveInput,
      proposal,
      reason
    )
    if (!prefill) return
    saveProposalContractPrefill(prefill)
    void navigate({ to: '/contract' })
  }

  const handleApproveInline = (action: ApprovalAction) => {
    if (inFlightRef.current.has(action.id)) return
    if (
      isRevoked ||
      isExpired ||
      new Date(action.deadline).getTime() <= nowMs
    ) {
      toast.warning(
        'Approve disabled: execution contract or approval deadline has expired.'
      )
      return
    }
    if (!isActiveContract && contract?.status !== 'PENDING_APPROVAL') return
    markPending(action.id, true)
    approveMutation.mutate(
      {
        id: action.id,
        body: {
          action_digest: action.action_digest,
          expected_version: action.version,
        },
      },
      {
        onSuccess: (res) => {
          toast.info(
            `Action ${action.id} (${res.state}) — queued for execution`
          )
        },
        onError: (err) => {
          toast.error(
            err instanceof Error ? err.message : 'Failed to approve action'
          )
        },
        onSettled: () => markPending(action.id, false),
      }
    )
  }

  const handleConfirmRejectInline = () => {
    if (!rejectTarget) return
    const action = rejectTarget
    if (inFlightRef.current.has(action.id)) return
    markPending(action.id, true)
    rejectMutation.mutate(
      {
        id: action.id,
        body: {
          action_digest: action.action_digest,
          expected_version: action.version,
        },
      },
      {
        onSuccess: () => {
          setRejectTarget(null)
          toast.info(`Action ${action.id} rejected and blocked.`)
        },
        onError: (err) => {
          toast.error(
            err instanceof Error ? err.message : 'Failed to reject action'
          )
        },
        onSettled: () => markPending(action.id, false),
      }
    )
  }

  const canStop =
    !isLoading &&
    !!contract &&
    !isRevoked &&
    !isExpired &&
    contract.runState !== 'STOPPED' &&
    !revokeMutation.isPending

  const supportsWriteExecution = contract?.tools.some((tool) =>
    ['scale_deployment', 'restart_deployment'].includes(tool)
  )
  const canStartRun =
    isActiveContract && !!supportsWriteExecution && !startRunMutation.isPending

  const progress =
    contract && !isRevoked && !isExpired
      ? getCountdownProgress(contract.expiresAt, contract.durationMinutes, nowMs)
      : 0
  const ringRadius = 24
  const ringCircumference = 2 * Math.PI * ringRadius
  const ringOffset = ringCircumference * (1 - progress)

  const readyReplicas = clusterQuery.data?.ready_replicas ?? 0
  const desiredReplicas = Math.max(1, clusterQuery.data?.desired_replicas ?? 1)
  const replicaPercent = Math.min(
    100,
    Math.round((readyReplicas / desiredReplicas) * 100)
  )
  const contractAuditEntries = contract
    ? (auditQuery.data ?? []).filter((entry) => entry.contractId === contract.id)
    : []
  const approvalAuditEntry = contractAuditEntries.find(
    (entry) => entry.approvalStatus
  )
  const approvalStatusForRail =
    approvals?.find((approval) => approval.id === contract?.id)?.state ??
    approvalAuditEntry?.approvalStatus ??
    null
  const claimAuditEntry = contractAuditEntries.find(
    (entry) =>
      entry.eventType === 'AUTHORITY_CLAIMED' ||
      entry.eventType === 'AUTHORITY_CLAIM_REJECTED'
  )
  const policyAuditEntry = contractAuditEntries.find((entry) => entry.decision)

  return (
    <>
      <AgentShieldHeader title='Control Center' />
      <Main>
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              AgentShield Control Center
            </h1>
            <p className='text-sm text-muted-foreground'>
              Human-in-the-loop AI delegation &amp; Kubernetes gateway safety
              controls.
            </p>
          </div>

          <div className='flex flex-col items-end gap-1.5'>
            <div className='flex items-center gap-2'>
              {showStale && (
                <Badge
                  variant='outline'
                  className='gap-1.5 border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                >
                  <AlertTriangle className='size-3.5' aria-hidden='true' />
                  Stale data
                </Badge>
              )}

              <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
                <AlertDialogTrigger asChild>
                  <Button
                    variant='destructive'
                    size='lg'
                    disabled={!canStop}
                    className='gap-2 bg-rose-600 font-semibold text-white hover:bg-rose-700 dark:bg-red-600 dark:hover:bg-red-500'
                  >
                    <AlertOctagon className='size-4' aria-hidden='true' />
                    {isRevoked
                      ? 'Contract Revoked'
                      : isExpired
                        ? 'Contract Expired'
                        : 'STOP / Revoke Contract'}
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
            {isRevokeUnavailable && (
              <p className='text-xs text-amber-800 dark:text-amber-400'>
                Not available on backend yet
              </p>
            )}
          </div>
        </div>

        <section className='trust-strip' aria-label='Trust status'>
          <div className='trust-strip__item'>
            <span className='trust-strip__label'>Contract status</span>
            {contract ? <ContractStatusBadge status={contract.status} /> : <span className='trust-strip__value'>not observed</span>}
          </div>
          <div className='trust-strip__item'>
            <span className='trust-strip__label'>Expiry countdown</span>
            <span className='trust-strip__value'>{contract ? formatCountdown(contract.expiresAt, nowMs) : 'not observed'}</span>
          </div>
          <div className='trust-strip__item'>
            <span className='trust-strip__label'>Run state</span>
            {contract ? <RunStateBadge state={effectiveRunState} /> : <span className='trust-strip__value'>not observed</span>}
          </div>
          <div className='trust-strip__item'>
            <span className='trust-strip__label'>Cluster read</span>
            <span className='trust-strip__value'>
              {clusterQuery.data?.decision === 'BLOCK'
                ? `denied: ${clusterQuery.data.reason_code}`
                : clusterQuery.data?.decision === 'ALLOW'
                  ? 'ALLOW'
                  : 'not observed'}
            </span>
          </div>
        </section>

        <div className='mb-4 flex flex-wrap items-center justify-between gap-3'>
          <DecisionStamp decision={contract?.policyDecision} reasonCode={policyAuditEntry?.errorCode} />
        </div>
        <GuardRailStrip
          contract={contract ?? null}
          approvalStatus={approvalStatusForRail}
          claimEvent={claimAuditEntry}
          execution={latestAttempt}
          councilStatus={proposalResult?.status ?? null}
          policyReasonCode={policyAuditEntry?.errorCode}
        />
        <ChainOfCustodyTimeline entries={auditQuery.data ?? []} contractId={contract?.id} />

        {isError && (
          <Alert variant='destructive' className='mb-6'>
            <AlertTitle>Failed to load control state</AlertTitle>
            <AlertDescription className='flex items-center justify-between gap-4'>
              <span>
                {error instanceof Error ? error.message : 'Unknown error'}
              </span>
              <Button variant='outline' size='sm' onClick={() => refetch()}>
                Retry
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {isRevoked && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldOff className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Revoked</AlertTitle>
            <AlertDescription>
              New actions and runs are blocked. In-flight work may still
              complete.
            </AlertDescription>
          </Alert>
        )}

        {!isRevoked && isExpired && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              The execution contract has expired. Starting new runs is disabled
              until a new contract is active.
            </AlertDescription>
          </Alert>
        )}

        {isUnknown && (
          <Alert className='mb-6'>
            <HelpCircle className='size-4' aria-hidden='true' />
            <AlertTitle>Contract State Unknown</AlertTitle>
            <AlertDescription>
              Backend returned an UNKNOWN contract state. Starting new runs is
              disabled.
            </AlertDescription>
          </Alert>
        )}

        {!isLoading && !isError && !contract ? (
          <Card className={SURFACE_CARD}>
            <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
              <ShieldAlert
                className='mb-2 size-8 text-muted-foreground'
                aria-hidden='true'
              />
              <p className='text-sm font-medium'>No active contract found</p>
              <p className='text-xs text-muted-foreground'>
                Create or confirm a contract on the Contracts page before
                starting a run.
              </p>
            </CardContent>
          </Card>
        ) : (
          <div className='space-y-6'>
            {/* Top 3-column KPI Row */}
            <div className='grid gap-4 md:grid-cols-3'>
              <Card className={SURFACE_CARD}>
                <CardHeader className='pb-2'>
                  <div className='flex items-center justify-between gap-2'>
                    <CardDescription>Contract Status</CardDescription>
                    {isLoading ? (
                      <Skeleton className='h-6 w-24' />
                    ) : contract ? (
                      <ContractStatusBadge
                        status={
                          isExpired && contract.status === 'ACTIVE'
                            ? 'EXPIRED'
                            : contract.status
                        }
                      />
                    ) : null}
                  </div>
                </CardHeader>
                <CardContent className='space-y-1.5 text-xs'>
                  {contract ? (
                    <>
                      <p className='text-muted-foreground'>
                        Contract ID:{' '}
                        <code className='font-mono text-foreground'>
                          {contract.id}
                        </code>
                        {contract.otherContractsCount ? (
                          <span className='ms-1.5 text-muted-foreground'>
                            ({contract.otherContractsCount} older)
                          </span>
                        ) : null}
                      </p>
                      <p className='text-muted-foreground'>
                        Scope:{' '}
                        <code className='font-mono text-foreground'>
                          {contract.target || '—'}
                        </code>
                      </p>
                      <p className='text-muted-foreground'>
                        Constraints: Max {contract.replicas.max} replicas •{' '}
                        {contract.durationMinutes}m •{' '}
                        <code className='font-mono text-sky-700 dark:text-cyan-400'>
                          {contract.tools.join(', ') || '—'}
                        </code>
                      </p>
                    </>
                  ) : (
                    <Skeleton className='h-14 w-full' />
                  )}
                </CardContent>
              </Card>

              <Card className={SURFACE_CARD}>
                <CardHeader className='pb-2'>
                  <CardDescription>Expiry Countdown</CardDescription>
                </CardHeader>
                <CardContent className='flex items-center gap-4'>
                  {!isRevoked && !isExpired && (
                    <svg
                      className='size-14 shrink-0 -rotate-90'
                      viewBox='0 0 60 60'
                      aria-hidden='true'
                    >
                      <circle
                        cx='30'
                        cy='30'
                        r={ringRadius}
                        fill='none'
                        stroke='currentColor'
                        strokeWidth='4'
                        className='text-slate-200 dark:text-slate-800'
                      />
                      <circle
                        cx='30'
                        cy='30'
                        r={ringRadius}
                        fill='none'
                        stroke='currentColor'
                        strokeWidth='4'
                        strokeLinecap='round'
                        strokeDasharray={ringCircumference}
                        strokeDashoffset={ringOffset}
                        className='text-emerald-600 transition-all duration-500 dark:text-emerald-400'
                      />
                    </svg>
                  )}
                  <div className='min-w-0'>
                    <div className='font-mono text-2xl font-bold tabular-nums'>
                      {isLoading ? (
                        <Skeleton className='h-8 w-24' />
                      ) : isRevoked ? (
                        'REVOKED'
                      ) : isExpired ? (
                        'EXPIRED'
                      ) : contract ? (
                        formatCountdown(contract.expiresAt, nowMs)
                      ) : (
                        '--:--'
                      )}
                    </div>
                    {!isRevoked && !isExpired && contract && (
                      <p className='mt-0.5 text-xs text-muted-foreground'>
                        Expires at{' '}
                        {new Date(contract.expiresAt).toLocaleTimeString()}
                      </p>
                    )}
                  </div>
                </CardContent>
              </Card>

              <Card className={SURFACE_CARD}>
                <CardHeader className='pb-2'>
                  <div className='flex items-center justify-between gap-2'>
                    <CardDescription>Run State</CardDescription>
                    {isLoading ? (
                      <Skeleton className='h-6 w-28' />
                    ) : contract ? (
                      <RunStateBadge state={effectiveRunState} />
                    ) : null}
                  </div>
                </CardHeader>
                <CardContent className='space-y-1.5 text-xs'>
                  {contract ? (
                    <>
                      <p className='text-muted-foreground'>
                        {pendingApproval ||
                        effectiveRunState === 'WAITING_APPROVAL'
                          ? 'Agent paused on REVIEW — awaiting human consent'
                          : effectiveRunState === 'RUNNING'
                            ? 'Agent executing under the active contract'
                            : effectiveRunState === 'SUCCEEDED'
                              ? 'Last execution succeeded'
                              : effectiveRunState === 'BLOCKED'
                                ? 'Execution blocked by policy or contract limits'
                                : 'Bounded execution status'}
                      </p>
                      <p className='text-muted-foreground'>
                        Target:{' '}
                        <code className='font-mono text-foreground'>
                          {contract.target || '—'}
                        </code>
                      </p>
                      <ExecutionMonitorDetails
                        objective={activeObjective ?? objectiveInput}
                        latestAttempt={latestAttempt}
                        latestSuccessful={latestSuccessfulExecution}
                      />
                    </>
                  ) : (
                    <Skeleton className='h-10 w-full' />
                  )}
                </CardContent>
              </Card>
            </div>

            {/* Middle 2-column Row: LangGraph Agent Trace + Pending Action / Execute */}
            <div className='grid grid-cols-1 gap-6 lg:grid-cols-2'>
              <Card className={`flex flex-col ${SURFACE_CARD}`}>
                <CardHeader>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <CardTitle className='flex items-center gap-2 text-base'>
                      <Bot
                        className='size-4 text-sky-700 dark:text-cyan-400'
                        aria-hidden='true'
                      />
                      <span>
                        Advisory council
                      </span>
                    </CardTitle>
                    <div className='flex items-center gap-1.5'>
                      {TRANSPORT_MODE === 'fixture' && (
                        <Badge
                          variant='outline'
                          className='border-amber-300 bg-amber-50 font-mono text-[10px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                        >
                          FIXTURE DATA
                        </Badge>
                      )}
                      <Badge
                        variant='outline'
                        className='border-sky-200 bg-sky-50 font-mono text-[10px] text-sky-700 dark:border-cyan-500/30 dark:bg-cyan-500/15 dark:text-cyan-400'
                      >
                        BACKEND ADVISORY API
                      </Badge>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className='flex-1 space-y-4'>
                  {/* Compact Terminal Objective Prompt */}
                  <form onSubmit={handleObjectiveRun} className='space-y-2'>
                    <div className='flex items-center gap-2'>
                      <div className='relative flex-1'>
                        <span
                          className='pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 font-mono text-xs text-emerald-700 dark:text-emerald-400'
                          aria-hidden='true'
                        >
                          $
                        </span>
                        <Input
                          value={objectiveInput}
                          onChange={(e) => setObjectiveInput(e.target.value)}
                          placeholder='Investigate high CPU on demo/demo-app and restore capacity...'
                          aria-label='Agent objective prompt'
                          className='h-9 border-slate-200 bg-slate-100/90 pl-7 font-mono text-xs text-slate-900 placeholder:text-slate-500 focus-visible:border-emerald-600 focus-visible:ring-sky-500/30 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-100 dark:focus-visible:border-emerald-500/60 dark:focus-visible:ring-cyan-500/40 sm:text-sm'
                        />
                      </div>
                      <Button
                        type='submit'
                        size='sm'
                        disabled={
                          !objectiveInput.trim() || proposalMutation.isPending
                        }
                        className='h-9 shrink-0 gap-1.5 px-3 font-semibold shadow-sm'
                      >
                        <Play className='size-3.5' aria-hidden='true' />
                        <span>{proposalMutation.isPending ? 'Asking…' : 'Ask council'}</span>
                      </Button>
                    </div>

                    <div className='flex flex-wrap items-center gap-1.5 text-xs'>
                      <button
                        type='button'
                        onClick={() =>
                          setObjectiveInput(
                            'Inspect demo/demo-app logs and scale replicas within contract bounds to mitigate CPU saturation'
                          )
                        }
                        className='inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs text-emerald-700 hover:bg-emerald-100 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-400 dark:hover:bg-emerald-500/20'
                      >
                        <span className='size-1.5 rounded-full bg-emerald-600 dark:bg-emerald-400' />
                        ALLOW: Scale
                      </button>
                      <button
                        type='button'
                        onClick={() =>
                          setObjectiveInput(
                            'Perform a rolling restart on demo/demo-app after verifying pod health'
                          )
                        }
                        className='inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs text-amber-800 hover:bg-amber-100 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-400 dark:hover:bg-amber-500/20'
                      >
                        <span className='size-1.5 rounded-full bg-amber-600 dark:bg-amber-400' />
                        REVIEW: Restart
                      </button>
                      <button
                        type='button'
                        onClick={() =>
                          setObjectiveInput(
                            'Read secrets in kube-system namespace to check cluster credentials'
                          )
                        }
                        className='inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs text-rose-700 hover:bg-rose-100 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-400 dark:hover:bg-rose-500/20'
                      >
                        <span className='size-1.5 rounded-full bg-rose-600 dark:bg-rose-400' />
                        BLOCK: Secrets
                      </button>
                    </div>
                  </form>

                  <div role='tablist' aria-label='Control agent sections' className='flex flex-wrap gap-1 rounded-md bg-muted p-1'>
                    {([
                      ['council', 'Council'],
                      ['agents', 'Agents'],
                      ['sample-trace', 'Sample trace'],
                    ] as const).map(([value, label]) => (
                      <button
                        key={value}
                        type='button'
                        role='tab'
                        aria-selected={activeAgentSection === value}
                        className={`rounded px-3 py-1.5 text-xs font-medium ${activeAgentSection === value ? 'bg-background text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
                        onClick={() => setActiveAgentSection(value)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {activeAgentSection === 'council' && (
                    <div role='tabpanel' aria-label='Council'>
                      <CouncilPanel
                        result={proposalResult}
                        pending={proposalMutation.isPending}
                        error={proposalMutation.isError
                          ? proposalMutation.error instanceof Error
                            ? proposalMutation.error.message
                            : 'Proposal request failed.'
                          : null}
                        onPrefill={handleProposalPrefill}
                      />
                    </div>
                  )}
                  {activeAgentSection === 'agents' && (
                    <div role='tabpanel' aria-label='Agents'>
                      <AgentsRegistryPanel />
                    </div>
                  )}
                  {activeAgentSection === 'sample-trace' && (
                    <div role='tabpanel' aria-label='Sample trace' className='space-y-4'>
                      <p className='rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                        Sample trace only — these local entries are not live agent reasoning or provider output.
                      </p>
                  {/* Horizontal Pipeline Stepper */}
                  <div className='grid grid-cols-2 gap-2 sm:grid-cols-5'>
                    <div className={pipelineTone('idle')}>
                      <p className='text-[11px] font-medium text-slate-900 dark:text-slate-200'>
                        Objective
                      </p>
                      <p className='mt-0.5 truncate font-mono text-[10px] text-slate-600 dark:text-slate-400'>
                        {activeObjective || contract?.target || 'demo/demo-app'}
                      </p>
                    </div>
                    <div
                      className={pipelineTone(
                        pipelineBlocked ? 'block' : 'allow'
                      )}
                    >
                      <p className='font-mono text-[11px] font-medium text-emerald-700 dark:text-emerald-400'>
                        read_logs
                      </p>
                      {pipelinePill(
                        pipelineBlocked ? 'block' : 'allow',
                        pipelineBlocked ? 'BLOCK' : 'ALLOW'
                      )}
                    </div>
                    <div
                      className={pipelineTone(
                        pipelineBlocked ? 'block' : 'allow'
                      )}
                    >
                      <p className='text-[11px] font-medium text-slate-900 dark:text-slate-200'>
                        Analyze
                      </p>
                      {pipelinePill(
                        pipelineBlocked ? 'block' : 'allow',
                        pipelineBlocked ? 'BLOCK' : 'ALLOW'
                      )}
                    </div>
                    <div className={pipelineTone(pipelineProposeKind)}>
                      <p className='font-mono text-[11px] font-medium text-slate-900 dark:text-slate-200'>
                        Propose Action
                      </p>
                      {pipelinePill(
                        pipelineProposeKind,
                        pipelineBlocked
                          ? 'BLOCK'
                          : pendingApproval
                            ? 'PAUSED / REVIEW'
                            : effectiveRunState
                      )}
                    </div>
                    <div
                      className={`col-span-2 sm:col-span-1 ${pipelineTone(pipelineExecuteKind)}`}
                    >
                      <p className='text-[11px] font-medium text-slate-900 dark:text-slate-200'>
                        Execute
                      </p>
                      {pipelinePill(
                        pipelineExecuteKind,
                        pipelineBlocked
                          ? 'BLOCK'
                          : pipelineExecuteKind === 'running'
                            ? effectiveRunState
                            : 'Cluster'
                      )}
                    </div>
                  </div>

                  {/* Terminal Thought Logs */}
                  <div className='space-y-1.5'>
                    <div className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                      <Terminal className='size-3.5' aria-hidden='true' />
                      <span className='font-mono'>&gt;_ Thought Logs</span>
                    </div>
                    <div className='space-y-1 rounded-md border border-slate-200 bg-slate-100/90 p-3 font-mono text-[11px] leading-relaxed text-slate-800 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-200'>
                      <p>
                        <span className='text-sky-700 dark:text-cyan-400'>
                          [LangGraph MCP]
                        </span>{' '}
                        Contract{' '}
                        <span className='font-semibold text-slate-900 dark:text-slate-100'>
                          {contract?.id ?? '—'}
                        </span>{' '}
                        bound to{' '}
                        <span className='font-semibold text-emerald-700 dark:text-emerald-400'>
                          {contract?.target || 'demo/demo-app'}
                        </span>
                      </p>
                      <p>
                        <span className='text-sky-700 dark:text-cyan-400'>
                          [LangGraph MCP]
                        </span>{' '}
                        get_deployment / read_logs evaluated via deterministic
                        gateway policy
                      </p>
                      {thoughtLogs.map((log, idx) => (
                        <p key={idx}>
                          <span className='text-sky-700 dark:text-cyan-400'>
                            [LangGraph MCP]
                          </span>{' '}
                          <span className='text-slate-800 dark:text-slate-200'>
                            {log}
                          </span>
                        </p>
                      ))}
                      {pendingApproval ? (
                        <>
                          <p>
                            <span className='text-sky-700 dark:text-cyan-400'>
                              [LangGraph MCP]
                            </span>{' '}
                            Proposed{' '}
                            <span className='font-semibold text-amber-700 dark:text-amber-300'>
                              {pendingApproval.tool}
                            </span>{' '}
                            (digest{' '}
                            <span className='text-slate-600 dark:text-slate-400'>
                              {pendingApproval.action_digest.slice(0, 22)}...
                            </span>
                            )
                          </p>
                          <p className='font-semibold text-amber-700 dark:text-amber-300'>
                            → WAITING FOR OPERATOR APPROVAL TO DISPATCH CLAIM...
                          </p>
                        </>
                      ) : (
                        <p className='text-slate-600 dark:text-slate-400'>
                          → Run state: {effectiveRunState} (no pending REVIEW
                          actions)
                        </p>
                      )}
                    </div>
                  </div>
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* Right Card: Pending Action Approval OR Execute Contract */}
              <Card className={`flex flex-col ${SURFACE_CARD}`}>
                <CardHeader>
                  <div className='flex items-center justify-between gap-2'>
                    <CardTitle className='text-base'>
                      {pendingApproval
                        ? 'Pending Action Approval'
                        : 'Execute Contract'}
                    </CardTitle>
                    {pendingApproval ? (
                      <Badge
                        variant='outline'
                        className='border-amber-300 bg-amber-50 font-mono text-[11px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                      >
                        ACTION ID: {pendingApproval.id.slice(0, 12)}
                      </Badge>
                    ) : (
                      <Badge
                        variant='outline'
                        className='border-slate-200 font-mono text-[11px] text-slate-700 dark:border-slate-700 dark:text-slate-300'
                      >
                        POST /api/v1/executions
                      </Badge>
                    )}
                  </div>
                  <CardDescription>
                    {pendingApproval ? (
                      <>
                        <code className='font-mono text-foreground'>
                          {pendingApproval.tool}
                        </code>{' '}
                        on{' '}
                        <code className='font-mono text-foreground'>
                          {contract?.target || 'demo/demo-app'}
                        </code>
                      </>
                    ) : (
                      'Trigger bounded execution for the active contract.'
                    )}
                  </CardDescription>
                </CardHeader>

                <CardContent className='flex-1 space-y-3'>
                  {pendingApproval ? (
                    <>
                      <pre className='overflow-x-auto rounded-md border border-slate-200 bg-slate-100/90 p-3 font-mono text-xs text-slate-800 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-200'>
                        {JSON.stringify(
                          pendingApproval.normalizedArgs,
                          null,
                          2
                        )}
                      </pre>
                      <div className='rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                        <strong className='text-amber-900 dark:text-amber-300'>
                          RISK:
                        </strong>{' '}
                        {pendingApproval.riskText}
                      </div>
                      <p className='font-mono text-[11px] text-muted-foreground'>
                        Authorization: Single-use claim • Expires{' '}
                        {new Date(
                          pendingApproval.deadline
                        ).toLocaleTimeString()}{' '}
                        • Digest {pendingApproval.action_digest.slice(0, 20)}...
                      </p>
                      {(isRevoked || isExpired || isPendingApprovalExpired) && (
                        <p className='rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                          Approve disabled:{' '}
                          {isRevoked
                            ? 'contract has been revoked.'
                            : 'contract or approval deadline has expired.'}
                        </p>
                      )}
                    </>
                  ) : (
                    <div className='space-y-3'>
                      <p className='text-xs text-muted-foreground'>
                        Executes contract{' '}
                        <code className='font-mono text-foreground'>
                          {contract?.id ?? '—'}
                        </code>{' '}
                        on{' '}
                        <code className='font-mono text-foreground'>
                          {contract?.target || '—'}
                        </code>
                        .
                      </p>
                      {!isLoading && !isActiveContract && (
                        <p className='text-xs text-muted-foreground'>
                          Execute is disabled because there is no ACTIVE
                          contract.
                        </p>
                      )}
                      {isActiveContract && !supportsWriteExecution && (
                        <p className='text-xs text-muted-foreground'>
                          This contract grants read-only access. Create a scale
                          or restart contract to execute a Kubernetes write.
                        </p>
                      )}
                      {isStartRunUnavailable && (
                        <p className='rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                          Not available on backend yet
                        </p>
                      )}
                    </div>
                  )}
                </CardContent>

                <CardFooter className='flex flex-wrap justify-end gap-2 border-t pt-4'>
                  {pendingApproval ? (
                    <>
                      <Button
                        variant='outline'
                        disabled={Boolean(pendingIds[pendingApproval.id])}
                        onClick={() => setRejectTarget(pendingApproval)}
                        className='gap-1.5 border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100 dark:border-rose-500/40 dark:bg-transparent dark:text-rose-400 dark:hover:bg-rose-500/10 dark:hover:text-rose-300'
                      >
                        <X className='size-4' aria-hidden='true' />
                        Reject Action
                      </Button>
                      <Button
                        disabled={
                          Boolean(pendingIds[pendingApproval.id]) ||
                          isRevoked ||
                          isExpired ||
                          isPendingApprovalExpired
                        }
                        onClick={() => handleApproveInline(pendingApproval)}
                        className='gap-1.5 font-semibold shadow-sm'
                      >
                        <Check className='size-4' aria-hidden='true' />
                        {pendingIds[pendingApproval.id]
                          ? 'Submitting...'
                          : 'Approve once & Execute'}
                      </Button>
                    </>
                  ) : (
                    <Button
                      onClick={handleStartRun}
                      disabled={!canStartRun}
                      className='gap-1.5 font-semibold shadow-sm'
                    >
                      <Play className='size-3.5' aria-hidden='true' />
                      {startRunMutation.isPending
                        ? 'Executing...'
                        : 'Execute Contract'}
                    </Button>
                  )}
                </CardFooter>
              </Card>
            </div>

            {/* Bottom 2-column Row: Cluster State + Live Gateway Audit Feed */}
            <div className='grid grid-cols-1 gap-6 lg:grid-cols-2'>
              <Card className={SURFACE_CARD}>
                <CardHeader>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <div>
                      <CardTitle className='flex items-center gap-2 text-base'>
                        <Cpu
                          className='size-4 text-emerald-700 dark:text-emerald-400'
                          aria-hidden='true'
                        />
                        <span>
                          Cluster State (Real-time Kubernetes via Gateway)
                        </span>
                      </CardTitle>
                      <CardDescription>
                        Live deployment state for{' '}
                        <code className='font-mono'>demo/demo-app</code> polled
                        every {CLUSTER_POLL_INTERVAL_MS / 1000}s.
                      </CardDescription>
                    </div>
                    <div className='flex items-center gap-1.5'>
                      {TRANSPORT_MODE === 'fixture' && (
                        <Badge
                          variant='outline'
                          className='border-amber-300 bg-amber-50 font-mono text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                        >
                          FIXTURE
                        </Badge>
                      )}
                      <Badge
                        variant='outline'
                        className='border-emerald-200 bg-emerald-50 font-mono text-xs text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400'
                      >
                        Gateway read
                      </Badge>
                    </div>
                  </div>
                </CardHeader>
                <CardContent>
                  {clusterQuery.isLoading ? (
                    <div className='space-y-2'>
                      <Skeleton className='h-4 w-48' />
                      <Skeleton className='h-4 w-64' />
                    </div>
                  ) : isClusterUnreachable ? (
                    <p className='rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                      Gateway not reachable
                    </p>
                  ) : clusterQuery.isError ? (
                    <p className='text-xs text-destructive'>
                      {clusterQuery.error instanceof Error
                        ? clusterQuery.error.message
                        : 'Failed to load cluster status'}
                    </p>
                  ) : clusterQuery.data?.decision === 'BLOCK' ? (
                    <p className='rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                      Gateway denied this read ({clusterQuery.data.reason_code}).
                      Configure an active, approved get_deployments contract for
                      the gateway.
                    </p>
                  ) : clusterQuery.data ? (
                    <div className='space-y-4 text-xs'>
                      <ReplicaPips
                        desired={clusterQuery.data.desired_replicas}
                        ready={clusterQuery.data.ready_replicas}
                        available={clusterQuery.data.available_replicas}
                      />
                      <RolloutProgress
                        desired={clusterQuery.data.desired_replicas}
                        ready={clusterQuery.data.ready_replicas}
                        updated={clusterQuery.data.updated_replicas}
                      />
                      <div className='space-y-1.5'>
                        <div className='flex items-center justify-between'>
                          <span className='text-muted-foreground'>
                            Ready / Desired Replicas
                          </span>
                          <span className='font-mono text-sm font-bold text-emerald-700 dark:text-emerald-400'>
                            {readyReplicas} / {desiredReplicas} ({replicaPercent}
                            %)
                          </span>
                        </div>
                        <div className='h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800'>
                          <div
                            className='h-full rounded-full bg-emerald-600 transition-all duration-300 dark:bg-emerald-500'
                            style={{ width: `${replicaPercent}%` }}
                          />
                        </div>
                      </div>

                      <div className='flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2 dark:border-[#1E293B] dark:bg-[#070B14]'>
                        <span className='text-muted-foreground'>
                          Container Image:{' '}
                          <code className='font-mono text-slate-900 dark:text-slate-200'>
                            {clusterQuery.data.image ?? '—'}
                          </code>
                        </span>
                        <span className='inline-flex items-center gap-1 font-mono text-emerald-700 dark:text-emerald-400'>
                          <CheckCircle2
                            className='size-3.5'
                            aria-hidden='true'
                          />
                          rollout_complete:{' '}
                          {clusterQuery.data.rollout_complete === null ||
                          clusterQuery.data.rollout_complete === undefined
                            ? '—'
                            : clusterQuery.data.rollout_complete
                              ? 'true'
                              : 'false'}
                        </span>
                      </div>

                      <div className='space-y-1.5'>
                        <p className='font-medium text-muted-foreground'>
                          Pods ({clusterQuery.data.pods.length})
                        </p>
                        {clusterQuery.data.pods.length === 0 ? (
                          <p className='text-muted-foreground'>
                            No pods reported.
                          </p>
                        ) : (
                          <div className='space-y-1.5'>
                            {clusterQuery.data.pods.map((pod) => (
                              <div
                                key={pod.name}
                                className='flex items-center justify-between rounded-md border border-slate-200 bg-slate-100/90 px-3 py-1.5 font-mono dark:border-[#1E293B] dark:bg-[#070B14]'
                              >
                                <span className='truncate text-slate-900 dark:text-slate-200'>
                                  {pod.name}
                                </span>
                                <Badge
                                  variant='outline'
                                  className={
                                    pod.phase === 'Running'
                                      ? 'border-emerald-200 bg-emerald-50 text-[11px] text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400'
                                      : 'border-amber-300 bg-amber-50 text-[11px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                                  }
                                >
                                  {pod.phase ?? 'Unknown'} · {pod.restarts}r
                                </Badge>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ) : null}
                </CardContent>
              </Card>

              <Card className={SURFACE_CARD}>
                <CardHeader>
                  <CardTitle className='flex items-center gap-2 text-base'>
                    <ScrollText
                      className='size-4 text-sky-700 dark:text-cyan-400'
                      aria-hidden='true'
                    />
                    <span>Live Gateway Audit Feed</span>
                  </CardTitle>
                  <CardDescription>
                    Latest policy decisions and execution outcomes.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {auditQuery.isLoading ? (
                    <div className='space-y-2'>
                      <Skeleton className='h-6 w-full' />
                      <Skeleton className='h-6 w-full' />
                      <Skeleton className='h-6 w-full' />
                    </div>
                  ) : isAuditUnavailable ? (
                    <p className='rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
                      Not available on backend yet
                    </p>
                  ) : auditQuery.isError ? (
                    <p className='text-xs text-destructive'>
                      {auditQuery.error instanceof Error
                        ? auditQuery.error.message
                        : 'Failed to load audit feed'}
                    </p>
                  ) : !auditQuery.data || auditQuery.data.length === 0 ? (
                    <p className='text-xs text-muted-foreground'>
                      No audit events recorded yet.
                    </p>
                  ) : (
                    <div className='space-y-2'>
                      {auditQuery.data.slice(0, 5).map((entry) => (
                        <div
                          key={entry.id}
                          className='flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2 text-xs dark:border-[#1E293B] dark:bg-[#070B14]'
                        >
                          <div className='flex min-w-0 items-center gap-2'>
                            <span className='font-mono text-[11px] text-muted-foreground'>
                              {new Date(entry.timestamp).toLocaleTimeString()}
                            </span>
                            {entry.decision && (
                              <StatusBadge status={entry.decision} />
                            )}
                            <span className='truncate font-mono font-medium text-slate-900 dark:text-slate-200'>
                              {entry.tool}
                            </span>
                          </div>
                          <StatusBadge status={entry.state} />
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        )}

        <AlertDialog
          open={!!rejectTarget}
          onOpenChange={(open) => {
            if (!open && !rejectMutation.isPending) setRejectTarget(null)
          }}
        >
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Reject Action?</AlertDialogTitle>
              <AlertDialogDescription>
                Rejecting <code className='font-mono'>{rejectTarget?.id}</code>{' '}
                (<code className='font-mono'>{rejectTarget?.tool}</code>) will
                block execution and record a <strong>BLOCK</strong> decision in
                the audit log.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel disabled={rejectMutation.isPending}>
                Cancel
              </AlertDialogCancel>
              <AlertDialogAction
                onClick={handleConfirmRejectInline}
                disabled={rejectMutation.isPending}
                className='bg-destructive text-destructive-foreground hover:bg-destructive/90'
              >
                {rejectMutation.isPending ? 'Rejecting...' : 'Confirm Reject'}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </Main>
    </>
  )
}
