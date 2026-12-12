FROM python:3.13-slim

WORKDIR /app

COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt "fastapi>=0.115.14,<1.0.0" uvicorn

COPY gateway ./gateway

ENV GATEWAY_HOST=0.0.0.0
ENV GATEWAY_PORT=9000

EXPOSE 9000

CMD ["python", "-m", "gateway.runtime"]
