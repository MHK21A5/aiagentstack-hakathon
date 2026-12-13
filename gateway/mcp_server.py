import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Callable
from uuid import UUID, uuid4

from mcp.server.fastmcp import FastMCP
from pydantic import WithJsonSchema
from mcp.server.transport_security import TransportSecuritySettings

from gateway.boundary import (
    POLICY_VERSION,
    Action,
    AuthorityProvider,
    Blocked,
    Gateway,
    GetDeploymentResult,
    KubernetesReader,
    ReadLogsResult,
)
from gateway.authority_http import HttpAuthorityProvider
from gateway.target import TARGET_DEPLOYMENT, TARGET_NAMESPACE
from gateway.k8s_reads import KubernetesReadAdapter

DEV_AUTHORITY_ENV = "AGENTSHIELD_DEV_AUTHORITY"
BACKEND_URL_ENV = "AGENTSHIELD_BACKEND_URL"
CONTRACT_ID_ENV = "AGENTSHIELD_CONTRACT_ID"
SHARED_SECRET_ENV = "GATEWAY_SHARED_SECRET"
ActionIdFactory = Callable[[], str]


class AuthorityProviderRequired(RuntimeError):
    pass


class _DevelopmentAuthorityProvider:
    def __init__(self) -> None:
        self._claimed_action_ids: set[str] = set()

    def current(self) -> object:
        now = datetime.now(timezone.utc)
        return {
            "contract_id": "dev-only",
            "version": 1,
            "run_id": "dev-only",
            "policy_version": POLICY_VERSION,
            "status": "active",
            "confirmed": True,
            "issued_at": now - timedelta(minutes=1),
            "expires_at": now + timedelta(minutes=5),
            "namespace": TARGET_NAMESPACE,
            "deployment": TARGET_DEPLOYMENT,
            "allowed_tools": ("get_deployment", "read_logs"),
        }

    def claim(self, action: Action) -> bool:
        if action.action_id in self._claimed_action_ids:
            return False
        self._claimed_action_ids.add(action.action_id)
        return True


def _resolve_authority(
    authority_provider: AuthorityProvider | None,
    action_id_factory: ActionIdFactory | None,
) -> tuple[AuthorityProvider, ActionIdFactory]:
    dev_authority_enabled = os.environ.get(DEV_AUTHORITY_ENV) == "1"
    backend_url = os.environ.get(BACKEND_URL_ENV, "").strip()
    if backend_url:
        secret = os.environ.get(SHARED_SECRET_ENV, "")
        contract_id = os.environ.get(CONTRACT_ID_ENV, "")
        if not secret.strip() or not contract_id.strip():
            raise AuthorityProviderRequired("Backend authority configuration is incomplete")
        try:
            configured_contract_id = str(UUID(contract_id))
        except ValueError:
            raise AuthorityProviderRequired("Backend authority configuration is invalid") from None
        authority_provider = HttpAuthorityProvider(backend_url, secret, configured_contract_id)
        action_id_factory = action_id_factory or (lambda: f"gateway-{uuid4()}")
        return authority_provider, action_id_factory

    if authority_provider is None:
        if not dev_authority_enabled:
            raise AuthorityProviderRequired(
                f"An authority provider is required; set {DEV_AUTHORITY_ENV}=1 "
                "only for explicit development mode"
            )
        authority_provider = _DevelopmentAuthorityProvider()

    if action_id_factory is None:
        if not dev_authority_enabled:
            raise AuthorityProviderRequired(
                "A trusted action ID factory is required outside development mode"
            )
        action_id_factory = lambda: f"dev-{uuid4()}"

    return authority_provider, action_id_factory


def _build_mcp_server(
    adapter: KubernetesReader,
    authority_provider: AuthorityProvider,
    action_id_factory: ActionIdFactory,
) -> FastMCP:
    server = FastMCP(
        "agentshield-gateway",
        host="127.0.0.1",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "127.0.0.1:*",
                "localhost:*",
                "[::1]:*",
                "gateway:9000",
            ],
            allowed_origins=[
                "http://127.0.0.1:*",
                "http://localhost:*",
                "http://[::1]:*",
                "http://gateway:9000",
            ],
        ),
    )
    gateway = Gateway(
        authority_provider,
        adapter,
        action_id_factory=action_id_factory,
    )

    @server.tool(structured_output=True)
    def get_deployment(namespace: str, name: str) -> GetDeploymentResult:
        arguments = {"namespace": namespace, "name": name}
        try:
            return gateway.execute(
                None,
                "get_deployment",
                arguments,
            )
        except Blocked as exc:
            return GetDeploymentResult(
                decision="BLOCK",
                reason_code=exc.reason_code,
            )

    @server.tool(structured_output=True)
    def read_logs(
        namespace: str,
        deployment: str,
        tail_lines: Annotated[object, WithJsonSchema({"type": "integer"})] = 100,
    ) -> ReadLogsResult:
        arguments = {
            "namespace": namespace,
            "deployment": deployment,
            "tail_lines": tail_lines,
        }
        try:
            return gateway.execute(
                None,
                "read_logs",
                arguments,
            )
        except Blocked as exc:
            return ReadLogsResult(
                decision="BLOCK",
                reason_code=exc.reason_code,
            )

    for tool_name in ("get_deployment", "read_logs"):
        registered_tool = server._tool_manager.get_tool(tool_name)
        if registered_tool is None:
            raise RuntimeError(f"FastMCP did not register {tool_name}")
        argument_model = registered_tool.fn_metadata.arg_model
        # FastMCP 1.x otherwise ignores unknown keys in its generated argument models.
        argument_model.model_config["extra"] = "forbid"
        argument_model.model_rebuild(force=True)
        registered_tool.parameters = argument_model.model_json_schema(by_alias=True)

    return server


def create_mcp_server(
    adapter: KubernetesReader,
    authority_provider: AuthorityProvider | None = None,
    action_id_factory: ActionIdFactory | None = None,
) -> FastMCP:
    provider, id_factory = _resolve_authority(authority_provider, action_id_factory)
    return _build_mcp_server(adapter, provider, id_factory)


def main(
    authority_provider: AuthorityProvider | None = None,
    action_id_factory: ActionIdFactory | None = None,
) -> None:
    provider, id_factory = _resolve_authority(authority_provider, action_id_factory)
    adapter = KubernetesReadAdapter.from_env()
    _build_mcp_server(adapter, provider, id_factory).run(
        transport="streamable-http"
    )


if __name__ == "__main__":
    main()
