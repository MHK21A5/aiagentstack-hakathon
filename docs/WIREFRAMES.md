# AgentShield UI Wireframes & State Vocabulary

All 4 views share the persistent layout shell:
- **Left Sidebar (`AgentShield` / `Control Center`):** `Control` (`/control`), `Contract` (`/contract`), `Approvals` (`/approvals`), `Audit` (`/audit`), and user footer (`Operator`, `operator@agentshield.local`).
- **Top Header (`AgentShieldHeader`):** Page title (`Control` | `Contract` | `Approvals` | `Audit`), `Search`, `ThemeSwitch`, `ConfigDrawer`.
- **Fixture Banner (`FixtureBanner`):** Rendered directly below the header when `VITE_API_URL` is unset:
  `[!] FIXTURE DATA  Transport is using local fixture data (set VITE_API_URL to connect to a live backend).`

---

## 1. Control (`/control`)

```text
+------------------+-------------------------------------------------------------------+
| AgentShield      | Control                        [Search] [Theme] [Config]          |
| Control Center   +-------------------------------------------------------------------+
|                  | [!] FIXTURE DATA  Transport is using local fixture data (...)     |
| > Control        +-------------------------------------------------------------------+
|   Contract       | AgentShield Control                      [Stale data] (if stale)  |
|   Approvals      | Monitor active execution contract,       [ (X) STOP / Revoke ]    |
|   Audit          | run state, and emergency stop controls.                           |
|                  |                                                                   |
|                  | (Conditional Alerts: Failed to load / Contract Revoked /          |
|                  |  Contract Expired / Contract State Unknown)                       |
|                  |                                                                   |
|                  | +-------------------+ +-------------------+ +-------------------+ |
|                  | | Contract Status   | | Expiry Countdown  | | Run State         | |
|                  | | [ ACTIVE ]        | | 24:00             | | [ RUNNING ]       | |
|                  | | Contract ID:      | | Expires at        | | Target:           | |
|                  | | ctr_demo_web_01   | | HH:MM:SS          | | demo/web          | |
|                  | +-------------------+ +-------------------+ +-------------------+ |
|                  |                                                                   |
|                  | +---------------------------------------------------------------+ |
|                  | | Start Run                                                     | |
|                  | | Launch a bounded agent run under the current execution        | |
|                  | | contract.                                                     | |
|                  | |                                                               | |
|                  | | Objective                                                     | |
|                  | | [ e.g., Diagnose 502s on demo/web and restore healthy...    ] | |
|                  | |---------------------------------------------------------------| |
|                  | |                                                   [ > Start ] | |
|                  | +---------------------------------------------------------------+ |
|                  |                                                                   |
|                  | (STOP / Revoke AlertDialog when clicked:)                         |
|                  | +-----------------------------------------------+               |
|                  | | Revoke Execution Contract?                    |               |
|                  | | Stopping the contract will block all new      |               |
|                  | | actions immediately. In-flight work may still |               |
|                  | | complete. This action cannot be undone.       |               |
|                  | |           [ Cancel ]  [ Confirm STOP / Revoke ] |               |
|                  | +-----------------------------------------------+               |
+------------------+-------------------------------------------------------------------+
```

---

## 2. Contract (`/contract`)

```text
+------------------+-------------------------------------------------------------------+
| AgentShield      | Contract                       [Search] [Theme] [Config]          |
| Control Center   +-------------------------------------------------------------------+
|                  | [!] FIXTURE DATA  Transport is using local fixture data (...)     |
|   Control        +-------------------------------------------------------------------+
| > Contract       | Execution Contract                       [Stale data] (if stale)  |
|   Approvals      | Review scoped target, allowed tools, replica bounds, and          |
|   Audit          | duration before confirming.                                       |
|                  |                                                                   |
|                  | (Conditional Alerts: Failed to load / Contract Revoked /          |
|                  |  Contract Expired / Contract State Unknown)                       |
|                  |                                                                   |
|                  | +---------------------------------------------------------------+ |
|                  | | [Doc] Contract Scope                     [ CONFIRMED ] (if yes) | |
|                  | | Contract ID: ctr_demo_web_01                                  | |
|                  | |                                                               | |
|                  | | +---------------------------+ +---------------------------+ | |
|                  | | | Target                    | | Duration                  | | |
|                  | | | demo/web                  | | 30 min                    | | |
|                  | | +---------------------------+ +---------------------------+ | |
|                  | | +---------------------------+                               | |
|                  | | | Replicas                  |                               | |
|                  | | | 1-3 (current: 2)          |                               | |
|                  | | +---------------------------+                               | |
|                  | | +-------------------------------------------------------+ | |
|                  | | | Allowed Tools                                         | | |
|                  | | | [kubectl.scale] [kubectl.rollout_restart]             | | |
|                  | | | [http.probe]    [logs.tail]                           | | |
|                  | | +-------------------------------------------------------+ | |
|                  | |---------------------------------------------------------------| |
|                  | | Confirm to lock this execution contract.        [ Confirm ]   | |
|                  | | (Changes to "Contract confirmed and active." / [Confirmed])    | |
|                  | +---------------------------------------------------------------+ |
+------------------+-------------------------------------------------------------------+
```

