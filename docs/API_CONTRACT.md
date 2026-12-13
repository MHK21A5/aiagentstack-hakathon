# AgentShield Shared API Contract (`v1`)

## 1. Project Overview

**AgentShield** is a security gateway that mediates between autonomous AI agents and Kubernetes infrastructure exposed through MCP (Model Context Protocol) tools. Every requested Kubernetes operation must pass through an explicit contract lifecycle so that actions are:

1. **Explicitly described** (action, target resource, namespace, and structured parameters).
2. **Validated** against strict Pydantic v2 schemas before policy evaluation or execution.
3. **Authorized** via policy evaluation (`ALLOW`, `REVIEW`, `BLOCK`) and, when required, explicit human approval bound to an immutable contract version and digest.
4. **Auditable** with separated contract, approval, and execution states.

This document defines the shared **`v1` API contract** across all three team workstreams:

- **Developer A**: Security Gateway, Kubernetes MCP integration, policy enforcement, and execution engine.
- **Developer B**: Shared API contracts, backend orchestration, AI agent integration, and approval lifecycle.
- **Developer C**: Operator dashboard and frontend integration.

---

## 2. Contract Architecture

```text
app/schemas/
├── __init__.py          # Default exports (currently pinned to v1)
├── common.py            # Re-exports v1 shared types & AgentIdentity
├── actions.py           # Re-exports v1 ActionRequest
├── contracts.py         # Re-exports v1 contract schemas & ContractStatus
├── approvals.py         # Re-exports v1 approval schemas & ApprovalStatus
├── executions.py        # Re-exports v1 execution schemas & ExecutionStatus
├── errors.py            # Re-exports v1 standard error envelope
└── v1/
    ├── __init__.py
    ├── common.py        # BaseContractModel, PolicyDecision, AgentIdentity, validated string/int types
    ├── actions.py       # ActionRequest
    ├── contracts.py     # ContractConstraints, ContractCreate, ContractResponse, ContractStatus
    ├── approvals.py     # ApprovalStatus, ApprovalDecision, ApprovalRequest
    ├── executions.py    # ExecutionStatus, ExecutionResponse
    └── errors.py        # ErrorCode, ErrorDetail, ErrorResponse
```

All schema models inherit from `BaseContractModel` (`ConfigDict(extra="forbid", str_strip_whitespace=True, populate_by_name=True)`), ensuring unknown fields are rejected at every boundary.

---

## 3. Data Models & Fields

### 3.1 `AgentIdentity` (`app/schemas/v1/common.py`)

Identifies the autonomous AI agent proposing an action.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `agent_id` | `IdentifierStr` (`str`) | Yes | 1–128 chars, pattern `^[A-Za-z0-9][A-Za-z0-9._:@/-]*$`, no whitespace. |
| `agent_name` | `AgentNameStr` (`str`) | Yes | 1–128 chars, non-empty after whitespace trimming. |

### 3.2 `ActionRequest` (`app/schemas/v1/actions.py`)

Explicit description of a requested Kubernetes action.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `action` | `ActionNameStr` (`str`) | Yes | 1–128 chars, pattern `^[A-Za-z][A-Za-z0-9._:-]*$`. |
 | `target` | `ResourceTargetStr` (`str`) | Yes | 1–253 chars, pattern `^[A-Za-z0-9][A-Za-z0-9._:/-]*$` (e.g., `deployment/demo-app`). |
| `namespace` | `K8sNamespaceStr` (`str`) | Yes | 1–63 chars, RFC 1123 DNS label `^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$`. |
| `parameters` | `dict[str, Any]` | Yes | Non-empty string keys required. Must **never** contain secrets, tokens, passwords, or kubeconfigs. |

### 3.3 `ContractConstraints` (`app/schemas/v1/contracts.py`)

Execution limits and time-to-live requested for a contract.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `requires_approval` | `StrictBool` (`bool`) | Yes | Strict boolean (`true`/`false`); integers/strings rejected. |
| `max_executions` | `StrictPositiveInt` (`int`) | Yes | Positive integer `>= 1`; booleans rejected. |
| `expires_in_seconds` | `ExpiresInSecondsInt` (`int`) | Yes | Integer in `[1, 1800]` (1 second to 30 minutes); booleans rejected. |

### 3.4 `ContractCreate` (`app/schemas/v1/contracts.py`)

