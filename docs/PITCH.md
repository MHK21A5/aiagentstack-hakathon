# AgentShield Pitch

> All metrics in this document are **[TO FILL: measured by B]**. No invented numbers or benchmark claims are included.

---

## Short Version (~150 words)

**One-liner:** AgentShield is a bounded execution-contract and human-in-the-loop control plane for autonomous infrastructure agents.

**Problem:** Giving AI agents direct cluster access risks unbounded mutations, unreviewed destructive calls (like `kubectl.delete_pod`), and opaque execution trails.

**Solution:** AgentShield enforces a scoped execution contract before an agent runs. Every tool call is evaluated into `ALLOW`, `REVIEW`, or `BLOCK`. Read-only tools (`http.probe`, `logs.tail`) pass as `ALLOW`; out-of-scope tools are stopped as `BLOCK` before reaching the gateway or adapter; state-changing tools (`kubectl.scale`, `kubectl.rollout_restart`) pause in `REVIEW` until an operator clicks **Approve once** (with `action_digest` and `expected_version` checks) or **Reject**. Operators can trigger **STOP / Revoke** at any time, and every decision is recorded in a chronological audit log.

**Status & Metrics:** Policy evaluation latency: **[TO FILL: measured by B]**; approval queue-to-execution latency: **[TO FILL: measured by B]**; revocation propagation: **[TO FILL: measured by B]**.

---

## Long Version (~400 words)

### One-Liner
AgentShield is a scoped execution-contract, policy-gating, and human-approval control plane that keeps autonomous Kubernetes operations bounded, reversible, and auditable.

### Problem
Infrastructure agents can diagnose incidents faster than manual triage, but unconstrained tool access creates unacceptable operational risk. Without hard boundaries, an agent can call destructive operations outside its intended blast radius, exceed replica limits, or execute stale actions without operator consent.

### Solution
AgentShield places a policy and approval boundary between the agent/UI and the Kubernetes execution gateway. Before any run begins, an operator reviews and confirms a scoped **Execution Contract** specifying the target (`demo/web`), allowed tools (`kubectl.scale`, `kubectl.rollout_restart`, `http.probe`, `logs.tail`), replica bounds (`1-3`), and duration (`30 min`).

### How It Works
`Contract -> ALLOW / REVIEW / BLOCK -> Human Approval -> Audit`

1. **Contract:** The operator confirms the scoped contract on `/contract`, locking target, tools, replica bounds, and expiry.
2. **Policy Gate (`ALLOW` / `REVIEW` / `BLOCK`):**
   - `ALLOW`: Read-only tools (`http.probe`, `logs.tail`) execute within contract bounds.
   - `BLOCK`: Out-of-contract or policy-violating calls (e.g., `kubectl.delete_pod`) are rejected with `BLOCK` + `FAILED` and never reach the gateway/adapter.
   - `REVIEW`: Mutating tools (`kubectl.scale`, `kubectl.rollout_restart`) enter the `/approvals` queue with normalized arguments, risk text, deadline, `action_digest`, and `version`.
3. **Human Approval:** Clicking **Approve once** sends `{ action_digest, expected_version }` to `POST /actions/{id}/approve`. HTTP `202` transitions the action to `APPROVED` (queued, never prematurely `SUCCEEDED`). Clicking **Reject** records `BLOCK` + `FAILED`. Clicking **STOP / Revoke** on `/control` revokes the contract (`REVOKED`), stops new runs (`STOPPED`), and disables approvals across views (warning that in-flight work may still complete).
4. **Audit:** `/audit` polls every 3s for a chronological trail of decisions, states, reason codes, and action IDs.

### Demo Flow (6 Scenes)
1. **Delegate** (`/contract`): Confirm scoped contract `ctr_demo_web_01`.
2. **Diagnose** (`/control`): Verify `ACTIVE` status, 1s expiry countdown, and launch a bounded run.
3. **Block** (`/audit`): Observe `kubectl.delete_pod` stopped as `BLOCK` + `FAILED`.
4. **Consent** (`/approvals`): Inspect `kubectl.scale` (`act_01J9X7K2M4`), click **Approve once** -> `202` (`APPROVED`).
5. **Recover** (`/control` / `/approvals`): Trigger **STOP / Revoke** (or **Reject**) and confirm cross-view disablement.
6. **Evidence** (`/audit`): Review the complete chronological audit trail.

### Metrics
- Policy evaluation latency (p50 / p95): **[TO FILL: measured by B]**
- Approval `202` queue-to-execution latency: **[TO FILL: measured by B]**
- Contract revocation propagation time: **[TO FILL: measured by B]**
- Audit log completeness / throughput: **[TO FILL: measured by B]**

---

## Tech Stack

- **Frontend (`frontend/`):** React 19, TypeScript, Vite, TanStack Router, TanStack Query (3s polling), Tailwind CSS, Shadcn UI (Radix UI + Lucide Icons), Zod, Sonner, Vitest + Playwright. UI based on `shadcn-admin` by satnaing (MIT).
- **Infra & Edge (`infra/`):** Docker Compose (`frontend`, `backend`, `gateway`), Nginx reverse proxy (`/api/` -> `http://backend:8000/`), isolated `internal_gateway` Docker network (`internal: true`).
- **Backend & Gateway:** HTTP+JSON API (`BACKEND_PORT=8000`) and internal gateway (`GATEWAY_URL=http://gateway:9000`) targeting Kubernetes namespace `demo` (services referenced in `infra/docker-compose.yml`).

---

## What Is Real vs. Labeled Fixture

| Component / Behavior | Real (Implemented) | Labeled Fixture (`VITE_API_URL` unset) |
| --- | --- | --- |
| UI views (`/control`, `/contract`, `/approvals`, `/audit`) | React views, routing, `StatusBadge`, `AlertDialog` confirmations, 1s expiry timer, 3s polling | Displays amber `FIXTURE DATA` banner at the top of every page |
| Transport switch | `realTransport` (`src/lib/api/client.ts`) when `VITE_API_URL` is set | `fixtureTransport` (`src/lib/api/fixtures.ts`) when `VITE_API_URL` is unset |
| Double-click & stale guards | Synchronous `inFlightRef`, `{ action_digest, expected_version }` payload, `202` -> `APPROVED` mapping, expired/revoked/stale disablement | In-memory state mutations (`contractState`, `approvalsState`, `auditState`) |
| Seed data | Live backend & cluster responses (when connected) | `ctr_demo_web_01`, `act_01J9X7K2M4`, `act_01J9X7M9P1`, `aud_01`–`aud_05` |

---

## Team and Roles

| Role | Owner | Scope |
| --- | --- | --- |
| **A — Frontend / UI** | **[TO FILL]** | AgentShield Control Center UI (`frontend/`), API client & fixture transport, contract checks |
| **B — Backend & Benchmarks** | **[TO FILL]** | Policy engine, approval queue (`202`), audit log API, latency/throughput measurements |
| **C — Infra / Security (Habib)** | **[TO FILL]** | Docker Compose, Nginx `/api` proxy, `internal_gateway` boundary, Kubernetes RBAC & cluster evidence |
