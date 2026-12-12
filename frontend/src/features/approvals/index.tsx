import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  Check,
  Clock,
  RefreshCw,
  ShieldAlert,
  ShieldOff,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  formatReasonCode,
  isEndpointUnavailableError,
  useApprovalsQuery,
  useApproveActionMutation,
  useContractQuery,
  useRejectActionMutation,
  type ApprovalAction,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { StatusBadge } from '@/components/status-badge'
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
import { Skeleton } from '@/components/ui/skeleton'

export function ApprovalsPage() {
  const {
    data: approvals,
    isLoading,
    isError,
    error,
    isStale,
    isFetching,
    refetch,
  } = useApprovalsQuery()
  const { data: contract } = useContractQuery()
  const approveMutation = useApproveActionMutation()
  const rejectMutation = useRejectActionMutation()

  const [nowMs, setNowMs] = useState(() => Date.now())
  const [rejectTarget, setRejectTarget] = useState<ApprovalAction | null>(null)

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  // Synchronous ref guard prevents rapid double-click before state/mutation settles
  const inFlightRef = useRef<Set<string>>(new Set())
  const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({})

  const markPending = (id: string, value: boolean) => {
    if (value) {
      inFlightRef.current.add(id)
    } else {
      inFlightRef.current.delete(id)
    }
    setPendingIds((prev) => ({ ...prev, [id]: value }))
  }

  const isApprovalsUnavailable = isError && isEndpointUnavailableError(error)
  const isQueryStale = !isLoading && !isError && isStale && !isFetching
  const isContractRevoked = contract?.status === 'REVOKED'
  const isContractExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= nowMs
      : false)

  const getApproveBlockReason = (action: ApprovalAction): string | null => {
    if (isContractRevoked) {
      return 'Approve disabled: contract has been revoked.'
    }
    if (isContractExpired) {
      return 'Approve disabled: execution contract has expired.'
    }
    if (action.state === 'UNKNOWN') {
      return 'Approve disabled: action state is UNKNOWN.'
    }
    if (action.state !== 'REVIEW') {
      return `Approve disabled: action is already ${action.state}.`
    }
    if (isQueryStale) {
      return 'Approve disabled: approval data is stale — refresh before approving.'
    }
    if (new Date(action.deadline).getTime() <= nowMs) {
      return 'Approve disabled: approval deadline has expired.'
    }
    return null
  }

  const handleApprove = (action: ApprovalAction) => {
    if (inFlightRef.current.has(action.id)) return
    const blockReason = getApproveBlockReason(action)
    if (blockReason) {
      toast.warning(blockReason)
      return
    }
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
            res.queued
              ? `Approval for ${action.id} queued (${res.state}).`
              : `Contract ${action.id} approved. Execution has not started.`
          )
        },
        onError: (err) => {
          toast.error(
            err instanceof Error ? err.message : 'Failed to approve action'
          )
        },
        onSettled: () => {
          markPending(action.id, false)
        },
      }
    )
  }

  const handleConfirmReject = () => {
    if (!rejectTarget) return
    const action = rejectTarget
    if (inFlightRef.current.has(action.id) || action.state !== 'REVIEW') return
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
        onSettled: () => {
          markPending(action.id, false)
        },
      }
    )
  }

  return (
    <>
      <AgentShieldHeader title='Approvals' />
      <Main>
        <div className='mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              Pending Approvals
            </h1>
            <p className='text-sm text-muted-foreground'>
              Review tool calls, normalized arguments, risk, and digest before approving once or rejecting.
            </p>
          </div>

          <div className='flex items-center gap-2'>
            {isQueryStale && (
              <Badge
                variant='outline'
                className='gap-1.5 border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300'
              >
                <AlertTriangle className='size-3.5' aria-hidden='true' />
                Stale approvals
              </Badge>
            )}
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
          </div>
        </div>

        {isError && !isApprovalsUnavailable && (
          <Alert variant='destructive' className='mb-6'>
            <AlertTitle>Failed to load approvals</AlertTitle>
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

        {isContractRevoked && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldOff className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Revoked</AlertTitle>
            <AlertDescription>
              Approving actions is disabled because the execution contract was revoked.
            </AlertDescription>
          </Alert>
        )}

        {!isContractRevoked && isContractExpired && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              Approving actions is disabled because the execution contract has expired.
            </AlertDescription>
          </Alert>
        )}

        {isLoading ? (
          <div className='grid gap-4 md:grid-cols-2'>
            {[1, 2].map((i) => (
              <Card key={i}>
                <CardHeader>
                  <Skeleton className='h-5 w-40' />
                  <Skeleton className='h-4 w-28' />
                </CardHeader>
                <CardContent className='space-y-3'>
                  <Skeleton className='h-20 w-full' />
                  <Skeleton className='h-4 w-56' />
                </CardContent>
              </Card>
            ))}
          </div>
        ) : isApprovalsUnavailable ? (
          <Card>
            <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
              <AlertTriangle
                className='mb-2 size-8 text-amber-600 dark:text-amber-400'
                aria-hidden='true'
              />
              <p className='text-sm font-medium'>Not available on backend yet</p>
              <p className='text-xs text-muted-foreground'>
                Approvals list endpoint returned 404/405.
              </p>
            </CardContent>
          </Card>
        ) : !approvals || approvals.length === 0 ? (
          <Card>
            <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
              <ShieldAlert
                className='mb-2 size-8 text-muted-foreground'
                aria-hidden='true'
              />
              <p className='text-sm font-medium'>No approval requests</p>
              <p className='text-xs text-muted-foreground'>
                Actions requiring operator review will appear here.
              </p>
            </CardContent>
          </Card>
        ) : (
          <div className='grid gap-4 md:grid-cols-2'>
            {approvals.map((action) => {
              const isBusy = Boolean(pendingIds[action.id])
              const approveBlockReason = getApproveBlockReason(action)
              const canApprove = !approveBlockReason && !isBusy
              const canReject = action.state === 'REVIEW' && !isBusy

              return (
                <Card key={action.id} className='flex flex-col'>
                  <CardHeader>
                    <div className='flex flex-wrap items-start justify-between gap-2'>
                      <div>
                        <CardTitle className='font-mono text-base'>
                          {action.tool}
                        </CardTitle>
                        <CardDescription className='font-mono text-xs'>
                          {action.id} · v{action.version}
                        </CardDescription>
                      </div>
                      <StatusBadge status={action.state} />
                    </div>
                  </CardHeader>

                  <CardContent className='flex-1 space-y-3 text-sm'>
                    <div>
                      <p className='mb-1 text-xs font-medium text-muted-foreground'>
                        Normalized Args
                      </p>
                      <pre className='overflow-x-auto rounded-md border bg-muted/50 p-2.5 font-mono text-xs'>
                        {JSON.stringify(action.normalizedArgs, null, 2)}
                      </pre>
                    </div>

                    <div>
                      <p className='mb-1 text-xs font-medium text-muted-foreground'>
                        Risk
                      </p>
                      <p className='text-xs leading-relaxed'>{action.riskText}</p>
                    </div>

                    {action.reasonCode && (
                      <div>
                        <p className='mb-1 text-xs font-medium text-muted-foreground'>
                          Policy Reason
                        </p>
                        <p className='text-xs'>
                          {formatReasonCode(action.reasonCode)}
                        </p>
                      </div>
                    )}

                    <div className='grid gap-2 text-xs sm:grid-cols-2'>
                      <div className='rounded-md border p-2'>
                        <span className='flex items-center gap-1 font-medium text-muted-foreground'>
                          <Clock className='size-3' aria-hidden='true' />
                          Deadline
                        </span>
                        <span className='mt-0.5 block font-mono'>
                          {new Date(action.deadline).toLocaleTimeString()}
                        </span>
                      </div>
                      <div className='rounded-md border p-2'>
                        <span className='font-medium text-muted-foreground'>
                          Action Digest
                        </span>
                        <span
                          className='mt-0.5 block truncate font-mono'
                          title={action.action_digest}
                        >
                          {action.action_digest}
                        </span>
                      </div>
                    </div>

                    {approveBlockReason && (
                      <p className='rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-900 dark:text-amber-200'>
                        {approveBlockReason}
                      </p>
                    )}
                  </CardContent>

                  <CardFooter className='flex justify-end gap-2 border-t pt-4'>
                    <Button
                      variant='outline'
                      size='sm'
                      disabled={!canReject}
                      onClick={() => setRejectTarget(action)}
                      className='gap-1.5'
                    >
                      <X className='size-3.5' aria-hidden='true' />
                      Reject
                    </Button>
                    <Button
                      size='sm'
                      disabled={!canApprove}
                      onClick={() => handleApprove(action)}
                      className='gap-1.5'
                    >
                      <Check className='size-3.5' aria-hidden='true' />
                      {isBusy ? 'Submitting...' : 'Approve once'}
                    </Button>
                  </CardFooter>
                </Card>
              )
            })}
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
                Rejecting{' '}
                <code className='font-mono'>{rejectTarget?.id}</code> (
                <code className='font-mono'>{rejectTarget?.tool}</code>) will
                block execution and record a <strong>BLOCK</strong> decision in
                the audit log.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel disabled={rejectMutation.isPending}>
                Cancel
              </AlertDialogCancel>
              <AlertDialogAction
                onClick={handleConfirmReject}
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