---

## 3. Approvals (`/approvals`)

```text
+------------------+-------------------------------------------------------------------+
| AgentShield      | Approvals                      [Search] [Theme] [Config]          |
| Control Center   +-------------------------------------------------------------------+
|                  | [!] FIXTURE DATA  Transport is using local fixture data (...)     |
|   Control        +-------------------------------------------------------------------+
|   Control        | Pending Approvals        [Stale approvals] (if stale) [Refresh]   |
|   Contract       | Review tool calls, normalized arguments, risk, and digest before  |
| > Approvals      | approving once or rejecting.                                      |
|   Audit          |                                                                   |
|                  | (Conditional Alerts: Failed to load / Contract Revoked /          |
|                  |  Contract Expired)                                                |
|                  |                                                                   |
|                  | +-----------------------------+ +-----------------------------+ |
|                  | | kubectl.scale    [ REVIEW ] | | kubectl.rollout_restart     | |
|                  | | act_01J9X7K2M4 · v1         | | act_01J9X7M9P1 · v2 [REVIEW]  | |
|                  | |                             | |                             | |
|                  | | Normalized Args             | | Normalized Args             | |
|                  | | {                           | | {                           | |
|                  | |   "namespace": "demo",      | |   "namespace": "demo",      | |
|                  | |   "deployment": "web",      | |   "deployment": "web",      | |
|                  | |   "replicas": 3             | |   "reason": "config-refresh"| |
|                  | | }                           | | }                           | |
|                  | |                             | |                             | |
|                  | | Risk                        | | Risk                        | |
|                  | | Scaling demo/web from 2 to  | | Rolling restart will cycle  | |
|                  | | 3 replicas increases...     | | pods sequentially...        | |
|                  | |                             | |                             | |
|                  | | Policy Reason               | | Policy Reason               | |
|                  | | Requires single-use...      | | Requires single-use...      | |
|                  | |                             | |                             | |
|                  | | +------------+ +----------+ | | +------------+ +----------+ | |
|                  | | | Deadline   | | Digest   | | | | Deadline   | | Digest   | | |
|                  | | | HH:MM:SS   | | sha256:..| | | | HH:MM:SS   | | sha256:..| | |
|                  | | +------------+ +----------+ | | +------------+ +----------+ | |
|                  | |-----------------------------| |-----------------------------| |
|                  | |      [X Reject] [v Approve  | |      [X Reject] [v Approve  | |
|                  | |                   once]     | |                   once]     | |
|                  | +-----------------------------+ +-----------------------------+ |
|                  |                                                                   |
|                  | (Reject AlertDialog: "Reject Action? ... will block execution     |
|                  |  and record a BLOCK decision in the audit log." [Cancel] [Confirm])|
+------------------+-------------------------------------------------------------------+
```

---

## 4. Audit (`/audit`)

