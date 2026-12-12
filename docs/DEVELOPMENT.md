# AgentShield Backend Development Guide

## Prerequisites

- Python `3.13.5` (compatible with Pydantic `2.x`)

## 1. Install Dependencies

Install the backend dependencies from [requirements.txt](../requirements.txt):

```bash
pip install -r requirements.txt
```

## 2. SQLite Database Configuration

Contracts are stored locally in SQLite using parameterized queries in [app/db/database.py](../app/db/database.py).

- **Default database path**: `data/agentshield.db`
- **Custom path override**: set the `AGENTSHIELD_DB_PATH` environment variable:

```bash
# PowerShell
$env:AGENTSHIELD_DB_PATH="data/custom_agentshield.db"

# Bash
export AGENTSHIELD_DB_PATH=data/custom_agentshield.db
```

Tables (`contracts`) are created automatically on application startup via FastAPI `lifespan`.

## 3. Start the FastAPI Server

Run the API locally with Uvicorn:

```bash
uvicorn app.main:app --reload
```

Or explicitly bind host and port:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI documentation is available once running at:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## 4. Access Health Endpoints

Verify the service using any HTTP client or browser:

- Root metadata: `GET http://127.0.0.1:8000/`
- Unversioned health check: `GET http://127.0.0.1:8000/health`
- Versioned (`v1`) health check: `GET http://127.0.0.1:8000/api/v1/health`

Example with `curl`:

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/v1/health
```

Expected response from `/health` and `/api/v1/health`:

```json
{
  "status": "healthy",
  "service": "agentshield-api",
  "api_version": "v1"
}
```

## 5. Create, List, and Retrieve Contracts

### Create a Contract via Swagger UI
1. Start the server and open `http://127.0.0.1:8000/docs`.
2. Expand **`POST /api/v1/contracts`** (`Contracts` tag) and click **Try it out**.
3. Copy and paste the example payload below and click **Execute**:

#### Copy example JSON for Swagger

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

### List & Retrieve Contracts via `curl`

```bash
# List all contracts (returns [] when empty)
curl http://127.0.0.1:8000/api/v1/contracts

# Retrieve one contract by UUID (returns HTTP 404 ErrorResponse if missing)
curl http://127.0.0.1:8000/api/v1/contracts/<contract_id>
```

## 6. Policy Rules & Allowlist

Policy evaluation lives in [app/services/policy.py](../app/services/policy.py) and is decoupled from FastAPI routes.

**Initial allowlisted actions (`DEFAULT_ALLOWED_ACTIONS`):**
- `get_pods`
- `list_pods`
- `get_deployments`
- `describe_pod`
- `get_pod_logs`
- `scale_deployment`
- `restart_deployment`

**Deterministic rules:**
- **Non-allowlisted action** -> `PolicyDecision.BLOCK`, initial `ContractStatus.REVOKED` (never `ACTIVE` or `PENDING_APPROVAL`).
- **Allowlisted action + `requires_approval: true`** -> `PolicyDecision.REVIEW`, initial `ContractStatus.PENDING_APPROVAL`.
- **Allowlisted action + `requires_approval: false`** -> `PolicyDecision.ALLOW`, initial `ContractStatus.ACTIVE`.

## 7. Server-Side Digest Generation

Digest computation lives in [app/utils/digest.py](../app/utils/digest.py).

- **Algorithm**: `sha256:<lowercase-hex>` computed from canonical JSON (`sort_keys=True`, `separators=(",", ":")`, UTF-8).
- **Included fields**:
  - `contract_version` (`1` on creation)
  - `agent` (`agent_id`, `agent_name`)
  - `requested_by`
  - `action` (`action`, `target`, `namespace`, `parameters`)
  - `constraints` (`requires_approval`, `max_executions`, `expires_in_seconds`)
- Client-supplied `digest` fields are rejected by `ContractCreate` (`extra="forbid"`).

## 8. Run All Tests

Execute the complete test suite (all tests automatically use an isolated temporary SQLite database via `tests/conftest.py`):

```bash
python -m pytest -v
```

## 9. MCP Gateway Server (Step 5)

AgentShield exposes policy-gated Kubernetes MCP tools using the official Python MCP SDK (`mcp>=1.5.0,<2.0.0`).

### Architecture
- [app/mcp/gateway.py](../app/mcp/gateway.py): `AgentShieldMCPGateway` validates tool inputs against `ContractCreate`, delegates to `ContractService` (`PolicyEvaluator` + `compute_contract_digest` + `ContractDatabase`), and returns structured `ALLOW` / `REVIEW` / `BLOCK` decisions without executing any action.
- [app/mcp/server.py](../app/mcp/server.py): `create_mcp_server()` registers tools on `FastMCP` and runs over `stdio` by default (configurable via `AGENTSHIELD_MCP_TRANSPORT`).

