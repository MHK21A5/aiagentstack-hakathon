import { useEffect, useRef, useState } from 'react'
import {
  AlertOctagon,
  AlertTriangle,
  Check,
  Copy,
  Hourglass,
  Lock,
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
  useRevokeContractMutation,
  type ApprovalAction,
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
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

function formatRemaining(deadlineIso: string, nowMs: number): string {
  const diffMs = new Date(deadlineIso).getTime() - nowMs
  if (Number.isNaN(diffMs) || diffMs <= 0) return '00:00 remaining'
  const totalSec = Math.floor(diffMs / 1000)
  const mins = String(Math.floor(totalSec / 60)).padStart(2, '0')
  const secs = String(totalSec % 60).padStart(2, '0')
  return `${mins}:${secs} remaining`
}

export function ApprovalNextStepNotice() {
  return (
    <Alert className='mb-4'>
      <AlertTitle>Approval recorded</AlertTitle>
      <AlertDescription>
        Consent is recorded; it does not start execution. Go to Control and
        press Execute Contract to start the approved action.
      </AlertDescription>
      <a
        className='mt-2 inline-flex text-sm font-semibold underline'
        href='/control'
      >
        Go to Control
      </a>
    </Alert>
  )
}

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
  const revokeMutation = useRevokeContractMutation()

  const [nowMs, setNowMs] = useState(() => Date.now())
  const [rejectTarget, setRejectTarget] = useState<ApprovalAction | null>(null)
  const [revokeOpen, setRevokeOpen] = useState(false)
  const [approvalRecorded, setApprovalRecorded] = useState(false)

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  // Synchronous ref guard prevents rapid double-click before state/mutation settles
  const inFlightRef = useRef<Set<string>>(new Set())
  const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({})

  const markPending = (id: string, value: boolean) => {
    if (value) inFlightRef.current.add(id)
    else inFlightRef.current.delete(id)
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

  const canStop =
    !!contract &&
    !isContractRevoked &&
    !isContractExpired &&
    contract.runState !== 'STOPPED' &&
    !revokeMutation.isPending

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
          setApprovalRecorded(true)
          // HTTP 202 / APPROVED means queued, never SUCCEEDED
          toast.info(
            `Action ${action.id} queued (${res.state}) — pending execution`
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

  const handleRevoke = () => {
    if (!contract) return
    revokeMutation.mutate(contract.id, {
      onSuccess: () => {
        setRevokeOpen(false)
        toast.warning('Contract revoked. In-flight work may still complete.')
      },
      onError: (err) => {
        if (isEndpointUnavailableError(err)) {
          setRevokeOpen(false)
          return
        }
        toast.error(
          err instanceof Error ? err.message : 'Failed to revoke contract'
        )
      },
    })
  }

  const handleCopyDigest = async (digest: string) => {
    try {
      await navigator.clipboard.writeText(digest)
      toast.info('Action digest copied to clipboard.')
    } catch {
      toast.error('Failed to copy digest.')
    }
  }

  return (
    <>
      <AgentShieldHeader title='Approvals' />
      <Main>
        {approvalRecorded && <ApprovalNextStepNotice />}
        <div className='mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              Pending Approvals
            </h1>
            <p className='text-sm text-muted-foreground'>
              Review tool calls, normalized arguments, risk, and digest before
              approving once or rejecting.
            </p>
          </div>

          <div className='flex flex-wrap items-center gap-2'>
            {isQueryStale && (
              <Badge
                variant='outline'
                className='gap-1.5 border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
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
              Approving actions is disabled because the execution contract was
              revoked.
            </AlertDescription>
          </Alert>
        )}

        {!isContractRevoked && isContractExpired && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              Approving actions is disabled because the execution contract has
              expired.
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
                  <Skeleton className='h-24 w-full' />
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
              <p className='text-sm font-medium'>
                Not available on backend yet
              </p>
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
              const canReject =
                action.state === 'REVIEW' && !isBusy && !approveBlockReason
              const isActionExpired =
                new Date(action.deadline).getTime() <= nowMs ||
                action.state === 'EXPIRED'

              return (
                <Card
                  key={action.id}
                  className={
                    isActionExpired
                      ? 'flex flex-col border-slate-200 opacity-85 dark:border-[#1E293B]'
                      : 'flex flex-col border-amber-300 shadow-[0_1px_3px_rgba(245,158,11,0.08)] dark:border-amber-500/35 dark:shadow-[0_0_24px_-10px_rgba(245,158,11,0.3)]'
                  }
                >
                  <CardHeader>
                    <div className='flex flex-wrap items-start justify-between gap-2'>
                      <div>
                        <CardTitle className='font-mono text-base'>
                          {action.tool}
                        </CardTitle>
                        <CardDescription className='font-mono text-xs'>
                          action_id: {action.id} · v{action.version}
                        </CardDescription>
                      </div>
                      {isActionExpired ? (
                        <Badge
                          variant='outline'
                          className='border-slate-300 bg-slate-100 font-mono text-[11px] text-slate-700 dark:border-slate-600 dark:bg-slate-800/70 dark:text-slate-300'
                        >
                          EXPIRED • STALE CONSENT
                        </Badge>
                      ) : (
                        <Badge
                          variant='outline'
                          className='gap-1.5 border-amber-300 bg-amber-50 font-mono text-[11px] text-amber-800 dark:border-amber-500/50 dark:bg-amber-500/15 dark:text-amber-300'
                        >
                          <span className='size-1.5 animate-pulse rounded-full bg-amber-500 dark:bg-amber-400' />
                          REVIEW • AWAITING CONSENT
                        </Badge>
                      )}
                    </div>
                  </CardHeader>

                  <CardContent className='flex-1 space-y-3 text-sm'>
                    <div>
                      <p className='mb-1 text-xs font-medium text-muted-foreground'>
                        {'{}'} Normalized Args
                      </p>
                      <pre className='overflow-x-auto rounded-md border border-slate-200 bg-slate-100/90 p-3 font-mono text-xs text-slate-800 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-cyan-200'>
                        {JSON.stringify(action.normalizedArgs, null, 2)}
                      </pre>
                    </div>

                    <div
                      className={
                        isActionExpired
                          ? 'rounded-md border border-slate-200 bg-slate-100/90 px-3 py-2 text-xs text-slate-700 dark:border-slate-700 dark:bg-slate-900/60 dark:text-slate-300'
                          : 'rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-500/35 dark:bg-amber-500/10 dark:text-amber-200'
                      }
                    >
                      <p className='leading-relaxed'>
                        <strong
                          className={
                            isActionExpired
                              ? 'text-slate-900 dark:text-slate-200'
                              : 'text-amber-800 dark:text-amber-300'
                          }
                        >
                          Risk:
                        </strong>{' '}
                        {action.riskText}
                      </p>
                      {action.reasonCode && (
                        <p className='mt-1 font-mono text-[11px] opacity-80'>
                          Policy: {formatReasonCode(action.reasonCode)}
                        </p>
                      )}
                    </div>

                    <div className='rounded-md border border-amber-300 bg-amber-50/70 px-3 py-2 text-xs dark:border-amber-500/30 dark:bg-[#070B14]'>
                      <div className='flex items-center justify-between gap-2'>
                        <span className='flex items-center gap-1.5 font-mono font-semibold text-amber-800 dark:text-amber-300'>
                          <Hourglass
                            className='size-3.5'
                            aria-hidden='true'
                          />
                          {formatRemaining(action.deadline, nowMs)}
                        </span>
                        <span className='font-mono text-[11px] text-muted-foreground'>
                          Expires{' '}
                          {new Date(action.deadline).toLocaleTimeString()}
                        </span>
                      </div>
                    </div>

                    <div className='rounded-md border border-slate-200 bg-slate-100/90 p-2.5 text-xs dark:border-[#1E293B] dark:bg-[#070B14]'>
                      <div className='mb-1 flex items-center justify-between gap-2'>
                        <span className='font-medium text-muted-foreground'>
                          Action Digest
                        </span>
                        <Button
                          type='button'
                          variant='ghost'
                          size='sm'
                          onClick={() => handleCopyDigest(action.action_digest)}
                          className='h-6 gap-1 px-1.5 text-[11px] text-sky-700 hover:text-sky-800 dark:text-cyan-300 dark:hover:text-cyan-200'
                        >
                          <Copy className='size-3' aria-hidden='true' />
                          Copy
                        </Button>
                      </div>
                      <code
                        className='block break-all font-mono text-[11px] text-slate-800 dark:text-slate-300'
                        title={action.action_digest}
                      >
                        {action.action_digest}
                      </code>
                    </div>

                    {approveBlockReason && (
                      <p className='rounded-md border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200'>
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
                      className='gap-1.5 border-rose-200 text-rose-700 hover:bg-rose-50 hover:text-rose-800 dark:border-red-500/40 dark:text-red-400 dark:hover:bg-red-500/10 dark:hover:text-red-300'
                    >
                      <X className='size-3.5' aria-hidden='true' />
                      Reject Action
                    </Button>
                    <Button
                      size='sm'
                      disabled={!canApprove}
                      onClick={() => handleApprove(action)}
                      className={
                        canApprove
                          ? 'gap-1.5 bg-emerald-600 font-semibold text-white shadow-sm hover:bg-emerald-700 dark:bg-emerald-500 dark:text-slate-950 dark:hover:bg-emerald-400'
                          : 'gap-1.5'
                      }
                    >
                      {canApprove ? (
                        <Check className='size-3.5' aria-hidden='true' />
                      ) : (
                        <Lock className='size-3.5' aria-hidden='true' />
                      )}
                      {isBusy
                        ? 'Submitting...'
                        : canApprove
                          ? 'Approve Once & Execute'
                          : 'Approve Once'}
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
