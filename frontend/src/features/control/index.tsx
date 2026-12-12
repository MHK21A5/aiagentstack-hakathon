import { useEffect, useState } from 'react'
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  Clock,
  HelpCircle,
  PauseCircle,
  Play,
  PlayCircle,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  StopCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  TRANSPORT_MODE,
  isEndpointUnavailableError,
  isGatewayUnreachableError,
  useClusterDeploymentQuery,
  useContractQuery,
  useExecutionsQuery,
  useRevokeContractMutation,
  useStartRunMutation,
  type ContractStatus,
  type ExecutionResponse,
  type RunState,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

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
  return hours > 0 ? `${String(hours).padStart(2, '0')}:${mm}:${ss}` : `${mm}:${ss}`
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
        'border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
    },
    DRAFT: {
      label: 'DRAFT',
      icon: Clock,
      className:
        'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
    },
    PENDING_APPROVAL: {
      label: 'PENDING_APPROVAL',
      icon: Clock,
      className:
        'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300',
    },
    REVOKED: {
      label: 'REVOKED',
      icon: ShieldOff,
      className:
        'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
    },
    EXPIRED: {
      label: 'EXPIRED',
      icon: ShieldAlert,
      className:
        'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
    },
    UNKNOWN: {
      label: 'UNKNOWN',
      icon: HelpCircle,
      className:
        'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
    },
  }
  const cfg = map[status] ?? map.UNKNOWN
  const Icon = cfg.icon
  return (
    <Badge
      variant='outline'
      className={`gap-1.5 font-mono text-xs font-medium ${cfg.className}`}
      aria-label={`Contract status: ${cfg.label}`}
    >
      <Icon className='size-3.5' aria-hidden='true' />
      <span>{cfg.label}</span>
    </Badge>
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
        'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
    },
    PENDING: {
      label: 'PENDING',
      icon: Clock,
      className:
        'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300',
    },
    WAITING_APPROVAL: {
      label: 'WAITING_APPROVAL',
      icon: Clock,
      className:
        'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300',
    },
    RUNNING: {
      label: 'RUNNING',
      icon: PlayCircle,
      className:
        'border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
    },
    SUCCEEDED: {
      label: 'SUCCEEDED',
      icon: ShieldCheck,
      className:
        'border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
    },
    FAILED: {
      label: 'FAILED',
      icon: AlertTriangle,
      className:
        'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
    },
    BLOCKED: {
      label: 'BLOCKED',
      icon: ShieldAlert,
      className:
        'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
    },
    PAUSED: {
      label: 'PAUSED',
      icon: PauseCircle,
      className:
        'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300',
    },
    REVOKING: {
      label: 'REVOKING',
      icon: Activity,
      className:
        'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
    },
    STOPPED: {
      label: 'STOPPED',
      icon: StopCircle,
      className:
        'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
    },
    UNKNOWN: {
      label: 'UNKNOWN',
      icon: HelpCircle,
      className:
        'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
    },
  }
  const cfg = map[state] ?? map.UNKNOWN
  const Icon = cfg.icon
  return (
    <Badge
      variant='outline'
      className={`gap-1.5 font-mono text-xs font-medium ${cfg.className}`}
      aria-label={`Run state: ${cfg.label}`}
    >
      <Icon className='size-3.5' aria-hidden='true' />
      <span>{cfg.label}</span>
    </Badge>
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
      {objective && <p>Objective note: <span data-testid='objective-value'>{objective}</span></p>}
      {latestSuccessful && (
        <div className='space-y-1'>
          <p>
            Latest successful execution: <strong>SUCCEEDED</strong>
            {' · '}ID: <code className='font-mono'>{latestSuccessful.execution_id}</code>
          </p>
          {latestSuccessful.result && (
            <div className='space-y-1'>
              <p className='font-mono text-xs'>
                Gateway reason: {String(latestSuccessful.result.reason_code ?? '—')}
              </p>
              <p>
                Rollout ready / desired: {String(latestSuccessful.result.ready ?? '—')} / {String(latestSuccessful.result.desired ?? '—')}
                {' · '}Available: {String(latestSuccessful.result.available ?? '—')}
                {' · '}Updated: {String(latestSuccessful.result.updated ?? '—')}
                {' · '}Complete: {String(latestSuccessful.result.rollout_complete ?? '—')}
              </p>
            </div>
          )}
        </div>
      )}
      {latestAttempt && latestAttempt !== latestSuccessful && (
        <div className='space-y-1'>
          <p className={replayBlocked ? 'font-medium text-amber-700 dark:text-amber-300' : 'font-medium'}>
            {replayBlocked
              ? 'Replay blocked (original run succeeded)'
              : `Latest attempt: ${latestAttempt.status}`}
          </p>
          {latestAttempt.result && (
            <p data-testid='gateway-attempt-result' className='font-mono text-xs'>
              Gateway {String(latestAttempt.result.gateway_status ?? latestAttempt.status)}
              {' · '}Reason: {String(latestAttempt.result.reason_code ?? latestAttempt.error?.details?.reason_code ?? latestAttempt.error?.code ?? '—')}
              {' · '}Ready / desired: {String(latestAttempt.result.ready ?? '—')} / {String(latestAttempt.result.desired ?? '—')}
              {' · '}Available: {String(latestAttempt.result.available ?? '—')}
              {' · '}Updated: {String(latestAttempt.result.updated ?? '—')}
              {' · '}Complete: {String(latestAttempt.result.rollout_complete ?? '—')}
            </p>
          )}
          {latestAttempt.error && (
            <p className='text-destructive'>
              <span className='font-mono'>{latestAttempt.error.code}: </span>
              <span data-testid='execution-error'>{latestAttempt.error.message}</span>
            </p>
          )}
        </div>
      )}
    </div>
  )
}

