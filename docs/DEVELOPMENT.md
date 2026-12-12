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
3. Paste the example payload from [fixtures/contract_create.json](../fixtures/contract_create.json) and click **Execute**:

```json
{
  "agent": {
    "agent_id": "agent-k8s-remediator-01",
    "agent_name": "Kubernetes Remediation Agent"
  },
  "requested_by": "sre-oncall@agentshield.local",
  "action": {
    "action": "scale_deployment",
    "target": "deployment/checkout-api",
    "namespace": "prod-checkout",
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
