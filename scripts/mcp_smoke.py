"""Smoke test client for the AgentShield Gateway MCP server."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def _format_tool_result(result: Any) -> str:
    if getattr(result, "structuredContent", None) is not None:
        return json.dumps(result.structuredContent, indent=2)
    texts = [
        getattr(block, "text", str(block))
        for block in getattr(result, "content", [])
    ]
    return "\n".join(texts) if texts else str(result)


async def run_smoke(url: str) -> int:
    print(f"Connecting to MCP server at {url} ...")
    async with streamablehttp_client(url) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            tools_resp = await session.list_tools()
            tool_names = [tool.name for tool in tools_resp.tools]
            print("Tools:", tool_names)

            print("\n1) Calling get_deployment(namespace='demo', name='demo-app') ...")
            dep_res = await session.call_tool(
                "get_deployment",
                {"namespace": "demo", "name": "demo-app"},
            )
            print(_format_tool_result(dep_res))

            print("\n2) Calling read_logs(namespace='demo', deployment='demo-app', tail_lines=20) ...")
            logs_res = await session.call_tool(
                "read_logs",
                {"namespace": "demo", "deployment": "demo-app", "tail_lines": 20},
            )
            print(_format_tool_result(logs_res))

            print("\n3) Calling forbidden get_deployment(namespace='other', name='demo-app') ...")
            try:
                forbidden_res = await session.call_tool(
                    "get_deployment",
                    {"namespace": "other", "name": "demo-app"},
                )
            except Exception as exc:
                print(f"Refused as expected (exception): {exc}")
                return 0

            formatted = _format_tool_result(forbidden_res)
            print(formatted)
            structured = getattr(forbidden_res, "structuredContent", None) or {}
            is_refused = bool(getattr(forbidden_res, "isError", False)) or (
                isinstance(structured, dict) and structured.get("decision") == "BLOCK"
            )
            if not is_refused:
                print("ERROR: Forbidden call to namespace='other' was NOT refused!", file=sys.stderr)
                return 1
            print("Refused as expected.")
            return 0


def main() -> int:
    url = os.environ.get("MCP_URL", "http://127.0.0.1:9000/mcp")
    return asyncio.run(run_smoke(url))


if __name__ == "__main__":
    raise SystemExit(main())
