"""Read-only first step. No production authority provider is implemented yet."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from enum import Enum
from typing import Callable, Literal, Protocol, TypeGuard, overload

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from gateway.redact import redact
from gateway.target import TARGET_DEPLOYMENT, TARGET_NAMESPACE

POLICY_VERSION = "read-v1"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class GetDeploymentRequest(StrictModel):
    namespace: Literal["demo"]
    name: Literal["demo-app"]


GetDeployment = GetDeploymentRequest


class ReadLogsRequest(StrictModel):
    namespace: Literal["demo"]
    deployment: Literal["demo-app"]
    tail_lines: int = Field(default=100, ge=1, le=200)


class ScaleDeploymentRequest(StrictModel):
    namespace: Literal["demo"]
    name: Literal["demo-app"]
    replicas: int = Field(strict=True, ge=1, le=3)


class RestartDeploymentRequest(StrictModel):
    namespace: Literal["demo"]
    name: Literal["demo-app"]


ToolName = Literal["get_deployment", "read_logs", "scale_deployment", "restart_deployment"]
ToolArguments = GetDeploymentRequest | ReadLogsRequest | ScaleDeploymentRequest | RestartDeploymentRequest


def _validate_get_deployment(arguments: object) -> ToolArguments:
    return GetDeploymentRequest.model_validate(arguments)


def _validate_read_logs(arguments: object) -> ToolArguments:
    return ReadLogsRequest.model_validate(arguments)


def _validate_scale(arguments: object) -> ToolArguments:
    return ScaleDeploymentRequest.model_validate(arguments)


def _validate_restart(arguments: object) -> ToolArguments:
    return RestartDeploymentRequest.model_validate(arguments)


TOOL_ARGS: dict[ToolName, Callable[[object], ToolArguments]] = {
    "get_deployment": _validate_get_deployment,
    "read_logs": _validate_read_logs,
    "scale_deployment": _validate_scale,
    "restart_deployment": _validate_restart,
}


def _is_tool_name(tool: str) -> TypeGuard[ToolName]:
    return tool in TOOL_ARGS


class PodSummary(StrictModel):
    name: str
    phase: str | None
    restarts: int


class DeploymentSnapshot(StrictModel):
    desired_replicas: int | None
    ready_replicas: int | None
    available_replicas: int | None
    image: str | None
    rollout_complete: bool
    pods: list[PodSummary]


class LogsSnapshot(StrictModel):
    pod_name: str
    log_lines_untrusted_data: list[str]
    truncated: bool


class GetDeploymentResult(StrictModel):
    decision: Literal["ALLOW", "BLOCK"]
    reason_code: str
    namespace: str | None = None
    deployment: str | None = None
    desired_replicas: int | None = None
    ready_replicas: int | None = None
    available_replicas: int | None = None
    image: str | None = None
    rollout_complete: bool | None = None
    pods: list[PodSummary] = Field(default_factory=list)


class ReadLogsResult(StrictModel):
    decision: Literal["ALLOW", "BLOCK"]
    reason_code: str
    namespace: str | None = None
    deployment: str | None = None
    pod_name: str | None = None
    tail_lines: int | None = None
    log_lines_untrusted_data: list[str] = Field(default_factory=list)
    truncated: bool = False


class Authority(StrictModel):
    contract_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    run_id: str = Field(min_length=1)
    policy_version: Literal["read-v1"]
    status: Literal["active"]
    confirmed: bool
    issued_at: datetime
    expires_at: datetime
    namespace: Literal["demo"]
    deployment: Literal["demo-app"]
    allowed_tools: tuple[ToolName, ...]
    contract_digest: str = ""


class Action(StrictModel):
    action_id: str = Field(min_length=1)
    contract_id: str
    contract_version: int
    run_id: str
    policy_version: Literal["read-v1"]
    tool: ToolName
    arguments: ToolArguments


class AuthorityProvider(Protocol):
    """Constructed with a trusted backend session, never model-supplied identity.

    current() returns decoded Python fields (UTC-aware datetime, tuple tools).
    claim() atomically rechecks current authority and records an immutable action.
    True means this exact action is newly claimed; duplicates must return False.
    """

    def current(self) -> object: ...

    def claim(self, action: Action) -> bool: ...


class KubernetesReader(Protocol):
    def get_deployment(self, arguments: GetDeploymentRequest) -> DeploymentSnapshot: ...

    def read_logs(self, arguments: ReadLogsRequest) -> LogsSnapshot: ...


class KubernetesWriter(Protocol):
    def scale(self, namespace: str, name: str, replicas: int) -> dict[str, object]: ...
    def restart(self, namespace: str, name: str) -> dict[str, object]: ...


class ReasonCode(str, Enum):
    ALLOW = "ALLOW"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    TARGET_BLOCKED = "TARGET_BLOCKED"
    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    TOOL_UNDELEGATED = "TOOL_UNDELEGATED"


def decide(tool: str, arguments: ToolArguments, authority: Authority) -> str:
    target = getattr(arguments, "name", None) or getattr(arguments, "deployment", None)
    if arguments.namespace != TARGET_NAMESPACE or target != TARGET_DEPLOYMENT:
        return ReasonCode.TARGET_BLOCKED
    if tool not in authority.allowed_tools:
        return ReasonCode.TOOL_UNDELEGATED
    if tool == "restart_deployment" and not authority.confirmed:
        return ReasonCode.APPROVAL_REQUIRED
    if tool == "scale_deployment" and not authority.confirmed:
        return ReasonCode.APPROVAL_REQUIRED
    return ReasonCode.ALLOW


class Blocked(Exception):
    """Hard denial. Human approval cannot override this result."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def validate_tool_arguments(
    tool: str,
    arguments: object,
) -> tuple[ToolName, ToolArguments]:
    if not _is_tool_name(tool):
        raise Blocked("unknown_tool")
    try:
        validated_arguments = TOOL_ARGS[tool](arguments)
    except ValidationError:
        raise Blocked("invalid_arguments") from None
    return tool, validated_arguments


