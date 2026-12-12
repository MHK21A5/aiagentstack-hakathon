# AgentShield Frontend–Backend Gap Report

Generated from `app/main.py`, `app/api/v1/*.py`, `app/schemas/v1/*.py`, `app/services/policy.py`, `gateway/mcp_server.py`, `docs/API_CONTRACT.md`, `docs/gateway-handoff.md`, and `frontend/src/lib/api/`.

---

## 1. Currently Mounted Backend & Gateway Surfaces

### FastAPI Backend (`app/main.py`, `app/api/v1/contracts.py`, `app/api/v1/approvals.py`)
1. `GET /` -> `200 OK` `RootResponse`
2. `GET /health` -> `200 OK` `HealthResponse`
3. `GET /api/v1/health` -> `200 OK` `HealthResponse`
4. `POST /api/v1/contracts` -> `ContractCreate` -> `201 Created` `ContractResponse` (or `422 ErrorResponse`)
5. `GET /api/v1/contracts` -> `200 OK` `list[ContractResponse]`
6. `GET /api/v1/contracts/{contract_id}` -> `200 OK` `ContractResponse` (or `404 ErrorResponse`)
7. `POST /api/v1/approvals` -> `ApprovalRequest` -> `201 Created` `ApprovalResponse` (or `404` / `409` / `422` `ErrorResponse`)

### Gateway MCP Server (`gateway/mcp_server.py`, `127.0.0.1:8000/mcp`)
- `get_deployment(namespace, name)`
- `read_logs(namespace, name, tail_lines=100)`

---

## 2. Frontend vs. Backend Route Comparison

| Area / Capability | Frontend (`frontend/src/lib/api/client.ts`) | Backend (`app/main.py` & `app/api/v1/`) | Status | Notes |
| --- | --- | --- | --- | --- |
| **Base URL & Vite Proxy** | `VITE_API_URL=/api` (proxied to `http://127.0.0.1:8000` in `vite.config.ts`) or full URL | Uvicorn on `127.0.0.1:8000`, `/api/v1/*` | **MATCH** | `buildApiUrl()` avoids double `/api` and double slashes. |
| **CORS** | Browser `fetch` from Vite (`http://localhost:5173`) | No `CORSMiddleware` in `app/main.py` | **MISSING IN BACKEND** | Vite `/api` proxy (or Nginx `/api` proxy) is still required. |
| **Health** | Checked by `contract-check.ts` (`GET /api/v1/health`) | `GET /`, `GET /health`, `GET /api/v1/health` | **MATCH** | UI itself does not poll health. |
| **Create Contract** | `POST /api/v1/contracts` (`ContractCreatePayload` -> `ContractResponse`) | `POST /api/v1/contracts` (`ContractCreate` -> `201 ContractResponse`) | **MATCH** | Wired on `/contract`. |
| **Get / List Contracts** | `GET /api/v1/contracts` -> `list[ContractResponse]` | `GET /api/v1/contracts` -> `list[ContractResponse]` | **MATCH** | `formatContractTarget()` derives `namespace/deployment` or `—`. |
| **Confirm Contract** | `POST /api/v1/approvals` (`decision: "APPROVE"`) + `GET /api/v1/contracts/{id}` | `POST /api/v1/approvals` + `GET /api/v1/contracts/{contract_id}` | **MATCH** | Wired on `/contract`. |
| **Approve / Reject Action** | `POST /api/v1/approvals` (`{ contract_id, contract_version, digest, decision }`) | `POST /api/v1/approvals` (`ApprovalRequest` -> `201 ApprovalResponse`) | **MATCH** | Wired on `/approvals`. |
| **List Pending Approvals** | `GET /api/v1/approvals` | Not implemented (`405 Method Not Allowed`) | **MISSING IN BACKEND** | UI shows inline `"Not available on backend yet"` in card. |
| **Revoke Active Contract** | `POST /api/v1/contracts/revoke` | Not implemented (`404 Not Found`) | **MISSING IN BACKEND** | UI shows inline `"Not available on backend yet"` on `/control`. |
| **Start Run / Execute** | `POST /api/v1/executions` (`{ objective }`) | Not implemented (`404 Not Found`; `ExecutionResponse` schema exists) | **MISSING IN BACKEND** | UI shows inline `"Not available on backend yet"` in Start Run card. |
| **Audit Log** | `GET /api/v1/audit` | Not implemented (`404 Not Found`) | **MISSING IN BACKEND** | UI shows inline `"Not available on backend yet"` in Action Events card. |
| **Error Envelope** | Parses `ErrorResponse` (`error.code`, `error.message`, `error.field`) | `ErrorResponse` (`api_version`, `error`, `request_id`, `timestamp`) | **MATCH** | Handled in `client.ts` `parseApiError()`. |