Client/agent submission payload to propose a new contract. Intentionally omits server-owned fields (`contract_id`, `version`, `status`, `policy_decision`, `digest`, `created_at`, `expires_at`).

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `agent` | `AgentIdentity` | Yes | Proposing agent identity. |
| `requested_by` | `IdentifierStr` (`str`) | Yes | 1–128 chars, non-empty requester identifier (user, workflow, or service). |
| `action` | `ActionRequest` | Yes | Target Kubernetes action. |
| `constraints` | `ContractConstraints` | Yes | Requested execution bounds and TTL. |

### 3.5 `ContractResponse` (`app/schemas/v1/contracts.py`)

Authoritative server representation of a persisted contract.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `contract_id` | `UUID` | Yes | Server-generated UUID. |
| `version` | `StrictPositiveInt` (`int`) | Yes | Monotonic contract revision (`>= 1`). |
| `status` | `ContractStatus` | Yes | Current lifecycle status. |
| `agent` | `AgentIdentity` | Yes | Bound agent identity. |
| `action` | `ActionRequest` | Yes | Validated action specification. |
| `constraints` | `ContractConstraints` | Yes | Effective contract constraints. |
| `policy_decision` | `PolicyDecision` | Yes | Policy engine outcome (`ALLOW`, `REVIEW`, `BLOCK`). |
| `digest` | `DigestStr` (`str`) | Yes | Server-computed SHA-256 digest (`^sha256:[0-9a-f]{64}$`). |
| `created_at` | `AwareDatetime` | Yes | Timezone-aware UTC creation timestamp. |
| `expires_at` | `AwareDatetime` | Yes | Timezone-aware UTC expiration timestamp; must be strictly `> created_at`. |

**Cross-field invariants on `ContractResponse`:**
- `expires_at > created_at`.
- If `policy_decision == PolicyDecision.BLOCK`, `status` **cannot** be `ACTIVE` or `PENDING_APPROVAL`.

### 3.6 `ApprovalRequest` (`app/schemas/v1/approvals.py`)

Human reviewer decision bound to the exact contract ID, contract version, and digest.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `contract_id` | `UUID` | Yes | Target contract UUID. |
| `contract_version` | `StrictPositiveInt` (`int`) | Yes | Exact contract version (`>= 1`) reviewed by the approver. |
| `digest` | `DigestStr` (`str`) | Yes | Exact `sha256:<64-hex>` digest reviewed by the approver. |
| `decision` | `ApprovalDecision` | Yes | `APPROVE` or `REJECT`. |

### 3.6.1 `ApprovalResponse` (`app/schemas/v1/approvals.py`)

Authoritative server-persisted approval decision record.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `approval_id` | `UUID` | Yes | Server-generated approval UUID. |
| `contract_id` | `UUID` | Yes | Reviewed contract UUID. |
| `contract_version` | `StrictPositiveInt` (`int`) | Yes | Exact contract version bound to this decision. |
| `digest` | `DigestStr` (`str`) | Yes | Exact `sha256:<64-hex>` digest bound to this decision. |
| `decision` | `ApprovalDecision` | Yes | `APPROVE` or `REJECT`. |
| `approval_status` | `ApprovalStatus` | Yes | `APPROVED` or `REJECTED`. |
| `contract_status` | `ContractStatus` | Yes | Resulting contract status (`ACTIVE` or `REVOKED`). |
| `created_at` | `AwareDatetime` | Yes | Timezone-aware UTC creation timestamp. |
| `decided_at` | `AwareDatetime` | Yes | Timezone-aware UTC decision timestamp. |

### 3.7 `ExecutionResponse` (`app/schemas/v1/executions.py`)

Status and outcome of a single execution attempt authorized by a contract.

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `execution_id` | `UUID` | Yes | Unique execution attempt UUID. |
| `contract_id` | `UUID` | Yes | Authorizing contract UUID. |
| `status` | `ExecutionStatus` | Yes | Current execution state. |
| `result` | `dict[str, Any] \| None` | No (`None`) | Non-sensitive execution result when `status == SUCCEEDED`. Must be `null` for non-succeeded states. |
| `error` | `ErrorDetail \| None` | No (`None`) | Structured error when `status` is `FAILED`, `BLOCKED`, or optionally `UNKNOWN`. Must be `null` for `SUCCEEDED`, `NOT_STARTED`, `PENDING`, `RUNNING`. |

