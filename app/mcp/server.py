"""Official Python MCP SDK server exposing policy-gated AgentShield tools."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.mcp.gateway import AgentShieldMCPGateway


def create_mcp_server(db_path: str | Path | None = None) -> FastMCP:
    """Create and configure the AgentShield FastMCP server instance."""
    gateway = AgentShieldMCPGateway(db_path=db_path)
    mcp = FastMCP("AgentShield MCP Gateway")

    def _submit(
        action: str,
        target: str,
        namespace: str,
        agent_id: str,
        agent_name: str,
        requested_by: str,
        parameters: dict[str, Any] | None,
        requires_approval: bool,
        max_executions: int,
        expires_in_seconds: int,
    ) -> dict[str, Any]:
        return gateway.evaluate_action(
            action=action,
            target=target,
            namespace=namespace,
            agent_id=agent_id,
            agent_name=agent_name,
            requested_by=requested_by,
            parameters=parameters,
            requires_approval=requires_approval,
            max_executions=max_executions,
            expires_in_seconds=expires_in_seconds,
        )

    @mcp.tool()
    def get_pods(
        target: str,
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = False,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to inspect pods in a Kubernetes namespace."""
        return _submit(
            "get_pods",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            requires_approval,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def list_pods(
        target: str = "pods",
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = False,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to list pods in a Kubernetes namespace."""
        return _submit(
            "list_pods",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            requires_approval,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def get_deployments(
        target: str = "deployments",
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = False,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to inspect deployments in a namespace."""
        return _submit(
            "get_deployments",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            requires_approval,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def describe_pod(
        target: str,
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = False,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to describe a pod."""
        return _submit(
            "describe_pod",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            requires_approval,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def get_pod_logs(
        target: str,
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = False,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to read pod logs."""
        return _submit(
            "get_pod_logs",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            requires_approval,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def scale_deployment(
        target: str,
        replicas: int,
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        reason: str | None = None,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to scale a Kubernetes deployment."""
        params: dict[str, Any] = {"replicas": replicas}
        if reason is not None:
            params["reason"] = reason
        return _submit(
            "scale_deployment",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            params,
            True,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def restart_deployment(
        target: str,
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Request policy authorization to restart a Kubernetes deployment."""
        return _submit(
            "restart_deployment",
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            True,
            max_executions,
            expires_in_seconds,
        )

    @mcp.tool()
    def evaluate_k8s_action(
        action: str,
        target: str,
        namespace: str = "default",
        agent_id: str = "mcp-agent",
        agent_name: str = "MCP Client Agent",
        requested_by: str = "mcp-client",
        parameters: dict[str, Any] | None = None,
        requires_approval: bool = True,
        max_executions: int = 1,
        expires_in_seconds: int = 900,
    ) -> dict[str, Any]:
        """Evaluate any Kubernetes action through AgentShield's deterministic policy."""
        return _submit(
            action,
            target,
            namespace,
            agent_id,
            agent_name,
            requested_by,
            parameters,
            requires_approval,
            max_executions,
            expires_in_seconds,
        )

    return mcp


def main() -> None:
    """Run the AgentShield MCP server using the configured transport."""
    transport = os.environ.get("AGENTSHIELD_MCP_TRANSPORT", "stdio").strip().lower()
    allowed_transports = {"stdio", "sse", "streamable-http"}
    if transport not in allowed_transports:
        raise ValueError(f"Unsupported MCP transport: '{transport}'.")
    is_production = os.environ.get("AGENTSHIELD_ENV", "development").strip().lower() == "production"
    if is_production and transport != "stdio":
        raise RuntimeError(
            "Unauthenticated network MCP transports are disabled when AGENTSHIELD_ENV=production."
        )
    server = create_mcp_server()
    server.run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
