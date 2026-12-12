# AgentShield Project State Report

> **LEGACY SNAPSHOT:** This report predates the merged frontend/backend/gateway
> integration. Its architectural gaps, port numbers, and completion claims are
> historical; use `docs/RUNBOOK.md` and the current source tree for run steps.

Branch analyzed: `frontend` (local working tree with uncommitted frontend/docs edits).

---

## 1. Architecture as Actually Implemented

- **Frontend (`frontend/`):** React 19 + Vite + TanStack Router/Query UI (`Control`, `Contract`, `Approvals`, `Audit`).
  - Dev server: Vite on `http://localhost:5173` (default), proxying `/api` -> `http://127.0.0.1:8000` (`frontend/vite.config.ts`).
  - Container/Compose (`frontend/Dockerfile`, `infra/docker-compose.yml`, `infra/nginx.conf`): Nginx listens on `80` (mapped `8080:80` on host) and proxies `/api/` -> `http://backend:8000/`.
  - Transport switch (`frontend/src/lib/api/client.ts`): uses `fixtureTransport` (`frontend/src/lib/api/fixtures.ts`) when `VITE_API_URL` is unset, or `realTransport` when `VITE_API_URL` is set.
- **Backend (`app/`):** FastAPI (`app/main.py`) running via Uvicorn on `127.0.0.1:8000`, backed by SQLite (`data/agentshield.db` or `AGENTSHIELD_DB_PATH` in `app/db/database.py`).
  - **Gap:** Backend does not yet call `gateway/` over HTTP or MCP, and `infra/docker-compose.yml` references `../backend` and `../gateway` build contexts whereas the actual directories in this repo are `app/` and `gateway/` (no `backend/` directory or `app/` `Dockerfile` exists).
- **Gateway / MCP (`gateway/`):** FastMCP server (`gateway/mcp_server.py`) on `127.0.0.1:8000/mcp` (streamable HTTP) wrapping `Gateway` (`gateway/boundary.py`) and `KubernetesReadAdapter` (`gateway/k8s_reads.py`), which talks to Kubernetes via `GATEWAY_KUBECONFIG` (`infra/gateway.kubeconfig`, gitignored).
- **Kubernetes (`infra/`):** Minikube cluster with namespaces `demo` and `other`, `demo-app` Deployments (`infra/10-web.yaml`), and `gateway-sa` ServiceAccount/Role (`infra/20-rbac.yaml`).

---

## 2. Backend (`app/`)

- **Mounted Routes (`app/main.py`, `app/api/v1/contracts.py`, `app/api/v1/approvals.py`):**
  - `GET /` -> `200 OK` `RootResponse`
  - `GET /health` -> `200 OK` `HealthResponse`
  - `GET /api/v1/health` -> `200 OK` `HealthResponse`
  - `POST /api/v1/contracts` -> Request: `ContractCreate` -> `201 Created` `ContractResponse` (`422 ErrorResponse`)
  - `GET /api/v1/contracts` -> `200 OK` `list[ContractResponse]`
  - `GET /api/v1/contracts/{contract_id}` -> `200 OK` `ContractResponse` (`404 ErrorResponse`)
  - `POST /api/v1/approvals` -> Request: `ApprovalRequest` (`contract_id`, `contract_version`, `digest`, `decision`) -> `201 Created` `ApprovalResponse` (`404` / `409` / `422 ErrorResponse`)
  - *(Not mounted: `GET /api/v1/approvals`, `POST /api/v1/contracts/revoke`, `POST /api/v1/executions`, `GET /api/v1/audit`.)*
- **SQLite Tables (`app/db/database.py`):**
  - `contracts`: `contract_id` (PK), `version`, `status`, `requested_by`, `agent_json`, `action_json`, `constraints_json`, `policy_decision`, `digest`, `created_at`, `expires_at` (index `idx_contracts_status`).
  - `approvals`: `approval_id` (PK), `contract_id` (FK -> `contracts.contract_id`), `contract_version`, `digest`, `decision` (`APPROVE`/`REJECT`), `approval_status`, `created_at`, `decided_at`, `UNIQUE (contract_id, contract_version)` (index `idx_approvals_contract_id`).
