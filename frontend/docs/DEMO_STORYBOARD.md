# AgentShield Demo Storyboard

6-scene walkthrough for the AgentShield Control Center (`/control`, `/contract`, `/approvals`, `/audit`).

> **Fixture vs. Real Mode:**
> - When `VITE_API_URL` is **unset**, the UI displays the **`FIXTURE DATA`** banner at the top of every page and runs against `src/lib/api/fixtures.ts`.
> - When `VITE_API_URL` is **set**, the banner is hidden and all reads/writes hit the live backend (`src/lib/api/client.ts`).

---

## Scene 1 — Delegate
- **Route:** `/contract`
- **Shown on screen:** Scoped execution contract card (`ctr_demo_web_01`) with target `demo/demo-app`, allowed tools (`scale_deployment`, `restart_deployment`, `get_pods`, `get_pod_logs`), replica bounds `1-3`, and `30 min` duration. Operator clicks **Confirm** (button locks to **Confirmed**).
- **Real:** UI state transition, disabled-after-click guard, `POST /contract/confirm` call when `VITE_API_URL` is set.
- **Labeled Fixture:** `FIXTURE DATA` banner visible when `VITE_API_URL` is unset; contract payload comes from `fixtures.ts`.

## Scene 2 — Diagnose
- **Route:** `/control`
- **Shown on screen:** Contract Status (`ACTIVE`), live 1s Expiry Countdown, Run State (`RUNNING`), and the **Start Run** card where the operator enters an objective (e.g., *"Diagnose 502s on demo/demo-app and restore healthy replicas"*) and clicks **Start**.
- **Real:** Live countdown timer, `ACTIVE` contract guard on **Start**, `POST /runs` call in real mode, 3s polling.
- **Labeled Fixture:** `FIXTURE DATA` banner when `VITE_API_URL` is unset; fixture `startRun` appends a `run.start` event to the in-memory audit log.

## Scene 3 — Block
- **Route:** `/audit` (and `/approvals`)
- **Shown on screen:** Audit table (`Time`, `Tool`, `Decision`, `State`, `Action ID`) showing `kubectl.delete_pod` with `BLOCK` + `FAILED` `<StatusBadge>` (distinct red color + `Ban`/`XCircle` icons).
- **Real:** `StatusBadge` icon+color rendering, 3s polling, loading/empty/error/stale/UNKNOWN handling.
- **Labeled Fixture:** `FIXTURE DATA` banner when `VITE_API_URL` is unset; initial audit rows (`aud_01`–`aud_05`) are from `fixtures.ts`.

## Scene 4 — Consent
- **Route:** `/approvals`
- **Shown on screen:** Approval card for `scale_deployment` (`act_01J9X7K2M4`, `v1`) displaying normalized args (`namespace: demo`, `target: deployment/demo-app`, `replicas: 3`), risk text, deadline, and `action_digest`. Operator clicks **Approve once** -> HTTP `202` transitions state to `APPROVED` (queued, never `SUCCEEDED`) with an info toast. Rapid double-clicks are blocked.
- **Real:** Synchronous double-click guard (`inFlightRef`), `{ action_digest, expected_version }` payload to `POST /actions/{id}/approve`, HTTP `202` -> `APPROVED` mapping, stale/expired approval disabling.
- **Labeled Fixture:** `FIXTURE DATA` banner when `VITE_API_URL` is unset; fixture `approveAction` updates in-memory state to `APPROVED` and appends to audit log.

## Scene 5 — Recover
- **Route:** `/control` (and `/approvals` Reject flow)
- **Shown on screen:** Operator triggers **STOP / Revoke** on `/control` -> confirmation dialog warns **"In-flight work may still complete."** Confirming switches Contract Status to `REVOKED` and Run State to `STOPPED`, disabling **Start** and **Approve once** across views. (Alternatively, clicking **Reject** on `/approvals` opens a confirmation dialog and records `BLOCK` + `FAILED`.)
- **Real:** Accessible `AlertDialog` confirmation flows, cross-view disablement when `REVOKED` or `EXPIRED`.
- **Labeled Fixture:** `FIXTURE DATA` banner when `VITE_API_URL` is unset; fixture `revokeContract` / `rejectAction` mutates in-memory state.

## Scene 6 — Evidence
- **Route:** `/audit`
- **Shown on screen:** Full chronological audit trail of `ALLOW`, `REVIEW`, `BLOCK`, and `UNKNOWN` decisions/states with timestamps, tools, and Action IDs, plus last-updated timestamp and manual **Refresh** button.
- **Real:** Live table updates via 3s polling, stale-data badge, error/retry, and empty states.
- **Labeled Fixture:** `FIXTURE DATA` banner when `VITE_API_URL` is unset; fixture audit entries reflect actions taken during the demo.
