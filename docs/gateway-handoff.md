# Gateway first step and backend handoff

The approval-aware `Gateway` remains a transport-independent boundary for
`get_deployment(namespace="demo", name="demo-app")`; a separate local MCP
surface now exposes only `get_deployment` and `read_logs` for the same fixed
demo target. The approval-aware boundary is a proposal for Developer B to
review, not an existing backend API.

## Trust and lifecycle interface

`AuthorityProvider` is injected by trusted gateway setup. It must be bound to an
authenticated backend session and active run. Neither contract IDs nor identity
may be selected through model-controlled tool arguments. `action_id` is supplied
by trusted orchestration and must identify a persisted proposed action.

- `current()` retrieves fresh authority from B's private authenticated interface.
  It returns a Python mapping matching `Authority` in `gateway/boundary.py`.
  The future HTTP adapter must strictly decode timestamps to timezone-aware
  datetimes and tool arrays to tuples, rejecting unknown fields and bad types.
- `claim(action)` must use a backend transaction to recheck confirmation, expiry,
  revocation, active run, contract/version, policy/version, tool permission and
  exact normalized arguments. It must compare the action to the persisted
  proposal and atomically claim it. Return literal `True` only for a newly claimed
  action; duplicates and mismatches are denied. This applies even to ALLOW reads
  handled by this approval-aware `Gateway`.
- The backend must enforce one active run per contract, unique action claims and
  server-side expiry. Gateway prechecks alone cannot close the race between a
  read of authority and execution. Revocation before the claim must deny it.
- A dispatched operation can complete after Stop. Dispatch failures raise
  `DispatchOutcomeUnknown`: orchestration must persist UNKNOWN and reconcile,
  without automatic redispatch. Successful results also need backend audit
  persistence. These persistence mechanisms are not implemented here.

No production provider, backend authentication, HTTP routes, SQLite tables,
approval lifecycle, or backend claim endpoint is implemented. Both MCP tools
route through `Gateway.execute`, which revalidates `current()` and calls
`claim(action)` before reaching the Kubernetes reader. Production startup
requires an injected authority provider and trusted action-ID factory. The
explicit `AGENTSHIELD_DEV_AUTHORITY=1` mode uses an in-memory development
provider and is not production authorization or audit.
The mocks in `tests/` are synthetic fixtures, never a deployment option. Replay
tests verify that the approval-aware gateway respects a refused claim; they do
not prove atomic backend behavior. Contract fields are a narrow read-only
proposal, not a final schema for scaling and restart. Coordinate that schema
before integration.

## Inspection and local evidence (11 December 2026)

The initial main checkout and locally available origin/mcp tree contained only
README.md. Local remote references include mcp, backend and frontend; no new
branch was created. Existing untracked .vscode content was preserved. No
AGENTS.md or named planning attachments were found in this checkout. No initial
implementation or test evidence existed here; remote services were not checked.

Python 3.14.3 is installed. A project-local .venv was created. Pydantic 2.14.4
and pytest 9.2.0 were installed and verified through the tests; requirements-dev.txt
pins the resolved environment. Docker client 28.0.4 and kubectl client 1.32.2
are installed. Docker daemon access failed (missing docker_engine pipe), with an
additional sandbox access warning for Docker configuration.

On 11 December 2026, the `minikube` context was reachable. The service-account
kubeconfig at `infra/gateway.kubeconfig` is ignored by Git and was verified
without exposing its token:

- `infra/verify-rbac.ps1` in real-token mode: 23 passed, 0 failed.
- Direct `get secrets -n demo` was Forbidden.
- Direct reads of pods and deployment `demo-app` in namespace `demo` succeeded.
- No MCP request or mutating operation was dispatched.

The current Role is broader than the first read-only tool requires: it permits
deployment get/list, patch on the named deployment, get/patch/update on its
scale subresource, pod get/list, and pod log reads. Keep this distinction clear
when describing the verified permissions.

Official references consulted before implementation:
- https://docs.pydantic.dev/latest/concepts/strict_mode/
- https://docs.pydantic.dev/latest/api/config/
- https://github.com/modelcontextprotocol/python-sdk

The strict-validation tests caught `Literal[True]` accepting integer 1. The
boundary now uses a strict boolean plus an explicit confirmation check.
The MCP SDK and Kubernetes client are pinned in `requirements-dev.txt`.

## Local read-only MCP tools

`gateway/mcp_server.py` exposes `get_deployment` and `read_logs`. Each MCP
handler calls only `Gateway.execute`; the gateway validates strict Pydantic
arguments, fetches and revalidates authority, claims the action, dispatches to
the Kubernetes reader, and redacts log lines before returning them. The server
uses streamable HTTP on `127.0.0.1:8000/mcp`; no write tools are registered.
`read_logs` selects pods only by `app=demo-app` and requests at most 65,536 bytes.

