FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY llm_gateway ./llm_gateway
RUN pip install --no-cache-dir . && mkdir -p /app/data

ENV PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["llm-gateway", "serve", \
     "--config", "/app/gateway.json", \
     "--db", "/app/data/gateway.db", \
     "--host", "0.0.0.0", \
     "--port", "8000"]
