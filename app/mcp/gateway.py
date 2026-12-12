"""MCP-to-Contract gateway orchestration for AgentShield.

Keeps MCP transport concerns separate from contract creation, policy
evaluation, and SQLite persistence.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.db.database import ContractDatabase
from app.execution.base import ExecutionAdapter
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import AgentIdentity, PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractCreate, ContractResponse
from app.schemas.v1.executions import ExecutionStatus
from app.services.audit_service import AuditService
from app.services.contract_service import ContractService
from app.services.execution_service import ExecutionService

logger = logging.getLogger("agentshield.mcp")


class AgentShieldMCPGateway:
    """Evaluates MCP tool requests through ContractService and PolicyEvaluator."""

    def __init__(
        self,
        database: ContractDatabase | None = None,
        db_path: str | Path | None = None,
        execution_adapter: ExecutionAdapter | None = None,
    ) -> None:
        self._database = database or ContractDatabase(db_path=db_path)
        self._database.init_db()
        self._contract_service = ContractService(database=self._database)
        self._audit_service = AuditService(database=self._database)
        self._execution_service = ExecutionService(
            database=self._database,
            adapter=execution_adapter,
        )

    @property
    def database(self) -> ContractDatabase:
        """Return the underlying ContractDatabase instance."""
        return self._database

    def evaluate_action(
        self,
        *,
        action: str,
        target: str,
        namespace: str,
        agent_id: str,
        agent_name: str,
        requested_by: str,
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = True,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
        authenticated_agent: AgentIdentity | None = None,
        allow_unauthenticated_dev: bool | None = None,
        execute: bool = False,
    ) -> dict[str, Any]:
        """Validate inputs, create a contract, apply policy, and return a decision.

        Unauthenticated ``stdio`` requests fail closed unless explicitly enabled
        in non-production via ``allow_unauthenticated_dev=True`` or
        ``AGENTSHIELD_ALLOW_UNAUTHENTICATED_MCP=true``.
        """
        is_production = os.environ.get("AGENTSHIELD_ENV", "development").strip().lower() == "production"
        env_dev_bypass = (
            os.environ.get("AGENTSHIELD_ALLOW_UNAUTHENTICATED_MCP", "false").strip().lower()
            == "true"
        )
        dev_bypass_allowed = (
            False
            if is_production
            else (
                allow_unauthenticated_dev
                if allow_unauthenticated_dev is not None
                else env_dev_bypass
            )
        )

        if authenticated_agent is None and not dev_bypass_allowed:
            id_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
            action_pattern = re.compile(r"^[A-Za-z][A-Za-z0-9._:-]{0,127}$")
            safe_agent_id = (
                agent_id.strip()
                if isinstance(agent_id, str) and id_pattern.fullmatch(agent_id.strip())
                else "unauthenticated-stdio"
            )
            safe_requester = (
                requested_by.strip()
                if isinstance(requested_by, str) and id_pattern.fullmatch(requested_by.strip())
                else "unauthenticated-stdio"
            )
            safe_action = (
                action.strip()
                if isinstance(action, str) and action_pattern.fullmatch(action.strip())
                else None
            )
            denied_entry = self._audit_service.build_event(
                event_type=AuditEventType.AUTHORIZATION_DENIED,
                agent_id=safe_agent_id,
                requested_by=safe_requester,
                contract_id=None,
                contract_version=None,
                action_name=safe_action,
                decision=PolicyDecision.BLOCK,
                contract_status=None,
                reason="Unauthenticated MCP stdio request blocked before contract creation.",
                metadata={
                    "source": "mcp_gateway",
                    "requested_action": action,
                    "target": target,
                    "namespace": namespace,
                    "authenticated": False,
                    "auth_mode": "unauthenticated_stdio",
                },
            )
            self._audit_service.record_event(denied_entry)
            return {
                "decision": PolicyDecision.BLOCK.value,
                "authorized": False,
                "executed": False,
                "requires_approval": False,
                "authenticated": False,
                "auth_mode": "unauthenticated_stdio",
                "contract_id": None,
                "contract_status": None,
                "action": action,
                "target": target,
                "namespace": namespace,
                "message": (
                    "Unauthenticated MCP stdio requests cannot create executable or "
                    "approval-eligible contracts. Provide an authenticated_agent."
                ),
            }

        effective_agent_id = (
            authenticated_agent.agent_id if authenticated_agent is not None else agent_id
        )
        effective_agent_name = (
            authenticated_agent.agent_name if authenticated_agent is not None else agent_name
        )
        effective_requested_by = (
            authenticated_agent.agent_id if authenticated_agent is not None else requested_by
        )
        is_authenticated = authenticated_agent is not None
        auth_mode = "authenticated_principal" if is_authenticated else "unauthenticated_stdio"

        try:
            contract_create = ContractCreate(
                agent=AgentIdentity(
                    agent_id=effective_agent_id,
                    agent_name=effective_agent_name,
                ),
                requested_by=effective_requested_by,
                action=ActionRequest(
                    action=action,
                    target=target,
                    namespace=namespace,
                    parameters={} if parameters is None else parameters,
                ),
                constraints=ContractConstraints(
                    requires_approval=requires_approval,
                    max_executions=max_executions,
                    expires_in_seconds=expires_in_seconds,
                ),
            )
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": "Validation error"}
            field_loc = ".".join(str(part) for part in first_err.get("loc", ()))
            safe_msg = first_err.get("msg", "Invalid MCP tool parameters.")
            raise ValueError(
                f"Invalid MCP tool parameters ({field_loc}): {safe_msg}"
                if field_loc
                else f"Invalid MCP tool parameters: {safe_msg}"
            ) from exc

        contract = self._contract_service.create_contract(
            contract_create,
            audit_event_type=AuditEventType.MCP_ACTION_EVALUATED,
            audit_metadata={
                "source": "mcp_gateway",
                "target": target,
                "namespace": namespace,
                "authenticated": is_authenticated,
                "auth_mode": auth_mode,
            },
        )

        logger.info(
            "mcp_policy_evaluated contract_id=%s agent_id=%s action=%s target=%s namespace=%s decision=%s status=%s auth_mode=%s",
            contract.contract_id,
            contract.agent.agent_id,
            contract.action.action,
            contract.action.target,
            contract.action.namespace,
            contract.policy_decision.value,
            contract.status.value,
            auth_mode,
        )

        decision_payload = self._format_decision(contract)
        decision_payload["authenticated"] = is_authenticated
        decision_payload["auth_mode"] = auth_mode

        if (
            execute
            and is_authenticated
            and contract.policy_decision == PolicyDecision.ALLOW
        ):
            actor = UserResponse(
                user_id=contract.contract_id,
                username=effective_agent_id,
                role=UserRole.AGENT,
                agent_id=effective_agent_id,
                is_active=True,
                created_at=contract.created_at,
            )
            exec_result = self._execution_service.execute_contract(
                contract_id=contract.contract_id,
                actor=actor,
            )
            decision_payload["execution_id"] = str(exec_result.execution_id)
            decision_payload["execution_status"] = exec_result.status.value
            decision_payload["executed"] = exec_result.status == ExecutionStatus.SUCCEEDED
            if exec_result.result is not None:
                decision_payload["result"] = exec_result.result
            if exec_result.error is not None:
                decision_payload["error"] = exec_result.error.model_dump(mode="json")

        return decision_payload

    @staticmethod
    def _format_decision(contract: ContractResponse) -> dict[str, Any]:
        """Format a ContractResponse into a safe, explicit MCP security decision."""
        decision = contract.policy_decision
        if decision == PolicyDecision.ALLOW:
            authorized = True
            requires_approval = False
            message = (
                "Action is authorized by policy (ALLOW) but was NOT executed in Step 5."
            )
        elif decision == PolicyDecision.REVIEW:
            authorized = False
            requires_approval = True
            message = (
                "Human approval is required before execution. "
                "Contract is PENDING_APPROVAL and was NOT executed."
            )
        else:
            authorized = False
            requires_approval = False
            message = (
                "Action is blocked by policy (BLOCK) and was NOT executed."
            )

        return {
            "decision": decision.value,
            "authorized": authorized,
            "executed": False,
            "requires_approval": requires_approval,
            "contract_id": str(contract.contract_id),
            "contract_version": contract.version,
            "contract_status": contract.status.value,
            "digest": contract.digest,
            "agent_id": contract.agent.agent_id,
            "action": contract.action.action,
            "target": contract.action.target,
            "namespace": contract.action.namespace,
            "created_at": contract.created_at.isoformat(),
            "expires_at": contract.expires_at.isoformat(),
            "message": message,
        }
