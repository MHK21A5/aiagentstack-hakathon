FROM python:3.13-slim

WORKDIR /app

COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt uvicorn

COPY gateway ./gateway

ENV GATEWAY_HOST=0.0.0.0
ENV GATEWAY_PORT=9000

EXPOSE 9000

CMD ["python", "-c", "import os, uvicorn; from gateway.k8s_reads import KubernetesReadAdapter; from gateway.mcp_server import create_mcp_server; app = create_mcp_server(KubernetesReadAdapter.from_env()).streamable_http_app(); uvicorn.run(app, host=os.environ.get('GATEWAY_HOST', '0.0.0.0'), port=int(os.environ.get('GATEWAY_PORT', '9000')))"]
