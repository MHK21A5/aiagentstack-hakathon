# AgentShield Fixture Payloads

Reference JSON payloads matching the TypeScript contracts in `src/lib/api/types.ts`.

| File | Endpoint(s) | Description |
| --- | --- | --- |
| `contract.draft.json` | `GET /contract` | Unconfirmed (`PENDING`) contract |
| `contract.active.json` | `GET /contract`, `POST /contract/confirm`, `POST /runs` | Confirmed `ACTIVE` contract |
| `contract.revoked.json` | `GET /contract`, `POST /contract/revoke` | Revoked (`STOPPED`) contract |
| `contract.expired.json` | `GET /contract` | Expired contract |
| `action.pending.json` | `GET /approvals` | Single `REVIEW` approval item |
| `action.approved.json` | `POST /actions/{id}/approve` (202), `GET /approvals` | Queued `APPROVED` action |
| `action.succeeded.json` | `GET /approvals` | Completed `SUCCEEDED` action |
| `action.failed.json` | `POST /actions/{id}/reject`, `GET /approvals` | Blocked/rejected `FAILED` action |
| `action.unknown.json` | `GET /approvals` | `UNKNOWN` state fallback |
| `decision.allow.json` | `GET /audit` (decision enum) | `ALLOW` decision sample |
| `decision.review.json` | `GET /audit` (decision enum) | `REVIEW` decision sample |
| `decision.block.json` | `GET /audit` (decision enum) | `BLOCK` decision sample |
| `audit.list.json` | `GET /audit` | Array of `AuditEntry` records |
| `error.json` | Any `4xx` / `5xx` endpoint | Example error payload |