### Launch the MCP Server

```bash
python -m app.mcp.server
```

### Exposed MCP Tools
- Allowlisted tools: `get_pods`, `list_pods`, `get_deployments`, `describe_pod`, `get_pod_logs`, `scale_deployment`, `restart_deployment`
- General policy-evaluated tool: `evaluate_k8s_action`

### Security & Audit Notes
- Every contract creation, approval decision/failure, and MCP tool evaluation is recorded in the append-only `audit_logs` SQLite table with automatic secret redaction.
- Read-only audit endpoints:
  - `GET /api/v1/audit-logs` (supports `agent_id`, `contract_id`, `action_name`, `decision`, `start_time`, `end_time`, `limit`, `offset`)
  - `GET /api/v1/audit-logs/{event_id}`
- **No action is executed in Step 5 or Step 6** (`"executed": false` in all `ALLOW`, `REVIEW`, and `BLOCK` responses).

## 10. Kubernetes Sandbox Executor (Step 9)

Select the execution adapter via `AGENTSHIELD_EXECUTOR`:
- `mock` (default): `LocalMockSandboxAdapter`
- `gateway`: `GatewayExecutionAdapter`
- `kubernetes`: `KubernetesSandboxAdapter` (uses the official `kubernetes` Python client against local Minikube/kubeconfig)

Environment variables for `AGENTSHIELD_EXECUTOR=kubernetes`:
- `AGENTSHIELD_KUBECONFIG`: optional path to kubeconfig (defaults to `~/.kube/config`)
- `AGENTSHIELD_KUBE_CONTEXT`: optional kubeconfig context (for example, `minikube`)
- `AGENTSHIELD_K8S_NAMESPACE`: sandbox namespace (default `demo`)
- `AGENTSHIELD_K8S_ALLOWED_NAMESPACES`: comma-separated allowed namespaces (default `{AGENTSHIELD_K8S_NAMESPACE}`)
- `AGENTSHIELD_K8S_SANDBOX_IMAGE`: fixed server-side sandbox image (default `busybox:1.36.1`)

## 11. End-to-End Kubernetes Execution Validation (Step 10)

Read-only actions (`get_pods`, `list_pods`, `get_deployments`, `describe_pod`, `get_pod_logs`) are also permitted in the `agentshield` namespace.

Run the isolated unit/regression suite (live Kubernetes test skipped by default):

```powershell
python -m pytest -v
```

Run the opt-in live Kubernetes end-to-end validation test against the configured cluster (`agentshield` namespace, using `AGENTSHIELD_EXECUTOR=kubernetes` without requiring `GATEWAY_KUBECONFIG`):

```powershell
$env:AGENTSHIELD_RUN_LIVE_K8S_TESTS="true"
python -m pytest -v tests/test_e2e_k8s_execution.py -k live_k8s
```

## 12. Production Security Configuration (Step 12)

When `AGENTSHIELD_ENV=production`:
- `AGENTSHIELD_JWT_SECRET` is mandatory and must be at least 32 bytes.
- `AGENTSHIELD_JWT_EXPIRE_MINUTES` (when set) must be an integer in `1..1440`.
- `AGENTSHIELD_ADMIN_PASSWORD` (if bootstrap env provisioning is enabled) must be at least 8 characters.
- Interactive Swagger/OpenAPI routes (`/docs`, `/redoc`, `/openapi.json`) return `404` unless `AGENTSHIELD_ENABLE_DOCS=true`.
- Unauthenticated network MCP transports (`sse`, `streamable-http`) are refused by `app.mcp.server`.
- Optional HTTP hardening env vars:
  - `AGENTSHIELD_MAX_REQUEST_BYTES`: max JSON request size in bytes (default `1048576`).
  - `AGENTSHIELD_TRUSTED_HOSTS`: comma-separated allowed `Host` headers.
  - `AGENTSHIELD_CORS_ORIGINS`: comma-separated allowed CORS origins.

## 13. Cluster Read-Through Endpoint Security (Step 13)

- `GET /api/v1/cluster/deployment` requires a valid Bearer JWT and holds RBAC role `ADMIN`, `APPROVER`, or `AUDITOR` (`AGENT` receives `403 FORBIDDEN` so self-registered agents cannot bypass contract/policy controls).
- Successful `200` responses preserve the existing `ClusterDeploymentStatus` contract unchanged.
- Gateway failures return HTTP `502` with a generic `ErrorResponse` (`EXECUTION_FAILED`, `"Cluster gateway is currently unreachable."`, `details: null`), keeping internal `gateway_url` and raw exception details out of client responses and audit metadata.


