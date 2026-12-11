// TODO: confirm with Habib
export const REASON_CODE_LABELS: Record<string, string> = {
  POLICY_ALLOW_READ_ONLY: 'Allowed by policy (read-only tool)',
  POLICY_REQUIRES_OPERATOR_APPROVAL: 'Requires single-use operator approval',
  OPERATOR_APPROVED_ONCE: 'Approved once by operator (queued)',
  OPERATOR_REJECTED: 'Rejected by operator',
  TOOL_NOT_IN_CONTRACT: 'Blocked: tool is not in the active contract',
  REPLICA_BOUNDS_EXCEEDED: 'Blocked: requested replicas exceed contract bounds',
  CONTRACT_REVOKED: 'Blocked: execution contract was revoked',
  CONTRACT_EXPIRED: 'Blocked: execution contract has expired',
  APPROVAL_DEADLINE_EXPIRED: 'Blocked: approval deadline expired',
  VERSION_CONFLICT: 'Rejected: stale action version',
  DIGEST_MISMATCH: 'Rejected: action digest mismatch',
  UNRECOGNIZED_STATE: 'Unrecognized backend state',
}

export function formatReasonCode(code?: string): string {
  if (!code) return '—'
  return REASON_CODE_LABELS[code] ?? code
}
