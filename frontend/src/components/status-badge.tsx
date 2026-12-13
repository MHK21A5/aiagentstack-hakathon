import {
  Ban,
  Check,
  CheckCircle2,
  Clock,
  HelpCircle,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import type { ActionState, ContractStatus, Decision, RunState } from '@/lib/api/types'
import { Badge } from '@/components/ui/badge'

export type StatusBadgeValue = ActionState | ContractStatus | Decision | RunState

interface StatusStyle {
  label: string
  icon: LucideIcon
  className: string
  spin?: boolean
}

const STATUS_MAP: Record<StatusBadgeValue, StatusStyle> = {
  NOT_STARTED: {
    label: 'NOT_STARTED',
    icon: Clock,
    className:
      'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
  },
  PENDING: {
    label: 'PENDING',
    icon: Clock,
    className:
      'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
  },
  REVIEW: {
    label: 'REVIEW',
    icon: Clock,
    className:
      'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
  },
  WAITING_APPROVAL: {
    label: 'WAITING_APPROVAL',
    icon: Clock,
    className:
      'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
  },
  PENDING_APPROVAL: {
    label: 'PENDING_APPROVAL',
    icon: Clock,
    className:
      'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
  },
  PAUSED: {
    label: 'PAUSED',
    icon: Clock,
    className:
      'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-400',
  },
  ACTIVE: {
    label: 'ACTIVE',
    icon: ShieldCheck,
    className:
      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
  },
  DRAFT: {
    label: 'DRAFT',
    icon: Clock,
    className:
      'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
  },
  STOPPED: {
    label: 'STOPPED',
    icon: Ban,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  REVOKING: {
    label: 'REVOKING',
    icon: ShieldAlert,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  APPROVED: {
    label: 'APPROVED',
    icon: Check,
    className:
      'border-sky-200 bg-sky-50 text-sky-700 dark:border-cyan-500/30 dark:bg-cyan-500/15 dark:text-cyan-400',
  },
  REJECTED: {
    label: 'REJECTED',
    icon: XCircle,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  REVOKED: {
    label: 'REVOKED',
    icon: ShieldOff,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  EXPIRED: {
    label: 'EXPIRED',
    icon: ShieldAlert,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  RUNNING: {
    label: 'RUNNING',
    icon: Loader2,
    className:
      'border-sky-200 bg-sky-50 text-sky-700 dark:border-cyan-500/30 dark:bg-cyan-500/15 dark:text-cyan-400',
    spin: true,
  },
  EXECUTING: {
    label: 'EXECUTING',
    icon: Loader2,
    className:
      'border-sky-200 bg-sky-50 text-sky-700 dark:border-cyan-500/30 dark:bg-cyan-500/15 dark:text-cyan-400',
  },
  SUCCEEDED: {
    label: 'SUCCEEDED',
    icon: CheckCircle2,
    className:
      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
  },
  FAILED: {
    label: 'FAILED',
    icon: XCircle,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  BLOCKED: {
    label: 'BLOCKED',
    icon: Ban,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
  UNKNOWN: {
    label: 'UNKNOWN',
    icon: HelpCircle,
    className:
      'border-slate-200 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300',
  },
  ALLOW: {
    label: 'ALLOW',
    icon: ShieldCheck,
    className:
      'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-400',
  },
  BLOCK: {
    label: 'BLOCK',
    icon: Ban,
    className:
      'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-400',
  },
}

interface StatusBadgeProps {
  status: StatusBadgeValue
  className?: string
  ariaLabel?: string
  icon?: LucideIcon
}

export function StatusBadge({ status, className, ariaLabel, icon }: StatusBadgeProps) {
  const config = STATUS_MAP[status] ?? STATUS_MAP.UNKNOWN
  const Icon = icon ?? config.icon

  return (
    <Badge
      variant='outline'
      className={cn(
        'status-pill gap-1.5 font-mono text-[0.68rem] font-semibold tracking-[0.035em]',
        className
      )}
      data-status={config.label}
      aria-label={ariaLabel ?? `Status: ${config.label}`}
    >
      <Icon
        className={cn('size-3.5 shrink-0', config.spin && 'status-dot-running')}
        aria-hidden='true'
      />
      <span>{config.label}</span>
    </Badge>
  )
}
