# AgentShield — Human in Command

AgentShield includes a Control Center frontend and an experimental Python
gateway boundary. The frontend runs with fixture data by default; no live
backend is connected yet.

## Run the frontend

```powershell
cd frontend
corepack pnpm install
corepack pnpm dev
```

Open the local URL printed by Vite. Leave `VITE_API_URL` unset to use the
interactive fixture demo. Only set it when a compatible backend is available.

To build and test the frontend:

```powershell
corepack pnpm build
corepack pnpm test
```

## Run the Python gateway tests

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

See [frontend documentation](frontend/README.md) for UI details and the
[gateway handoff](docs/gateway-handoff.md) for the proposed backend interface,
current limitations, and next steps. The gateway has no production provider,
HTTP routes, MCP transport, or Kubernetes adapter yet.
