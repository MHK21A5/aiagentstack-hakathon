# Proposer registry and advisory council (D1)

The proposer registry stores names, configured provider IDs, enabled state, creator, and creation time. A proposer is an **untrusted advisor**: its only output is a validated suggestion. It has no tools, shell, Kubernetes client, kubeconfig, gateway URL, gateway credential, contract-creation authority, approval authority, or execution authority. The protected target is fixed in code to `demo/demo-app`.

## Server configuration

Provider configuration is read at backend startup from `AGENT_PROVIDERS_JSON`. It is a JSON array. Provider IDs are unique; provider kinds are `rules`, `ollama`, or `openai_compat`. Remote providers require HTTPS. Ollama may use HTTP only for loopback, `host.docker.internal`, or a single Compose service hostname. URLs with embedded credentials, query strings, or fragments are rejected. URLs and key-variable names are never returned by the API.

```json
[
  {"id": "rules-local", "kind": "rules"},
  {
    "id": "ollama-local",
    "kind": "ollama",
    "base_url": "http://host.docker.internal:11434",
    "model": "<operator-selected-local-model>"
  },
  {
    "id": "freemodel",
    "kind": "openai_compat",
    "base_url": "https://freemodel.in/v1",
    "model": "deepseek-v4.1-flash-1017",
    "api_key_env": "FREEMODEL_API_KEY"
  }
]
```

The selected model ID is listed as operational with JSON mode in the current FreeModel catalog; account-specific access still requires a successful request with the operator's replacement key. The API key value belongs only in the backend process environment under the configured variable name. `key_configured` reports presence only. The three hosted provider selections and their verification notes are recorded in [HOSTED_PROVIDERS.md](./HOSTED_PROVIDERS.md).

`AGENT_TIMEOUT_SECONDS` defaults to `20`. A provider response is capped at 64 KiB. Redirects and automatic retries are disabled. The council includes its deterministic rules baseline by default; `AGENT_COUNCIL_INCLUDE_RULES=false` disables only that baseline. Invalid provider configuration fails startup with a value-free error.

### FreeModel compatibility note

FreeModel’s [quickstart](https://freemodel.in/docs/getting-started) documents the OpenAI-compatible base URL `https://freemodel.in/v1`. Its [structured-output guide](https://freemodel.in/docs/json-mode) documents `response_format` with `type: json_schema`; its [model guide](https://freemodel.in/docs/models) says the available IDs and `json_mode` capability are listed by `GET /v1/models`. The adapter sends JSON-schema mode once, without retry. FreeModel documents that an upstream may drop `response_format` and retry without it, so local strict validation remains mandatory. Live provider behavior and any selected model’s compatibility have not been verified by this implementation.

## Registry API

All routes use the application’s Bearer authentication and role checks.

| Method and path | Roles | Behavior |
| --- | --- | --- |
| `GET /api/v1/proposers/providers` | ADMIN, APPROVER, AUDITOR | Returns `{id, kind, model, key_configured}` only. No URL or key field. |
| `GET /api/v1/proposers` | ADMIN, APPROVER, AUDITOR, AGENT | Lists historical records, including disabled entries and entries whose provider is no longer configured. |
| `POST /api/v1/proposers` | ADMIN | Accepts `{name, provider_id}`; provider must be in server configuration. |
| `PATCH /api/v1/proposers/{agent_id}` | ADMIN | Accepts `{enabled}` only. Changes are audited; there is no delete route. |

At most six records may be enabled. Creation and re-enabling enforce the cap in an immediate SQLite write transaction. Registry changes and their audit events are committed together.

## Proposal request and response

`POST /api/v1/agent/proposals` accepts `{ "objective": "..." }` for ADMIN or AGENT. It allows one request per authenticated user every five seconds. An objective is a strict string of at most 500 characters. The backend reads monitor evidence through the same authorized/cached status path as the Control cluster panel. If evidence is denied, unavailable, simulated, malformed, or outside the fixed target, it returns `no_evidence` and makes no proposer calls.

Only desired, ready, available and updated replica counts, a reduced image basename/tag/digest, and pod phase/restart count are eligible for evidence. Pod names, logs, annotations, environment data, arbitrary cluster fields, provider URLs, and credentials are excluded. Objective and evidence are placed in clearly delimited JSON data blocks under a fixed system prompt. Model output is strict Pydantic-validated (`extra=forbid`):

```json
{
  "observation": "string, at most 400 characters",
  "proposed_action": "none | scale_deployment | restart_deployment",
  "replicas": "strict integer 1..3 for scale; null otherwise",
  "explanation": "string, at most 400 characters",
  "confidence": "low | medium | high"
}
```

The council runs at most four calls concurrently and cancels/awaits unfinished work at a 30-second total deadline. Invalid votes have only fixed reason codes: `INVALID_MODEL_OUTPUT`, `TIMEOUT`, `RATE_LIMITED`, `PROVIDER_UNAVAILABLE`, or `KEY_MISSING`. It counts only valid votes: no valid vote yields `no_proposal`, unanimous action/replica pairs yield `consensus`, otherwise `split`. A split, any restart, or any low-confidence vote sets `review_hint`.

The response has this shape (fields may be `null` where shown):

```json
{
  "status": "consensus | split | no_proposal | no_evidence",
  "reason_code": "fixed code or null",
  "members": [
    {
      "agent_id": "string",
      "name": "string",
      "provider_id": "string",
      "model": "string",
      "valid": true,
      "proposal": {
        "observation": "...",
        "proposed_action": "scale_deployment",
        "replicas": 2,
        "explanation": "...",
        "confidence": "medium"
      },
      "reason_code": null
    }
  ],
  "consensus_proposal": null,
  "review_hint": true,
  "evidence_summary": {
    "desired": 2,
    "ready": 1,
    "available": 1,
    "updated": 1,
    "image": "demo-app:v1",
    "pods": [{"phase": "Running", "restart_count": 0}]
  }
}
```

Every accepted proposal request is recorded as `AGENT_PROPOSAL`; audit data includes the objective, allowlisted evidence, validated proposals or fixed reason codes, and council status. Raw provider responses, URLs, and credentials are never included. Existing audit redaction is used for user-controlled text; it cannot guarantee detection of arbitrary secret-like prose.

The council is advisory only. A consensus does not change policy, create a contract, approve a contract, or execute an action. A human still reviews and creates any contract through the normal workflow; the gateway remains the only component that can dispatch a Kubernetes write.
