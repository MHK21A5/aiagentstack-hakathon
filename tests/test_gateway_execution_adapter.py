from pathlib import Path
from uuid import uuid4
from unittest.mock import Mock

import httpx
import pytest

from app.execution.base import ExecutionTimeoutError
from app.execution.gateway_client import GatewayExecutionAdapter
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
