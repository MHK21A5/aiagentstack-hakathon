# LEGACY PROGRESS SNAPSHOT

> Historical status notes only. Several original Compose, port, kubeconfig
> mount, and fixture descriptions below predate the current merged project.

# Developer C Progress & Readiness Review

Evaluated against the `frontend` branch working tree (`docs/`, `frontend/`, `app/`, `gateway/`, `infra/`).

---

## Tasks 1–7 Evaluation

| Task | Status | Evidence & Notes |
| --- | --- | --- |
| **1. Wireframes (4 views) + 6-scene storyboard** | **DONE** | `docs/WIREFRAMES.md` (4 ASCII wireframes + state vocabulary) and `frontend/docs/DEMO_STORYBOARD.md` (6 scenes). |
| **2. Frontend shell with fixtures, fixture/real switch, loading/empty/failed/stale states, fixture data visibly labeled** | **DONE** | `frontend/src/lib/api/client.ts` (`TRANSPORT_MODE`), `frontend/src/lib/api/fixtures.ts`, `frontend/src/components/fixture-banner.tsx` (`FIXTURE DATA` banner), and loading/empty/error/stale handling across `control`, `contract`, `approvals`, `audit`. |
| **3. Contract + consent controls (target, tools, replica bounds, expiry before confirm; approval cards with tool, normalized args, consequences, deadline; double-click guard; reject flow)** | **DONE** | `frontend/src/features/contract/index.tsx` (Create Contract + Contract Scope + Confirm), `frontend/src/features/approvals/index.tsx` (`inFlightRef` + `pendingIds` double-click guard, `AlertDialog` reject flow, normalized args, `riskText`, `deadline`, `action_digest`). |
| **4. Live audit + stop (polling, REVIEW/APPROVED/EXECUTING/SUCCEEDED/FAILED/UNKNOWN, expiry, revoke, 202 never shown as success, stop notice about in-flight work)** | **PARTIAL / BLOCKED-BY (B)** | **UI is DONE:** 3s polling (`hooks.ts`), `StatusBadge` (`status-badge.tsx`), 1s expiry countdown, `202` -> `APPROVED` mapping (`client.ts`), `AlertDialog` warning `"In-flight work may still complete."` (`control/index.tsx`). **Blocked by B:** `POST /api/v1/contracts/revoke` (`404`), `POST /api/v1/executions` (`404`), `GET /api/v1/approvals` (`405`), and `GET /api/v1/audit` (`404`) are not mounted in `app/`. |
| **5. Integration + usability (keyboard access, labels, errors, stale approvals, defect log with action IDs)** | **PARTIAL / BLOCKED-BY (A & B)** | `frontend/docs/UX_CHECKLIST.md` has the checklist & defect log template, but all checkboxes are `[ ]` (unchecked) and no live end-to-end defects with real action IDs are logged yet because B's execution/audit/revoke routes and A's write tools are missing. |
| **6. Startup + docs (Docker Compose, README, env example, no secrets in browser bundle, gateway private)** | **DONE** | `README.md`, `docs/RUNBOOK.md`, `infra/docker-compose.yml` (`gateway` on `internal_gateway` `internal: true`, no published ports), `infra/nginx.conf`, `frontend/.env.example`, `app/Dockerfile`, `gateway/Dockerfile`. *(Note: `docker compose build/up` has not been executed yet.)* |
| **7. Pitch, real screenshots, demo + backup video, submission checklist** | **PARTIAL / BLOCKED-BY (A & B)** | `docs/PITCH.md` and `docs/DEMO_SCRIPT.md` are written, `frontend/docs/SUBMISSION_CHECKLIST.md` exists. **Missing:** real screenshots, primary + backup demo videos, team names (`[TO FILL]`), and B's measured metrics (`[TO FILL: measured by B]` in `docs/PITCH.md` and `docs/EVIDENCE_TEMPLATE.md`). |

---

## Definition of Done Check