export function ControlPage() {
  const {
    data: contract,
    isLoading,
    isError,
    error,
    isStale,
    isFetching,
    refetch,
  } = useContractQuery()
  const revokeMutation = useRevokeContractMutation()
  const startRunMutation = useStartRunMutation()
  const clusterQuery = useClusterDeploymentQuery()
  const executionsQuery = useExecutionsQuery()
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [objective, setObjective] = useState('')

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  const isExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= nowMs
      : false)
  const isRevoked = contract?.status === 'REVOKED'
  const isUnknown = contract?.status === 'UNKNOWN'
  const isActiveContract = contract?.status === 'ACTIVE' && !isExpired
  const contractExecutions = executionsQuery.data?.filter(
    (execution) => execution.contract_id === contract?.id
  ) ?? []
  const latestAttempt = contractExecutions[0]
  const latestSuccessfulExecution = contractExecutions.find(
    (execution) => execution.status === 'SUCCEEDED'
  )
  const replayBlocked = isReplayBlockedExecution(latestAttempt, latestSuccessfulExecution)
  const displayedRunState = replayBlocked
    ? 'SUCCEEDED'
    : latestAttempt?.status ?? contract?.runState ?? 'NOT_STARTED'
  const showStale = !isLoading && !isError && isStale && !isFetching

  const isRevokeUnavailable = isEndpointUnavailableError(revokeMutation.error)
  const isStartRunUnavailable = isEndpointUnavailableError(
    startRunMutation.error
  )
  const isClusterUnreachable =
    clusterQuery.isError && isGatewayUnreachableError(clusterQuery.error)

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

  const handleStartRun = (e: React.FormEvent) => {
    e.preventDefault()
    if (!isActiveContract || !contract || startRunMutation.isPending) return
    startRunMutation.mutate({ contractId: contract.id, objective: objective.trim() || undefined }, {
      onSuccess: (result) => {
        setObjective('')
        toast.info(`Contract execution finished: ${result.runState}.`)
      },
      onError: (err) => {
        if (isEndpointUnavailableError(err)) return
        toast.error(
          err instanceof Error ? err.message : 'Failed to start run'
        )
      },
    })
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

  return (
    <>
      <AgentShieldHeader title='Control' />
      <Main>
        <div className='mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              AgentShield Control
            </h1>
            <p className='text-sm text-muted-foreground'>
              Monitor active execution contract, run state, and emergency stop controls.
            </p>
          </div>

          <div className='flex flex-col items-end gap-1.5'>
            <div className='flex items-center gap-2'>
              {showStale && (
                <Badge
                  variant='outline'
                  className='gap-1.5 border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300'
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
                    className='gap-2 font-semibold'
                  >
                    <AlertOctagon className='size-4' aria-hidden='true' />
                    {isRevoked
                      ? 'Contract Revoked'
                      : isExpired
                        ? 'Contract Expired'
                        : 'STOP / Revoke'}
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Revoke Execution Contract?</AlertDialogTitle>
                    <AlertDialogDescription>
                      Stopping the contract will block all new actions immediately.{' '}
                      <strong>In-flight work may still complete.</strong> This action
                      cannot be undone.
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
              <p className='text-xs text-amber-800 dark:text-amber-300'>
                Revoke endpoint is unavailable; refresh and try again.
              </p>
            )}
          </div>
        </div>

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
              New actions and runs are blocked. In-flight work may still complete.
            </AlertDescription>
          </Alert>
        )}

        {!isRevoked && isExpired && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              The execution contract has expired. Starting new runs is disabled until a new contract is active.
            </AlertDescription>
          </Alert>
        )}

        {isUnknown && (
          <Alert className='mb-6'>
            <HelpCircle className='size-4' aria-hidden='true' />
            <AlertTitle>Contract State Unknown</AlertTitle>
            <AlertDescription>
              Backend returned an UNKNOWN contract state. Starting new runs is disabled.
            </AlertDescription>
          </Alert>
        )}

        {!isLoading && !isError && !contract ? (
          <Card>
            <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
              <ShieldAlert
                className='mb-2 size-8 text-muted-foreground'
                aria-hidden='true'
              />
              <p className='text-sm font-medium'>No active contract found</p>
              <p className='text-xs text-muted-foreground'>
                Create or confirm a contract on the Contract page before starting a run.
              </p>
            </CardContent>
          </Card>
        ) : (
          <div className='space-y-6'>
            <div className='grid gap-4 md:grid-cols-3'>
              <Card>
                <CardHeader>
                  <CardDescription>Contract Status</CardDescription>
                  <CardTitle className='text-lg'>
                    {isLoading ? (
                      <Skeleton className='h-6 w-28' />
                    ) : contract ? (
                      <ContractStatusBadge
                        status={
                          isExpired && contract.status === 'ACTIVE'
                            ? 'EXPIRED'
                            : contract.status
                        }
                      />
                    ) : null}
                  </CardTitle>
                </CardHeader>
                <CardContent className='text-xs text-muted-foreground'>
                  {contract ? (
                    <span>
                      Contract ID: <code className='font-mono'>{contract.id}</code>
                      {contract.otherContractsCount ? (
                        <span className='ms-1.5'>
                          ({contract.otherContractsCount} older{' '}
                          {contract.otherContractsCount === 1
                            ? 'contract'
                            : 'contracts'}
                          )
                        </span>
                      ) : null}
                    </span>
                  ) : (
                    <Skeleton className='h-4 w-40' />
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardDescription>Expiry Countdown</CardDescription>
                  <CardTitle className='font-mono text-2xl tabular-nums'>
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
                  </CardTitle>
                </CardHeader>
                {!isRevoked && !isExpired && (
                  <CardContent className='text-xs text-muted-foreground'>
                    {contract ? (
                      <span>
                        Expires at{' '}
                        {new Date(contract.expiresAt).toLocaleTimeString()}
                      </span>
                    ) : (
                      <Skeleton className='h-4 w-36' />
                    )}
                  </CardContent>
                )}
              </Card>

              <Card>
                <CardHeader>
                  <CardDescription>Run State</CardDescription>
                  <CardTitle className='text-lg'>
                    {isLoading ? (
                      <Skeleton className='h-6 w-28' />
                    ) : contract ? (
                      <RunStateBadge state={displayedRunState} />
                    ) : null}
                  </CardTitle>
                </CardHeader>
                <CardContent className='text-xs text-muted-foreground'>
                  {contract ? (
                    <span>
                      Target:{' '}
                      <code className='font-mono'>
                        {contract.target || '—'}
                      </code>
                    </span>
                  ) : (
                    <Skeleton className='h-4 w-32' />
                  )}
                  <ExecutionMonitorDetails
                    objective={objective}
                    latestAttempt={latestAttempt}
                    latestSuccessful={latestSuccessfulExecution}
                  />
                </CardContent>
              </Card>
            </div>

            <Card>
              <form onSubmit={handleStartRun}>
                <CardHeader>
                  <CardTitle className='text-base'>Start Run</CardTitle>
                  <CardDescription>
                    Execute the action authorized by the active contract. The objective is recorded as context only and cannot change that action.
                  </CardDescription>
                </CardHeader>
                <CardContent className='space-y-2'>
                  <Label htmlFor='run-objective'>Objective</Label>
                  <Input
                    id='run-objective'
                    value={objective}
                    onChange={(event) => setObjective(event.target.value)}
                    placeholder='e.g., Restore demo-app to the approved replica count'
                    maxLength={500}
                    disabled={!isActiveContract || startRunMutation.isPending}
                  />
                  <p className='text-sm'>
                    Action: <code className='font-mono'>{contract?.tools[0] ?? '—'}</code>
                    {' · '}Target: <code className='font-mono'>{contract?.target ?? '—'}</code>
                  </p>
                  {!isLoading && !isActiveContract && (
                    <p className='text-xs text-muted-foreground'>
                      Start is disabled because there is no ACTIVE contract.
                    </p>
                  )}
                  {isActiveContract && !supportsWriteExecution && (
                    <p className='text-xs text-muted-foreground'>
                      This contract grants read-only access. Create a scale or restart contract to execute a Kubernetes write.
                    </p>
                  )}
                  {isStartRunUnavailable && (
                    <p className='rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-900 dark:text-amber-200'>
                      Execution endpoint is unavailable; refresh and try again.
                    </p>
                  )}
                </CardContent>
                <CardFooter className='flex justify-end border-t pt-4'>
                  <Button type='submit' disabled={!canStartRun} className='gap-1.5'>
                    <Play className='size-3.5' aria-hidden='true' />
                    {startRunMutation.isPending ? 'Starting...' : 'Start'}
                  </Button>
                </CardFooter>
              </form>
            </Card>

            <Card>
              <CardHeader>
                <div className='flex flex-wrap items-center justify-between gap-2'>
                  <div>
                    <CardTitle className='text-base'>Cluster (real)</CardTitle>
                    <CardDescription>
                      Live deployment state for{' '}
                      <code className='font-mono'>demo/demo-app</code> polled every 5s.
                    </CardDescription>
                  </div>
                  <div className='flex items-center gap-1.5'>
                    {TRANSPORT_MODE === 'fixture' && (
                      <Badge
                        variant='outline'
                        className='border-amber-500/40 bg-amber-500/15 font-mono text-xs text-amber-800 dark:text-amber-300'
                      >
                        FIXTURE
                      </Badge>
                    )}
                    <Badge variant='secondary' className='font-mono text-xs'>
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
                  <p className='rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200'>
                    Gateway not reachable
                  </p>
                ) : clusterQuery.isError ? (
                  <p className='text-xs text-destructive'>
                    {clusterQuery.error instanceof Error
                      ? clusterQuery.error.message
                      : 'Failed to load cluster status'}
                  </p>
                ) : clusterQuery.data?.decision === 'BLOCK' ? (
                  <p className='rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200'>
                    Gateway denied this read ({clusterQuery.data.reason_code}).
                    Configure an active, approved get_deployments contract for the gateway.
                  </p>
                ) : clusterQuery.data ? (
                  <div className='space-y-3 text-xs'>
                    <dl className='grid gap-3 sm:grid-cols-3'>
                      <div className='rounded-md border p-2.5'>
                        <dt className='text-muted-foreground'>Replicas (Ready / Desired)</dt>
                        <dd className='mt-0.5 font-mono text-sm font-semibold'>
                          {clusterQuery.data.ready_replicas ?? '—'} /{' '}
                          {clusterQuery.data.desired_replicas ?? '—'}
                        </dd>
                      </div>
                      <div className='rounded-md border p-2.5'>
                        <dt className='text-muted-foreground'>Image</dt>
                        <dd className='mt-0.5 truncate font-mono font-medium'>
                          {clusterQuery.data.image ?? '—'}
                        </dd>
                      </div>
                      <div className='rounded-md border p-2.5'>
                        <dt className='text-muted-foreground'>Rollout Complete</dt>
                        <dd className='mt-0.5 font-mono font-semibold'>
                          {clusterQuery.data.rollout_complete === null ||
                          clusterQuery.data.rollout_complete === undefined
                            ? '—'
                            : clusterQuery.data.rollout_complete
                              ? 'true'
                              : 'false'}
                        </dd>
                      </div>
                    </dl>
                    <div>
                      <p className='mb-1.5 font-medium text-muted-foreground'>
                        Pods ({clusterQuery.data.pods.length})
                      </p>
                      {clusterQuery.data.pods.length === 0 ? (
                        <p className='text-muted-foreground'>No pods reported.</p>
                      ) : (
                        <div className='flex flex-wrap gap-2'>
                          {clusterQuery.data.pods.map((pod) => (
                            <Badge
                              key={pod.name}
                              variant='outline'
                              className='gap-1.5 font-mono text-xs'
                            >
                              <span>{pod.name}</span>
                              <span className='text-muted-foreground'>
                                {pod.phase ?? 'Unknown'} · {pod.restarts}r
                              </span>
                            </Badge>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </div>
        )}
      </Main>
    </>
  )
}
