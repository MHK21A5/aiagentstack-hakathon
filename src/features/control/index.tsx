import { useEffect, useState } from 'react'
import {
  Activity,
  AlertOctagon,
  Clock,
  PauseCircle,
  PlayCircle,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  StopCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  useContractQuery,
  useRevokeContractMutation,
  type ContractStatus,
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
import {
  Card,
  CardContent,
  CardDescription,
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
    PENDING: {
      label: 'PENDING',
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
  }
  const cfg = map[status] ?? map.EXPIRED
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

function RunStateBadge({ state }: { state: RunState }) {
  const map: Record<
    RunState,
    { label: string; icon: typeof PlayCircle; className: string }
  > = {
    RUNNING: {
      label: 'RUNNING',
      icon: PlayCircle,
      className:
        'border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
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
  }
  const cfg = map[state] ?? map.STOPPED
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

export function ControlPage() {
  const { data: contract, isLoading, isError, error, refetch } = useContractQuery()
  const revokeMutation = useRevokeContractMutation()
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [confirmOpen, setConfirmOpen] = useState(false)

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  const handleRevoke = () => {
    revokeMutation.mutate(undefined, {
      onSuccess: () => {
        setConfirmOpen(false)
        toast.warning('Contract revoked. In-flight work may still complete.')
      },
      onError: (err) => {
        toast.error(
          err instanceof Error ? err.message : 'Failed to revoke contract'
        )
      },
    })
  }

  const isRevokedOrStopped =
    contract?.status === 'REVOKED' || contract?.runState === 'STOPPED'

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

          <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
            <AlertDialogTrigger asChild>
              <Button
                variant='destructive'
                size='lg'
                disabled={
                  isLoading || isRevokedOrStopped || revokeMutation.isPending
                }
                className='gap-2 font-semibold'
              >
                <AlertOctagon className='size-4' aria-hidden='true' />
                {isRevokedOrStopped ? 'Contract Revoked' : 'STOP / Revoke'}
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
                  {revokeMutation.isPending ? 'Revoking...' : 'Confirm STOP / Revoke'}
                </AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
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

        <div className='grid gap-4 md:grid-cols-3'>
          <Card>
            <CardHeader>
              <CardDescription>Contract Status</CardDescription>
              <CardTitle className='text-lg'>
                {isLoading ? (
                  <Skeleton className='h-6 w-28' />
                ) : contract ? (
                  <ContractStatusBadge status={contract.status} />
                ) : null}
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              {contract ? (
                <span>
                  Contract ID: <code className='font-mono'>{contract.id}</code>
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
                ) : contract?.status === 'REVOKED' ? (
                  'Revoked'
                ) : contract ? (
                  formatCountdown(contract.expiresAt, nowMs)
                ) : (
                  '--:--'
                )}
              </CardTitle>
            </CardHeader>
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
          </Card>

          <Card>
            <CardHeader>
              <CardDescription>Run State</CardDescription>
              <CardTitle className='text-lg'>
                {isLoading ? (
                  <Skeleton className='h-6 w-28' />
                ) : contract ? (
                  <RunStateBadge state={contract.runState} />
                ) : null}
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              {contract ? (
                <span>
                  Target: <code className='font-mono'>{contract.target}</code>
                </span>
              ) : (
                <Skeleton className='h-4 w-32' />
              )}
            </CardContent>
          </Card>
        </div>
      </Main>
    </>
  )
}