| Criterion | Status | Evidence |
| --- | --- | --- |
| Confirm/start/approve/reject/inspect/revoke with real API data | **PARTIAL / BLOCKED-BY (B)** | `createContract`, `getContract`, `confirmContract`, `approveAction`, `rejectAction`, and `getClusterDeployment` work against `app/` + `gateway/`. `startRun`, `revokeContract`, `getApprovals`, and `getAuditLog` are **blocked by B** (`404`/`405`). |
| Every approval shows target, parameters, risk, expiry | **DONE** (in UI) | `frontend/src/features/approvals/index.tsx` renders `normalizedArgs`, `riskText`, `deadline`, `action_digest`, `reasonCode`. |
| Decision and execution states distinct; stale/uncertain visible | **DONE** | `StatusBadge` distinguishes `ALLOW`/`REVIEW`/`BLOCK` vs `NOT_STARTED`/`PENDING`/`APPROVED`/`RUNNING`/`SUCCEEDED`/`FAILED`/`BLOCKED`/`UNKNOWN`; `Stale data` / `Stale approvals` badges rendered. |
| All fixtures/simulated behavior labeled | **DONE** | `FixtureBanner` (`FIXTURE DATA`) when `VITE_API_URL` is unset; `Cluster (real)` card shows `FIXTURE` badge in fixture mode. |
| README/pitch use verified evidence only | **DONE** | `README.md`, `docs/PITCH.md`, and `docs/EVIDENCE_TEMPLATE.md` explicitly mark unmeasured items as `[TO FILL: measured by B]` / `unmeasured until run`. |

---

## A. Code Review of `frontend/` and Routes It Calls

- **Security & Secrets:**
  - Zero secrets in `frontend/.env.example` or `VITE_*` variables (`VITE_API_URL=/api` only).
  - No `dangerouslySetInnerHTML`, `innerHTML`, or `eval(` found in `frontend/src/`. Log lines / args are rendered as plain React text (`<pre>{JSON.stringify(...)}</pre>`).
- **Accessibility:**
  - `StatusBadge` pairs icons with text labels and `aria-label`; `FixtureBanner` uses `role="status"` and `aria-live="polite"`; `AlertDialog` is used for destructive actions (`STOP / Revoke`, `Reject`).
  - Minor gap: in `frontend/src/features/contract/index.tsx`, the `<Checkbox>` elements inside `<label>` lack explicit `id`/`htmlFor` attributes (wrapped in `<label>`, which works, though `id` + `htmlFor` is cleaner).
- **Bugs / Schema Mismatches:**
  - **`confirmContract()` vs `getContract()` in `client.ts`:** `getContract()` picks `data.find(c => c.status === 'ACTIVE') ?? data.find(c => c.status === 'PENDING_APPROVAL') ?? data[0]`. If an `ACTIVE` contract already exists, creating a new `PENDING_APPROVAL` contract on `/contract` triggers `invalidateQueries(apiKeys.contract)`, which re-runs `getContract()` and switches the displayed contract back to the older `ACTIVE` one!
  - **Contract `replicas` / `tools` in `mapContractResponseToInfo()`:** `ContractResponse` has a single `action.action` string and `constraints.max_executions`, not `replicas.min`/`max` or a `tools[]` array, so `mapContractResponseToInfo()` synthesizes `replicas: { min: 1, max: Math.max(3, replicasParam), current: replicasParam }` and `tools: [c.action.action]`.
  - **Tool catalog vs Gateway MCP:** `frontend/src/lib/api/tools.ts` (`TOOL_CATALOG`) matches `app/services/policy.py` (`scale_deployment`, `restart_deployment`, `get_pods`, `get_pod_logs`, etc.), whereas `gateway/mcp_server.py` exposes `get_deployment` and `read_logs`.
- **Dead / Unused Code:**
  - Root `src/`, `package.json`, `index.html`, `tsconfig.json`, `vite.config.ts` are leftover scaffold files (`my-app`), unused by `frontend/`.
  - `frontend/src/components/layout/sidebar-sponsors.tsx` (if unused from `shadcn-admin`) and template unit tests (`password-input.test.tsx`, etc.) are inherited from `shadcn-admin`.
  - `frontend/src/features/errors/` routes are template error pages.
- **Fresh Clone Breakage Risks:**
  - `frontend/scripts/contract-check.ts` fails with `fetch failed` if run with `VITE_API_URL=/api` (relative URL in Node) or if the backend is not running on `http://127.0.0.1:8000`.
  - `infra/docker-compose.yml` mounts `./gateway.kubeconfig:/run/secrets/gateway.kubeconfig:ro`; on a fresh clone without running `.\infra\make-gateway-kubeconfig.ps1` first, Docker Compose will create a directory instead of a file or fail to mount.

---

## B. Blocked by Developer B or Habib