```text
+------------------+-------------------------------------------------------------------+
| AgentShield      | Audit                          [Search] [Theme] [Config]          |
| Control Center   +-------------------------------------------------------------------+
|                  | [!] FIXTURE DATA  Transport is using local fixture data (...)     |
|   Control        +-------------------------------------------------------------------+
|   Control        | Audit Log                [Stale data] (if stale)      [Refresh]   |
|   Contract       | Polled every 3s for policy decisions and action states.           |
|   Approvals      |                                                                   |
| > Audit          | (Conditional Alerts: Failed to load / Contract Revoked /          |
|                  |  Contract Expired)                                                |
|                  |                                                                   |
|                  | +---------------------------------------------------------------+ |
|                  | | [Scroll] Action Events                                        | |
|                  | | Last updated at HH:MM:SS                                      | |
|                  | |                                                               | |
|                  | | Time     | Tool               | Decision | State     | Reason   |
|                  | |----------+--------------------+----------+-----------+----------|
|                  | | HH:MM:SS | http.probe         | ALLOW    | SUCCEEDED | Allowed..|
|                  | | HH:MM:SS | logs.tail          | ALLOW    | EXECUTING | Allowed..|
|                  | | HH:MM:SS | kubectl.delete_pod | BLOCK    | FAILED    | Blocked..|
|                  | | HH:MM:SS | kubectl.scale      | REVIEW   | REVIEW    | —        |
|                  | | HH:MM:SS | unknown.legacy_op  | REVIEW   | UNKNOWN   | Unrecog..|
|                  | |                                          (+ Action ID column)   | |
|                  | +---------------------------------------------------------------+ |
+------------------+-------------------------------------------------------------------+
```

---

## State Vocabulary Table

| Category | Value | Visual Style (Badge / Icon) | UI Behavior & Meaning |
| --- | --- | --- | --- |
| `ContractStatus` | `ACTIVE` | Emerald (`ShieldCheck`) | Contract is active; **Start** run and **Approve once** are enabled (until expiry). |
| `ContractStatus` | `PENDING` | Amber (`Clock`) | Contract is not yet active; **Start** run is disabled on `/control`. |
| `ContractStatus` | `REVOKED` | Red (`ShieldOff`) | Contract revoked via **STOP / Revoke**; disables **Confirm**, **Start**, and **Approve once** across views. |
| `ContractStatus` | `EXPIRED` | Zinc (`ShieldAlert`) | Contract expired (or `expiresAt <= now`); disables **Confirm**, **Start**, and **Approve once**. |
| `ContractStatus` | `UNKNOWN` | Zinc (`HelpCircle`) | Fallback for unrecognized backend contract status; **Confirm** and **Start** are disabled. |
| `RunState` | `RUNNING` | Emerald (`PlayCircle`) | Bounded agent run is active under the current contract. |
| `RunState` | `PAUSED` | Amber (`PauseCircle`) | Agent run is paused. |
| `RunState` | `REVOKING` | Red (`Activity`) | Revocation in progress; in-flight work may still complete. |
| `RunState` | `STOPPED` | Red (`StopCircle`) | Run stopped; **STOP / Revoke** button is disabled. |
| `RunState` | `UNKNOWN` | Zinc (`HelpCircle`) | Fallback for unrecognized backend run state. |
| `Decision` | `ALLOW` | Emerald (`ShieldCheck`) | Policy allowed the tool call (e.g., read-only `http.probe`, `logs.tail`). |
| `Decision` | `REVIEW` | Amber (`Clock`) | Policy requires single-use operator approval in `/approvals`. |
| `Decision` | `BLOCK` | Red (`Ban`) | Policy blocked the call (or operator rejected it); never reaches gateway/adapter. |
| `ActionState` | `REVIEW` | Amber (`Clock`) | Awaiting operator decision; **Approve once** and **Reject** enabled (if contract active & not expired/stale). |
| `ActionState` | `APPROVED` | Sky (`Check`) | Mapped from HTTP `202` on approve; **queued, pending execution** (never prematurely `SUCCEEDED`). |
| `ActionState` | `EXECUTING` | Indigo (`Loader2`, spinning) | Action is currently executing. |
| `ActionState` | `SUCCEEDED` | Emerald (`CheckCircle2`) | Action completed successfully. |
| `ActionState` | `FAILED` | Red (`XCircle`) | Action failed, was blocked by policy, or was rejected by operator. |
| `ActionState` | `UNKNOWN` | Zinc (`HelpCircle`) | Unrecognized action state; **Approve once** is disabled. |
| UI Timer / Cache | `00:00 (Expired)` / `Revoked` | Monospace countdown text | Displayed in `/control` Expiry Countdown card when `expiresAt <= now` or `status === 'REVOKED'`. |
| UI Timer / Cache | `Stale data` / `Stale approvals` | Amber (`AlertTriangle`) | Shown when `!isLoading && !isError && isStale && !isFetching` (`staleTime: 6000` ms on `/audit`); disables **Approve once**. |
