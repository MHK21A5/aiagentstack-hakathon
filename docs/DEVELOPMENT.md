# AgentShield Backend Development Guide

## Prerequisites

- Python `3.13.5` (compatible with Pydantic `2.x`)

## 1. Install Dependencies

Install the backend dependencies from [requirements.txt](../requirements.txt):

```bash
pip install -r requirements.txt
```

## 2. Start the FastAPI Server

Run the API locally with Uvicorn:

```bash
uvicorn app.main:app --reload
```

Or explicitly bind host and port:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI documentation is available once running at:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## 3. Access Health Endpoints

Verify the service using any HTTP client or browser:

- Root metadata: `GET http://127.0.0.1:8000/`
- Unversioned health check: `GET http://127.0.0.1:8000/health`
- Versioned (`v1`) health check: `GET http://127.0.0.1:8000/api/v1/health`

Example with `curl`:

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/v1/health
```

Expected response from `/health` and `/api/v1/health`:

```json
{
  "status": "healthy",
  "service": "agentshield-api",
  "api_version": "v1"
}
```

## 4. Run Tests

Execute the complete test suite:

```bash
python -m pytest -v
```
