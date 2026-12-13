import { useEffect, useRef, useState } from 'react'
import { Check, Circle, ShieldAlert, ShieldCheck } from 'lucide-react'
import type {
  AuditEntry,
  ContractInfo,
  CouncilStatus,
  ExecutionResponse,
} from '@/lib/api/types'
import { StatusBadge } from '@/components/status-badge'

type StageTone = 'pass' | 'waiting' | 'blocked' | 'neutral' | 'unknown'

export interface GuardRailStage {
  id: 'proposal' | 'policy' | 'approval' | 'claim' | 'dispatch' | 'result'
  label: string
  value: string | null
  reasonCode: string | null
  tone: StageTone
}

export function buildGuardRailStages({
  contract,
  approvalStatus,
  claimEvent,
  execution,
  councilStatus,
  policyReasonCode,
}: {
  contract: ContractInfo | null
  approvalStatus?: string | null
  claimEvent?: AuditEntry | null
  execution?: ExecutionResponse | null
  councilStatus?: CouncilStatus | null
  policyReasonCode?: string | null
}): GuardRailStage[] {
  const decision = contract?.policyDecision ?? null
  const knownClaimEvent = claimEvent?.eventType
  const executionStatus = execution?.status ?? null
  const errorCode = execution?.error?.code ?? null
  const result = execution?.result ?? null
  const rollout = result
    ? [
        ['ready', result.ready],
        ['desired', result.desired],
        ['available', result.available],
        ['updated', result.updated],
      ]
        .filter(([, value]) => typeof value === 'number')
        .map(([name, value]) => `${name} ${String(value)}`)
        .join(' · ')
    : ''

  const approvalTone: StageTone =
    approvalStatus === 'APPROVED'
      ? 'pass'
      : approvalStatus === 'PENDING' || approvalStatus === 'REVIEW'
        ? 'waiting'
        : approvalStatus === 'REJECTED' || approvalStatus === 'REVOKED' || approvalStatus === 'EXPIRED'
          ? 'blocked'
          : contract?.requiresApproval === false
            ? 'pass'
            : 'unknown'

  const dispatchTone: StageTone =
    executionStatus === 'SUCCEEDED'
      ? 'pass'
      : executionStatus === 'PENDING' || executionStatus === 'RUNNING'
        ? 'waiting'
        : executionStatus === 'FAILED' || executionStatus === 'BLOCKED'
          ? 'blocked'
          : executionStatus === 'UNKNOWN'
            ? 'neutral'
            : 'unknown'

  return [
    {
      id: 'proposal',
      label: 'Proposal',
      value: councilStatus ? councilStatus.toUpperCase() : null,
      reasonCode: null,
      tone: councilStatus === 'consensus' ? 'neutral' : councilStatus ? 'waiting' : 'unknown',
    },
    {
      id: 'policy',
      label: 'Policy',
      value: decision,
      reasonCode: policyReasonCode ?? null,
      tone: decision === 'ALLOW' ? 'pass' : decision === 'REVIEW' ? 'waiting' : decision === 'BLOCK' ? 'blocked' : 'unknown',
    },
    {
      id: 'approval',
      label: 'Approval',
      value: approvalStatus ?? (contract?.requiresApproval === false ? 'NOT REQUIRED' : null),
      reasonCode: null,
      tone: approvalTone,
    },
    {
      id: 'claim',
      label: 'Claim',
      value:
        knownClaimEvent === 'AUTHORITY_CLAIMED'
          ? 'CLAIMED'
          : knownClaimEvent === 'AUTHORITY_CLAIM_REJECTED'
            ? 'REFUSED'
            : null,
      reasonCode: claimEvent?.errorCode ?? null,
      tone:
        knownClaimEvent === 'AUTHORITY_CLAIMED'
          ? 'pass'
          : knownClaimEvent === 'AUTHORITY_CLAIM_REJECTED'
            ? 'blocked'
            : 'unknown',
    },
    {
      id: 'dispatch',
      label: 'Dispatch',
      value: executionStatus,
      reasonCode: errorCode,
      tone: dispatchTone,
    },
    {
      id: 'result',
      label: 'Result',
      value: rollout || (executionStatus === 'SUCCEEDED' ? 'SUCCEEDED' : executionStatus),
      reasonCode: errorCode,
      tone: dispatchTone,
    },
  ]
}

