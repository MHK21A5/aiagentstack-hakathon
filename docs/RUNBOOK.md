# AgentShield Windows Runbook

Step-by-step guide to run AgentShield on Windows (PowerShell).

---

## 1. Prerequisites

- **Python** `3.13+` (with `.venv` and `pip install -r requirements.txt -r requirements-dev.txt`)
- **Node.js** `22+` and **pnpm** via Corepack (`corepack enable`)
- **Docker Desktop** (for Compose mode)
- **Minikube** & **kubectl** (for Kubernetes cluster & RBAC verification)

---

## 2. Start Minikube & Reset Demo Cluster

1. Start Minikube:
   ```powershell
   minikube start
   ```
   **Check:** `kubectl config current-context` outputs `minikube` and `kubectl cluster-info` succeeds.

2. Reset and apply `demo` / `other` namespaces, `demo-app` deployments, and `gateway-sa` RBAC:
   ```powershell
   .\infra\reset.ps1
   ```
   **Check:** Outputs `Reset complete.` and lists `deployment.apps/demo-app` (`1/1` ready) in namespace `demo`.

3. Generate `infra/gateway.kubeconfig` and `infra/gateway.container.kubeconfig` (gitignored, scoped to `demo/gateway-sa`):
   ```powershell
   .\infra\make-gateway-kubeconfig.ps1 -Hours 8
   ```
   **Check:** Writes the host-test kubeconfig and the gateway-container kubeconfig. Never copy either into `app/` or the frontend.
   > **Note:** The ServiceAccount token expires after **8 hours** (`--duration=8h`). Rerun `.\infra\make-gateway-kubeconfig.ps1` whenever the token expires.

4. Verify least-privilege RBAC (23 checks):
   ```powershell
   $env:GATEWAY_KUBECONFIG = (Resolve-Path .\infra\gateway.kubeconfig).Path
   .\infra\verify-rbac.ps1
   ```
   **Check:** Outputs `Result: 23 passed, 0 failed` in real service-account token mode.

---

## 3. One-Command Local Startup (Recommended)

From the repository root (after `.venv` and `infra/gateway.kubeconfig` are ready):

```powershell
.\infra\start-dev.ps1
```

This opens 3 PowerShell windows (Backend `:8000`, Gateway `:9000`/`:9001`, Frontend `:5173`), waits for `/api/v1/health`, provisions the dev `ADMIN` user, creates and confirms the `demo/demo-app` contract, and starts the gateway pinned to that contract ID without `AGENTSHIELD_DEV_AUTHORITY`.

To stop all 3 windows:
```powershell
.\infra\stop-dev.ps1
```

---

## 4. First `ADMIN` User Bootstrap

`POST /api/v1/auth/register` always creates a least-privileged `AGENT` user. The first `ADMIN` account is provisioned automatically on backend startup (`app/main.py` -> `AuthService.provision_initial_admin_from_env()`) when both environment variables are set:

- `AGENTSHIELD_ADMIN_USERNAME`
- `AGENTSHIELD_ADMIN_PASSWORD`

If the username does not yet exist in SQLite (`data/agentshield.db`), the backend creates it with role `ADMIN` and records an `AUTH_REGISTERED` audit event.

---

## 5. Manual Startup: Backend (`app/`)

From the repo root:

```powershell
$env:GATEWAY_SHARED_SECRET = "fake-dev-gateway-secret-change-me"
$env:GATEWAY_INTERNAL_URL = "http://127.0.0.1:9001"
$env:AGENTSHIELD_EXECUTOR = "gateway"
$env:GATEWAY_URL = "http://127.0.0.1:9000/mcp"
$env:AGENTSHIELD_ADMIN_USERNAME = "dev-admin"
$env:AGENTSHIELD_ADMIN_PASSWORD = "dev-admin-password-change-me"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Optional env var:
- `$env:AGENTSHIELD_DB_PATH = "data/agentshield.db"` (default)

**Health check:**
```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```
Expected: `status: "healthy"`, `service: "agentshield-api"`, `api_version: "v1"`.

---

## 6. Manual Startup: Gateway (`gateway.runtime`)

The gateway runs two listeners via `python -m gateway.runtime`:
- MCP server on `127.0.0.1:9000` (`/mcp`)
- Private execution API on `127.0.0.1:9001` (`/internal/v1/execute`)

> **Important:**
> - `gateway.runtime` uses real backend authority (`HttpAuthorityProvider`) and is pinned to a single `AGENTSHIELD_CONTRACT_ID`. If you create a new contract, restart the gateway with the new `AGENTSHIELD_CONTRACT_ID`.
> - Ensure `AGENTSHIELD_DEV_AUTHORITY` is **unset** (`Remove-Item Env:AGENTSHIELD_DEV_AUTHORITY -ErrorAction SilentlyContinue`).
> - `infra/gateway.kubeconfig` expires after **8 hours**; rerun `.\infra\make-gateway-kubeconfig.ps1` when expired.

```powershell
Remove-Item Env:AGENTSHIELD_DEV_AUTHORITY -ErrorAction SilentlyContinue
$env:GATEWAY_KUBECONFIG = (Resolve-Path .\infra\gateway.kubeconfig).Path
$env:GATEWAY_SHARED_SECRET = "fake-dev-gateway-secret-change-me"
$env:AGENTSHIELD_BACKEND_URL = "http://127.0.0.1:8000"
$env:AGENTSHIELD_CONTRACT_ID = "<contract-uuid>"
$env:GATEWAY_HOST = "127.0.0.1"
$env:GATEWAY_PORT = "9000"
$env:GATEWAY_INTERNAL_HOST = "127.0.0.1"
$env:GATEWAY_INTERNAL_PORT = "9001"
.\.venv\Scripts\python.exe -m gateway.runtime
```

**Checks:**
```powershell
Test-NetConnection -ComputerName 127.0.0.1 -Port 9000
Test-NetConnection -ComputerName 127.0.0.1 -Port 9001
```

**MCP Smoke Test:**
With the gateway running on port `9000` (and Minikube + `infra/gateway.kubeconfig` ready):
```powershell
.\.venv\Scripts\python.exe scripts\mcp_smoke.py
```

---

## 7. Manual Startup: Frontend (`frontend/`)

1. Configure `frontend/.env` (or leave `VITE_API_URL` empty for `FIXTURE DATA` mode):
   ```powershell
   Copy-Item frontend\.env.example frontend\.env
   ```
   `VITE_API_URL=/api` uses the Vite dev proxy in `frontend/vite.config.ts` to forward `/api/*` -> `http://127.0.0.1:8000`.

2. Install and start:
   ```powershell
   cd frontend
   corepack pnpm install
   corepack pnpm dev
   ```

**Check:** Open `http://localhost:5173` in a browser and sign in with your `ADMIN` account.

---

## 8. Run Full Stack with Docker Compose

Ensure `infra/gateway.container.kubeconfig` exists on the host (mounted read-only into `gateway` at `/run/secrets/gateway.kubeconfig` and gitignored).

```powershell
docker compose --env-file infra/.env -f infra/docker-compose.yml up --build -d
```

Before starting, copy `infra/.env.example` to `infra/.env` and set the local
`GATEWAY_SHARED_SECRET`, `AGENTSHIELD_ADMIN_USERNAME`,
`AGENTSHIELD_ADMIN_PASSWORD`, and `AGENTSHIELD_CONTRACT_ID` values. Keep
`AGENTSHIELD_EXECUTOR=gateway` for real execution; explicitly selecting
`mock` runs simulated execution. The gateway MCP listener requires a real
active contract ID for its read tools; the browser-to-backend execution path
uses each stored contract ID and does not depend on that MCP pin.

**Checks:**
- UI (Nginx): open `http://localhost:8081`
- Backend health (via Nginx proxy):
  ```powershell
  Invoke-RestMethod http://localhost:8081/api/v1/health
  ```
- Backend direct health:
  ```powershell
  Invoke-RestMethod http://127.0.0.1:8000/health
  ```
- Gateway isolation: `gateway` is attached only to `internal_gateway` (`internal: true`) and `kube_egress` with no published host ports.

Tear down:
```powershell
docker compose -f infra/docker-compose.yml down -v --remove-orphans
```

---

## 9. Port Table

| Service | Local Dev Port | Compose Host Port | Compose Container Port | Notes |
| --- | --- | --- | --- | --- |
| **Frontend (Vite / Nginx)** | `5173` | `8081` | `80` | Proxies `/api` -> backend `8000` |
| **Backend (`app.main:app`)** | `8000` | `127.0.0.1:8000` | `8000` | SQLite persisted to `/app/data` |
| **Gateway MCP (`gateway.runtime`)** | `9000` | *(none — internal)* | `9000` | `/mcp` read-only MCP listener |
| **Gateway Execute (`gateway.runtime`)** | `9001` | *(none — internal)* | `9001` | `/internal/v1/execute` private listener |