- **State Machines (`app/schemas/v1/`):**
  - `ContractStatus` (`contracts.py`): `DRAFT`, `PENDING_APPROVAL`, `ACTIVE`, `REVOKED`, `EXPIRED`.
  - `ApprovalStatus` (`approvals.py`): `PENDING`, `APPROVED`, `REJECTED`, `REVOKED`, `EXPIRED` (`ApprovalDecision`: `APPROVE`, `REJECT`).
  - `ExecutionStatus` (`executions.py`): `NOT_STARTED`, `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `BLOCKED`, `UNKNOWN` (schema only; no execution route mounted).
- **Policy Rules (`app/services/policy.py`):**
  - Allowlist `DEFAULT_ALLOWED_ACTIONS`: `get_pods`, `list_pods`, `get_deployments`, `describe_pod`, `get_pod_logs`, `scale_deployment`, `restart_deployment`.
  - Non-allowlisted action -> `PolicyDecision.BLOCK`, `ContractStatus.REVOKED`.
  - Allowlisted + `requires_approval=True` -> `PolicyDecision.REVIEW`, `ContractStatus.PENDING_APPROVAL`.
  - Allowlisted + `requires_approval=False` -> `PolicyDecision.ALLOW`, `ContractStatus.ACTIVE`.
  - `PolicyEvaluator` returns human-readable `reason` strings (e.g., `"Action '...' is not in the policy allowlist."`), while `ErrorResponse` uses `ErrorCode` (`errors.py`: `VALIDATION_ERROR`, `POLICY_BLOCKED`, `CONTRACT_NOT_FOUND`, `CONTRACT_EXPIRED`, `CONTRACT_REVOKED`, `CONTRACT_NOT_ACTIVE`, `APPROVAL_REQUIRED`, `APPROVAL_CONFLICT`, `DIGEST_MISMATCH`, `VERSION_MISMATCH`, `EXECUTION_LIMIT_EXCEEDED`, `EXECUTION_FAILED`, `UNAUTHORIZED`, `FORBIDDEN`, `INTERNAL_ERROR`).
- **Digest Logic (`app/utils/digest.py`):**
  - `compute_contract_digest(contract, version=1)`: SHA-256 (`"sha256:" + hexdigest`) over `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)` of `{ contract_version, agent, requested_by, action, constraints }`. Verified via `hmac.compare_digest` in `app/services/approval_service.py`.

---

## 3. Gateway / MCP (`gateway/`)

- **Tools Exposed (`gateway/mcp_server.py`, `gateway/boundary.py`):**
  - `get_deployment(namespace: Literal["demo"], name: Literal["demo-app"]) -> GetDeploymentResult`
  - `read_logs(namespace: Literal["demo"], deployment: Literal["demo-app"], tail_lines: int = 100 [1..200]) -> ReadLogsResult`
  - No write/mutation tools (`scale_deployment`, `restart_deployment`) exist in `gateway/` yet.
- **Kubernetes Access (`gateway/k8s_reads.py`):**
  - `KubernetesReadAdapter.from_env()` loads kubeconfig exclusively from `GATEWAY_KUBECONFIG` (no default kubeconfig fallback) using `kubernetes.config.load_kube_config(..., persist_config=False)`.
  - Uses `AppsV1Api.read_namespaced_deployment` and `CoreV1Api.list_namespaced_pod` / `read_namespaced_pod_log` (capped at `LOG_LIMIT_BYTES = 65_536`).
  - `Gateway.execute()` (`gateway/boundary.py`) validates `Authority` (`contract_id`, `version`, `run_id`, `policy_version="read-v1"`, `status="active"`, `confirmed=True`, `expires_at`, `namespace="demo"`, `deployment="demo-app"`, `allowed_tools`) and calls `authority_provider.claim(action)` before dispatching.
- **Redaction (`gateway/redact.py`):**
  - `redact(text)` scrubs `authorization` headers, `bearer` tokens, `password`/`token`/`secret`/`api_key` pairs, 32+ hex strings, and 40+ char base64 strings with `[REDACTED]`.
- **Port & Execution:**
  - `FastMCP("agentshield-gateway", host="127.0.0.1")` defaults to `127.0.0.1:8000/mcp` (streamable HTTP) when run via `python -m gateway.mcp_server` (with `GATEWAY_KUBECONFIG` and `AGENTSHIELD_DEV_AUTHORITY=1` in dev).

---

## 4. Agent / LangGraph / LLM

- **Status:** **MISSING**
- No LangGraph, LangChain, OpenAI, Anthropic, Gemini, or LLM orchestration code, model config, or LLM env vars exist anywhere in the repository.

---

## 5. Infra (`infra/`)

- **Manifests:**
  - `infra/00-namespaces.yaml`: creates namespaces `demo` and `other`.
  - `infra/10-web.yaml`: creates `Deployment` `demo-app` (`nginx:1.27-alpine`, 1 replica) in `demo` and `other`, plus `Secret` `demo-secret` (`token: "synthetic-do-not-leak"`) in `demo`. *(Note: deployment name is `demo-app`, not `web`.)*
  - `infra/20-rbac.yaml`: creates `ServiceAccount` `gateway-sa` (`automountServiceAccountToken: false`), `Role` `gateway-role`, and `RoleBinding` `gateway-binding` in namespace `demo`:
    - `apps` `deployments`: `get`, `list`; and `patch` on `resourceNames: ["demo-app"]`
    - `apps` `deployments/scale` (`resourceNames: ["demo-app"]`): `get`, `patch`, `update`
    - `""` `pods`: `get`, `list`
    - `""` `pods/log`: `get`
- **Compose & Proxy:**
  - `infra/docker-compose.yml`: defines `frontend` (`8080:80`, `VITE_API_URL=/api`), `backend` (build `../backend`), `gateway` (build `../gateway`) on `edge` and `internal_gateway` (`internal: true`).
  - `infra/nginx.conf`: Nginx on port `80` proxying `/api/` -> `http://backend:8000/`.
  - `infra/.env.example`: fake env vars (`BACKEND_PORT=8000`, `GATEWAY_URL=http://gateway:9000`, `GATEWAY_SHARED_SECRET`, `POLICY_SIGNING_KEY`, `KUBE_TARGET_NAMESPACE=demo`).
