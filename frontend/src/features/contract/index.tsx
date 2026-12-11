import {
  AlertTriangle,
  CheckCircle2,
  FileCheck2,
  HelpCircle,
  Layers,
  ShieldAlert,
  ShieldOff,
  Timer,
  Wrench,
} from 'lucide-react'
import { toast } from 'sonner'
import { useConfirmContractMutation, useContractQuery } from '@/lib/api'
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
  const confirmMutation = useConfirmContractMutation()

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
              Review scoped target, allowed tools, replica bounds, and duration before confirming.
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

        {!isLoading && !isError && !contract ? (
          <Card className='max-w-2xl'>
            <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
              <FileCheck2
                className='mb-2 size-8 text-muted-foreground'
                aria-hidden='true'
              />
              <p className='text-sm font-medium'>No contract available</p>
              <p className='text-xs text-muted-foreground'>
                Waiting for an execution contract to be proposed.
              </p>
            </CardContent>
          </Card>
        ) : (
          <Card className='max-w-2xl'>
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
                    Contract ID: <code className='font-mono'>{contract.id}</code>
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
                      {contract.target}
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
                      {contract.replicas.min}-{contract.replicas.max} (current:{' '}
                      {contract.replicas.current})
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
                  : isConfirmed
                    ? 'Confirmed'
                    : 'Confirm'}
              </Button>
            </CardFooter>
          </Card>
        )}
      </Main>
    </>
  )
}
