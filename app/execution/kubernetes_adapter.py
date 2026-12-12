"""Kubernetes sandbox execution adapter for AgentShield.

Uses the official Kubernetes Python client exclusively (no subprocess or shell
execution) and enforces strict server-side target/parameter validation,
actual Deployment scale/restart operations, restricted sandbox Jobs with
explicit post-completion cleanup, and safe read-only workload inspection.
"""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from kubernetes import client, config
from kubernetes.client.rest import ApiException
from urllib3.exceptions import HTTPError as Urllib3HTTPError

from app.execution.base import (
    ExecutionAdapterResult,
    ExecutionTimeoutError,
    SandboxUnavailableError,
)
from app.schemas.v1.contracts import ContractResponse
from app.schemas.v1.errors import ErrorCode, ErrorDetail
from app.schemas.v1.executions import ExecutionStatus
from app.services.audit_service import redact_sensitive_data
from app.services.policy import DEFAULT_ALLOWED_ACTIONS

logger = logging.getLogger("agentshield.kubernetes")

DEFAULT_K8S_NAMESPACE = "demo"
DEFAULT_ALLOWED_DEPLOYMENTS: frozenset[str] = frozenset({"demo-app"})
DEFAULT_SANDBOX_IMAGE = "busybox:1.36.1"
DEFAULT_MAX_TIMEOUT_SECONDS = 300
_FORBIDDEN_PARAM_KEYS = frozenset(
    {
        "image",
        "command",
        "args",
        "manifest",
        "manifests",
        "yaml",
        "host_path",
        "hostpath",
        "docker_socket",
        "privileged",
        "security_context",
        "service_account",
        "api_path",
    }
)


@dataclass(frozen=True)
class WorkloadMapping:
    """Server-side mapping from an approved action to a sandbox command."""

    action: str
    command: tuple[str, ...]
    read_only: bool


_ACTION_WORKLOAD_MAP: dict[str, WorkloadMapping] = {
    "get_pods": WorkloadMapping(
        action="get_pods",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:get_pods"),
        read_only=True,
    ),
    "list_pods": WorkloadMapping(
        action="list_pods",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:list_pods"),
        read_only=True,
    ),
    "get_deployments": WorkloadMapping(
        action="get_deployments",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:get_deployments"),
        read_only=True,
    ),
    "describe_pod": WorkloadMapping(
        action="describe_pod",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:describe_pod"),
        read_only=True,
    ),
    "get_pod_logs": WorkloadMapping(
        action="get_pod_logs",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:get_pod_logs"),
        read_only=True,
    ),
    "scale_deployment": WorkloadMapping(
        action="scale_deployment",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:scale_deployment"),
        read_only=False,
    ),
    "restart_deployment": WorkloadMapping(
        action="restart_deployment",
        command=("/bin/sh", "-c", "echo agentshield-sandbox:restart_deployment"),
        read_only=False,
    ),
}


def generated_job_name(execution_id: UUID) -> str:
    """Return the deterministic DNS-1123 Job name for an execution UUID."""
    return f"agentshield-{str(execution_id).replace('-', '')[:12]}"


