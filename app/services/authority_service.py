"""Backend-owned authority reads and atomic gateway action claims."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pydantic import Field

from app.core.target import TARGET_DEPLOYMENT, TARGET_NAMESPACE
from app.db.database import ContractDatabase
from app.schemas.v1.approvals import ApprovalDecision, ApprovalStatus
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.common import BaseContractModel, IdentifierStr, PolicyDecision, StrictPositiveInt
from app.schemas.v1.contracts import ContractResponse, ContractStatus
from app.services.audit_service import AuditService

POLICY_VERSION = "read-v1"
ACTION_TO_TOOL = {
    "get_deployments": "get_deployment",
    "get_pod_logs": "read_logs",
    "scale_deployment": "scale_deployment",
    "restart_deployment": "restart_deployment",
}
WRITE_TOOLS = frozenset({"scale_deployment", "restart_deployment"})


class GatewayClaimRequest(BaseContractModel):
    """Wire representation of gateway.boundary.Action."""

    action_id: IdentifierStr
    contract_id: UUID
    contract_version: StrictPositiveInt
    run_id: IdentifierStr
    policy_version: str = Field(min_length=1, max_length=64)
    tool: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any]


class AuthorityOutcome(Exception):
    def __init__(self, status_code: int, reason_code: str) -> None:
        self.status_code = status_code
        self.reason_code = reason_code
        super().__init__(reason_code)


def _deployment_target(target: str) -> str:
    return target.removeprefix("deployment/")


def _approval_matches(contract: ContractResponse, approval: object | None) -> bool:
    return bool(
        approval is not None
        and getattr(approval, "contract_version", None) == contract.version
        and getattr(approval, "digest", None) == contract.digest
        and getattr(approval, "approval_status", None) == ApprovalStatus.APPROVED
        and getattr(approval, "decision", None) == ApprovalDecision.APPROVE
    )


def _is_confirmed(contract: ContractResponse, approval: object | None) -> bool:
    return contract.status == ContractStatus.ACTIVE and (
        (
            contract.policy_decision == PolicyDecision.ALLOW
            and not contract.constraints.requires_approval
        )
        or _approval_matches(contract, approval)
    )


class AuthorityService:
    def __init__(self, database: ContractDatabase) -> None:
        self.database = database
        self.audit = AuditService(database)

    def current(self, contract_id: UUID) -> dict[str, Any]:
        contract = self.database.get_contract(contract_id)
        if contract is None:
            raise AuthorityOutcome(404, "CONTRACT_NOT_FOUND")
        now = datetime.now(timezone.utc)
        self._check_lifecycle(contract, now)
        deployment = _deployment_target(contract.action.target)
        if contract.action.namespace != TARGET_NAMESPACE or deployment != TARGET_DEPLOYMENT:
            raise AuthorityOutcome(409, "SCOPE_MISMATCH")

        approval = self.database.get_approval_for_contract(contract_id, contract.version)
        confirmed = _is_confirmed(contract, approval)
        return {
            "contract_id": str(contract.contract_id),
            "version": contract.version,
            "run_id": str(contract.contract_id),
            "policy_version": POLICY_VERSION,
            "status": "active",
            "confirmed": confirmed,
            "issued_at": contract.created_at,
            "expires_at": contract.expires_at,
            "namespace": contract.action.namespace,
            "deployment": deployment,
            "allowed_tools": [ACTION_TO_TOOL[contract.action.action]]
            if contract.action.action in ACTION_TO_TOOL
            else [],
            "contract_digest": contract.digest,
        }

    def claim(self, path_contract_id: UUID, request: GatewayClaimRequest) -> str | None:
        """Return None on claim; otherwise commit an audited refusal reason."""
        now = datetime.now(timezone.utc)
        try:
            canonical_arguments = json.dumps(
                request.arguments,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError):
            with self.database.atomic_transaction() as conn:
                contract = self.database.get_contract_in_tx(conn, path_contract_id)
                self._audit_claim(conn, contract, request, "SCOPE_MISMATCH", now)
            return "SCOPE_MISMATCH"
        digest = hashlib.sha256(canonical_arguments).hexdigest()
        refusal: str | None = None
        with self.database.atomic_transaction() as conn:
            contract = self.database.get_contract_in_tx(conn, path_contract_id)
            if contract is None:
                refusal = "CONTRACT_NOT_FOUND"
            else:
                refusal = self._claim_refusal(conn, path_contract_id, contract, request, digest, now)
                if refusal is None:
                    self.database.insert_authority_claim_in_tx(
                        conn,
                        action_id=request.action_id,
                        contract_id=contract.contract_id,
                        contract_version=contract.version,
                        tool=request.tool,
                        kind="write" if request.tool in WRITE_TOOLS else "read",
                        arguments_digest=digest,
                        claimed_at=now,
                    )

            self._audit_claim(conn, contract, request, refusal or "CLAIMED", now)
        return refusal

    def audit_unauthorized(self) -> None:
        now = datetime.now(timezone.utc)
        entry = self.audit.build_event(
            event_type=AuditEventType.AUTHORITY_CLAIM_REJECTED,
            agent_id="gateway",
            requested_by="gateway",
            contract_id=None,
            contract_version=None,
            action_name=None,
            decision=None,
            contract_status=None,
            reason="UNAUTHORIZED",
            metadata={"reason_code": "UNAUTHORIZED"},
            timestamp=now,
        )
        self.audit.record_event(entry)

    def audit_invalid_claim(self, contract_id: UUID) -> None:
        now = datetime.now(timezone.utc)
        entry = self.audit.build_event(
            event_type=AuditEventType.AUTHORITY_CLAIM_REJECTED,
            agent_id="gateway",
            requested_by="gateway",
            contract_id=contract_id,
            contract_version=None,
            action_name=None,
            decision=None,
            contract_status=None,
            reason="INVALID_ACTION",
            metadata={"reason_code": "INVALID_ACTION"},
            timestamp=now,
        )
        self.audit.record_event(entry)

    def _claim_refusal(
        self,
        conn: Any,
        contract_id: UUID,
        contract: ContractResponse,
        request: GatewayClaimRequest,
        digest: str,
        now: datetime,
    ) -> str | None:
        if contract.status == ContractStatus.REVOKED:
            return "CONTRACT_REVOKED"
        if contract.status == ContractStatus.EXPIRED or now >= contract.expires_at:
            return "CONTRACT_EXPIRED"
        if contract.status != ContractStatus.ACTIVE:
            return "CONTRACT_INACTIVE"

        existing = self.database.get_authority_claim_in_tx(conn, request.action_id)
        if existing is not None:
            return "ACTION_ALREADY_CLAIMED" if hmac.compare_digest(
                existing["arguments_digest"], digest
            ) else "ACTION_ID_REUSED"

        approval = self.database.get_approval_for_contract_in_tx(
            conn, contract_id, contract.version
        )
        if not _is_confirmed(contract, approval):
            return "APPROVAL_REQUIRED"
        if (
            request.contract_id != contract_id
            or request.contract_version != contract.version
            or request.run_id != str(contract_id)
            or request.policy_version != POLICY_VERSION
        ):
            return "SCOPE_MISMATCH"

        deployment = _deployment_target(contract.action.target)
        expected_tool = ACTION_TO_TOOL.get(contract.action.action)
        if (
            contract.action.namespace != TARGET_NAMESPACE
            or deployment != TARGET_DEPLOYMENT
            or request.tool != expected_tool
        ):
            return "SCOPE_MISMATCH"

        if request.tool == "get_deployment":
            expected_arguments: dict[str, Any] = {
                "namespace": contract.action.namespace,
                "name": deployment,
            }
        elif request.tool == "read_logs":
            params = contract.action.parameters
            if set(params) - {"tail_lines"}:
                return "SCOPE_MISMATCH"
            tail_lines = params.get("tail_lines", 100)
            if (
                isinstance(tail_lines, bool)
                or not isinstance(tail_lines, int)
                or not 1 <= tail_lines <= 200
            ):
                return "SCOPE_MISMATCH"
            expected_arguments = {
                "namespace": contract.action.namespace,
                "deployment": deployment,
                "tail_lines": tail_lines,
            }
            requested_tail_lines = request.arguments.get("tail_lines")
            if (
                type(request.arguments.get("namespace")) is not str
                or type(request.arguments.get("deployment")) is not str
                or type(requested_tail_lines) is not int
                or not 1 <= requested_tail_lines <= 200
            ):
                return "SCOPE_MISMATCH"
        elif request.tool == "scale_deployment":
            params = contract.action.parameters
            if set(params) - {"replicas", "reason"}:
                return "SCOPE_MISMATCH"
            replicas = params.get("replicas")
            if type(replicas) is not int or not 1 <= replicas <= 3:
                return "SCOPE_MISMATCH"
            expected_arguments = {
                "namespace": contract.action.namespace,
                "name": deployment,
                "replicas": replicas,
            }
            if contract.policy_decision != PolicyDecision.ALLOW:
                if not _approval_matches(contract, approval):
                    return "APPROVAL_REQUIRED"
        elif request.tool == "restart_deployment":
            if contract.action.parameters:
                return "SCOPE_MISMATCH"
            expected_arguments = {
                "namespace": contract.action.namespace,
                "name": deployment,
            }
            if not _approval_matches(contract, approval):
                return "APPROVAL_REQUIRED"
        else:
            return "SCOPE_MISMATCH"

        if request.arguments != expected_arguments:
            return "SCOPE_MISMATCH"
        return None

    def _check_lifecycle(self, contract: ContractResponse, now: datetime) -> None:
        if contract.status == ContractStatus.REVOKED:
            raise AuthorityOutcome(409, "CONTRACT_REVOKED")
        if contract.status == ContractStatus.EXPIRED or now >= contract.expires_at:
            raise AuthorityOutcome(409, "CONTRACT_EXPIRED")
        if contract.status != ContractStatus.ACTIVE:
            raise AuthorityOutcome(409, "CONTRACT_INACTIVE")

    def _audit_claim(
        self,
        conn: Any,
        contract: ContractResponse | None,
        request: GatewayClaimRequest,
        reason_code: str,
        now: datetime,
    ) -> None:
        event_type = (
            AuditEventType.AUTHORITY_CLAIMED
            if reason_code == "CLAIMED"
            else AuditEventType.AUTHORITY_CLAIM_REJECTED
        )
        entry = self.audit.build_event(
            event_type=event_type,
            agent_id="gateway",
            requested_by="gateway",
            contract_id=contract.contract_id if contract else request.contract_id,
            contract_version=contract.version if contract else request.contract_version,
            action_name=contract.action.action if contract else None,
            decision=contract.policy_decision if contract else None,
            contract_status=contract.status if contract else None,
            reason=reason_code,
            metadata={"action_id": request.action_id, "reason_code": reason_code},
            timestamp=now,
        )
        self.audit.record_event(entry, conn=conn)
