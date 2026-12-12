"""Secure contract execution orchestration service."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.api.deps import AuthorizationDeniedError, record_authorization_denied
from app.db.database import ContractDatabase
from app.execution.base import (
    ExecutionAdapter,
    ExecutionAdapterResult,
    ExecutionTimeoutError,
    SandboxUnavailableError,
)
from app.execution.factory import create_execution_adapter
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
        self._adapter = adapter
        self._policy_evaluator = policy_evaluator or PolicyEvaluator()
        self._audit_service = audit_service or AuditService(database=database)

    def _resolve_adapter(self) -> ExecutionAdapter:
        """Lazily resolve the configured ExecutionAdapter when execution/recovery runs."""
        if self._adapter is None:
            self._adapter = create_execution_adapter()
        return self._adapter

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
                    pending_claim = ExecutionResponse(
                        execution_id=execution_id,
                        contract_id=contract.contract_id,
                        status=ExecutionStatus.PENDING,
                        result=None,
                        error=None,
                    )
                    self._database.insert_execution_in_tx(
                        conn,
                        execution=pending_claim,
                        contract_version=contract.version,
                        digest=contract.digest,
                        agent_id=contract.agent.agent_id,
                        action_name=contract.action.action,
                        created_at=now,
                    )
                    requested_audit = self._audit_service.build_event(
                        event_type=AuditEventType.EXECUTION_REQUESTED,
                        agent_id=contract.agent.agent_id,
                        requested_by=actor.username,
                        contract_id=contract.contract_id,
                        contract_version=contract.version,
                        action_name=contract.action.action,
                        decision=contract.policy_decision,
                        contract_status=contract.status,
                        execution_status=ExecutionStatus.PENDING,
                        reason="Execution request validated and claimed atomically.",
                        metadata={
                            "execution_id": str(execution_id),
                            **({"execution_note": execution_note} if execution_note else {}),
                        },
                        timestamp=now,
                    )
                    self._audit_service.record_event(requested_audit, conn=conn)
                    claimed_contract = contract

        if denied_error is not None:
            raise denied_error

        if blocked_response is not None:
            return blocked_response

        assert claimed_contract is not None

        # Transition PENDING -> RUNNING atomically with EXECUTION_STARTED audit before dispatch
        started_at = datetime.now(timezone.utc)
        with self._database.atomic_transaction() as conn:
            transitioned = self._database.transition_execution_status_in_tx(
                conn,
                execution_id=execution_id,
                expected_status=ExecutionStatus.PENDING,
                new_status=ExecutionStatus.RUNNING,
                updated_at=started_at,
            )
            if not transitioned:
                raise RuntimeError(f"Failed to transition execution '{execution_id}' to RUNNING.")
            started_audit = self._audit_service.build_event(
                event_type=AuditEventType.EXECUTION_STARTED,
                agent_id=claimed_contract.agent.agent_id,
                requested_by=claimed_requested_by,
                contract_id=claimed_contract.contract_id,
                contract_version=claimed_contract.version,
                action_name=claimed_contract.action.action,
                decision=claimed_contract.policy_decision,
                contract_status=claimed_contract.status,
                execution_status=ExecutionStatus.RUNNING,
                reason="Execution claimed and dispatched to isolated sandbox.",
                metadata={
                    "execution_id": str(execution_id),
                    **({"execution_note": execution_note} if execution_note else {}),
                },
                timestamp=started_at,
            )
            self._audit_service.record_event(started_audit, conn=conn)

        # Execute in isolated adapter outside the SQLite write lock
        adapter = self._resolve_adapter()
        try:
            adapter_result = adapter.execute(
                claimed_contract,
                execution_id=execution_id,
                timeout_seconds=timeout_seconds,
            )
            final_status = adapter_result.status
            final_result = adapter_result.result
            final_error = adapter_result.error
        except SandboxUnavailableError as exc:
            final_status = ExecutionStatus.FAILED
            final_result = None
            final_error = ErrorDetail(
                code=ErrorCode.SANDBOX_UNAVAILABLE,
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
        elif final_status == ExecutionStatus.UNKNOWN:
            audit_type = AuditEventType.EXECUTION_UNKNOWN
            audit_reason = (
                final_error.message
                if final_error
                else "Execution outcome is unknown and will not be retried automatically."
            )
        else:
            audit_type = AuditEventType.EXECUTION_FAILED
            audit_reason = final_error.message if final_error else f"Execution ended with {final_status.value}."

        workload_name = None
        if final_result and "workload_name" in final_result:
            workload_name = final_result["workload_name"]
        elif final_error and final_error.details and "workload_name" in final_error.details:
            workload_name = final_error.details["workload_name"]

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
                    **({"workload_name": workload_name} if workload_name else {}),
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

    def reconcile_running_executions(
        self,
        *,
        include_unknown: bool = False,
    ) -> list[ExecutionResponse]:
        """Safely reconcile interrupted PENDING/RUNNING (and optional UNKNOWN) executions."""
        pending_or_running = self._database.list_incomplete_executions(
            include_unknown=include_unknown
        )
        reconciled: list[ExecutionResponse] = []
        inspector = getattr(self._resolve_adapter(), "inspect_workload", None) if pending_or_running else None

        for current_exec in pending_or_running:
            contract = self._database.get_contract(current_exec.contract_id)
            if contract is None:
                continue

            outcome: ExecutionAdapterResult | None
            if callable(inspector):
                outcome = inspector(execution_id=current_exec.execution_id, contract=contract)
                if outcome is None:
                    # Workload is still actively running in Kubernetes
                    continue
            else:
                outcome = ExecutionAdapterResult(
                    status=ExecutionStatus.UNKNOWN,
                    error=ErrorDetail(
                        code=ErrorCode.EXECUTION_FAILED,
                        message="Execution interrupted before completion and cannot be verified.",
                    ),
                )

            final_status = outcome.status
            # If an already-UNKNOWN execution is still uncertain, leave it unchanged
            if (
                current_exec.status == ExecutionStatus.UNKNOWN
                and final_status == ExecutionStatus.UNKNOWN
            ):
                continue

            final_response = ExecutionResponse(
                execution_id=current_exec.execution_id,
                contract_id=current_exec.contract_id,
                status=final_status,
                result=outcome.result,
                error=outcome.error,
            )
            if final_status == ExecutionStatus.SUCCEEDED:
                audit_type = AuditEventType.EXECUTION_SUCCEEDED
                reason = "Interrupted execution reconciled as SUCCEEDED."
            elif final_status == ExecutionStatus.UNKNOWN:
                audit_type = AuditEventType.EXECUTION_UNKNOWN
                reason = (
                    outcome.error.message
                    if outcome.error
                    else "Interrupted execution outcome could not be established."
                )
            else:
                audit_type = AuditEventType.EXECUTION_FAILED
                reason = (
                    outcome.error.message
                    if outcome.error
                    else f"Interrupted execution reconciled as {final_status.value}."
                )

            now = datetime.now(timezone.utc)
            with self._database.atomic_transaction() as conn:
                requested_by = (
                    self._database.get_contract_requested_by_in_tx(conn, contract.contract_id)
                    or "system-recovery"
                )
                updated = self._database.update_execution_outcome_in_tx(
                    conn,
                    execution=final_response,
                    updated_at=now,
                    expected_statuses=(
                        ExecutionStatus.PENDING,
                        ExecutionStatus.RUNNING,
                        ExecutionStatus.UNKNOWN,
                    ),
                )
                if not updated:
                    continue
                audit_entry = self._audit_service.build_event(
                    event_type=audit_type,
                    agent_id=contract.agent.agent_id,
                    requested_by=requested_by,
                    contract_id=contract.contract_id,
                    contract_version=contract.version,
                    action_name=contract.action.action,
                    decision=contract.policy_decision,
                    contract_status=contract.status,
                    execution_status=final_status,
                    reason=reason,
                    metadata={
                        "execution_id": str(current_exec.execution_id),
                        "reconciled": True,
                        "reconciled_from": current_exec.status.value,
                        **(
                            {"error_code": outcome.error.code.value}
                            if outcome.error
                            else {}
                        ),
                    },
                    timestamp=now,
                )
                self._audit_service.record_event(audit_entry, conn=conn)
            reconciled.append(final_response)

        return reconciled
