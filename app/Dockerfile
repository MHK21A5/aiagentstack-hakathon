FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN groupadd --system --gid 10001 agentshield \
    && useradd --system --uid 10001 --gid agentshield --no-create-home agentshield \
    && mkdir -p /app/data \
    && chown -R 10001:10001 /app/data

USER 10001:10001

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
