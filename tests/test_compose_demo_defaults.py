from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_compose_defaults_to_gateway_and_requires_shared_secret() -> None:
    compose = (ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "AGENTSHIELD_EXECUTOR: ${AGENTSHIELD_EXECUTOR:-gateway}" in compose
    assert "GATEWAY_SHARED_SECRET: ${GATEWAY_SHARED_SECRET:?" in compose
    assert "AGENTSHIELD_EXECUTOR=mock" not in compose


def test_compose_fails_on_missing_gateway_kubeconfig_mount() -> None:
    compose = (ROOT / "infra" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "source: ./gateway.container.kubeconfig" in compose
    assert "target: /run/secrets/gateway.kubeconfig" in compose
    assert "create_host_path: false" in compose


def test_env_example_names_first_admin_bootstrap_variables() -> None:
    env_example = (ROOT / "infra" / ".env.example").read_text(encoding="utf-8")
    names = {line.split("=", 1)[0] for line in env_example.splitlines() if "=" in line}
    assert {"AGENTSHIELD_ADMIN_USERNAME", "AGENTSHIELD_ADMIN_PASSWORD"} <= names
