export const REASON_CODE_LABELS: Record<string, string> = {
  // Backend ErrorCode enum (app/schemas/v1/errors.py)
  VALIDATION_ERROR: 'Schema validation failed',
  POLICY_BLOCKED: 'Blocked by policy',
  CONTRACT_NOT_FOUND: 'Contract not found',
  AUDIT_EVENT_NOT_FOUND: 'Audit event not found',
  CONTRACT_EXPIRED: 'Blocked: execution contract has expired',
  CONTRACT_REVOKED: 'Blocked: execution contract was revoked',
  CONTRACT_NOT_ACTIVE: 'Blocked: contract is not active',
  APPROVAL_REQUIRED: 'Requires single-use operator approval',
  APPROVAL_CONFLICT: 'Rejected: approval state conflict',
  DIGEST_MISMATCH: 'Rejected: action digest mismatch',
  VERSION_MISMATCH: 'Rejected: stale contract version',
  EXECUTION_LIMIT_EXCEEDED: 'Blocked: execution limit exceeded',
  EXECUTION_FAILED: 'Execution failed at runtime',
  UNAUTHORIZED: 'Unauthorized',
  FORBIDDEN: 'Forbidden',
  INTERNAL_ERROR: 'Internal server error',

  // Backend AuditEventType enum (app/schemas/v1/audit.py)
  CONTRACT_CREATED: 'Contract created',
  APPROVAL_GRANTED: 'Approval granted by operator',
  APPROVAL_REJECTED: 'Approval rejected by operator',
  APPROVAL_FAILED: 'Approval failed',
  MCP_ACTION_EVALUATED: 'MCP action evaluated by policy',
  AUTH_LOGIN_SUCCEEDED: 'User signed in',
  AUTH_LOGIN_FAILED: 'Sign-in failed',
  AUTH_REGISTERED: 'User registered',
  AUTHORIZATION_DENIED: 'Authorization denied',
  ADMIN_ROLE_CHANGED: 'User role updated by admin',
  EXECUTION_REQUESTED: 'Execution requested',
  EXECUTION_STARTED: 'Execution started',
  EXECUTION_SUCCEEDED: 'Execution succeeded',
  EXECUTION_BLOCKED: 'Execution blocked',
  AUTHORITY_CLAIMED: 'Gateway claimed authority',
  AUTHORITY_CLAIM_REJECTED: 'Gateway authority claim rejected',

  // UI / policy reason labels
  POLICY_ALLOW_READ_ONLY: 'Allowed by policy (read-only tool)',
  POLICY_REQUIRES_OPERATOR_APPROVAL: 'Requires single-use operator approval',
  OPERATOR_APPROVED_ONCE: 'Approved once by operator (queued)',
  OPERATOR_REJECTED: 'Rejected by operator',
  TOOL_NOT_IN_CONTRACT: 'Blocked: tool is not in the active contract',
  REPLICA_BOUNDS_EXCEEDED: 'Blocked: requested replicas exceed contract bounds',
  APPROVAL_DEADLINE_EXPIRED: 'Blocked: approval deadline expired',
  VERSION_CONFLICT: 'Rejected: stale action version',
  UNRECOGNIZED_STATE: 'Unrecognized backend state',
}

export function formatReasonCode(code?: string): string {
  if (!code) return '—'
  return REASON_CODE_LABELS[code] ?? code
}