- **Scripts:**
  - `infra/reset.ps1`: verifies `minikube` context, deletes `demo` & `other` namespaces, applies `00-namespaces.yaml`, `10-web.yaml`, `20-rbac.yaml`, waits for `demo` deployment readiness.
  - `infra/verify-rbac.ps1`: runs 23 `kubectl auth can-i` checks (8 allowed in `demo`, 15 denied across `demo`/`other`/`kube-system`/cluster) using `GATEWAY_KUBECONFIG` or `--as=system:serviceaccount:demo:gateway-sa`.

---

## 6. Tests

- **Backend & Gateway (`tests/` — run with `python -m pytest -v`):**
  - `tests/conftest.py`: isolated temp SQLite DB fixture.
  - `tests/test_health.py`: `GET /`, `GET /health`, `GET /api/v1/health`.
  - `tests/test_action_schemas.py`, `tests/test_contract_schemas.py`, `tests/test_approval_schemas.py`, `tests/test_execution_schemas.py`: Pydantic v2 strict validation & cross-field invariants.
  - `tests/test_digest.py`: canonical JSON & SHA-256 digest determinism.
  - `tests/test_policy.py`: `ALLOW` / `REVIEW` / `BLOCK` allowlist rules.
  - `tests/test_contract_api.py`: `POST /api/v1/contracts`, `GET /api/v1/contracts`, `GET /api/v1/contracts/{id}`, 404/422 errors.
  - `tests/test_approval_api.py`: `POST /api/v1/approvals` (`APPROVE`/`REJECT`, 409 conflicts, expiry, digest/version mismatch, atomic TX).
  - `tests/test_boundary.py`: `Gateway` boundary enforcement, `Authority` validation, `claim()` refusal/unknown outcomes.
  - `tests/test_mcp_reads.py`: `get_deployment`, `read_logs`, redaction, `KubernetesReadAdapter` (and optional live Minikube test if `GATEWAY_KUBECONFIG` is set).
- **Frontend (`frontend/src/**/*.test.*` — run with `cd frontend; corepack pnpm test`):**
  - `config-drawer.test.tsx`, `confirm-dialog.test.tsx`, `password-input.test.tsx`, `search-provider.test.tsx`, `use-table-url-state.test.ts`, `cookies.test.ts`, `handle-server-error.test.ts`, `utils.test.ts` (template UI/utility tests; no AgentShield feature-page unit tests).
  - `frontend/scripts/contract-check.ts` (`corepack pnpm contract:check`): Zod check against live `GET /api/v1/health` and `GET /api/v1/contracts`.

