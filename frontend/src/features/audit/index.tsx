import {
  AlertTriangle,
  RefreshCw,
  ScrollText,
  ShieldAlert,
  ShieldOff,
} from 'lucide-react'
import {
  POLL_INTERVAL_MS,
  formatReasonCode,
  isEndpointUnavailableError,
  useAuditQuery,
  useContractQuery,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { StatusBadge } from '@/components/status-badge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

export function AuditPage() {
  const {
    data: entries,
    isLoading,
    isError,
    error,
    isStale,
    isFetching,
    dataUpdatedAt,
    refetch,
  } = useAuditQuery()
  const { data: contract } = useContractQuery()

  const isAuditUnavailable = isError && isEndpointUnavailableError(error)
  const showStale = !isLoading && !isError && isStale && !isFetching
  const isRevoked = contract?.status === 'REVOKED'
  const isExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= Date.now()
      : false)

  return (
    <>
      <AgentShieldHeader title='Audit' />
      <Main>
        <div className='mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>Audit Log</h1>
            <p className='text-sm text-muted-foreground'>
              Polled every {POLL_INTERVAL_MS / 1000}s for policy decisions and action states.
            </p>
          </div>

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

        {isError && !isAuditUnavailable && (
          <Alert variant='destructive' className='mb-6'>
            <AlertTitle>Failed to load audit log</AlertTitle>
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
              Audit log remains read-only after contract revocation.
            </AlertDescription>
          </Alert>
        )}

        {!isRevoked && isExpired && (
          <Alert variant='destructive' className='mb-6'>
            <ShieldAlert className='size-4' aria-hidden='true' />
            <AlertTitle>Contract Expired</AlertTitle>
            <AlertDescription>
              The active contract has expired; historical audit events remain visible below.
            </AlertDescription>
          </Alert>
        )}

        <Card>
          <CardHeader>
            <CardTitle className='flex items-center gap-2 text-base'>
              <ScrollText className='size-4' aria-hidden='true' />
              <span>Action Events</span>
            </CardTitle>
            <CardDescription>
              {dataUpdatedAt
                ? `Last updated at ${new Date(dataUpdatedAt).toLocaleTimeString()}`
                : 'Waiting for initial sync...'}
            </CardDescription>
          </CardHeader>

          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Time</TableHead>
                  <TableHead>Tool</TableHead>
                  <TableHead>Decision</TableHead>
                  <TableHead>State</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead>Action ID</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {isLoading ? (
                  [1, 2, 3, 4].map((row) => (
                    <TableRow key={row}>
                      <TableCell>
                        <Skeleton className='h-4 w-24' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-32' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-5 w-20' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-5 w-24' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-36' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-28' />
                      </TableCell>
                    </TableRow>
                  ))
                ) : isAuditUnavailable ? (
                  <TableRow>
                    <TableCell
                      colSpan={6}
                      className='h-24 text-center text-sm text-amber-800 dark:text-amber-300'
                    >
                      Not available on backend yet
                    </TableCell>
                  </TableRow>
                ) : !entries || entries.length === 0 ? (
                  <TableRow>
                    <TableCell
                      colSpan={6}
                      className='h-24 text-center text-sm text-muted-foreground'
                    >
                      No audit events recorded yet.
                    </TableCell>
                  </TableRow>
                ) : (
                  entries.map((entry) => (
                    <TableRow key={entry.id}>
                      <TableCell className='font-mono text-xs whitespace-nowrap'>
                        {new Date(entry.timestamp).toLocaleTimeString()}
                      </TableCell>
                      <TableCell className='font-mono text-xs font-medium'>
                        {entry.tool}
                      </TableCell>
                      <TableCell>
                        {entry.decision ? (
                          <StatusBadge status={entry.decision} />
                        ) : (
                          <span className='text-muted-foreground'>—</span>
                        )}
                      </TableCell>
                      <TableCell>
                        <StatusBadge status={entry.state} />
                      </TableCell>
                      <TableCell className='text-xs text-muted-foreground'>
                        {formatReasonCode(entry.reasonCode)}
                      </TableCell>
                      <TableCell className='font-mono text-xs text-muted-foreground'>
                        {entry.actionId}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </Main>
    </>
  )
}