The adapter loads credentials only from `GATEWAY_KUBECONFIG`; it never falls
back to the default kubeconfig. In PowerShell, from the repository root:

```powershell
$env:GATEWAY_KUBECONFIG = (Resolve-Path .\infra\gateway.kubeconfig).Path
$env:AGENTSHIELD_DEV_AUTHORITY = "1"
.\.venv\Scripts\python.exe -m gateway.mcp_server
```

The server refuses startup without an injected provider unless
`AGENTSHIELD_DEV_AUTHORITY=1`. Keep that flag limited to local development and
keep the kubeconfig out of Git. The live test is skipped unless
`GATEWAY_KUBECONFIG` is set; it injects a test authority provider and does not
verify the missing production backend claim service.

## Historical snapshot: Next narrow step (pre-D1)

The note below is retained from the pre-D1 handoff. The D1 backend authority,
proposer registry, and council now exist; see the current D1/D2 sections below.

Run the optional live test against Minikube with the service-account kubeconfig,
then integrate backend authorization and audit before treating any MCP read as
a contract-approved action. The current backend branch contains schemas and
health routes but not the contract or claim endpoints needed for that flow.
Keep credentials outside the repository and model context.

## Current Control status monitor flow

The authenticated backend route `GET /api/v1/cluster/deployment` uses the
internal monitor authority service. That service creates contracts through the
normal `ContractService` and policy evaluator, bound only to
`get_deployments` for namespace `demo`, target `deployment/demo-app`, with
`requires_approval=false` and a 1800-second lifetime. The server-owned
`system:monitor` principal cannot be created through public contract endpoints,
and it cannot request scale or restart. A still-active monitor contract is
reused while more than five minutes remain; otherwise the service renews it.

For each uncached status request, the backend posts the contract ID, fixed
`get_deployment` tool and fixed `{namespace: demo, name: demo-app}` arguments
to the private gateway listener at `/internal/v1/execute`, authenticated with
`X-Gateway-Secret`. The gateway runs the existing `Gateway.execute` path, which
revalidates current authority, claims the read action, then dispatches through
the gateway-only Kubernetes reader. The private execute port is not published
to the host. `AGENTSHIELD_CONTRACT_ID` remains exclusively for the separate
agent-facing MCP read server.

Status results are coalesced for four seconds. Denials and transport failures
return a `BLOCK` status rather than reusing old deployment data. Each uncached
read creates an `authority_claims` row and audit event; read claims do not
consume contract `max_executions`, but they do grow the audit/claim tables.

The Control screen's optional execution Objective is audit-only context. The
backend records it with the execution audit event; it is never sent as a
gateway tool argument and cannot change the contract-authorized action.

## Advisory proposer registry and council (D1/D2)

The authenticated backend exposes `/api/v1/proposers/providers` and
`/api/v1/proposers` for the registry, plus `POST /api/v1/agent/proposals` for
the council. Registry changes require ADMIN; viewing provider metadata is
limited to ADMIN, APPROVER, and AUDITOR; enabled proposer records can be read
by AGENT as well. The registry permits at most six enabled proposers. Provider
URLs, key values, and key-variable names are server configuration only; the
provider catalog returns the configured kind/model and a `key_configured`
boolean, never connection credentials.

Proposers are untrusted and advisory. They receive only the bounded objective
and allowlisted deployment counts, reduced image reference, pod phases, and
restart counts. They have no tools, shell, kubeconfig, gateway URL, or shared
secret. Every provider output is strictly validated before it can appear in a
vote. Council members run independently, at most four concurrently, with a
20-second default per-provider timeout and a 30-second total deadline. A user
may request one council run every five seconds. Invalid votes use fixed reason
codes; split votes, restart proposals, and low-confidence votes set a review
hint.

The council never creates, approves, or executes a contract and never calls a
gateway write adapter. Evidence collection reuses the existing authorized
monitor read path; no evidence means no model calls. A human reviews any vote
and creates the contract through the normal form before approval or Start.
The protected target is fixed by design to namespace `demo`, deployment
`demo-app`.

For local Ollama, the optional Compose `agent` profile persists models in a
named volume and connects only to the internal network; it publishes no port
and receives no gateway credential or kubeconfig. Configure
`AGENT_PROVIDERS_JSON` for the Compose service hostname or run a host instance
and use `host.docker.internal` from the backend container. Verify the model ID
and endpoint before enabling a provider. The server reads provider keys only
from the named environment variables at request time.