class DispatchOutcomeUnknown(Exception):
    """Claim was consumed; persist UNKNOWN and reconcile, never auto-retry."""


class Gateway:
    def __init__(
        self,
        authority: AuthorityProvider,
        adapter: KubernetesReader,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        action_id_factory: Callable[[], str] | None = None,
        audit: Callable[[str], None] = lambda _reason: None,
    ) -> None:
        self.authority = authority
        self.adapter = adapter
        self.clock = clock
        self.action_id_factory = action_id_factory
        self.audit = audit

    @overload
    def execute(
        self,
        action_id: str | None,
        tool: Literal["get_deployment"],
        arguments: object,
    ) -> GetDeploymentResult: ...

    @overload
    def execute(
        self,
        action_id: str | None,
        tool: Literal["read_logs"],
        arguments: object,
    ) -> ReadLogsResult: ...

    def execute(
        self,
        action_id: str | None,
        tool: str,
        arguments: object,
    ) -> GetDeploymentResult | ReadLogsResult:
        """action_id comes from trusted orchestration, not an MCP tool argument."""
        tool, args = validate_tool_arguments(tool, arguments)
        if tool in ("scale_deployment", "restart_deployment"):
            return self._execute_write(tool, args)
        try:
            # Revalidate even model instances; do not trust model_construct().
            raw = self.authority.current()
            if isinstance(raw, BaseModel):
                raw = raw.model_dump()
            authority = Authority.model_validate(raw)
            if authority.confirmed is not True:
                raise ValueError("contract not confirmed")
            now = self.clock()
            if any(t.tzinfo is None or t.utcoffset() is None for t in
                   (now, authority.issued_at, authority.expires_at)):
                raise ValueError("timezone required")
            if not (authority.issued_at <= now < authority.expires_at):
                raise ValueError("outside validity period")
            if authority.expires_at - authority.issued_at > timedelta(minutes=30):
                raise ValueError("lifetime exceeds maximum")
            if tool not in authority.allowed_tools:
                raise ValueError("tool not delegated")
            deployment = (
                args.name
                if isinstance(args, GetDeploymentRequest)
                else args.deployment
            )
            if (
                authority.namespace != args.namespace
                or authority.deployment != deployment
            ):
                raise ValueError("target not delegated")
            if action_id is None:
                if self.action_id_factory is None:
                    raise ValueError("trusted action ID unavailable")
                action_id = self.action_id_factory()
            action = Action(
                action_id=action_id,
                contract_id=authority.contract_id,
                contract_version=authority.version,
                run_id=authority.run_id,
                policy_version=POLICY_VERSION,
                tool=tool,
                arguments=args,
            )
            if self.authority.claim(action) is not True:
                raise ValueError("claim refused")
        except Exception as error:
            # Do not leak backend payloads or credentials through error strings.
            # Preserve only fixed authority reason codes; discard all exception text.
            reason_code = getattr(error, "reason_code", None)
            if reason_code not in {
                "UNAUTHORIZED", "CONTRACT_NOT_FOUND", "CONTRACT_INACTIVE",
                "CONTRACT_REVOKED", "CONTRACT_EXPIRED", "SCOPE_MISMATCH",
                "APPROVAL_REQUIRED",
            }:
                reason_code = "authority_or_claim_denied"
            raise Blocked(reason_code) from None
        try:
            if isinstance(args, GetDeploymentRequest):
                result = self.adapter.get_deployment(args)
                return GetDeploymentResult(
                    decision="ALLOW",
                    reason_code="AUTHORITY_CLAIMED",
                    namespace=args.namespace,
                    deployment=args.name,
                    **result.model_dump(),
                )
            result = self.adapter.read_logs(args)
            return ReadLogsResult(
                decision="ALLOW",
                reason_code="AUTHORITY_CLAIMED",
                namespace=args.namespace,
                deployment=args.deployment,
                tail_lines=args.tail_lines,
                pod_name=result.pod_name,
                log_lines_untrusted_data=[
                    redact(line) for line in result.log_lines_untrusted_data
                ],
                truncated=result.truncated,
            )
        except Exception:
            raise DispatchOutcomeUnknown("dispatch_outcome_unknown") from None

    def _execute_write(self, tool: str, args: ToolArguments) -> dict[str, object]:
        if not isinstance(args, (ScaleDeploymentRequest, RestartDeploymentRequest)):
            raise Blocked(ReasonCode.INVALID_ARGUMENTS)
        try:
            authority = Authority.model_validate(self.authority.current())
            now = self.clock()
            if (authority.status != "active"
                    or not authority.issued_at <= now < authority.expires_at
                    or authority.expires_at - authority.issued_at > timedelta(minutes=30)):
                raise ValueError
            if not authority.confirmed and tool != "restart_deployment":
                raise Blocked(ReasonCode.APPROVAL_REQUIRED)
            decision = decide(tool, args, authority)
            if not authority.contract_digest:
                raise ValueError
            if decision != ReasonCode.ALLOW:
                if decision == ReasonCode.APPROVAL_REQUIRED:
                    return {"status": "pending_review", "reason_code": decision}
                raise Blocked(decision)
            payload = {
                "contract_id": authority.contract_id,
                "contract_version": authority.version,
                "tool": tool,
                "arguments": args.model_dump(mode="json"),
                "contract_digest": authority.contract_digest,
            }
            action_id = hashlib.sha256(json.dumps(
                payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()).hexdigest()
            action = Action(
                action_id=action_id, contract_id=authority.contract_id,
                contract_version=authority.version, run_id=authority.run_id,
                policy_version=POLICY_VERSION, tool=tool, arguments=args,
            )
            if self.authority.claim(action) is not True:
                raise Blocked("CLAIM_REFUSED")
            second = Authority.model_validate(self.authority.current())
            if (second.contract_id != authority.contract_id or second.version != authority.version
                    or second.contract_digest != authority.contract_digest or not second.confirmed
                    or not second.issued_at <= self.clock() < second.expires_at):
                self.audit("aborted_before_dispatch")
                return {"status": "aborted_before_dispatch", "reason_code": "AUTHORITY_CHANGED"}
        except Blocked:
            raise
        except Exception as error:
            reason_code = getattr(error, "reason_code", None)
            if reason_code not in {
                "UNAUTHORIZED", "CONTRACT_NOT_FOUND", "CONTRACT_INACTIVE",
                "CONTRACT_REVOKED", "CONTRACT_EXPIRED", "SCOPE_MISMATCH",
                "APPROVAL_REQUIRED",
            }:
                reason_code = "AUTHORITY_DENIED"
            raise Blocked(reason_code) from None
        try:
            if tool == "scale_deployment" and isinstance(args, ScaleDeploymentRequest):
                rollout = self.adapter.scale(args.namespace, args.name, args.replicas)  # type: ignore[attr-defined]
            elif tool == "restart_deployment" and isinstance(args, RestartDeploymentRequest):
                rollout = self.adapter.restart(args.namespace, args.name)  # type: ignore[attr-defined]
            else:
                raise Blocked(ReasonCode.INVALID_ARGUMENTS)
            return {"status": rollout["status"], "reason_code": "DISPATCHED", "rollout": rollout}
        except Blocked:
            raise
        except Exception:
            raise DispatchOutcomeUnknown("dispatch_outcome_unknown") from None
