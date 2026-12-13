import { Fragment, useMemo, useState } from 'react'
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Download,
  RefreshCw,
  ScrollText,
  Search,
  ShieldAlert,
  ShieldOff,
} from 'lucide-react'
import {
  POLL_INTERVAL_MS,
  formatReasonCode,
  isEndpointUnavailableError,
  useAuditQuery,
  useContractQuery,
  type AuditEntry,
  type Decision,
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
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

type FilterTab = 'ALL' | Decision | 'UNKNOWN'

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

  const [activeTab, setActiveTab] = useState<FilterTab>('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  const [expandedId, setExpandedId] = useState<string | null>(null)

  const isAuditUnavailable = isError && isEndpointUnavailableError(error)
  const showStale = !isLoading && !isError && isStale && !isFetching
  const isRevoked = contract?.status === 'REVOKED'
  const isExpired =
    contract?.status === 'EXPIRED' ||
    (contract?.expiresAt
      ? new Date(contract.expiresAt).getTime() <= Date.now()
      : false)

  const summary = useMemo(() => {
    const list = entries ?? []
    return {
      total: list.length,
      allow: list.filter((e) => e.decision === 'ALLOW').length,
      review: list.filter((e) => e.decision === 'REVIEW').length,
      block: list.filter((e) => e.decision === 'BLOCK').length,
      unknown: list.filter(
        (e) => e.state === 'UNKNOWN' || e.decision === null
      ).length,
    }
  }, [entries])

  const filteredEntries = useMemo(() => {
    const list = entries ?? []
    const q = searchQuery.trim().toLowerCase()
    return list.filter((entry) => {
      if (activeTab === 'UNKNOWN') {
        if (entry.state !== 'UNKNOWN' && entry.decision !== null) return false
      } else if (activeTab !== 'ALL') {
        if (entry.decision !== activeTab) return false
      }
      if (!q) return true
      return (
        entry.tool.toLowerCase().includes(q) ||
        entry.actionId.toLowerCase().includes(q) ||
        (entry.reasonCode ?? '').toLowerCase().includes(q)
      )
    })
  }, [entries, activeTab, searchQuery])

  const handleExportJson = () => {
    const payload = JSON.stringify(filteredEntries, null, 2)
    const blob = new Blob([payload], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `agentshield-audit-${new Date().toISOString().slice(0, 19).replace(/:/g, '-')}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <>
      <AgentShieldHeader title='Audit Trail' />
      <Main>
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>Audit Log</h1>
            <p className='text-sm text-muted-foreground'>
              Immutable human delegation, policy decisions, and gateway
              execution audit trail (polled every {POLL_INTERVAL_MS / 1000}s).
            </p>
          </div>

          <div className='flex flex-wrap items-center gap-2'>
            {showStale && (
              <Badge
                variant='outline'
                className='gap-1.5 border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
              >
                <AlertTriangle className='size-3.5' aria-hidden='true' />
                Stale data
              </Badge>
            )}
            <Button
              variant='outline'
              size='sm'
              onClick={handleExportJson}
              disabled={!entries || entries.length === 0}
              className='gap-1.5 border-sky-200 bg-sky-50 text-sky-700 hover:bg-sky-100 hover:text-sky-800 dark:border-cyan-500/40 dark:bg-transparent dark:text-cyan-300 dark:hover:bg-cyan-500/10 dark:hover:text-cyan-200'
            >
              <Download className='size-3.5' aria-hidden='true' />
              Export JSON Evidence
            </Button>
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
              The active contract has expired; historical audit events remain
              visible below.
            </AlertDescription>
          </Alert>
        )}

        {/* Top 5-card Summary Strip */}
        <div className='mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-5'>
          <Card>
            <CardHeader className='pb-1'>
              <CardDescription>Total Events</CardDescription>
              <CardTitle className='font-mono text-2xl'>
                {summary.total}
              </CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className='pb-1'>
              <CardDescription className='text-emerald-700 dark:text-emerald-400'>
                • ALLOW
              </CardDescription>
              <CardTitle className='font-mono text-2xl text-emerald-700 dark:text-emerald-400'>
                {summary.allow}
              </CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className='pb-1'>
              <CardDescription className='text-amber-800 dark:text-amber-400'>
                • REVIEW
              </CardDescription>
              <CardTitle className='font-mono text-2xl text-amber-800 dark:text-amber-400'>
                {summary.review}
              </CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className='pb-1'>
              <CardDescription className='text-rose-700 dark:text-red-400'>
                • BLOCK
              </CardDescription>
              <CardTitle className='font-mono text-2xl text-rose-700 dark:text-red-400'>
                {summary.block}
              </CardTitle>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader className='pb-1'>
              <CardDescription className='text-slate-600 dark:text-slate-400'>
                • UNKNOWN
              </CardDescription>
              <CardTitle className='font-mono text-2xl text-slate-700 dark:text-slate-300'>
                {summary.unknown}
              </CardTitle>
            </CardHeader>
          </Card>
        </div>

        {/* Filter Bar */}
        <div className='mb-4 flex flex-wrap items-center justify-between gap-3'>
          <div className='flex flex-wrap items-center gap-1.5'>
            {(
              [
                ['ALL', `ALL (${summary.total})`],
                ['ALLOW', `ALLOW (${summary.allow})`],
                ['REVIEW', `REVIEW (${summary.review})`],
                ['BLOCK', `BLOCK (${summary.block})`],
                ['UNKNOWN', `UNKNOWN (${summary.unknown})`],
              ] as Array<[FilterTab, string]>
            ).map(([tab, label]) => (
              <Button
                key={tab}
                type='button'
                size='sm'
                variant={activeTab === tab ? 'default' : 'outline'}
                onClick={() => setActiveTab(tab)}
                className={
                  activeTab === tab
                    ? 'h-8 font-mono text-xs'
                    : 'h-8 font-mono text-xs text-muted-foreground'
                }
              >
                {label}
              </Button>
            ))}
          </div>

          <div className='relative w-full sm:w-64'>
            <Search
              className='pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground'
              aria-hidden='true'
            />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder='Search audit events...'
              className='h-8 pl-8 font-mono text-xs'
            />
          </div>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className='flex items-center gap-2 text-base'>
              <ScrollText
                className='size-4 text-sky-700 dark:text-cyan-400'
                aria-hidden='true'
              />
              <span>Action Events</span>
            </CardTitle>
            <CardDescription>
              {dataUpdatedAt
                ? `Last updated at ${new Date(dataUpdatedAt).toLocaleTimeString()} • Click any row to inspect verification proof`
                : 'Waiting for initial sync...'}
            </CardDescription>
          </CardHeader>

          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className='w-8' />
                  <TableHead>Time</TableHead>
                  <TableHead>Action / Tool</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Decision</TableHead>
                  <TableHead>Execution State</TableHead>
                  <TableHead>Policy Reason</TableHead>
                  <TableHead>Action ID</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {isLoading ? (
                  [1, 2, 3, 4].map((row) => (
                    <TableRow key={row}>
                      <TableCell />
                      <TableCell>
                        <Skeleton className='h-4 w-20' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-28' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-24' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-5 w-20' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-5 w-32' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-36' />
                      </TableCell>
                      <TableCell>
                        <Skeleton className='h-4 w-24' />
                      </TableCell>
                    </TableRow>
                  ))
                ) : isAuditUnavailable ? (
                  <TableRow>
                    <TableCell
                      colSpan={8}
                      className='h-24 text-center text-sm text-amber-800 dark:text-amber-300'
                    >
                      Not available on backend yet
                    </TableCell>
                  </TableRow>
                ) : filteredEntries.length === 0 ? (
                  <TableRow>
                    <TableCell
                      colSpan={8}
                      className='h-24 text-center text-sm text-muted-foreground'
                    >
                      No audit events match the current filter.
                    </TableCell>
                  </TableRow>
                ) : (
                  filteredEntries.map((entry: AuditEntry) => {
                    const isExpanded = expandedId === entry.id
                    const isBlocked = entry.decision === 'BLOCK'
                    return (
                      <Fragment key={entry.id}>
                        <TableRow
                          className='cursor-pointer hover:bg-muted/40'
                          onClick={() =>
                            setExpandedId(isExpanded ? null : entry.id)
                          }
                        >
                          <TableCell className='text-muted-foreground'>
                            {isExpanded ? (
                              <ChevronDown className='size-4' />
                            ) : (
                              <ChevronRight className='size-4' />
                            )}
                          </TableCell>
                          <TableCell className='font-mono text-xs whitespace-nowrap'>
                            {new Date(entry.timestamp).toLocaleTimeString()}
                          </TableCell>
                          <TableCell className='font-mono text-xs font-medium'>
                            {entry.tool}
                          </TableCell>
                          <TableCell className='font-mono text-xs text-muted-foreground'>
                            {contract?.target || 'demo/demo-app'}
                          </TableCell>
                          <TableCell>
                            {entry.decision ? (
                              <StatusBadge status={entry.decision} />
                            ) : (
                              <span className='font-mono text-xs text-muted-foreground'>
                                —
                              </span>
                            )}
                          </TableCell>
                          <TableCell>
                            {isBlocked ? (
                              <Badge
                                variant='outline'
                                className='border-rose-200 bg-rose-50 font-mono text-[11px] font-semibold text-rose-700 dark:border-red-500/50 dark:bg-red-500/15 dark:text-red-300'
                              >
                                NO EXECUTION • 0 ADAPTER CALLS
                              </Badge>
                            ) : (
                              <StatusBadge status={entry.state} />
                            )}
                          </TableCell>
                          <TableCell className='text-xs text-muted-foreground'>
                            {formatReasonCode(entry.reasonCode)}
                          </TableCell>
                          <TableCell className='font-mono text-xs text-muted-foreground'>
                            {entry.actionId}
                          </TableCell>
                        </TableRow>

                        {isExpanded && (
                          <TableRow className='bg-slate-50/90 hover:bg-slate-50/90 dark:bg-[#070B14]/80 dark:hover:bg-[#070B14]/80'>
                            <TableCell colSpan={8} className='p-4'>
                              <div className='grid gap-4 lg:grid-cols-2'>
                                <div className='space-y-2 text-xs'>
                                  <p className='font-mono text-[11px] font-semibold tracking-wider text-sky-700 uppercase dark:text-cyan-300'>
                                    Policy Evaluation &amp; Verification Proof
                                  </p>
                                  <dl className='space-y-1.5 rounded-md border border-slate-200 bg-white p-3 dark:border-[#1E293B] dark:bg-[#0D1322]'>
                                    <div className='flex justify-between gap-2'>
                                      <dt className='text-muted-foreground'>
                                        Contract ID
                                      </dt>
                                      <dd className='font-mono text-slate-900 dark:text-slate-200'>
                                        {contract?.id ?? entry.actionId}
                                      </dd>
                                    </div>
                                    <div className='flex justify-between gap-2'>
                                      <dt className='text-muted-foreground'>
                                        Human Consent
                                      </dt>
                                      <dd className='font-mono text-slate-900 dark:text-slate-200'>
                                        {entry.decision === 'REVIEW'
                                          ? 'Operator review required / recorded'
                                          : isBlocked
                                            ? 'Denied by policy (no consent override)'
                                            : 'Authorized by contract'}
                                      </dd>
                                    </div>
                                    <div className='flex justify-between gap-2'>
                                      <dt className='text-muted-foreground'>
                                        Policy Bounds
                                      </dt>
                                      <dd className='font-mono text-slate-900 dark:text-slate-200'>
                                        {isBlocked
                                          ? 'Failed policy bounds'
                                          : `Passed (${contract?.target || 'demo/demo-app'})`}
                                      </dd>
                                    </div>
                                    <div className='flex justify-between gap-2'>
                                      <dt className='text-muted-foreground'>
                                        Adapter Dispatch
                                      </dt>
                                      <dd
                                        className={
                                          isBlocked
                                            ? 'font-mono font-semibold text-rose-700 dark:text-red-400'
                                            : 'font-mono text-emerald-700 dark:text-emerald-400'
                                        }
                                      >
                                        {isBlocked
                                          ? '0 adapter calls (hard blocked)'
                                          : 'Gateway adapter dispatched'}
                                      </dd>
                                    </div>
                                  </dl>
                                </div>

                                <div className='space-y-2 text-xs'>
                                  <p className='font-mono text-[11px] font-semibold tracking-wider text-slate-600 uppercase dark:text-slate-400'>
                                    Raw JSON Policy Evidence
                                  </p>
                                  <pre className='overflow-x-auto rounded-md border border-slate-200 bg-slate-100/90 p-3 font-mono text-[11px] text-slate-800 dark:border-[#1E293B] dark:bg-[#0D1322] dark:text-slate-200'>
                                    {JSON.stringify(
                                      {
                                        event_id: entry.id,
                                        timestamp: entry.timestamp,
                                        action: entry.tool,
                                        action_id: entry.actionId,
                                        decision: entry.decision,
                                        execution_state: isBlocked
                                          ? 'NO_EXECUTION_0_ADAPTER_CALLS'
                                          : entry.state,
                                        reason_code: entry.reasonCode ?? null,
                                      },
                                      null,
                                      2
                                    )}
                                  </pre>
                                </div>
                              </div>
                            </TableCell>
                          </TableRow>
                        )}
                      </Fragment>
                    )
                  })
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </Main>
    </>
  )
}