class KubernetesSandboxAdapter:
    """Controlled Kubernetes execution adapter backed by Minikube/Kubernetes API."""

    def __init__(
        self,
        *,
        core_api: Any,
        apps_api: Any,
        batch_api: Any,
        namespace: str = DEFAULT_K8S_NAMESPACE,
        allowed_namespaces: Iterable[str] | None = None,
        allowed_deployments: Iterable[str] | None = None,
        sandbox_image: str = DEFAULT_SANDBOX_IMAGE,
        poll_interval_seconds: float = 0.5,
        clock: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self._core_api = core_api
        self._apps_api = apps_api
        self._batch_api = batch_api
        self._namespace = namespace
        self._allowed_namespaces = (
            frozenset(allowed_namespaces)
            if allowed_namespaces is not None
            else frozenset({namespace})
        )
        self._allowed_deployments = (
            frozenset(allowed_deployments)
            if allowed_deployments is not None
            else DEFAULT_ALLOWED_DEPLOYMENTS
        )
        self._sandbox_image = sandbox_image
        self._poll_interval_seconds = poll_interval_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic

    @property
    def namespace(self) -> str:
        """Return the configured Kubernetes sandbox namespace."""
        return self._namespace

    @property
    def allowed_namespaces(self) -> frozenset[str]:
        """Return the immutable allowlist of permitted Kubernetes namespaces."""
        return self._allowed_namespaces

    @property
    def allowed_deployments(self) -> frozenset[str]:
        """Return the immutable allowlist of permitted Deployment names."""
        return self._allowed_deployments

    @classmethod
    def from_env(cls, *, verify: bool = True) -> KubernetesSandboxAdapter:
        """Instantiate KubernetesSandboxAdapter from environment and kubeconfig."""
        namespace = (
            os.environ.get("AGENTSHIELD_K8S_NAMESPACE", DEFAULT_K8S_NAMESPACE).strip()
            or DEFAULT_K8S_NAMESPACE
        )
        raw_allowed = os.environ.get("AGENTSHIELD_K8S_ALLOWED_NAMESPACES", "").strip()
        allowed_namespaces = (
            {ns.strip() for ns in raw_allowed.split(",") if ns.strip()}
            if raw_allowed
            else {namespace}
        )
        raw_deployments = os.environ.get("AGENTSHIELD_K8S_ALLOWED_DEPLOYMENTS", "").strip()
        allowed_deployments = (
            {d.strip() for d in raw_deployments.split(",") if d.strip()}
            if raw_deployments
            else set(DEFAULT_ALLOWED_DEPLOYMENTS)
        )
        sandbox_image = (
            os.environ.get("AGENTSHIELD_K8S_SANDBOX_IMAGE", DEFAULT_SANDBOX_IMAGE).strip()
            or DEFAULT_SANDBOX_IMAGE
        )
        kubeconfig_raw = os.environ.get("AGENTSHIELD_KUBECONFIG", "").strip()
        context = os.environ.get("AGENTSHIELD_KUBE_CONTEXT", "").strip() or None

        try:
            if kubeconfig_raw:
                kubeconfig_path = Path(kubeconfig_raw).expanduser()
                if not kubeconfig_path.is_file():
                    raise SandboxUnavailableError(
                        "Configured Kubernetes kubeconfig file was not found."
                    )
                config.load_kube_config(
                    config_file=str(kubeconfig_path),
                    context=context,
                    persist_config=False,
                )
            else:
                config.load_kube_config(context=context, persist_config=False)
        except SandboxUnavailableError:
            raise
        except Exception as exc:
            raise SandboxUnavailableError(
                "Unable to load Kubernetes kubeconfig for sandbox execution."
            ) from exc

        api_client = client.ApiClient()
        adapter = cls(
            core_api=client.CoreV1Api(api_client),
            apps_api=client.AppsV1Api(api_client),
            batch_api=client.BatchV1Api(api_client),
            namespace=namespace,
            allowed_namespaces=allowed_namespaces,
            allowed_deployments=allowed_deployments,
            sandbox_image=sandbox_image,
        )
        if verify:
            adapter.verify_connectivity()
        return adapter

    def verify_connectivity(
        self,
        *,
        timeout_seconds: int = 5,
        namespace: str | None = None,
    ) -> None:
        """Verify Kubernetes API reachability and fail closed if unavailable."""
        target_namespace = namespace or self._namespace
        try:
            self._core_api.list_namespaced_pod(
                namespace=target_namespace,
                limit=1,
                _request_timeout=timeout_seconds,
            )
        except ApiException as exc:
            if exc.status in {401, 403}:
                raise SandboxUnavailableError(
                    "Kubernetes API rejected sandbox credentials or RBAC permissions."
                ) from None
            raise SandboxUnavailableError(
                f"Kubernetes API connectivity check failed (HTTP {exc.status})."
            ) from None
        except (Urllib3HTTPError, OSError, ValueError) as exc:
            raise SandboxUnavailableError(
                "Kubernetes cluster is unreachable for sandbox execution."
            ) from exc

    def build_restricted_job(
        self,
        *,
        contract: ContractResponse,
        execution_id: UUID,
        timeout_seconds: float = 30.0,
    ) -> client.V1Job:
        """Build a restricted, non-root Kubernetes Job from a server-side mapping."""
        action_name = contract.action.action
        mapping = _ACTION_WORKLOAD_MAP.get(action_name)
        if mapping is None:
            raise ValueError(f"Unsupported sandbox workload action: {action_name}")

        job_name = generated_job_name(execution_id)
        deadline = int(max(1, min(timeout_seconds, DEFAULT_MAX_TIMEOUT_SECONDS)))

        container_security_context = client.V1SecurityContext(
            run_as_non_root=True,
            run_as_user=10001,
            run_as_group=10001,
            allow_privilege_escalation=False,
            read_only_root_filesystem=True,
            capabilities=client.V1Capabilities(drop=["ALL"]),
            seccomp_profile=client.V1SeccompProfile(type="RuntimeDefault"),
        )
        pod_security_context = client.V1PodSecurityContext(
            run_as_non_root=True,
            run_as_user=10001,
            run_as_group=10001,
            fs_group=10001,
            seccomp_profile=client.V1SeccompProfile(type="RuntimeDefault"),
        )
        resources = client.V1ResourceRequirements(
            requests={"cpu": "50m", "memory": "64Mi"},
            limits={"cpu": "250m", "memory": "128Mi"},
        )

        container = client.V1Container(
            name="sandbox-worker",
            image=self._sandbox_image,
            image_pull_policy="IfNotPresent",
            command=list(mapping.command),
            security_context=container_security_context,
            resources=resources,
            env=[
                client.V1EnvVar(name="AGENTSHIELD_ACTION", value=action_name),
                client.V1EnvVar(name="AGENTSHIELD_EXECUTION_ID", value=str(execution_id)),
                client.V1EnvVar(name="AGENTSHIELD_CONTRACT_ID", value=str(contract.contract_id)),
            ],
        )

        pod_spec = client.V1PodSpec(
            restart_policy="Never",
            automount_service_account_token=False,
            host_network=False,
            host_pid=False,
            host_ipc=False,
            security_context=pod_security_context,
            containers=[container],
            volumes=[],
        )

        template = client.V1PodTemplateSpec(
            metadata=client.V1ObjectMeta(
                labels={
                    "app.kubernetes.io/managed-by": "agentshield",
                    "agentshield.io/execution-id": str(execution_id),
                }
            ),
            spec=pod_spec,
        )

        job_spec = client.V1JobSpec(
            template=template,
            backoff_limit=0,
            active_deadline_seconds=deadline,
            ttl_seconds_after_finished=300,
        )

        return client.V1Job(
            api_version="batch/v1",
            kind="Job",
            metadata=client.V1ObjectMeta(
                name=job_name,
                namespace=contract.action.namespace,
                labels={
                    "app.kubernetes.io/managed-by": "agentshield",
                    "agentshield.io/contract-id": str(contract.contract_id),
                    "agentshield.io/execution-id": str(execution_id),
                },
            ),
            spec=job_spec,
        )

    def execute(
        self,
        contract: ContractResponse,
        *,
        execution_id: UUID,
        timeout_seconds: float = 30.0,
    ) -> ExecutionAdapterResult:
        """Validate target/parameters, check cluster reachability, and execute."""
        if timeout_seconds <= 0:
            return ExecutionAdapterResult(
                status=ExecutionStatus.FAILED,
                error=ErrorDetail(
                    code=ErrorCode.EXECUTION_FAILED,
                    message="Execution timeout must be positive.",
                ),
            )

        action_name = contract.action.action
        if action_name not in DEFAULT_ALLOWED_ACTIONS or action_name not in _ACTION_WORKLOAD_MAP:
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(
                    code=ErrorCode.POLICY_BLOCKED,
                    message=f"Action '{action_name}' is not permitted by Kubernetes sandbox.",
                ),
            )

        namespace = contract.action.namespace
        if namespace not in self._allowed_namespaces:
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(
                    code=ErrorCode.POLICY_BLOCKED,
                    message=f"Namespace '{namespace}' is outside the allowed sandbox namespaces.",
                ),
            )

        for key in contract.action.parameters:
            if str(key).strip().lower() in _FORBIDDEN_PARAM_KEYS:
                return ExecutionAdapterResult(
                    status=ExecutionStatus.BLOCKED,
                    error=ErrorDetail(
                        code=ErrorCode.POLICY_BLOCKED,
                        message=f"Parameter '{key}' is forbidden in Kubernetes sandbox execution.",
                    ),
                )

        # Verify cluster connectivity immediately before dispatching
        self.verify_connectivity(
            timeout_seconds=int(max(1, min(timeout_seconds, 10))),
            namespace=namespace,
        )

        mapping = _ACTION_WORKLOAD_MAP[action_name]
        if mapping.read_only:
            return self._execute_read_action(
                contract=contract,
                execution_id=execution_id,
                timeout_seconds=timeout_seconds,
            )

        return self._execute_deployment_mutation(
            contract=contract,
            execution_id=execution_id,
            timeout_seconds=timeout_seconds,
        )

    def _validate_deployment_target(self, target: str) -> str | None:
        """Extract and validate an allowlisted Deployment name."""
        if "/" in target:
            kind, name = target.split("/", 1)
            if kind != "deployment":
                return None
        else:
            name = target
        if name not in self._allowed_deployments:
            return None
        return name

    def _execute_read_action(
        self,
        *,
        contract: ContractResponse,
        execution_id: UUID,
        timeout_seconds: float,
    ) -> ExecutionAdapterResult:
        """Execute an approved read-only Kubernetes API operation."""
        action_name = contract.action.action
        namespace = contract.action.namespace
        target = contract.action.target
        target_name = target.split("/", 1)[-1]
        if "/" in target_name or ".." in target_name or not re.fullmatch(
            r"^[A-Za-z0-9][A-Za-z0-9._-]{0,252}$",
            target_name,
        ):
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(
                    code=ErrorCode.POLICY_BLOCKED,
                    message=f"Target '{target}' contains invalid Kubernetes resource characters.",
                ),
            )
        req_timeout = int(max(1, min(timeout_seconds, 60)))

        try:
            if action_name in {"get_pods", "list_pods"}:
                pods = self._core_api.list_namespaced_pod(
                    namespace=namespace,
                    _request_timeout=req_timeout,
                )
                items = []
                for pod in (getattr(pods, "items", None) or []):
                    metadata = getattr(pod, "metadata", None)
                    status_obj = getattr(pod, "status", None)
                    phase = getattr(status_obj, "phase", None)
                    items.append(
                        {
                            "name": getattr(metadata, "name", None),
                            "namespace": getattr(metadata, "namespace", None) or namespace,
                            "status": phase,
                            "phase": phase,
                            "ip": getattr(status_obj, "pod_ip", None),
                        }
                    )
                data: dict[str, Any] = {"pods": items, "count": len(items)}
            elif action_name == "get_deployments":
                deps = self._apps_api.list_namespaced_deployment(
                    namespace=namespace,
                    _request_timeout=req_timeout,
                )
                items = [
                    {
                        "name": getattr(getattr(dep, "metadata", None), "name", None),
                        "replicas": getattr(getattr(dep, "spec", None), "replicas", None),
                        "ready_replicas": getattr(
                            getattr(dep, "status", None), "ready_replicas", None
                        ),
                    }
                    for dep in (getattr(deps, "items", None) or [])
                ]
                data = {"deployments": items, "count": len(items)}
            elif action_name == "describe_pod":
                pod = self._core_api.read_namespaced_pod(
                    name=target_name,
                    namespace=namespace,
                    _request_timeout=req_timeout,
                )
                metadata = getattr(pod, "metadata", None)
                status_obj = getattr(pod, "status", None)
                phase = getattr(status_obj, "phase", None)
                data = {
                    "pod": getattr(metadata, "name", target_name),
                    "namespace": getattr(metadata, "namespace", None) or namespace,
                    "status": phase,
                    "phase": phase,
                    "ip": getattr(status_obj, "pod_ip", None),
                }
            else:  # get_pod_logs
                raw_logs = self._core_api.read_namespaced_pod_log(
                    name=target_name,
                    namespace=namespace,
                    tail_lines=50,
                    _request_timeout=req_timeout,
                )
                log_text = (
                    raw_logs.decode("utf-8", errors="replace")
                    if isinstance(raw_logs, bytes)
                    else str(raw_logs)
                )
                data = {
                    "pod": target_name,
                    "logs": redact_sensitive_data(log_text),
                }
        except ApiException as exc:
            if exc.status in {401, 403, 503}:
                raise SandboxUnavailableError(
                    f"Kubernetes API rejected or could not serve request (HTTP {exc.status})."
                ) from None
            return ExecutionAdapterResult(
                status=ExecutionStatus.FAILED,
                error=ErrorDetail(
                    code=ErrorCode.EXECUTION_FAILED,
                    message=f"Kubernetes read operation failed (HTTP {exc.status}).",
                ),
            )
        except (Urllib3HTTPError, OSError) as exc:
            raise SandboxUnavailableError("Kubernetes API connection error.") from exc

        return ExecutionAdapterResult(
            status=ExecutionStatus.SUCCEEDED,
            result=redact_sensitive_data(
                {
                    "execution_id": str(execution_id),
                    "action": action_name,
                    "namespace": namespace,
                    "target": contract.action.target,
                    "sandbox_mode": "kubernetes",
                    "simulated": False,
                    **data,
                }
            ),
        )

    def _execute_deployment_mutation(
        self,
        *,
        contract: ContractResponse,
        execution_id: UUID,
        timeout_seconds: float,
    ) -> ExecutionAdapterResult:
        """Execute an approved, target-validated Deployment scale or restart."""
        action_name = contract.action.action
        namespace = contract.action.namespace
        deployment_name = self._validate_deployment_target(contract.action.target)
        if deployment_name is None:
            return ExecutionAdapterResult(
                status=ExecutionStatus.BLOCKED,
                error=ErrorDetail(
                    code=ErrorCode.POLICY_BLOCKED,
                    message=(
                        f"Target '{contract.action.target}' is not an allowed Deployment target."
                    ),
                ),
            )

        req_timeout = int(max(1, min(timeout_seconds, 30)))

        try:
            if action_name == "scale_deployment":
                replicas = contract.action.parameters.get("replicas")
                if type(replicas) is not int or not 1 <= replicas <= 3:
                    return ExecutionAdapterResult(
                        status=ExecutionStatus.BLOCKED,
                        error=ErrorDetail(
                            code=ErrorCode.POLICY_BLOCKED,
                            message="Scale replicas must be an integer from 1 through 3.",
                        ),
                    )
                self._apps_api.patch_namespaced_deployment_scale(
                    name=deployment_name,
                    namespace=namespace,
                    body={"spec": {"replicas": replicas}},
                    _request_timeout=req_timeout,
                )
                desired_replicas = replicas
            elif action_name == "restart_deployment":
                stamp = (
                    self._clock()
                    .astimezone(timezone.utc)
                    .isoformat()
                    .replace("+00:00", "Z")
                )
                self._apps_api.patch_namespaced_deployment(
                    name=deployment_name,
                    namespace=namespace,
                    body={
                        "spec": {
                            "template": {
                                "metadata": {
                                    "annotations": {
                                        "kubectl.kubernetes.io/restartedAt": stamp
                                    }
                                }
                            }
                        }
                    },
                    _request_timeout=req_timeout,
                )
                current = self._apps_api.read_namespaced_deployment(
                    name=deployment_name,
                    namespace=namespace,
                    _request_timeout=req_timeout,
                )
                spec = getattr(current, "spec", None)
                desired_replicas = getattr(spec, "replicas", 1) or 1
            else:
                return ExecutionAdapterResult(
                    status=ExecutionStatus.BLOCKED,
                    error=ErrorDetail(
                        code=ErrorCode.POLICY_BLOCKED,
                        message=f"Unsupported mutation action '{action_name}'.",
                    ),
                )
        except ApiException as exc:
            if exc.status in {401, 403, 503}:
                raise SandboxUnavailableError(
                    f"Kubernetes API refused deployment operation (HTTP {exc.status})."
                ) from None
            return ExecutionAdapterResult(
                status=ExecutionStatus.FAILED,
                error=ErrorDetail(
                    code=ErrorCode.EXECUTION_FAILED,
                    message=f"Kubernetes {action_name} failed (HTTP {exc.status}).",
                ),
            )
        except (Urllib3HTTPError, OSError) as exc:
            raise SandboxUnavailableError("Kubernetes API connection error.") from exc

        rollout = self._wait_for_deployment_rollout(
            namespace=namespace,
            name=deployment_name,
            desired_replicas=desired_replicas,
            timeout_seconds=timeout_seconds,
        )
        return ExecutionAdapterResult(
            status=ExecutionStatus.SUCCEEDED,
            result={
                "execution_id": str(execution_id),
                "action": action_name,
                "namespace": namespace,
                "target": contract.action.target,
                "deployment": deployment_name,
                "workload_name": f"deployment/{deployment_name}",
                "sandbox_mode": "kubernetes",
                "simulated": False,
                **rollout,
            },
        )

    def _wait_for_deployment_rollout(
        self,
        *,
        namespace: str,
        name: str,
        desired_replicas: int,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        """Poll Deployment status until rollout completes or raise ExecutionTimeoutError."""
        deadline = self._monotonic() + timeout_seconds
        while True:
            try:
                deployment = self._apps_api.read_namespaced_deployment(
                    name=name,
                    namespace=namespace,
                    _request_timeout=5,
                )
            except ApiException as exc:
                # Mutation has already been dispatched; polling error leaves outcome uncertain
                raise ExecutionTimeoutError(
                    f"Deployment '{name}' rollout status could not be confirmed (HTTP {exc.status})."
                ) from None
            except (Urllib3HTTPError, OSError) as exc:
                raise ExecutionTimeoutError(
                    f"Lost connection while verifying rollout of '{name}'."
                ) from exc

            spec = getattr(deployment, "spec", None)
            status_obj = getattr(deployment, "status", None)
            metadata = getattr(deployment, "metadata", None)
            generation = getattr(metadata, "generation", None)
            observed = getattr(status_obj, "observed_generation", None)
            updated = getattr(status_obj, "updated_replicas", 0) or 0
            ready = getattr(status_obj, "ready_replicas", 0) or 0
            available = getattr(status_obj, "available_replicas", 0) or 0
            desired = getattr(spec, "replicas", desired_replicas)
            complete = bool(
                generation is not None
                and observed is not None
                and observed >= generation
                and updated == ready == available == desired_replicas
            )
            if complete:
                return {
                    "desired_replicas": desired,
                    "ready_replicas": ready,
                    "available_replicas": available,
                    "updated_replicas": updated,
                    "rollout_complete": True,
                }
            if self._monotonic() >= deadline:
                raise ExecutionTimeoutError(
                    f"Deployment '{name}' rollout did not complete within timeout."
                )
            self._sleep(min(self._poll_interval_seconds, max(0.01, deadline - self._monotonic())))

    def execute_sandbox_job(
        self,
        *,
        contract: ContractResponse,
        execution_id: UUID,
        timeout_seconds: float = 30.0,
    ) -> ExecutionAdapterResult:
        """Run a restricted Kubernetes Job and clean up after known completion/failure.

        Never deletes the Job when the outcome is uncertain (ExecutionTimeoutError).
        """
        namespace = contract.action.namespace
        job = self.build_restricted_job(
            contract=contract,
            execution_id=execution_id,
            timeout_seconds=timeout_seconds,
        )
        job_name = job.metadata.name

        try:
            self._batch_api.create_namespaced_job(
                namespace=namespace,
                body=job,
                _request_timeout=int(max(1, min(timeout_seconds, 30))),
            )
        except ApiException as exc:
            if exc.status in {401, 403, 503}:
                raise SandboxUnavailableError(
                    f"Kubernetes API refused sandbox job creation (HTTP {exc.status})."
                ) from None
            return ExecutionAdapterResult(
                status=ExecutionStatus.FAILED,
                error=ErrorDetail(
                    code=ErrorCode.EXECUTION_FAILED,
                    message=f"Kubernetes sandbox job creation failed (HTTP {exc.status}).",
                ),
            )
        except (Urllib3HTTPError, OSError) as exc:
            raise SandboxUnavailableError("Kubernetes API connection error.") from exc

        deadline = self._monotonic() + timeout_seconds
        while True:
            try:
                status_obj = self._batch_api.read_namespaced_job_status(
                    name=job_name,
                    namespace=namespace,
                    _request_timeout=5,
                )
            except ApiException as exc:
                if exc.status == 404:
                    return ExecutionAdapterResult(
                        status=ExecutionStatus.FAILED,
                        error=ErrorDetail(
                            code=ErrorCode.EXECUTION_FAILED,
                            message=f"Kubernetes sandbox job '{job_name}' disappeared before completion (HTTP 404).",
                            details={"workload_name": job_name},
                        ),
                    )
                # Uncertain outcome while polling an active Job: preserve Job without cleanup
                raise ExecutionTimeoutError(
                    f"Failed reading Kubernetes job status for '{job_name}' (HTTP {exc.status})."
                ) from None
            except (Urllib3HTTPError, OSError) as exc:
                # Uncertain outcome: do NOT delete the job
                raise ExecutionTimeoutError(
                    "Lost connection while awaiting Kubernetes sandbox job completion."
                ) from exc

            job_status = getattr(status_obj, "status", None)
            outcome = self._classify_job_status(job_status)
            if outcome == "succeeded":
                self._cleanup_job(job_name=job_name, namespace=namespace)
                return ExecutionAdapterResult(
                    status=ExecutionStatus.SUCCEEDED,
                    result={
                        "execution_id": str(execution_id),
                        "action": contract.action.action,
                        "namespace": namespace,
                        "target": contract.action.target,
                        "workload_name": job_name,
                        "sandbox_mode": "kubernetes",
                        "simulated": False,
                    },
                )
            if outcome == "failed":
                self._cleanup_job(job_name=job_name, namespace=namespace)
                return ExecutionAdapterResult(
                    status=ExecutionStatus.FAILED,
                    error=ErrorDetail(
                        code=ErrorCode.EXECUTION_FAILED,
                        message=f"Kubernetes sandbox job '{job_name}' failed.",
                        details={"workload_name": job_name},
                    ),
                )
            if self._monotonic() >= deadline:
                # Uncertain outcome on timeout: preserve the job for inspection/recovery
                raise ExecutionTimeoutError(
                    f"Kubernetes sandbox job '{job_name}' timed out."
                )
            self._sleep(min(self._poll_interval_seconds, max(0.01, deadline - self._monotonic())))

    def _cleanup_job(self, *, job_name: str, namespace: str) -> None:
        """Delete a completed/failed sandbox Job safely without exposing secrets."""
        try:
            self._batch_api.delete_namespaced_job(
                name=job_name,
                namespace=namespace,
                propagation_policy="Background",
                _request_timeout=5,
            )
        except ApiException as exc:
            if exc.status == 404:
                return
            logger.warning(
                "k8s_job_cleanup_failed job_name=%s namespace=%s error_type=%s",
                job_name,
                namespace,
                type(exc).__name__,
            )
        except Exception as exc:
            logger.warning(
                "k8s_job_cleanup_failed job_name=%s namespace=%s error_type=%s",
                job_name,
                namespace,
                type(exc).__name__,
            )

    @staticmethod
    def _classify_job_status(job_status: Any) -> str:
        """Classify Kubernetes V1JobStatus into succeeded/failed/active."""
        succeeded = getattr(job_status, "succeeded", 0) or 0
        failed = getattr(job_status, "failed", 0) or 0
        conditions = getattr(job_status, "conditions", None) or []
        for cond in conditions:
            cond_type = getattr(cond, "type", None)
            cond_status = getattr(cond, "status", None)
            if cond_status == "True":
                if cond_type == "Complete":
                    return "succeeded"
                if cond_type == "Failed":
                    return "failed"
        if succeeded >= 1:
            return "succeeded"
        if failed >= 1:
            return "failed"
        if (getattr(job_status, "active", 0) or 0) >= 1:
            return "active"
        return "pending"

    def inspect_workload(
        self,
        *,
        execution_id: UUID,
        contract: ContractResponse,
    ) -> ExecutionAdapterResult | None:
        """Inspect an existing execution's Kubernetes state without relaunching it.

        Returns None if the workload is still running; returns SUCCEEDED/FAILED/UNKNOWN
        if a terminal or uncertain state can be established.
        """
        namespace = contract.action.namespace
        action_name = contract.action.action
        job_name = generated_job_name(execution_id)

        # First check if a sandbox Job exists for this execution_id
        try:
            job = self._batch_api.read_namespaced_job_status(
                name=job_name,
                namespace=namespace,
                _request_timeout=5,
            )
            job_status = getattr(job, "status", None)
            outcome = self._classify_job_status(job_status)
            if outcome == "succeeded":
                self._cleanup_job(job_name=job_name, namespace=namespace)
                return ExecutionAdapterResult(
                    status=ExecutionStatus.SUCCEEDED,
                    result={
                        "execution_id": str(execution_id),
                        "action": action_name,
                        "namespace": namespace,
                        "target": contract.action.target,
                        "workload_name": job_name,
                        "sandbox_mode": "kubernetes",
                        "simulated": False,
                        "reconciled": True,
                    },
                )
            if outcome == "failed":
                self._cleanup_job(job_name=job_name, namespace=namespace)
                return ExecutionAdapterResult(
                    status=ExecutionStatus.FAILED,
                    error=ErrorDetail(
                        code=ErrorCode.EXECUTION_FAILED,
                        message=f"Reconciled Kubernetes job '{job_name}' failed.",
                        details={"workload_name": job_name},
                    ),
                )
            if outcome == "active":
                return None
        except ApiException as exc:
            if exc.status != 404:
                return ExecutionAdapterResult(
                    status=ExecutionStatus.UNKNOWN,
                    error=ErrorDetail(
                        code=ErrorCode.EXECUTION_FAILED,
                        message=f"Could not inspect Kubernetes job status (HTTP {exc.status}).",
                    ),
                )
        except (Urllib3HTTPError, OSError):
            return ExecutionAdapterResult(
                status=ExecutionStatus.UNKNOWN,
                error=ErrorDetail(
                    code=ErrorCode.EXECUTION_FAILED,
                    message="Kubernetes API unreachable during execution reconciliation.",
                ),
            )

        # For deployment mutations, inspect deployment rollout state without mutating
        if action_name in {"scale_deployment", "restart_deployment"}:
            deployment_name = self._validate_deployment_target(contract.action.target)
            if deployment_name is not None:
                try:
                    dep = self._apps_api.read_namespaced_deployment(
                        name=deployment_name,
                        namespace=namespace,
                        _request_timeout=5,
                    )
                    spec = getattr(dep, "spec", None)
                    status_obj = getattr(dep, "status", None)
                    metadata = getattr(dep, "metadata", None)
                    desired = getattr(spec, "replicas", None)
                    ready = getattr(status_obj, "ready_replicas", 0) or 0
                    updated = getattr(status_obj, "updated_replicas", 0) or 0
                    available = getattr(status_obj, "available_replicas", 0) or 0
                    gen = getattr(metadata, "generation", None)
                    obs = getattr(status_obj, "observed_generation", None)
                    expected_replicas = (
                        contract.action.parameters.get("replicas")
                        if action_name == "scale_deployment"
                        else desired
                    )
                    if (
                        desired is not None
                        and desired == expected_replicas
                        and gen is not None
                        and obs is not None
                    ):
                        if (
                            obs >= gen
                            and updated == ready == available == desired
                        ):
                            return ExecutionAdapterResult(
                                status=ExecutionStatus.SUCCEEDED,
                                result={
                                    "execution_id": str(execution_id),
                                    "action": action_name,
                                    "namespace": namespace,
                                    "target": contract.action.target,
                                    "deployment": deployment_name,
                                    "workload_name": f"deployment/{deployment_name}",
                                    "sandbox_mode": "kubernetes",
                                    "simulated": False,
                                    "reconciled": True,
                                    "rollout_complete": True,
                                },
                            )
                        # Deployment matches target spec and is still converging
                        return None
                except Exception:
                    pass

        return ExecutionAdapterResult(
            status=ExecutionStatus.UNKNOWN,
            error=ErrorDetail(
                code=ErrorCode.EXECUTION_FAILED,
                message="Execution outcome could not be established after interruption.",
            ),
        )