---

## 7. Frontend Status vs. Backend

- **Matched:**
  - `POST /api/v1/contracts` (`Create Contract` form on `/contract`), `GET /api/v1/contracts`, `GET /api/v1/contracts/{id}`, `POST /api/v1/approvals` (`Confirm`, `Approve once`, `Reject`), `ErrorResponse` parsing, `ContractStatus`, `ApprovalStatus`, `ApprovalDecision`, `PolicyDecision`, `ExecutionStatus`, and Vite `/api` dev proxy (`frontend/vite.config.ts`).
- **Mismatched / Missing on Backend (handled via 404/405 `"Not available on backend yet"` inline notices):**
  - `GET /api/v1/approvals` (`405 Method Not Allowed`), `POST /api/v1/contracts/revoke` (`404`), `POST /api/v1/executions` (`404`), `GET /api/v1/audit` (`404`).
  - `RunState` (`NOT_STARTED` default on `/control`; no backend run model).
  - `CORS` (`CORSMiddleware` absent in `app/main.py`; Vite `/api` proxy required).
  - Tool names: `frontend/src/lib/api/tools.ts` matches `app/services/policy.py` (`scale_deployment`, `restart_deployment`, `get_pods`, `get_pod_logs`, etc.), whereas `gateway/mcp_server.py` uses `get_deployment` and `read_logs`.

---

## 8. Git History & Branches

- **Commits per author (on `HEAD` / `frontend`):**
  - `ntpersonal` (7 commits): P0 AgentShield frontend UI, `frontend/` restructuring & Dockerfile, fixtures/compose/contract-check/evidence template, docs (`PITCH.md`, `WIREFRAMES.md`, `DEMO_SCRIPT.md`, `README.md`), `main` merge, backend `v1` API alignment & `FRONTEND_GAP_REPORT.md`, live contract flow/`NOT_STARTED`/`TOOL_CATALOG`.
  - `MHK21A5` (6 commits): Minikube `demo` env, RBAC & verification scripts (`infra/`), read-only `gateway/boundary.py`, MCP tools (`get_deployment`, `read_logs`), `k8s_reads.py`, `redact.py`, `docs/gateway-handoff.md`, merges from `frontend` and `backend`.
  - `Khamoumahabib` (5 commits): Initial commit and 4 `conductor-sync` commits.
  - `baha-jbeli` (2 commits): `v1` API contract schemas, FastAPI health app, `docs/API_CONTRACT.md`, `fixtures/*.json`, contract/approval SQLite persistence & `POST /api/v1/contracts` + `POST /api/v1/approvals` + tests.
- **Branches with work not in `origin/main`:**
  - `origin/backend`: 0 commits ahead of `origin/main` (already merged into `main`).
  - `origin/mcp`: 0 commits ahead of `origin/main` (already merged into `main`).
  - `origin/frontend`: 4 commits ahead of `origin/main` (`d1abde7`, `978a66b`, `c3139e4`, `8b76cc7`), plus uncommitted local changes on `frontend`.

---

## 9. Gaps vs. Kickoff Plan

| Plan Item | Status | Evidence |
| --- | --- | --- |
| 4 tools (`get_deployment`, `read_logs`, `scale_deployment`, `restart_deployment`) | **PARTIAL** | `gateway/mcp_server.py` has `get_deployment` & `read_logs` only; `app/services/policy.py` lists `scale_deployment`, `restart_deployment`, `get_pods`, `get_pod_logs`, etc. |
| `ALLOW` / `REVIEW` / `BLOCK` policy | **DONE** (contract creation) / **PARTIAL** (runtime) | `app/services/policy.py` evaluates `ContractCreate`; no execution-time dispatch route yet. |
| One-time approval claim | **PARTIAL** | `app/services/approval_service.py` enforces atomic single-decision on `(contract_id, contract_version)`; `Gateway.claim()` in `gateway/boundary.py` has no backend HTTP claim endpoint yet. |
| Revoke (`STOP`) | **PARTIAL** | `ContractStatus.REVOKED` exists (`app/schemas/v1/contracts.py`); UI has `STOP / Revoke` (`frontend/src/features/control/index.tsx`), but `POST /api/v1/contracts/revoke` is **MISSING** in `app/api/v1/contracts.py`. |
| Audit trail | **MISSING** | UI `/audit` exists (`frontend/src/features/audit/index.tsx`), but `GET /api/v1/audit` and audit DB table are absent in `app/`. |
| Benchmark of 50 cases | **MISSING** | No benchmark script or measured data; `docs/EVIDENCE_TEMPLATE.md` is `unmeasured until run`. |
| Docker Compose | **PARTIAL** | `infra/docker-compose.yml` exists, but references `../backend` and `../gateway` (repo has `app/` with no `Dockerfile`, and `gateway/` has no `Dockerfile`). |
| Sandcovery (optional) | **MISSING** | Not present in repo. |

