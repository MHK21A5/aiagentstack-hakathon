# AgentShield Frontend Handoff

Generated from `frontend/src/lib/api/` (`types.ts`, `client.ts`, `fixtures.ts`, `hooks.ts`).

---

## 1. Run Steps & `VITE_API_URL`

```bash
cd frontend
corepack pnpm install
corepack pnpm dev     # Vite dev server (default http://localhost:5173)
corepack pnpm build   # TypeScript check (tsc -b) + production bundle (vite build -> dist/)
VITE_API_URL=http://localhost:8000 corepack pnpm contract:check  # Validate live endpoints against zod schemas
```

### Transport Switch (`VITE_API_URL`)
- **Unset / empty** (`TRANSPORT_MODE = 'fixture'`): Uses `fixtureTransport` in `src/lib/api/fixtures.ts`. A visible `FIXTURE DATA` banner is rendered at the top of the layout.
- **Set** (`TRANSPORT_MODE = 'real'`): Trailing slashes are stripped from `VITE_API_URL`, and `realTransport` in `src/lib/api/client.ts` sends `fetch` requests to `${API_BASE_URL}<path>` with `Content-Type: application/json`.

---

## 2. API Endpoints & Polling

All `GET` queries poll every **`3000` ms** (`POLL_INTERVAL_MS = 3000`) via `@tanstack/react-query` `refetchInterval`.

| Method | Path | Request Body | Response Shape | Notes |
| --- | --- | --- | --- | --- |
| `GET` | `/contract` | — | `ContractInfo` | Polled every 3s on `/control` and `/contract` |
| `POST` | `/contract/confirm` | — | `ContractInfo` | Triggered by "Confirm" on `/contract` |
| `POST` | `/contract/revoke` | — | `ContractInfo` | Triggered by "STOP / Revoke" confirm dialog on `/control` |
| `POST` | `/runs` | `{ objective: string }` | `ContractInfo` | Triggered by "Start" on `/control` (requires `ACTIVE` contract) |
| `GET` | `/approvals` | — | `ApprovalAction[]` | Polled every 3s on `/approvals` |
| `POST` | `/actions/{id}/approve` | `{ action_digest: string, expected_version: number }` | `ApproveResponse` (`{ id, state, queued? }`) | HTTP `202` maps to `state: 'APPROVED'`, `queued: true` |
| `POST` | `/actions/{id}/reject` | `{ action_digest: string, expected_version: number }` | `{ id: string, state: ActionState }` | Defaults `state` to `'FAILED'` if omitted |
| `GET` | `/audit` | — | `AuditEntry[]` | Polled every 3s on `/audit` (`staleTime: 6000` ms) |

### Payload Shapes (`src/lib/api/types.ts`)

```ts
export interface ContractInfo {
  id: string
  target: string
  tools: string[]
  replicas: { min: number; max: number; current: number }
  durationMinutes: number
  status: ContractStatus
  runState: RunState
  expiresAt: string // ISO 8601 timestamp
  confirmed: boolean
}

export interface ApprovalAction {
  id: string
  tool: string
  normalizedArgs: Record<string, unknown>
  riskText: string
  deadline: string // ISO 8601 timestamp
  action_digest: string
  version: number
  state: ActionState
  decision: Decision
  reasonCode?: string
}

export interface AuditEntry {
  id: string
  timestamp: string // ISO 8601 timestamp
  tool: string
  decision: Decision
  state: ActionState
  actionId: string
  reasonCode?: string
}
```

---

## 3. Enums

- **`ActionState`**: `'REVIEW' | 'APPROVED' | 'EXECUTING' | 'SUCCEEDED' | 'FAILED' | 'UNKNOWN'`
- **`Decision`**: `'ALLOW' | 'REVIEW' | 'BLOCK'`
- **`ContractStatus`**: `'ACTIVE' | 'PENDING' | 'REVOKED' | 'EXPIRED'`
- **`RunState`**: `'RUNNING' | 'PAUSED' | 'STOPPED' | 'REVOKING'`

---

## 4. Error Shape & Edge-Case Handling

- **Error shape**: `requestJson()` checks `!response.ok`, reads `response.text()`, and throws `Error("API error <status>: <body>")`. Pages render an `<Alert variant="destructive">` with the error message and a **Retry** button; mutations show a `sonner` error toast.
- **HTTP `202` on approve**: Explicitly mapped to `{ id, state: 'APPROVED', queued: true }`. Even if a backend returns `SUCCEEDED` on approve, `client.ts` coerces it to `'APPROVED'` so queued actions are never reported as `SUCCEEDED`.
- **Stale (`/audit`)**: `useAuditQuery` sets `staleTime: 6000` ms (`POLL_INTERVAL_MS * 2`). When `!isLoading && !isError && isStale && !isFetching`, `/audit` displays a `Stale data` badge.
- **Expired (`/control`)**: A 1s client timer computes `new Date(contract.expiresAt) - now`. Values `<= 0` display `00:00 (Expired)`. If `contract.status === 'REVOKED'`, it displays `Revoked`.
- **`UNKNOWN`**: `<StatusBadge>` defaults any unknown or unrecognized `ActionState` / `Decision` to the `UNKNOWN` badge (`HelpCircle` icon + `UNKNOWN` label).

---

## 5. Questions for B (Backend)

1. Are the exact endpoint paths (`/contract`, `/contract/confirm`, `/contract/revoke`, `/runs`, `/approvals`, `/actions/{id}/approve`, `/actions/{id}/reject`, `/audit`) and HTTP methods final?
2. Confirm `POST /runs`: does it accept `{ objective: string }` and return `ContractInfo` (or a run object)? What status code does it return (`200` / `201` / `202`)?
3. Confirm JSON field casing: `ApproveRequest` uses `snake_case` (`action_digest`, `expected_version`), while `ContractInfo`, `ApprovalAction`, and `AuditEntry` use `camelCase` (`normalizedArgs`, `riskText`, `durationMinutes`, `runState`, `expiresAt`, `actionId`, `reasonCode`). Should any of these be `snake_case`?
4. Confirm the canonical list of `reasonCode` values in `src/lib/api/reason-codes.ts` (currently marked `TODO: confirm with Habib`).
5. Does `POST /actions/{id}/reject` expect `{ action_digest, expected_version }` or a different payload?
6. What HTTP status codes and error body format are returned on `action_digest` / `expected_version` conflicts (e.g., `409 Conflict`)?
7. Does `GET /approvals` return only `REVIEW` items or also recently `APPROVED`/`FAILED` items?

---

## 6. For Habib (Infra / Security)

- **CORS origin**: Backend must allow `Access-Control-Allow-Origin` for the served frontend origin, supporting `GET`, `POST`, `OPTIONS` and `Content-Type: application/json`.
- **Ports**: `frontend/Dockerfile` serves the static bundle via `nginx` on port `80`. Local Vite dev server uses `5173`.
- **Private gateway**: `VITE_API_URL` is embedded at build time and called directly from the user's browser. If the backend sits behind a private gateway, either expose the gateway to operator browsers or add an nginx `/api` reverse-proxy location.
- **No secrets in the bundle**: Any `VITE_*` env var is public in the compiled JS bundle. Do not place tokens, API keys, or secrets in `VITE_*` or `.env*` files.
