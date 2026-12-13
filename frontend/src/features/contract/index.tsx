import { useState } from 'react'
import {
  AlertOctagon,
  AlertTriangle,
  Ban,
  CheckCircle2,
  FileCheck2,
  HelpCircle,
  Lock,
  PlusCircle,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  TOOL_CATALOG,
  isEndpointUnavailableError,
  isExecutableContractAction,
  useConfirmContractMutation,
  useContractQuery,
  useCreateContractMutation,
  useRevokeContractMutation,
  type ContractCreatePayload,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { DecisionStamp, GuardRailStrip } from '@/components/guard-rail'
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
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { consumeProposalContractPrefill } from './prefill'

const TOOL_DESCRIPTIONS: Record<
  string,
  { tier: 'ALLOW' | 'REVIEW'; description: string }
> = {
  get_deployments: {
    tier: 'ALLOW',
    description: 'Read deployment status & pod metadata',
  },
  get_pod_logs: {
    tier: 'ALLOW',
    description: 'Fetch bounded redacted logs',
  },
  scale_deployment: {
    tier: 'ALLOW',
    description: 'Scale up to max replicas within contract',
  },
  restart_deployment: {
    tier: 'REVIEW',
    description: 'Requires operator approval before dispatch',
  },
  get_pods: {
    tier: 'ALLOW',
    description: 'Not executable yet: no backend executor mapping',
  },
  list_pods: {
    tier: 'ALLOW',
    description: 'Not executable yet: no backend executor mapping',
  },
  describe_pod: {
    tier: 'ALLOW',
    description: 'Not executable yet: no backend executor mapping',
  },
}

export function clampContractDurationSeconds(value: string | number): number {
  const parsed = Number.parseInt(String(value), 10)
  const normalized = Number.isNaN(parsed) ? 1800 : parsed
  return Math.min(1800, Math.max(1, normalized))
}

export function formatPreviewTarget(namespace: string, deployment: string): string {
  const name = deployment.trim().replace(/^deployment\//, '')
  return `${namespace.trim()}/${name}`
}

export function buildContractPayload(input: {
  action: string
  namespace: string
  deployment: string
  replicas: number
  durationSeconds: number
  objective: string
}): ContractCreatePayload {
  const target = input.deployment.startsWith('deployment/')
    ? input.deployment
    : `deployment/${input.deployment}`
  const parameters: Record<string, unknown> =
    input.action === 'scale_deployment'
      ? {
          replicas: Math.min(3, Math.max(1, input.replicas)),
          reason: input.objective.trim() || 'cpu_saturation_mitigation',
        }
      : input.action === 'get_pod_logs'
        ? { tail_lines: 100 }
        : {}

  return {
    agent: {
      agent_id: 'agent-k8s-remediator-01',
      agent_name: 'Kubernetes Remediation Agent',
    },
    requested_by: 'sre-oncall@agentshield.local',
    action: {
      action: input.action,
      target,
      namespace: input.namespace.trim(),
      parameters,
    },
    constraints: {
      requires_approval: true,
      max_executions: 1,
      expires_in_seconds: input.durationSeconds,
    },
  }
}

export function ContractPage() {
  const {
    data: contract,
    isLoading,
    isError,
    error,
    isStale,
    isFetching,
    refetch,
  } = useContractQuery()
  const createMutation = useCreateContractMutation()
  const confirmMutation = useConfirmContractMutation()
  const revokeMutation = useRevokeContractMutation()

  const [proposalPrefill] = useState(() => consumeProposalContractPrefill())
  const [objective, setObjective] = useState(
    proposalPrefill?.objective ?? 'cpu_saturation_mitigation'
  )
  const [namespace, setNamespace] = useState<string>(proposalPrefill?.namespace ?? 'demo')
  const [deployment, setDeployment] = useState<string>(proposalPrefill?.deployment ?? 'demo-app')
  const [selectedTool, setSelectedTool] = useState<string>(
    proposalPrefill?.action ?? 'scale_deployment'
  )
  const [maxReplicas, setMaxReplicas] = useState(
    String(proposalPrefill?.replicas ?? 3)
  )
  const [durationSeconds, setDurationSeconds] = useState('1800')
  const [confirmOpen, setConfirmOpen] = useState(false)

  const isRevoked = contract?.status === 'REVOKED'
  const isExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= Date.now()
      : false)
  const isUnknown = contract?.status === 'UNKNOWN'
  const showStale = !isLoading && !isError && isStale && !isFetching

  const isConfirmed = Boolean(contract?.confirmed) || confirmMutation.isSuccess
  const isDisabled =
    isLoading ||
    !contract ||
    isConfirmed ||
    confirmMutation.isPending ||
    isRevoked ||
    isExpired ||
    isUnknown

  const canStop =
    !isLoading &&
    !!contract &&
    !isRevoked &&
    !isExpired &&
    contract.runState !== 'STOPPED' &&
    !revokeMutation.isPending

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    const cleanNamespace = namespace.trim()
    const cleanDeployment = deployment.trim()
    const parsedReplicas = Math.min(
      3,
      Math.max(1, Number.parseInt(maxReplicas, 10) || 3)
    )
    const parsedDuration = clampContractDurationSeconds(durationSeconds)
    if (!isExecutableContractAction(selectedTool)) {
      toast.warning('This action is visible for policy context but is not executable yet.')
      return
    }

    createMutation.mutate(
      buildContractPayload({
        action: selectedTool,
        namespace: cleanNamespace,
        deployment: cleanDeployment,
        replicas: parsedReplicas,
        durationSeconds: parsedDuration,
        objective,
      }),
      {
        onSuccess: (created) => {
          confirmMutation.reset()
          toast.info(`Contract ${created.id} created (${created.status}).`)
        },
        onError: (err) => {
          toast.error(
            err instanceof Error ? err.message : 'Failed to create contract'
          )
        },
      }
    )
  }

  const handleConfirm = () => {
    confirmMutation.mutate(contract?.id, {
      onSuccess: () => {
        toast.info('Contract confirmed.')
      },
      onError: (err) => {
        toast.error(
          err instanceof Error ? err.message : 'Failed to confirm contract'
        )
      },
    })
  }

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

  return (
    <>
      <AgentShieldHeader title='Execution Contract' />
      <Main>
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              Execution Contract
            </h1>
            <p className='text-sm text-muted-foreground'>
              Create a bounded delegation contract or review and confirm the
              active gateway scope.
            </p>
          </div>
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
                  disabled={!canStop}
                  className='gap-2 bg-rose-600 font-semibold text-white hover:bg-rose-700 dark:bg-red-600 dark:hover:bg-red-500'
                >
                  <AlertOctagon className='size-4' aria-hidden='true' />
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

        {isError && (
          <Alert variant='destructive' className='mb-6'>
            <AlertTitle>Failed to load contract</AlertTitle>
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
              This contract has been revoked and cannot be confirmed.
            </AlertDescription>
          </Alert>
        )}

        {!isRevoked && isExpired && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              This contract has expired and cannot be confirmed.
            </AlertDescription>
          </Alert>
        )}

        {isUnknown && (
          <Alert className='mb-6'>
            <HelpCircle className='size-4' aria-hidden='true' />
            <AlertTitle>Contract State Unknown</AlertTitle>
            <AlertDescription>
              Contract status is UNKNOWN; confirmation is disabled.
            </AlertDescription>
          </Alert>
        )}

        <div className='grid gap-6 lg:grid-cols-2'>
          {/* Left Card: Create Bounded Contract */}
          <Card>
            <form onSubmit={handleCreate}>
              <CardHeader>
                <CardTitle className='flex items-center gap-2'>
                  <PlusCircle
                    className='size-5 text-emerald-700 dark:text-emerald-400'
                    aria-hidden='true'
                  />
                  <span>Create Bounded Contract</span>
                </CardTitle>
                <CardDescription>
                  Submit a scoped contract proposal to{' '}
                  <code className='font-mono'>POST /api/v1/contracts</code>.
                </CardDescription>
              </CardHeader>

              <CardContent className='space-y-4'>
                {proposalPrefill && (
                  <div role='status' className='space-y-1 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs dark:border-amber-500/30 dark:bg-amber-500/5'>
                    <p className='font-semibold'>Prefilled from advisory council — review before submitting</p>
                    <p className='break-words'>{proposalPrefill.reason}</p>
                    <p>Requires operator approval. No contract has been created or executed.</p>
                  </div>
                )}
                <div className='space-y-1.5'>
                  <Label htmlFor='contract-objective'>Objective</Label>
                  <Input
                    id='contract-objective'
                    value={objective}
                    onChange={(e) => setObjective(e.target.value)}
                    placeholder='cpu_saturation_mitigation'
                    className='font-mono text-sm'
                    required
                  />
                </div>

                <div className='grid gap-4 sm:grid-cols-2'>
                  <div className='space-y-1.5'>
                    <Label htmlFor='contract-namespace'>Namespace</Label>
                    <Input
                      id='contract-namespace'
                      value={namespace}
                      onChange={(e) => setNamespace(e.target.value)}
                      placeholder='demo'
                      className='font-mono text-sm'
                      required
                    />
                  </div>
                  <div className='space-y-1.5'>
                    <Label htmlFor='contract-deployment'>Deployment</Label>
                    <Input
                      id='contract-deployment'
                      value={deployment}
                      onChange={(e) => setDeployment(e.target.value)}
                      placeholder='demo-app'
                      className='font-mono text-sm'
                      required
                    />
                  </div>
                </div>

                <div className='grid gap-4 sm:grid-cols-2'>
                  <div className='space-y-1.5'>
                    <Label htmlFor='contract-replicas'>
                      Scale target replicas (1–3; scale only)
                    </Label>
                    <Input
                      id='contract-replicas'
                      type='number'
                      min={1}
                      max={3}
                      value={maxReplicas}
                      onChange={(e) => setMaxReplicas(e.target.value)}
                      className='font-mono text-sm'
                      required
                    />
                  </div>
                  <div className='space-y-1.5'>
                    <Label htmlFor='contract-duration'>
                      Duration (seconds)
                    </Label>
                    <Input
                      id='contract-duration'
                      type='number'
                      min={1}
                      max={1800}
                      value={durationSeconds}
                      onChange={(e) => setDurationSeconds(e.target.value)}
                      className='font-mono text-sm'
                      required
                    />
                  </div>
                </div>

                <div className='space-y-2'>
                  <div>
                    <Label>Single contract action</Label>
                    <p className='text-xs text-muted-foreground'>
                      Select one action per contract. Unsupported actions remain visible.
                    </p>
                  </div>
                  <div className='grid gap-2 sm:grid-cols-2'>
                    {TOOL_CATALOG.map((tool) => {
                      const checked = selectedTool === tool
                      const executable = isExecutableContractAction(tool)
                      const meta = TOOL_DESCRIPTIONS[tool] ?? {
                        tier: 'ALLOW' as const,
                        description: 'Scoped gateway tool',
                      }
                      const isReview = meta.tier === 'REVIEW'
                      const cardClasses = isReview
                        ? checked
                          ? 'border-amber-300 bg-amber-50/90 dark:border-amber-500/40 dark:bg-amber-500/10'
                          : 'border-amber-200 bg-amber-50/50 dark:border-amber-500/30 dark:bg-amber-500/5'
                        : checked
                          ? 'border-emerald-300 bg-emerald-50/60 dark:border-emerald-500/40 dark:bg-emerald-950/20'
                          : 'border-slate-200 bg-slate-50/90 dark:border-[#1E293B] dark:bg-[#070B14]'
                      return (
                        <label
                          key={tool}
                          htmlFor={tool}
                          className={`flex items-start gap-2.5 rounded-md border p-2.5 text-xs ${executable ? 'cursor-pointer' : 'cursor-not-allowed opacity-60'} ${cardClasses}`}
                        >
                          <input
                            id={tool}
                            type='radio'
                            name='contract-action'
                            checked={checked}
                            disabled={!executable}
                            onChange={() => setSelectedTool(tool)}
                            className='mt-0.5 accent-emerald-600'
                          />
                          <div className='min-w-0 flex-1 space-y-0.5'>
                            <div className='flex items-center justify-between gap-1.5'>
                              <span className='font-mono font-bold text-slate-900 dark:text-slate-100'>
                                {tool}
                              </span>
                              <Badge
                                variant='outline'
                                className={
                                  !executable
                                    ? 'border-slate-300 bg-slate-100 font-mono text-[10px] text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300'
                                    : isReview
                                      ? 'border-amber-300 bg-amber-50 font-mono text-[10px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                                      : 'border-emerald-200 bg-emerald-50 font-mono text-[10px] text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400'
                                }
                              >
                                {executable ? meta.tier : 'NOT EXECUTABLE YET'}
                              </Badge>
                            </div>
                            <p className='text-[11px] text-slate-600 dark:text-slate-400'>
                              {meta.description}
                            </p>
                          </div>
                        </label>
                      )
                    })}
                  </div>

                  <div className='rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs dark:border-sky-500/30 dark:bg-sky-500/5'>
                    <p className='font-semibold'>Contract preview</p>
                    <p className='mt-1 font-mono'>
                      {selectedTool} → {formatPreviewTarget(namespace, deployment)}
                      {selectedTool === 'scale_deployment'
                        ? ` • replicas=${Math.min(3, Math.max(1, Number.parseInt(maxReplicas, 10) || 3))}`
                        : selectedTool === 'get_pod_logs'
                          ? ' • tail_lines=100'
                          : ''}
                    </p>
                    <p>
                      One action; max executions 1; duration{' '}
                      {clampContractDurationSeconds(durationSeconds)} seconds;
                      approval required.
                    </p>
                  </div>

                  <div className='space-y-1.5 pt-1'>
                    <p className='text-[11px] font-medium text-muted-foreground'>
                      Blocked Actions (Implicit Hard Deny)
                    </p>
                    <div className='flex flex-wrap gap-2'>
                      {[
                        'get_secrets',
                        'delete_deployment',
                        'any outside namespace',
                      ].map((blocked) => (
                        <div
                          key={blocked}
                          className='inline-flex items-center gap-2 whitespace-nowrap rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1.5 font-mono text-[11px] text-rose-700 dark:border-rose-500/25 dark:bg-rose-500/5 dark:text-slate-300'
                        >
                          <span>{blocked}</span>
                          <span className='inline-flex items-center gap-0.5 text-[10px] font-semibold text-rose-700 dark:text-rose-400'>
                            <Ban
                              className='size-3 shrink-0'
                              aria-hidden='true'
                            />
                            BLOCK
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </CardContent>

              <CardFooter className='flex justify-end border-t pt-4'>
                <Button
                  type='submit'
                  disabled={
                    createMutation.isPending ||
                    !namespace.trim() ||
                    !deployment.trim()
                  }
                  className='w-full gap-2 font-semibold shadow-sm'
                >
                  <ShieldCheck className='size-4' aria-hidden='true' />
                  {createMutation.isPending
                    ? 'Proposing & Validating...'
                    : 'Propose & Validate Contract'}
                </Button>
              </CardFooter>
            </form>
          </Card>

          {/* Right Card: Contract Scope & Cryptographic Guardrails */}
          {!isLoading && !isError && !contract ? (
            <Card>
              <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
                <FileCheck2
                  className='mb-2 size-8 text-muted-foreground'
                  aria-hidden='true'
                />
                <p className='text-sm font-medium'>No contract available</p>
                <p className='text-xs text-muted-foreground'>
                  Create a contract on the left to review and confirm it.
                </p>
              </CardContent>
            </Card>
          ) : (
            <Card className='flex flex-col'>
              <CardHeader>
                <div className='flex flex-wrap items-center justify-between gap-2'>
                  <CardTitle className='flex items-center gap-2'>
                    <FileCheck2
                      className='size-5 text-emerald-700 dark:text-emerald-400'
                      aria-hidden='true'
                    />
                    <span>Contract Scope &amp; Cryptographic Guardrails</span>
                  </CardTitle>
                  {contract && (
                    <Badge
                      variant='outline'
                      data-status={isRevoked ? 'REVOKED' : isExpired ? 'EXPIRED' : isConfirmed ? 'ACTIVE' : contract.status}
                      className={`status-pill ${
                        isRevoked || isExpired
                          ? 'gap-1.5 border-rose-200 bg-rose-50 font-mono text-xs text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400'
                          : isConfirmed
                            ? 'gap-1.5 border-emerald-200 bg-emerald-50 font-mono text-xs text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400'
                            : 'gap-1.5 border-amber-300 bg-amber-50 font-mono text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                      }`}
                    >
                      <CheckCircle2 className='size-3.5' aria-hidden='true' />
                      {isRevoked
                        ? 'REVOKED'
                        : isExpired
                          ? 'EXPIRED'
                          : isConfirmed
                            ? 'CONFIRMED / ACTIVE'
                            : contract.status}
                    </Badge>
                  )}
                </div>
                <CardDescription>
                  {contract ? (
                    <>
                      Contract ID:{' '}
                      <code className='font-mono'>{contract.id}</code>
                      {contract.otherContractsCount ? (
                        <span className='ms-2 text-xs text-muted-foreground'>
                          ({contract.otherContractsCount} older{' '}
                          {contract.otherContractsCount === 1
                            ? 'contract'
                            : 'contracts'}
                          )
                        </span>
                      ) : null}
                    </>
                  ) : (
                    'Loading contract details...'
                  )}
                </CardDescription>
              </CardHeader>

              <CardContent className='flex-1 space-y-4'>
                {isLoading ? (
                  <div className='space-y-3'>
                    <Skeleton className='h-20 w-full' />
                    <Skeleton className='h-36 w-full' />
                  </div>
                ) : contract ? (
                  <>
                    <DecisionStamp decision={contract.policyDecision} />
                    <GuardRailStrip contract={contract} />
                    <div className='rounded-md border border-slate-200 bg-slate-100/90 p-3.5 text-slate-900 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-100'>
                      <p className='mb-1 text-xs font-semibold'>
                        Human-Readable Policy Summary
                      </p>
                      <p className='text-xs leading-relaxed text-slate-700 dark:text-slate-300'>
                        The agent is authorized to operate on{' '}
                        <code className='font-mono font-semibold text-emerald-700 dark:text-emerald-400'>
                          {contract.target || '—'}
                        </code>{' '}
                        within replica bounds{' '}
                        <code className='font-mono font-semibold'>
                          {contract.replicas.min}–{contract.replicas.max}
                        </code>{' '}
                        for{' '}
                        <code className='font-mono font-semibold'>
                          {contract.durationMinutes} min
                        </code>{' '}
                        using{' '}
                        <code className='font-mono font-semibold text-sky-700 dark:text-cyan-400'>
                          {contract.tools.join(', ') || '—'}
                        </code>
                        . All unauthorized tools and outside namespaces are
                        blocked with zero adapter calls.
                      </p>
                    </div>

                    <div className='rounded-md border border-slate-200 bg-slate-100/90 p-3.5 text-slate-900 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-100'>
                      <p className='mb-2.5 text-xs font-semibold'>
                        Immutable Hard Limits
                      </p>
                      <dl className='divide-y divide-slate-200 text-xs dark:divide-slate-800'>
                        <div className='flex items-center justify-between py-2'>
                          <dt className='text-muted-foreground'>
                            Target Scope
                          </dt>
                          <dd className='font-mono font-semibold'>
                            {contract.target || '—'}
                          </dd>
                        </div>
                        <div className='flex items-center justify-between py-2'>
                          <dt className='text-muted-foreground'>Duration</dt>
                          <dd className='font-mono font-semibold'>
                            {contract.durationMinutes} min
                          </dd>
                        </div>
                        <div className='flex items-center justify-between py-2'>
                          <dt className='text-muted-foreground'>
                            Replica Bounds
                          </dt>
                          <dd className='font-mono font-semibold'>
                            {contract.replicas.min} to {contract.replicas.max}{' '}
                            replicas (current: {contract.replicas.current})
                          </dd>
                        </div>
                        <div className='flex items-center justify-between gap-2 py-2'>
                          <dt className='text-muted-foreground'>
                            Allowed Tools
                          </dt>
                          <dd className='flex flex-wrap justify-end gap-1'>
                            {contract.tools.map((tool) => (
                              <Badge
                                key={tool}
                                variant='outline'
                                className='border-emerald-200 bg-emerald-50 font-mono text-[11px] text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400'
                              >
                                {tool}
                              </Badge>
                            ))}
                          </dd>
                        </div>
                        <div className='flex items-center justify-between gap-2 py-2'>
                          <dt className='text-muted-foreground'>
                            Review Required
                          </dt>
                          <dd>
                            <Badge
                              variant='outline'
                              className='border-amber-300 bg-amber-50 font-mono text-[11px] text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400'
                            >
                              restart_deployment
                            </Badge>
                          </dd>
                        </div>
                        <div className='flex items-center justify-between gap-2 pt-2'>
                          <dt className='flex items-center gap-1 text-muted-foreground'>
                            <Lock className='size-3' aria-hidden='true' />
                            Authorization Bound
                          </dt>
                          <dd className='font-mono text-[11px] text-slate-700 dark:text-slate-300'>
                            {contract.id}
                          </dd>
                        </div>
                      </dl>
                    </div>
                  </>
                ) : null}
              </CardContent>

              <CardFooter className='flex items-center justify-between border-t pt-4'>
                <span className='text-xs text-muted-foreground'>
                  {isRevoked
                    ? 'Contract has been revoked.'
                    : isExpired
                      ? 'Contract has expired.'
                      : isUnknown
                        ? 'Contract status is UNKNOWN.'
                        : isConfirmed
                          ? 'Contract confirmed and active on gateway.'
                          : 'Confirm to lock this execution contract.'}
                </span>
                <Button
                  onClick={handleConfirm}
                  disabled={isDisabled}
                  aria-disabled={isDisabled}
                  className={
                    isConfirmed
                      ? 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-50 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-400 dark:hover:bg-emerald-500/15'
                      : 'font-semibold shadow-sm'
                  }
                >
                  {confirmMutation.isPending
                    ? 'Confirming...'
                    : isConfirmed
                      ? 'Active / Confirmed'
                      : 'Confirm Exact Contract Version'}
                </Button>
              </CardFooter>
            </Card>
          )}
        </div>
      </Main>
    </>
  )
}
