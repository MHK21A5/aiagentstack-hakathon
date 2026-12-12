# AgentShield Windows Runbook

Step-by-step guide to run AgentShield on Windows (PowerShell).

---

## 1. Prerequisites

- **Python** `3.13+` (with `.venv` or `pip install -r requirements.txt -r requirements-dev.txt`)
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

3. Generate `infra/gateway.kubeconfig` (gitignored, scoped to `demo/gateway-sa` with no admin cert/key):
   ```powershell
   .\infra\make-gateway-kubeconfig.ps1
   ```
   **Check:** Writes `infra/gateway.kubeconfig`.
   > **Note:** The ServiceAccount token expires after **8 hours** (`--duration=8h`). Rerun `.\infra\make-gateway-kubeconfig.ps1` whenever the token expires.

4. Verify least-privilege RBAC (23 checks):
   ```powershell
   $env:GATEWAY_KUBECONFIG = (Resolve-Path .\infra\gateway.kubeconfig).Path
   .\infra\verify-rbac.ps1
   ```
   **Check:** Outputs `Result: 23 passed, 0 failed` in real service-account token mode.

---

## 3. Run Backend (`app/`)

From the repo root:

```powershell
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

## 4. Run Gateway / MCP (`gateway/`)

`gateway/mcp_server.py` defaults to `127.0.0.1:8000`, which conflicts with the backend on port `8000`. When running both locally, run the gateway on port `9000`:

```powershell
$env:GATEWAY_KUBECONFIG = (Resolve-Path .\infra\gateway.kubeconfig).Path
$env:AGENTSHIELD_DEV_AUTHORITY = "1"
.\.venv\Scripts\python.exe -c "import uvicorn; from gateway.k8s_reads import KubernetesReadAdapter; from gateway.mcp_server import create_mcp_server; uvicorn.run(create_mcp_server(KubernetesReadAdapter.from_env()).streamable_http_app(), host='127.0.0.1', port=9000)"
```

*(Note: `AGENTSHIELD_DEV_AUTHORITY=1` is for local development only. Keep `infra/gateway.kubeconfig` out of Git.)*

**Check:**
```powershell
Test-NetConnection -ComputerName 127.0.0.1 -Port 9000
```
Expected: `TcpTestSucceeded : True`.

**MCP Smoke Test:**
With the gateway running on port `9000` (and Minikube + `infra/gateway.kubeconfig` ready), run:
```powershell
.\.venv\Scripts\python.exe scripts\mcp_smoke.py
```
This lists registered tools, calls `get_deployment(namespace="demo", name="demo-app")` and `read_logs(namespace="demo", deployment="demo-app", tail_lines=20)`, and verifies that `get_deployment(namespace="other", name="demo-app")` is refused. Override the URL with `$env:MCP_URL` if needed.

---

## 5. Run Frontend (`frontend/`)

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

**Check:** Open `http://localhost:5173` in a browser and confirm `/contract` and `/control` load without CORS errors.

---

## 6. Run Full Stack with Docker Compose

Ensure `infra/gateway.kubeconfig` exists on the host (it is mounted read-only into `gateway` at `/run/secrets/gateway.kubeconfig` and gitignored).

```powershell
docker compose -f infra/docker-compose.yml up --build -d
```

**Checks:**
- UI (Nginx): open `http://localhost:8080`
- Backend health (via Nginx proxy):
  ```powershell
  Invoke-RestMethod http://localhost:8080/api/v1/health
  ```
- Backend direct health:
  ```powershell
  Invoke-RestMethod http://127.0.0.1:8000/health
  ```
- Gateway isolation: `gateway` is attached only to `internal_gateway` (`internal: true`) with no published host ports.

Tear down:
```powershell
docker compose -f infra/docker-compose.yml down -v --remove-orphans
```

---

## 7. Port Table

| Service | Local Dev Port | Compose Host Port | Compose Container Port | Notes |
| --- | --- | --- | --- | --- |
| **Frontend (Vite / Nginx)** | `5173` | `8080` | `80` | Proxies `/api` -> backend `8000` |
| **Backend (`app.main:app`)** | `8000` | `8000` | `8000` | SQLite persisted to `/app/data` |
| **Gateway (`gateway.mcp_server`)** | `9000` *(default `8000`)* | *(none — internal)* | `9000` | Use `9000` locally to avoid conflict with Backend `8000` |
