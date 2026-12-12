from pathlib import Path
from uuid import uuid4
from unittest.mock import Mock

import httpx
import pytest

from app.execution.base import ExecutionTimeoutError
from app.execution.gateway_client import GatewayExecutionAdapter
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.contracts import ContractResponse
from app.schemas.v1.executions import ExecutionStatus


def _contract():
    path = Path(__file__).parent.parent / "fixtures" / "contract_response.json"
    return ContractResponse.model_validate_json(path.read_text(encoding="utf-8"))


def test_gateway_adapter_reports_real_rollout_not_simulated(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {
        "status": "complete", "reason_code": "DISPATCHED",
        "rollout": {"desired": 2, "ready": 2, "available": 2,
                    "updated": 2, "rollout_complete": True},
    }
    post = Mock(return_value=response)
    monkeypatch.setattr("app.execution.gateway_client.httpx.post", post)
    adapter = GatewayExecutionAdapter("http://gateway:9001", "private")
    result = adapter.execute(_contract(), execution_id=uuid4())
    assert result.status == ExecutionStatus.SUCCEEDED
    assert result.result["sandbox_mode"] == "gateway"
    assert result.result["simulated"] is False
    assert result.result["ready"] == 2
    assert result.result["reason_code"] == "DISPATCHED"
    assert post.call_args.kwargs["timeout"] == 90.0
    assert "private" not in repr(adapter)


def test_gateway_adapter_timeout_is_unknown(monkeypatch):
    monkeypatch.setattr(
        "app.execution.gateway_client.httpx.post",
        Mock(side_effect=httpx.TimeoutException("hidden detail")),
    )
    adapter = GatewayExecutionAdapter("http://gateway:9001", "private")
    with pytest.raises(ExecutionTimeoutError) as caught:
        adapter.execute(_contract(), execution_id=uuid4())
    assert "hidden detail" not in str(caught.value)


@pytest.mark.parametrize("gateway_status", ["progressing", "timeout"])
def test_incomplete_gateway_rollout_is_unknown_with_reason_and_counts(
    monkeypatch, gateway_status
):
    response = Mock(status_code=200)
    response.json.return_value = {
        "status": gateway_status,
        "reason_code": "DISPATCHED",
        "rollout": {
            "desired": 3,
            "ready": 2,
            "available": 2,
            "updated": 3,
            "rollout_complete": False,
        },
    }
    post = Mock(return_value=response)
    monkeypatch.setattr("app.execution.gateway_client.httpx.post", post)
    result = GatewayExecutionAdapter("http://gateway:9001", "private").execute(
        _contract(), execution_id=uuid4()
    )
    assert result.status == ExecutionStatus.UNKNOWN
    assert result.result["reason_code"] == "DISPATCHED"
    assert result.result["ready"] == 2
    assert result.result["desired"] == 3
    assert result.result["updated"] == 3
    assert result.result["rollout_complete"] is False


def test_gateway_block_preserves_safe_reason_code(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {"status": "blocked", "reason_code": "CONTRACT_EXPIRED"}
    monkeypatch.setattr("app.execution.gateway_client.httpx.post", Mock(return_value=response))
    result = GatewayExecutionAdapter("http://gateway:9001", "private").execute(
        _contract(), execution_id=uuid4()
    )
    assert result.status == ExecutionStatus.BLOCKED
    assert result.result["reason_code"] == "CONTRACT_EXPIRED"
    assert result.error.details == {"reason_code": "CONTRACT_EXPIRED"}


def test_gateway_unknown_outcome_keeps_reason_code(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {
        "status": "outcome_unknown",
        "reason_code": "OUTCOME_UNKNOWN",
        "rollout": {"desired": 2, "ready": 1, "available": 1, "rollout_complete": False},
    }
    monkeypatch.setattr("app.execution.gateway_client.httpx.post", Mock(return_value=response))
    result = GatewayExecutionAdapter("http://gateway:9001", "private").execute(
        _contract(), execution_id=uuid4()
    )
    assert result.status == ExecutionStatus.UNKNOWN
    assert result.result["reason_code"] == "OUTCOME_UNKNOWN"
    assert result.result["ready"] == 1


def test_gateway_adapter_maps_contract_log_action_to_read_logs(monkeypatch):
    response = Mock(status_code=200)
    response.json.return_value = {
        "decision": "ALLOW",
        "reason_code": "AUTHORITY_CLAIMED",
        "namespace": "demo",
        "deployment": "demo-app",
        "pod_name": "demo-app-abc",
        "tail_lines": 100,
        "log_lines_untrusted_data": ["safe log"],
        "truncated": False,
    }
    post = Mock(return_value=response)
    monkeypatch.setattr("app.execution.gateway_client.httpx.post", post)
    contract = _contract().model_copy(update={
        "action": ActionRequest(
            action="get_pod_logs",
            target="deployment/demo-app",
            namespace="demo",
            parameters={"tail_lines": 100},
        )
    })
    result = GatewayExecutionAdapter("http://gateway:9001", "private").execute(
        contract, execution_id=uuid4()
    )
    assert result.status == ExecutionStatus.SUCCEEDED
    assert result.result["sandbox_mode"] == "gateway"
    assert result.result["simulated"] is False
    assert post.call_args.kwargs["json"]["tool"] == "read_logs"
    assert post.call_args.kwargs["json"]["arguments"] == {
        "namespace": "demo", "deployment": "demo-app", "tail_lines": 100
    }