### 3.8 `ErrorDetail` and `ErrorResponse` (`app/schemas/v1/errors.py`)

Standard error format used across HTTP endpoints and execution failure payloads.

**`ErrorDetail`:**

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `code` | `ErrorCode` | Yes | Machine-readable error code enum. |
| `message` | `NonEmptyStr` (`str`) | Yes | Safe, human-readable error message without secrets. |
| `field` | `str \| None` | No (`None`) | Optional dotted field path for validation errors. |
| `details` | `dict[str, Any] \| None` | No (`None`) | Optional non-sensitive structured metadata. |

**`ErrorResponse`:**

| Field | Type | Required | Constraints / Notes |
| --- | --- | --- | --- |
| `api_version` | `Literal["v1"]` | No (`"v1"`) | Contract version emitting the error. |
| `error` | `ErrorDetail` | Yes | Structured error payload. |
| `request_id` | `str \| None` | No (`None`) | Optional trace/correlation ID. |
| `timestamp` | `AwareDatetime` | Yes | Timezone-aware UTC timestamp. |

---

## 4. Enums and Meanings

### `PolicyDecision`
- `ALLOW`: Policy engine permits the action to proceed without manual review (subject to `constraints` and active status).
- `REVIEW`: Policy engine flags the action as requiring explicit human approval before activation.
- `BLOCK`: Policy engine forbids the action outright. A blocked contract **must never** become executable (`ACTIVE`) or enter `PENDING_APPROVAL`.

### `ContractStatus`
- `DRAFT`: Contract has been constructed/proposed prior to entering approval or activation, or parked after rejection/block (see unresolved team decisions).
- `PENDING_APPROVAL`: Contract awaits an explicit `ApprovalRequest` decision.
- `ACTIVE`: Contract is authorized and eligible for execution until `expires_at` or `max_executions` is reached.
- `REVOKED`: Contract was manually revoked, rejected, or blocked and is permanently non-executable.
- `EXPIRED`: Contract exceeded `expires_at` and is permanently non-executable.

### `ApprovalStatus`
- `PENDING`: Approval is required and no final human decision has been recorded yet.
- `APPROVED`: Reviewer submitted `APPROVE` matching the exact `contract_version` and `digest`.
- `REJECTED`: Reviewer submitted `REJECT`, permanently denying approval for that contract version.
- `REVOKED`: Previously pending or granted approval was withdrawn.
- `EXPIRED`: Approval window closed because the underlying contract expired before a decision.

### `ApprovalDecision`
- `APPROVE`: Grant approval for the specified `contract_id`, `contract_version`, and `digest`.
- `REJECT`: Deny approval for the specified `contract_id`, `contract_version`, and `digest`.

### `ExecutionStatus`
- `NOT_STARTED`: Execution record initialized before dispatch to the gateway/cluster.
- `PENDING`: Execution queued and waiting for a worker/MCP tool slot.
- `RUNNING`: Execution is actively in flight against Kubernetes.
- `SUCCEEDED`: Kubernetes operation completed successfully (`error` is `null`).
- `FAILED`: Execution was permitted by contract/policy, but the Kubernetes/MCP operation failed at runtime (`error` is required).
- `BLOCKED`: Gateway refused execution at dispatch time due to policy, expired/revoked contract, digest mismatch, or execution limit (`error` is required).
- `UNKNOWN`: Execution outcome could not be confirmed (e.g., network partition or timeout after dispatch).

### `ErrorCode`
Standard machine-readable codes:
`VALIDATION_ERROR`, `POLICY_BLOCKED`, `CONTRACT_NOT_FOUND`, `CONTRACT_EXPIRED`, `CONTRACT_REVOKED`, `CONTRACT_NOT_ACTIVE`, `APPROVAL_REQUIRED`, `APPROVAL_CONFLICT`, `DIGEST_MISMATCH`, `VERSION_MISMATCH`, `EXECUTION_LIMIT_EXCEEDED`, `EXECUTION_FAILED`, `UNAUTHORIZED`, `FORBIDDEN`, `INTERNAL_ERROR`.

---

## 5. JSON Examples

