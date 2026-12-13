"""Transactional proposer registry operations and audit events."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.db.database import ContractDatabase
from app.schemas.v1.audit import AuditEventType
from app.schemas.v1.auth import UserResponse
from app.services.audit_service import AuditService
from app.services.proposers.config import ProviderConfig


MAX_ENABLED_PROPOSERS = 6


class RegistryError(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(code)


def _provider_map(providers: tuple[ProviderConfig, ...]) -> dict[str, ProviderConfig]:
    return {provider.id: provider for provider in providers}


def provider_catalog(providers: tuple[ProviderConfig, ...]) -> list[dict[str, object]]:
    return [
        {
            "id": provider.id,
            "kind": provider.kind,
            "model": provider.model,
            "key_configured": provider.key_configured,
        }
        for provider in providers
    ]


def proposer_response(
    proposer: dict[str, object], providers: tuple[ProviderConfig, ...]
) -> dict[str, object]:
    provider = _provider_map(providers).get(str(proposer["provider_id"]))
    return {
        **proposer,
        "provider_kind": provider.kind if provider else None,
        "model": provider.model if provider else None,
    }


class ProposerRegistry:
    def __init__(self, database: ContractDatabase) -> None:
        self.database = database
        self.audit = AuditService(database)

    def register(
        self,
        *,
        name: str,
        provider_id: str,
        actor: UserResponse,
        providers: tuple[ProviderConfig, ...],
        now: datetime | None = None,
    ) -> dict[str, object]:
        if provider_id not in _provider_map(providers):
            raise RegistryError(422, "PROVIDER_NOT_CONFIGURED")
        created_at = now or datetime.now(timezone.utc)
        agent_id = uuid4()
        with self.database.atomic_transaction() as conn:
            if self.database.count_enabled_proposers_in_tx(conn) >= MAX_ENABLED_PROPOSERS:
                raise RegistryError(409, "PROPOSER_LIMIT_REACHED")
            proposer = self.database.insert_proposer_in_tx(
                conn,
                agent_id=agent_id,
                name=name,
                provider_id=provider_id,
                created_by=actor.username,
                created_at=created_at,
            )
            event = self.audit.build_event(
                event_type=AuditEventType.PROPOSER_CREATED,
                agent_id=actor.agent_id or actor.username,
                requested_by=actor.username,
                contract_id=None,
                contract_version=None,
                action_name="proposer.register",
                decision=None,
                contract_status=None,
                reason="Configured advisory proposer registered.",
                metadata={"agent_id": str(agent_id), "provider_id": provider_id},
                timestamp=created_at,
            )
            self.audit.record_event(event, conn=conn)
        return proposer_response(proposer, providers)

    def set_enabled(
        self,
        *,
        agent_id: UUID,
        enabled: bool,
        actor: UserResponse,
        providers: tuple[ProviderConfig, ...],
        now: datetime | None = None,
    ) -> dict[str, object]:
        changed_at = now or datetime.now(timezone.utc)
        with self.database.atomic_transaction() as conn:
            row = conn.execute(
                """
                SELECT agent_id, name, provider_id, enabled, created_by, created_at
                FROM proposer_agents WHERE agent_id = ?
                """,
                (str(agent_id),),
            ).fetchone()
            if row is None:
                raise RegistryError(404, "PROPOSER_NOT_FOUND")
            current = bool(row["enabled"])
            if enabled and not current and self.database.count_enabled_proposers_in_tx(conn) >= MAX_ENABLED_PROPOSERS:
                raise RegistryError(409, "PROPOSER_LIMIT_REACHED")
            if current != enabled:
                self.database.update_proposer_enabled_in_tx(
                    conn, agent_id=agent_id, enabled=enabled
                )
                event_type = (
                    AuditEventType.PROPOSER_ENABLED
                    if enabled
                    else AuditEventType.PROPOSER_DISABLED
                )
                event = self.audit.build_event(
                    event_type=event_type,
                    agent_id=actor.agent_id or actor.username,
                    requested_by=actor.username,
                    contract_id=None,
                    contract_version=None,
                    action_name="proposer.enable" if enabled else "proposer.disable",
                    decision=None,
                    contract_status=None,
                    reason="Advisory proposer enablement changed.",
                    metadata={"agent_id": str(agent_id), "enabled": enabled},
                    timestamp=changed_at,
                )
                self.audit.record_event(event, conn=conn)
            proposer = {
                "agent_id": str(row["agent_id"]),
                "name": str(row["name"]),
                "provider_id": str(row["provider_id"]),
                "enabled": enabled,
                "created_by": str(row["created_by"]),
                "created_at": str(row["created_at"]),
            }
        return proposer_response(proposer, providers)
