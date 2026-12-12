# AgentShield — Human in Command

## Current merged-project setup (authoritative)

This section describes the current `app/`, `gateway/`, and `frontend/` tree.
Older snapshots below are retained as **legacy** material and may describe
earlier branches.

### First run

1. Start and reset the demo cluster using `infra/reset.ps1`.
2. Generate both gateway kubeconfig files with
   `.\infra\make-gateway-kubeconfig.ps1 -Hours 8`. Keep both generated files
   local; the kubeconfig is mounted only in the gateway container.
3. Copy `infra/.env.example` to `infra/.env`. Set the local values for
   `GATEWAY_SHARED_SECRET`, `AGENTSHIELD_ADMIN_USERNAME`,
   `AGENTSHIELD_ADMIN_PASSWORD`, and `AGENTSHIELD_CONTRACT_ID`; use
   `AGENTSHIELD_EXECUTOR=gateway` for real execution.
4. Start the stack with
   `docker compose --env-file infra/.env -f infra/docker-compose.yml up --build -d`.
   The Compose frontend is at `http://localhost:8081`; the backend is published
   only on `127.0.0.1:8000`. Gateway ports are not host-published.
5. Sign in with the bootstrapped ADMIN account, create a `demo/demo-app`
   contract, approve it when policy returns REVIEW, then go to Control and
   press **Execute Contract**. Approval records consent; it does not dispatch.

The gateway MCP listener uses `AGENTSHIELD_CONTRACT_ID` as its process-level
read authority. The browser execution path passes its stored contract ID to the
backend, which calls the private gateway endpoint. The UI does not need to call
an agent-facing MCP tool.

For a pre-existing root-owned data volume, repair ownership inside the backend
container as root with `chown -R 10001:10001 /app/data`.

## Legacy frontend-branch snapshot (historical; not current run instructions)

AgentShield is a bounded execution-contract, policy-gating, and human-in-the-loop control plane for autonomous Kubernetes operations.

Operators confirm a scoped execution contract (target, allowed tools, replica bounds, and duration), monitor live runs, approve or reject sensitive mutations with digest and version checks, and inspect a chronological audit log.

---

## Architecture

```
+-------------------+      /api/*       +-------------------+   internal_gateway   +-------------------+      +-------------------+
|  AgentShield UI   | ----------------> |      Backend      | -------------------> |      Gateway      | ---> |    Kubernetes     |
|  (Nginx :8080:80) |   (same-origin)   |  (FastAPI/API     |   (internal: true,   |  (Adapter :9000)  |      |  (namespace: demo)|
|  frontend/        |                   |   port 8000)      |    no host ports)    |                   |      |                   |
+-------------------+                   +-------------------+                      +-------------------+      +-------------------+
```

- **UI (`frontend/`):** Served by Nginx on port `8080` (`80` in container). Proxies `/api/` to `http://backend:8000/` so no CORS headers or embedded secrets are needed in the static bundle.
- **Backend:** Evaluates policy (`ALLOW` / `REVIEW` / `BLOCK`), manages the contract lifecycle, queues single-use approvals (`202` -> `APPROVED`), and serves the audit log.
- **Gateway:** Attached only to `internal_gateway` (`internal: true`) with no host ports published; executes approved actions against the target Kubernetes namespace (`demo`).

---

## Quick Start

### 1. Frontend (Fixture Mode or Live Backend)

When `VITE_API_URL` is unset, the UI runs against `frontend/src/lib/api/fixtures.ts` and displays a **`FIXTURE DATA`** banner at the top of every page.

```bash
cd frontend
corepack pnpm install
corepack pnpm dev        # Vite dev server at http://localhost:5173
```

Other frontend commands:

```bash
corepack pnpm build      # TypeScript check (tsc -b) + production bundle (dist/)
corepack pnpm lint       # ESLint
corepack pnpm test       # Vitest (headless Playwright)
VITE_API_URL=http://localhost:8000 corepack pnpm contract:check
```

### 2. Backend

> **Note:** On the `frontend` branch, `backend/` and `gateway/` source directories are not present in this working tree; they are built from `../backend` and `../gateway` in `infra/docker-compose.yml` when combined with the backend/infra branches.

When `backend/` is present, configure `infra/.env` (see **Environment Variables** below) and run the backend on `BACKEND_PORT=8000`, then point the frontend at it with `VITE_API_URL=http://localhost:8000`.

### 3. Docker Compose (Full Stack)

```bash
cp infra/.env.example infra/.env
docker compose -f infra/docker-compose.yml up --build -d
```

Open `http://localhost:8080`. Nginx serves the static UI and proxies `/api/*` to `backend:8000`.

To tear down and reset:

```bash
docker compose -f infra/docker-compose.yml down -v --remove-orphans
```

---