### `ActionRequest` (`fixtures/action_request.json`)
```json
{
  "action": "scale_deployment",
  "target": "deployment/demo-app",
  "namespace": "demo",
  "parameters": {
    "replicas": 3,
    "reason": "cpu_saturation_mitigation"
  }
}
```

### `ContractCreate` (`fixtures/contract_create.json`)
```json
{
  "agent": {
    "agent_id": "agent-k8s-remediator-01",
    "agent_name": "Kubernetes Remediation Agent"
  },
  "requested_by": "sre-oncall@agentshield.local",
  "action": {
    "action": "scale_deployment",
  "target": "deployment/demo-app",
  "namespace": "demo",
    "parameters": {
      "replicas": 3,
      "reason": "cpu_saturation_mitigation"
    }
  },
  "constraints": {
    "requires_approval": true,
    "max_executions": 1,
    "expires_in_seconds": 900
  }
}
```

### `ContractResponse` (`fixtures/contract_response.json`)
```json
{
  "contract_id": "550e8400-e29b-41d4-a716-446655440000",
  "version": 1,
  "status": "PENDING_APPROVAL",
  "agent": {
    "agent_id": "agent-k8s-remediator-01",
    "agent_name": "Kubernetes Remediation Agent"
  },
  "action": {
    "action": "scale_deployment",
  "target": "deployment/demo-app",
  "namespace": "demo",
    "parameters": {
      "replicas": 3,
      "reason": "cpu_saturation_mitigation"
    }
  },
  "constraints": {
    "requires_approval": true,
    "max_executions": 1,
    "expires_in_seconds": 900
  },
  "policy_decision": "REVIEW",
  "digest": "sha256:4f3c2b1a0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b",
  "created_at": "2026-12-11T20:00:00Z",
  "expires_at": "2026-12-11T20:15:00Z"
}
```

### `ApprovalRequest` (`fixtures/approval_request.json`)
```json
{
  "contract_id": "550e8400-e29b-41d4-a716-446655440000",
  "contract_version": 1,
  "digest": "sha256:4f3c2b1a0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b",
  "decision": "APPROVE"
}
```

### `ExecutionResponse` (`fixtures/execution_response.json`)
```json
{
  "execution_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "contract_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "SUCCEEDED",
  "result": {
  "namespace": "demo",
  "target": "deployment/demo-app",
    "previous_replicas": 2,
    "current_replicas": 3
  },
  "error": null
}
```

### `ErrorResponse` (Standard Error Envelope)
```json
{
  "api_version": "v1",
  "error": {
    "code": "DIGEST_MISMATCH",
    "message": "Submitted approval digest does not match the active contract digest.",
    "field": "digest",
    "details": {
      "contract_id": "550e8400-e29b-41d4-a716-446655440000",
      "contract_version": 1
    }
  },
  "request_id": "req-91a8c2",
  "timestamp": "2026-12-11T20:05:00Z"
}
```

---

## 6. Validation & Security Rules

1. **Strict Unknown-Field Rejection**: Every model uses `extra="forbid"`. Unexpected keys are rejected immediately with validation errors.
2. **Non-Empty & Well-Formed Identifiers**:
   - Leading/trailing whitespace is stripped (`str_strip_whitespace=True`).
   - Empty or whitespace-only strings are rejected on all identifier, name, action, target, and namespace fields.
   - `namespace` enforces RFC 1123 lowercase DNS label formatting (`^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$`).
   - `parameters` keys must be non-empty strings.
3. **Bounded Constraints & Strict Types**:
   - `expires_in_seconds` is restricted to `1..1800` seconds (30m max).
   - `max_executions`, `version`, and `contract_version` require strict positive integers (`StrictInt >= 1`).
   - Booleans (`True`/`False`), floats (`1.0`), and numeric strings (`"300"`) are explicitly rejected on integer fields, and non-booleans (`1`, `"true"`) are rejected on `requires_approval`.
4. **Server-Authoritative Digest**:
   - `ContractCreate` contains **no** `digest`, `version`, `status`, or `policy_decision` fields. Clients cannot forge or pre-set them.
   - The backend/gateway calculates `digest` server-side from a canonical serialization of the action, scope (`namespace`/`target`), constraints, and contract `version`.
   - `ApprovalRequest` includes `contract_version` and `digest` solely as a reviewer attestation; the server must verify exact equality against the stored contract before transitioning approval state.