function toneClass(tone: StageTone) {
  switch (tone) {
    case 'pass':
      return 'guard-stage--pass'
    case 'waiting':
      return 'guard-stage--waiting'
    case 'blocked':
      return 'guard-stage--blocked'
    case 'neutral':
      return 'guard-stage--neutral'
    default:
      return 'guard-stage--unknown'
  }
}

export function GuardRailStrip(props: Parameters<typeof buildGuardRailStages>[0]) {
  const stages = buildGuardRailStages(props)
  const firstBlocked = stages.find((stage) => stage.tone === 'blocked')
  const blockedExecution = props.execution?.status === 'BLOCKED'

  return (
    <section className='guard-rail glass-card' aria-label='Execution guard rail' data-testid='guard-rail'>
      <div className='guard-rail__stages'>
        {stages.map((stage, index) => {
          const Icon = stage.tone === 'pass' ? Check : stage.tone === 'blocked' ? ShieldAlert : stage.tone === 'waiting' ? ShieldCheck : Circle
          return (
            <div
              key={stage.id}
              className={`guard-stage ${toneClass(stage.tone)} ${firstBlocked?.id === stage.id ? 'guard-stage--stopped' : ''}`}
              title={stage.value ? `${stage.label}: ${stage.value}${stage.reasonCode ? ` · ${stage.reasonCode}` : ''}` : 'not observed'}
              data-stage={stage.id}
              data-state={stage.tone}
            >
              <span className='guard-stage__marker' aria-hidden='true'><Icon /></span>
              <span className='guard-stage__body'>
                <span className='guard-stage__label'>{stage.label}</span>
                <span className='guard-stage__value'>{stage.value ?? 'not observed'}</span>
                {stage.reasonCode && <code className='guard-stage__reason'>{stage.reasonCode}</code>}
              </span>
              {index < stages.length - 1 && <span className='guard-stage__connector' aria-hidden='true' />}
            </div>
          )
        })}
      </div>
      {firstBlocked?.reasonCode && (
        <p className='guard-rail__reason'>Stopped at {firstBlocked.label}: <code>{firstBlocked.reasonCode}</code></p>
      )}
      {blockedExecution && <span className='guard-blocked-chip'><ShieldAlert aria-hidden='true' />Blocked before any cluster call</span>}
    </section>
  )
}

export function DecisionStamp({
  decision,
  reasonCode,
}: {
  decision: 'ALLOW' | 'REVIEW' | 'BLOCK' | null | undefined
  reasonCode?: string | null
}) {
  if (!decision) {
    return <span className='decision-stamp decision-stamp--unknown'><Circle aria-hidden='true' />not observed</span>
  }
  return (
    <span className='decision-stamp' data-decision={decision}>
      <StatusBadge status={decision} />
      <code>{reasonCode ?? 'not observed'}</code>
    </span>
  )
}

