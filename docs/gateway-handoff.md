# Gateway first step and backend handoff

Implemented: a transport-independent, read-only execution boundary for
`get_deployment(namespace="demo", name="demo-app")`. All other tools are blocked.
This is a proposal for Developer B to review, not an existing backend API.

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
  action; duplicates and mismatches are denied. This applies even to ALLOW reads.
- The backend must enforce one active run per contract, unique action claims and
  server-side expiry. Gateway prechecks alone cannot close the race between a
  read of authority and execution. Revocation before the claim must deny it.
- A dispatched operation can complete after Stop. Dispatch failures raise
  `DispatchOutcomeUnknown`: orchestration must persist UNKNOWN and reconcile,
  without automatic redispatch. Successful results also need backend audit
  persistence. These persistence mechanisms are not implemented here.

No production provider, authentication, HTTP routes, SQLite tables, approval
lifecycle, MCP transport or Kubernetes adapter is implemented in this step.
The mocks in `tests/` are synthetic fixtures, never a deployment option. Replay
tests verify that the gateway respects a refused claim; they do not prove atomic
backend behavior. Contract fields are a narrow read-only proposal, not a final
schema for scaling and restart. Coordinate that schema before integration.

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
MCP and Kubernetes dependencies are deliberately deferred until their adapters
are implemented and verified; no SDK method compatibility is claimed yet.

## Next narrow step

The demo namespace, deployment `demo-app`, service account, and real-token RBAC
checks are in place. Add a Kubernetes reader and a single `get_deployment` MCP
tool for namespace `demo` and deployment `demo-app`, with no write operations.
Do not dispatch it through a stub claim provider: backend authorization must
implement the authenticated `current()` and atomic `claim(action)` interface
above first. The current backend branch contains schemas and health routes but
not the contract or claim endpoints needed for live dispatch. Keep credentials
outside the repository and model context.
