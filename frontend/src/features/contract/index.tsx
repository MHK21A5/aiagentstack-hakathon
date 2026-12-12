import { useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  FileCheck2,
  HelpCircle,
  Layers,
  PlusCircle,
  ShieldAlert,
  ShieldOff,
  Timer,
  Wrench,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  TOOL_CATALOG,
  useConfirmContractMutation,
  useContractQuery,
  useCreateContractMutation,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'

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

  const [objective, setObjective] = useState('cpu_saturation_mitigation')
  const [namespace, setNamespace] = useState('demo')
  const [deployment, setDeployment] = useState('demo-app')
  const [selectedTools, setSelectedTools] = useState<string[]>([
    'scale_deployment',
  ])
  const [maxReplicas, setMaxReplicas] = useState('3')
  const [durationSeconds, setDurationSeconds] = useState('1800')

  const isRevoked = contract?.status === 'REVOKED'
  const isPendingApproval = contract?.status === 'PENDING_APPROVAL'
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
    isPendingApproval ||
    confirmMutation.isPending ||
    isRevoked ||
    isExpired ||
    isUnknown

  const toggleTool = (tool: string) => {
    setSelectedTools((prev) =>
      prev.includes(tool)
        ? prev.length > 1
          ? prev.filter((t) => t !== tool)
          : prev
        : [...prev, tool]
    )
  }

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    const cleanNamespace = namespace.trim()
    const cleanDeployment = deployment.trim()
    const parsedReplicas = Math.max(1, Number.parseInt(maxReplicas, 10) || 3)
    const parsedDuration = Math.min(
      1800,
      Math.max(1, Number.parseInt(durationSeconds, 10) || 1800)
    )
    const primaryAction = selectedTools[0] ?? 'scale_deployment'
    const normalizedTarget = cleanDeployment.startsWith('deployment/')
      ? cleanDeployment
      : `deployment/${cleanDeployment}`

    createMutation.mutate(
      {
        agent: {
          agent_id: 'agent-k8s-remediator-01',
          agent_name: 'Kubernetes Remediation Agent',
        },
        requested_by: 'sre-oncall@agentshield.local',
        action: {
          action: primaryAction,
          target: normalizedTarget,
          namespace: cleanNamespace,
          parameters: {
            replicas: parsedReplicas,
            reason: objective.trim() || 'cpu_saturation_mitigation',
          },
        },
        constraints: {
          requires_approval: true,
          max_executions: 1,
          expires_in_seconds: parsedDuration,
        },
      },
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
    confirmMutation.mutate(undefined, {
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

  return (
    <>
      <AgentShieldHeader title='Contract' />
      <Main>
        <div className='mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              Execution Contract
            </h1>
            <p className='text-sm text-muted-foreground'>
              Create a bounded execution contract or review and confirm the active scope.
            </p>
          </div>
          {showStale && (
            <Badge
              variant='outline'
              className='gap-1.5 border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300'
            >
              <AlertTriangle className='size-3.5' aria-hidden='true' />
              Stale data
            </Badge>
          )}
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
          <Alert variant='destructive' className='mb-6 max-w-2xl'>
            <ShieldOff className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Revoked</AlertTitle>
            <AlertDescription>
              This contract has been revoked and cannot be confirmed.
            </AlertDescription>
          </Alert>
        )}

        {!isRevoked && isExpired && (
          <Alert variant='destructive' className='mb-6 max-w-2xl'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              This contract has expired and cannot be confirmed.
            </AlertDescription>
          </Alert>
        )}

        {isUnknown && (
          <Alert className='mb-6 max-w-2xl'>
            <HelpCircle className='size-4' aria-hidden='true' />
            <AlertTitle>Contract State Unknown</AlertTitle>
            <AlertDescription>
              Contract status is UNKNOWN; confirmation is disabled.
            </AlertDescription>
          </Alert>
        )}

        <div className='grid gap-6 lg:grid-cols-2'>
          <Card>
            <form onSubmit={handleCreate}>
              <CardHeader>
                <CardTitle className='flex items-center gap-2'>
                  <PlusCircle className='size-5' aria-hidden='true' />
                  <span>Create Contract</span>
                </CardTitle>
                <CardDescription>
                  Submit a scoped contract proposal to{' '}
                  <code className='font-mono'>POST /api/v1/contracts</code>.
                </CardDescription>
              </CardHeader>

              <CardContent className='space-y-4'>
                <div className='space-y-1.5'>
                  <Label htmlFor='contract-objective'>Objective</Label>
                  <Input
                    id='contract-objective'
                    value={objective}
                    onChange={(e) => setObjective(e.target.value)}
                    placeholder='cpu_saturation_mitigation'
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
                      required
                    />
                  </div>
                </div>

                <div className='grid gap-4 sm:grid-cols-2'>
                  <div className='space-y-1.5'>
                    <Label htmlFor='contract-replicas'>Max Replicas</Label>
                    <Input
                      id='contract-replicas'
                      type='number'
                      min={1}
                      max={20}
                      value={maxReplicas}
                      onChange={(e) => setMaxReplicas(e.target.value)}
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
                      required
                    />
                  </div>
                </div>

                <div className='space-y-2'>
                  <Label>Allowed Tools</Label>
                  <div className='grid gap-2 sm:grid-cols-2'>
                    {TOOL_CATALOG.map((tool) => {
                      const checked = selectedTools.includes(tool)
                      return (
                        <label
                          key={tool}
                          htmlFor={tool}
                          className='flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs'
                        >
                          <Checkbox
                            id={tool}
                            checked={checked}
                            onCheckedChange={() => toggleTool(tool)}
                          />
                          <span className='font-mono'>{tool}</span>
                        </label>
                      )
                    })}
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
                >
                  {createMutation.isPending ? 'Creating...' : 'Create contract'}
                </Button>
              </CardFooter>
            </form>
          </Card>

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
            <Card>
              <CardHeader>
                <div className='flex items-center justify-between gap-2'>
                  <CardTitle className='flex items-center gap-2'>
                    <FileCheck2 className='size-5' aria-hidden='true' />
                    <span>Contract Scope</span>
                  </CardTitle>
                  {isConfirmed && (
                    <Badge
                      variant='outline'
                      className='gap-1.5 border-emerald-500/40 bg-emerald-500/15 font-mono text-xs text-emerald-800 dark:text-emerald-300'
                    >
                      <CheckCircle2 className='size-3.5' aria-hidden='true' />
                      CONFIRMED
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

              <CardContent className='space-y-4'>
                {isLoading ? (
                  <div className='space-y-3'>
                    <Skeleton className='h-5 w-48' />
                    <Skeleton className='h-5 w-64' />
                    <Skeleton className='h-5 w-40' />
                    <Skeleton className='h-5 w-36' />
                  </div>
                ) : contract ? (
                  <dl className='grid gap-4 sm:grid-cols-2'>
                    <div className='space-y-1 rounded-md border p-3'>
                      <dt className='text-xs font-medium text-muted-foreground'>
                        Target
                      </dt>
                      <dd className='font-mono text-sm font-semibold'>
                        {contract.target || '—'}
                      </dd>
                    </div>

                    <div className='space-y-1 rounded-md border p-3'>
                      <dt className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                        <Timer className='size-3.5' aria-hidden='true' />
                        Duration
                      </dt>
                      <dd className='font-mono text-sm font-semibold'>
                        {contract.durationMinutes} min
                      </dd>
                    </div>

                    <div className='space-y-1 rounded-md border p-3'>
                      <dt className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                        <Layers className='size-3.5' aria-hidden='true' />
                        Replicas
                      </dt>
                      <dd className='font-mono text-sm font-semibold'>
                        {contract.replicas.min}-{contract.replicas.max}{' '}
                        (current: {contract.replicas.current})
                      </dd>
                    </div>

                    <div className='space-y-2 rounded-md border p-3 sm:col-span-2'>
                      <dt className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                        <Wrench className='size-3.5' aria-hidden='true' />
                        Allowed Tools
                      </dt>
                      <dd className='flex flex-wrap gap-1.5'>
                        {contract.tools.map((tool) => (
                          <Badge
                            key={tool}
                            variant='secondary'
                            className='font-mono text-xs'
                          >
                            {tool}
                          </Badge>
                        ))}
                      </dd>
                    </div>
                  </dl>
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
                          : isPendingApproval
                            ? 'This contract is awaiting approval. An APPROVER or ADMIN must approve it on the Approvals page.'
                        : isConfirmed
                          ? 'Contract confirmed and active.'
                          : 'Confirm to lock this execution contract.'}
                </span>
                <Button
                  onClick={handleConfirm}
                  disabled={isDisabled}
                  aria-disabled={isDisabled}
                >
                  {confirmMutation.isPending
                    ? 'Confirming...'
                    : isRevoked
                      ? 'Revoked'
                      : isExpired
                        ? 'Expired'
                        : isUnknown
                          ? 'Unknown'
                          : isConfirmed
                      ? 'Confirmed'
                      : isPendingApproval
                        ? 'Awaiting approval'
                      : 'Confirm'}
                </Button>
              </CardFooter>
            </Card>
          )}
        </div>
      </Main>
    </>
  )
}
