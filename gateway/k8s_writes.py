"""The sole Kubernetes mutation adapter; writes are target- and verb-bounded."""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from kubernetes import client, config

from gateway.target import TARGET_DEPLOYMENT, TARGET_NAMESPACE


class KubernetesWriteError(RuntimeError):
    pass


class KubernetesWriteAdapter:
    def __init__(
        self,
        apps_api: client.AppsV1Api,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        timeout_seconds: float = 60.0,
    ) -> None:
        self.apps_api = apps_api
        self.clock = clock
        self.sleep = sleep
        self.monotonic = monotonic
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_env(cls) -> "KubernetesWriteAdapter":
        kubeconfig_path = os.environ.get("GATEWAY_KUBECONFIG", "").strip()
        if not kubeconfig_path or not Path(kubeconfig_path).expanduser().is_file():
            raise KubernetesWriteError("GATEWAY_KUBECONFIG is required")
        config.load_kube_config(
            config_file=str(Path(kubeconfig_path).expanduser()), persist_config=False
        )
        return cls(client.AppsV1Api(client.ApiClient()))

    @staticmethod
    def _target(namespace: str, name: str) -> None:
        if namespace != TARGET_NAMESPACE or name != TARGET_DEPLOYMENT:
            raise KubernetesWriteError("target is not permitted")

    def scale(self, namespace: str, name: str, replicas: int) -> dict[str, object]:
        self._target(namespace, name)
        if type(replicas) is not int or not 1 <= replicas <= 3:
            raise KubernetesWriteError("replica count is not permitted")
        self.apps_api.patch_namespaced_deployment_scale(
            name=name, namespace=namespace, body={"spec": {"replicas": replicas}}
        )
        return self._wait(namespace, name, replicas)

    def restart(self, namespace: str, name: str) -> dict[str, object]:
        self._target(namespace, name)
        stamp = self.clock().astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        self.apps_api.patch_namespaced_deployment(
            name=name,
            namespace=namespace,
            body={"spec": {"template": {"metadata": {"annotations": {
                "kubectl.kubernetes.io/restartedAt": stamp
            }}}}},
        )
        current = self.apps_api.read_namespaced_deployment(name=name, namespace=namespace)
        desired = current.spec.replicas if current.spec else 1
        return self._wait(namespace, name, desired)

    def _wait(self, namespace: str, name: str, desired: int) -> dict[str, object]:
        deadline = self.monotonic() + self.timeout_seconds
        last: dict[str, object] = {}
        while True:
            deployment = self.apps_api.read_namespaced_deployment(
                name=name, namespace=namespace
            )
            spec, status, metadata = deployment.spec, deployment.status, deployment.metadata
            generation = metadata.generation if metadata else None
            observed = status.observed_generation if status else None
            updated = status.updated_replicas if status else 0
            ready = status.ready_replicas if status else 0
            available = status.available_replicas if status else 0
            complete = bool(
                generation is not None and observed is not None
                and observed >= generation and updated == ready == available == desired
            )
            last = {
                "desired": desired, "ready": ready, "available": available,
                "updated": updated, "rollout_complete": complete,
                "status": "complete" if complete else "progressing",
            }
            if complete:
                return last
            if self.monotonic() >= deadline:
                last["status"] = "timeout"
                return last
            self.sleep(min(1.0, max(0.0, deadline - self.monotonic())))
