from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from app.db.database import ContractDatabase
from app.main import app
from app.schemas.v1.common import PolicyDecision
from app.schemas.v1.contracts import ContractStatus
from app.services.monitor_authority import (
    MONITOR_ACTION,
    MONITOR_NAMESPACE,
    MONITOR_PRINCIPAL,
    MONITOR_TARGET,
    MONITOR_TTL_SECONDS,
    MonitorAuthorityService,
)


def _monitor_contracts(database: ContractDatabase):
    return database.list_contracts(agent_id=MONITOR_PRINCIPAL)


def test_monitor_contract_is_created_through_normal_policy_and_audited(isolated_test_database):
    database = ContractDatabase(isolated_test_database)
    database.init_db()

    contract_id = MonitorAuthorityService(database).get_monitor_contract_id()
    contract = database.get_contract(contract_id)

    assert contract is not None
    assert contract.status == ContractStatus.ACTIVE
    assert contract.policy_decision == PolicyDecision.ALLOW
    assert contract.action.action == MONITOR_ACTION
    assert contract.action.namespace == MONITOR_NAMESPACE
    assert contract.action.target == MONITOR_TARGET
    assert contract.constraints.requires_approval is False
    assert contract.constraints.expires_in_seconds == MONITOR_TTL_SECONDS
    assert contract.agent.agent_id == MONITOR_PRINCIPAL
    with database._connection() as conn:
        event = conn.execute(
            "SELECT requested_by, metadata_json FROM audit_logs WHERE contract_id = ?",
            (str(contract_id),),
        ).fetchone()
    assert event["requested_by"] == MONITOR_PRINCIPAL
    assert '"principal":"system:monitor"' in event["metadata_json"]


def test_monitor_contract_reused_while_more_than_five_minutes_remain(isolated_test_database):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    service = MonitorAuthorityService(database)

    first = service.get_monitor_contract_id()
    second = service.get_monitor_contract_id()

    assert second == first
    assert len(_monitor_contracts(database)) == 1


def test_monitor_contract_renews_inside_five_minute_window(isolated_test_database):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    service = MonitorAuthorityService(database)
    first = service.get_monitor_contract_id()
    near_expiry = (datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat()
    with database.atomic_transaction() as conn:
        conn.execute(
            "UPDATE contracts SET expires_at = ? WHERE contract_id = ?",
            (near_expiry, str(first)),
        )

    renewed = service.get_monitor_contract_id()

    assert renewed != first
    assert len(_monitor_contracts(database)) == 2


def test_monitor_contract_renews_after_revocation(isolated_test_database):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    service = MonitorAuthorityService(database)
    first = service.get_monitor_contract_id()
    contract = database.get_contract(first)
    with database.atomic_transaction() as conn:
        database.update_contract_status_in_tx(
            conn,
            contract_id=first,
            expected_version=contract.version,
            expected_status=ContractStatus.ACTIVE,
            new_status=ContractStatus.REVOKED,
        )

    renewed = service.get_monitor_contract_id()

    assert renewed != first
    assert database.get_contract(renewed).status == ContractStatus.ACTIVE


def test_twenty_concurrent_monitor_requests_create_one_contract(isolated_test_database):
    database = ContractDatabase(isolated_test_database)
    database.init_db()
    service = MonitorAuthorityService(database)
    with ThreadPoolExecutor(max_workers=20) as executor:
        ids = list(executor.map(lambda _: service.get_monitor_contract_id(), range(20)))

    assert len(set(ids)) == 1
    assert len(_monitor_contracts(database)) == 1


def test_monitor_principal_has_no_public_contract_creation_endpoint():
    public_paths = {getattr(route, "path", "") for route in app.routes}
    assert not any("monitor" in path.lower() for path in public_paths)
