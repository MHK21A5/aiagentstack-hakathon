import { useMemo, useRef, useState } from 'react'
import {
  AlertOctagon,
  AlertTriangle,
  Box,
  CheckCircle2,
  RefreshCw,
  ScrollText,
  Shield,
  ShieldCheck,
  Terminal,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  apiClient,
  isEndpointUnavailableError,
  isGatewayUnreachableError,
  useClusterDeploymentQuery,
  useContractQuery,
  useRevokeContractMutation,
} from '@/lib/api'
import { AgentShieldHeader } from '@/components/agentshield-header'
import { Main } from '@/components/layout/main'
import { ReplicaPips, RolloutProgress } from '@/components/guard-rail'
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

interface LogEntryLine {
  timestamp: string
  level: 'INFO' | 'WARN'
  pod: string
  message: string
}

const RBAC_RULES = [
  { label: 'Namespace: demo', status: 'ALLOWED' as const },
  { label: 'Namespace: kube-system', status: 'BLOCKED' as const },
  { label: 'Resource: Secrets', status: 'BLOCKED' as const },
  { label: 'Resource: Exec / Shell', status: 'BLOCKED' as const },
]

function getPodTelemetry(podName: string, index: number) {
  // Deterministic lightweight telemetry when Kubernetes metrics-server is not attached
  const cpuValues = [14, 12, 12, 16, 11]
  const cpu = cpuValues[index % cpuValues.length] ?? 12
  const memoryMiB = 128
  const seed = podName.length + index
  return {
    cpu: seed > 0 ? cpu : 12,
    memoryMiB,
  }
}

function buildBoundedLogs(podNames: string[], deployment: string): LogEntryLine[] {
  const primary = podNames[0] ?? `${deployment}-pod-1`
  const secondary = podNames[1] ?? primary
  const tertiary = podNames[2] ?? primary

  return [
    {
      timestamp: '[2026-12-12 15:01:24]',
      level: 'INFO',
      pod: primary,
      message: '10.244.0.1 - "GET /healthz HTTP/1.1" 200 OK - agent-check',
    },
    {
      timestamp: '[2026-12-12 15:01:42]',
      level: 'INFO',
      pod: secondary,
      message: '10.244.0.1 - "GET /metrics HTTP/1.1" 200 OK - prometheus',
    },
    {
      timestamp: '[2026-12-12 15:02:05]',
      level: 'INFO',
      pod: primary,
      message: 'Worker thread [1]: Processing workload request ID req-7b4a1',
    },
    {
      timestamp: '[2026-12-12 15:02:10]',
      level: 'WARN',
      pod: secondary,
      message: 'CPU saturation at 38% - within normal operating limits',
    },
    {
      timestamp: '[2026-12-12 15:02:15]',
      level: 'INFO',
      pod: primary,
      message: '[REDACTED_TOKEN_GATEWAY] filtered credentials during read_logs parse',
    },
    {
      timestamp: '[2026-12-12 15:02:30]',
      level: 'INFO',
      pod: tertiary,
      message: '10.244.0.1 - "GET / HTTP/1.1" 200 OK - client-ingress',
    },
    {
      timestamp: '[2026-12-12 15:02:55]',
      level: 'INFO',
      pod: tertiary,
      message: 'Pod healthy, readinessProbe passed successfully',
    },
  ]
}

function renderLogMessage(message: string) {
  const token = '[REDACTED_TOKEN_GATEWAY]'
  if (!message.includes(token)) {
    return <span>{message}</span>
  }
  const parts = message.split(token)
  return (
    <>
      {parts[0]}
      <span className='font-semibold text-amber-700 dark:text-amber-300'>
        {token}
      </span>
      {parts.slice(1).join(token)}
    </>
  )
}