---

## 3. State & Enum Comparison

| Enum | Frontend (`types.ts` & `status-badge.tsx`) | Backend (`app/schemas/v1/`) | Status |
| --- | --- | --- | --- |
| `ContractStatus` | `DRAFT`, `PENDING_APPROVAL`, `ACTIVE`, `REVOKED`, `EXPIRED`, `UNKNOWN` | `DRAFT`, `PENDING_APPROVAL`, `ACTIVE`, `REVOKED`, `EXPIRED` | **MATCH** (plus `UNKNOWN` UI fallback) |
| `PolicyDecision` | `ALLOW`, `REVIEW`, `BLOCK` | `ALLOW`, `REVIEW`, `BLOCK` | **MATCH** |
| `ApprovalStatus` | `PENDING`, `APPROVED`, `REJECTED`, `REVOKED`, `EXPIRED`, `UNKNOWN` | `PENDING`, `APPROVED`, `REJECTED`, `REVOKED`, `EXPIRED` | **MATCH** (plus `UNKNOWN` UI fallback) |
| `ApprovalDecision` | `APPROVE`, `REJECT` | `APPROVE`, `REJECT` | **MATCH** |
| `ExecutionStatus` | `NOT_STARTED`, `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `BLOCKED`, `UNKNOWN` | `NOT_STARTED`, `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `BLOCKED`, `UNKNOWN` | **MATCH** |
| `RunState` | `NOT_STARTED`, `RUNNING`, `PAUSED`, `STOPPED`, `REVOKING`, `UNKNOWN` | *(no run endpoint/model yet)* | **MISSING IN BACKEND** |
| `TOOL_CATALOG` | `scale_deployment`, `restart_deployment`, `get_pods`, `list_pods`, `get_deployments`, `describe_pod`, `get_pod_logs` (`src/lib/api/tools.ts`) | `app/services/policy.py` `DEFAULT_ALLOWED_ACTIONS` matches; `gateway/mcp_server.py` has `get_deployment`, `read_logs` | **MISMATCH (Policy vs Gateway)** |

---

## 4. Remaining Gaps for B / Habib

1. **CORS (`app/main.py`)**: Add `CORSMiddleware` if direct browser calls without Vite/Nginx proxy are desired (otherwise keep Vite `/api` proxy for dev and Nginx `/api` proxy for Compose).
2. **`GET /api/v1/approvals`**: Add list endpoint for pending/decided approvals (currently `405`).
3. **`POST /api/v1/contracts/revoke`** (or `/api/v1/contracts/{contract_id}/revoke`): Needed for **STOP / Revoke** on an `ACTIVE` contract (currently `404`).
4. **`POST /api/v1/executions`**: Mount execution router for **Start Run** on `/control` (currently `404`).
5. **`GET /api/v1/audit`**: Add audit trail endpoint for `/audit` (currently `404`).
6. **Tool Name Alignment (B + Habib)**: `app/services/policy.py` uses `get_pods`, `get_pod_logs`, `scale_deployment`, `restart_deployment`, whereas `gateway/mcp_server.py` exposes `get_deployment` and `read_logs`.
