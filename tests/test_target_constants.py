from typing import get_args

from app.core.target import TARGET_DEPLOYMENT as APP_DEPLOYMENT
from app.core.target import TARGET_NAMESPACE as APP_NAMESPACE
from app.core.target import TARGET_REF as APP_REF
from app.schemas.v1.actions import ActionRequest
from app.schemas.v1.common import AgentIdentity
from app.schemas.v1.contracts import ContractConstraints
from app.services.policy import evaluate_policy
from gateway.boundary import (
    GetDeploymentRequest,
    ReadLogsRequest,
    RestartDeploymentRequest,
    ScaleDeploymentRequest,
)
from gateway.target import (
    TARGET_DEPLOYMENT as GATEWAY_DEPLOYMENT,
    TARGET_NAMESPACE as GATEWAY_NAMESPACE,
    TARGET_REF as GATEWAY_REF,
)


def test_backend_gateway_literals_and_policy_share_the_fixed_target() -> None:
    assert (APP_NAMESPACE, APP_DEPLOYMENT, APP_REF) == (
        GATEWAY_NAMESPACE,
        GATEWAY_DEPLOYMENT,
        GATEWAY_REF,
    )
    for model, field, expected in (
        (GetDeploymentRequest, "namespace", APP_NAMESPACE),
        (GetDeploymentRequest, "name", APP_DEPLOYMENT),
        (ReadLogsRequest, "namespace", APP_NAMESPACE),
        (ReadLogsRequest, "deployment", APP_DEPLOYMENT),
        (ScaleDeploymentRequest, "namespace", APP_NAMESPACE),
        (ScaleDeploymentRequest, "name", APP_DEPLOYMENT),
        (RestartDeploymentRequest, "namespace", APP_NAMESPACE),
        (RestartDeploymentRequest, "name", APP_DEPLOYMENT),
    ):
        assert get_args(model.model_fields[field].annotation) == (expected,)

    result = evaluate_policy(
        ActionRequest(
            action="get_deployments",
            target=APP_REF,
            namespace=APP_NAMESPACE,
            parameters={},
        ),
        ContractConstraints(
            requires_approval=False,
            max_executions=1,
            expires_in_seconds=1800,
        ),
    )
    assert result.decision.value == "ALLOW"

    outside = evaluate_policy(
        ActionRequest(
            action="get_deployments",
            target="deployment/other-app",
            namespace=APP_NAMESPACE,
            parameters={},
        ),
        ContractConstraints(
            requires_approval=False,
            max_executions=1,
            expires_in_seconds=1800,
        ),
    )
    assert outside.decision.value == "BLOCK"