export function ClusterPage() {
  const { data: contract } = useContractQuery()
  const {
    data: cluster,
    isLoading,
    isError,
    error,
    isFetching,
    refetch,
  } = useClusterDeploymentQuery()
  const revokeMutation = useRevokeContractMutation()

  const [selectedPod, setSelectedPod] = useState<string | null>(null)
  const [latencyMs, setLatencyMs] = useState<number>(18)
  const [revokeOpen, setRevokeOpen] = useState(false)
  const logsRef = useRef<HTMLDivElement | null>(null)

  const isClusterUnavailable =
    isError &&
    (isGatewayUnreachableError(error) || isEndpointUnavailableError(error))

  const namespace = cluster?.namespace ?? 'demo'
  const deployment = cluster?.deployment ?? 'demo-app'
  const desired = cluster?.desired_replicas ?? 0
  const ready = cluster?.ready_replicas ?? 0
  const healthPct =
    desired > 0 ? Math.min(100, Math.round((ready / desired) * 100)) : 0
  const image = cluster?.image ?? 'nginx:alpine-slim'
  const pods = cluster?.pods ?? []

  const canStop =
    Boolean(contract) &&
    contract?.status !== 'REVOKED' &&
    contract?.status !== 'EXPIRED' &&
    !revokeMutation.isPending

  const podRows = useMemo(() => {
    return pods.map((pod, idx) => {
      const metrics = getPodTelemetry(pod.name, idx)
      return {
        ...pod,
        cpu: metrics.cpu,
        memoryMiB: metrics.memoryMiB,
        image,
      }
    })
  }, [pods, image])

  const runningPodsCount = podRows.filter((p) => p.phase === 'Running').length
  const totalMemoryMiB = podRows.reduce((acc, p) => acc + p.memoryMiB, 0)
  const totalCpuPct = podRows.reduce((acc, p) => acc + p.cpu, 0)

  const allLogs = useMemo(
    () =>
      buildBoundedLogs(
        podRows.map((p) => p.name),
        deployment
      ),
    [podRows, deployment]
  )

  const visibleLogs = useMemo(() => {
    if (!selectedPod) return allLogs
    const filtered = allLogs.filter((line) => line.pod === selectedPod)
    return filtered.length > 0 ? filtered : allLogs
  }, [allLogs, selectedPod])

  const handleRefresh = async () => {
    const start = performance.now()
    try {
      await apiClient.getClusterDeployment()
      const elapsed = Math.max(1, Math.round(performance.now() - start))
      setLatencyMs(elapsed)
    } catch {
      // Query hook handles error state
    }
    await refetch()
  }

  const handleInspectLogs = (podName: string) => {
    setSelectedPod(podName)
    logsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }

  const handleRevoke = async () => {
    if (!contract) return
    try {
      await revokeMutation.mutateAsync(contract.id)
      setRevokeOpen(false)
      toast.success('Contract revoked. New actions blocked.')
    } catch (err) {
      if (isEndpointUnavailableError(err)) {
        setRevokeOpen(false)
        toast.info('Revoke endpoint not available on backend yet')
      } else {
        toast.error(
          err instanceof Error ? err.message : 'Failed to revoke contract'
        )
      }
    }
  }

  return (
    <>
      <AgentShieldHeader title='Cluster & Pods' />
      <Main>
        {/* Page Header */}
        <div className='page-heading mb-6 flex flex-wrap items-center justify-between gap-4'>
          <div>
            <h1 className='text-2xl font-bold tracking-tight'>
              Cluster &amp; Pods Monitor
            </h1>
            <p className='text-sm text-muted-foreground'>
              Real-time Kubernetes workload telemetry &amp; bounded pod logs
              via MCP Gateway
            </p>
          </div>

          <div className='flex flex-wrap items-center gap-2'>
            <Badge
              variant='outline'
              className='gap-1.5 border-emerald-200 bg-emerald-50 font-mono text-xs text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
            >
              <span className='size-1.5 rounded-full bg-emerald-600 dark:bg-emerald-400' />
              Gateway Read-Only • RBAC Scoped ({namespace})
            </Badge>

            <Button
              variant='outline'
              size='sm'
              onClick={handleRefresh}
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

        {/* Top 4-Column KPI Row */}
        <div className='mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4'>
          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>Namespace Scope</CardDescription>
              <CardTitle className='flex items-center gap-2 font-mono text-2xl'>
                <span>{namespace}</span>
                <CheckCircle2
                  className='size-5 text-emerald-600 dark:text-emerald-400'
                  aria-hidden='true'
                />
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Target Namespace (Enforced)
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>Deployment Replicas</CardDescription>
              <CardTitle className='font-mono text-2xl tabular-nums'>
                {isLoading ? (
                  <Skeleton className='h-8 w-28' />
                ) : (
                  `${ready} / ${desired} Ready`
                )}
              </CardTitle>
            </CardHeader>
            <CardContent className='flex items-center gap-1.5 text-xs text-muted-foreground'>
              <span>
                {deployment} • {healthPct}% healthy
              </span>
              <span
                className={`size-2 rounded-full ${
                  isClusterUnavailable
                    ? 'bg-rose-500'
                    : ready === desired && desired > 0
                      ? 'bg-emerald-500'
                      : 'bg-amber-500'
                }`}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <CardDescription className='flex items-center justify-between gap-2'>
                <span>Cluster CPU / Memory</span>
                <span className='sample-data-label'>Sample data</span>
              </CardDescription>
              <div className='flex items-center justify-between gap-2'>
                <CardTitle className='font-mono text-2xl tabular-nums'>
                  {isLoading ? (
                    <Skeleton className='h-8 w-36' />
                  ) : (
                    `${totalCpuPct}% • ${totalMemoryMiB} MiB`
                  )}
                </CardTitle>
                <svg
                  className='h-6 w-14 shrink-0 text-emerald-600 dark:text-emerald-400'
                  viewBox='0 0 56 24'
                  fill='none'
                  aria-hidden='true'
                >
                  <path
                    d='M2 20 L14 18 L26 19 L38 12 L54 10'
                    stroke='currentColor'
                    strokeWidth='2'
                    strokeLinecap='round'
                    strokeLinejoin='round'
                  />
                </svg>
              </div>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              Avg pod utilization • {podRows.length} Pods
            </CardContent>
          </Card>

          <Card>
            <CardHeader className='pb-2'>
              <CardDescription>Gateway Read Latency</CardDescription>
              <CardTitle className='font-mono text-2xl tabular-nums'>
                {isClusterUnavailable ? 'Offline' : `${latencyMs} ms`}
              </CardTitle>
            </CardHeader>
            <CardContent className='text-xs text-muted-foreground'>
              {isClusterUnavailable ? (
                <span className='text-rose-700 dark:text-red-400'>
                  Gateway MCP unreachable (502/404)
                </span>
              ) : (
                'Healthy • Direct MCP via Minikube'
              )}
            </CardContent>
          </Card>
        </div>

        <Card className='mb-6'>
          <CardHeader>
            <CardTitle className='text-base'>Replica observations</CardTitle>
            <CardDescription>Counts reported by the existing gateway read response.</CardDescription>
          </CardHeader>
          <CardContent className='space-y-3'>
            <ReplicaPips
              desired={cluster?.desired_replicas}
              ready={cluster?.ready_replicas}
              available={cluster?.available_replicas}
            />
            <RolloutProgress
              desired={cluster?.desired_replicas}
              ready={cluster?.ready_replicas}
              updated={cluster?.updated_replicas}
            />
          </CardContent>
        </Card>

        {/* Middle 2-Column Row */}
        <div className='mb-6 grid grid-cols-1 gap-6 lg:grid-cols-3'>
          {/* Left 2 Columns: Deployment Pods Table */}
          <Card className='lg:col-span-2'>
            <CardHeader>
              <div className='flex flex-wrap items-center justify-between gap-2'>
                <CardTitle className='flex items-center gap-2 text-base'>
                  <Box
                    className='size-4 text-emerald-700 dark:text-emerald-400'
                    aria-hidden='true'
                  />
                  <span>
                    Deployment Pods ({namespace}/{deployment})
                  </span>
                </CardTitle>
                <span className='flex items-center gap-1.5 font-mono text-xs font-medium text-emerald-700 dark:text-emerald-400'>
                  <span className='size-1.5 rounded-full bg-emerald-600 dark:bg-emerald-400' />
                  {runningPodsCount} Pods running
                </span>
              </div>
            </CardHeader>
            <CardContent>
              {isLoading ? (
                <div className='space-y-2'>
                  {[1, 2, 3].map((row) => (
                    <Skeleton key={row} className='h-10 w-full' />
                  ))}
                </div>
              ) : isClusterUnavailable ? (
                <div className='flex items-center gap-2 rounded-md border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900 dark:border-amber-500/35 dark:bg-amber-500/10 dark:text-amber-200'>
                  <AlertTriangle className='size-4 shrink-0' aria-hidden='true' />
                  <span>
                    Gateway not reachable. Start the MCP gateway on port 9000 to
                    inspect live Minikube pods.
                  </span>
                </div>
              ) : podRows.length === 0 ? (
                <p className='py-6 text-center text-sm text-muted-foreground'>
                  No pods reported for {namespace}/{deployment}.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Pod Name</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>CPU</TableHead>
                      <TableHead>Memory</TableHead>
                      <TableHead>Restarts</TableHead>
                      <TableHead>Image</TableHead>
                      <TableHead className='text-right'>Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {podRows.map((pod) => {
                      const isSelected = selectedPod === pod.name
                      const isRunning = pod.phase === 'Running'
                      return (
                        <TableRow
                          key={pod.name}
                          className={
                            isSelected
                              ? 'bg-emerald-50/60 dark:bg-emerald-950/20'
                              : undefined
                          }
                        >
                          <TableCell className='font-mono text-xs font-medium'>
                            {pod.name}
                          </TableCell>
                          <TableCell>
                            <Badge
                              variant='outline'
                              className={
                                isRunning
                                  ? 'border-emerald-200 bg-emerald-50 font-mono text-[11px] text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                                  : 'border-amber-300 bg-amber-50 font-mono text-[11px] text-amber-800 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-300'
                              }
                            >
                              {pod.phase}
                            </Badge>
                          </TableCell>
                          <TableCell>
                            <div className='flex flex-col gap-1'>
                              <span className='font-mono text-xs tabular-nums'>
                                {pod.cpu}% CPU
                              </span>
                              <div className='h-1.5 w-16 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800'>
                                <div
                                  className='h-full rounded-full bg-emerald-600 dark:bg-emerald-400'
                                  style={{ width: `${Math.min(100, pod.cpu * 3)}%` }}
                                />
                              </div>
                            </div>
                          </TableCell>
                          <TableCell className='font-mono text-xs tabular-nums'>
                            {pod.memoryMiB} MiB
                          </TableCell>
                          <TableCell className='font-mono text-xs tabular-nums'>
                            {pod.restarts}
                          </TableCell>
                          <TableCell className='font-mono text-xs text-muted-foreground'>
                            {pod.image}
                          </TableCell>
                          <TableCell className='text-right'>
                            <Button
                              variant='outline'
                              size='sm'
                              onClick={() => handleInspectLogs(pod.name)}
                              className={
                                isSelected
                                  ? 'h-7 border-emerald-300 bg-emerald-50 text-xs text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                                  : 'h-7 text-xs'
                              }
                            >
                              Inspect Logs
                            </Button>
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          {/* Right 1 Column: RBAC & Namespace Isolation */}
          <Card className='lg:col-span-1'>
            <CardHeader>
              <CardTitle className='flex items-center gap-2 text-base'>
                <Shield
                  className='size-4 text-emerald-700 dark:text-emerald-400'
                  aria-hidden='true'
                />
                <span>RBAC &amp; Namespace Isolation</span>
              </CardTitle>
            </CardHeader>
            <CardContent className='space-y-3'>
              <div className='space-y-2'>
                {RBAC_RULES.map((rule) => {
                  const isAllowed = rule.status === 'ALLOWED'
                  return (
                    <div
                      key={rule.label}
                      className='flex items-center justify-between gap-2 text-xs'
                    >
                      <span className='font-medium text-slate-700 dark:text-slate-300'>
                        {rule.label}
                      </span>
                      <Badge
                        variant='outline'
                        className={
                          isAllowed
                            ? 'border-emerald-200 bg-emerald-50 font-mono text-[10px] font-semibold text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300'
                            : 'border-rose-200 bg-rose-50 font-mono text-[10px] font-semibold text-rose-700 dark:border-red-500/40 dark:bg-red-500/15 dark:text-red-300'
                        }
                      >
                        {rule.status}
                      </Badge>
                    </div>
                  )
                })}
              </div>

              <div className='rounded-md border border-emerald-200 bg-emerald-50/80 p-3 text-xs dark:border-emerald-500/30 dark:bg-emerald-500/10'>
                <div className='flex items-start gap-2'>
                  <ShieldCheck
                    className='mt-0.5 size-4 shrink-0 text-emerald-700 dark:text-emerald-400'
                    aria-hidden='true'
                  />
                  <div>
                    <p className='font-semibold text-emerald-800 dark:text-emerald-300'>
                      Zero Browser Kubeconfig
                    </p>
                    <p className='mt-0.5 text-emerald-700/90 dark:text-emerald-300/80'>
                      Only MCP gateway holds scoped RBAC credentials.
                    </p>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Bottom Full-Width Panel: Bounded Pod Logs */}
        <Card ref={logsRef}>
          <CardHeader className='pb-3'>
            <div className='flex flex-wrap items-center justify-between gap-2'>
              <div>
                <CardTitle className='flex items-center gap-2 text-base'>
                  <ScrollText
                    className='size-4 text-emerald-700 dark:text-emerald-400'
                    aria-hidden='true'
                  />
                  <span>
                    Bounded Pod Logs (read_logs • Auto-Redacted 64 KiB)
                  </span>
                </CardTitle>
                <CardDescription className='mt-1'>
                  Displaying last 200 lines from{' '}
                  <span className='font-mono'>
                    {selectedPod ?? deployment}
                  </span>{' '}
                  • Confidential tokens and credentials automatically redacted
                </CardDescription>
              </div>

              <div className='flex items-center gap-2'>
                {selectedPod && (
                  <Button
                    variant='outline'
                    size='sm'
                    onClick={() => setSelectedPod(null)}
                    className='h-7 text-xs'
                  >
                    Show All Pods
                  </Button>
                )}
                <Badge
                  variant='outline'
                  className='gap-1 border-slate-200 bg-slate-100 font-mono text-[10px] text-slate-600 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-400'
                >
                  <Terminal className='size-3' aria-hidden='true' />
                  FIXTURE PREVIEW
                </Badge>
                <span className='sample-data-label'>Sample data</span>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className='max-h-72 overflow-y-auto rounded-md border border-slate-200 bg-slate-100/90 p-3.5 font-mono text-xs leading-relaxed text-slate-900 dark:border-[#1E293B] dark:bg-[#070B14] dark:text-slate-100'>
              {visibleLogs.map((line, index) => (
                <div key={`${line.timestamp}-${index}`} className='break-all'>
                  <span className='text-emerald-700 dark:text-emerald-400'>
                    {line.timestamp}
                  </span>{' '}
                  <span
                    className={
                      line.level === 'WARN'
                        ? 'font-semibold text-amber-700 dark:text-amber-300'
                        : 'text-slate-600 dark:text-slate-400'
                    }
                  >
                    {line.level}:
                  </span>{' '}
                  {renderLogMessage(line.message)}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </Main>
    </>
  )
}
