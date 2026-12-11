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
import type { ActionState, Decision } from '@/lib/api/types'
import { Badge } from '@/components/ui/badge'

export type StatusBadgeValue = ActionState | Decision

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
      'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
  },
  PENDING: {
    label: 'PENDING',
    icon: Clock,
    className:
      'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300',
  },
  REVIEW: {
    label: 'REVIEW',
    icon: Clock,
    className:
      'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-300',
  },
  APPROVED: {
    label: 'APPROVED',
    icon: Check,
    className:
      'border-sky-500/40 bg-sky-500/15 text-sky-800 dark:text-sky-300',
  },
  REJECTED: {
    label: 'REJECTED',
    icon: XCircle,
    className:
      'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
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
  RUNNING: {
    label: 'RUNNING',
    icon: Loader2,
    className:
      'border-indigo-500/40 bg-indigo-500/15 text-indigo-800 dark:text-indigo-300',
    spin: true,
  },
  EXECUTING: {
    label: 'EXECUTING',
    icon: Loader2,
    className:
      'border-indigo-500/40 bg-indigo-500/15 text-indigo-800 dark:text-indigo-300',
    spin: true,
  },
  SUCCEEDED: {
    label: 'SUCCEEDED',
    icon: CheckCircle2,
    className:
      'border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
  },
  FAILED: {
    label: 'FAILED',
    icon: XCircle,
    className:
      'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
  },
  BLOCKED: {
    label: 'BLOCKED',
    icon: Ban,
    className:
      'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
  },
  UNKNOWN: {
    label: 'UNKNOWN',
    icon: HelpCircle,
    className:
      'border-zinc-500/40 bg-zinc-500/15 text-zinc-700 dark:text-zinc-300',
  },
  ALLOW: {
    label: 'ALLOW',
    icon: ShieldCheck,
    className:
      'border-emerald-500/40 bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
  },
  BLOCK: {
    label: 'BLOCK',
    icon: Ban,
    className:
      'border-red-500/40 bg-red-500/15 text-red-800 dark:text-red-300',
  },
}

interface StatusBadgeProps {
  status: StatusBadgeValue
  className?: string
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const config = STATUS_MAP[status] ?? STATUS_MAP.UNKNOWN
  const Icon = config.icon

  return (
    <Badge
      variant='outline'
      className={cn('gap-1.5 font-mono text-xs font-medium', config.className, className)}
      aria-label={`Status: ${config.label}`}
    >
      <Icon
        className={cn('size-3.5 shrink-0', config.spin && 'animate-spin')}
        aria-hidden='true'
      />
      <span>{config.label}</span>
    </Badge>
  )
}