| Feature / UI View | Blocked By | Missing Route / Tool / Capability |
| --- | --- | --- |
| `/control` — **Start Run** (`POST /api/v1/executions`) | **B** | No execution router or agent run loop (`ExecutionResponse` schema exists in `app/schemas/v1/executions.py`, no route mounted; no LangGraph/MCP client loop). |
| `/control` — **STOP / Revoke** (`POST /api/v1/contracts/revoke`) | **B** | No endpoint to revoke an `ACTIVE` contract (`POST /api/v1/approvals` `REJECT` only works on `PENDING_APPROVAL`). |
| `/approvals` — **Pending Approvals List** (`GET /api/v1/approvals`) | **B** | `app/api/v1/approvals.py` only mounts `POST /api/v1/approvals` (`GET` returns `405`). |
| `/audit` — **Audit Log** (`GET /api/v1/audit`) | **B** | No `/api/v1/audit` endpoint or audit table in `app/db/database.py`. |
| Gateway write execution (`scale_deployment`, `restart_deployment`) | **Habib (A)** | `gateway/mcp_server.py` only exposes `get_deployment` and `read_logs`. |
| Backend-to-Gateway execution claim & dispatch | **B + Habib** | No HTTP authority/claim endpoint in `app/` and no `scale`/`restart` adapter call from `app/` to `gateway/`. |
| Direct Vite -> Backend without proxy | **B** | No `CORSMiddleware` in `app/main.py` (mitigated for dev by `frontend/vite.config.ts` `/api` proxy). |
| Benchmark metrics & Cluster evidence | **B + Habib** | 50-case benchmark (`B`) and before/after + zero-dispatch evidence (`Habib`) in `docs/EVIDENCE_TEMPLATE.md` are unmeasured. |

---

## C. What You Can Do Now Without Waiting (Ordered by Demo Value)

1. **Fix `getContract()` selection in `frontend/src/lib/api/client.ts`:** Prefer `PENDING_APPROVAL` or the most recently created contract (`created_at` descending) so creating a new contract on `/contract` doesn't get shadowed by an older `ACTIVE` contract.
2. **Test the live vertical slice locally:** Run Minikube (`reset.ps1`, `make-gateway-kubeconfig.ps1`, `verify-rbac.ps1`), start Gateway on `:9000`, Backend on `:8000`, and Frontend (`VITE_API_URL=/api`) on `:5173`, and verify `/contract` (create + confirm), `/control` ("Cluster (real)" card), and `corepack pnpm contract:check`.
3. **Verify Docker Compose build & runtime:** Run `docker compose -f infra/docker-compose.yml up --build -d` after generating `infra/gateway.kubeconfig` and test `http://localhost:8080`.
4. **Complete `frontend/docs/UX_CHECKLIST.md`:** Run keyboard navigation (`Tab`, `Enter`, `Escape`) and double-click/error-state checks against the live UI and fill in the checkboxes.
5. **Confirm team names & handles:** Replace `[TO FILL]` in `README.md`, `docs/PITCH.md`, and `frontend/docs/SUBMISSION_CHECKLIST.md`.

---

## D. `git fetch origin` & `origin/main` Check

- `git fetch origin` failed in this sandbox with `error: cannot open '.git/FETCH_HEAD': Permission denied` (no network/`.git/FETCH_HEAD` write access in sandbox).
- Against the locally cached `origin/main` (latest commit `e04dd47 Merge backend contract lifecycle update into mcp`):
  - `git log HEAD..origin/main --oneline` returned **empty** (`0` unmerged commits from cached `origin/main`, as `978a66b` already merged `main` into `frontend`).
  - *(Run `git fetch origin && git log HEAD..origin/main --oneline` outside the sandbox to verify remote `origin/main`.)*

---

## E. Next 5 Actions

1. Fix `getContract()` ordering in `frontend/src/lib/api/client.ts` so newly created `PENDING_APPROVAL` contracts are not shadowed by older `ACTIVE` contracts.
2. Run `git fetch origin && git log HEAD..origin/main --oneline` in a normal terminal to confirm `origin/main` status.
3. Boot Minikube + `reset.ps1` + `make-gateway-kubeconfig.ps1` + Gateway (`:9000`) + Backend (`:8000`) + Frontend (`:5173`) and verify `Cluster (real)` and `Create Contract` -> `Confirm` end-to-end.
4. Sync with **B** on the 4 missing backend routes (`GET /api/v1/approvals`, `POST /api/v1/contracts/revoke`, `POST /api/v1/executions`, `GET /api/v1/audit`) and with **Habib** on `scale_deployment` / `restart_deployment` in `gateway/mcp_server.py`.
5. Run `docker compose -f infra/docker-compose.yml up --build -d` and verify `http://localhost:8080` + `http://localhost:8080/api/v1/health`.