5. **Policy Block Enforcement**:
   - `ContractResponse` forbids `policy_decision == PolicyDecision.BLOCK` paired with `ContractStatus.ACTIVE` or `ContractStatus.PENDING_APPROVAL`.
6. **Zero-Secret Models**:
   - Contract, approval, and execution schemas contain no fields for API keys, bearer tokens, passwords, or kubeconfig credentials.

---

## 7. Lifecycle Separation & Important Invariant

AgentShield intentionally separates **three independent state machines**:

1. **Contract Lifecycle (`ContractStatus`)**: Governs whether the contract definition itself is `DRAFT`, `PENDING_APPROVAL`, `ACTIVE`, `REVOKED`, or `EXPIRED`.
2. **Approval Lifecycle (`ApprovalStatus`)**: Governs human review (`PENDING`, `APPROVED`, `REJECTED`, `REVOKED`, `EXPIRED`) bound to `(contract_id, contract_version, digest)`.
3. **Execution Lifecycle (`ExecutionStatus`)**: Governs each runtime attempt to execute an `ACTIVE` contract (`NOT_STARTED`, `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `BLOCKED`, `UNKNOWN`).

> **Critical Invariant: Contract approval does NOT automatically mean successful execution.**
>
> An `APPROVED` approval state and an `ACTIVE` contract only authorize the gateway to attempt execution within `max_executions` and before `expires_at`. At execution time, an attempt can still end in:
> - `BLOCKED` (for example, policy rules changed, contract expired mid-flight, or `max_executions` was exhausted),
> - `FAILED` (for example, Kubernetes API rejected the mutation, RBAC denied it, or the target deployment no longer exists), or
> - `UNKNOWN` (for example, network timeout before Kubernetes confirmed the operation).
>
> Callers and UI components must always inspect `ExecutionResponse.status` rather than assuming `ApprovalStatus.APPROVED` implies `ExecutionStatus.SUCCEEDED`.

### 7.1 Approval Endpoint (`POST /api/v1/approvals`)

Submits a human `APPROVE` or `REJECT` decision for a `PENDING_APPROVAL` contract.

- **Request**: `ApprovalRequest`
- **Success Response (`201 Created`)**: `ApprovalResponse`
  - `APPROVE` transitions `contract.status` to `ACTIVE` and records `approval_status = APPROVED`.
  - `REJECT` transitions `contract.status` to `REVOKED` and records `approval_status = REJECTED`.
- **Error Responses** (`ErrorResponse` envelope):
  - `404 Not Found` (`CONTRACT_NOT_FOUND`): Contract UUID does not exist.
  - `409 Conflict` (`APPROVAL_CONFLICT`, `CONTRACT_REVOKED`, `CONTRACT_EXPIRED`, `VERSION_MISMATCH`, `DIGEST_MISMATCH`): Contract is not `PENDING_APPROVAL`, already has a decision, has expired, or `contract_version` / `digest` does not match.
  - `422 Unprocessable Entity`: Invalid decision, malformed UUID/digest, or unexpected fields.

Example `201 Created` response:
```json
{
  "approval_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "contract_id": "550e8400-e29b-41d4-a716-446655440000",
  "contract_version": 1,
  "digest": "sha256:4f3c2b1a0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b",
  "decision": "APPROVE",
  "approval_status": "APPROVED",
  "contract_status": "ACTIVE",
  "created_at": "2026-12-11T20:02:00Z",
  "decided_at": "2026-12-11T20:02:00Z"
}
```

---

## 8. Integration Notes

### For Developer A (Security Gateway, Policy Enforcement, Kubernetes MCP)
- Validate incoming execution authorization checks against `ContractResponse` (`status == ACTIVE`, `policy_decision != BLOCK`, `now < expires_at`, remaining executions `> 0`, and matching server-side `digest` and `version`).
- When rejecting an execution at the gateway boundary, return `ExecutionResponse` with `status = ExecutionStatus.BLOCKED` and a populated `ErrorDetail` (e.g., `ErrorCode.POLICY_BLOCKED`, `CONTRACT_EXPIRED`, `DIGEST_MISMATCH`, or `EXECUTION_LIMIT_EXCEEDED`).
- When a Kubernetes/MCP tool invocation errors after dispatch, return `ExecutionResponse` with `status = ExecutionStatus.FAILED` (or `UNKNOWN` if confirmation timed out) and a sanitized `ErrorDetail` that strips cluster credentials or internal tokens.

### For Developer C (Dashboard & Frontend Integration)
- Render contract state (`ContractStatus`), approval state (`ApprovalStatus`), and execution outcomes (`ExecutionStatus`) as distinct badges/columns—never collapse them into a single status.
- When rendering a contract for human review, display the server-issued `version` and `digest` alongside the decoded `action` and `constraints`, and echo those exact `contract_version` and `digest` values back in `ApprovalRequest`.
- Handle `ErrorResponse` uniformly via `error.code` and `error.message`, using `error.field` to highlight form validation issues when present.

---

## 9. API Versioning Strategy

- **Current Version**: `v1` (`API_VERSION_V1 = "v1"`).
- **Package Isolation**: All `v1` schemas live in `app/schemas/v1/`. The top-level `app/schemas/*.py` modules re-export `v1` so current consumers can import either `app.schemas.contracts` or `app.schemas.v1.contracts`.
- **Adding Future Versions (`v2`)**:
  1. Introduce `app/schemas/v2/` without modifying `app/schemas/v1/` models or validation rules.
  2. Mount versioned FastAPI routers under `/api/v1/...` and `/api/v2/...` (proposed below).
  3. Keep `v1` schemas stable until all `v1` consumers (agents, gateway, dashboard) migrate.

---

## 10. Proposals Requiring Team Agreement (Unresolved Decisions)

The following items affect Developer A and/or Developer C and are documented as **proposals** rather than finalized agreements:

1. **Canonical Digest Algorithm & Input Payload (Owner: Developer A + B)**:
   - *Proposal*: Compute `digest` as `"sha256:" + sha256(canonical_json).hexdigest()` using RFC 8785 (or `json.dumps(..., sort_keys=True, separators=(",", ":"))`) over `{ "contract_version": version, "action": ..., "constraints": ..., "agent_id": ... }`. Needs sign-off on exact field inclusion (e.g., whether `requested_by` or `agent_id` is part of the digest).
2. **Contract Status for `PolicyDecision.BLOCK` (Owner: Developer A + B + C)**:
   - *Proposal*: Store contracts evaluated as `BLOCK` with `ContractStatus.REVOKED` (or `DRAFT`) and persist an audit record, since `ContractStatus` intentionally has no `BLOCKED` value (`BLOCKED` lives on `ExecutionStatus`).
3. **Effective `requires_approval` When `PolicyDecision.REVIEW` Overrides Client Input (Owner: Developer A + B)**:
   - *Proposal*: If an agent submits `constraints.requires_approval = false` but policy returns `REVIEW`, decide whether `ContractResponse.constraints.requires_approval` is coerced to `true` on the server or preserves the agent's requested value while `status` becomes `PENDING_APPROVAL`.
4. **TTL Bounds (`MIN_EXPIRES_IN_SECONDS = 1`, `MAX_EXPIRES_IN_SECONDS = 1800`) (Owner: All)**:
    - *Proposal*: Confirm whether the current `1s`–`30m` limit suits both short-lived demo contracts and production operational windows, or if a tighter minimum (e.g., `30s`) / maximum is preferred.
5. **HTTP Route Versioning & `ApprovalResponse` / `ExecutionRequest` Shapes (Owner: All)**:
   - *Proposal*: Prefix endpoints with `/api/v1/` (e.g., `POST /api/v1/contracts`, `POST /api/v1/contracts/{id}/approvals`, `POST /api/v1/contracts/{id}/executions`) and define `ApprovalResponse` and `ExecutionRequest` schemas in the next sprint once endpoint contracts are agreed.

## 11. Control Cluster Status Monitor

`GET /api/v1/cluster/deployment` is an authenticated, read-only status route.
It obtains a system-owned monitor contract through the normal contract and
policy services. The monitor contract is restricted to `get_deployments` on
`demo/demo-app`, requires no human approval, expires after 1800 seconds, and is
reused only while more than five minutes remain. The reserved
`system:monitor` principal is not available through public contract creation
or execution inputs and cannot authorize scale or restart.

For each uncached status request, the backend calls the gateway's private
`POST /internal/v1/execute` endpoint with the fixed `get_deployment` arguments
and `X-Gateway-Secret`. The gateway's normal `Gateway.execute` flow still checks
current authority, records a claim and dispatches to the gateway-only
Kubernetes reader. The listener is on its own internal port and is not
published to the host. `AGENTSHIELD_CONTRACT_ID` continues to configure only
the separate agent-facing MCP read tools.

Successful status responses are cached/coalesced for four seconds. A denial or
gateway error returns a blocked/denied response, never stale deployment data.
Each uncached status read creates one `authority_claims` row and an audit
event; these read claims do not consume `max_executions`, but the claim/audit
tables will grow with uncached polling traffic.

The optional `ExecutionRequest.objective` is plain-text audit context only. It
does not modify the stored action, policy decision, authority scope, or
gateway arguments.

---

## 12. Proposer registry and advisory council

This section describes the current D1 implementation. Earlier integration
notes and open proposals are retained as historical API-contract context.

The registry and council are authenticated backend APIs. They are advisory:
proposers cannot create, approve, or execute contracts, and a council result
does not grant authority or alter policy. The protected target is fixed by
design to namespace `demo`, deployment `demo-app`.

| Method and path | Roles | Request | Response |
| --- | --- | --- | --- |
| `GET /api/v1/proposers/providers` | ADMIN, APPROVER, AUDITOR | None | Array of `{id, kind, model, key_configured}`. No URL or key field is returned. |
| `GET /api/v1/proposers` | ADMIN, APPROVER, AUDITOR, AGENT | None | Array of proposer records with `agent_id`, `name`, `provider_id`, `enabled`, `created_by`, `created_at`, `provider_kind`, `model`. |
| `POST /api/v1/proposers` | ADMIN | `{name, provider_id}` | One proposer record. `provider_id` must be in server configuration. |
| `PATCH /api/v1/proposers/{agent_id}` | ADMIN | `{enabled}` | Updated proposer record; no delete operation exists. |
| `POST /api/v1/agent/proposals` | ADMIN, AGENT | `{objective}` | `ProposalResponse` with `status`, `reason_code`, independent `members`, optional `consensus_proposal`, `review_hint`, and allowlisted `evidence_summary`. |

An objective is a strict string of at most 500 characters. A request is rate
limited to one per authenticated user every five seconds. At most six proposer
records may be enabled. The council runs at most four providers concurrently;
the default timeout is 20 seconds per provider and 30 seconds total. A status
read denied by monitor authority returns `no_evidence` and skips provider
calls. Only valid votes count: unanimous `(proposed_action, replicas)` pairs
produce `consensus`, differing pairs produce `split`, and no valid votes
produce `no_proposal`. Split votes, restart suggestions, and any low-confidence
vote set `review_hint=true`.

Each vote proposal has exactly these fields: `observation` (string, at most
400 characters), `proposed_action` (`none`, `scale_deployment`, or
`restart_deployment`), `replicas` (strict integer 1–3 for scale and `null`
otherwise), `explanation` (string, at most 400 characters), and `confidence`
(`low`, `medium`, or `high`). Extra fields, prose, coercions, out-of-range
replicas, and tool-call-like output are invalid and reported only with a fixed
reason code.

Models receive only desired/ready/available/updated replica counts, a reduced
image reference, and pod phases/restart counts. Logs, pod names, annotations,
environment contents, arbitrary cluster data, provider URLs, and keys are
excluded. The user objective and evidence are marked as untrusted data in each
provider prompt. The rules member is a deterministic demo heuristic, not a
production diagnosis.

Every proposal request is audited with the authenticated user, objective,
allowlisted evidence, validated per-member output or fixed failure code, and
council status. Raw model responses, URLs, and credentials are not included.
Existing audit redaction is applied to user-controlled text; arbitrary prose
cannot be guaranteed free of secret-like values.

Provider configuration is server-only in `AGENT_PROVIDERS_JSON`. Provider
credentials are read from the environment variable named by `api_key_env` at
call time and are sent only as HTTP authorization headers. Remote endpoints
must use HTTPS; local Ollama may use loopback, `host.docker.internal`, or a
single Compose service hostname. Redirects and retries are disabled, response
bodies are bounded, and errors expose only fixed reason codes. The optional
Compose `agent` profile runs Ollama on the internal network without publishing
a port or mounting gateway credentials.