export function ChainOfCustodyTimeline({
  entries,
  contractId,
}: {
  entries: AuditEntry[]
  contractId: string | null | undefined
}) {
  const events = entries
    .filter((entry) => entry.contractId === contractId && Boolean(contractId))
    .slice()
    .reverse()

  return (
    <section className='chain-timeline glass-card' aria-label='Chain of custody'>
      <div className='flex items-center justify-between gap-3'>
        <h3 className='text-sm font-semibold'>Chain of custody</h3>
        <span className='font-mono text-xs text-muted-foreground'>{events.length || 'not observed'} events</span>
      </div>
      {events.length === 0 ? (
        <p className='text-sm text-muted-foreground'>not observed</p>
      ) : (
        <ol className='chain-timeline__list'>
          {events.map((entry) => (
            <li className='chain-timeline__item' key={entry.id}>
              <span className='chain-timeline__dot' aria-hidden='true' />
              <div className='min-w-0 flex-1'>
                <div className='flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1'>
                  <strong className='font-mono text-xs'>{entry.eventType ?? entry.tool}</strong>
                  <time className='font-mono text-[11px] text-muted-foreground' dateTime={entry.timestamp}>{entry.timestamp}</time>
                </div>
                <p className='mt-1 text-xs text-muted-foreground'>Requested by {entry.requestedBy ?? 'not observed'}</p>
                <p className='text-xs'>
                  {entry.decision ? `Policy ${entry.decision}` : 'Policy not observed'}
                  {' · '}{entry.approvalStatus ? `Approval ${entry.approvalStatus}` : 'Approval not observed'}
                  {' · '}{entry.executionStatus ? `Execution ${entry.executionStatus}` : 'Execution not observed'}
                </p>
                {entry.errorCode && <code className='mt-1 inline-block font-mono text-[11px] text-destructive'>{entry.errorCode}</code>}
                {entry.reason && <p className='mt-1 break-words text-xs text-muted-foreground'>{entry.reason}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

export function ReplicaPips({
  desired,
  ready,
  available,
}: {
  desired?: number | null
  ready?: number | null
  available?: number | null
}) {
  const counts = [
    ['Desired', desired],
    ['Ready', ready],
    ['Available', available],
  ] as const

  return (
    <div className='replica-pips' aria-label='Replica observations'>
      {counts.map(([label, value]) => (
        <div className='replica-pips__group' key={label}>
          <span className='replica-pips__label'>{label}</span>
          {typeof value === 'number' ? (
            <span className='replica-pips__value'>
              <span className='replica-pips__dots' aria-hidden='true'>
                {Array.from({ length: Math.max(0, Math.min(value, 12)) }, (_, index) => <i key={index} />)}
              </span>
              <ReplicaCount value={value} />
            </span>
          ) : <span className='replica-pips__unknown'>not observed</span>}
        </div>
      ))}
    </div>
  )
}

export function RolloutProgress({
  desired,
  ready,
  updated,
}: {
  desired?: number | null
  ready?: number | null
  updated?: number | null
}) {
  const observed =
    typeof desired === 'number' && desired > 0 &&
    typeof ready === 'number' && typeof updated === 'number'
  if (!observed) {
    return (
      <div className='rollout-progress rollout-progress--unknown' data-testid='rollout-progress'>
        <span>Rollout progress</span><strong>not observed</strong>
      </div>
    )
  }
  const percent = Math.min(100, Math.round((Math.min(ready, updated) / desired) * 100))
  return (
    <div className='rollout-progress' data-testid='rollout-progress'>
      <div className='flex items-center justify-between gap-3 text-xs'>
        <span>Rollout progress</span>
        <span className='font-mono font-semibold'><ReplicaCount value={updated} /> updated · <ReplicaCount value={ready} /> ready · <ReplicaCount value={desired} /> desired · {percent}%</span>
      </div>
      <div className='rollout-progress__track' role='meter' aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label='Rollout progress'>
        <span style={{ width: `${percent}%` }} />
      </div>
    </div>
  )
}

function ReplicaCount({ value }: { value: number }) {
  const previous = useRef(value)
  const [changed, setChanged] = useState(false)

  useEffect(() => {
    if (previous.current === value) return
    previous.current = value
    setChanged(true)
    const timeoutId = window.setTimeout(() => setChanged(false), 240)
    return () => window.clearTimeout(timeoutId)
  }, [value])

  return <strong className={`replica-tick ${changed ? 'replica-tick--changed' : ''}`}>{value}</strong>
}
