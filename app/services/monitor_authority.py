"""Internal, read-only contract lifecycle for the Control status monitor."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import Lock
from uuid import UUID

from app.db.database import ContractDatabase
from app.core.target import TARGET_NAMESPACE, TARGET_REF
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.common import AgentIdentity, PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractCreate, ContractStatus
from app.services.contract_service import ContractService

MONITOR_PRINCIPAL = "system:monitor"
MONITOR_ACTION = "get_deployments"
MONITOR_TARGET = TARGET_REF
MONITOR_NAMESPACE = TARGET_NAMESPACE
MONITOR_TTL_SECONDS = 1800
MONITOR_RENEW_BEFORE = timedelta(minutes=5)

# One lock per application process; contract creation is short and SQLite is shared.
_monitor_lock = Lock()


class MonitorAuthorityService:
    """Reuse or create the single narrowly scoped monitor contract."""

    def __init__(self, database: ContractDatabase) -> None:
        self.database = database
        self.contracts = ContractService(database)

    def get_monitor_contract_id(self) -> UUID:
        with _monitor_lock:
            now = datetime.now(timezone.utc)
            for contract in self.database.list_contracts(
                agent_id=MONITOR_PRINCIPAL
            ):
                if (
                    contract.status == ContractStatus.ACTIVE
                    and contract.policy_decision == PolicyDecision.ALLOW
                    and contract.action.action == MONITOR_ACTION
                    and contract.action.namespace == MONITOR_NAMESPACE
                    and contract.action.target == MONITOR_TARGET
                    and not contract.constraints.requires_approval
                    and contract.constraints.expires_in_seconds == MONITOR_TTL_SECONDS
                    and contract.expires_at - now > MONITOR_RENEW_BEFORE
                ):
                    return contract.contract_id

            contract = self.contracts.create_contract(
                ContractCreate(
                    agent=AgentIdentity(
                        agent_id=MONITOR_PRINCIPAL,
                        agent_name="AgentShield Cluster Monitor",
                    ),
                    requested_by=MONITOR_PRINCIPAL,
                    action=ActionRequest(
                        action=MONITOR_ACTION,
                        target=MONITOR_TARGET,
                        namespace=MONITOR_NAMESPACE,
                        parameters={},
                    ),
                    constraints=ContractConstraints(
                        requires_approval=False,
                        max_executions=1,
                        expires_in_seconds=MONITOR_TTL_SECONDS,
                    ),
                ),
                audit_event_type=AuditEventType.CONTRACT_CREATED,
                audit_metadata={
                    "source": "system_monitor",
                    "principal": MONITOR_PRINCIPAL,
                    "purpose": "read_only_cluster_status",
                },
            )
            # The policy engine must decide ALLOW. Never manufacture monitor authority.
            if (
                contract.status != ContractStatus.ACTIVE
                or contract.policy_decision != PolicyDecision.ALLOW
            ):
                raise RuntimeError("Monitor contract was not allowed by policy")
            return contract.contract_id
