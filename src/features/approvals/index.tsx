import { useRef, useState } from 'react'
import { Check, Clock, ShieldAlert, X } from 'lucide-react'
import { toast } from 'sonner'
import {
  useApprovalsQuery,
  useApproveActionMutation,
  useRejectActionMutation,
  type ApprovalAction,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { StatusBadge } from '@/components/status-badge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
  const { data: approvals, isLoading, isError, error, refetch } = useApprovalsQuery()
  const approveMutation = useApproveActionMutation()
  const rejectMutation = useRejectActionMutation()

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

  const handleApprove = (action: ApprovalAction) => {
    if (inFlightRef.current.has(action.id) || action.state !== 'REVIEW') return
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
          toast.success(`Action ${action.id} queued (${res.state})`)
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

  const handleReject = (action: ApprovalAction) => {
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
          toast.info(`Action ${action.id} rejected`)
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
        <div className='mb-6'>
          <h1 className='text-2xl font-bold tracking-tight'>
            Pending Approvals
          </h1>
          <p className='text-sm text-muted-foreground'>
            Review tool calls, normalized arguments, risk, and digest before approving once or rejecting.
          </p>
        </div>

        {isError && (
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
        ) : !approvals || approvals.length === 0 ? (
          <Card>
            <CardContent className='flex flex-col items-center justify-center py-12 text-center'>
              <ShieldAlert className='mb-2 size-8 text-muted-foreground' aria-hidden='true' />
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
              const canAct = action.state === 'REVIEW' && !isBusy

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
                  </CardContent>

                  <CardFooter className='flex justify-end gap-2 border-t pt-4'>
                    <Button
                      variant='outline'
                      size='sm'
                      disabled={!canAct}
                      onClick={() => handleReject(action)}
                      className='gap-1.5'
                    >
                      <X className='size-3.5' aria-hidden='true' />
                      Reject
                    </Button>
                    <Button
                      size='sm'
                      disabled={!canAct}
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
      </Main>
    </>
  )
}
