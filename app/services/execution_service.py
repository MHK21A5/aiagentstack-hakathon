"""Secure contract execution orchestration service."""

from __future__ import annotations

import hmac
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.api.deps import AuthorizationDeniedError, record_authorization_denied
from app.db.database import ContractDatabase
from app.execution.base import (
    ExecutionAdapter,
    ExecutionTimeoutError,
    SandboxUnavailableError,
)
from app.execution.sandbox import LocalMockSandboxAdapter
from app.execution.gateway_client import GatewayExecutionAdapter
from app.schemas.v1.approvals import ApprovalStatus
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse, UserRole
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractCreate, ContractResponse, ContractStatus
from app.schemas.v1.errors import ErrorCode, ErrorDetail
from app.schemas.v1.executions import ExecutionResponse, ExecutionStatus
from app.services.audit_service import AuditService
from app.services.contract_service import ContractNotFoundError
from app.services.policy import PolicyEvaluator
from app.utils.digest import compute_contract_digest


class ExecutionNotFoundError(Exception):
    """Raised when an execution UUID does not exist."""

    def __init__(self, execution_id: UUID) -> None:
        self.execution_id = execution_id
        super().__init__(f"Execution '{execution_id}' was not found.")


class ExecutionService:
    """Enforces pre-execution security checks, atomic claiming, and isolated execution."""

    def __init__(
        self,
        database: ContractDatabase,
        adapter: ExecutionAdapter | None = None,
        policy_evaluator: PolicyEvaluator | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._database = database
        if adapter is not None:
            self._adapter = adapter
        elif os.environ.get("AGENTSHIELD_EXECUTOR", "mock").strip().lower() == "gateway":
            self._adapter = GatewayExecutionAdapter.from_env()
        else:
            self._adapter = LocalMockSandboxAdapter()
        self._policy_evaluator = policy_evaluator or PolicyEvaluator()
        self._audit_service = audit_service or AuditService(database=database)

    def execute_contract(
        self,
        *,
        contract_id: UUID,
        actor: UserResponse,
        execution_note: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> ExecutionResponse:
        """Validate, atomically claim, execute in sandbox, and audit a contract."""
        execution_id = uuid4()
        now = datetime.now(timezone.utc)
        blocked_response: ExecutionResponse | None = None
        denied_error: AuthorizationDeniedError | None = None
        claimed_contract: ContractResponse | None = None
        claimed_requested_by = actor.username

        with self._database.atomic_transaction() as conn:
            contract = self._database.get_contract_in_tx(conn, contract_id)
            if contract is None:
                raise ContractNotFoundError(contract_id)

            requested_by = (
                self._database.get_contract_requested_by_in_tx(conn, contract.contract_id)
                or actor.username
            )
            claimed_requested_by = requested_by

            if actor.role == UserRole.AGENT:
                actor_agent_id = actor.agent_id or f"agent-{actor.username}"
                if contract.agent.agent_id != actor_agent_id:
                    reason = (
                        f"Agent '{actor.username}' attempted to execute contract "
                        f"'{contract_id}' owned by '{contract.agent.agent_id}'."
                    )
                    denied_entry = self._audit_service.build_event(
                        event_type=AuditEventType.AUTHORIZATION_DENIED,
                        agent_id=actor_agent_id,
                        requested_by=actor.username,
                        contract_id=contract.contract_id,
                        contract_version=contract.version,
                        action_name=contract.action.action,
                        decision=contract.policy_decision,
                        contract_status=contract.status,
                        reason=reason,
                        metadata={
                            "role": actor.role.value,
                            "resource": f"POST /api/v1/executions ({contract_id})",
                        },
                        timestamp=now,
                    )
                    self._audit_service.record_event(denied_entry, conn=conn)
                    denied_error = AuthorizationDeniedError(
                        "Agents can only execute their own contracts."
                    )

            if denied_error is None:
                block_error = self._check_pre_execution_security(
                    conn=conn,
                    contract=contract,
                    requested_by=requested_by,
                    now=now,
                )

                if block_error is not None:
                    if (
                        block_error.code == ErrorCode.CONTRACT_EXPIRED
                        and contract.status in {ContractStatus.ACTIVE, ContractStatus.PENDING_APPROVAL}
                    ):
                        self._database.update_contract_status_in_tx(
                            conn,
                            contract_id=contract.contract_id,
                            expected_version=contract.version,
                            expected_status=contract.status,
                            new_status=ContractStatus.EXPIRED,
                        )
                        contract = contract.model_copy(update={"status": ContractStatus.EXPIRED})

                    blocked_response = ExecutionResponse(
                        execution_id=execution_id,
                        contract_id=contract.contract_id,
                        status=ExecutionStatus.BLOCKED,
                        result=None,
                        error=block_error,
                    )
                    self._database.insert_execution_in_tx(
                        conn,
                        execution=blocked_response,
                        contract_version=contract.version,
                        digest=contract.digest,
                        agent_id=contract.agent.agent_id,
                        action_name=contract.action.action,
                        created_at=now,
                    )
                    blocked_audit = self._audit_service.build_event(
                        event_type=AuditEventType.EXECUTION_BLOCKED,
                        agent_id=contract.agent.agent_id,
                        requested_by=actor.username,
                        contract_id=contract.contract_id,
                        contract_version=contract.version,
                        action_name=contract.action.action,
                        decision=contract.policy_decision,
                        contract_status=contract.status,
                        execution_status=ExecutionStatus.BLOCKED,
                        reason=block_error.message,
                        metadata={
                            "execution_id": str(execution_id),
                            "error_code": block_error.code.value,
                        },
                        timestamp=now,
                    )
                    self._audit_service.record_event(blocked_audit, conn=conn)
                else:
                    running_claim = ExecutionResponse(
                        execution_id=execution_id,
                        contract_id=contract.contract_id,
                        status=ExecutionStatus.RUNNING,
                        result=None,
                        error=None,
                    )
                    self._database.insert_execution_in_tx(
                        conn,
                        execution=running_claim,
                        contract_version=contract.version,
                        digest=contract.digest,
                        agent_id=contract.agent.agent_id,
                        action_name=contract.action.action,
                        created_at=now,
                    )
                    started_audit = self._audit_service.build_event(
                        event_type=AuditEventType.EXECUTION_STARTED,
                        agent_id=contract.agent.agent_id,
                        requested_by=actor.username,
                        contract_id=contract.contract_id,
                        contract_version=contract.version,
                        action_name=contract.action.action,
                        decision=contract.policy_decision,
                        contract_status=contract.status,
                        execution_status=ExecutionStatus.RUNNING,
                        reason="Execution claimed and dispatched to isolated sandbox.",
                        metadata={
                            "execution_id": str(execution_id),
                            **({"execution_note": execution_note} if execution_note else {}),
                        },
                        timestamp=now,
                    )
                    self._audit_service.record_event(started_audit, conn=conn)
                    claimed_contract = contract

        if denied_error is not None:
            raise denied_error

        if blocked_response is not None:
            return blocked_response

        assert claimed_contract is not None

        # Execute in isolated adapter outside the SQLite write lock
        try:
            adapter_result = self._adapter.execute(
                claimed_contract,
                execution_id=execution_id,
                timeout_seconds=timeout_seconds,
            )
            final_status = adapter_result.status
            final_result = adapter_result.result
            final_error = adapter_result.error
        except SandboxUnavailableError as exc:
            final_status = ExecutionStatus.BLOCKED
            final_result = None
            final_error = ErrorDetail(
                code=ErrorCode.EXECUTION_FAILED,
                message=str(exc),
            )
        except ExecutionTimeoutError as exc:
            final_status = ExecutionStatus.UNKNOWN
            final_result = None
            final_error = ErrorDetail(
                code=ErrorCode.EXECUTION_FAILED,
                message=str(exc),
            )
        except Exception:
            final_status = ExecutionStatus.FAILED
            final_result = None
            final_error = ErrorDetail(
                code=ErrorCode.EXECUTION_FAILED,
                message="Isolated execution failed safely.",
            )

        final_response = ExecutionResponse(
            execution_id=execution_id,
            contract_id=claimed_contract.contract_id,
            status=final_status,
            result=final_result,
            error=final_error,
        )

        if final_status == ExecutionStatus.SUCCEEDED:
            audit_type = AuditEventType.EXECUTION_SUCCEEDED
            audit_reason = "Action executed successfully in isolated sandbox."
        elif final_status == ExecutionStatus.BLOCKED:
            audit_type = AuditEventType.EXECUTION_BLOCKED
            audit_reason = final_error.message if final_error else "Execution blocked by sandbox."
        else:
            audit_type = AuditEventType.EXECUTION_FAILED
            audit_reason = final_error.message if final_error else f"Execution ended with {final_status.value}."

        finished_at = datetime.now(timezone.utc)
        with self._database.atomic_transaction() as conn:
            self._database.update_execution_outcome_in_tx(
                conn,
                execution=final_response,
                updated_at=finished_at,
            )
            outcome_audit = self._audit_service.build_event(
                event_type=audit_type,
                agent_id=claimed_contract.agent.agent_id,
                requested_by=claimed_requested_by,
                contract_id=claimed_contract.contract_id,
                contract_version=claimed_contract.version,
                action_name=claimed_contract.action.action,
                decision=claimed_contract.policy_decision,
                contract_status=claimed_contract.status,
                execution_status=final_status,
                reason=audit_reason,
                metadata={
                    "execution_id": str(execution_id),
                    **({"execution_note": execution_note} if execution_note else {}),
                    **({"error_code": final_error.code.value} if final_error else {}),
                },
                timestamp=finished_at,
            )
            self._audit_service.record_event(outcome_audit, conn=conn)

        return final_response

    def _check_pre_execution_security(
        self,
        *,
        conn,
        contract: ContractResponse,
        requested_by: str,
        now: datetime,
    ) -> ErrorDetail | None:
        """Run all security, policy, digest, expiry, approval, and claim checks."""
        if contract.policy_decision == PolicyDecision.BLOCK:
            return ErrorDetail(
                code=ErrorCode.POLICY_BLOCKED,
                message="Contracts with PolicyDecision.BLOCK cannot be executed.",
            )

        if contract.status == ContractStatus.EXPIRED or now >= contract.expires_at:
            return ErrorDetail(
                code=ErrorCode.CONTRACT_EXPIRED,
                message="Contract has expired and cannot be executed.",
            )

        if contract.status == ContractStatus.REVOKED:
            return ErrorDetail(
                code=ErrorCode.CONTRACT_REVOKED,
                message="Revoked contracts cannot be executed.",
            )

        if contract.status == ContractStatus.PENDING_APPROVAL:
            return ErrorDetail(
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Contract is awaiting human approval before execution.",
            )

        if contract.status != ContractStatus.ACTIVE:
            return ErrorDetail(
                code=ErrorCode.CONTRACT_NOT_ACTIVE,
                message=f"Contract status '{contract.status.value}' is not executable.",
            )

        recomputed_digest = compute_contract_digest(
            ContractCreate(
                agent=contract.agent,
                requested_by=requested_by,
                action=contract.action,
                constraints=contract.constraints,
            ),
            version=contract.version,
        )
        if not hmac.compare_digest(recomputed_digest, contract.digest):
            return ErrorDetail(
                code=ErrorCode.DIGEST_MISMATCH,
                message="Contract digest verification failed.",
            )

        policy_result = self._policy_evaluator.evaluate(
            action=contract.action,
            constraints=contract.constraints,
        )
        if policy_result.decision == PolicyDecision.BLOCK:
            return ErrorDetail(
                code=ErrorCode.POLICY_BLOCKED,
                message=policy_result.reason,
            )

        if (
            policy_result.decision == PolicyDecision.REVIEW
            or contract.constraints.requires_approval
        ):
            approval = self._database.get_approval_for_contract_in_tx(
                conn,
                contract.contract_id,
                contract.version,
            )
            if (
                approval is None
                or approval.approval_status != ApprovalStatus.APPROVED
                or not hmac.compare_digest(approval.digest, contract.digest)
            ):
                return ErrorDetail(
                    code=ErrorCode.APPROVAL_REQUIRED,
                    message="Valid human approval matching contract version and digest is required.",
                )

        claimed_count = self._database.count_claimed_executions_in_tx(
            conn,
            contract.contract_id,
            contract.version,
        )
        if claimed_count >= contract.constraints.max_executions:
            return ErrorDetail(
                code=ErrorCode.EXECUTION_LIMIT_EXCEEDED,
                message="Contract execution limit reached or an execution is already in flight/unknown.",
            )

        return None

    def list_executions(self, *, actor: UserResponse) -> list[ExecutionResponse]:
        """List executions according to RBAC and AGENT ownership."""
        if actor.role == UserRole.AGENT:
            owner_agent_id = actor.agent_id or f"agent-{actor.username}"
            return self._database.list_executions(agent_id=owner_agent_id)
        return self._database.list_executions()

    def get_execution(
        self,
        *,
        execution_id: UUID,
        actor: UserResponse,
    ) -> ExecutionResponse:
        """Retrieve a single execution by UUID, enforcing AGENT ownership."""
        found = self._database.get_execution_with_owner(execution_id)
        if found is None:
            raise ExecutionNotFoundError(execution_id)
        execution, owner_agent_id = found
        if actor.role == UserRole.AGENT:
            actor_agent_id = actor.agent_id or f"agent-{actor.username}"
            if owner_agent_id != actor_agent_id:
                record_authorization_denied(
                    database=self._database,
                    user=actor,
                    reason=(
                        f"Agent '{actor.username}' attempted to access execution '{execution_id}'."
                    ),
                    resource=f"GET /api/v1/executions/{execution_id}",
                )
                raise AuthorizationDeniedError("Agents can only view their own executions.")
        return execution
