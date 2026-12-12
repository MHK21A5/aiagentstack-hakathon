"""Run the MCP and private execution listeners as separate servers."""

import os
from threading import Thread

import uvicorn

from gateway.execute_api import create_execute_app
from gateway.k8s_reads import KubernetesReadAdapter
from gateway.mcp_server import create_mcp_server


def main() -> None:
    internal_app = create_execute_app()
    internal = uvicorn.Server(uvicorn.Config(
        internal_app,
        host=os.environ.get("GATEWAY_INTERNAL_HOST", "0.0.0.0"),
        port=int(os.environ.get("GATEWAY_INTERNAL_PORT", "9001")),
        log_level="warning",
    ))
    Thread(target=internal.run, daemon=True).start()
    adapter = KubernetesReadAdapter.from_env()
    mcp = create_mcp_server(adapter).streamable_http_app()
    uvicorn.run(mcp, host=os.environ.get("GATEWAY_HOST", "0.0.0.0"),
                port=int(os.environ.get("GATEWAY_PORT", "9000")), log_level="warning")


if __name__ == "__main__":
    main()
