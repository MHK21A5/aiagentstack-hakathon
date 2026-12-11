import os
from pathlib import Path

from kubernetes import client, config
from kubernetes.client.rest import ApiException

from gateway.boundary import (
    DeploymentSnapshot,
    GetDeploymentRequest,
    KubernetesReader,
    LogsSnapshot,
    PodSummary,
    ReadLogsRequest,
)
from gateway.redact import redact

LOG_LIMIT_BYTES = 65_536


class KubeconfigNotConfigured(RuntimeError):
    pass


class KubernetesReadError(RuntimeError):
    pass


class KubernetesReadAdapter(KubernetesReader):
    def __init__(
        self,
        apps_api: client.AppsV1Api,
        core_api: client.CoreV1Api,
    ) -> None:
        self.apps_api = apps_api
        self.core_api = core_api

    @classmethod
    def from_env(cls) -> "KubernetesReadAdapter":
        kubeconfig_path = os.environ.get("GATEWAY_KUBECONFIG")
        if kubeconfig_path is None or not kubeconfig_path.strip():
            raise KubeconfigNotConfigured("GATEWAY_KUBECONFIG must name a kubeconfig file")

        path = Path(kubeconfig_path).expanduser()
        if not path.is_file():
            raise KubeconfigNotConfigured("GATEWAY_KUBECONFIG does not name a readable file")

        config.load_kube_config(config_file=str(path), persist_config=False)
        api_client = client.ApiClient()
        return cls(client.AppsV1Api(api_client), client.CoreV1Api(api_client))

    def get_deployment(self, request: GetDeploymentRequest) -> DeploymentSnapshot:
        try:
            deployment = self.apps_api.read_namespaced_deployment(
                name=request.name,
                namespace=request.namespace,
            )
            listed_pods = self.core_api.list_namespaced_pod(
                namespace=request.namespace,
                label_selector=f"app={request.name}",
            )
        except ApiException as exc:
            raise KubernetesReadError(
                f"Kubernetes API request failed (HTTP {exc.status})"
            ) from None

        if deployment is None:
            raise KubernetesReadError("Kubernetes API returned no deployment")

        metadata = deployment.metadata
        spec = deployment.spec
        status = deployment.status
        desired = spec.replicas if spec is not None else None
        ready = status.ready_replicas if status is not None else None
        available = status.available_replicas if status is not None else None
        updated = status.updated_replicas if status is not None else None
        generation = metadata.generation if metadata is not None else None
        observed = status.observed_generation if status is not None else None

        containers = (
            spec.template.spec.containers
            if spec is not None
            and spec.template is not None
            and spec.template.spec is not None
            else []
        )
        primary_container = next(
            (container for container in containers if container.name == request.name),
            None,
        )
        if primary_container is None and len(containers) == 1:
            primary_container = containers[0]
        if primary_container is None:
            raise KubernetesReadError("Deployment has no unambiguous application container")

        pods = [
            self._pod_summary(pod)
            for pod in (listed_pods.items or [])
        ]
        return DeploymentSnapshot(
            desired_replicas=desired,
            ready_replicas=ready,
            available_replicas=available,
            image=primary_container.image,
            rollout_complete=(
                desired is not None
                and generation is not None
                and observed is not None
                and observed >= generation
                and updated == ready == desired
            ),
            pods=pods,
        )

    def read_logs(self, request: ReadLogsRequest) -> LogsSnapshot:
        try:
            listed_pods = self.core_api.list_namespaced_pod(
                namespace=request.namespace,
                label_selector=f"app={request.deployment}",
            )
        except ApiException as exc:
            raise KubernetesReadError(
                f"Kubernetes API request failed (HTTP {exc.status})"
            ) from None

        running_pods = sorted(
            (
                pod
                for pod in (listed_pods.items or [])
                if pod.status is not None and pod.status.phase == "Running"
            ),
            key=lambda pod: pod.metadata.name if pod.metadata and pod.metadata.name else "",
        )
        if not running_pods:
            raise KubernetesReadError("No running demo-app pods were found")

        pod = running_pods[0]
        if pod.metadata is None or not pod.metadata.name:
            raise KubernetesReadError("Selected pod has no name")
        pod_name = pod.metadata.name

        try:
            raw_logs = self.core_api.read_namespaced_pod_log(
                name=pod_name,
                namespace=request.namespace,
                tail_lines=request.tail_lines,
                limit_bytes=LOG_LIMIT_BYTES,
            )
        except ApiException as exc:
            raise KubernetesReadError(
                f"Kubernetes API request failed (HTTP {exc.status})"
            ) from None

        if isinstance(raw_logs, bytes):
            raw_bytes = raw_logs[:LOG_LIMIT_BYTES]
            truncated = len(raw_logs) >= LOG_LIMIT_BYTES
            log_text = raw_bytes.decode("utf-8", errors="replace")
        else:
            encoded_logs = raw_logs.encode("utf-8")
            truncated = len(encoded_logs) >= LOG_LIMIT_BYTES
            log_text = encoded_logs[:LOG_LIMIT_BYTES].decode("utf-8", errors="replace")

        redacted_lines = redact(log_text).splitlines()
        return LogsSnapshot(
            pod_name=pod_name,
            log_lines_untrusted_data=redacted_lines,
            truncated=truncated,
        )

    @staticmethod
    def _pod_summary(pod: client.V1Pod) -> PodSummary:
        if pod.metadata is None or not pod.metadata.name:
            raise KubernetesReadError("Listed pod has no name")
        status = pod.status
        restart_count = sum(
            container_status.restart_count or 0
            for container_status in (status.container_statuses or [])
        ) if status is not None else 0
        return PodSummary(
            name=pod.metadata.name,
            phase=status.phase if status is not None else None,
            restarts=restart_count,
        )