---

## 10. Start Commands, Env Vars & Port Conflicts (Windows)

- **Backend (`app/`):**
  - Command: `uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`
  - Env vars: optional `AGENTSHIELD_DB_PATH` (default `data/agentshield.db`).
- **Gateway MCP (`gateway/`):**
  - Command:
    ```powershell
    $env:GATEWAY_KUBECONFIG = (Resolve-Path .\infra\gateway.kubeconfig).Path
    $env:AGENTSHIELD_DEV_AUTHORITY = "1"
    .\.venv\Scripts\python.exe -m gateway.mcp_server
    ```
  - Env vars: `GATEWAY_KUBECONFIG`, `AGENTSHIELD_DEV_AUTHORITY=1` (dev only).
- **Frontend (`frontend/`):**
  - Command: `cd frontend; corepack pnpm dev` (port `5173`, proxies `/api` -> `http://127.0.0.1:8000`).
  - Env vars (`frontend/.env`): `VITE_API_URL=/api` (or empty for `FIXTURE DATA` mode).
- **Port Conflict:** Both `uvicorn app.main:app` (`127.0.0.1:8000`) and `gateway.mcp_server` (`FastMCP` default `127.0.0.1:8000/mcp`) default to **port `8000`** on localhost, so they will conflict if started simultaneously without changing one port.

---

## 11. Root `src/`, `package.json`, `index.html`

- **What they are:** Leftover scaffold template files (`my-app`, React 18, Vite 7, Tailwind 4, `src/App.tsx` rendering `"Your app will be here"`).
- **Are they used?** **No.** The real AgentShield UI was moved into `frontend/` in commit `3e7a33c`.

---

## 12. Top 10 Risks / Blockers for the Demo (Priority Order)

1. **No backend-to-gateway execution path (`POST /api/v1/executions` & `claim()` missing):** Approving a contract cannot trigger Kubernetes actions yet.
2. **No `scale_deployment` / `restart_deployment` tools in `gateway/mcp_server.py`:** Gateway is currently read-only (`get_deployment`, `read_logs`).
3. **No Agent / LangGraph / LLM loop:** No autonomous agent exists to diagnose incidents or propose contracts/actions.
4. **Tool name & target mismatch (`demo/web` vs `demo/demo-app`, `get_pods` vs `get_deployment`):** `infra/10-web.yaml` deploys `demo-app`, while `/contract` UI defaults to `web` and `TOOL_CATALOG` uses `app/services/policy.py` names rather than `gateway/mcp_server.py` names.
5. **No `POST /api/v1/contracts/revoke` endpoint:** Emergency **STOP / Revoke** on `/control` returns `404`.
6. **No `GET /api/v1/audit` or `GET /api/v1/approvals` endpoints:** `/audit` returns `404` and `/approvals` returns `405`.
7. **Port `8000` conflict between Backend and Gateway MCP:** Both default to `127.0.0.1:8000`.
8. **Docker Compose broken paths & missing Dockerfiles:** `infra/docker-compose.yml` points to `../backend` (repo has `app/`) and neither `app/` nor `gateway/` has a `Dockerfile`.
9. **50-case benchmark & cluster evidence unmeasured:** No benchmark harness exists; `docs/EVIDENCE_TEMPLATE.md` is empty.
10. **No `CORSMiddleware` in `app/main.py`:** Direct browser-to-backend calls without the Vite/Nginx `/api` proxy will be blocked by CORS.