## Environment Variables

All values below are **fake development values**. Never commit real secrets or `.env` files.

### `frontend/.env.example`

| Variable | Example (Fake / Default) | Description |
| --- | --- | --- |
| `VITE_API_URL` | *(empty)* or `https://api.agentshield.example.com` or `/api` | Leave empty for local `FIXTURE DATA` mode; set to backend URL (or `/api` behind Nginx) for live mode. Never put secrets in `VITE_*`. |

### `infra/.env.example`

| Variable | Example (Fake) | Description |
| --- | --- | --- |
| `BACKEND_PORT` | `8000` | Port the backend service listens on |
| `GATEWAY_URL` | `http://gateway:9000` | Internal URL for the gateway service |
| `GATEWAY_SHARED_SECRET` | `fake-dev-gateway-secret-change-me` | Shared secret between backend and gateway |
| `POLICY_SIGNING_KEY` | `fake-dev-signing-key-change-me` | Signing key for policy/contract verification |
| `KUBE_TARGET_NAMESPACE` | `demo` | Target Kubernetes namespace |

---

## Project Layout

```
.
├── docs/
│   ├── DEMO_SCRIPT.md          # 4-minute timed spoken demo script
│   ├── EVIDENCE_TEMPLATE.md    # Evidence checklist (unmeasured until run)
│   ├── PITCH.md                # Short (150w) and long (400w) pitch
│   └── WIREFRAMES.md           # ASCII wireframes (4 views) & state vocabulary
├── frontend/                   # AgentShield Control Center UI (Vite + React + TS)
│   ├── docs/                   # Frontend handoff, storyboard, UX & submission checklists
│   ├── fixtures/               # JSON payload fixtures
│   ├── src/
│   │   ├── components/         # Shared UI, StatusBadge, FixtureBanner, layout
│   │   ├── features/           # Views: control, contract, approvals, audit
│   │   ├── lib/api/            # Types, client, fixtures, hooks, reason codes
│   │   └── routes/             # TanStack Router routes
│   ├── .env.example
│   ├── Dockerfile
│   └── package.json
├── infra/                      # Docker Compose, Nginx proxy, security checklist
│   ├── .env.example
│   ├── docker-compose.yml
│   ├── nginx.conf
│   └── README.md
├── LICENSE
└── README.md
```

---

## Honest Status Table

| Area | Status | Notes |
| --- | --- | --- |
| Control Center UI (`/control`, `/contract`, `/approvals`, `/audit`) | **Done** | Implemented with `fixtureTransport` and `realTransport`, 3s polling, 1s expiry countdown, double-click guard, and `AlertDialog` confirmations |
| Frontend Handoff, Storyboard, UX & Submission Docs | **Done** | Located in `frontend/docs/` and `docs/` |
| Infra Compose & Nginx `/api` Proxy | **In progress** | `infra/docker-compose.yml`, `infra/nginx.conf`, and `infra/.env.example` present; security-boundary checklist in `infra/README.md` pending verification |
| Backend & Gateway Integration (`backend/`, `gateway/`) | **In progress** | Not on `frontend` branch; API questions tracked in `frontend/docs/FRONTEND_HANDOFF.md` |
| Cluster & Security Evidence (Habib) | **Unmeasured** | All 5 checks in `docs/EVIDENCE_TEMPLATE.md` are `unmeasured until run` |
| Backend & Benchmark Metrics (B) | **Unmeasured** | All 4 metrics in `docs/EVIDENCE_TEMPLATE.md` are `unmeasured until run` |

---

## Team

| Role | Name / Handle |
| --- | --- |
| **A — Frontend / UI** | `[TO FILL]` |
| **B — Backend & Benchmarks** | `[TO FILL]` |
| **C — Infra / Security (Habib)** | `[TO FILL]` |

---

## Credits

UI based on [shadcn-admin](https://github.com/satnaing/shadcn-admin) by satnaing, [MIT License](LICENSE).
## Legacy prototype README snapshot (historical; not current architecture)

AgentShield includes a Control Center frontend and an experimental Python
gateway boundary. The frontend runs with fixture data by default; no live
backend is connected yet.

## Run the frontend

```powershell
cd frontend
corepack pnpm install
corepack pnpm dev
```

Open the local URL printed by Vite. Leave `VITE_API_URL` unset to use the
interactive fixture demo. Only set it when a compatible backend is available.

To build and test the frontend:

```powershell
corepack pnpm build
corepack pnpm test
```

## Run the Python gateway tests

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

See [frontend documentation](frontend/README.md) for UI details and the
[gateway handoff](docs/gateway-handoff.md) for the proposed backend interface,
current limitations, and next steps. The gateway has no production provider,
HTTP routes, MCP transport, or Kubernetes adapter yet.
### End of retained legacy snapshot
