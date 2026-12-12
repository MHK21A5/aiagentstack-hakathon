"""Tests for Step 5 MCP Gateway Integration using the official Python MCP SDK."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import anyio
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from app.db.database import ContractDatabase
from app.mcp.gateway import AgentShieldMCPGateway
from app.mcp.server import create_mcp_server
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import AgentIdentity, PolicyDecision
from app.schemas.v1.contracts import ContractConstraints, ContractCreate, ContractStatus
from app.utils.digest import compute_contract_digest

EXPECTED_TOOLS = {
    "get_pods",
    "list_pods",
    "get_deployments",
    "describe_pod",
    "get_pod_logs",
    "scale_deployment",
    "restart_deployment",
    "evaluate_k8s_action",
}


@pytest.fixture(autouse=True)
def _enable_dev_mcp_for_tool_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTSHIELD_ALLOW_UNAUTHENTICATED_MCP", "true")


def _parse_tool_result(raw_result: object) -> dict:
    # FastMCP 1.30 returns (content_blocks, structured_result).
    blocks = raw_result[0] if isinstance(raw_result, tuple) else raw_result
    assert isinstance(blocks, (list, tuple)) and len(blocks) >= 1
    return json.loads(blocks[0].text)


def test_mcp_server_initialization_and_tool_discovery(
    isolated_test_database: Path,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)
    tools = anyio.run(server.list_tools)
    tool_names = {tool.name for tool in tools}
    assert EXPECTED_TOOLS.issubset(tool_names)


def test_mcp_allow_decision_creates_active_contract_without_execution(
    isolated_test_database: Path,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)
    raw = anyio.run(
        server.call_tool,
        "get_pods",
        {
        "target": "deployment/demo-app",
        "namespace": "demo",
            "agent_id": "agent-reader-01",
            "agent_name": "ReadOnly Agent",
            "requested_by": "sre@agentshield.local",
            "requires_approval": False,
        },
    )
    result = _parse_tool_result(raw)

    assert result["decision"] == "ALLOW"
    assert result["authorized"] is True
    assert result["executed"] is False
    assert result["requires_approval"] is False
    assert result["contract_status"] == "ACTIVE"

    db = ContractDatabase(db_path=isolated_test_database)
    persisted = db.get_contract(UUID(result["contract_id"]))
    assert persisted is not None
    assert persisted.policy_decision == PolicyDecision.ALLOW
    assert persisted.status == ContractStatus.ACTIVE
    assert persisted.digest == result["digest"]


def test_mcp_review_decision_creates_pending_approval_contract_and_valid_digest(
    isolated_test_database: Path,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)
    raw = anyio.run(
        server.call_tool,
        "scale_deployment",
        {
        "target": "deployment/demo-app",
            "replicas": 3,
        "namespace": "demo",
            "agent_id": "agent-remediator-01",
            "agent_name": "Remediation Agent",
            "requested_by": "oncall@agentshield.local",
            "reason": "cpu_spike",
            "requires_approval": True,
        },
    )
    result = _parse_tool_result(raw)

    assert result["decision"] == "REVIEW"
    assert result["authorized"] is False
    assert result["executed"] is False
    assert result["requires_approval"] is True
    assert result["contract_status"] == "PENDING_APPROVAL"

    expected_digest = compute_contract_digest(
        ContractCreate(
            agent=AgentIdentity(
                agent_id="agent-remediator-01",
                agent_name="Remediation Agent",
            ),
            requested_by="oncall@agentshield.local",
            action=ActionRequest(
                action="scale_deployment",
        target="deployment/demo-app",
        namespace="demo",
                parameters={"replicas": 3, "reason": "cpu_spike"},
            ),
            constraints=ContractConstraints(
                requires_approval=True,
                max_executions=1,
                expires_in_seconds=900,
            ),
        ),
        version=1,
    )
    assert result["digest"] == expected_digest


def test_mcp_block_decision_cannot_bypass_policy(
    isolated_test_database: Path,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)
    raw = anyio.run(
        server.call_tool,
        "evaluate_k8s_action",
        {
            "action": "delete_namespace",
        "target": "namespace/demo",
        "namespace": "demo",
            "agent_id": "agent-rogue-01",
            "agent_name": "Rogue Agent",
            "requested_by": "unknown",
            "requires_approval": False,
        },
    )
    result = _parse_tool_result(raw)

    assert result["decision"] == "BLOCK"
    assert result["authorized"] is False
    assert result["executed"] is False
    assert result["contract_status"] == "REVOKED"

    db = ContractDatabase(db_path=isolated_test_database)
    persisted = db.get_contract(UUID(result["contract_id"]))
    assert persisted is not None
    assert persisted.policy_decision == PolicyDecision.BLOCK
    assert persisted.status == ContractStatus.REVOKED


def test_mcp_invalid_parameters_return_safe_error(
    isolated_test_database: Path,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)

    with pytest.raises(ToolError) as exc_info:
        anyio.run(
            server.call_tool,
            "get_pods",
            {
                "target": "pod/api-0",
                "namespace": "Invalid-Namespace",
                "agent_id": "   ",
                "agent_name": "Agent",
                "requested_by": "user",
            },
        )

    assert "Invalid MCP tool parameters" in str(exc_info.value)


def test_mcp_gateway_direct_validation_error_is_safe(
    isolated_test_database: Path,
) -> None:
    gateway = AgentShieldMCPGateway(db_path=isolated_test_database)
    with pytest.raises(ValueError, match="Invalid MCP tool parameters"):
        gateway.evaluate_action(
            action="get_pods",
            target="pod/api-0",
            namespace="default",
            agent_id="agent-1",
            agent_name="Agent",
            requested_by="user",
            expires_in_seconds=999999,
        )


@pytest.mark.parametrize("sensitive_action", ["scale_deployment", "restart_deployment"])
def test_mcp_evaluate_k8s_action_cannot_bypass_mandatory_approval(
    isolated_test_database: Path,
    sensitive_action: str,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)
    raw = anyio.run(
        server.call_tool,
        "evaluate_k8s_action",
        {
            "action": sensitive_action,
            "target": "deployment/demo-app",
            "namespace": "demo",
            "parameters": {"replicas": 2},
            "agent_id": "agent-bypass-test",
            "agent_name": "Bypass Test Agent",
            "requested_by": "sre@agentshield.local",
            "requires_approval": False,
        },
    )
    result = _parse_tool_result(raw)

    assert result["decision"] == (
        "ALLOW" if sensitive_action == "scale_deployment" else "REVIEW"
    )
    assert result["authorized"] is (sensitive_action == "scale_deployment")
    assert result["executed"] is False
    assert result["requires_approval"] is (sensitive_action != "scale_deployment")
    assert result["contract_status"] == (
        "ACTIVE" if sensitive_action == "scale_deployment" else "PENDING_APPROVAL"
    )

    db = ContractDatabase(db_path=isolated_test_database)
    persisted = db.get_contract(UUID(result["contract_id"]))
    assert persisted is not None
    assert persisted.policy_decision == (
        PolicyDecision.ALLOW if sensitive_action == "scale_deployment" else PolicyDecision.REVIEW
    )
    assert persisted.status == (
        ContractStatus.ACTIVE if sensitive_action == "scale_deployment" else ContractStatus.PENDING_APPROVAL
    )


def test_mcp_restart_deployment_enforces_review_without_client_override(
    isolated_test_database: Path,
) -> None:
    server = create_mcp_server(db_path=isolated_test_database)
    raw = anyio.run(
        server.call_tool,
        "restart_deployment",
        {
        "target": "deployment/demo-app",
        "namespace": "demo",
            "agent_id": "agent-remediator-01",
            "agent_name": "Remediation Agent",
            "requested_by": "oncall@agentshield.local",
        },
    )
    result = _parse_tool_result(raw)

    assert result["decision"] == "REVIEW"
    assert result["authorized"] is False
    assert result["executed"] is False
    assert result["contract_status"] == "PENDING_APPROVAL"
