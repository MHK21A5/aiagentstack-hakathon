"""Read-only first step. No production authority provider is implemented yet."""

from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

POLICY_VERSION = "read-v1"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class GetDeployment(StrictModel):
    namespace: Literal["demo"]
    name: Literal["demo-app"]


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
    allowed_tools: tuple[Literal["get_deployment"], ...]


class Action(StrictModel):
    action_id: str = Field(min_length=1)
    contract_id: str
    contract_version: int
    run_id: str
    policy_version: Literal["read-v1"]
    tool: Literal["get_deployment"]
    arguments: GetDeployment


class AuthorityProvider(Protocol):
    """Constructed with a trusted backend session, never model-supplied identity.

    current() returns decoded Python fields (UTC-aware datetime, tuple tools).
    claim() atomically rechecks current authority and records an immutable action.
    True means this exact action is newly claimed; duplicates must return False.
    """

    def current(self) -> object: ...

    def claim(self, action: Action) -> bool: ...


class DeploymentReader(Protocol):
    def get_deployment(self, namespace: str, name: str) -> object: ...


class Blocked(Exception):
    """Hard denial. Human approval cannot override this result."""


class DispatchOutcomeUnknown(Exception):
    """Claim was consumed; persist UNKNOWN and reconcile, never auto-retry."""


class Gateway:
    def __init__(
        self,
        authority: AuthorityProvider,
        adapter: DeploymentReader,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.authority = authority
        self.adapter = adapter
        self.clock = clock

    def execute(self, action_id: str, tool: str, arguments: object) -> object:
        """action_id comes from trusted orchestration, not an MCP tool argument."""
        if tool != "get_deployment":
            raise Blocked("unknown_tool")
        try:
            args = GetDeployment.model_validate(arguments)
        except ValidationError:
            raise Blocked("invalid_arguments") from None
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
            action = Action(
                action_id=action_id,
                contract_id=authority.contract_id,
                contract_version=authority.version,
                run_id=authority.run_id,
                policy_version=POLICY_VERSION,
                tool="get_deployment",
                arguments=args,
            )
            if self.authority.claim(action) is not True:
                raise ValueError("claim refused")
        except Exception:
            # Do not leak backend payloads or credentials through error strings.
            raise Blocked("authority_or_claim_denied") from None
        try:
            return self.adapter.get_deployment(args.namespace, args.name)
        except Exception:
            raise DispatchOutcomeUnknown("dispatch_outcome_unknown") from None
