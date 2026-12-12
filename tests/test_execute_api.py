from uuid import UUID

import pytest
from pydantic import ValidationError

from gateway.execute_api import ExecuteRequest


def test_execute_request_accepts_json_uuid_string_and_strict_gateway_arguments():
    request = ExecuteRequest.model_validate({
        "contract_id": "239000fd-e681-4d1f-aebf-09c58a9400c0",
        "tool": "scale_deployment",
        "arguments": {"namespace": "demo", "name": "demo-app", "replicas": 2},
    })
    assert request.contract_id == UUID("239000fd-e681-4d1f-aebf-09c58a9400c0")


def test_execute_request_rejects_extra_envelope_fields():
    with pytest.raises(ValidationError):
        ExecuteRequest.model_validate({
            "contract_id": "239000fd-e681-4d1f-aebf-09c58a9400c0",
            "tool": "scale_deployment",
            "arguments": {"namespace": "demo", "name": "demo-app", "replicas": 2},
            "secret": "not-allowed",
        })
