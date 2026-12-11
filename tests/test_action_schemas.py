"""Schema validation tests for ActionRequest and action fixture."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.actions import ActionRequest
from app.schemas.v1.actions import ActionRequest as ActionRequestV1

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def test_action_request_fixture_is_valid() -> None:
    payload = json.loads((FIXTURES_DIR / "action_request.json").read_text(encoding="utf-8"))
    model = ActionRequest.model_validate(payload)
    assert model.action == "scale_deployment"
    assert model.target == "deployment/checkout-api"
    assert model.namespace == "prod-checkout"
    assert model.parameters["replicas"] == 3
    assert ActionRequest is ActionRequestV1


def test_action_request_accepts_empty_parameters_dict() -> None:
    model = ActionRequest(
        action="get_pods",
        target="pod/api-0",
        namespace="default",
        parameters={},
    )
    assert model.parameters == {}


@pytest.mark.parametrize(
    "missing_field",
    ["action", "target", "namespace", "parameters"],
)
def test_action_request_rejects_missing_required_fields(missing_field: str) -> None:
    payload = {
        "action": "get_pods",
        "target": "deployment/api",
        "namespace": "default",
        "parameters": {},
    }
    del payload[missing_field]

    with pytest.raises(ValidationError):
        ActionRequest.model_validate(payload)


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("action", ""),
        ("action", "   "),
        ("action", "1bad_action"),
        ("action", "scale deployment"),
        ("target", ""),
        ("target", "   "),
        ("target", "deployment api"),
        ("namespace", ""),
        ("namespace", "   "),
        ("namespace", "Prod-Checkout"),
        ("namespace", "-invalid"),
        ("namespace", "invalid-"),
        ("namespace", "a" * 64),
    ],
)
def test_action_request_rejects_empty_or_invalid_identifiers(
    field_name: str,
    bad_value: str,
) -> None:
    payload = {
        "action": "get_pods",
        "target": "deployment/api",
        "namespace": "default",
        "parameters": {},
    }
    payload[field_name] = bad_value

    with pytest.raises(ValidationError):
        ActionRequest.model_validate(payload)


def test_action_request_rejects_empty_parameter_key() -> None:
    with pytest.raises(ValidationError):
        ActionRequest(
            action="get_pods",
            target="deployment/api",
            namespace="default",
            parameters={"   ": "value"},
        )


def test_action_request_rejects_unexpected_fields() -> None:
    with pytest.raises(ValidationError):
        ActionRequest.model_validate(
            {
                "action": "get_pods",
                "target": "deployment/api",
                "namespace": "default",
                "parameters": {},
                "unexpected": "nope",
            }
        )
