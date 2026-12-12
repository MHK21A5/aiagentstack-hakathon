# AgentShield Frontend–Backend Gap Report

Generated from `app/main.py`, `app/api/v1/*.py`, `app/schemas/v1/*.py`, `app/services/policy.py`, `gateway/mcp_server.py`, `docs/API_CONTRACT.md`, `docs/DEVELOPMENT.md`, `infra/docker-compose.yml`, `infra/nginx.conf`, and `frontend/src/lib/api/`.

---

## 1. Currently Mounted Backend Routes

| Method | Path | Auth | Request | Response | Error Codes |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/` | None | — | `RootResponse` | — |
| `GET` | `/health` | None | — | `HealthResponse` | — |
| `GET` | `/api/v1/health` | None | — | `HealthResponse` | — |
| `POST` | `/api/v1/auth/register` | None | `UserRegisterRequest` | `201 UserResponse` | `409` |
| `POST` | `/api/v1/auth/login` | None | `UserLoginRequest` | `200 TokenResponse` (`access_token`, `token_type: "bearer"`, `user`) | `401` |
| `GET` | `/api/v1/auth/me` | Bearer JWT | — | `200 UserResponse` | `401` |
| `GET` | `/api/v1/admin/users` | Bearer JWT (`ADMIN`) | — | `200 list[UserResponse]` | `401`, `403` |
| `PATCH` | `/api/v1/admin/users/{user_id}/role` | Bearer JWT (`ADMIN`) | `RoleUpdateRequest` | `200 UserResponse` | `401`, `403`, `404` |
| `POST` | `/api/v1/contracts` | Bearer JWT (`AGENT`, `ADMIN`) | `ContractCreate` | `201 ContractResponse` | `401`, `403`, `422` |
| `GET` | `/api/v1/contracts` | Bearer JWT (`AGENT`, `APPROVER`, `ADMIN`, `AUDITOR`) | — | `200 list[ContractResponse]` | `401`, `403` |
| `GET` | `/api/v1/contracts/{contract_id}` | Bearer JWT (`AGENT`, `APPROVER`, `ADMIN`, `AUDITOR`) | — | `200 ContractResponse` | `401`, `403`, `404` |
| `POST` | `/api/v1/contracts/{contract_id}/revoke` | Bearer JWT (`AGENT`, `ADMIN`) | — | `200 ContractResponse` | `401`, `403`, `404`, `409` |
| `GET` | `/api/v1/approvals` | Bearer JWT (`APPROVER`, `ADMIN`) | — | `200 list[ApprovalAction]` | `401`, `403` |
| `POST` | `/api/v1/approvals` | Bearer JWT (`APPROVER`, `ADMIN`) | `ApprovalRequest` | `201 ApprovalResponse` | `401`, `403`, `404`, `409`, `422` |
| `POST` | `/api/v1/executions` | Bearer JWT (`AGENT`, `ADMIN`) | `ExecutionRequest` (`{ contract_id }`) | `201 ExecutionResponse` | `401`, `403`, `404`, `409` |
| `GET` | `/api/v1/executions` | Bearer JWT (`AGENT`, `APPROVER`, `ADMIN`, `AUDITOR`) | — | `200 list[ExecutionResponse]` | `401`, `403` |
| `GET` | `/api/v1/executions/{execution_id}` | Bearer JWT (`AGENT`, `APPROVER`, `ADMIN`, `AUDITOR`) | — | `200 ExecutionResponse` | `401`, `403`, `404` |
| `GET` | `/api/v1/audit-logs` | Bearer JWT (`AUDITOR`, `ADMIN`) | Query filters (`agent_id`, `contract_id`, `action_name`, `decision`, `limit`, `offset`, etc.) | `200 AuditLogListResponse` | `401`, `403`, `422` |
| `GET` | `/api/v1/audit-logs/{event_id}` | Bearer JWT (`AUDITOR`, `ADMIN`) | — | `200 AuditLogEntry` | `401`, `403`, `404` |
| `GET` | `/api/v1/cluster/deployment` | None | — | `200 GetDeploymentResult` (from Gateway MCP) | `502` (`EXECUTION_FAILED`) |
| `GET` | `/internal/v1/authority/{contract_id}/current` | `X-Gateway-Secret` (mounted only if `GATEWAY_SHARED_SECRET` set) | — | `200` Authority JSON | `401`, `404`, `409`, `500` |
| `POST` | `/internal/v1/authority/{contract_id}/claim` | `X-Gateway-Secret` (mounted only if `GATEWAY_SHARED_SECRET` set) | `GatewayClaimRequest` | `200 { claimed: true }` | `401`, `409`, `422`, `500` |

### Gateway MCP Server (`gateway/mcp_server.py`)
- `get_deployment(namespace="demo", name="demo-app")`
- `read_logs(namespace="demo", deployment="demo-app", tail_lines=100)`

---

## 2. Frontend vs. Backend Comparison

| Area / Capability | Frontend (`frontend/src/`) | Backend (`app/`) | Status | Notes |
| --- | --- | --- | --- | --- |
| **Auth / Login** | `AuthGate` + `login()` (`POST /api/v1/auth/login`) storing JWT in `sessionStorage` + `Authorization: Bearer` header | `POST /api/v1/auth/login`, `GET /api/v1/auth/me` | **MATCH** | No tokens/secrets in `VITE_*` or bundle. |
| **Register / Admin Users** | Not implemented in UI | `POST /api/v1/auth/register`, `GET /api/v1/admin/users`, `PATCH /api/v1/admin/users/{id}/role` | **MISSING IN UI** | Optional admin/registration UI. |
| **Contracts (Create / List / Get / Confirm)** | `POST /api/v1/contracts`, `GET /api/v1/contracts`, `GET /api/v1/contracts/{id}`, `POST /api/v1/approvals` | Mounted with RBAC | **MATCH** | `selectWorkingContract()` prefers newest `created_at`, then `PENDING_APPROVAL` > `ACTIVE`. |
| **Revoke (`STOP / Revoke`)** | `POST /api/v1/contracts/{id}/revoke` | `POST /api/v1/contracts/{id}/revoke` | **MATCH** | Wired to real route with `404`/`405` fallback preserved. |
| **Start Run (`Executions`)** | `POST /api/v1/executions` (`{ contract_id }`) | `POST /api/v1/executions` (`ExecutionRequest` -> `ExecutionResponse`) | **MATCH** | Preserves `PENDING` / `RUNNING` / `SUCCEEDED` / `FAILED` / `BLOCKED` / `UNKNOWN`. |
| **Approvals List / Approve / Reject** | `GET /api/v1/approvals`, `POST /api/v1/approvals` | Mounted in `app/api/v1/approvals.py` | **MATCH** | `201`/`202` maps to `APPROVED` (never `SUCCEEDED`). |
| **Audit Log** | `GET /api/v1/audit-logs` (`AuditLogListResponse` -> `AuditEntry[]`) | `GET /api/v1/audit-logs` | **MATCH** | Requires `AUDITOR` or `ADMIN` role. |
| **Cluster (real)** | `GET /api/v1/cluster/deployment` (5s poll) | `GET /api/v1/cluster/deployment` (2s TTL cache) | **MATCH** | Returns `502` when gateway MCP unreachable; UI shows `"Gateway not reachable"`. |
| **Tool Catalog** | `tools.ts`: `get_deployment`, `read_logs`, `scale_deployment`, `restart_deployment` | `policy.py` allowlist has `get_pods`, `list_pods`, `get_deployments`, `describe_pod`, `get_pod_logs`, `scale_deployment`, `restart_deployment`; `gateway/mcp_server.py` has `get_deployment`, `read_logs` | **MISMATCH (Policy vs Gateway)** | `get_deployment` and `read_logs` are not in `policy.py` `DEFAULT_ALLOWED_ACTIONS`. |
| **CORS & Vite / Nginx Proxy** | `vite.config.ts` proxies `/api` -> `127.0.0.1:8000`; `infra/nginx.conf` proxies `/api/` -> `backend:8000` (port `8081:80`) | No `CORSMiddleware` in `app/main.py` | **MATCH (via proxy)** | Vite/Nginx `/api` proxy is required. |
| **Duplicate Router / Handler in `app/main.py`** | — | `cluster_v1_router` included twice (lines 267–268); `AuthorizationDeniedError` & `ExecutionNotFoundError` handlers defined twice | **BACKEND CLEANUP** | Harmless at runtime but duplicated in `app/main.py`. |

---

## 3. Remaining Gaps

1. **Policy Allowlist vs. Gateway MCP (`app/services/policy.py` vs `gateway/mcp_server.py`):** `get_deployment` and `read_logs` are exposed by `gateway/mcp_server.py` but are not in `app/services/policy.py` `DEFAULT_ALLOWED_ACTIONS` (so creating a contract for `get_deployment` or `read_logs` will be evaluated as `BLOCK`).
2. **RBAC Role UX on Login:** `AuthGate` signs in a single account (`AGENT`, `APPROVER`, `ADMIN`, or `AUDITOR`). Only `ADMIN` can call all UI views (`/contracts`, `/approvals`, `/executions`, `/audit-logs`) in one session.
3. **Executions Polling:** `/control` calls `POST /api/v1/executions` on **Start**, but `getContract()` does not yet merge `GET /api/v1/executions` to continuously refresh `runState` after page reload.
4. **Admin / Registration UI:** `POST /api/v1/auth/register` and `/api/v1/admin/users` have no UI pages (optional).
