# AgentShield Infrastructure

## Start & Reset

1. Copy fake env template and populate local non-committed values:
   ```bash
   cp infra/.env.example infra/.env
   ```
2. Start all services:
   ```bash
   docker compose -f infra/docker-compose.yml up --build -d
   ```
   Open the UI at `http://localhost:8080`. Nginx proxies `/api/*` to `backend:8000` (same-origin, no CORS required).
3. Reset / tear down:
   ```bash
   docker compose -f infra/docker-compose.yml down -v --remove-orphans
   ```

## Security-Boundary Checklist (for Habib)

- [ ] `gateway` is attached **only** to `internal_gateway` (`internal: true`) with **no** `ports:` published to the host.
- [ ] Only `backend` shares `internal_gateway` and can reach `gateway`.
- [ ] Browser traffic reaches **only** `frontend` (`8080:80`); `backend` is not published to the host.
- [ ] `frontend` nginx proxies `/api/` to `http://backend:8000/` (no cross-origin CORS headers needed).
- [ ] `VITE_API_URL=/api` is the only build arg passed to `frontend`; zero secrets or tokens are embedded in the static bundle.
- [ ] All runtime secrets (`GATEWAY_SHARED_SECRET`, `POLICY_SIGNING_KEY`) are loaded via `env_file: .env` and `.env` is gitignored.
